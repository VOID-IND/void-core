# ARCHITECTURE DECISION RECORD INDEX — VOID

This index catalog tracks all consequential architectural decisions made in VOID.

| ADR ID | Title | Status | Date | Decision Summary |
| :--- | :--- | :--- | :--- | :--- |
| [ADR-0001](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/decisions/0001-hybrid-relational-custom-properties.md) | Hybrid Relational Custom Properties | `Accepted` | 2026-11-27 | JSONB attribute cache + GIN indexing + normalized definitions + relational junctions for entity references. |
| [ADR-0002](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/decisions/0002-unified-identity-for-standard-and-private-members.md) | Unified Identity for Standard & Private Members | `Accepted` | 2026-11-27 | Single `users` table with `scoped_workspace_id` and polymorphic credentials, sharing a single CapBAC authorization engine. |
| [ADR-0003](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/decisions/0003-git-inspired-block-level-branching-and-three-way-merge.md) | Block-Level Branching & 3-Way Merging | `Accepted` | 2026-11-27 | Materialized revision snapshots with SHA-256 block hashes, advisory locking (`pg_advisory_xact_lock`), operational data kept shared. |
| [ADR-0004](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/decisions/0004-postgresql-backed-transactional-job-scheduling.md) | PostgreSQL Transactional Job Queue | `Accepted` | 2026-11-27 | `scheduled_jobs` table using `FOR UPDATE SKIP LOCKED`. Zero Redis requirement for Phases 0–3, 100% ACID consistency. |
| [ADR-0005](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/decisions/0005-multi-tier-ssrf-hardened-ai-ingestion-pipeline.md) | Multi-Tier SSRF-Hardened AI Ingestion | `Accepted` | 2026-11-27 | Pre-flight DNS validation against private IPs + Tier 1 HTTP + Tier 2 Headless Browser + human approval for proposal diffs. |
| [ADR-0006](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/decisions/0006-modular-monolith-fastapi-nextjs.md) | Modular Monolith with FastAPI and Next.js | `Accepted` | 2026-11-27 | Next.js 15 App Router Frontend + FastAPI Python 3.12 Backend + PostgreSQL 16. Fast velocity, low hosting cost. |
| [ADR-0007](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/decisions/0007-supabase-as-managed-cloud-database-and-storage.md) | Supabase as Managed Cloud PostgreSQL & Storage | `Accepted` | 2026-11-27 | Supabase provisions managed PostgreSQL 16 & S3-compatible storage. FastAPI connects via asyncpg for 100% domain logic control. |
| [ADR-0008](0008-declarative-extension-contract-first.md) | Declarative Extension Contract First | `Accepted` | 2026-12-11 | Strict manifest v1, local server validator and a declarative first runtime within the monorepo. |
| [ADR-0009](0009-private-app-registry-consent.md) | Publisher Ownership and Private Workspace Consent | `Accepted` | 2026-12-11 | Owner-bound publication, append-only release metadata, workspace offers and explicit scoped consent. |
| [ADR-0010](0010-verified-artifacts-installation-lifecycle.md) | Verified Packages and Installation Lifecycle | `Accepted` | 2026-12-11 | Bounded immutable packages, revisioned consent, revocation and storage-compatible rollback. |
| [ADR-0011](0011-installation-scoped-storage.md) | Installation-Scoped Credentials and Logical Storage | `Accepted` | 2026-12-11 | Expiring storage-only tokens, pinned schemas, transactional quotas and composite ownership. |
| [ADR-0012](0012-declarative-host-and-vdk.md) | Declarative Host and VDK | `Accepted` | 2026-12-11 | Core-rendered board descriptors, scoped host partitions and a private VDK. |
| [ADR-0013](0013-local-catalog-whiteboards.md) | Local Catalog and Hosted Whiteboards | `Accepted` | 2026-12-11 | Verified offers, declarative whiteboard records and revisioned installation availability. |
| [ADR-0014](0014-sandbox-worker-ui.md) | Local Sandbox Worker UI | `Accepted` | 2026-12-11 | Opaque-origin frame, CSP-restricted worker and revision-bound storage bridge. |
| [ADR-0015](0015-private-marketplace-review.md) | Private Marketplace Source Review | `Accepted` | 2026-12-11 | Repository and commit verification, independent workspace review and atomic offers. |
| [ADR-0016](0016-developer-portal-repository-links.md) | Developer Portal Repository Links | `Accepted` | 2026-12-11 | Publisher ownership, numeric GitHub repository identity and atomic upload-to-review. |
| [ADR-0017](0017-local-github-vdk-builds.md) | Local GitHub VDK Builds | `Accepted` | 2026-12-12 | Pinned source builds, isolated data packaging and commit-to-artifact provenance. |
| [ADR-0018](0018-local-github-build-queue.md) | Local GitHub Build Queue | `Accepted` | 2026-12-12 | Durable background execution, leased claims, deduplication and publisher retries. |
| [ADR-0019](0019-local-build-logs-and-cancellation.md) | Local Build Logs and Cancellation | `Accepted` | 2026-12-12 | Bounded per-attempt logs and atomic cancellation against publication. |
| [ADR-0020](0020-hosted-extension-platform.md) | Hosted Extension Platform | `Accepted` | 2026-12-12 | Explicit HTTPS deployment gates and a companion Vercel daemon for the PostgreSQL build queue. |
| [ADR-0021](0021-workspace-tool-discovery.md) | Workspace Tool Discovery | `Accepted` | 2026-12-12 | Read-only metadata from active, consented installations and pinned artifacts. |
| [ADR-0022](0022-workspace-tool-invocation.md) | Workspace Tool Invocation | `Accepted` | 2026-12-12 | Pinned read-only storage count, transactional limits and workspace audit. |
| [ADR-0023](0023-workspace-extension-knowledge.md) | Workspace Extension Knowledge | `Accepted` | 2026-12-12 | Consented retrieval from declared installation collections with explicit provenance. |
| [ADR-0024](0024-intelligence-application-knowledge.md) | Application Knowledge in VOID Intelligence | `Accepted` | 2026-12-12 | Versioned VDK retrieval, hosted record permissions and revalidated citations. |
| [ADR-0025](0025-workspace-market-experience.md) | Workspace Market and My Apps | `Accepted` | 2026-12-12 | Storefront discovery, workspace listing withdrawal and fresh installation identities. |
| [ADR-0026](0026-central-marketplace-control.md) | Central marketplace review | `Accepted` | 2026-12-12 | Separate developer opt-in, Control authentication and global review. |
| [ADR-0027](0027-control-password-sign-in.md) | VOID Control password sign-in | `Accepted` | 2026-12-12 | Preconfigured administrator and throttled password verification. |
| [ADR-0028](0028-marketplace-self-service-source.md) | Self-service marketplace source | `Accepted` | 2026-12-13 | Publisher proof, repository-scoped GitHub App credentials and private artifact review. |
| [ADR-0030](0030-code-apps-and-dev-sessions.md) | Code apps and dev sessions | `Accepted` | 2026-12-15 | Sandbox runtime for SDK-built apps, verified frames, 5 MiB bundles and creator-only live previews. |

- [0031 Transactional extension commands](0031-storage-actions.md)
- [0032 Projected records and host capabilities](0032-projections-bridge.md)
- [0033 Reviewed runtime assets and collaboration, design only](0033-reviewed-runtime-assets.md)
- [0034 Reversible trash in Lattice](0034-reversible-trash.md)

- [0035 Isolated application planners](0035-isolated-planners.md)
