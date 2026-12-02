import { useEffect, useState, type FormEvent } from "react";
import {
  ApiError,
  api,
  type DashboardProjectItem,
  type MembershipRole,
  type ProjectItem,
  type TaskItem,
  type TaskPriority,
  type TaskStatus,
  type VisibilityLevel,
} from "./api";
import { AuthScreen } from "./components/AuthScreen";
import { AIPanel } from "./components/AIPanel";
import { TaskModal } from "./components/TaskModal";

interface SessionState {
  token: string;
  role: MembershipRole;
  email: string;
  agencyId: string;
}

const SESSION_STORAGE_KEY = "agencydesk_session";
const VALID_ROLES: readonly MembershipRole[] = ["agency_admin", "agency_member", "client_user"];

function loadStoredSession(): SessionState | null {
  try {
    const raw = localStorage.getItem(SESSION_STORAGE_KEY);
    if (!raw) return null;
    const parsed: unknown = JSON.parse(raw);
    if (
      typeof parsed === "object" &&
      parsed !== null &&
      "token" in parsed &&
      "role" in parsed &&
      "email" in parsed &&
      "agencyId" in parsed &&
      typeof parsed.token === "string" &&
      parsed.token.length > 0 &&
      typeof parsed.email === "string" &&
      parsed.email.length > 0 &&
      typeof parsed.agencyId === "string" &&
      parsed.agencyId.length > 0 &&
      typeof parsed.role === "string" &&
      VALID_ROLES.includes(parsed.role as MembershipRole)
    ) {
      return {
        token: parsed.token,
        role: parsed.role as MembershipRole,
        email: parsed.email,
        agencyId: parsed.agencyId,
      };
    }
    localStorage.removeItem(SESSION_STORAGE_KEY);
  } catch {
    localStorage.removeItem(SESSION_STORAGE_KEY);
  }
  return null;
}

const COLUMNS: { key: TaskStatus; label: string }[] = [
  { key: "todo", label: "To Do" },
  { key: "in_progress", label: "In Progress" },
  { key: "in_review", label: "In Review" },
  { key: "done", label: "Done" },
];

