# PROJECT STATE & ARCHITECTURAL LOG — VOID

## Isolated MCP planners · 2026-12-17

[ADR 0035](../decisions/0035-isolated-planners.md) adds opt-in planner.v1 to Core and VDK 0.3.0.
AXIOM 0.5.0 exercises G1 for workspace generic graph creation and limited edits via OAuth MCP.
Vercel production uses a deny-all Sandbox per invocation. Local driver and MCP tests passed. Live Vercel and ChatGPT verification pending.
No migration or package publication. Earlier platform notes below describe the original baseline.

**Local platform 1.2 candidate** · Core migrations 0035–0038, SDK 0.2.0, reviewed actions, storage commands, Lattice projections and host capabilities. See the [compatibility matrix](../state/PLATFORM_V2.md) and [migration guide](../architecture/PLATFORM_API_1_2.md). Keep production and published versions separate. Workers, split bundles, presence and UTF-8 accounting remain designs.

## Reversible trash and batch storage · local · 2026-12-17

ADR 0034 hides trashed extension records and their children until restore. Homogeneous create and
remove batches share database work under the installation lock. Child inserts retain parent validation.
Pair with AXIOM 0.4.2. No migration or environment change. Run test_platform_v2, test_lattice,
test_extension_tools and the AXIOM disposable Core test before rollout.

## Code-app package storage limit · local · 2026-12-16
Migration `0038_app_artifact_size` widens `ck_registry_artifact_size` on `registry_app_artifacts.payload` from 512 KiB to 4 MiB. ADR 0030 raised the validated code-app package limit to 4 MiB (`app_artifact.MAX_APP_ARTIFACT_BYTES`) but left the 0014 check, so packages between 512 KiB and 4 MiB passed validation and then failed on insert with a 500. Declarative packages keep their 512 KiB limit in code. Found while installing AXIOM 0.3.0 (724 KB package). Not yet applied to production.
## Responsive web redesign · local · 2026-12-16
The web client uses a new public shell, original artwork, interactive workspace and relationship examples, a searchable feature directory and dedicated privacy and terms pages. The account route group shares a two-panel layout. Dashboard tabs retain mounted content, and desktop users can collapse the sidebar to a shortcut rail. The public documentation is aligned with platform API 1.1.0, SDK 0.1.0, dashboard tabs and Lattice MCP. This change adds no database migrations, credentials or runtime dependencies.

## Code apps, public SDK and live dev sessions · 2026-12-15
- **Runtime:** manifest v1 accepts `runtime.type: "sandbox"` for apps built with the public SDK (`VOID-IND/void-sdk`). The platform API is now `1.1.0`.
  - Limits: 5 MiB of JS, 1 MiB of CSS and a 4 MiB compressed package. Code app packages are deflated.
  - Declarative packages and their existing digests are unchanged.
- **Frame:** Core web verifies the package SHA-256 in the browser and runs the bundle in an opaque-origin, network-less `srcdoc` frame. The frame talks to Core through bridge protocol v1.
- **Storage:** records use the normal extension storage partitions, so Lattice, Intelligence and tools work unchanged.
- **Live sessions:** migration `0034_app_dev_sessions` adds creator-only `void dev --live` sessions.
- **Builds and review:** the GitHub build worker and `void pack` produce byte-identical packages. Control can download packages up to 4 MiB.
- **Flags:** `APP_RUNTIME_ENABLED` and `DEV_SESSIONS_ENABLED`, both off by default. [ADR 0030](../decisions/0030-code-apps-and-dev-sessions.md)
- **Production:** migrated to `0034_app_dev_sessions`, with both flags enabled on the `void` API. Web, Control and the build worker are redeployed. The SDK 0.1.0 is published on npm (`npm create void-app`).

## Dashboard multitasking tabs, Lattice UI/MCP & production rollout · 2026-12-15

