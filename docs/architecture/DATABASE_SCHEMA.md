# DATABASE SCHEMA SPECIFICATION — VOID

## Core schema ownership

Alembic revision `0012_core_schema` adopts the 18 Core tables previously created by application requests. It supports both fresh databases and the historical runtime-managed Chat, Discover, Research, OAuth, API-token, preference, Web Push and AI-usage tables. Legacy Discover rows keep a null workspace and remain personal. Existing chat read-receipt preferences are preserved and rows from schemas without the preference receive the existing default of true.

Apply and verify migrations before starting the API with a DML-only role. This adoption revision has no automatic SQL downgrade because adopted tables may contain data that predates the migration. Use a pre-upgrade backup for database rollback.

## Private registry

Revision `0013_app_registry` adds publisher ownership, stable application keys, immutable versions, workspace offers and installation consent. The PostgreSQL release trigger prevents updates and deletes, including accidental cascades. An installation references both its workspace/version offer and app/version pair through composite foreign keys. Downgrading this revision drops the registry tables and their data. [Registry ADR](../decisions/0009-private-app-registry-consent.md)

Revision `0014_app_lifecycle` adds size-bounded verified package bytes, one-way artifact revocation, installation revisions and transition records. It preserves existing metadata-only installations as pending verification with no effective grant. Registry rows prevent downgrading across 0014 once artifact or transition data exists. Use a pre-upgrade backup for a populated rollback. [Artifact and lifecycle ADR](../decisions/0010-verified-artifacts-installation-lifecycle.md)

Revision `0015_extension_storage` adds installation-scoped storage credentials, logical collections and JSONB records. Composite foreign keys preserve workspace, installation and collection ownership. Quotas use a canonical JSON byte count under the installation lock. Downgrade is blocked when records exist. [Storage ADR](../decisions/0011-installation-scoped-storage.md)

Revision `0016_host_storage` adds a server-selected context key to extension records and their pagination index. The original empty context remains the direct SDK partition. Workspace and project boards use separate values and still count toward the installation quota. Downgrade is blocked while hosted records exist.

Revision `0017_app_availability` permits a verified installation to be disabled while retaining its artifact and consent. Disable and enable advance the revision and add events. PostgreSQL stores whiteboards in existing extension record partitions. Downgrade requires a pre-upgrade backup once availability history exists.

Revision `0018_private_marketplace` adds workspace-specific submissions with a composite foreign key to the verified artifact digest. Approval records the reviewer and creates a workspace offer transactionally. Downgrade is limited to empty marketplace review history.

Revision `0019_developer_portal` adds `publisher_repositories`. Each link pins a verified GitHub numeric identity to a unique registry app ID and an owning publisher. Downgrade requires empty link history.

Revision `0020_github_build_provenance` adds `build_tree_sha` and `build_runner` to `marketplace_submissions`. Both fields are populated for a local build, alongside the existing repository ID, commit SHA and artifact digest. Existing uploads retain null build fields. Downgrade requires an empty build history.

Revision `0021_local_build_queue` adds `publisher_builds`, with a unique repository link, workspace and commit key. Its optional submission foreign key points to the result of successful builds. A unique, cascading `scheduled_jobs.publisher_build_id` joins each build to one queue entry that stores the status, attempts, lease and last error. Existing reminder jobs keep this field null. Downgrade requires an empty queue history.

Revision `0022_build_logs` adds `publisher_build_logs`, keyed by build, attempt and log position. The build foreign key cascades deletion and the position constraint limits each attempt to five entries. The queue can record a terminal `cancelled` state. Downgrade requires empty log and cancellation history.

Revision `0023_tool_invocations` adds `extension_tool_invocations`. It binds invocation IDs to a workspace and installation, records actor, release, revision and artifact evidence, and indexes successful calls by minute for transactional limits. The partial unique index bounds repeated rejection audit rows. Downgrade requires an empty invocation audit.

## 1. Schema Design Philosophy

The database follows a **strict hybrid relational architecture**:
1. **Core Entities** (`workspaces`, `users`, `projects`, `competitions`, `tasks`, `documents`, `branches`) are modeled with strongly typed relational columns, primary keys (UUIDv7 for time-ordered locality), explicit foreign keys, cascade rules, and check constraints.
2. **Dynamic Custom Properties** use a normalized definition table (`custom_field_definitions`) paired with typed storage tables and an auxiliary JSONB attribute index on parent rows for ultra-fast multi-field projection.
3. **Immutability & History**: Critical mutations (audit logs, branch revisions, document snapshots, submission states) use append-only records with SHA-256 content hashes.

