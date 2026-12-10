# SYSTEM ARCHITECTURE — VOID

This topology includes planned Core components. For source-confirmed architecture and the separate extension target, see the [platform audit](../state/PLATFORM_AUDIT.md) and [platform roadmap](../state/PLATFORM_ROADMAP.md).

## 1. High-Level Architecture Topology

```mermaid
flowchart TD
    subgraph ClientLayer ["Client Layer (Desktop / Mobile Web)"]
        WEB["Next.js 15 App (React 19, TypeScript, Tailwind)"]
        CMDK["Linear-Style Command Palette (Cmd+K)"]
        EDITOR["Tiptap Block Knowledge Editor"]
        BOARD["Kanban / Gantt / Table / Calendar Views"]
    end

    subgraph Gateway ["Edge & Security Gateway"]
        CDN["Cloudflare Edge / Reverse Proxy"]
        WAF["WAF & Rate Limiting & SSL Termination"]
    end

    subgraph AppServer ["Application Monolith (FastAPI / Python 3.12)"]
        ROUTER["FastAPI API Router (OpenAPI 3.1)"]
        AUTH_SVC["Identity & Session Manager (JWT + Argon2id)"]
        PERM_SVC["Centralized Authorization & Inheritance Engine"]
        VC_SVC["Branching & Three-Way Merge Engine"]
        TASK_SVC["Task Dependency & Progress Calculator"]
        AI_SVC["AI Orchestration & Ingestion Gateway"]
        SCHED_SVC["Transactional Job Scheduler (PostgreSQL Store)"]
    end

    subgraph DataLayer ["Data & Storage Layer"]
        PG[("PostgreSQL 16+ (Primary Relational, JSONB, Full-Text)")]
        OBJ[("S3 / Cloudflare R2 / MinIO (Assets, Snapshots)")]
    end

    subgraph ExternalServices ["External Intelligence & Integrations"]
        GEMINI["Google Gemini API (Pro / Flash)"]
        SCRAPER["Headless Chromium / Fast HTTP Fetcher"]
        VAPID["Web Push Service (VAPID)"]
        SMTP["Transactional Email (Resend / SES)"]
    end

    WEB <--> Gateway
    Gateway <--> ROUTER

    ROUTER --> AUTH_SVC
    ROUTER --> PERM_SVC
    ROUTER --> VC_SVC
    ROUTER --> TASK_SVC
    ROUTER --> AI_SVC

    AUTH_SVC & PERM_SVC & VC_SVC & TASK_SVC & SCHED_SVC <--> PG
    ROUTER <--> OBJ

    AI_SVC <--> GEMINI
    AI_SVC --> SCRAPER
    SCHED_SVC --> VAPID
    SCHED_SVC --> SMTP
    SCHED_SVC <--> PG
```

---

## 2. Technology Stack Selection & Justification