- **Production database & deployments**: Production PostgreSQL (`supabase-postgres`) is migrated through `0033_lattice_notify` (`head`), with `lattice_references`, `lattice_events`, `lattice_views`, `lattice_invalidate()`, and all `lattice_signal` triggers active. Both Vercel production deployments (`void` API and `void-eua6` Web) are live and serving Lattice routes using periodic refresh (`LATTICE_DISTRIBUTED_ENABLED` unset).
- **Dashboard multitasking tabs**: Added Chrome-style persistent tabs (`DashboardTabsProvider`, `DashboardTabBar`, `DashboardTabPanels`, `TabRouteView`) across all `/dashboard/*` pages and hosted apps, with `+` new-tab placement beside the last tab, close/middle-click, recently closed tab restoration, isolated per-tab route/query params, and CSS-hidden keep-alive panels so switching tabs preserves state and scroll position.
- **Lattice full-view canvas & Blueprint wiring**: Updated `/dashboard/lattice` to render full-bleed with a responsive icon dock (top on desktop, single-row bottom slider on mobile), tooltips, fullscreen/minimize toggle, floating draggable inspector, 1-pointer canvas pan, 2-pointer/trackpad pinch-to-zoom, color-coded Blueprint-style direct wire connect/disconnect, and staged `Save changes` / `Revert` with workspace-wide React Query invalidation.
- **Lattice MCP tools & `lattice:write`**: Added the `lattice:write` OAuth scope and expanded Core MCP tools to include `lattice_get_neighborhood` (with opt-in `include_apps` gated by `extensions:read`), `lattice_search_elements`, `lattice_find_path`, `lattice_list_events`, `lattice_list_views`, `lattice_set_relationship`, and `lattice_manage_view`.
- **Sidebar hydration & Developer portal**: Added synchronous `sessionStorage` context/module hydration (`WorkspaceProvider` and `useHostedModules`) so Developer, My Apps, and Lattice links render immediately on dashboard load; removed dummy hash links from the Developer sidebar and styled the release package file input.

## Self-service GitHub publishing · 2026-12-13

- The Developer Portal generates the publisher proof and accepts a GitHub URL or an owner/repository pair. External public sources use anonymous verification. Private sources use the optional platform GitHub App. Control verifies current proof and source access before approval and can download the immutable package. [ADR](../decisions/0028-marketplace-self-service-source.md)

## VOID Control sign-in · 2026-12-12

- VOID Control uses the enrolled administrator email and password. Core still verifies the service credential, throttles login attempts in PostgreSQL, and issues revocable 20-minute sessions. [Control sign-in ADR](../decisions/0027-control-password-sign-in.md)

## Central marketplace review · 2026-12-12

- Developer opt-in is separate from workspace roles. A locked-down Control application reviews the exact verified artifact and can publish it globally. Each workspace independently approves installation. [Central review ADR](../decisions/0026-central-marketplace-control.md)

## Workspace Market and My Apps · 2026-12-12

- The dashboard Market offers searchable workspace listings and app detail pages. My Apps hosts installed modules and lifecycle controls. Reinstall creates fresh storage. Workspace managers can withdraw an uninstalled release from their Market without deleting registry history. [Market ADR](../decisions/0025-workspace-market-experience.md)

## Phase 9 application knowledge · 2026-12-12

- VOID Intelligence now retrieves eligible records from explicitly consented VDK providers. The versioned contract inherits the hosted module's record partition and CapBAC policy. Answers return record citations and recheck sources before release and on citation open. The first integration uses ORBIT Canvas `0.3.0`. Phase 9 deploys on the existing Vercel web and API projects and uses the existing schema and model interface. [Phase 9 ADR](../decisions/0024-intelligence-application-knowledge.md)

## Workspace knowledge providers · 2026-12-12

- Manifest v1 supports read-only knowledge providers over declared extension storage collections. REST and MCP check workspace authorization, current installation consent and the verified artifact, and return provenance with bounded excerpts. This uses the existing PostgreSQL schema. [Knowledge provider ADR](../decisions/0023-workspace-extension-knowledge.md)

## Workspace tool invocation · 2026-12-12

- Migration `0023_tool_invocations` adds audit and quota accounting for pinned, consented application tool calls. The initial `storage.count` operation stays in the current workspace and installation. REST and MCP share the same authorization, limits and provenance. [Invocation ADR](../decisions/0022-workspace-tool-invocation.md)

## Workspace tool discovery · 2026-12-12

- Manifest v1 supports tool metadata and the `tools:discover` installation scope. The REST catalog and Core MCP discovery command require workspace authorization and match the active installation, consent revision and unrevoked artifact. Existing manifests retain their original digest and no migration is required. [Tool discovery ADR](../decisions/0021-workspace-tool-discovery.md)