---

## 2. Entity Relationship Diagram (ERD)

```mermaid
erDiagram
    users ||--o{ auth_identities : has
    users ||--o{ private_member_credentials : has
    workspaces ||--o{ workspace_memberships : contains
    users ||--o{ workspace_memberships : participates
    workspaces ||--o{ projects : contains
    workspaces ||--o{ competitions : contains
    workspaces ||--o{ custom_field_definitions : defines

    projects ||--o{ tasks : contains
    projects ||--o{ milestones : contains
    projects ||--o{ documents : owns
    projects ||--o{ resources : attaches
    projects ||--o{ branches : tracks

    competitions ||--o{ competition_tracks : defines
    competitions ||--o{ competition_rounds : schedules
    competitions ||--o{ competition_submissions : records
    competitions ||--o{ project_competition_relations : links
    projects ||--o{ project_competition_relations : linked_by

    tasks ||--o{ task_assignees : assigned
    tasks ||--o{ task_dependencies : requires
    tasks ||--o{ task_checklists : contains

    branches ||--o{ revisions : advances
    revisions ||--o{ revision_changes : includes
    branches ||--o{ merge_requests : proposes
    merge_requests ||--o{ merge_request_reviews : evaluated_by

    resource_access_grants }o--|| users : granted_to
    resource_access_grants ||--o{ permission_inheritance_sources : traced_to
```

---

## 3. Detailed Table Definitions & SQL DDL

### 3.1 Tenancy & Identity Tables

```sql
-- Core users (unified for standard & private members)
CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email VARCHAR(255) UNIQUE,
    display_name VARCHAR(100) NOT NULL,
    avatar_url TEXT,
    is_private_member BOOLEAN NOT NULL DEFAULT FALSE,
    scoped_workspace_id UUID, -- NULL for standard users; set for private members
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Authentication identities (OAuth providers & password logins)
CREATE TABLE auth_identities (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    provider VARCHAR(50) NOT NULL, -- 'google', 'github', 'email_password'
    provider_user_id VARCHAR(255) NOT NULL,
    password_hash VARCHAR(255), -- Argon2id hash for email/password
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(provider, provider_user_id)
);

-- Private member temporary invitation & credential control
CREATE TABLE private_member_credentials (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    workspace_id UUID NOT NULL, -- references workspaces(id)
    invitation_secret_hash VARCHAR(255) NOT NULL,
    temporary_password_hash VARCHAR(255),
    expires_at TIMESTAMPTZ NOT NULL,
    must_change_password BOOLEAN NOT NULL DEFAULT TRUE,
    created_by UUID NOT NULL REFERENCES users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Workspaces
CREATE TABLE workspaces (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(100) NOT NULL,
    slug VARCHAR(100) UNIQUE NOT NULL,
    description TEXT,
    owner_id UUID NOT NULL REFERENCES users(id),
    allow_private_members BOOLEAN NOT NULL DEFAULT TRUE,
    default_timezone VARCHAR(50) NOT NULL DEFAULT 'UTC',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Workspace memberships
CREATE TABLE workspace_memberships (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role VARCHAR(50) NOT NULL DEFAULT 'member', -- 'owner', 'admin', 'member', 'guest'
    joined_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(workspace_id, user_id)
);

-- Resource Access Grants (Explicit & Inherited)
CREATE TABLE resource_access_grants (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    resource_type VARCHAR(50) NOT NULL, -- 'project', 'competition', 'document'
    resource_id UUID NOT NULL,
    role VARCHAR(50) NOT NULL, -- 'maintainer', 'editor', 'contributor', 'reviewer', 'viewer'
    is_inherited BOOLEAN NOT NULL DEFAULT FALSE,
    granted_by UUID REFERENCES users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(user_id, resource_type, resource_id)
);

-- Permission Inheritance Lineage Tracking
CREATE TABLE permission_inheritance_sources (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    grant_id UUID NOT NULL REFERENCES resource_access_grants(id) ON DELETE CASCADE,
    source_resource_type VARCHAR(50) NOT NULL, -- e.g. 'competition'
    source_resource_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

### 3.2 Projects & Competitions

```sql
CREATE TABLE projects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    name VARCHAR(150) NOT NULL,
    slug VARCHAR(150) NOT NULL,
    short_description TEXT,
    purpose TEXT,
    status VARCHAR(50) NOT NULL DEFAULT 'planned', -- 'planned', 'active', 'paused', 'completed', 'archived'
    priority VARCHAR(50) NOT NULL DEFAULT 'medium', -- 'low', 'medium', 'high', 'urgent'
    progress_strategy VARCHAR(50) NOT NULL DEFAULT 'task_ratio', -- 'manual', 'task_ratio', 'weighted_effort', 'milestone'
    manual_progress_percent INT CHECK (manual_progress_percent BETWEEN 0 AND 100),
    collaboration_mode VARCHAR(50) NOT NULL DEFAULT 'direct', -- 'direct', 'review_required', 'branching', 'read_only'
    start_date DATE,
    target_date DATE,
    completed_at TIMESTAMPTZ,
    canonical_revision_id UUID, -- points to active main revision
    custom_field_values JSONB NOT NULL DEFAULT '{}'::jsonb,
    is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
    created_by UUID NOT NULL REFERENCES users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(workspace_id, slug)
);

