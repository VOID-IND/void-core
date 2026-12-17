# SESSION HANDOFF PROTOCOL — VOID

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

## Code-app package storage limit · 2026-12-16
- `0038_app_artifact_size` (local, not deployed): the stored package check now matches the 4 MiB code-app limit. Production is at 0037 or earlier and still rejects code-app packages over 512 KiB at insert. Apply 0038 before offering larger apps such as AXIOM 0.3.0.
- Regression test: `tests/test_app_runtime.py::test_code_app_packages_larger_than_512_kib_are_stored` fails on 0037 with the check violation and passes on 0038. `test_app_runtime`, `test_platform_v2` and `test_app_registry` pass (41 tests) on a disposable database.
## Web design preview · 2026-12-16
- Local only. See `apps/web/src/components/public/studio.css`, `src/app/(auth)/account.css`, `src/app/(dashboard)/workspace.css` and the shared public content module. The terms and privacy pages adapt the existing footer text. Review the disclosures before publishing.
- Production-mode web build generated 92 pages. Public smoke verified 23 Markdown articles and the SDK bridge check passed. The new `apps/web/tests/workspace-design.mjs` exercises local sample interactions at 1440, 390 and 320 px. Set VOID_WEB_URL to the loopback server and VOID_PLAYWRIGHT_MODULE to a local playwright-core entry if necessary.
- Chrome layout checks used fixture data across 16 dashboard destinations at three widths. A separate disposable PostgreSQL demo verified real sign-in, an unsaved project draft across tab changes, Market search and a populated Lattice canvas. Run `VOID_CANVAS_WEB_PORT=3000 VOID_LATTICE_DEMO=1 bash examples/orbit-canvas/dev.sh` to recreate it. Full external OAuth, production integrations and physical-device testing remain outside this preview.

## Code apps and live dev sessions · 2026-12-15
- **Verification:**
  - API: 168 tests pass, and `alembic check` reports no drift at `0034_app_dev_sessions`.
  - Web: the production build passes.
  - Parity: `node apps/web/scripts/test-app-bridge.mjs` passes against `../void-sdk`.
  - Browser: Chrome on the local stack (`VOID_APP_RUNTIME_DEMO=1 VOID_APP_DIR=… bash examples/orbit-canvas/dev.sh`) covered Market consent, install, the opaque frame, storage, reload persistence, Lattice node `acme.hello.task`, and `void dev --live` with consent, live reload and dev-record isolation.
- **Production rollout (done):**
  - Supabase production is at `0034_app_dev_sessions` (head). `app_dev_sessions` and `app_dev_records` are present and empty.
  - The `void` API project has `APP_RUNTIME_ENABLED=true` and `DEV_SESSIONS_ENABLED=true`. Its OpenAPI lists the `/dev-sessions` and `/app/package` routes.
  - Core web, VOID Control and the build worker are redeployed from the pushed commits.
  - `create-void-app` and `@void-platform/{manifest,sdk,testing,cli}` 0.1.0 are on npm. A clean `npm create void-app` → `npm install` → `void build/validate/pack/doctor` → `npm test` run passed against the published packages.
- **Next checks on production:**
  1. Run `void login` and `void dev --live` with a real account.
  2. Push one app, then `void submit` → Control approval → Market install → Lattice node.
  3. Each package also has a `0.0.0-stage` version left from a test publish. Deprecate it with `npm deprecate`.
- **Coupling with the SDK:** keep `fflate` pinned at `0.8.3` in both `packages/vdk` and `@void-platform/cli`, or digests diverge.
- **Known gaps:**
  - Dev-session records do not appear in Lattice until the app is installed.
  - Workspace-page apps still require workspace settings capability, the same as hosted boards.
  - The older `test-sandbox-ui.mjs`, `test-marketplace.mjs` and `test-developer-portal.mjs` scripts need `playwright-core`, which is not installed. That predates this change.
  - `test_intelligence_knowledge` now uses a 1 s provider budget, because 0.2 s raced with GC pauses on the shared test connection.

## Production state, Lattice UI/MCP & dashboard tabs · 2026-12-15

