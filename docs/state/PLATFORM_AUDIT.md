# Platform evolution audit

Reviewed 2026-12-11 against Core commit `0ba8dec`. Status describes the original audit snapshot. Hosted settings and production behavior require separate verification.

### Local follow-up

Revision `0012_core_schema` aligns Alembic and the ORM for the clean and legacy databases tested, and removes runtime schema initialization. Two-workspace API tests cover project, search, MCP and chat boundaries, including resource grants, private identities, attachments and revocation. See the [session handoff](SESSION_HANDOFF.md) for the verification scope and open deployment work.

## Current architecture

```mermaid
flowchart LR
    Browser["Next.js workspace and public share views"] --> API["FastAPI REST v1"]
    MCP["MCP clients"] --> OAuth["OAuth 2.1 or personal access token"]
    OAuth --> API
    API --> Auth["Identity and capability checks"]
    API --> DB[("Supabase PostgreSQL")]
    API --> Gemini["Gemini and external ingestion"]
    API --> Notify["Email and VAPID push"]
    API --> Jobs["Reminder worker outside Vercel"]
    Jobs --> DB
```

## Capability inventory

| Capability | Status | Evidence and boundary |
| --- | --- | --- |
| Frontend, navigation and design | IMPLEMENTED | Next.js 15 App Router, React 19, strict TypeScript, Tailwind 3 and Tiptap 3 per `apps/web/package.json`. The workspace provider and API client own session/workspace selection and transport. Existing design tokens remain canonical for Core. |
| API and contracts | IMPLEMENTED | `apps/api/src/main.py` mounts REST v1 and MCP/OAuth aliases. Pydantic schemas and response envelopes cover REST. The shared TypeScript package covers a subset of Core DTOs. No stable public extension API exists. |
| Workspace, membership, projects, tasks and competitions | IMPLEMENTED | REST routes and UI exist. Tasks have dependency checks. Competitions link projects and store frozen submissions. Workspaces are the current tenant boundary. |
| Platform organizations and publisher identity | MISSING | Workspace membership and GitHub organization ownership are separate concepts. Core has no platform publisher organization model. |
| Human sessions and workspace-private identities | PARTIALLY_IMPLEMENTED | Email/password, verification, Google OAuth and private-member activation exist. Browser token storage and refresh behavior differ from the documented rotating HTTP-only cookie model. Signing defaults to HS256. GitHub sign-in and enterprise identity are unverified or absent. |
| CapBAC and tenant containment | REQUIRES_REFACTOR | Workspace roles, grants and competition-to-project lineage exist. Authorization is enforced in application code and coverage varies by route. Checked-in migrations contain no RLS policies. The chat context list is membership-gated and queries resource titles without per-resource grants. |
| Database and migration authority | REQUIRES_REFACTOR | Alembic has one checked-in chain through `0011_ai_gate`. Research, chat, push, Discover, OAuth, API tokens, preferences and AI usage have request-time schema initialization. The ORM's default UUID helper generates v4. |
| Research editor and Markdown | IMPLEMENTED | Multi-page JSONB research, Tiptap, REST/MCP writes, Markdown source preservation and backend/frontend sanitization. Local PostgreSQL round-trip and frontend Markdown checks passed. |
| Files and object storage | PARTIALLY_IMPLEMENTED | Chat attachments store base64 in PostgreSQL and use an authenticated REST download. Download checks workspace membership. A shared private artifact store, signed object access, digests and lifecycle controls were not found. |
| AI assistant and RAG | PARTIALLY_IMPLEMENTED | The Gemini assistant builds permission-aware context from live Core entities and records usage. No indexed semantic retrieval, extension knowledge provider registry or extension tool authorization exists. Retrieved text is untrusted even after access filtering. |
| Competition ingestion and Discover | PARTIALLY_IMPLEMENTED | HTTP and manual intake, provenance, staged review, Discover providers and heuristics exist. The proposed Playwright/PDF pipeline is incomplete. Preflight DNS validation and response-size checks need stronger transport-level enforcement before reuse by extensions. |
| MCP | IMPLEMENTED | Static Core tool list, resource readers and writers, usage lookup, Streamable HTTP endpoint, OAuth discovery/PKCE, token scopes, PAT compatibility and audit paths. Application-supplied MCP tools are missing. |
| Calendar, reminders and notification delivery | PARTIALLY_IMPLEMENTED | Calendar projection, conflicts, PostgreSQL jobs, notification APIs and Web Push exist. The reminder loop is disabled under Vercel and no Vercel cron is checked in. Hosted job delivery is unverified. |
| Realtime collaboration | PARTIALLY_IMPLEMENTED | Chat presence, delivery/read receipts and notification push exist. Visible active chat polls messages every 2 seconds and sidebar data every 8 seconds. No shared document/canvas sync protocol was found. |
| Branching and dynamic custom properties | PLANNED | Existing ADRs and roadmap specify three-way merges and typed dynamic properties. JSONB custom values and frozen submissions do not provide these workflows. |
| Application extensions and marketplace | MISSING | No manifest, extension registry, installations, SDK, bridge, isolated runtime, build/review pipeline or public marketplace at the audited commit. |
| GitHub organization and CI/CD | PARTIALLY_IMPLEMENTED | Local origin points to `VOID-IND/void-core`. No tracked `.github/` checks, templates or CODEOWNERS at the audit commit. Remote visibility, rulesets, permissions, integration status and Actions settings could not be verified. |
| Deployment and environment management | PARTIALLY_IMPLEMENTED | Repo contains a Vercel Python entry point and deployment docs. Serverless uses `NullPool`. Settings use dotenv plus environment overrides. The checked-in deployment guide named the old repository. Runtime configuration, plan, backups and actual secret rotation remain unverified. |
| Tests and reproducibility | PARTIALLY_IMPLEMENTED | pnpm lockfile, pytest suites and a standalone web Markdown check exist. Python constraints use minimum versions. Root test scripts refer to a missing web test script. No checked-in CI, migration parity check or full tenant E2E suite exists. |
| Performance and observability | PARTIALLY_IMPLEMENTED | Health, AI usage and some bounded queries exist. Local build reports 104 kB shared first-load JS and 636–795 kB on rich Markdown/editor routes. Chat polling, base64 storage, synchronous DNS in request paths and request-time DDL are profiling candidates. Hosted latency, query plans, error rates and throughput were not measured. |

