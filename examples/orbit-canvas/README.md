# ORBIT Canvas

ORBIT Canvas is the independent `orbit.canvas` app. Release `0.3.0` contributes whiteboard views and knowledge providers to the workspace and its projects. Its verified VDK package declares the views, provider projections and collection schema. The local API stores boards in installation-scoped extension storage.

## Start the local demo

Install the repository's web and Python dependencies first. The demo uses Node 20+, pnpm, a Python 3.12+ API virtualenv, and PostgreSQL 16+ client and server commands on your PATH.

```sh
pnpm install --frozen-lockfile
python3.12 -m venv apps/api/.venv
apps/api/.venv/bin/pip install -r apps/api/requirements.txt
bash examples/orbit-canvas/dev.sh
```

The launcher starts PostgreSQL on port 55436, FastAPI on 8316, and Next.js on 3316. All bind to loopback. It creates a fresh temporary database, applies Alembic head, seeds a verified test owner and two workspaces, and uses `void-vdk offer-local` to stage the verified release in both catalogs. Keep this terminal running while using the demo. The next launch starts with fresh workspaces.

Open [local VOID](http://127.0.0.1:3316/login). Sign in as `canvas-owner@example.com` with password `void-local-canvas`.

1. Select **Canvas Lab A** in the workspace switcher. Open **Apps → Install** on the ORBIT Canvas card. Review the requested scopes and eligible knowledge collections, then choose **Approve and install**.
2. Open **ORBIT Canvas** in the workspace sidebar. Select **New whiteboard** and enter a title.
3. Pick **Rectangle**, **Ellipse**, **Line**, or **Arrow** and drag on the board. For **Text**, enter the text and click its destination. **Place at center** is available from the keyboard. Choose **Save whiteboard**, then **Close whiteboard**. Select **Open** next to the title to reload it.
4. Switch to **Canvas Lab B** and install there through **Apps**. Its board list starts empty. Boards created in each workspace stay in that workspace. A project's **Canvas** view also has its own storage partition.
5. In **Canvas Lab A → Apps**, choose **Disable** and observe the sidebar entry disappear. Open **Projects** to use Core. Return to **Apps → Enable** and reopen the saved board. **Uninstall → Uninstall app** revokes the installation permanently. Its records are retained and inaccessible through the app. Workspace B and Core continue to work.

Each board holds up to 40 elements and is subject to the extension storage record limit of 16 KiB. Release `0.3.0` preserves the `0.2.0` storage schema. When `0.3.0` is offered in a workspace with `0.2.0` installed, use **Apps → Review update → Approve and update** to keep the saved boards and approve the new provider scopes.

## Try Canvas in VOID Intelligence

```sh
VOID_CANVAS_INTELLIGENCE_DEMO=1 bash examples/orbit-canvas/dev.sh
```

1. Follow the installation and whiteboard steps. Add text such as **Launch review starts at 10 AM** and save.
2. Open [Void Agent](http://127.0.0.1:3316/dashboard/ai), unlock it with `void-local-intelligence`, and select or keep **RAG** mode.
3. Ask **When does the launch review start?** and open the **[K1] orbit.canvas** citation. The demo uses real Canvas storage and authorization with a deterministic local model response.
4. Disable Canvas in **Apps** and repeat the question. The saved whiteboard is no longer retrieved, and its earlier citation can no longer be opened.

Set `VOID_CANVAS_INTELLIGENCE_DEMO=1` on the browser test command below to run the complete Intelligence check against this demo.

## Run the browser test

Start a fresh demo first. In another terminal, from the repository root, use an installed Google Chrome and a temporary Playwright driver:

```sh
orbit_test_tools=$(mktemp -d)
npm install --prefix "$orbit_test_tools" playwright-core@1.66.0
VOID_PLAYWRIGHT_MODULE="$orbit_test_tools/node_modules/playwright-core/index.mjs" \
  VOID_CANVAS_SCREENSHOTS=/tmp/void-canvas-screens \
  node examples/orbit-canvas/smoke.mjs
```

The browser test signs in through the UI, approves both installations, draws and reopens real records, attempts a cross-workspace read, and exercises disable, enable and uninstall. It also creates and reopens the Core projects list during the lifecycle. A successful run leaves the test installations in their final states.

## Optional sandbox UI fixture

```sh
VOID_SANDBOX_DEMO=1 bash examples/orbit-canvas/dev.sh
```

This also offers a test-only **Sandbox Notes** package in both workspaces. Approve its storage scopes from **Apps** and open it from the sidebar. The sandbox smoke test runs against a fresh instance and covers real consent, storage, network and DOM isolation, and revocation while the frame is open.

```sh
orbit_test_tools=$(mktemp -d)
npm install --prefix "$orbit_test_tools" playwright-core@1.66.0
VOID_PLAYWRIGHT_MODULE="$orbit_test_tools/node_modules/playwright-core/index.mjs" \
  VOID_SANDBOX_SCREENSHOTS=/tmp/void-sandbox-screens \
  node apps/web/scripts/test-sandbox-ui.mjs
```

## Optional private marketplace demo

```sh
VOID_MARKETPLACE_DEMO=1 bash examples/orbit-canvas/dev.sh
```

The loopback launcher uses a verified publisher account and a synthetic GitHub source repository to submit a test release to **Canvas Lab A**. Sign in as `canvas-owner@example.com` with `void-local-canvas`. Go to **Apps → Marketplace reviews → Review**, check the commit, digest and permissions, and choose **Approve**. The release now appears in **Catalog → Install** and requires its own scope approval. Choose **Reject** with a note in a fresh demo to record a rejection. Canvas Lab B has its own empty marketplace.

To run the browser test against a fresh marketplace demo:

```sh
orbit_test_tools=$(mktemp -d)
npm install --prefix "$orbit_test_tools" playwright-core@1.66.0
VOID_PLAYWRIGHT_MODULE="$orbit_test_tools/node_modules/playwright-core/index.mjs" \
  VOID_MARKETPLACE_SCREENSHOTS=/tmp/void-marketplace-screens \
  node apps/web/scripts/test-marketplace.mjs
```

## Optional developer portal demo

```sh
VOID_DEVELOPER_DEMO=1 bash examples/orbit-canvas/dev.sh
```

This starts an isolated developer portal with a synthetic GitHub repository. The terminal prints the test package path.

1. At [local VOID](http://127.0.0.1:3316/login), sign in with `marketplace-publisher@example.com` / `void-local-canvas`. In **Canvas Lab A → Developer portal**, create the publisher with name `ORBIT`, slug `orbit`, and namespace `orbit`.
2. Link app ID `orbit.canvas` to `void-ind/marketplace-demo-source`. In **Submit a release**, choose that link, enter `1111111111111111111111111111111111111111` as the commit SHA, and select the `.voidapp` printed by the launcher. Click **Submit for review**.
3. In a separate browser session, sign in with `canvas-owner@example.com` / `void-local-canvas`. In **Canvas Lab A → Apps → Marketplace reviews**, approve or reject the submission. Rejecting requires a note.
4. In the publisher session click **Refresh status** in **Release history**. The status and review note persist on reload.

To run the browser test, start a fresh developer portal demo and set the package path printed by the launcher:

```sh
orbit_test_tools=$(mktemp -d)
npm install --prefix "$orbit_test_tools" playwright-core@1.66.0
VOID_PLAYWRIGHT_MODULE="$orbit_test_tools/node_modules/playwright-core/index.mjs" \
  VOID_DEVELOPER_PACKAGE="/path/printed/by/demo/orbit-canvas.voidapp" \
  VOID_DEVELOPER_SCREENSHOTS=/tmp/void-developer-screens \
  node apps/web/scripts/test-developer-portal.mjs
```

## Optional GitHub build demo

```sh
VOID_GITHUB_BUILD_DEMO=1 bash examples/orbit-canvas/dev.sh
```

1. Open [local VOID](http://127.0.0.1:3316/login) and sign in as `marketplace-publisher@example.com` with `void-local-canvas`. In **Canvas Lab A → Developer portal**, create publisher **ORBIT** with slug and namespace `orbit`.
2. Link `orbit.canvas` to `void-ind/marketplace-demo-source`. In **Submit a release**, select the link, enter `1111111111111111111111111111111111111111`, and click **Build and submit**. Watch **Builds** for the worker to submit the fixture package for review.
3. In a separate browser session, sign in as `canvas-owner@example.com` with the same password. Open **Canvas Lab A → Apps → Marketplace reviews → Review**. Inspect the commit, tree and artifact SHA-256, then approve the release. To install it, choose it from **Catalog** and grant its workspace permissions.
4. Click **Refresh status** in the publisher's **Release history** to see the approval.

To see a failure, queue a commit of 40 nines. **Retry build** runs the failed commit again and advances the attempt. Click **View logs** on the build row and switch between attempts to see each outcome.

To try cancelling a running build, queue `8888888888888888888888888888888888888888`. The fixture pauses the GitHub response for 12 seconds. Click **Cancel build** while it is queued or building, then open **View logs** to see the cancellation. A cancelled build can be retried.

Run the browser test against a fresh build demo. It checks concurrent duplicate submissions, per-attempt logs, retry, cancellation during a GitHub fetch, and marketplace approval for a successful build.

```sh
orbit_test_tools=$(mktemp -d)
npm install --prefix "$orbit_test_tools" playwright-core@1.66.0
VOID_PLAYWRIGHT_MODULE="$orbit_test_tools/node_modules/playwright-core/index.mjs" \
  VOID_DEVELOPER_TEST_BUILD=1 VOID_DEVELOPER_SCREENSHOTS=/tmp/void-github-build-screens \
  node apps/web/scripts/test-developer-portal.mjs
```
