# VOID Lattice · Local implementation report

## Launch

From the Core checkout with its dependencies installed and PostgreSQL tools on PATH, run the following for a new disposable workspace.

```sh
VOID_LATTICE_SCALE=1 VOID_LATTICE_DEMO=1 VOID_CANVAS_INTELLIGENCE_DEMO=1 bash examples/orbit-canvas/dev.sh
```

Open http://127.0.0.1:3316/login and use canvas-owner@example.com with password void-local-canvas. Select Canvas Lab A. Open Market, install ORBIT Canvas and approve its requested scopes. Open ORBIT Canvas, create a board called Atlas map, place a rectangle and save. Open Workspace → Lattice. Each fresh launch starts a new database. Ctrl+C stops the launcher.

Select references research on Atlas map, choose Field observations and connect. Select research project on Field observations, change Atlas to Beacon and reconnect. Inspect the paper in Researches. Disconnect from the inspector or change the paper in Researches and refresh the graph. Disable Canvas from All Apps and refresh. Switch to Canvas Lab B to verify isolation.

When ../apps/orbit-snippets and ../apps/orbit-repository are present, the launcher offers both through the local VDK. Install each from Market. Open My Apps → ORBIT Snippets → New note or Projects → Atlas → Project apps → Repositories → New note. Save a title, then choose Lattice links → Lattice. Inspect the reference in a second browser signed into the same workspace. In Lattice, select the note and Open record. The workspace repository catalogue remains sandboxed and excluded.

With VOID_LATTICE_SCALE=1, Canvas Lab B contains 100 projects and 10,000 studies. Press Enter in Search elements to find Field study 09999 across pages. Use Load neighborhood to see its project. Without the flag, Lab B starts empty.

## Phases 1–3 · VEP and engine

GET /api/v1/lattice/{workspace_id} returns a no-store envelope. The VEP v1 snapshot includes workspace, nodes, directed edges and editable port pairs. Core node type and resource UUID plus workspace identify the resource. Application nodes include installation, app-qualified type, module, revision, digest and record UUID. The client uses UUID within one snapshot. Ambiguous UUIDs fail closed. Updated timestamps represent resource changes. Only active visible resources appear.

The registry in apps/api/src/services/lattice.py maps project to project, research and applied competition sources to document, task to task, and competition and calendar to event. Projects and research are soft-delete aware. Task project, task competition, task parent, project competition, source evidence and board hosting are read-only projections. Standalone files and submission artifacts are deferred.

POST the following shape to the same route, with actual UUIDs. The backend resolves both endpoints and ignores no extra input.

```json
{"source":"paper-uuid","port":"research_project","previous":null,"target":"project-uuid"}
```

Use null previous to connect, null target to disconnect and two distinct IDs to reconnect atomically. A stale single-valued destination returns 409. Editable outputs are research_project and research_event (one per paper per kind), depends_on (many, acyclic, dependent to prerequisite), references_project and references_research (one per record per target kind). Target type determines the input. Research edits update the native row. Dependency edits update task_dependencies. Reconnect rolls back on failure. Only Lattice writes append actor, workspace, time and change to lattice_events. Native edits are projected directly and retain their original audit behavior.

## Phases 4–6 · Explorer and Canvas

Use apps/web/src/app/(dashboard)/dashboard/lattice/page.tsx. Drag an output to a compatible title, then confirm. The inspector also supports a searchable paged destination picker. Undo sends the inverse of the last change through the same mutation endpoint, including visibility, prior target and cycle checks. Select the same source again to see Undo. There is no persistent undo stack.

Drag headers or focus titles and use arrows with optional Shift. Fit graph, reset, zoom, group connected components on desktop, filter by type, and highlight one to three hops or the shortest undirected path on the loaded page. Press Enter to search server-side. Load neighborhood pins one element. Trace across pages calls GET /path with start, end, direction and depth. Breadth-first expansion joins the visible projection at every hop. Eight hops and 1,500 candidate edges bound exploration. Truncation is reported separately from an empty result.