- **Production DB & Vercel**: Verified production PostgreSQL at `0033_lattice_notify` (`head`) with `lattice_references`, `lattice_events`, `lattice_views`, `lattice_invalidate()`, and 51 `lattice_signal` trigger entries. Both Vercel production apps (`void` API at `https://void-omega-nine.vercel.app` and `void-eua6` Web at `https://void-eua6-ten.vercel.app`) are live.
- **Dashboard multitasking & UI**: Implemented persistent Chrome-style tabs in `apps/web/src/components/dashboard/dashboard-tabs.tsx` and `tab-route-view.tsx`, full-bleed Lattice canvas with Blueprint-style colored connectors and staged Save/Revert in `apps/web/src/app/(dashboard)/dashboard/lattice/page.tsx`, and synchronous `sessionStorage` sidebar hydration. `pnpm -C apps/web build` passed (85/85 static pages).
- **Lattice MCP & `lattice:write`**: Added `lattice:write` in `apps/api/src/services/oauth_service.py` and 6 new Lattice MCP tools (plus opt-in `include_apps` on `lattice_get_neighborhood`) in `apps/api/src/api/v1/mcp.py`. All 12 tests in `apps/api/tests/test_lattice.py` passed against a disposable local PostgreSQL instance at `0033_lattice_notify`. Note: existing ChatGPT OAuth connectors cache old `scopes_supported` until deleted and recreated.
- **ORBIT Canvas & VDK**: `orbit.canvas` `0.3.0` on production lacks `elements` and `lattice:read`; `0.3.1` manifest updates and `orbit-canvas-0.3.1.voidapp` were prepared in `/Users/rijuraj/Abyss/personal codes/void-org/apps/orbit-canvas` for GitHub push, Developer Portal submission, VOID Control approval, and workspace consent. `@void-platform/vdk` remains `"private": true` in `packages/vdk/package.json`.

## Self-service GitHub publishing · 2026-12-13

