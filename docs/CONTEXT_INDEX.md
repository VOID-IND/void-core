# CONTEXT INDEX & KNOWLEDGE MAP — VOID

This document serves as the **master knowledge map** for the entire VOID operating system. AI agents and developers must consult this index to identify canonical documentation before implementing features or making architectural decisions.

---

Platform evolution context lives in the [repository audit and threat model](state/PLATFORM_AUDIT.md), [ecosystem roadmap and developer strategy](state/PLATFORM_ROADMAP.md), and [extension architecture and manifest contract](architecture/EXTENSION_ARCHITECTURE.md). Use the audit to distinguish deployed code paths from proposed architecture.

## 1. Context Directory Structure

```
docs/
├── CONTEXT_INDEX.md                # This document (Master system map)
├── product/
│   ├── PRODUCT_VISION.md           # Product philosophy, pillars, target persona
│   └── MASTER_REQUIREMENTS.md      # Functional & non-functional requirements
├── design/
│   ├── DESIGN_PHILOSOPHY.md        # Craftsmanship, Linear inspiration, restraint
│   ├── DESIGN_SYSTEM.md            # Overall design tokens and architecture
│   ├── DESIGN_TOKENS.md            # Exact hex colors, surfaces, borders, spacing
│   ├── TYPOGRAPHY.md               # Type scale, font pairings, letter spacing
│   ├── COMPONENT_STANDARDS.md      # Component primitives & interactive states
│   ├── MOTION_SYSTEM.md            # Timing tokens, easings, micro-interactions
│   ├── RESPONSIVE_DESIGN.md        # Viewport rules (320px to 1920px)
│   ├── ACCESSIBILITY.md            # WCAG 2.2 AA standards, keyboard nav
│   ├── HOMEPAGE_SPECIFICATION.md   # 10-section narrative & interactive demo
│   ├── APPLICATION_LAYOUT.md       # Tri-pane layout, resizable sidebars
│   ├── ANTI_SLOP_CHECKLIST.md      # Mandatory UI verification checklist
│   └── DESIGN_REFERENCES.md        # Linear deconstruction & reference findings
├── architecture/
│   ├── SYSTEM_ARCHITECTURE.md      # High-level topology, monorepo, tech stack
│   ├── DATABASE_SCHEMA.md          # Complete SQL DDL, tables, indexes, constraints
│   └── API_CONTRACTS.md            # OpenAPI routes, envelopes, error formats
├── security/
│   ├── AUTHENTICATION.md           # Standard & Workspace-Scoped Private Identities
│   ├── AUTHORIZATION.md            # CapBAC, DAG permission inheritance
│   └── THREAT_MODEL.md             # STRIDE, SSRF defense, prompt injection
├── features/
│   ├── WORKSPACES.md               # Tenancy, roles, member management
│   ├── PROJECTS.md                 # Project lifecycle, tabs, resource repos
│   ├── HACKATHONS.md               # Competition rounds, tracks, frozen snapshots
│   ├── TASKS.md                    # Typed dependencies, DAG cycles, multi-views
│   ├── CUSTOM_PROPERTIES.md        # Hybrid relational model, formulas, JSONB
│   ├── BRANCHING.md                # Git-inspired 3-way merge, review gates
│   ├── MARKDOWN_AND_RESEARCH.md    # Markdown parser, sanitizer, Tiptap, KaTeX, Mermaid
│   ├── AI_INGESTION.md             # Multi-tier scraper, provenance, proposals
│   └── REMINDERS.md                # Postgres job queue, Web Push, SSE, email
├── engineering/
│   ├── DEVELOPMENT_WORKFLOW.md     # Feature lifecycle, testing, review gates
│   ├── TESTING_STRATEGY.md         # Testing pyramid, 15 verification scenarios
│   └── SKILLS_REGISTRY.md          # Evaluation of agent skills & custom skills
├── decisions/
│   ├── ADR_INDEX.md                # Architecture Decision Record catalog
│   └── *.md                        # Individual ADRs (0001–0006)
└── state/
    ├── PROJECT_STATE.md            # Current milestone & implementation progress
    ├── FEATURE_MATRIX.md           # Requirement traceability matrix (AUTH-001...)
    ├── IMPLEMENTATION_ROADMAP.md   # Phased delivery plan (Phases 0–7)
    └── SESSION_HANDOFF.md          # Active state & handoff between sessions
```

---

## 2. Task-to-Context Mapping Matrix

When performing a specific engineering task, read the following mandatory canonical files:

| Engineering Task | Required Canonical Context | Relevant Skill |
| :--- | :--- | :--- |
| **Build UI Component / Page** | `docs/design/DESIGN_TOKENS.md`<br>`docs/design/COMPONENT_STANDARDS.md`<br>`docs/design/ANTI_SLOP_CHECKLIST.md` | `project-design-system`<br>`project-ui-audit` |
| **Add / Edit Database Table** | `docs/architecture/DATABASE_SCHEMA.md`<br>`docs/architecture/SYSTEM_ARCHITECTURE.md` | `project-architecture` |
| **Implement API Endpoint** | `docs/architecture/API_CONTRACTS.md`<br>`docs/security/AUTHORIZATION.md` | `project-architecture`<br>`project-security-review` |
| **Manage Tenant / Auth** | `docs/security/AUTHENTICATION.md`<br>`docs/security/AUTHORIZATION.md` | `project-security-review` |
| **Add Custom Field Support** | `docs/features/CUSTOM_PROPERTIES.md`<br>`docs/architecture/DATABASE_SCHEMA.md` | `project-architecture` |
| **Implement Branch / Merge** | `docs/features/BRANCHING.md`<br>`docs/architecture/DATABASE_SCHEMA.md` | `project-architecture` |
| **Modify AI Scraper / Tools** | `docs/features/AI_INGESTION.md`<br>`docs/security/THREAT_MODEL.md` | `project-security-review` |
| **Edit Markdown / Research Docs** | `docs/features/MARKDOWN_AND_RESEARCH.md`<br>`docs/design/DESIGN_SYSTEM.md` | `project-feature-development`<br>`project-design-system` |
| **Schedule Jobs / Reminders** | `docs/features/REMINDERS.md`<br>`docs/architecture/DATABASE_SCHEMA.md` | `project-architecture` |
| **Session Start / Handoff** | `AGENTS.md`<br>`docs/state/PROJECT_STATE.md`<br>`docs/state/SESSION_HANDOFF.md` | `project-context-management` |
| **Extend the Application Platform** | `docs/state/PLATFORM_AUDIT.md`<br>`docs/state/PLATFORM_ROADMAP.md`<br>`docs/architecture/EXTENSION_ARCHITECTURE.md` | `project-architecture`<br>`project-feature-development`<br>`project-security-review` |
| **Prepare Milestone Release** | `docs/state/FEATURE_MATRIX.md`<br>`docs/engineering/TESTING_STRATEGY.md` | `project-release-validation` |
