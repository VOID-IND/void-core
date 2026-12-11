# ADR 0018 — Local GitHub Build Queue

- Status: Accepted
- Date: 2026-12-12

This supersedes the synchronous execution model in [ADR 0017](0017-local-github-vdk-builds.md). Its pinned source and VDK isolation rules still apply.

The local developer portal accepts build requests with HTTP 202. PostgreSQL creates the publisher build and its `scheduled_jobs` entry in one transaction. A unique repository link, workspace and commit key deduplicates concurrent requests and returns the existing build in any state. Workspace access and publisher ownership control enqueue, list and retry. The worker rechecks the requesting account, link and workspace before sourcing and again before publishing.

The local FastAPI process starts a dedicated build task when the existing marketplace, registry, portal and build gates are enabled. The build and reminder workers claim only their own job types. The build task uses `FOR UPDATE SKIP LOCKED` to claim work with a 90-second lease. GitHub retrieval and VDK packaging occur outside the claim transaction. An expired lease can be reclaimed with a higher attempt count. The worker checks that count and the active lease under a row lock before it commits an outcome. Artifact admission, marketplace submission and successful job completion share a transaction.

The developer portal polls for queued or running builds and shows the attempt count and errors. A failed build can be retried on the same record by supplying its latest attempt number. This prevents a delayed duplicate retry from restarting a newer failed attempt. A finished build retains its submission reference and the independent marketplace review and consent flow.

The queue is a local preview and disabled on Vercel. Hosted execution and arbitrary repository scripts remain outside this decision.
