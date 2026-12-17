# FEATURE MATRIX & REQUIREMENT TRACEABILITY — VOID

**Local platform 1.2 candidate** · Core migrations 0035–0037, SDK 0.2.0, reviewed actions, storage commands, Lattice projections and host capabilities. See the [compatibility matrix](../state/PLATFORM_V2.md) and [migration guide](../architecture/PLATFORM_API_1_2.md). Keep production and published versions separate. Workers, split bundles, presence and UTF-8 accounting remain designs.

## Requirement Status Legend
- `Proposed`: Requirement defined.
- `Approved`: Requirement approved by architect.
- `Planned`: Scheduled in roadmap phase.
- `In Progress`: Currently undergoing active development.
- `Implemented`: Code written and passing unit tests.
- `Verified`: Fully verified via integration/E2E test or visual browser inspection.

---

## Traceability Matrix

| Req ID | Domain | Specification File | Status | DB Tables | API Routes | Target Phase |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **DESIGN-WEB-02** | Responsive public site, accounts and dashboard | `docs/architecture/PUBLIC_WEBSITE_ARCHITECTURE.md` | `Implemented` | None added | Existing APIs | Local preview |
| **AUTH-001** | Standard Auth (OAuth/Email) | `docs/security/AUTHENTICATION.md` | `Implemented` | `users`, `auth_identities` | `/v1/auth/login`, `/register` | Phase 0/1 |
| **AUTH-002** | Workspace-Scoped Private Identities | `docs/security/AUTHENTICATION.md` | `Implemented` | `private_member_credentials` | `/v1/auth/private/activate` | Phase 0/1 |
| **PERM-001** | Capability-Based Access (CapBAC) | `docs/security/AUTHORIZATION.md` | `Implemented` | `resource_access_grants` | FastAPI Dependency | Phase 0/1 |
| **PERM-002** | DAG Permission Inheritance Lineage | `docs/security/AUTHORIZATION.md` | `Implemented` | `permission_inheritance_sources`| AuthorizationService | Phase 0/1 |
| **WS-001** | Workspace Tenancy & Roles | `docs/features/WORKSPACES.md` | `Implemented` | `workspaces`, `workspace_memberships`| `/v1/workspaces` | Phase 1 |
| **PROJ-001** | First-Class Projects & Tabs | `docs/features/PROJECTS.md` | `Implemented` | `projects`, `resources` | `/v1/projects` | Phase 1 |
| **PROJ-002** | Mathematical Progress Calculation | `docs/features/PROJECTS.md` | `Implemented` | `projects` | `/v1/projects/{id}/progress` | Phase 1 |
| **PROP-001** | Dynamic Custom Properties (Hybrid) | `docs/features/CUSTOM_PROPERTIES.md`| `Planned` | `custom_field_definitions` | `/v1/custom-fields` | Phase 1/6 |
| **PROP-002** | Sandboxed Safe Formulas (simpleeval)| `docs/features/CUSTOM_PROPERTIES.md`| `Planned` | `custom_field_definitions` | `/v1/custom-fields/eval` | Phase 6 |
| **TSK-001** | Tasks with Typed Dependencies (DAG) | `docs/features/TASKS.md` | `Implemented` | `tasks`, `task_dependencies` | `/v1/tasks` | Phase 1 |
| **TSK-002** | Multi-View Task Synchronization | `docs/features/TASKS.md` | `Planned` | `tasks` | `/v1/tasks` | Phase 1/6 |
| **COMP-001** | Hackathon Lifecycles & Rounds | `docs/features/HACKATHONS.md` | `Implemented` | `competitions`, `rounds` | `/v1/competitions` | Phase 2 |
| **COMP-002** | Frozen Submission Snapshots | `docs/features/HACKATHONS.md` | `Implemented` | `competition_submissions` | `/v1/competitions/{id}/submissions`| Phase 2 |
| **AI-001** | Multi-Tier Scraper & SSRF Guard | `docs/features/AI_INGESTION.md` | `In Progress` | `source_records` | `/v1/competitions/ingest-url`| Phase 4 |
| **AI-002** | Staged Proposal Diff Preview | `docs/features/AI_INGESTION.md` | `Implemented` | `extracted_facts` | `/v1/competitions/proposals` | Phase 4 |
| **BRANCH-001**| Materialized Revisions & Snapshots | `docs/features/BRANCHING.md` | `Planned` | `branches`, `revisions` | `/v1/projects/{id}/branches` | Phase 5 |
| **BRANCH-002**| Three-Way Merging & Advisory Locks | `docs/features/BRANCHING.md` | `Planned` | `merge_requests` | `/v1/projects/{id}/merge` | Phase 5 |
| **CAL-001** | Unified Projected Calendar | `docs/features/REMINDERS.md` | `Implemented` | `calendar_events` | `/v1/calendar/events` | Phase 3 |
| **REM-001** | PostgreSQL-Backed Job Queue | `docs/features/REMINDERS.md` | `Implemented` | `scheduled_jobs`, `reminders`| Worker Daemon | Phase 3 |
| **DESIGN-001**| Monochromatic Linear-Style UI | `docs/design/DESIGN_SYSTEM.md` | `Verified` | Tailwind Tokens, Radix UI | Client UI & Homepage | All Phases |
| **DOC-001** | Centralized Markdown, Tiptap, KaTeX, Mermaid & Sanitization | `docs/features/MARKDOWN_AND_RESEARCH.md` | `Verified` | `researches` (JSONB `pages`) | `/v1/researches`, `/api/v1/mcp` | Phase 1+ |
| **SEC-001** | STRIDE Threat Hardening & RLS | `docs/security/THREAT_MODEL.md` | `In Progress` | All Tables | Backend Security Engine | All Phases |
| **EXT-001** | Declarative application manifest v1 and local validation | `docs/architecture/EXTENSION_ARCHITECTURE.md` | `Implemented` | — | Local CLI and server-side validator | Platform Phase 2 |
| **DB-001** | Alembic ownership of Core schema | `docs/architecture/DATABASE_SCHEMA.md` | `Verified` | Runtime-managed Core tables | Alembic revision 0012 | Platform foundation |
| **PERM-003** | Two-workspace isolation for Core project, search, MCP and chat paths | `docs/security/AUTHORIZATION.md` | `Verified` | Memberships, grants, chat | REST and MCP integration tests | Platform foundation |
| **EXT-002** | Publisher ownership, immutable app versions and initial workspace consent | `docs/architecture/EXTENSION_ARCHITECTURE.md` | `Verified` | Publishers, apps, releases, offers and installations | Private registry REST API | Platform Phase 3 |
| **EXT-003** | Verified packages, installation updates, consent escalation, revocation and rollback | `docs/architecture/EXTENSION_ARCHITECTURE.md` | `Verified` | Artifacts, installations and lifecycle events | Private registry REST API | Platform Phase 3/15 |
| **EXT-004** | Scoped storage credentials, schema validation, quotas and cursor pagination | `docs/architecture/EXTENSION_ARCHITECTURE.md` | `Verified` | Extension storage credentials, collections and records | Private registry and extension storage REST APIs | Platform Phase 4/5 |
| **EXT-005** | Declarative workspace and project modules with VDK and ORBIT Canvas | `docs/architecture/EXTENSION_ARCHITECTURE.md` | `Verified` | Hosted extension record partitions | Declarative host REST API and workspace/project UI | Platform Phase 6/8 |
| **EXT-006** | Local workspace catalog, installation consent, whiteboard lifecycle and Core continuity | `docs/architecture/EXTENSION_ARCHITECTURE.md` | `Verified` | Private offers, installation events and extension records | Catalog UI, VDK and Chrome lifecycle smoke | Platform Phase 6/8 |
| **EXT-007** | Sandboxed workspace UI with revision-bound storage and revocation | `docs/decisions/0014-sandbox-worker-ui.md` | `Verified` | Existing installation and extension record partitions | Sandbox frame, worker and human-authorized storage APIs | Platform Phase 6/8/14 |
| **EXT-008** | Source-verified GitHub publisher submissions and independent workspace review | `docs/decisions/0015-private-marketplace-review.md` | `Verified` | Marketplace submissions, verified artifacts and private offers | VDK, marketplace REST and workspace review UI | Platform Phase 7 |
| **EXT-009** | Publisher onboarding, GitHub repository links and developer release dashboard | `docs/decisions/0016-developer-portal-repository-links.md` | `Verified` | Publisher repository links and private submissions | Local developer portal and Chrome lifecycle | Platform Phase 7 |
| **EXT-010** | Local isolated VDK builds from linked GitHub commits with artifact provenance and review | `docs/decisions/0017-local-github-vdk-builds.md` | `Verified` | Commit and tree identity, artifact SHA-256 and independent review | Local build API and developer portal | Platform Phase 7 |
| **EXT-011** | Durable local build queue with status, errors, retry and deduplication | `docs/decisions/0018-local-github-build-queue.md` | `Verified` | Transactional enqueue, leased worker claims and atomic publication | Developer portal builds, PostgreSQL and Chrome checks | Platform Phase 7 |
| **EXT-012** | Per-attempt build logs and publisher cancellation | `docs/decisions/0019-local-build-logs-and-cancellation.md` | `Verified` | Bounded logs, scoped cancellation and worker interruption | Developer portal builds, PostgreSQL and Chrome checks | Platform Phase 7 |
| **EXT-013** | Hosted marketplace, developer portal and independent build worker | `docs/decisions/0020-hosted-extension-platform.md` | `Implemented` | HTTPS deployment gates and hosted queue isolation | Vercel API, web and daemon deployment | Platform Phase 7 |
| **EXT-014** | Discover workspace app tools with current consent and verified artifact binding | `docs/decisions/0021-workspace-tool-discovery.md` | `Verified` | Current installation and lifecycle event | Extension host REST and Core MCP discovery | Platform Phase 8 |
| **EXT-015** | Invoke workspace app tools with consent rechecks, usage limits and audit | `docs/decisions/0022-workspace-tool-invocation.md` | `Verified` | Pinned artifact and transactional invocation audit | Extension host REST and Core MCP invocation | Platform Phase 8 |
| **EXT-016** | Discover and search consented extension knowledge with source provenance | `docs/decisions/0023-workspace-extension-knowledge.md` | `Verified` | Installation-scoped collections, consent rechecks and revocation | Extension host REST and Core MCP retrieval | Platform Phase 8 |
| **EXT-017** | Ground VOID Intelligence answers in versioned app knowledge and resolve authorized citations | `docs/decisions/0024-intelligence-application-knowledge.md` | `Verified` | Per-record eligibility, hosted partition access, live lifecycle checks and bounded retrieval | Real ORBIT Canvas artifacts, storage and browser flow with local model fixture | Platform Phase 9 |
| **EXT-018** | Discover apps in Market and manage workspace installations in My Apps | `docs/decisions/0025-workspace-market-experience.md` | `Verified` | Workspace browse boundaries, listing withdrawal and fresh reinstall | Dashboard Market and My Apps | Extension platform |
| **EXT-019** | Opt in to developer access and publish globally through a separate Control administrator | `docs/decisions/0026-central-marketplace-control.md`, `docs/decisions/0027-control-password-sign-in.md` | `Verified` | Throttled password sign-in, revocable admin session, disabled workspace approval, artifact pin and workspace install consent | Core integration tests and independent Control app | Extension platform |
| **EXT-020** | Self-service public and private marketplace source linking | `docs/decisions/0028-marketplace-self-service-source.md` | `Verified` | Publisher proof, scoped GitHub installation access, approval recheck, reviewer-only archive | Local API, GitHub HTTP fixture and Control tests | Extension platform |
| **EXT-021** | Reversible Lattice trash and batched storage | `docs/decisions/0034-reversible-trash.md` | `Verified` | Scoped parent visibility, revision locks and quota | Disposable PostgreSQL and AXIOM lifecycle tests | Extension platform |
| **EXT-022** | Isolated MCP application planners | ADR 0035 | Hosted opt-in, verified locally | Reviewed digest, fresh consent, bounded guest and atomic storage | OAuth MCP and AXIOM editor | Extension platform |

## VOID Lattice · local preview · 2026-12-14

[Architecture, demo and release gates](../architecture/LATTICE.md). Local through 0033_lattice_notify. Four-process PostgreSQL invalidation, 12-user load, automated accessibility checks, keyboard list navigation, 10,100-element tests, Snippets and Repository project links verified. Resource grants, paged neighborhoods, typed drag wiring, one-step undo, private views, Canvas references, Core MCP and opt-in Intelligence citations are implemented. See the report for remaining rollout gates.
| **APP-RUNTIME-001** | Code apps (`runtime: sandbox`) built with `@void-platform/sdk` | `docs/decisions/0030-code-apps-and-dev-sessions.md` | `Verified` | `registry_app_artifacts`, `extension_records` | `/v1/extension-host/workspaces/{ws}/modules/{i}/{m}/app[/package\|/collections/{c}/records]` | Platform |
| **APP-RUNTIME-002** | Creator-only live dev sessions (`void dev --live`) | `docs/decisions/0030-code-apps-and-dev-sessions.md` | `Verified` | `app_dev_sessions`, `app_dev_records` | `/v1/dev-sessions[...]` | Platform |
