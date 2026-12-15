# ADR 0030 · Code apps and creator-only dev sessions

Accepted, 15 December 2026. Supersedes the local-only limits of [ADR 0014](0014-sandbox-worker-ui.md) for apps built with the public SDK.

## Decision

Manifest v1 gains `runtime: {"type": "sandbox", "entry": "app/…js", "styles"?: "app/…css"}`. A code app ships a publisher-built browser bundle that is reviewed like any other package. Core runs it in an opaque-origin `srcdoc` frame (`sandbox="allow-scripts allow-forms"`). The frame has a meta CSP of `default-src 'none'` and `connect-src 'none'`, with a nonce on the single module script. Before anything runs, the frame downloads the exact package and checks its SHA-256 against the installation's pinned digest. The bundle talks to Core only through bridge protocol v1, a `MessagePort`. The SDK in `VOID-IND/void-sdk` (`@void-platform/sdk`) and Core's vendored copy (`app-bridge.ts`) implement both sides. `test-app-bridge.mjs` detects drift between them.

Code apps use the existing installation, consent, extension storage, revocation and update machinery. Modules declare no `entry`. Records use the same `workspace` and `project:<uuid>` partitions as Core-hosted boards, so Lattice, Intelligence retrieval, tools and quotas need no app-specific code. The API rechecks CapBAC, consent, the pinned revision, the unrevoked artifact, the declared collection and the schema on every call.

The platform API version is now `1.1.0`. Code apps require `platformApi.minimum` of at least `1.1.0`, so older hosts refuse them. Existing manifests (`1.0.0` up to `2.0.0`) remain compatible, and their digests are unchanged.

## Limits

The JS bundle may be 5 MiB and the CSS 1 MiB. The compressed package may be 4 MiB, which keeps uploads and downloads under the 4.5 MB serverless body limit, and the expanded package 8 MiB. Code app packages use deflate level 9 with `fflate@0.8.3`. Declarative packages stay stored without compression and keep their 512 KiB limit. The build worker and `void pack` produce byte-identical packages, which `test_server_build_matches_void_pack_byte_for_byte` checks.

## Dev sessions

`void dev --live` creates a creator-only session in `app_dev_sessions`, added by migration `0034_app_dev_sessions`. Its records live in `app_dev_records`, separate from extension storage. Sessions never appear in Market, My Apps, Lattice, Intelligence or other members' views.

- The bundle passes the same package verification as a release.
- The developer approves the scopes in VOID. A build that asks for new scopes pauses data access until the developer approves again.
- Each developer may have 3 active sessions and 120 uploads per hour. A session holds at most 1000 records and expires after 24 hours of inactivity.
- The page polls for new revisions.

## Rollout

Both features are off by default. Set `APP_RUNTIME_ENABLED` to let packages be admitted and run, and `DEV_SESSIONS_ENABLED` for live sessions. They also require the private registry and a local or hosted extension platform.

Control's package download cap is now 4 MiB.

Contract: `void-sdk/docs/HOST_SPEC.md`.
