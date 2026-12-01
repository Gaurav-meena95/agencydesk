# AgencyDesk — Part 1 Design Notes

## 1. Schema-Enforced Tenant Isolation (`FS-1`, `FS-EC-1`)
Tenant boundaries are locked inside PostgreSQL using composite unique keys `(agency_id, id)` on `clients`, `projects`, and `tasks`, paired with composite foreign keys `(agency_id, client_id)`, `(agency_id, project_id)`, and `(agency_id, task_id)` on all child tables (`memberships`, `invites`, `projects`, `project_members`, `tasks`, `comments`, `time_entries`, `files`). Because PostgreSQL enforces these composite FKs on every write, cross-tenant references are rejected at the database layer even if application code has a bug. At the API layer, every lookup filters by `ctx.agency_id` and returns `404 Not Found` for another tenant's ID so existence is never leaked.

## 2. Blocking Clients from Internal Content (`FS-2`, `FS-3`, `FS-5`, `FS-6`, `FS-EC-2`)
All read paths (lists, detail, search `?q=...`, status/priority filters, comments, files, and the `/dashboard` aggregation) share a single query-builder module (`backend/app/repositories/visibility.py`):
- `visible_projects_stmt(ctx)` restricts `agency_member` via `EXISTS` on `project_members` and `client_user` via `Project.client_id == ctx.client_id`.
- `visible_tasks_stmt(ctx)` restricts tasks to `visible_projects_stmt` and forces `Task.visibility == 'client_visible'` for `client_user`.
- `visible_comments_stmt(ctx)` and `visible_files_stmt(ctx)` require the parent task to be in `visible_tasks_stmt(ctx)` **and** enforce `visibility == 'client_visible'` for `client_user`, preventing `client_visible` comments/files on an `internal` task from ever leaking.

## 3. One Person Across Two Agencies (`FS-1`, `FS-EC-3`)
`users` stores a global identity with a case-insensitive unique index on `lower(email)`. `memberships` links `(user_id, agency_id)` with `role` and nullable `client_id` (enforced via check constraint: `client_user` requires non-null `client_id`; staff roles require `NULL`). Staff (`/auth/staff/login`) and client (`/auth/client/login`) login gates authenticate against portal-allowed roles and issue an agency-scoped JWT (`sub`, `agency_id`, `role`, `client_id`). `get_current_context()` re-validates `memberships.is_active == True` on every request.

## 4. Edge Case Highlight: Race-Safe Invites & Mid-Task Member Removal (`FS-EC-4`, `FS-EC-5`)
- **Invite Races (`FS-EC-4`):** A partial unique index `ix_invites_pending_agency_email` on `(agency_id, lower(email)) WHERE status = 'pending'` lets `POST /api/v1/invites` use PostgreSQL `INSERT ... ON CONFLICT DO UPDATE` to atomically refresh the token on resend without duplicates. `POST /api/v1/invites/accept` locks the invite row with `SELECT ... FOR UPDATE`, preventing concurrent double-accepts (`409 Conflict`).
- **Member Removed Mid-Task (`FS-EC-5`):** `DELETE /api/v1/members/{user_id}` runs in one transaction: it sets `memberships.is_active = False` (immediately invalidating active JWTs), deletes `project_members` for that agency, and sets `assignee_id = NULL` on open tasks (`status != 'done'`) while preserving completed task history and memberships in other agencies.

---

## Part 2 — AI Architecture

### 5. Authorization Inside Retrieval (`AI-1`, `AI-EC-1`, `AI-EC-3`)
`retrieve_authorized_chunks()` in `backend/app/services/rag_service.py` filters **inside** the `pgvector` SQL query *before* `ORDER BY embedding <=> :query LIMIT k` by scoping `DocumentChunk.agency_id == ctx.agency_id` and matching `(source_type, source_id)` against live `visible_tasks_stmt(ctx)`, `visible_comments_stmt(ctx)`, and `visible_files_stmt(ctx)`. Because authorization joins live Part 1 tables on every query, visibility flips (`client_visible` -> `internal`) apply immediately on the next query without re-indexing (`AI-EC-3`).

### 6. Chunking & Rejected Alternative
We split extracted text (tasks, comments, PDF, DOCX, Markdown) into ~500-character chunks with an 80-character overlap (`chunk_text()` in `ingestion_service.py`), preserving sentence boundaries across splits. **Rejected alternative:** Whole-document embedding without chunking — rejected because long PDFs/DOCX files dilute keyword/semantic signal into a single vector and exceed prompt context budgets when retrieved.

### 7. Agent Role Enforcement & Plan/Approve (`AI-2`, `AI-EC-5`, `AI-EC-6`)
The Project Agent never relies on prompt instructions for security. Every tool in `agent_tools.py` validates inputs with Pydantic and delegates directly to Part 1 services (`task_service`, `collaboration_service`) using the caller's `RequestContext` (blocking `client_user` writes with `403` and unassigned `agency_member` writes with `404`). Write plans pause in `pending_approval` and execute idempotently under `SELECT ... FOR UPDATE` (`AI-EC-6`).

### 8. Injection Defenses & One Attack They Wouldn't Stop (`AI-EC-4`)
Retrieved text is wrapped in `<retrieved_data>...</retrieved_data>` delimiters, treated strictly as untrusted data in `RAG_SYSTEM_PROMPT`, and citations are post-validated against retrieved source IDs (`AI-EC-7`), while writes require human approval. **Attack not stopped:** *Indirect social-engineering / semantic poisoning* inside an authorized `client_visible` comment or file (e.g., a client uploading a realistic-looking spec that misstates a deadline or requirement) — because it is valid visible data, retrieval will surface it and an inattentive staff user could approve a resulting agent plan.

### 9. Change That Most Improved Evals (`AI-3`)
Adding stopword filtering in embeddings paired with a strict cosine-distance abstention threshold (`MAX_COSINE_DISTANCE = 0.80`) and citation post-validation (`_validate_citations` forcing abstention if zero valid authorized citations remain) eliminated false-positive answers on out-of-scope and leak-probe queries, bringing `leak_count` to `0` and `abstention_accuracy` to `0.9`.