## Hosted extension rollout · 2026-12-12

- The existing Supabase workspace database used by localhost was migrated through `0022_build_logs` without changing its connection. The registry, marketplace, developer portal and build routes are enabled in that local stack.
- The hosted source adds explicit HTTPS frontend/backend gates and a separate Vercel Daemon for production build jobs. The hosted worker and local API consume distinct queues, including when they share PostgreSQL. [Hosted platform ADR](../decisions/0020-hosted-extension-platform.md)

## Local build logs and cancellation · 2026-12-12

- Revision `0022_build_logs` persists build stages and outcomes per attempt. Publishers can inspect previous attempts and cancel queued or running builds. Cancellation interrupts source retrieval or packaging and shares the publication lock, so a cancelled attempt cannot enter marketplace review. [Logs and cancellation ADR](../decisions/0019-local-build-logs-and-cancellation.md)

## Local GitHub build queue · 2026-12-12

- Revision `0021_local_build_queue` moves linked GitHub release builds into a local background worker backed by `scheduled_jobs`. The publisher sees status, errors and attempts in **Developer portal → Builds**. Successful builds still enter independent marketplace review. Duplicate requests reuse the same build, and failed builds can be retried from their latest attempt. [Queue ADR](../decisions/0018-local-github-build-queue.md)

## Local GitHub build pipeline · 2026-12-12

- The local developer portal builds from an exact commit in a linked GitHub repository. Revision `0020_github_build_provenance` records the commit tree and VDK runner alongside the artifact SHA-256 on the review record. Marketplace reviewers approve the exact digest, and installation still requires workspace consent. [Build ADR](../decisions/0017-local-github-vdk-builds.md)

## Platform evolution · 2026-12-11

