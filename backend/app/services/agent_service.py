import json
import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.llm import complete_with_logging
from app.models.ai import AgentRun, AgentRunStatus
from app.schemas.agent import AgentPlanRequest
from app.schemas.auth import RequestContext
from app.services.agent_tools import WRITE_TOOLS, execute_tool

MAX_AGENT_STEPS = 10
MAX_AGENT_TOKENS = 8000

AGENT_PLANNER_PROMPT = (
    "AGENT_PLANNER: Convert the user's instruction into an ordered JSON plan of tool calls. "
    "Tools & args: search_tasks(project_id?, q?, status?), get_project_summary(project_id?), "
    "create_task(project_id, title, priority='medium', visibility='internal'|'client_visible'), "
    "update_task(task_id, status='todo'|'in_progress'|'in_review'|'done'), "
    "log_time(task_id, duration_minutes, note?), add_comment(task_id, body). "
    "Use exact UUIDs from PROJECT_ID= or TASK_ID= if provided. "
    'Respond strictly as JSON: {"steps": [{"tool_name": "...", "arguments": {...}}]}.'
)


def _execute_steps(
    db: Session,
    ctx: RequestContext,
    run: AgentRun,
) -> AgentRun:
    step_traces: list[dict] = []
    succeeded = 0
    failed = 0

    for idx, step in enumerate(run.plan_json):
        tool_name = str(step.get("tool_name", ""))
        arguments = step.get("arguments") or {}
        try:
            result = execute_tool(db=db, ctx=ctx, tool_name=tool_name, raw_args=arguments)
            succeeded += 1
            step_traces.append(
                {
                    "step_index": idx,
                    "tool_name": tool_name,
                    "status": "succeeded",
                    "result": result,
                }
            )
        except HTTPException as exc:
            db.rollback()
            failed += 1
            step_traces.append(
                {
                    "step_index": idx,
                    "tool_name": tool_name,
                    "status": "failed",
                    "error": exc.detail,
                    "status_code": exc.status_code,
                }
            )
        except Exception as exc:
            db.rollback()
            failed += 1
            step_traces.append(
                {
                    "step_index": idx,
                    "tool_name": tool_name,
                    "status": "failed",
                    "error": str(exc),
                }
            )

    if failed == 0:
        run.status = AgentRunStatus.COMPLETED
    elif succeeded > 0:
        run.status = AgentRunStatus.PARTIAL_FAILURE
    else:
        run.status = AgentRunStatus.FAILED

    existing_trace = dict(run.trace_json or {})
    existing_trace["steps"] = step_traces
    existing_trace["succeeded_count"] = succeeded
    existing_trace["failed_count"] = failed
    run.trace_json = existing_trace
    return run


# Generate a step-capped, token-capped plan; execute read-only plans immediately,
# or pause write plans as pending_approval.
def create_agent_plan(
    db: Session,
    ctx: RequestContext,
    payload: AgentPlanRequest,
) -> AgentRun:
    idem_key = payload.idempotency_key or str(uuid.uuid4())
    existing = db.scalar(
        select(AgentRun).where(
            AgentRun.agency_id == ctx.agency_id,
            AgentRun.idempotency_key == idem_key,
        )
    )
    if existing is not None:
        return existing

    context_prefix = ""
    if payload.project_id:
        context_prefix += f"PROJECT_ID={payload.project_id}\n"
    if payload.task_id:
        context_prefix += f"TASK_ID={payload.task_id}\n"

    llm_res = complete_with_logging(
        db=db,
        agency_id=ctx.agency_id,
        user_id=ctx.user_id,
        operation="agent",
        system_prompt=AGENT_PLANNER_PROMPT,
        messages=[{"role": "user", "content": f"{context_prefix}{payload.prompt}"}],
    )

    total_tokens = llm_res.prompt_tokens + llm_res.completion_tokens
    if total_tokens > MAX_AGENT_TOKENS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Agent planning exceeded token budget",
        )

    try:
        parsed = json.loads(llm_res.content)
        steps = parsed.get("steps") or []
    except (json.JSONDecodeError, TypeError, AttributeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Agent planner returned invalid JSON",
        ) from exc

    if len(steps) > MAX_AGENT_STEPS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Plan exceeds max step limit ({MAX_AGENT_STEPS})",
        )

    has_writes = any(s.get("tool_name") in WRITE_TOOLS for s in steps)
    run = AgentRun(
        agency_id=ctx.agency_id,
        user_id=ctx.user_id,
        prompt=payload.prompt,
        status=AgentRunStatus.PENDING_APPROVAL if has_writes else AgentRunStatus.EXECUTING,
        plan_json=steps,
        trace_json={"tokens_used": total_tokens, "steps": []},
        idempotency_key=idem_key,
    )
    db.add(run)
    db.flush()

    if not has_writes:
        _execute_steps(db=db, ctx=ctx, run=run)

    db.commit()
    db.refresh(run)
    return run


# Approve and execute a pending write plan idempotently using SELECT ... FOR UPDATE.
def approve_agent_run(
    db: Session,
    ctx: RequestContext,
    run_id: uuid.UUID,
) -> AgentRun:
    run = db.scalar(
        select(AgentRun)
        .where(
            AgentRun.id == run_id,
            AgentRun.agency_id == ctx.agency_id,
            AgentRun.user_id == ctx.user_id,
        )
        .with_for_update()
    )
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent run not found",
        )

    # Idempotent guard (AI-EC-6): never re-execute if already approved/completed/rejected.
    if run.status != AgentRunStatus.PENDING_APPROVAL:
        return run

    run.status = AgentRunStatus.EXECUTING
    db.commit()
    _execute_steps(db=db, ctx=ctx, run=run)
    db.commit()
    db.refresh(run)
    return run


# Reject a pending agent plan without executing any writes.
def reject_agent_run(
    db: Session,
    ctx: RequestContext,
    run_id: uuid.UUID,
) -> AgentRun:
    run = db.scalar(
        select(AgentRun)
        .where(
            AgentRun.id == run_id,
            AgentRun.agency_id == ctx.agency_id,
            AgentRun.user_id == ctx.user_id,
        )
        .with_for_update()
    )
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent run not found",
        )
    if run.status == AgentRunStatus.PENDING_APPROVAL:
        run.status = AgentRunStatus.REJECTED
        db.commit()
        db.refresh(run)
    return run


# Fetch a single agent run trace scoped to (ctx.agency_id, ctx.user_id).
def get_agent_run_or_404(
    db: Session,
    ctx: RequestContext,
    run_id: uuid.UUID,
) -> AgentRun:
    run = db.scalar(
        select(AgentRun).where(
            AgentRun.id == run_id,
            AgentRun.agency_id == ctx.agency_id,
            AgentRun.user_id == ctx.user_id,
        )
    )
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agent run not found",
        )
    return run


# List agent runs scoped to (ctx.agency_id, ctx.user_id).
def list_agent_runs(db: Session, ctx: RequestContext) -> list[AgentRun]:
    stmt = (
        select(AgentRun)
        .where(
            AgentRun.agency_id == ctx.agency_id,
            AgentRun.user_id == ctx.user_id,
        )
        .order_by(AgentRun.created_at.desc(), AgentRun.id.desc())
    )
    return list(db.scalars(stmt).all())
