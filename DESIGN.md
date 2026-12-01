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
