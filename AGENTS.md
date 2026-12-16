# AGENTS.md — ROOT PROJECT CONTEXT & INSTRUCTION ROUTER

**Local platform 1.2 candidate** · Core migrations 0035–0037, SDK 0.2.0, reviewed actions, storage commands, Lattice projections and host capabilities. See the [compatibility matrix](docs/state/PLATFORM_V2.md) and [migration guide](docs/architecture/PLATFORM_API_1_2.md). Keep production and published versions separate. Workers, split bundles, presence and UTF-8 accounting remain designs.

## 1. Product Purpose & Non-Negotiable Foundations

**VOID** is an elite, production-grade personal project, task, knowledge, competition, and collaboration management operating system. It provides an individual's single source of truth across their entire professional, technical, entrepreneurial, and competitive development lifecycle.

While tailored to eliminate cognitive fragmentation for a solo engineer/founder, the underlying architecture is strictly multi-tenant, multi-workspace, and team-ready, supporting fine-grained selective collaboration without exposing unrelated private domains.

### Core Architecture
- **Frontend**: Next.js 15 (React 19, App Router, TypeScript strict, Tailwind CSS, Radix UI, TanStack Query/Table, Tiptap). The checked-in web package currently uses Tailwind CSS v3 and Tiptap v3.
- **Backend**: FastAPI (Python 3.12+, Asyncpg, SQLAlchemy 2.0 Async, Pydantic v2, Alembic).
- **Storage**: PostgreSQL 16+ (Relational, JSONB, GIN, Full-Text, Transactional Job Queue) + S3-Compatible Object Store (R2/MinIO).
- **Identity**: Unified `users` table supporting Standard Users (OAuth/Email) and Workspace-Scoped Private Identities.
- **Authorization**: Capability-Based Access Control (CapBAC) with Directed Acyclic Graph (DAG) inheritance and cascading revocation.

---

## 2. Mandatory Design Constraints (Zero AI Slop)

The visual design is inspired by **Linear's craftsmanship and precision** (`https://linear.app`):
1. **Refined Monochromatic Palette**: Black (`#080809`), white, and neutral grayscales with subtle luminance differences.
2. **Strict Anti-AI-Slop Rules**:
   - **PROHIBITED**: Rainbow gradients, purple/blue cards, colored icon pills, floating gradient blobs, neon glows, emoji-based navigation, fake terminal windows, generic bento grids, and decorative confetti.
   - **REQUIRED**: Thin 1px neutral borders (`#272729`), intentional whitespace, high information density, Geist/Inter typography, and subtle, purposeful micro-interactions (80–220ms).
3. **Semantic Accent Exception**: Muted accents (emerald, amber, rose) are permitted exclusively for functional state differentiation (completed, warning risk, blocked/destructive) and never as decorative branding.

---

## 3. Canonical Documentation Map

Always read relevant canonical context before implementing any feature. For developer applications, VDK, or marketplace work, start with the [platform roadmap](docs/state/PLATFORM_ROADMAP.md), [implementation audit](docs/state/PLATFORM_AUDIT.md), and [extension contract](docs/architecture/EXTENSION_ARCHITECTURE.md).