Save on device stores layout, zoom and type in local browser storage. My views uses GET, PUT and DELETE /views. Each user can store 12 named views per workspace with up to 500 manual positions, zoom, scroll, type, server search, anchor and current cursor. Restoration re-queries resources. View settings contain IDs and user-entered search text. They do not snapshot node content or navigation history. Revision checks reject stale replacements and deletes, including after name reuse. Workspace row locks serialize writes. See views.tsx and apps/api/src/services/lattice_views.py.

The examples/orbit-canvas development manifest opts workspace and project boards into VEP. Save a board, open its Lattice menu and connect a project or research paper. A reference stays separate from project containment. Open record returns to the original board. See apps/web/src/components/extensions/lattice-links.tsx. The external Canvas repository and signed artifacts are unchanged. Release requires a new reviewed artifact and consent.

## Phases 7–9 · VDK, agents and docs

See packages/vdk/index.d.ts, packages/vdk/bin/void-vdk.mjs and packages/app-specification/manifest-v1.schema.json. Manifest validation checks consent and declarations. Artifact verification checks the bound hosted collection and rejects sandbox mappings. V1 supports visual, document, entity and dataset application primitives. Only explicitly mapped titles and metadata are projected. No extension code runs in the graph. The synthetic maps test reuses the Canvas fixture with a new identity and type. Two independent 0.1.1 development manifests exercise this path. orbit.snippets maps the snippets collection to a document. orbit.repository maps only the project-references partition to an entity. The host exposes lattice_enabled per module. The note board resolves deep links with board.get(id) through GET /extension-host/workspaces/{workspace}/modules/{installation}/{module}/notes/{record_id}, preserving project_id for project tabs and repeating authorization even for records outside the first page. No note bodies enter the graph.

The OAuth lattice:read tool lattice_get_neighborhood returns up to 20 adjacent Core edges for one authorized element, with IDs and provenance wrapped as untrusted data. Application data is excluded from this tool. For the local demo open Void Agent, unlock with void-local-intelligence, select Atlas as project, enable Lattice and ask what is linked to Atlas. Open a citation to focus its neighborhood. The demo uses a deterministic model. apps/api/src/services/ai_service.py uses up to 12 Core relationships as untrusted evidence, rechecks access before retries and after generation, and drops stale results. App knowledge has separate consent. Agent mutation tools remain deferred. Human and Agent guides live at /docs/human/lattice and /docs/agents/lattice. The builder context pack includes the agent guide.

## Phase 10 · Verification and rollout limits

The server requires workspace.read and membership. Core projections use resource read filters and grants. Tasks include creator, assignee and readable parent contexts. Calendar entries are workspace-scoped. Editing requires an editable source and visible endpoints. Project boards follow project visibility and update rights. Workspace boards require non-private managers. App visibility depends on the installation, consent, scopes, digest and artifact status. MCP adds OAuth scope and workspace constraints. Revocation applies on the next authorized request.

### Live synchronization

For a loopback development instance, services/lattice_live.py collects ORM changes and signals after commit. Lattice edits explicitly mark the workspace for supplemental SQL writes. Rollback discards pending signals. A watch fingerprint describes only the caller's authorized page. The client sends it as since on the same route. An unchanged request waits up to 14 seconds with the database connection released. On a signal, the API rechecks the bearer, membership and projection before returning changed data. Graph and path endpoints start a fresh PostgreSQL REPEATABLE READ snapshot for each evaluation. Authentication, visibility, nodes, edges and current destinations share that snapshot. The transaction ends before the next idle wait. Invisible edits do not produce a visible change. A timeout renews the watch. use-live-lattice.ts cancels obsolete client subscriptions and refreshes the active query. The graph and focused record references participate. Pickers and traces still refresh periodically.

