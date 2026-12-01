import { useEffect, useState, type FormEvent } from "react";
import {
  api,
  type CommentItem,
  type FileItem,
  type MembershipRole,
  type TaskItem,
  type TaskStatus,
  type TimeEntryItem,
  type VisibilityLevel,
} from "../api";

interface TaskModalProps {
  token: string;
  role: MembershipRole;
  task: TaskItem;
  onClose: () => void;
  onUpdated: () => void;
}

export function TaskModal({
  token,
  role,
  task,
  onClose,
  onUpdated,
}: TaskModalProps) {
  const isStaff = role === "agency_admin" || role === "agency_member";
  const [comments, setComments] = useState<CommentItem[]>([]);
  const [timeEntries, setTimeEntries] = useState<TimeEntryItem[]>([]);
  const [files, setFiles] = useState<FileItem[]>([]);
  const [commentBody, setCommentBody] = useState("");
  const [commentVis, setCommentVis] = useState<VisibilityLevel>("client_visible");
  const [minutes, setMinutes] = useState("30");
  const [timeNote, setTimeNote] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [fileVis, setFileVis] = useState<VisibilityLevel>("client_visible");
  const [error, setError] = useState<string | null>(null);

  async function loadDetails() {
    try {
      const [c, f] = await Promise.all([
        api.getComments(token, task.id),
        api.getFiles(token, task.id),
      ]);
      setComments(c);
      setFiles(f);
      if (isStaff) {
        setTimeEntries(await api.getTimeEntries(token, task.id));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load task details");
    }
  }

  useEffect(() => {
    void loadDetails();
  }, [task.id]);

  async function handleStatusChange(nextStatus: TaskStatus) {
    setError(null);
    try {
      await api.updateTaskStatus(token, task.id, nextStatus);
      onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update status");
    }
  }

  async function handleAddComment(e: FormEvent) {
    e.preventDefault();
    if (!commentBody.trim()) return;
    setError(null);
    try {
      await api.addComment(
        token,
        task.id,
        commentBody,
        isStaff ? commentVis : "client_visible"
      );
      setCommentBody("");
      await loadDetails();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add comment");
    }
  }

  async function handleLogTime(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const today = new Date().toISOString().slice(0, 10);
      await api.logTime(token, task.id, Number(minutes), timeNote, today);
      setTimeNote("");
      await loadDetails();
      onUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to log time");
    }
  }

  async function handleUpload(e: FormEvent) {
    e.preventDefault();
    if (!selectedFile) return;
    setError(null);
    try {
      await api.uploadFile(token, task.id, selectedFile, fileVis);
      setSelectedFile(null);
      await loadDetails();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    }
  }

  async function handleApproval(fileId: string, status: "approved" | "needs_changes") {
    setError(null);
    try {
      await api.approveFile(token, fileId, status);
      await loadDetails();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update approval");
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-panel" onClick={(e) => e.stopPropagation()}>
        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "flex-start",
            gap: 12,
            marginBottom: 16,
          }}
        >
          <div>
            <div style={{ display: "flex", gap: 8, marginBottom: 6 }}>
              <span className="badge">{task.priority}</span>
              <span className={task.visibility === "client_visible" ? "badge badge-white" : "badge"}>
                {task.visibility}
              </span>
            </div>
            <h2 style={{ margin: 0, fontSize: 18 }}>{task.title}</h2>
          </div>
          <button type="button" className="btn btn-sm" onClick={onClose}>
            Close
          </button>
        </div>

        {task.description && (
          <p style={{ color: "var(--text-muted)", fontSize: 14, marginTop: 0 }}>
            {task.description}
          </p>
        )}

        {error && (
          <div className="error-box" style={{ marginBottom: 14 }}>
            {error}
          </div>
        )}

        <div style={{ marginBottom: 20 }}>
          <label className="label">Status</label>
          {isStaff ? (
            <select
              className="select"
              value={task.status}
              onChange={(e) => void handleStatusChange(e.target.value as TaskStatus)}
              style={{ maxWidth: 220 }}
            >
              <option value="todo">To Do</option>
              <option value="in_progress">In Progress</option>
              <option value="in_review">In Review</option>
              <option value="done">Done</option>
            </select>
          ) : (
            <span className="badge">{task.status}</span>
          )}
        </div>

        {/* Comments (FS-2, FS-3) */}
        <div style={{ borderTop: "1px solid var(--border)", paddingTop: 16, marginBottom: 20 }}>
          <h3 style={{ fontSize: 14, margin: "0 0 10px 0" }}>Comments ({comments.length})</h3>
          <div style={{ display: "flex", flexDirection: "column", gap: 8, marginBottom: 12 }}>
            {comments.map((c) => (
              <div
                key={c.id}
                style={{
                  background: "var(--bg)",
                  border: "1px solid var(--border)",
                  borderRadius: 6,
                  padding: 10,
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", marginBottom: 4 }}>
                  <span className="badge">{c.visibility}</span>
                  <span style={{ fontSize: 11, color: "var(--text-subtle)" }}>
                    {new Date(c.created_at).toLocaleString()}
                  </span>
                </div>
                <div style={{ fontSize: 13 }}>{c.body}</div>
              </div>
            ))}
          </div>
          <form onSubmit={handleAddComment} style={{ display: "flex", gap: 8 }}>
            <input
              className="input"
              placeholder="Write a comment..."
              value={commentBody}
              onChange={(e) => setCommentBody(e.target.value)}
            />
            {isStaff && (
              <select
                className="select"
                value={commentVis}
                onChange={(e) => setCommentVis(e.target.value as VisibilityLevel)}
                style={{ width: 150 }}
              >
                <option value="client_visible">client_visible</option>
                <option value="internal">internal</option>
              </select>
            )}
            <button type="submit" className="btn btn-primary">
              Post
            </button>
          </form>
        </div>

        {/* Files & Client Approval (FS-5) */}
        <div style={{ borderTop: "1px solid var(--border)", paddingTop: 16, marginBottom: 20 }}>
          <h3 style={{ fontSize: 14, margin: "0 0 10px 0" }}>Files ({files.length})</h3>
          <div style={{ display: "flex", flexDirection: "column", gap: 8, marginBottom: 12 }}>
            {files.map((f) => (
              <div
                key={f.id}
                style={{
                  background: "var(--bg)",
                  border: "1px solid var(--border)",
                  borderRadius: 6,
                  padding: 10,
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  gap: 8,
                }}
              >
                <div>
                  <div style={{ fontSize: 13, fontWeight: 500 }}>{f.filename}</div>
                  <div style={{ display: "flex", gap: 6, marginTop: 4 }}>
                    <span className="badge">{f.visibility}</span>
                    <span className={f.approval_status === "approved" ? "badge badge-white" : "badge"}>
                      {f.approval_status}
                    </span>
                  </div>
                </div>
                {role === "client_user" && (
                  <div style={{ display: "flex", gap: 6 }}>
                    <button
                      type="button"
                      className="btn btn-sm btn-primary"
                      onClick={() => void handleApproval(f.id, "approved")}
                    >
                      Approve
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => void handleApproval(f.id, "needs_changes")}
                    >
                      Needs Changes
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
          {isStaff && (
            <form onSubmit={handleUpload} style={{ display: "flex", gap: 8, alignItems: "center" }}>
              <input
                type="file"
                onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
                style={{ fontSize: 12, color: "var(--text-muted)" }}
              />
              <select
                className="select"
                value={fileVis}
                onChange={(e) => setFileVis(e.target.value as VisibilityLevel)}
                style={{ width: 150 }}
              >
                <option value="client_visible">client_visible</option>
                <option value="internal">internal</option>
              </select>
              <button type="submit" className="btn" disabled={!selectedFile}>
                Upload
              </button>
            </form>
          )}
        </div>

        {/* Time Tracking (FS-4, Staff Only) */}
        {isStaff && (
          <div style={{ borderTop: "1px solid var(--border)", paddingTop: 16 }}>
            <h3 style={{ fontSize: 14, margin: "0 0 10px 0" }}>
              Time Entries ({timeEntries.reduce((acc, t) => acc + t.duration_minutes, 0)}m)
            </h3>
            <div style={{ display: "flex", flexDirection: "column", gap: 6, marginBottom: 12 }}>
              {timeEntries.map((te) => (
                <div
                  key={te.id}
                  style={{
                    fontSize: 13,
                    color: "var(--text-muted)",
                    display: "flex",
                    justifyContent: "space-between",
                  }}
                >
                  <span>{te.note || "Logged work"}</span>
                  <span>
                    {te.duration_minutes}m ({te.logged_date})
                  </span>
                </div>
              ))}
            </div>
            <form onSubmit={handleLogTime} style={{ display: "flex", gap: 8 }}>
              <input
                className="input"
                type="number"
                min={1}
                value={minutes}
                onChange={(e) => setMinutes(e.target.value)}
                style={{ width: 90 }}
              />
              <input
                className="input"
                placeholder="Work note..."
                value={timeNote}
                onChange={(e) => setTimeNote(e.target.value)}
              />
              <button type="submit" className="btn">
                Log Time
              </button>
            </form>
          </div>
        )}
      </div>
    </div>
  );
}