| Domain | Canonical Path | Description |
| :--- | :--- | :--- |
| **System Map** | [`docs/CONTEXT_INDEX.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/CONTEXT_INDEX.md) | Map of all documentation, dependencies & skills |
| **Product Vision** | [`docs/product/PRODUCT_VISION.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/product/PRODUCT_VISION.md) | Vision, problem statement, core pillars |
| **Requirements** | [`docs/product/MASTER_REQUIREMENTS.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/product/MASTER_REQUIREMENTS.md) | Functional & non-functional requirements |
| **Design System** | [`docs/design/DESIGN_SYSTEM.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/design/DESIGN_SYSTEM.md) | Monochromatic tokens, layout, components |
| **Anti-Slop Audit** | [`docs/design/ANTI_SLOP_CHECKLIST.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/design/ANTI_SLOP_CHECKLIST.md) | Mandatory UI audit checklist before PR/complete |
| **Architecture** | [`docs/architecture/SYSTEM_ARCHITECTURE.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/architecture/SYSTEM_ARCHITECTURE.md) | Topology, tech stack, monorepo structure |
| **Database Schema** | [`docs/architecture/DATABASE_SCHEMA.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/architecture/DATABASE_SCHEMA.md) | SQL DDL, tables, constraints, indexes |
| **Authorization** | [`docs/security/AUTHORIZATION.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/security/AUTHORIZATION.md) | CapBAC, DAG inheritance, query filtering |
| **Authentication** | [`docs/security/AUTHENTICATION.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/security/AUTHENTICATION.md) | Unified identity, private member credentials |
| **Threat Model** | [`docs/security/THREAT_MODEL.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/security/THREAT_MODEL.md) | STRIDE, SSRF defense, prompt injection |
| **Custom Fields** | [`docs/features/CUSTOM_PROPERTIES.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/features/CUSTOM_PROPERTIES.md) | Hybrid relational model, formulas, JSONB |
| **Branch & Merge** | [`docs/features/BRANCHING.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/features/BRANCHING.md) | Git-inspired 3-way merge, snapshots, locking |
| **AI Ingestion** | [`docs/features/AI_INGESTION.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/features/AI_INGESTION.md) | Multi-tier fetcher, provenance, proposals |
| **Reminders** | [`docs/features/REMINDERS.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/features/REMINDERS.md) | Postgres transactional job queue, push/email |
| **Decisions (ADRs)** | [`docs/decisions/`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/decisions/) | Architecture Decision Records |
| **Project State** | [`docs/state/PROJECT_STATE.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/state/PROJECT_STATE.md) | Current implementation state & active phase |
| **Feature Matrix** | [`docs/state/FEATURE_MATRIX.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/state/FEATURE_MATRIX.md) | Traceability of all requirement codes |
| **Session Handoff** | [`docs/state/SESSION_HANDOFF.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/state/SESSION_HANDOFF.md) | Handoff notes between agent sessions |

---

## 4. Session Initialization Protocol

Every AI agent starting a new development session must execute:
1. Read `AGENTS.md`.
2. Read [`docs/CONTEXT_INDEX.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/CONTEXT_INDEX.md), [`docs/state/PROJECT_STATE.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/state/PROJECT_STATE.md), and [`docs/state/SESSION_HANDOFF.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/state/SESSION_HANDOFF.md).
3. Identify the target domain and read its corresponding specification from `docs/`.
4. Check applicable workspace rules in `.agents/rules/` and skills in `.agents/skills/`.
5. Inspect the current codebase to verify existing implementations.
6. Check relevant ADRs in `docs/decisions/` before making architectural choices.
7. Only then begin the requested implementation task.

---

## 5. Session Completion Protocol

At the conclusion of an implementation turn or feature:
1. Verify all unit/integration tests pass.
2. If frontend code was modified, run the [Anti-AI-Slop Audit Checklist](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/design/ANTI_SLOP_CHECKLIST.md) and inspect rendered views.
3. Update [`docs/state/PROJECT_STATE.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/state/PROJECT_STATE.md) and [`docs/state/FEATURE_MATRIX.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/state/FEATURE_MATRIX.md).
4. Update [`docs/state/SESSION_HANDOFF.md`](file:///Users/rijuraj/Abyss/personal%20codes/void/docs/state/SESSION_HANDOFF.md) with concise, actionable handoff notes.
5. If an architectural decision was modified, record a new or superseding ADR in `docs/decisions/`.

## Public website

For public site work, read [VOID public identity](docs/design/PUBLIC_BRAND_IDENTITY.md) and [public website and documentation architecture](docs/architecture/PUBLIC_WEBSITE_ARCHITECTURE.md). Machine-readable exports must use the reviewed public content module.

## VOID Lattice · production & local · 2026-12-15

[Architecture, demo and release gates](docs/architecture/LATTICE.md). Production PostgreSQL is migrated through `0034_app_dev_sessions` (head) and deployed on `void` (API) and `void-eua6` (Web) with periodic refresh (`LATTICE_DISTRIBUTED_ENABLED` unset). Full-view canvas, responsive icon dock, fullscreen/minimize, draggable inspector, pan/pinch-to-zoom, colored Blueprint-style direct connectors, staged Save/Revert, Core MCP (`lattice:read` & `lattice:write`, 7 tools), and dashboard multitasking tabs are implemented. See the report for remaining rollout gates (private GitHub App installation, hosted `LISTEN` validation, and physical device/screen-reader testing).

## Code apps and the public SDK · production · 2026-12-15

[ADR 0030](docs/decisions/0030-code-apps-and-dev-sessions.md). Third-party apps are built with the public SDK in `VOID-IND/void-sdk`, published on npm as `create-void-app` and `@void-platform/{cli,sdk,manifest,testing}` 0.1.0. Production runs `0034_app_dev_sessions` with `APP_RUNTIME_ENABLED` and `DEV_SESSIONS_ENABLED` set on the `void` API project. Core's vendored host bridge (`apps/web/src/components/extensions/app-bridge.ts`) must match the SDK. Check it with `node apps/web/scripts/test-app-bridge.mjs`. Keep `fflate` pinned at `0.8.3` in `packages/vdk` and `@void-platform/cli`. The cross-repository contract is `void-sdk/docs/HOST_SPEC.md`.