Migration 0033_lattice_notify installs PostgreSQL triggers covering native resources, permissions, relationships, installation state and storage. After commit, PostgreSQL sends a routing hash of the workspace UUID or a broad wake signal for tables without that key. The hash is a routing hint and carries no authorization. Changes to unrelated workspaces cannot be returned by the filtered read. Rollback sends nothing. Database triggers operate independently of the listener flag.

The local demo enables LATTICE_DISTRIBUTED_ENABLED. Each persistent API process holds one dedicated asyncpg session listening on void_lattice_v1. Reconnection backs off from 0.5 to 15 seconds and wakes all waiting readers after resubscription. A 30-second heartbeat checks stalled connections. Notifications are best-effort. Recovery reads the latest authorized state and may coalesce several updates. This transport does not replay individual changes.

Hosted mode keeps periodic refresh. Before hosted use, validate a direct or session-pooled PostgreSQL connection, connection budgets, notification queue health, broad invalidation load and the long-poll request lifetime. A transaction-pooled or ephemeral API worker cannot guarantee a persistent LISTEN session. Simultaneous layout editing and document coauthoring are separate work.

### Navigation and access

List view offers text buttons for the same elements and editable outputs without requiring pointer dragging or zoom. Enter moves to the relationship inspector, Escape restores focus, and incoming and outgoing links have text labels. Keyboard moves announce direction and distance. Note deep links focus the rendered article. The graph also supports Skip to inspector, visible focus and forced-color outlines.

Graph reads use UUID keyset pagination with after, limit (default 160, maximum 200), search, kind and focus. The anchor is additional. Pages show up to 1,000 edges between loaded nodes and expose edges_truncated. Single-valued outputs resolve visible current destinations even outside a page. Use focused neighborhoods to see links crossing pages. These bounds limit returned data. Graph and path requests set a five-second local PostgreSQL statement timeout. A typed UUID array bounds page selection for edges. Task mutation follows only reachable prerequisites using a recursive query under the existing workspace lock. Deep chains remain expensive. Many-host saturation testing, cleanup of deleted targets, concurrent lifecycle review, physical touch and assistive technology testing remain open.

Migrations apps/api/alembic/versions/0030_lattice.py and 0031_lattice_views.py create lattice_references, lattice_events and lattice_views. 0032_lattice_targets.py indexes workspace and target for incoming supplemental links. 0033_lattice_notify.py adds reversible invalidation triggers. No native backfill. Roll back callers and export all three tables before any downgrade. Downgrade loses references, history and views. Native changes survive. Only disposable local PostgreSQL was migrated. No rollout is implied.

## Verification on 14 December 2026

161 API tests including opt-in scales, 6 VDK tests and 3 Repository worker tests passed. The Next.js build and 21 public guide exports passed. The 0033 upgrade, downgrade and re-upgrade ran on disposable PostgreSQL. Alembic reported no drift. apps/api/tests/test_lattice.py covers tenant denial, grants, stale changes, native edits, cycles, disable, MCP scope, revoked Intelligence evidence, private views, hidden intermediates and a 226-node two-page path. An earlier in-process sample of 160 nodes and 80 links took 11.2 ms. Two concurrent reconnects returned 200 and 409. These are local observations, not capacity guarantees.

For the Chrome flow start a fresh demo as above, then run the following from Core with playwright-core available. VOID_PLAYWRIGHT_MODULE can point to its index.mjs.

```sh
VOID_LATTICE_DEMO=1 VOID_CANVAS_INTELLIGENCE_DEMO=1 node examples/orbit-canvas/smoke.mjs
VOID_LATTICE_SCALE=1 node examples/orbit-canvas/lattice-live.mjs
```

Chrome exercised installation, drawing and saving, Canvas references, drag, undo, reconnect, page reload, path tracing, keyboard movement, named view restoration and opening an Intelligence citation. Earlier checks at 1440, 768 and 375 px found no document overflow. The two-browser flow verified separate sessions, commit propagation, live disable and re-enable, project deep links, sandbox exclusion, inspector focus and Escape. List view had no document overflow at all three widths. Physical device and screen reader validation remain pending.

