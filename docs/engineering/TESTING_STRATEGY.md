# TESTING STRATEGY & QUALITY ASSURANCE — VOID

## 1. Testing Pyramid Architecture

```
            / \
           /   \        End-to-End Tests (Playwright)
          / E2E \       Critical user flows, UI diffs, Cmd+K
         /-------\
        /  Integ  \     Integration Tests (Pytest + TestClient + Test DB)
       /   Tests   \    API routes, DB migrations, Auth, Trans-locking
      /-------------\
     /     Unit      \  Unit Tests (Pytest + Vitest)
    /     Tests       \ Formulas, 3-way diff, DAG cycles, SSRF checks
   /-------------------\
```

---

## 2. Fifteen Mandatory Test Scenarios (Verification Suite)

| ID | Test Scenario | Expected Assertion & Validation |
| :--- | :--- | :--- |
| **TC-01** | **New Invited Member Isolation** | Newly invited workspace member receives HTTP 403 when requesting unassigned projects, tasks, or documents. |
| **TC-02** | **Configured Inheritance Grant** | Member added to Competition inherits configured read/write access to linked Project. |
| **TC-03** | **Revocation of Inherited Access** | Unlinking Project from Competition, or removing member from Competition, immediately revokes exclusively inherited project access. Direct project grants remain untouched. |
| **TC-04** | **Private Member Boundary** | Private member cannot access or discover any workspace other than `scoped_workspace_id`. |
| **TC-05** | **Search Leakage Prevention** | Global search queries for unauthorized resource titles return zero results and leak zero metadata. |
| **TC-06** | **Branch Isolation** | Edits committed to a private branch do not alter the project's canonical main revision. |
| **TC-07** | **Conflict Detection** | When Base revision has changed in both Main and Branch with differing values, Merge Request flags `has_conflicts = TRUE` with block details. |
| **TC-08** | **Approval Policy Enforcement** | A Merge Request requiring 2 approvals cannot be merged when only 1 approval is present. |
| **TC-09** | **Stale Approval Invalidation** | Pushing a new revision to a reviewed branch invalidates previous approvals, requiring re-review. |
| **TC-10** | **AI Context Boundary** | AI assistant fails with authorization error if instructed to inspect an inaccessible resource. |
| **TC-11** | **AI Silent Overwrite Guard** | AI ingestion cannot overwrite manually verified competition deadlines without human approval of a staged proposal. |
| **TC-12** | **Offline Reminders** | Scheduled reminders fire via background job worker without requiring an active client browser session. |
| **TC-13** | **Job Idempotency** | Executing a reminder job multiple times generates exactly one notification delivery. |
| **TC-14** | **Custom Field Data Retention** | Archiving a custom field definition preserves historical data on existing entity records. |
| **TC-15** | **Frozen Snapshot Immutability** | Subsequent modifications to a project or its documents do not alter a frozen competition submission snapshot. |

---

## 3. Checked-in platform baseline

Use a disposable PostgreSQL 16 database. Set `DATABASE_URL` (asyncpg) and `DATABASE_URL_SYNC` (PostgreSQL) explicitly to that instance for migrations and local API processes. Set `VOID_TEST_DATABASE_URL` to the disposable database URL for pytest integration fixtures. The fixtures accept asyncpg with a loopback address or private Unix socket and roll back synthetic data. With no explicit URL, PostgreSQL integration tests are skipped. Keep provider settings empty for this baseline.

```sh
(cd apps/api && .venv/bin/alembic upgrade head && .venv/bin/alembic check)
apps/api/.venv/bin/python -m pytest apps/api/tests -q
node apps/web/scripts/test-markdown-pipeline.mjs
pnpm --filter @void/web exec tsc --noEmit --incremental false
pnpm --filter @void/web build
```

`test_workspace_isolation.py` verifies REST project lists, search and chat context, private workspace scope, MCP project listing, file and message isolation, and access revocation. Provision the database through Alembic. It can then run with a DML-only test role.

The manifest suite needs no database. It checks the generated schema, compatibility, namespace and scope validation, contribution types, paths, supported JSON input and rejection of unsupported declarations.

```sh
apps/api/.venv/bin/python -m pytest apps/api/tests/test_extension_manifest.py -q
pnpm --filter @void/web exec tsc --noEmit --strict ../../packages/app-specification/index.d.ts
```
