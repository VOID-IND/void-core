# 0035 · Isolated application planners

Opt-in for local development and Vercel production. Keep storage.count and action.v1 available independently.
Apps need to reuse domain logic without an open frame. A raw CRUD tool cannot validate diagram
semantics. A privileged server plugin would receive authority outside its installation.

## Decision

Review app/tools.js alongside the UI in one immutable package. A planner.v1 contribution specifies
a module, collections, operations and closed input and output schemas. Require tools:execute and
renew consent on upgrades. Discovery and invocation use the existing MCP extension tools and
OAuth extensions:read, extensions:invoke and extensions:actions grants. Treat all app output as data.

Core verifies the installed artifact and digest and resolves actor and module access. Local calls use a
fresh QuickJS WebAssembly guest in a disposable subprocess for each round. Only JSON crosses the
boundary. The guest receives no host functions, secrets, filesystem or network handles. Node's
permission restrictions are additional containment. Core authorizes and executes every requested
read and mutation. Replace and remove require a previously read revision. Reserved UUIDs allow
references within the same batch. The installation lock, receipts, schema checks, quotas, rollback
preview and invocation audit remain in Core. A preview reserves no durable IDs.

Two read rounds of up to 16 requests each, 20 rows per query, 32 mutations, 256 KiB per exchange,
32 MiB guest heap, 512 KiB stack and a 600 ms guest interrupt bound each call. Core limits each
subprocess to 2.5 seconds, the planning operation to ten seconds and concurrency to four per API
worker. Failed attempts also consume a local rate limit. No long jobs or external I/O.

## Local operations

Use Node 24, run `npm ci --ignore-scripts` in tools/isolated-runtime and enable
ISOLATED_TOOLS_ENABLED, PRIVATE_APP_REGISTRY_ENABLED and APP_RUNTIME_ENABLED on a loopback development API.
Run apps/api/tests/test_isolated_tools.py and AXIOM tests/integration/void-core.mjs with disposable storage.

## Production on Vercel

Set ISOLATED_TOOLS_ENABLED=true on the production API only. Keep PRIVATE_APP_REGISTRY_ENABLED,
APP_RUNTIME_ENABLED and HOSTED_EXTENSION_PLATFORM_ENABLED true and HOSTED_EXTENSION_FRONTEND_ORIGIN
equal to the exact HTTPS dashboard origin without trailing slash. Redeploy. No schema change.
Preview deployments cannot run hosted planners. Use the automatic Vercel OIDC identity. Do not copy
project secrets, a Vercel access token or database credentials into app packages or sandbox settings.

The Python SDK requests a disposable Node 24 microVM with deny-all outbound policy, no open ports,
no app credentials and a 20 second execution limit. Each round runs a fresh process with a 600 ms
JS timeout, three second command budget, bounded stdout and discarded stderr. Node permissions
and vm contexts are additional safeguards. The microVM is the execution boundary. Only the reviewed
bundle, typed input, reserved identifiers and authorized reads enter it. Four transaction advisory
locks limit concurrent hosted calls across replicas. The overall planning deadline is 25 seconds.
The sandbox is destroyed before applying changes. Errors, quota exhaustion and provider failures
fail closed. There is no hosted fallback to a local process. Idempotent replays skip VM provisioning.

## Acceptance and rollback

Verify backend and dashboard deployments, then review the AXIOM 0.5.0 digest, install or update
with new consent, and reconnect OAuth at /mcp. Grant workspaces:read, extensions:read,
extensions:invoke and extensions:actions. Preview a small generic graph, commit, retry, edit,
open in AXIOM, reject a stale revision, then revoke and verify discovery and invocation deny access.
Watch invocation outcomes and Vercel Sandbox creation quotas. A 503 requires provider or identity
investigation. No live provider call is made by automated tests. Disable ISOLATED_TOOLS_ENABLED
and redeploy to hide and reject planner tools while retaining existing action.v1 support.