### Local measurements

Run from apps/api with VOID_TEST_DATABASE_URL configured for a disposable local PostgreSQL database at migration head. The benchmark fixture rolls back its dataset.

```sh
LATTICE_SCALE=1 .venv/bin/python -m pytest tests/test_lattice_scale.py -qs
```

The in-process HTTP fixture used 100 projects and 10,000 research rows with 100 papers per project. The 51 cursor pages returned 10,100 distinct IDs. No network or external model was involved.

| Operation | Samples | Median ms | p95 ms |
| --- | ---: | ---: | ---: |
| Page of up to 200 | 51 | 93.8 | 97.9 |
| Title search | 20 | 17.6 | 24.4 |
| Neighborhood | 20 | 55.6 | 66.2 |
| Two-hop path | 20 | 15.9 | 39.0 |
| Research reconnect | 20 | 4.6 | 7.2 |

A separate single-hub fixture measured first-page medians of 22.1, 23.6 and 24.5 ms at 100, 500 and 1,000 nodes across five requests per size. A 1,000-edge cycle rejection varied from 236 to 626 ms. Investigate deep chains before scaling writes.

In a warm Chrome development session the first 160 titles appeared after 281 ms, grouping took 75 ms, fit took 66 ms and paging took 250 ms. Interaction times include Playwright and two frames. The tab reported 126 MiB of JS heap after paging, including the dashboard and dev runtime. New Snippets and Repository notes appeared in the other session in 204 and 203 ms respectively. Initial local regression goals are a page median below 125 ms, navigation below 500 ms and cross-session updates below one second on comparable hardware. These are exploratory targets, not service guarantees.


## Distributed readiness tests · 14 December 2026

Run the following from Core with PostgreSQL tools available. The load harness owns a temporary Unix-socket-only cluster and two loopback Uvicorn processes. It generates distinct signed test sessions, disconnects only its two test listeners to simulate an outage, then removes the temporary cluster. The browser test requires a running local demo, Chrome, playwright-core and axe-core. VOID_AXE_PATH can specify the local axe.min.js file. VOID_CANVAS_WEB_URL overrides the default loopback port 3316.

```sh
(cd apps/api && .venv/bin/python tests/lattice_load.py)
(cd apps/api && LATTICE_SECONDS=60 LATTICE_WATCHERS=1 .venv/bin/python tests/lattice_load.py)
node examples/orbit-canvas/lattice-accessibility.mjs
```

A write on worker A reached a waiting reader on B in 179 ms. The harness verified foreign workspace denial, rollback, a hidden change, grant revocation, listener loss and recovery of a direct SQL update during disconnection.

The initial baseline before snapshot hardening used 12 distinct users for 120.2 seconds against 10,100 resources. Two writers reconnected separate research items every 350 ms plus response time. Ten readers paused 200 ms between requests, including one restricted member. All 5,648 requests succeeded, about 47 requests per second. These are local end-to-end HTTP samples including client decoding.

| Operation | Requests | p50 ms | p95 ms | p99 ms |
| --- | ---: | ---: | ---: | ---: |
| Reconnect | 665 | 7.6 | 24.2 | 51.5 |
| Restricted read | 565 | 8.9 | 21.9 | 49.3 |
| Search | 1,579 | 24.4 | 54.9 | 74.3 |
| Neighborhood | 1,453 | 38.2 | 87.2 | 114.4 |
| Page | 1,386 | 38.0 | 108.8 | 138.1 |

### Concurrent watcher regression

