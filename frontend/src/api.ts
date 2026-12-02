const API_BASE = "http://127.0.0.1:8000/api/v1";

export type MembershipRole = "agency_admin" | "agency_member" | "client_user";
export type TaskStatus = "todo" | "in_progress" | "in_review" | "done";
export type TaskPriority = "low" | "medium" | "high";
export type VisibilityLevel = "internal" | "client_visible";
export type FileApprovalStatus = "pending" | "approved" | "needs_changes";

export interface AgencyOption {
  agency_id: string;
  agency_name: string;
  agency_slug: string;
  role: MembershipRole;
  client_id: string | null;
}

export interface LoginResponse {
  requires_agency_selection: boolean;
  agencies: AgencyOption[];
  access_token: string | null;
  token_type: string;
  agency_id: string | null;
  role: MembershipRole | null;
  client_id: string | null;
}

export interface ProjectItem {
  id: string;
  agency_id: string;
  client_id: string;
  name: string;
  description: string | null;
}

export interface TaskItem {
  id: string;
  agency_id: string;
  project_id: string;
  title: string;
  description: string | null;
  status: TaskStatus;
  priority: TaskPriority;
  visibility: VisibilityLevel;
  assignee_id: string | null;
  due_date: string | null;
}

export interface CommentItem {
  id: string;
  task_id: string;
  author_id: string;
  body: string;
  visibility: VisibilityLevel;
  created_at: string;
}

export interface TimeEntryItem {
  id: string;
  task_id: string;
  duration_minutes: number;
  note: string | null;
  logged_date: string;
}

export interface FileItem {
  id: string;
  task_id: string;
  filename: string;
  visibility: VisibilityLevel;
  approval_status: FileApprovalStatus;
  created_at: string;
}

export interface DashboardProjectItem {
  project_id: string;
  project_name: string;
  client_id: string;
  task_counts: Record<TaskStatus, number>;
  total_minutes_logged: number;
  total_hours_logged: number;
}

export interface CitationItem {
  source_type: "task" | "comment" | "file";
  source_id: string;
  snippet: string;
}

export interface AskResponse {
  session_id: string;
  answer: string;
  citations: CitationItem[];
  abstained: boolean;
}

export interface AgentRunItem {
  id: string;
  prompt: string;
  status: string;
  plan_json: { tool_name: string; arguments: Record<string, unknown> }[];
  trace_json: {
    steps?: {
      step_index: number;
      tool_name: string;
      status: string;
      result?: Record<string, unknown>;
      error?: string;
    }[];
  };
}

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  token?: string | null
): Promise<T> {
  const headers = new Headers(options.headers);
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (typeof data.detail === "string") {
        message = data.detail;
      }
    } catch {
      // Ignore non-JSON error responses.
    }
    throw new ApiError(message, res.status);
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return res.json() as Promise<T>;
}

export const api = {
  login(
    portal: "staff" | "client",
    email: string,
    password: string,
    agencySlug?: string
  ) {
    return request<LoginResponse>(`/auth/${portal}/login`, {
      method: "POST",
      body: JSON.stringify({
        email,
        password,
        agency_slug: agencySlug || null,
      }),
    });
  },

  getDashboard(token: string) {
    return request<DashboardProjectItem[]>("/dashboard", {}, token);
  },

  getProjects(token: string) {
    return request<ProjectItem[]>("/projects", {}, token);
  },

  getTasks(token: string, params?: { project_id?: string; q?: string }) {
    const query = new URLSearchParams();
    if (params?.project_id) query.set("project_id", params.project_id);
    if (params?.q) query.set("q", params.q);
    const suffix = query.toString() ? `?${query.toString()}` : "";
    return request<TaskItem[]>(`/tasks${suffix}`, {}, token);
  },

  createTask(
    token: string,
    payload: {
      project_id: string;
      title: string;
      description?: string;
      priority: TaskPriority;
      visibility: VisibilityLevel;
    }
  ) {
    return request<TaskItem>(
      "/tasks",
      { method: "POST", body: JSON.stringify(payload) },
      token
    );
  },

  updateTaskStatus(token: string, taskId: string, status: TaskStatus) {
    return request<TaskItem>(
      `/tasks/${taskId}`,
      { method: "PATCH", body: JSON.stringify({ status }) },
      token
    );
  },

  getComments(token: string, taskId: string) {
    return request<CommentItem[]>(`/tasks/${taskId}/comments`, {}, token);
  },

  addComment(
    token: string,
    taskId: string,
    body: string,
    visibility: VisibilityLevel
  ) {
    return request<CommentItem>(
      `/tasks/${taskId}/comments`,
      { method: "POST", body: JSON.stringify({ body, visibility }) },
      token
    );
  },

  getTimeEntries(token: string, taskId: string) {
    return request<TimeEntryItem[]>(`/tasks/${taskId}/time-entries`, {}, token);
  },

  logTime(
    token: string,
    taskId: string,
    durationMinutes: number,
    note: string,
    loggedDate: string
  ) {
    return request<TimeEntryItem>(
      `/tasks/${taskId}/time-entries`,
      {
        method: "POST",
        body: JSON.stringify({
          duration_minutes: durationMinutes,
          note: note || null,
          logged_date: loggedDate,
        }),
      },
      token
    );
  },

  getFiles(token: string, taskId: string) {
    return request<FileItem[]>(`/tasks/${taskId}/files`, {}, token);
  },

  uploadFile(
    token: string,
    taskId: string,
    file: File,
    visibility: VisibilityLevel
  ) {
    const form = new FormData();
    form.append("file", file);
    form.append("visibility", visibility);
    return request<FileItem>(
      `/tasks/${taskId}/files`,
      { method: "POST", body: form },
      token
    );
  },

  approveFile(
    token: string,
    fileId: string,
    approvalStatus: "approved" | "needs_changes"
  ) {
    return request<FileItem>(
      `/files/${fileId}/approval`,
      {
        method: "PATCH",
        body: JSON.stringify({ approval_status: approvalStatus }),
      },
      token
    );
  },

  askAI(token: string, question: string, sessionId?: string | null) {
    return request<AskResponse>(
      "/ai/ask",
      {
        method: "POST",
        body: JSON.stringify({ question, session_id: sessionId || null }),
      },
      token
    );
  },

  planAgent(
    token: string,
    prompt: string,
    projectId?: string,
    taskId?: string
  ) {
    return request<AgentRunItem>(
      "/ai/agent/plan",
      {
        method: "POST",
        body: JSON.stringify({
          prompt,
          project_id: projectId || null,
          task_id: taskId || null,
        }),
      },
      token
    );
  },

  approveAgentRun(token: string, runId: string) {
    return request<AgentRunItem>(
      `/ai/agent/${runId}/approve`,
      { method: "POST" },
      token
    );
  },

  rejectAgentRun(token: string, runId: string) {
    return request<AgentRunItem>(
      `/ai/agent/${runId}/reject`,
      { method: "POST" },
      token
    );
  },
};
