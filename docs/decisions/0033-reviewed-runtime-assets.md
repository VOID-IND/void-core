# 0033 · Reviewed assets, computing and collaboration

Design only. Keep v1 packages and the frame CSP unchanged in API 1.2. This document specifies the next review gates. No hosted service or new runtime capability is required.

## Findings

- G13. The opaque iframe uses a nonce for its one module. The CSP fallback blocks blob workers. A general worker exception would let an app generate unreviewed code. A dedicated worker can still use network APIs and dynamic imports unless separately constrained.
- G14. CLI build.ts emits one entry. Core app_artifact.py permits exact member equality, a 4 MiB compressed archive, 8 MiB expanded, 5 MiB JS and 1 MiB CSS. app-frame.tsx hashes the entire archive before unpacking. Dynamic import bundled inline only defers evaluation.
- G17. A records-changed port event has neither a durable sequence nor membership semantics. Lattice notifications invalidate graph views and do not constitute a document feed.
- G18. canonical_json sorts keys with compact separators and ASCII escapes. A BMP character outside ASCII typically costs six bytes, an astral character twelve. This routine also anchors immutable hashes. Replacing it globally breaks verification.

## Proposed asset graph

1. Require a new runtime version. The CLI produces a deterministic table sorted by normalized ASCII member path. Each entry has role, SHA-256 over exact uncompressed bytes, size, media type and static dependency IDs. Keep aggregate limits above, cap at 32 executable members, reject symlinks, duplicate or aliased names, traversal, remote imports, unknown roles, cycles and undeclared members. Build only literal split points into a finite registry. No URLs supplied by a frame.
2. Bind the table inside the manifest, itself inside the reviewed archive. The trusted verifier recomputes every member digest while streaming bounded decompression. Reviewers inspect the complete closure including dormant chunks, workers and dependency changes for the exact commit. One approval binds the immutable archive SHA-256. Changed code requires new release and review.
3. Store immutable content once by hash. An authenticated host requests a declared ID under installation, revision and digest. Verify current actor, partition, approval, status and closure membership before any response, including cache hits and 304. Hash bytes before use. Keep a private bounded memory LRU keyed by session, workspace, installation, revision, release and asset digest. Evict on logout, revoke, update or integrity error. Never cache bearer tokens. Prefetch only authorized entry dependencies. Measure first paint, transfer and peak memory on cold and warm loads.
4. Do not execute chunk bytes in the dashboard origin. Prototype a trusted loader in a separate opaque execution context with a fixed hash-only script policy and closed dependency registry. Require browser tests proving dynamically introduced code, remote scripts and modified imports cannot run. If browser support cannot enforce this, keep the current single verified bundle.

## Proposed compute isolation

Use a separate credentialless execution origin with an independently locked worker response CSP. Permit only a reviewed, self-contained static entry addressed by the approved digest. Disable fetch, importScripts, dynamic import, nested workers, shared memory, persistence and host credentials. Require proof of isolation across supported browsers before enablement. Bridge through a dedicated MessagePort with typed structured-clone messages, bounded queues and a 1 MiB message limit. Start with one job per frame and a two-second deadline. Terminate on timeout, navigation, revoke or memory pressure. Workers receive explicit data, never a storage port. Keep cooperative main-thread chunks as fallback. This does not authorize headless JS in Core. A server runner would require disposable OS isolation, independent CPU/memory/egress enforcement, and reauthorization of every proposed mutation.

## Proposed storage and transport

Keep manifest, ledger and artifact bytes unchanged. Add an explicit per-record accounting version in a future migration. Count compact UTF-8 only after validating Unicode, bounded depth and canonical numeric forms against shared Python/JS fixtures. Backfill in resumable pages under installation locks, dual report totals, compare hashes and atomically flip an installation after consent. Enforce the old limit during rollback eligibility. Never silently reinterpret old quotas.

Start collaboration with authenticated short polling and bounded incremental pages over a PostgreSQL transactional outbox. Partition by installation, project and document. Sequence committed revisions only. Recheck actor, approval and visibility before emitting identifiers, then refetch through storage. Expire cursors and resnapshot on gaps. Clients deduplicate by sequence and revision and never echo notifications as writes. Presence requires independent opt-in, short TTL, per-user limits and no record text. Revoke subscriptions on access change. Optional LISTEN/NOTIFY may wake pollers without becoming the source of truth. Test dropped events, slow readers, reconnects, two workspaces and revocation before considering persistent connections.