CREATE TABLE competitions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    name VARCHAR(200) NOT NULL,
    slug VARCHAR(200) NOT NULL,
    organizer VARCHAR(150),
    official_website TEXT,
    registration_url TEXT,
    submission_url TEXT,
    status VARCHAR(50) NOT NULL DEFAULT 'discovered', -- 'discovered', 'registered', 'building', 'submitted', 'finalist', 'winner'
    format VARCHAR(20) NOT NULL DEFAULT 'online', -- 'online', 'offline', 'hybrid'
    location VARCHAR(150),
    timezone VARCHAR(50) NOT NULL DEFAULT 'UTC',
    registration_start_at TIMESTAMPTZ,
    registration_deadline TIMESTAMPTZ,
    competition_start_at TIMESTAMPTZ,
    competition_end_at TIMESTAMPTZ,
    submission_deadline TIMESTAMPTZ,
    results_announced_at TIMESTAMPTZ,
    rules_summary TEXT,
    judging_criteria TEXT,
    prize_pool TEXT,
    team_size_min INT DEFAULT 1,
    team_size_max INT DEFAULT 4,
    custom_field_values JSONB NOT NULL DEFAULT '{}'::jsonb,
    is_deleted BOOLEAN NOT NULL DEFAULT FALSE,
    created_by UUID NOT NULL REFERENCES users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(workspace_id, slug)
);

-- Relational link between Project and Competition
CREATE TABLE project_competition_relations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    competition_id UUID NOT NULL REFERENCES competitions(id) ON DELETE CASCADE,
    track_id UUID,
    inherit_permissions BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(project_id, competition_id)
);
```

### 3.3 Custom Properties & Dynamic Schemas

```sql
CREATE TABLE custom_field_definitions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    entity_type VARCHAR(50) NOT NULL, -- 'project', 'competition', 'task'
    name VARCHAR(100) NOT NULL,
    field_key VARCHAR(100) NOT NULL, -- machine-readable identifier
    field_type VARCHAR(50) NOT NULL, -- 'text', 'number', 'select', 'date', 'url', 'user', 'relation', 'formula'
    description TEXT,
    is_required BOOLEAN NOT NULL DEFAULT FALSE,
    default_value JSONB,
    validation_rules JSONB DEFAULT '{}'::jsonb,
    is_archived BOOLEAN NOT NULL DEFAULT FALSE,
    display_order INT NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(workspace_id, entity_type, field_key)
);

CREATE TABLE custom_field_options (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    field_definition_id UUID NOT NULL REFERENCES custom_field_definitions(id) ON DELETE CASCADE,
    label VARCHAR(100) NOT NULL,
    value VARCHAR(100) NOT NULL,
    color VARCHAR(20),
    display_order INT NOT NULL DEFAULT 0
);
```

### 3.4 Git-Inspired Branching & Three-Way Merging

```sql
CREATE TABLE branches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name VARCHAR(100) NOT NULL, -- e.g. 'architecture-v2', 'owner-draft'
    base_revision_id UUID NOT NULL, -- snapshot revision from which branch diverged
    head_revision_id UUID NOT NULL, -- current latest revision of the branch
    is_canonical BOOLEAN NOT NULL DEFAULT FALSE, -- TRUE only for 'main'
    status VARCHAR(30) NOT NULL DEFAULT 'active', -- 'active', 'merged', 'abandoned'
    created_by UUID NOT NULL REFERENCES users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(project_id, name)
);

