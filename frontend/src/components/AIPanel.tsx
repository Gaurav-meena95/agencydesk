import { useState, type FormEvent } from "react";
import {
  api,
  type AgentRunItem,
  type AskResponse,
  type ProjectItem,
  type TaskItem,
} from "../api";

interface AIPanelProps {
  token: string;
  projects: ProjectItem[];
  tasks: TaskItem[];
  onWorkspaceChanged: () => void;
}

export function AIPanel({
  token,
  projects,
  tasks,
  onWorkspaceChanged,
}: AIPanelProps) {
  const [question, setQuestion] = useState("");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [askHistory, setAskHistory] = useState<
    { q: string; res: AskResponse }[]
  >([]);
  const [askLoading, setAskLoading] = useState(false);

  const [agentPrompt, setAgentPrompt] = useState("");
  const [agentProjectId, setAgentProjectId] = useState(projects[0]?.id ?? "");
  const [agentTaskId, setAgentTaskId] = useState(tasks[0]?.id ?? "");
  const [activeRun, setActiveRun] = useState<AgentRunItem | null>(null);
  const [agentLoading, setAgentLoading] = useState(false);

  const [error, setError] = useState<string | null>(null);

  async function handleAsk(e: FormEvent) {
    e.preventDefault();
    if (!question.trim()) return;
    setError(null);
    setAskLoading(true);
    try {
      const res = await api.askAI(token, question, sessionId);
      setSessionId(res.session_id);
      setAskHistory((prev) => [...prev, { q: question, res }]);
      setQuestion("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ask failed");
    } finally {
      setAskLoading(false);
    }
  }

  async function handlePlan(e: FormEvent) {
    e.preventDefault();
    if (!agentPrompt.trim()) return;
    setError(null);
    setAgentLoading(true);
    try {
      const run = await api.planAgent(
        token,
        agentPrompt,
        agentProjectId || undefined,
        agentTaskId || undefined
      );
      setActiveRun(run);
      if (run.status === "completed") {
        onWorkspaceChanged();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Agent plan failed");
    } finally {
      setAgentLoading(false);
    }
  }

  async function handleApprove() {
    if (!activeRun) return;
    setError(null);
    setAgentLoading(true);
    try {
      const updated = await api.approveAgentRun(token, activeRun.id);
      setActiveRun(updated);
      onWorkspaceChanged();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approval failed");
    } finally {
      setAgentLoading(false);
    }
  }

  async function handleReject() {
    if (!activeRun) return;
    setError(null);
    setAgentLoading(true);
    try {
      const updated = await api.rejectAgentRun(token, activeRun.id);
      setActiveRun(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reject failed");
    } finally {
      setAgentLoading(false);
    }
  }

  return (
    <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16 }}>
      {error && (
        <div className="error-box" style={{ gridColumn: "1 / -1" }}>
          {error}
        </div>
      )}

      {/* Ask AgencyDesk (RAG) */}
      <div className="card" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <div>
            <div style={{ fontWeight: 600, fontSize: 15 }}>Ask AgencyDesk</div>
            <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
              Grounded RAG scoped to your visible tasks, comments &amp; files
            </div>
          </div>
          {sessionId && (
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => {
                setSessionId(null);
                setAskHistory([]);
              }}
            >
              New Chat
            </button>
          )}
        </div>

        <div
          style={{
            display: "flex",
            flexDirection: "column",
            gap: 10,
            minHeight: 240,
            maxHeight: 380,
            overflowY: "auto",
          }}
        >
          {askHistory.length === 0 && (
            <div style={{ fontSize: 13, color: "var(--text-subtle)" }}>
              Ask a question like &ldquo;What happened with the homepage hero?&rdquo;
            </div>
          )}
          {askHistory.map((item, idx) => (
            <div
              key={idx}
              style={{
                background: "var(--bg)",
                border: "1px solid var(--border)",
                borderRadius: 6,
                padding: 12,
              }}
            >
              <div style={{ fontSize: 12, color: "var(--text-muted)", marginBottom: 6 }}>
                You: {item.q}
              </div>
              <div style={{ fontSize: 13, marginBottom: 8 }}>{item.res.answer}</div>
              {item.res.abstained ? (
                <span className="badge">Abstained</span>
              ) : (
                <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
                  {item.res.citations.map((c, cIdx) => (
                    <div
                      key={cIdx}
                      style={{
                        fontSize: 11,
                        color: "var(--text-muted)",
                        borderLeft: "2px solid var(--border-strong)",
                        paddingLeft: 8,
                      }}
                    >
                      [{c.source_type}] {c.snippet}
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>

        <form onSubmit={handleAsk} style={{ display: "flex", gap: 8 }}>
          <input
            className="input"
            placeholder="Ask about your projects..."
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
          />
          <button type="submit" className="btn btn-primary" disabled={askLoading}>
            {askLoading ? "Asking..." : "Ask"}
          </button>
        </form>
      </div>

      {/* Project Agent (Plan & Approve) */}
      <div className="card" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <div>
          <div style={{ fontWeight: 600, fontSize: 15 }}>Project Agent</div>
          <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
            Generates a plan before any write; executes with your permissions
          </div>
        </div>

        <form onSubmit={handlePlan} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
            <select
              className="select"
              value={agentProjectId}
              onChange={(e) => setAgentProjectId(e.target.value)}
            >
              <option value="">No specific project</option>
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
            <select
              className="select"
              value={agentTaskId}
              onChange={(e) => setAgentTaskId(e.target.value)}
            >
              <option value="">No specific task</option>
              {tasks.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.title}
                </option>
              ))}
            </select>
          </div>
          <div style={{ display: "flex", gap: 8 }}>
            <input
              className="input"
              placeholder='e.g. "Turn brief into 2 tasks and log 30m"'
              value={agentPrompt}
              onChange={(e) => setAgentPrompt(e.target.value)}
            />
            <button type="submit" className="btn btn-primary" disabled={agentLoading}>
              Plan
            </button>
          </div>
        </form>

        {activeRun && (
          <div
            style={{
              background: "var(--bg)",
              border: "1px solid var(--border)",
              borderRadius: 6,
              padding: 12,
              display: "flex",
              flexDirection: "column",
              gap: 10,
            }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
              <span style={{ fontSize: 12, color: "var(--text-muted)" }}>
                Run {activeRun.id.slice(0, 8)}
              </span>
              <span className={activeRun.status === "completed" ? "badge badge-white" : "badge"}>
                {activeRun.status}
              </span>
            </div>

            <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
              Planned Steps ({activeRun.plan_json.length}):
            </div>
            {activeRun.plan_json.map((step, i) => (
              <div
                key={i}
                style={{
                  fontSize: 12,
                  border: "1px solid var(--border)",
                  borderRadius: 4,
                  padding: 8,
                }}
              >
                <strong>{step.tool_name}</strong>{" "}
                <span style={{ color: "var(--text-muted)" }}>
                  {JSON.stringify(step.arguments)}
                </span>
              </div>
            ))}

            {activeRun.status === "pending_approval" && (
              <div style={{ display: "flex", gap: 8 }}>
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  disabled={agentLoading}
                  onClick={() => void handleApprove()}
                >
                  Approve &amp; Execute
                </button>
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={agentLoading}
                  onClick={() => void handleReject()}
                >
                  Reject
                </button>
              </div>
            )}

            {activeRun.trace_json.steps && activeRun.trace_json.steps.length > 0 && (
              <div style={{ borderTop: "1px solid var(--border)", paddingTop: 8 }}>
                <div style={{ fontSize: 12, color: "var(--text-muted)", marginBottom: 6 }}>
                  Execution Trace:
                </div>
                {activeRun.trace_json.steps.map((st) => (
                  <div key={st.step_index} style={{ fontSize: 12, marginBottom: 4 }}>
                    <span className="badge">{st.status}</span> {st.tool_name} —{" "}
                    <span style={{ color: "var(--text-muted)" }}>
                      {st.error || JSON.stringify(st.result)}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