- Completed the Phase 0 audit, target architecture, threat model, dependency roadmap and local verification. See [audit](PLATFORM_AUDIT.md) and [roadmap](PLATFORM_ROADMAP.md).
- Added [manifest v1](../architecture/EXTENSION_ARCHITECTURE.md), the private app-specification package and the server-side validator and local CLI. The full API suite passed 67 tests on isolated PostgreSQL, including 37 new manifest checks. Frontend Markdown, TypeScript and production-mode build passed.
- Added `0012_core_schema` to reconcile 18 runtime-managed Core tables and removed application DDL. Alembic reported no new upgrade operations on clean and legacy PostgreSQL test databases. The legacy replay preserved seeded Chat and Discover data.
- Added two-workspace coverage for project and search visibility, private identities, MCP, chat, attachments and revocation. The local API suite passed 71 tests with a DML-only PostgreSQL role. Extension storage, runtime and marketplace endpoints remain planned.
- Added a disabled-by-default private registry preview in `0013_app_registry`. Verified publisher ownership, immutable release manifests, private workspace offers and digest/scope-bound installation consent on disposable PostgreSQL. See [registry API](../architecture/EXTENSION_ARCHITECTURE.md#private-registry-preview).

- Added revision `0014_app_lifecycle` for verified declarative packages and workspace installation transitions. Verified clean and legacy upgrades with `alembic check` and tested permission escalation, revision conflicts, revocation and eligible rollback on local PostgreSQL.

- Added `0015_extension_storage` for installation-owned collections, schema validation and transactional quotas. Short-lived scoped tokens are invalidated by expiry, direct revocation, lifecycle revision changes or publisher artifact revocation. [Storage contract](../architecture/EXTENSION_ARCHITECTURE.md#installation-scoped-extension-storage)

- Added a private VDK, declarative note-board host and ORBIT Canvas reference package. Revision `0016_host_storage` partitions workspace, project and direct SDK records while preserving the installation quota.

- Added the local workspace app catalog, consent UI, dynamic module navigation and ORBIT Canvas `0.2.0` whiteboards through the extension storage API. Revision `0017_app_availability` adds auditable disable and enable. Uninstall uses terminal revocation. See the [local demo](../../examples/orbit-canvas/README.md).

- Added the opt-in local sandbox worker UI with an opaque-origin frame, typed storage bridge and revision-aware revocation. The preview uses existing workspace offers, consent and extension storage. [Sandbox ADR](../decisions/0014-sandbox-worker-ui.md)

- Added the local private marketplace pipeline in `0018_private_marketplace`. GitHub repository submissions pin a commit and artifact digest. Independent workspace review creates an offer through the existing consent flow. [Marketplace ADR](../decisions/0015-private-marketplace-review.md)

- Added the local developer portal with publisher onboarding, GitHub repository links pinned by numeric identity, and transactional VDK package submission with workspace review history. Revision `0019_developer_portal` persists the links. [Developer portal ADR](../decisions/0016-developer-portal-repository-links.md)

## Current Status: Active Production Workspace OS (Phase 1–4 Capabilities Implemented)

- **Date**: 2026-12-10
- **Current Milestone**: Full Workspace OS (Projects, Hackathons, Tasks, Multi-Page Researches with Tiptap + GFM/Math/Mermaid Markdown Pipeline, Shareable Briefs, Discover Feed, AI Assistant + Usage/Quotas Ledger, Workspace Chat + VAPID Web Push + Read Receipts) + Stateless Streamable HTTP MCP Server with OAuth 2.1 (PKCE S256, Discovery, DCR/CIMD, Consent UI, Granular Scopes, Audit Logs) & PAT backward compatibility.
- **Automated Verification**:
  - Backend Unit/Integration Suite (`apps/api/.venv/bin/pytest apps/api/tests -q`): **30/30 passed (100%)**.
  - Frontend Markdown Pipeline (`node apps/web/scripts/test-markdown-pipeline.mjs`): **Passed (100%)**.
  - Frontend Production Build (`pnpm --filter @void/web build`): **28 routes compiled cleanly**, zero lint or TypeScript errors.

---

## Architecture Artifact Index

1. [AGENTS.md](file:///Users/rijuraj/Abyss/personal%20codes/void/AGENTS.md) & [CLAUDE.md](file:///Users/rijuraj/Abyss/personal%20codes/void/CLAUDE.md) — Root agent instructions, monochromatic rules, and quick commands.
2. [PRODUCT_VISION.md](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/product/PRODUCT_VISION.md) — Unified operating system vision, product pillars, and design philosophy.
3. [MASTER_REQUIREMENTS.md](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/product/MASTER_REQUIREMENTS.md) — Comprehensive functional and non-functional requirements.
4. [SYSTEM_ARCHITECTURE.md](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/architecture/SYSTEM_ARCHITECTURE.md) — Topology, monorepo structure, and tech stack.
5. [DATABASE_SCHEMA.md](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/architecture/DATABASE_SCHEMA.md) — Complete ERD, SQL DDL, indexes, and constraints.
6. [AUTHORIZATION.md](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/security/AUTHORIZATION.md) — Capability-based access control, DAG inheritance, and leak prevention.
7. [AUTHENTICATION.md](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/security/AUTHENTICATION.md) — Unified identity architecture for standard and private members.
8. [DESIGN_SYSTEM.md](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/design/DESIGN_SYSTEM.md) — Monochromatic Tailwind tokens, layout hierarchy, and rich-document styling.
9. [DESIGN_TOKENS.md](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/design/DESIGN_TOKENS.md) — Exact hex colors, surfaces, borders, spacing, and radii.
10. [ANTI_SLOP_CHECKLIST.md](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/design/ANTI_SLOP_CHECKLIST.md) — Mandatory anti-AI-slop verification checklist.
11. [MARKDOWN_AND_RESEARCH.md](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/features/MARKDOWN_AND_RESEARCH.md) — Centralized Markdown, Tiptap, KaTeX, Mermaid, sanitization, and data-repair spec.
12. [ADR_INDEX.md](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/decisions/ADR_INDEX.md) — Architecture Decision Records index (ADR 0001–0007).
13. [FEATURE_MATRIX.md](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/state/FEATURE_MATRIX.md) — Requirement traceability matrix with stable requirement identifiers.

## VOID Lattice · local preview · 2026-12-14

[Architecture, demo and release gates](../architecture/LATTICE.md). Local through 0033_lattice_notify. Four-process PostgreSQL invalidation, 12-user load, automated accessibility checks, keyboard list navigation, 10,100-element tests, Snippets and Repository project links verified. Resource grants, paged neighborhoods, typed drag wiring, one-step undo, private views, Canvas references, Core MCP and opt-in Intelligence citations are implemented. See the report for remaining rollout gates.