CREATE TABLE revisions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    branch_id UUID NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
    parent_revision_id UUID REFERENCES revisions(id),
    revision_number INT NOT NULL,
    commit_message TEXT NOT NULL,
    content_hash VARCHAR(64) NOT NULL, -- SHA-256 of the structured state
    snapshot_state JSONB NOT NULL, -- Full materialized snapshot of branchable blocks & fields
    created_by UUID NOT NULL REFERENCES users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE merge_requests (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    source_branch_id UUID NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
    target_branch_id UUID NOT NULL REFERENCES branches(id) ON DELETE CASCADE,
    title VARCHAR(200) NOT NULL,
    description TEXT,
    base_revision_id UUID NOT NULL REFERENCES revisions(id),
    head_revision_id UUID NOT NULL REFERENCES revisions(id),
    status VARCHAR(30) NOT NULL DEFAULT 'open', -- 'open', 'merged', 'closed', 'conflicted'
    has_conflicts BOOLEAN NOT NULL DEFAULT FALSE,
    conflict_details JSONB,
    approval_policy VARCHAR(50) NOT NULL DEFAULT 'owner_only', -- 'owner_only', 'n_approvals', 'unanimous'
    required_approvals INT NOT NULL DEFAULT 1,
    created_by UUID NOT NULL REFERENCES users(id),
    merged_by UUID REFERENCES users(id),
    merged_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE merge_request_approvals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    merge_request_id UUID NOT NULL REFERENCES merge_requests(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    head_revision_id_at_approval UUID NOT NULL REFERENCES revisions(id), -- Invalidation check!
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE(merge_request_id, user_id)
);
```

### 3.5 Tasks, Dependencies & Checklists

```sql
CREATE TABLE tasks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    project_id UUID REFERENCES projects(id) ON DELETE SET NULL,
    competition_id UUID REFERENCES competitions(id) ON DELETE SET NULL,
    parent_task_id UUID REFERENCES tasks(id) ON DELETE CASCADE,
    title VARCHAR(255) NOT NULL,
    description TEXT,
    status VARCHAR(50) NOT NULL DEFAULT 'todo', -- 'backlog', 'todo', 'in_progress', 'blocked', 'review', 'done', 'cancelled'
    priority VARCHAR(50) NOT NULL DEFAULT 'medium',
    estimated_minutes INT,
    actual_minutes INT,
    due_date TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    sort_order INT NOT NULL DEFAULT 0,
    created_by UUID NOT NULL REFERENCES users(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE task_assignees (
    task_id UUID NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    PRIMARY KEY(task_id, user_id)
);

CREATE TABLE task_dependencies (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    dependent_task_id UUID NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    prerequisite_task_id UUID NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    dependency_type VARCHAR(30) NOT NULL DEFAULT 'blocks', -- 'blocks', 'depends_on', 'relates_to'
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (dependent_task_id <> prerequisite_task_id),
    UNIQUE(dependent_task_id, prerequisite_task_id)
);
```

### 3.6 Scheduling, Reminders & Notifications

```sql
CREATE TABLE reminders (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    resource_type VARCHAR(50) NOT NULL, -- 'task', 'competition', 'project', 'milestone'
    resource_id UUID NOT NULL,
    remind_at TIMESTAMPTZ NOT NULL,
    channel VARCHAR(30) NOT NULL DEFAULT 'all', -- 'in_app', 'web_push', 'email', 'all'
    status VARCHAR(30) NOT NULL DEFAULT 'pending', -- 'pending', 'sent', 'cancelled', 'failed'
    title VARCHAR(200) NOT NULL,
    description TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE scheduled_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    queue_name VARCHAR(50) NOT NULL DEFAULT 'default',
    job_type VARCHAR(100) NOT NULL, -- 'deliver_reminder', 'ingest_competition', 'check_deadlines'
    payload JSONB NOT NULL,
    scheduled_for TIMESTAMPTZ NOT NULL,
    attempts INT NOT NULL DEFAULT 0,
    max_attempts INT NOT NULL DEFAULT 5,
    status VARCHAR(30) NOT NULL DEFAULT 'queued', -- 'queued', 'running', 'completed', 'failed'
    last_error TEXT,
    locked_until TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_scheduled_jobs_poll ON scheduled_jobs(status, scheduled_for) WHERE status = 'queued';
```
