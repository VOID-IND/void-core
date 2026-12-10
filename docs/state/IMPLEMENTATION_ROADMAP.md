# IMPLEMENTATION ROADMAP — VOID

The [platform evolution roadmap](PLATFORM_ROADMAP.md) covers extension contracts, developer tooling and the marketplace. The phases below track Core features.

## 1. Phased Execution Overview

To manage complexity and validate foundational architectures early, VOID executes in eight targeted phases:

```
┌────────────────────────────────────────────────────────────────────────┐
│                        IMPLEMENTATION PHASES                           │
├─────────┬───────────────────────────────┬──────────────────────────────┤
│ Phase 0 │ Architecture & Foundations   │ DB Schema, Auth, Monorepo    │
│ Phase 1 │ Core Platform & Tenancy       │ Workspaces, Projects, Tasks  │
│ Phase 2 │ Competition Management        │ Rounds, Tracks, Submissions  │
│ Phase 3 │ Scheduling & Notifications    │ Calendar, Reminders, Push    │
│ Phase 4 │ AI Capabilities & Ingestion   │ Scraper, Ingestion, Provenance│
│ Phase 5 │ Advanced Collaboration        │ Branching, Diff, 3-Way Merge │
│ Phase 6 │ Advanced Productivity         │ Views, Cmd+K, Custom Fields  │
│ Phase 7 │ Integrations & Automation     │ GitHub, ICS, Export, Tuning  │
└─────────┴───────────────────────────────┴──────────────────────────────┘
```

---

## 2. Phase Breakdown & Deliverables

### Phase 0 — Architecture & Foundation Setup
- [x] Comprehensive architectural blueprint & system requirements.
- [x] Complete database schema specification & migration strategy.
- [x] Monorepo workspace initialization (`apps/web`, `apps/api`, `packages/contracts`).
- [x] Core authentication services (JWT, Argon2id, standard + private identity models).
- [x] Capability-based authorization middleware & permission lineage foundation.

### Phase 1 — Core Platform & Tenancy
- Workspaces CRUD, switching, and settings.
- Project entity management with configurable tabs and resource repositories.
- Task tracking with typed dependencies (`blocks`, `blocked_by`) and circular detection.
- Basic Tiptap document editor with block ID persistence.
- S3/MinIO object upload with pre-signed URLs.

### Phase 2 — Competition Management
- Hackathon/competition entity lifecycle management.
- Multi-phase competition rounds, tracks, and problem statements.
- Project-competition relation with permission inheritance.
- Submission checklist engine and frozen submission snapshots.

### Phase 3 — Scheduling & Notifications
- PostgreSQL-backed transactional job queue (`scheduled_jobs`).
- Unified global calendar projection (tasks, milestones, hackathon deadlines).
- Reminder scheduling engine (In-app SSE, Web Push VAPID, Email).
- Scheduling intelligence (deadline overlap detection).

### Phase 4 — AI Ingestion & Context-Aware Assistants
- Multi-tier web scraping pipeline (httpx + Playwright + PDF parser).
- SSRF and prompt injection security guards.
- LLM structured extraction (Gemini 1.5) with Pydantic schemas.
- Change proposal staging preview with visual diff and manual approval.
- Scoped AI assistants (Global, Workspace, Project, Competition).

### Phase 5 — Advanced Collaboration & Git Branching
- Project revision tree with materialized snapshots and block content hashing.
- Branch creation and revision commit endpoints.
- Three-way visual diff computation (Base vs. Main vs. Branch).
- Merge Request lifecycle, reviewer approval policies, and stale approval invalidation.
- Concurrency-safe atomic merge execution with PostgreSQL advisory locking.

### Phase 6 — Advanced Productivity & Views
- Multi-view task interface (Kanban, Table, Calendar, Timeline/Gantt).
- Dynamic custom field engine (definitions, options, JSONB storage, formula evaluation).
- Linear-style Command Palette (`Cmd+K`) with fuzzy navigation.
- Saved custom views and workspace template instantiation.

### Phase 7 — Integrations, Automation & Hardening
- GitHub repository activity sync & commit link embedding.
- Google Calendar integration & ICS calendar subscription feed.
- Workflow automation engine (Trigger -> Condition -> Action).
- Comprehensive performance optimization, query profiling, and data exports.
