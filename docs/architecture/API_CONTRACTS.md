# API CONTRACTS & ROUTE SPECIFICATION — VOID

This document describes Core API design. The [extension contract](EXTENSION_ARCHITECTURE.md) is versioned independently and includes a local validator and [private registry preview](EXTENSION_ARCHITECTURE.md#private-registry-preview). See the [platform audit](../state/PLATFORM_AUDIT.md) for differences between the Core specification and implementation.

## 1. API Standards & Conventions

- **Base URL**: `/api/v1`
- **Protocol**: HTTPS / RESTful JSON + Server-Sent Events (SSE) for realtime streams.
- **Authentication**: Bearer JWT in `Authorization` header OR HttpOnly Secure session cookies.
- **Standard Envelope**:
  ```json
  {
    "success": true,
    "data": { ... },
    "error": null,
    "meta": {
      "page": 1,
      "limit": 50,
      "total": 128
    }
  }
  ```
- **Standard Error Format**:
  ```json
  {
    "success": false,
    "data": null,
    "error": {
      "code": "PERMISSION_DENIED",
      "message": "User lacks required capability: project.update",
      "details": { "resource_id": "...", "required_capability": "project.update" }
    }
  }
  ```

---

## 2. Major Endpoint Groups

### 2.1 Authentication & Identity (`/api/v1/auth`)
- `POST /auth/register` — Standard email registration
- `POST /auth/login` — Standard login (returns tokens & session cookie)
- `POST /auth/oauth/{provider}/callback` — OAuth2 exchange (Google, GitHub)
- `POST /auth/private/activate` — Activate workspace-scoped private member credential
- `POST /auth/refresh` — Refresh expired access token
- `POST /auth/logout` — Revoke active session

### 2.2 Workspaces (`/api/v1/workspaces`)
- `GET /workspaces` — List workspaces current user belongs to
- `POST /workspaces` — Create new workspace
- `GET /workspaces/{workspace_id}` — Workspace details & settings
- `PATCH /workspaces/{workspace_id}` — Update workspace metadata/policies
- `GET /workspaces/{workspace_id}/members` — List members & roles
- `POST /workspaces/{workspace_id}/members/invite` — Standard member invitation
- `POST /workspaces/{workspace_id}/members/provision-private` — Provision private member credentials
- `DELETE /workspaces/{workspace_id}/members/{user_id}` — Revoke membership

### 2.3 Projects (`/api/v1/projects`)
- `GET /projects?workspace_id={id}` — List authorized projects (filtered by CapBAC)
- `POST /projects` — Create new project
- `GET /projects/{project_id}` — Full project detail with tabs and custom fields
- `PATCH /projects/{project_id}` — Update project metadata & status
- `DELETE /projects/{project_id}` — Soft-delete project
- `GET /projects/{project_id}/progress` — Calculate progress based on configured strategy

### 2.4 Tasks & Dependencies (`/api/v1/tasks`)
- `GET /tasks?project_id={id}&status={status}` — Query tasks with filtering/sorting
- `POST /tasks` — Create task
- `PATCH /tasks/{task_id}` — Update task (status, assignees, dates, priority)
- `DELETE /tasks/{task_id}` — Delete task
- `POST /tasks/{task_id}/dependencies` — Add task dependency (validates acyclic graph)
- `DELETE /tasks/{task_id}/dependencies/{dep_id}` — Remove task dependency

### 2.5 Competitions & Ingestion (`/api/v1/competitions`)
- `GET /competitions?workspace_id={id}` — List competitions
- `POST /competitions` — Create competition record
- `GET /competitions/{comp_id}` — Full competition detail (rounds, tracks, rules)
- `POST /competitions/ingest-url` — Trigger AI URL ingestion (returns async job_id)
- `GET /competitions/proposals/{proposal_id}` — Review staged AI extraction proposal
- `POST /competitions/proposals/{proposal_id}/apply` — Approve & commit AI proposal
- `POST /competitions/{comp_id}/freeze-submission` — Create immutable submission snapshot

### 2.6 Version Control & Merging (`/api/v1/projects/{project_id}/branches`)
- `GET /projects/{project_id}/branches` — List project branches
- `POST /projects/{project_id}/branches` — Create new branch from base revision
- `GET /projects/{project_id}/branches/{branch_id}/revisions` — Revision history
- `POST /projects/{project_id}/branches/{branch_id}/revisions` — Commit new revision
- `POST /projects/{project_id}/merge-requests` — Create Merge Request
- `GET /projects/{project_id}/merge-requests/{mr_id}/diff` — Compute 3-way visual diff
- `POST /projects/{project_id}/merge-requests/{mr_id}/reviews` — Submit review / approve
- `POST /projects/{project_id}/merge-requests/{mr_id}/merge` — Execute atomic 3-way merge

### 2.7 Scheduling & Notifications (`/api/v1/calendar`, `/api/v1/reminders`)
- `GET /calendar/events?start={date}&end={date}` — Unified projected calendar events
- `GET /calendar/intelligence/conflicts` — Warning list of overlapping deadlines/spikes
- `POST /reminders` — Schedule operational reminder
- `GET /notifications` — List in-app notifications
- `PATCH /notifications/{id}/read` — Mark notification read
- `GET /realtime/sse` — Server-Sent Events stream for real-time client updates
