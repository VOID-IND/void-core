# ADR 0026 — Central marketplace review with VOID Control

**Status** Accepted · 2026-12-12

[ADR 0027](0027-control-password-sign-in.md) supersedes the sign-in requirements in this decision.

Developer access is a self-service account preference for active, verified standard users. It confers publisher access through existing ownership checks. Workspace roles remain relevant to installation consent and do not confer release-review authority. Existing installations remain manageable. Historical workspace approvals do not become global publications.

Publishers link a dedicated repository. The operator can map a private repository. Public repositories can self-link through a committed `void-publisher.json` with the publisher and app IDs and can be verified without the shared GitHub credential. Package intake continues to verify the pinned GitHub commit and the exact artifact digest. The selected workspace records submission provenance. Publisher release history spans workspaces.

VOID Control runs as a separate, server-rendered application in the private `VOID-IND/void-control` repository. Its browser forms enforce the configured HTTPS origin. The browser holds a short-lived, revocable Secure, HttpOnly, SameSite Strict session cookie. The Core Control API requires a distinct, server-only service credential on every call. Login requires one preconfigured email, Argon2id password verification and a TOTP code. PostgreSQL persists login throttling, TOTP replay prevention and the hashed session. Administration uses no Core-user session or workspace permission.

Approval stores the exact immutable release and artifact with the Control administrator and review time. A database uniqueness rule allows one global approval per release. Public Market reads join approved evidence to the current unrevoked artifact. An installation still requires explicit approval of the release digest and permissions and gets its own workspace storage.

Apply `0026_central_marketplace` before deploying Core. Set `CENTRAL_MARKETPLACE_ENABLED` on the API and `NEXT_PUBLIC_CENTRAL_MARKETPLACE_ENABLED` on the dashboard. Share `CONTROL_SERVICE_KEY` with Control's `VOID_CONTROL_SERVICE_KEY` through production secrets. The standalone app also needs its exact `VOID_CONTROL_ORIGIN` and `VOID_CORE_API_ORIGIN`. Enroll the preconfigured admin using `apps/api/.venv/bin/python deploy/control/setup_admin.py` and redeploy the backend. Credentials are created by the administrator.

Apply `0027_control_intake` before the dual-intake API deployment and migrate through `0029_control_provenance` after. A release approved by the legacy workflow can be submitted to Control with the same verified package. Its old decision remains in the workspace history. The new review has its own identity and cannot turn the historical decision into a global approval. Global decisions survive deletion of the source workspace.