- Core and VOID Control implement anonymous public proofs, repository-scoped App tokens for private sources, and an authenticated Control package download. Production private linking requires one VOID-IND GitHub App configuration on Core and its install slug on the dashboard. [Operator setup](../architecture/EXTENSION_ARCHITECTURE.md#self-service-github-publishing)
- Integration tests use a GitHub HTTP fixture. Verify a real private installation after the platform App is registered.

## VOID Control sign-in · 2026-12-12

- Deploy the Core Control API before the standalone Control form. The existing administrator credentials continue to work after deployment. Password-only sessions replace previous sessions, and Core still accepts the legacy form payload during the cutover. No migration is needed. [Control sign-in ADR](../decisions/0027-control-password-sign-in.md)

## Central marketplace review · 2026-12-12

- VOID Control source lives in `VOID-IND/void-control`. Production flags move app approval away from workspace roles. Existing apps retain their installations, and only centrally approved releases are discoverable globally.
- Migration `0026_central_marketplace` adds developer preferences, global review evidence and server-side Control session state. The separate admin enrolls an email and password before any review. [Control rollout](../decisions/0026-central-marketplace-control.md)

## Workspace Market and My Apps · 2026-12-12

- Market has workspace search and per-app detail routes. My Apps lists current installations and launch links. Production publishing still requires a mapped private repository and separate reviewer. Canvas `0.3.0` source is in `VOID-IND/orbit-canvas`. [Market ADR](../decisions/0025-workspace-market-experience.md)
- Apply `0024_market_offers` before deploying API code that uses workspace listing withdrawal. Apply `0025_app_reinstallation` after deployment to unlock fresh identities for reinstall. A revoked installation retains its data and remains terminal.
- The production migration sequence reached `0025_app_reinstallation`. All 141 API tests and six VDK tests passed. Browser coverage verified desktop and mobile Market, search, details, consent, My Apps launch, update, workspace isolation, and a fresh reinstall.
- The legacy Canvas `0.1.0` installation was uninstalled in the production workspace, and its listing was withdrawn there. Canvas `0.3.0` source is committed in the private standalone repository, which is mapped on the production API. Linking and submission need a repository-scoped read-only GitHub credential available to that API. After submission, a separate workspace manager reviews the release.

## Phase 9 application knowledge · 2026-12-12

- `storage.collection` retrieval contract v1 is available through the private VDK manifest and JSON Schema. `intelligence:read` approval binds the verified provider declarations to the installation. ORBIT Canvas `0.3.0` projects board titles and element text through the same contract. [Provider contract](../architecture/EXTENSION_ARCHITECTURE.md#void-intelligence-retrieval-contract-v1)
- Intelligence reuses the hosted module's exact partition and current CapBAC policy. Independent, bounded reads isolate failures. Citation requests and final answer delivery recheck source eligibility, consent and record version. The browser keeps sourced answers in the open chat and excludes them from saved or replayed history.
- 140 API tests and six VDK tests passed. Web type checking and Alembic drift checks passed. The Chrome test installed Canvas, saved a whiteboard, opened the exact cited record and confirmed suppression after disable. The local model fixture made no external calls. Citation layout was inspected at 375px, 768px and 1440px.
- The Vercel web and API projects can deploy Phase 9 on Hobby without a migration or worker. Workspace managers must approve the published Canvas release before their installations contribute knowledge. A disposable test fixture remains available for engineering verification. [Canvas walkthrough](../../examples/orbit-canvas/README.md#try-canvas-in-void-intelligence)

## Workspace knowledge providers · 2026-12-12

- Declare `knowledgeProviders` and request installation consent for `knowledge:read` and `storage:read`. REST and MCP support discovery and explicit pinned searches over string titles and bodies in declared collections. MCP OAuth requires `knowledge:read`. [Provider contract](../architecture/EXTENSION_ARCHITECTURE.md#workspace-knowledge-providers)
- All 128 API tests, six VDK tests and web type checks passed. The disposable PostgreSQL database migrated cleanly with no schema drift. Chrome verified the consent prompt at 375px, 768px and 1440px and confirmed provider discovery after installation.
- This slice provides explicit retrieval. The Phase 9 section records the automatic Intelligence path.

## Workspace tool invocation · 2026-12-12

- Declare `storage.count` with `tools:invoke`, `tools:discover` and `storage:read`. Read the current pins from discovery before calling the REST invocation endpoint or MCP `invoke_extension_tool`. The MCP scope is `extensions:invoke`. [Invocation contract](../architecture/EXTENSION_ARCHITECTURE.md#workspace-tool-invocation)
- Migration `0023_tool_invocations` adds workspace manager audit and fixed-minute quotas. The hosted build worker stays disabled on Hobby. No new provider or secret is required.
- All 124 API tests and six VDK tests passed. The disposable PostgreSQL migration round trip and drift check passed. Chrome verified invocation consent at three viewport widths, a successful tool call, rejection after disable, and the workspace audit.

## Workspace tool discovery · 2026-12-12

- GET `/api/v1/extension-host/workspaces/{workspace_id}/tools` and the `discover_extension_tools` Core MCP command share the same consent and artifact checks. The VDK packages tool-only manifests. MCP OAuth clients need `extensions:read`. [Tool discovery ADR](../decisions/0021-workspace-tool-discovery.md)
- All 117 API tests and six VDK tests passed. Alembic found no new upgrade operations. Chrome verified the permission prompt and post-install discovery at desktop, tablet and mobile widths.
- The discovery response contains metadata and installed release provenance. Invocation and knowledge providers remain separate roadmap slices. Keep Vercel on Hobby with hosted build submissions disabled.

## Hosted extension rollout · 2026-12-12

- The existing localhost Supabase database is at `0022_build_logs`, with no Alembic schema drift. The ignored localhost environment files enable the extension flags and retain the existing database credentials.
- Production source uses a dedicated Vercel Daemon project to consume the hosted build queue. The Vercel web and API projects remain separate. See the [deployment settings](../architecture/EXTENSION_ARCHITECTURE.md#hosted-extension-platform).
- Publisher repo linking and submission require the operator mapping for the actual standalone GitHub repository and a read-only token where needed. The demo mapping is synthetic. Do not seed it into the shared workspace.
- Keep Vercel on Hobby with no paid services. Production build submissions remain disabled. Proceed with [roadmap order 8](PLATFORM_ROADMAP.md#dependencies-and-acceptance-gates), starting with workspace-scoped discovery of tools declared by active installations. Apply artifact and consent checks at discovery before adding invocation, provenance, budgets and revocation coverage.

## Local build logs and cancellation · 2026-12-12

- In **Developer portal → Builds**, use **View logs** to inspect each attempt. **Cancel build** is available while queued or running. Cancelled builds can be retried. The loopback demo has a delayed commit of 40 eights for cancellation testing. [Local walkthrough](../../examples/orbit-canvas/README.md#optional-github-build-demo)
- Revision `0022_build_logs` passed local upgrade, empty-history downgrade and drift checks. All 110 API and worker tests passed, including workspace scoping, retries, fetch and package interruption, and child process cleanup. Chrome exercised attempt navigation and active cancellation. The Builds panel was inspected at 375px, 768px and 1440px. [Logs and cancellation ADR](../decisions/0019-local-build-logs-and-cancellation.md)

## Local GitHub build queue · 2026-12-12

- Run `VOID_GITHUB_BUILD_DEMO=1 bash examples/orbit-canvas/dev.sh`. The local API starts the build worker and applies `0021_local_build_queue` to disposable PostgreSQL. A build for the fixture commit of 40 ones enters marketplace review. A commit of 40 nines produces a visible error and exercises **Retry build**. [Local walkthrough](../../examples/orbit-canvas/README.md#optional-github-build-demo)
- The API suite passed 105 tests, including lease recovery, retry after failures, stale retry rejection, requester authorization and preservation of the exact review artifact. Local Alembic upgrade, downgrade on empty history and drift checks passed. Chrome exercised concurrent duplicate requests, the retry action and independent review. The Builds panel was inspected at desktop, tablet and mobile widths.
- The queue remains in-process for local development. PostgreSQL retains jobs and leases across restarts. Hosted workers and arbitrary repository scripts remain future work. [Queue ADR](../decisions/0018-local-github-build-queue.md)

## Local GitHub builds · 2026-12-12

- Run `VOID_GITHUB_BUILD_DEMO=1 bash examples/orbit-canvas/dev.sh` for disposable loopback services, publisher and reviewer accounts, and a synthetic GitHub repository. Use **Build and submit** on the linked repository's full commit SHA. Review in **Apps → Marketplace reviews**. [Manual and Chrome walkthrough](../../examples/orbit-canvas/README.md#optional-github-build-demo)
- The local API suite passed 103 tests, including source restrictions, artifact verification, replay and independent review. Five VDK tests passed. Revision `0020_github_build_provenance` passed local migration and drift checks. Chrome verified publisher onboarding, the linked commit build, matching review evidence and persisted approval. The portal and review dialog were inspected at 375px and 1440px.
- The runner packages declared VDK files in a fresh permission-restricted process. Hosted jobs and arbitrary repository build commands remain future work. [Build ADR](../decisions/0017-local-github-vdk-builds.md)

## Local developer portal · 2026-12-11

- Revision `0019_developer_portal` adds publisher-owned repository links pinned to a numeric GitHub identity. Use **Developer portal** to create a verified publisher, link an operator-approved separate repository and submit a VDK package for the selected workspace. **Release history** shows the independent review result and note.
- Run `VOID_DEVELOPER_DEMO=1 bash examples/orbit-canvas/dev.sh` for disposable loopback services, separate publisher and reviewer accounts, and a synthetic GitHub repository. The launcher prints the fixture package path. See the [manual and Chrome walkthrough](../../examples/orbit-canvas/README.md#optional-developer-portal-demo).
- All 101 API tests passed on local PostgreSQL. Alembic reported no drift and the empty-state upgrade/downgrade/re-upgrade passed. Chrome verified publisher onboarding, repository linking, package upload, independent approval and persisted status. The dashboard was inspected at mobile, tablet and desktop widths.
- Repository authorization uses the existing local operator mapping and server-side GitHub credentials. Automated verification uses the GitHub fixture. OAuth onboarding and repository transfer tooling remain future work. [Developer portal ADR](../decisions/0016-developer-portal-repository-links.md)


## Local private marketplace · 2026-12-11

- Revision `0018_private_marketplace` stores GitHub repository identity, commit SHA, artifact digest and workspace-scoped review decisions. The VDK submits under the publisher's account. A separate verified workspace manager can approve an offer, followed by the existing install consent.
- Run `VOID_MARKETPLACE_DEMO=1 bash examples/orbit-canvas/dev.sh`. This starts disposable loopback services with distinct local publisher and reviewer accounts and a synthetic GitHub source. Review through **Apps → Marketplace reviews**. See the [demo and Chrome instructions](../../examples/orbit-canvas/README.md).
- PostgreSQL upgrade, empty-state downgrade and re-upgrade were verified. Alembic found no schema drift. All 97 API tests and five VDK tests passed. Chrome verified that a local workspace manager could approve a release and separately consent to install it, and that the second workspace could not discover the submission.
- Actual GitHub repositories use the operator-managed app-to-repository mapping and an optional read-only GitHub token. The automated tests use a GitHub API fixture. Private publisher onboarding and hosted build infrastructure remain on the roadmap. [Marketplace ADR](../decisions/0015-private-marketplace-review.md)


## Local sandbox worker UI · 2026-12-11

- Run `VOID_SANDBOX_DEMO=1 bash examples/orbit-canvas/dev.sh` and install **Sandbox Notes** through the local **Apps** catalog. The fixture stages in both isolated local workspaces. Use the [browser test instructions](../../examples/orbit-canvas/README.md) on a fresh demo.
- The worker runs in an opaque-origin frame under restrictive CSP. Core owns the message port and limits it to record operations bound to the authorized workspace, installation, contribution and revision. PostgreSQL uses existing extension records with one partition per sandbox contribution.
- The full local API suite passed 93 tests and Alembic found no schema drift. Five VDK tests passed. Chrome covered browser capability restrictions, escaped content, two-workspace storage and an open iframe closed by revocation in another tab. The existing Canvas browser lifecycle also passed.
- Preview requires explicit local API and web flags. Hosted distribution and broader UI primitives remain on the platform roadmap. See [ADR 0014](../decisions/0014-sandbox-worker-ui.md).


## Local ORBIT Canvas browser lifecycle · 2026-12-11

- Run `bash examples/orbit-canvas/dev.sh` from the repository root. The launcher creates a new loopback PostgreSQL database and stages the separately packaged VDK release in Canvas Lab A and B. Install from **Apps** using explicit scope approval. See the [manual steps and Chrome test](../../examples/orbit-canvas/README.md).
- The host renders a generic whiteboard descriptor and mounts workspace navigation from active modules. Whiteboard data is written through the human-authorized extension storage API. Disable and enable retain records and invalidate old credentials. Uninstall uses terminal revocation with retained data.
- Chrome verified real installation consent, drawing, persistence through reload, two isolated workspaces, disable and enable, terminal uninstall and Core project creation. The full API suite passed 90 tests against a DML-only role. Alembic upgrade, empty-state downgrade and drift checks passed.
- Local release only. Existing installed `0.1.0` note boards remain supported. A populated installation cannot change storage contracts without a separate migration. No hosted configuration, database or deployment work was performed.


## Declarative host and VDK handoff · 2026-12-11

- `packages/vdk` supplies typed clients, deterministic packaging and a loopback-only install workflow. `examples/orbit-canvas` contains the first declarative workspace page and project tab package plus a live SDK smoke test.
- `0016_host_storage` adds record partitions. Browser host requests use human CapBAC, current installation consent and a verified unrevoked artifact. The direct SDK credential cannot read hosted workspace and project notes. The API and web preview flags are disabled by default.
- Verified 89 API tests, four VDK tests, the web build and Markdown check, the live CLI and SDK smoke flow, and Chrome workspace and project interactions at 375, 768 and 1440 px. Alembic passed on clean and populated disposable databases and preserved existing direct SDK records.
- Follow [ADR 0012](../decisions/0012-declarative-host-and-vdk.md) and the [Canvas guide](../../examples/orbit-canvas/README.md). Custom UI, larger canvas primitives and independent distribution remain pending. No production changes were made.

## Installation-scoped storage handoff · 2026-12-11

- Revision `0015_extension_storage` adds hashed five-minute storage credentials, installation-owned collection records, transactional quotas and UUID cursor pagination to the disabled-by-default private registry.
- Added bounded Draft 2020-12 validation on artifact admission and record writes. Existing installations mint credentials against their pinned artifact after verifying the storage schemas. Updates cannot change populated storage contracts without a future data migration workflow.
- The full local API suite passed 87 tests, including six storage integration tests. `alembic check`, empty storage downgrade and re-upgrade, and preservation of a populated revision-0014 installation passed on disposable PostgreSQL. An independent-transaction race at a one-record quota admitted exactly one write.
- Next local slice can connect the storage API to the VDK and declarative module host. Runtime execution, credential delivery to custom UI and production rollout remain separate.

## Artifact and installation lifecycle handoff · 2026-12-11

- Revision `0014_app_lifecycle` adds immutable verified declarative ZIP artifacts, installation revision checks and transition records. Legacy installations retain their identity and enter pending verification until reconsented against a verified artifact.
- Local API supports updates, fresh approval for scope increases in either direction, both workspace and publisher artifact revocation, and rollback only to an eligible activated version with the same storage contract. See [ADR 0010](../decisions/0010-verified-artifacts-installation-lifecycle.md).
- Disposable PostgreSQL clean and populated upgrades passed `alembic check`. Empty-registry downgrade and re-upgrade passed. Full API suite passed 81 tests using a restricted DML-only role. Independent concurrent updates yielded one committed revision and one stale-request rejection. No production changes were made.
- Next slice can build artifact review/provenance and authorized extension runtime or storage on these verified release pins. Keep signing, execution, and any hosted rollout gated separately.

## Private app registry handoff · 2026-12-11

- Local preview implements publisher ownership, append-only app versions, workspace-scoped release offers and consent for an exact manifest digest and permission set. Enable by setting `PRIVATE_APP_REGISTRY_ENABLED=true` after applying `0013_app_registry` locally. Default is disabled.
- Sources are in `apps/api/src/{api/v1,models,schemas}/app_registry.py` and `apps/api/src/services/app_registry_service.py`. Migration, endpoint and authorization details are in [ADR 0009](../decisions/0009-private-app-registry-consent.md) and the [registry contract](../architecture/EXTENSION_ARCHITECTURE.md#private-registry-preview).
- Verified 77 API tests with a DML-only role, including six registry integration tests. Revision 0013 upgraded cleanly, passed `alembic check`, and downgraded and reapplied on an empty registry. A separate concurrent transaction check covered publication, offers and competing installation approvals.
- Next increment is reviewed artifact admission and installation lifecycle transitions, including update, consent on permission escalation, revocation and rollback rules. No production changes were made.

## Local Core baseline handoff · 2026-12-11

- `0012_core_schema` adopts previously runtime-managed tables. Clean and historical-schema upgrades passed `alembic check` on disposable PostgreSQL 16. The historical replay preserved seeded Chat and Discover data. Restore a pre-upgrade backup for database rollback.
- Core no longer executes schema DDL in request handlers. Project and search visibility, MCP project listing, private-member scope, chat context, thread participation and attachment access are covered by four two-workspace API tests. The full API suite passed 71 tests with the explicit local test database fixture and a role without schema-creation privileges.
- See `apps/api/alembic/versions/0012_core_schema.py`, `apps/api/tests/test_workspace_isolation.py`, and the [testing instructions](../engineering/TESTING_STRATEGY.md). No hosted migrations, deployment or registry changes were made.
- Next local slice is the private publisher and app registry with immutable version references, installation consent and lifecycle tests. Review any hosted migration separately.

## Prior platform evolution handoff · 2026-12-11

- Branch `codex/platform-foundation`. Phase 0 audit and the first declarative manifest contract increment are complete. Remote protections, hosted deployment wiring and production database state remain unverified.
- New contract files are in `packages/app-specification/`, `apps/api/src/schemas/extension_manifest.py`, and `apps/api/src/extension_manifest_cli.py`. The CLI validates a manifest against an explicit host API version. It also emits the committed JSON Schema. No routes, migrations or runtime execution were added.
- See [audit](PLATFORM_AUDIT.md), [roadmap](PLATFORM_ROADMAP.md), [contract](../architecture/EXTENSION_ARCHITECTURE.md), and [ADR 0008](../decisions/0008-declarative-extension-contract-first.md). Root, security, architecture, deployment and state indexes link to the relevant context.
- Disposable PostgreSQL 16 baseline upgraded to `0011_ai_gate` with 30 existing tests passing. Post-change API suite passed 67 tests. Web Markdown check, TypeScript, production-mode build and the declarations type check passed. `alembic check` failed on existing drift.
- Next, reconcile missing Core migrations in a dedicated change and test workspace/resource isolation with two tenants. Then add publisher ownership, immutable releases, workspace installation consent, and an idempotent audited lifecycle on disposable PostgreSQL. Verify organization and Vercel controls before any hosted rollout.

## Previous Core Handoff State
- **Session Timestamp**: 2026-12-10
- **Active Phase**: Active Production Workspace OS + MCP + Chat/Push + Centralized Markdown/Tiptap Pipeline
- **Target Database**: Supabase PostgreSQL 16 (Configured via `DATABASE_URL` in `apps/api/.env`).

---

## 1. Completed in Recent Sessions
1. **Centralized Markdown, Sanitization & Rich Editor Infrastructure**:
   - **Backend (`apps/api/src/services/markdown_service.py`)**: Replaced legacy regex parser with `markdown-it-py` (`gfm-like`, `tasklists`, `footnote`, `dollarmath`) + `nh3` sanitization (`sanitize_html()`), plus `repair_broken_markdown_html()`.
   - **API & MCP (`apps/api/src/api/v1/researches.py`, `mcp.py`, `schemas/research.py`)**: Added `markdown` source preservation in `researches.pages` JSONB, REST `markdown`/`markdown_pages` support, and HTML sanitization on all REST/MCP writes.
   - **Frontend (`apps/web/src/lib/markdown-to-html.ts`, `render-rich-markdown.ts`)**: Centralized `unified` (`remark-parse`, `remark-gfm`, `remark-math`, `rehype-highlight`, `rehype-sanitize`), `DOMPurify`, `turndown` + `turndown-plugin-gfm` (`htmlToMarkdown`), KaTeX math, and monochromatic Mermaid rendering.
   - **Editors (`apps/web/src/components/research/google-docs-editor.tsx`, `apps/web/src/components/ui/markdown-editor.tsx`)**: Upgraded `GoogleDocsEditor` to Tiptap (tables with alignment, task lists, paste auto-parse, table row/col controls, `.md` export) and upgraded `MarkdownViewer` to the centralized pipeline.
   - **Legacy Data Repair (`apps/api/scripts/repair_research_markdown.py`)**: Executed `--dry-run` and `--apply` against Supabase PostgreSQL, repairing 9 pages across `AEGIS` (4 pages) and `FORMULA` (5 pages) into semantic `<table>` HTML.
2. **Documentation & Agent Onboarding**:
   - Added [`CLAUDE.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/CLAUDE.md) and [`docs/features/MARKDOWN_AND_RESEARCH.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/features/MARKDOWN_AND_RESEARCH.md).
   - Updated [`docs/design/DESIGN_SYSTEM.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/design/DESIGN_SYSTEM.md) to match exact `tailwind.config.ts` tokens (`bg-canvas`, `bg-surface-*`, `border-border-*`, `text-text-*`, `semantic-*`).
3. **Verification**:
   - `apps/api/.venv/bin/pytest apps/api/tests -q`: **30 passed**.
   - `node apps/web/scripts/test-markdown-pipeline.mjs`: **Passed**.
   - `pnpm --filter @void/web build`: **28 routes compiled cleanly**.

---

## 2. Notes for Next Agent (Codex / Claude Code / Antigravity)
- Always check `AGENTS.md` (or `CLAUDE.md`) and `docs/design/DESIGN_SYSTEM.md` + `docs/design/DESIGN_TOKENS.md` before modifying UI.
- Never use raw `zinc-*` colors or arbitrary gradients; use `bg-canvas`, `bg-surface-primary`, `border-border-primary`, `text-text-primary`, etc.
- Both backend (`markdown_service.py`) and frontend (`markdown-to-html.ts`) sanitize HTML before storage and rendering — keep `nh3` and `DOMPurify`/`rehype-sanitize` allowlists in sync if adding new editor extensions.

## VOID Lattice · local preview · 2026-12-14

[Architecture, demo and release gates](../architecture/LATTICE.md). Local through 0033_lattice_notify. Four-process PostgreSQL invalidation, 12-user load, automated accessibility checks, keyboard list navigation, 10,100-element tests, Snippets and Repository project links verified. Resource grants, paged neighborhoods, typed drag wiring, one-step undo, private views, Canvas references, Core MCP and opt-in Intelligence citations are implemented. See the report for remaining rollout gates.