No capability was classified as deprecated. The legacy Markdown parser was superseded in prior Core work.

## Security findings and extension release gates

| Boundary | Observed gap or target risk | Required defensive work |
| --- | --- | --- |
| Human and app identities | Web credentials are accessible to Core JavaScript. Human refresh reuses the presented token. Existing MCP OAuth scope normalization can broaden omitted or unrecognized requests. | Isolate extension identities and audience. Use explicit deny-by-default consent and installation revocation. Separately harden human sessions and MCP scope semantics with compatibility tests. |
| Workspace, resource and installation data | Chat context lists and attachment downloads need finer access checks. Database membership filters and generated IDs alone cannot enforce installation ownership. | Correct Core checks with synthetic two-workspace tests. Enforce workspace/resource capability intersection on every host call, composite foreign keys for collections and records, and test database policies with the real service roles. |
| Remote data and AI | User-controlled fetches run through several paths. The HTTP ingestion cap is applied after buffering. Workspace text can contain adversarial instructions. | Review egress and redirect policy with bounded streaming, timeouts and byte budgets. Keep external text and tool output in explicitly untrusted data fields. Require approval for privileged mutations. |
| Browser and artifact boundaries | Third-party files can contain executable content or conflicting paths. A future iframe bridge could leak host authority. | Validate artifact member paths and digests at admission. Use host-rendered declarative UI first. For custom UI require a dedicated origin, restrictive sandbox/CSP, source-bound handshake, typed messages and backend reauthorization. |
| Background jobs and events | Delivery retries can repeat effects. Events can carry stale grants or excess data. | Use a transactional outbox, bounded retries and idempotency keys. Re-check active installation and current grants at delivery. Correlate writes and lifecycle actions with audit records. |
| Supply chain and release | Publisher or source repository compromise can change build inputs. Runtime code must be isolated from Core. | Require immutable reviewed artifacts, provenance and revocation. Isolate builds from production secrets. Evaluate cost and isolation before managed execution. |

The findings are from defensive source review and isolated baseline tests. Prioritize access-control and session hardening before onboarding independent developers. No production security testing was performed.

## Baseline

- PostgreSQL 16.15, Python 3.12.11, Node 24 and pnpm 10.33.2.
- Disposable local PostgreSQL over a private Unix socket. Alembic upgraded from an empty database to `0011_ai_gate`. Existing API suite passed 30 tests.
- `alembic check` reported existing ORM/migration drift on the disposable database, including chat, push, Discover, API-token and AI-usage tables. This is a schema governance gap even though the upgrade and API suite passed.
- Frontend Markdown check, TypeScript check and production-mode build passed. Bundle figures are build output and do not establish runtime performance.
- Hosted database state, deployment wiring, remote repository protections and current vendor usage require authenticated owner-side verification.

## Cost and deployment constraints

The initial slice can run on local PostgreSQL, the existing Core services and a local development server. Keep extension storage and lifecycle in the existing database while measuring queries, bytes, events, retries and AI usage per installation. Dedicated workers, artifact storage and isolated builds need usage budgets and a backup/recovery plan before hosted rollout.

Supabase Free currently lists 500 MB database and 1 GB object storage, with automatic backups excluded. Treat those as development capacity. Vercel Hobby documentation restricts Git deployment from private organization repositories. Confirm the existing team and deployment wiring before adding CI triggers. Keep Core private and evaluate the existing hosting configuration before selecting paid alternatives. [Supabase plans](https://supabase.com/pricing) · [Supabase Storage pricing](https://supabase.com/docs/guides/storage/pricing) · [Vercel Git integration](https://vercel.com/docs/git)