| Layer | Selected Technology | Justification & Architectural Rationale |
| :--- | :--- | :--- |
| **Frontend Framework** | **Next.js 15 (React 19, App Router)** | Server Components for instant initial rendering of static layout shells; Client Components for dense interactive views (Kanban, Gantt, Tiptap). First-class TypeScript support and optimized bundle splitting. |
| **Styling & Design System** | **Tailwind CSS v4 + Radix UI** | Unstyled, accessible primitives (Radix) styled with utility classes. Zero runtime CSS overhead, strict design tokens, dark/light theme precision, reduced motion support. |
| **State & Data Fetching** | **TanStack Query v5 + Zustand** | TanStack Query provides optimistic mutations, automatic cache invalidation, and cursor pagination. Zustand manages transient client state (modals, panel collapse, active filters) with zero boilerplate. |
| **Table & List Virtualization** | **TanStack Table v8 + TanStack Virtual** | High-performance rendering of 1,000+ tasks/projects with custom column reordering, sorting, grouping, and pinned columns without DOM degradation. |
| **Rich Document Editor** | **Tiptap v2 (ProseMirror)** | Headless, highly extensible block-based editor. Supports Markdown shortcuts, tables, code syntax highlighting, KaTeX equations, Mermaid diagrams, and granular block IDs for Git-style diffs. |
| **Command Palette** | **cmdk** | Ultra-responsive Linear/Raycast-grade command palette. Fast in-memory filtering with keyboard shortcut bindings. |
| **Backend Framework** | **FastAPI (Python 3.12+)** | Native async I/O, automatic Pydantic v2 validation, OpenAPI 3.1 schema generation, and direct access to Python's rich ecosystem for AI orchestration, PDF parsing, and web scraping. |
| **Database ORM & Migrations** | **SQLAlchemy 2.0 (Async) + Alembic** | High-performance async queries (`asyncpg`), strict relational constraints, transactional DDL migrations, composite indexing, and deep JSONB support. |
| **Primary Database** | **PostgreSQL 16+** | Robust ACID guarantees, JSONB for flexible properties with GIN indexing, Full-Text Search (tsvector), and transactional advisory locks for atomic merge operations. |
| **Job Scheduling & Queue** | **PostgreSQL-backed Queue (Procrastinate / APScheduler)** | Transactional job enrollment inside the same database transaction as entity mutations. Eliminates Redis infrastructure requirements in early phases while providing 100% crash durability. |
| **Object Storage** | **S3-Compatible (MinIO / Cloudflare R2 / AWS S3)** | Signed upload/download URLs, bucket-level immutability for frozen competition snapshots, zero binary storage inside Postgres. |
| **AI Orchestration** | **Provider-Agnostic LLM Client (Gemini 1.5 Pro/Flash default)** | Structured JSON outputs via Pydantic schema enforcement, low token latency, massive context window (for multi-page hackathon PDF/site ingestion). |

---

## 3. Monorepo Repository Structure

```
void/
├── apps/
│   ├── web/                         # Next.js 15 Frontend
│   │   ├── src/
│   │   │   ├── app/                 # App Router (routes, layouts)
│   │   │   ├── components/          # Reusable UI primitives & widgets
│   │   │   │   ├── ui/              # Radix + Tailwind base components
│   │   │   │   ├── editor/          # Tiptap block editor
│   │   │   │   ├── views/           # Kanban, Table, Calendar, Timeline
│   │   │   │   └── diff/            # Three-way Git diff visualizer
│   │   │   ├── hooks/               # Custom React hooks
│   │   │   ├── lib/                 # Client utilities & API client
│   │   │   └── stores/              # Zustand client state stores
│   │   ├── tailwind.config.ts
│   │   └── package.json
│   │
│   └── api/                         # FastAPI Python Backend
│       ├── src/
│       │   ├── core/                # Config, security, database session
│       │   ├── models/              # SQLAlchemy 2.0 declarative models
│       │   ├── schemas/             # Pydantic v2 request/response schemas
│       │   ├── api/                 # API route controllers (v1)
│       │   │   ├── v1/
│       │   │   │   ├── auth.py
│       │   │   │   ├── workspaces.py
│       │   │   │   ├── projects.py
│       │   │   │   ├── competitions.py
│       │   │   │   ├── tasks.py
│       │   │   │   ├── documents.py
│       │   │   │   ├── branches.py
│       │   │   │   ├── custom_fields.py
│       │   │   │   ├── calendar.py
│       │   │   │   ├── ai.py
│       │   │   │   └── search.py
│       │   ├── services/            # Pure domain business logic
│       │   │   ├── authorization.py
│       │   │   ├── version_control.py
│       │   │   ├── task_engine.py
│       │   │   ├── ai_ingestion.py
│       │   │   └── scheduler.py
│       │   └── workers/             # Async background job workers
│       ├── alembic/                 # Database migrations
│       ├── tests/                   # Pytest suite (unit, integration, auth)
│       └── pyproject.toml
│
├── packages/
│   └── contracts/                   # Shared TypeScript types / OpenAPI client
│
├── docs/                            # Architectural & Operational Documentation
│   ├── adr/                         # Architecture Decision Records
│   └── *.md
│
├── docker-compose.yml               # Local development (Postgres, MinIO, API, Web)
└── Makefile                         # Unified development commands
```
