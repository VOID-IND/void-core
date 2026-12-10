# AUTHORIZATION & ACCESS CONTROL SPECIFICATION — VOID

## 1. Centralized Authorization Architecture

VOID enforces a **Capability-Based Access Control (CapBAC)** model built on top of Workspace Roles and Resource Access Grants.

```mermaid
flowchart TD
    REQ["Incoming API Request"] --> AUTH["Auth Middleware (Resolves Subject User ID)"]
    AUTH --> WS_CHECK["Workspace Membership Check"]
    WS_CHECK --> ROLE_CAPS["Map Workspace Role to Capabilities"]
    ROLE_CAPS --> RES_CHECK{"Requires Resource Access?"}
    RES_CHECK -- No --> EVAL["Evaluate Capability Set"]
    RES_CHECK -- Yes --> RES_GRANT["Check Direct Resource Access Grant"]
    RES_GRANT --> INH_CHECK["Check Inherited Resource Grants (DAG Lineage)"]
    INH_CHECK --> MERGE_CAPS["Merge Direct + Inherited Capabilities"]
    MERGE_CAPS --> EVAL
    EVAL --> DECISION{"Is Action Capability Allowed?"}
    DECISION -- Yes --> DISPATCH["Dispatch to Route Controller"]
    DECISION -- No --> FORBIDDEN["403 Forbidden Response"]
```

---

## 2. Capabilities Matrix

Every internal action maps to a strictly typed, granular capability:

| Capability Identifier | Description | Applicable Roles |
| :--- | :--- | :--- |
| `workspace.read` | View workspace metadata and member roster | Owner, Admin, Member, Guest |
| `workspace.manage_members` | Invite, provision private members, alter roles | Owner, Admin |
| `workspace.settings` | Configure workspace policies, timezone, custom fields | Owner, Admin |
| `project.read` | Access project overview, tabs, canonical content | Maintainer, Editor, Contributor, Reviewer, Viewer |
| `project.update` | Modify project properties, status, milestones | Maintainer, Editor |
| `project.delete` | Soft-delete or archive project | Maintainer (Owner) |
| `task.create` | Add new tasks to project or competition | Maintainer, Editor, Contributor |
| `task.update` | Edit task details, status, priority, estimates | Maintainer, Editor, Contributor (Assignee) |
| `task.complete` | Mark task as completed or cancelled | Maintainer, Editor, Contributor (Assignee) |
| `branch.create` | Fork project into an isolated personal branch | Maintainer, Editor, Contributor |
| `branch.update` | Save revisions to an owned branch | Branch Author, Maintainer |
| `branch.review` | Submit review, approve or request changes | Assigned Reviewer, Maintainer |
| `branch.merge` | Execute 3-way merge into canonical branch | Maintainer |
| `competition.read` | View competition details, tracks, rules | Maintainer, Editor, Contributor, Viewer |
| `competition.update` | Edit competition properties and submissions | Maintainer, Editor |
| `ai.read` | Query AI assistant on authorized resource context | Viewer+ |
| `ai.propose_changes` | Generate AI-suggested fields, tasks, or summaries | Contributor+ |
| `ai.apply_changes` | Approve and commit AI proposals to canonical state | Editor, Maintainer |

---

## 3. Relational Permission Inheritance Model

### The NASA Space Apps Scenario
- User creates Hackathon: `NASA Space Apps 2026`.
- User invites collaborators: `Dev A`, `Dev B` to the hackathon with role `Contributor`.
- User creates Project: `AntarikXplorer` and links it to `NASA Space Apps 2026` with `inherit_permissions = TRUE`.
- Result: `Dev A` and `Dev B` automatically receive `project.read`, `task.create`, `task.update`, and `branch.create` on `AntarikXplorer`.
- Crucial Constraint: `Dev A` and `Dev B` have zero visibility into any other project in the workspace.

```mermaid
graph LR
    HACK["Competition: NASA Space Apps"] -- Linked Project Relation --> PRJ["Project: AntarikXplorer"]
    USER["User: Dev A (Member)"] -- Competition Grant: Contributor --> HACK
    USER -.->|Inherited Access (Traced)| PRJ
```

### Traceability & Provenance Implementation
When an inherited grant is established, a record is written to `permission_inheritance_sources`:
```
resource_access_grants:
  id: G-101
  user_id: Dev_A_UUID
  resource_type: 'project'
  resource_id: AntarikXplorer_UUID
  role: 'contributor'
  is_inherited: TRUE

permission_inheritance_sources:
  grant_id: G-101
  source_resource_type: 'competition'
  source_resource_id: NASA_Space_Apps_UUID
```

### Immediate Cascading Revocation Rules
1. **Unlinking**: If the relation between `NASA Space Apps` and `AntarikXplorer` is removed, the backend queries all grants having `source_resource_id = NASA_Space_Apps_UUID` and `resource_id = AntarikXplorer_UUID` and deletes them within the same transaction.
2. **Member Removal**: If `Dev A` is removed from `NASA Space Apps`, all grants where `grant_id` is rooted in `NASA_Space_Apps_UUID` are deleted.
3. **Independent Grant Retention**: If `Dev A` had also received a direct grant to `AntarikXplorer` (`is_inherited = FALSE`), that grant is completely untouched.

---

## 4. Query-Level Isolation & Leak Prevention

Declarative host routes validate the signed user session, workspace or project capability, installation scope and exact unrevoked artifact. Each request derives its board partition from the authorized workspace or project. A direct installation credential accesses the direct SDK partition only.

Extension storage authorization derives workspace and installation from a short-lived opaque credential, then checks the current installation revision, consented scope, token scope, expiry and artifact status. API callers cannot set a tenant identity in the record payload. Workspace managers issue and revoke credentials through the existing workspace settings capability. [Storage contract](../architecture/EXTENSION_ARCHITECTURE.md#installation-scoped-extension-storage)

The private registry applies workspace management capabilities to installation transitions and publisher ownership to artifact admission and revocation. Activation requires a verified artifact scoped through the workspace offer. Any added scope on update or rollback requires fresh consent bound to the exact manifest and artifact digests. The returned effective scope set is empty when the installation is pending or revoked or its artifact is revoked. [Lifecycle contract](../architecture/EXTENSION_ARCHITECTURE.md#package-verification-and-installation-lifecycle)

Core role resolution excludes workspace-scoped private users outside their issuing workspace even if a stale membership exists. Chat context queries require workspace access and a matching workspace-level capability or a resource grant scoped to that same workspace. Thread operations require both current workspace access and thread participation. Uploaded files can be accessed by their uploader or current participants of a thread that contains the file. Sending a stored attachment requires uploader ownership and a match with the thread workspace. Push recipients are checked against current workspace access.

To guarantee zero accidental discovery across Search, Global Calendar, Notifications, and API lists:
1. **Repository Security Clauses**: All SQL queries append an authorization filter:
   ```sql
   WHERE p.workspace_id = :workspace_id
     AND (
       :is_admin = TRUE OR
       EXISTS (
         SELECT 1 FROM resource_access_grants rag
         WHERE rag.user_id = :current_user_id
           AND rag.resource_type = 'project'
           AND rag.resource_id = p.id
       )
     )
   ```
2. **Global Search**: Search queries index entity tags and metadata against an access grant junction. Search tokens only return records where the subject's access grant exists.
3. **Signed Asset URLs**: Uploaded files on object storage are accessed exclusively through short-lived (5-minute) HMAC-signed URLs generated by the API after validating `resource.read`.