export default function App() {
  const [session, setSession] = useState<SessionState | null>(loadStoredSession);
  const [dashboard, setDashboard] = useState<DashboardProjectItem[]>([]);
  const [projects, setProjects] = useState<ProjectItem[]>([]);
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<string>("");
  const [searchQuery, setSearchQuery] = useState("");
  const [activeTask, setActiveTask] = useState<TaskItem | null>(null);
  const [activeTab, setActiveTab] = useState<"board" | "ai">("board");
  const [error, setError] = useState<string | null>(null);

  // New task form (staff only)
  const [newTitle, setNewTitle] = useState("");
  const [newProjectId, setNewProjectId] = useState("");
  const [newPriority, setNewPriority] = useState<TaskPriority>("medium");
  const [newVisibility, setNewVisibility] = useState<VisibilityLevel>("internal");

  async function refreshWorkspace(currentSession: SessionState, q = searchQuery, projId = selectedProjectId) {
    setError(null);
    try {
      const [dashData, projData, taskData] = await Promise.all([
        api.getDashboard(currentSession.token),
        api.getProjects(currentSession.token),
        api.getTasks(currentSession.token, {
          project_id: projId || undefined,
          q: q || undefined,
        }),
      ]);
      setDashboard(dashData);
      setProjects(projData);
      setTasks(taskData);
      if (!newProjectId && projData.length > 0) {
        setNewProjectId(projData[0].id);
      }
      if (activeTask) {
        const updated = taskData.find((t) => t.id === activeTask.id) ?? null;
        setActiveTask(updated);
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setSession(null);
        setActiveTask(null);
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to load workspace");
    }
  }

  useEffect(() => {
    try {
      if (session) {
        localStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(session));
      } else {
        localStorage.removeItem(SESSION_STORAGE_KEY);
      }
    } catch {
      // Ignore storage errors (e.g. private browsing quota restrictions).
    }
  }, [session]);

  useEffect(() => {
    if (session) {
      void refreshWorkspace(session);
    }
  }, [session, selectedProjectId]);

  if (!session) {
    return <AuthScreen onAuthenticated={setSession} />;
  }

  const isStaff = session.role === "agency_admin" || session.role === "agency_member";

  async function handleCreateTask(e: FormEvent) {
    e.preventDefault();
    if (!session || !newTitle.trim() || !newProjectId) return;
    setError(null);
    try {
      await api.createTask(session.token, {
        project_id: newProjectId,
        title: newTitle,
        priority: newPriority,
        visibility: newVisibility,
      });
      setNewTitle("");
      await refreshWorkspace(session);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create task");
    }
  }

  function handleSearch(e: FormEvent) {
    e.preventDefault();
    if (session) {
      void refreshWorkspace(session, searchQuery, selectedProjectId);
    }
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <span>AgencyDesk</span>
          <span className={session.role === "client_user" ? "badge badge-white" : "badge"}>
            {session.role}
          </span>
          <div style={{ display: "flex", gap: 6, marginLeft: 12 }}>
            <button
              type="button"
              className={`btn btn-sm ${activeTab === "board" ? "btn-primary" : ""}`}
              onClick={() => setActiveTab("board")}
            >
              Board
            </button>
            <button
              type="button"
              className={`btn btn-sm ${activeTab === "ai" ? "btn-primary" : ""}`}
              onClick={() => setActiveTab("ai")}
            >
              AI Assistant
            </button>
          </div>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          <span style={{ fontSize: 13, color: "var(--text-muted)" }}>{session.email}</span>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => {
              setSession(null);
              setActiveTask(null);
            }}
          >
            Sign out
          </button>
        </div>
      </header>

      <main className="container">
        {error && (
          <div className="error-box" style={{ marginBottom: 16 }}>
            {error}
          </div>
        )}

        {activeTab === "ai" ? (
          <AIPanel
            token={session.token}
            projects={projects}
            tasks={tasks}
            onWorkspaceChanged={() => void refreshWorkspace(session)}
          />
        ) : (
          <>
            {/* Scoped Dashboard (FS-6) */}
            <div className="grid-stats">
              {dashboard.map((item) => (
                <div key={item.project_id} className="card">
                  <div style={{ fontWeight: 600, fontSize: 15, marginBottom: 8 }}>
                    {item.project_name}
                  </div>
                  <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 10 }}>
                    <span className="badge">todo: {item.task_counts.todo}</span>
                    <span className="badge">in_progress: {item.task_counts.in_progress}</span>
                    <span className="badge">in_review: {item.task_counts.in_review}</span>
                    <span className="badge">done: {item.task_counts.done}</span>
                  </div>
                  <div style={{ fontSize: 12, color: "var(--text-muted)" }}>
                    Logged time: <strong style={{ color: "var(--white)" }}>{item.total_hours_logged} hrs</strong> ({item.total_minutes_logged}m)
                  </div>
                </div>
              ))}
            </div>

            {/* Filters & Search (FS-2, FS-3) */}
            <div
              className="card"
              style={{
                marginBottom: 20,
                display: "flex",
                flexWrap: "wrap",
                gap: 12,
                alignItems: "center",
                justifyContent: "space-between",
              }}
            >
              <form onSubmit={handleSearch} style={{ display: "flex", gap: 8, flex: 1, minWidth: 260 }}>
                <select
                  className="select"
                  value={selectedProjectId}
                  onChange={(e) => setSelectedProjectId(e.target.value)}
                  style={{ maxWidth: 220 }}
                >
                  <option value="">All visible projects</option>
                  {projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
                <input
                  className="input"
                  placeholder="Search tasks..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                />
                <button type="submit" className="btn">
                  Search
                </button>
              </form>

              {isStaff && projects.length > 0 && (
                <form onSubmit={handleCreateTask} style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                  <select
                    className="select"
                    value={newProjectId}
                    onChange={(e) => setNewProjectId(e.target.value)}
                    style={{ width: 170 }}
                  >
                    {projects.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                  <input
                    className="input"
                    placeholder="New task title..."
                    value={newTitle}
                    onChange={(e) => setNewTitle(e.target.value)}
                    style={{ width: 190 }}
                  />
                  <select
                    className="select"
                    value={newPriority}
                    onChange={(e) => setNewPriority(e.target.value as TaskPriority)}
                    style={{ width: 110 }}
                  >
                    <option value="low">low</option>
                    <option value="medium">medium</option>
                    <option value="high">high</option>
                  </select>
                  <select
                    className="select"
                    value={newVisibility}
                    onChange={(e) => setNewVisibility(e.target.value as VisibilityLevel)}
                    style={{ width: 140 }}
                  >
                    <option value="internal">internal</option>
                    <option value="client_visible">client_visible</option>
                  </select>
                  <button type="submit" className="btn btn-primary">
                    + Add Task
                  </button>
                </form>
              )}
            </div>

            {/* Kanban Board */}
            <div className="board">
              {COLUMNS.map((col) => {
                const colTasks = tasks.filter((t) => t.status === col.key);
                return (
                  <div key={col.key} className="board-col">
                    <div className="board-col-header">
                      <span>{col.label}</span>
                      <span>{colTasks.length}</span>
                    </div>
                    {colTasks.map((task) => (
                      <div
                        key={task.id}
                        className="task-card"
                        onClick={() => setActiveTask(task)}
                      >
                        <div style={{ fontWeight: 500, fontSize: 14, marginBottom: 8 }}>
                          {task.title}
                        </div>
                        <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                          <span className="badge">{task.priority}</span>
                          <span className={task.visibility === "client_visible" ? "badge badge-white" : "badge"}>
                            {task.visibility}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                );
              })}
            </div>
          </>
        )}
      </main>

      {activeTask && (
        <TaskModal
          token={session.token}
          role={session.role}
          task={activeTask}
          onClose={() => setActiveTask(null)}
          onUpdated={() => void refreshWorkspace(session)}
        />
      )}
    </div>
  );
}