In the first mixed run, three responses lost a relationship because a reconnect could commit between the node and edge queries. After the snapshot fix, a 60.3-second repeat with 12 users including four watchers across two API processes completed 2,396 requests without errors. The test now requires exactly one relationship for each watched paper and checks both endpoint IDs and the current destination. All 654 live updates passed. The run also included four initial reads, 331 writes, 277 restricted reads, 520 searches, 216 neighborhood queries and 394 pages. The p95 was 22 ms for writes, 150.4 ms for pages and 403 ms for watch calls. A watch call includes time waiting for the next write. A single cross-process delivery measured separately took 186 ms.

These are single-host tests with two processes, a local socket, and signed synthetic user sessions. They do not establish internet latency, pooler compatibility, hours-long stability or a production concurrency ceiling.

### Accessibility checks

Chrome and axe-core 4.11.4 checked the Lattice region in graph, wiring, expanded list and 320 px states. The selected WCAG A and AA rules returned zero violations and zero incomplete checks. The Chrome accessibility tree exposes the graph, inspector, source description on a port and search box. The script also tests keyboard activation, Escape and Cancel focus return, forced-color skip navigation, reduced-motion preference and reflow at 320, 375, 768 and 1440 px. Zoom icons measured 14.9 to 1 contrast. These checks do not certify WCAG conformance. A human screen reader and physical device pass remains open.

## Rollout checks

Vercel uses periodic reads without long polling or a listener. Leave LATTICE_DISTRIBUTED_ENABLED unset on Vercel. The server checks authorization and the current page before replying to a matching revision. Reuse is limited to the same account, workspace and query. Apply migrations 0030 through 0033 to the backend database before enabling use. Publishing an app manifest requires a reviewed release and fresh consent.

Run these checks from Core with local PostgreSQL tools available.

```sh
(cd apps/api && LATTICE_REPLICAS=4 LATTICE_WATCHERS=1 LATTICE_SECONDS=300 .venv/bin/python tests/lattice_load.py)
(cd apps/api && LATTICE_REPLICAS=4 LATTICE_SERVERLESS=1 .venv/bin/python tests/lattice_load.py)
node examples/orbit-canvas/lattice-reader.mjs
```

Four local processes completed 12,820 requests across 12 users in 300.2 seconds without errors. Page p95 was 93.8 ms and write p95 was 14.4 ms. Peak sampled worker RSS was 135.7 MiB. The Vercel entry point test used four local processes and no pinned sessions. A 200-node page returned 57,300 bytes and an unchanged poll returned 67 bytes. Actual Vercel operation and testing on separate machines remain unverified.

The reader script uses Playwright, esbuild and @guidepup/virtual-screen-reader. It checks the simulated spoken output for graph, list and inspector controls. Native VoiceOver speech validation remains open.

## Production deployment & UI/MCP updates · 2026-12-15

- **Production database & Vercel**: Production Supabase PostgreSQL is at `0033_lattice_notify` (`head`) with `lattice_references`, `lattice_events`, `lattice_views`, `lattice_invalidate()`, and `lattice_signal` triggers installed. Both `void` (API) and `void-eua6` (Web) are deployed on Vercel using periodic refresh (`LATTICE_DISTRIBUTED_ENABLED` unset).
- **Canvas UI**: `/dashboard/lattice` renders full-bleed inside the main pane with a responsive icon dock (top on desktop, single-row bottom slider on mobile), fullscreen/minimize toggle, floating draggable inspector, 1-pointer drag panning, 2-pointer/trackpad pinch-to-zoom, color-coded Blueprint-style direct wire connect/disconnect, and staged Save/Revert with workspace-wide React Query invalidation.
- **MCP tools (`lattice:read` & `lattice:write`)**: Core MCP exposes `lattice_get_neighborhood` (with opt-in `include_apps` requiring `extensions:read`), `lattice_search_elements`, `lattice_find_path`, `lattice_list_events`, `lattice_list_views`, `lattice_set_relationship`, and `lattice_manage_view`. All 12 tests in `apps/api/tests/test_lattice.py` pass against PostgreSQL `0033_lattice_notify`.
