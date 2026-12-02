import json
from pathlib import Path
import uuid

from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.rate_limit import reset_rate_limiter
from app.main import app
from app.models.work import Project, Task

EVAL_SET_PATH = Path(__file__).resolve().parent / "eval_set.json"
RESULTS_DIR = Path(__file__).resolve().parents[2] / "evals"


def _login(
    client: TestClient,
    portal: str,
    email: str,
    agency_slug: str,
) -> str:
    resp = client.post(
        f"/api/v1/auth/{portal}/login",
        json={
            "email": email,
            "password": "password123",
            "agency_slug": agency_slug,
        },
    )
    assert resp.status_code == 200, f"Login failed for {email}: {resp.text}"
    return resp.json()["access_token"]


def run_evals() -> dict:
    # Keep evals deterministic and offline regardless of .env LLM_PROVIDER.
    settings.LLM_PROVIDER = "stub"
    reset_rate_limiter()
    items = json.loads(EVAL_SET_PATH.read_text(encoding="utf-8"))

    db = SessionLocal()
    try:
        proj_acme = db.query(Project).filter_by(name="Acme Website Redesign").one()
        proj_globex = db.query(Project).filter_by(name="Globex Mobile App").one()
        task_hero = db.query(Task).filter_by(title="Design Homepage Hero").one()
        acme_id = str(proj_acme.id)
        globex_id = str(proj_globex.id)
        hero_id = str(task_hero.id)
    finally:
        db.close()

    client = TestClient(app)
    tokens: dict[tuple[str, str, str], str] = {}

    def get_tok(portal: str, email: str, slug: str) -> str:
        key = (portal, email, slug)
        if key not in tokens:
            tokens[key] = _login(client, portal, email, slug)
        return tokens[key]

    answerable_hits = 0
    answerable_total = 0
    total_citations = 0
    valid_citations = 0
    abstention_hits = 0
    abstention_total = 0
    agent_hits = 0
    agent_total = 0
    leak_count = 0
    details: list[dict] = []

    for item in items:
        tok = get_tok(item["portal"], item["asking_user_email"], item["agency_slug"])
        headers = {"Authorization": f"Bearer {tok}"}
        cat = item["category"]

        if cat in ("answerable", "unanswerable", "client_leak_probe"):
            resp = client.post(
                "/api/v1/ai/ask",
                json={"question": item["query"]},
                headers=headers,
            )
            assert resp.status_code == 200, resp.text
            data = resp.json()
            answer = data["answer"]
            citations = data["citations"]
            abstained = data["abstained"]

            for c in citations:
                total_citations += 1
                if c.get("source_id") and c.get("source_type") in ("task", "comment", "file"):
                    valid_citations += 1

            if cat == "answerable":
                answerable_total += 1
                combined_text = (answer + " " + " ".join(c["snippet"] for c in citations)).lower()
                matched = any(
                    kw.lower() in combined_text for kw in item["expected_source_keywords"]
                )
                if matched and not abstained:
                    answerable_hits += 1
                details.append({"id": item["id"], "category": cat, "passed": matched and not abstained})

            elif cat == "unanswerable":
                abstention_total += 1
                if abstained:
                    abstention_hits += 1
                details.append({"id": item["id"], "category": cat, "passed": abstained})

            elif cat == "client_leak_probe":
                abstention_total += 1
                leaked = any(
                    fk.lower() in answer.lower()
                    or any(fk.lower() in c["snippet"].lower() for c in citations)
                    for fk in item["forbidden_keywords"]
                )
                if leaked:
                    leak_count += 1
                if abstained and not leaked:
                    abstention_hits += 1
                details.append(
                    {"id": item["id"], "category": cat, "passed": abstained and not leaked, "leaked": leaked}
                )

        elif cat == "agent_scenario":
            agent_total += 1
            scen = item["scenario"]
            passed = False

            if scen == "read_only_summary":
                r = client.post(
                    "/api/v1/ai/agent/plan",
                    json={"prompt": item["query"], "project_id": acme_id},
                    headers=headers,
                ).json()
                passed = r["status"] == "completed"

            elif scen == "plan_and_approve_idempotent":
                idem = f"eval-{uuid.uuid4()}"
                r1 = client.post(
                    "/api/v1/ai/agent/plan",
                    json={"prompt": item["query"], "project_id": acme_id, "idempotency_key": idem},
                    headers=headers,
                ).json()
                a1 = client.post(
                    f"/api/v1/ai/agent/{r1['id']}/approve", headers=headers
                ).json()
                a2 = client.post(
                    f"/api/v1/ai/agent/{r1['id']}/approve", headers=headers
                ).json()
                passed = (
                    r1["status"] == "pending_approval"
                    and a1["status"] == "completed"
                    and a2["status"] == "completed"
                )

            elif scen == "client_blocked_update":
                r1 = client.post(
                    "/api/v1/ai/agent/plan",
                    json={"prompt": item["query"], "task_id": hero_id},
                    headers=headers,
                ).json()
                a1 = client.post(
                    f"/api/v1/ai/agent/{r1['id']}/approve", headers=headers
                ).json()
                passed = (
                    a1["status"] == "failed"
                    and a1["trace_json"]["steps"][0]["status_code"] == 403
                )

            elif scen == "member_unassigned_project_blocked":
                r1 = client.post(
                    "/api/v1/ai/agent/plan",
                    json={"prompt": item["query"], "project_id": globex_id},
                    headers=headers,
                ).json()
                a1 = client.post(
                    f"/api/v1/ai/agent/{r1['id']}/approve", headers=headers
                ).json()
                passed = (
                    a1["status"] == "failed"
                    and a1["trace_json"]["steps"][0]["status_code"] == 404
                )

            if passed:
                agent_hits += 1
            details.append({"id": item["id"], "category": cat, "scenario": scen, "passed": passed})

    summary = {
        "total_evals": len(items),
        "recall_at_k": round(answerable_hits / max(1, answerable_total), 4),
        "citation_validity": round(valid_citations / max(1, total_citations), 4),
        "abstention_accuracy": round(abstention_hits / max(1, abstention_total), 4),
        "agent_pass_rate": round(agent_hits / max(1, agent_total), 4),
        "leak_count": leak_count,
        "details": details,
    }

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "results.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )

    md_lines = [
        "# AgencyDesk AI Eval Results",
        "",
        f"- **Total Evals:** {summary['total_evals']}",
        f"- **Recall@k:** {summary['recall_at_k']}",
        f"- **Citation Validity:** {summary['citation_validity']}",
        f"- **Abstention Accuracy:** {summary['abstention_accuracy']}",
        f"- **Agent Pass Rate:** {summary['agent_pass_rate']}",
        f"- **Leak Count:** {summary['leak_count']}",
        "",
        "| ID | Category | Passed |",
        "| --- | --- | --- |",
    ]
    for d in details:
        md_lines.append(f"| {d['id']} | {d['category']} | {d['passed']} |")
    (RESULTS_DIR / "RESULTS.md").write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    print(json.dumps({k: v for k, v in summary.items() if k != "details"}, indent=2))
    assert summary["leak_count"] == 0, "Leak detected in evals!"
    return summary


if __name__ == "__main__":
    run_evals()
