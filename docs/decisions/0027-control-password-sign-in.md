# ADR 0027 — VOID Control password sign-in

**Status** Accepted · 2026-12-12

The operator requested removal of the authenticator prompt. VOID Control uses a single preconfigured administrator email and Argon2id password. This supersedes the authentication factor requirement in [ADR 0026](0026-central-marketplace-control.md). Production sign-in relies on the strength and confidentiality of the administrator password.

The server-only service credential, exact browser form origin, and PostgreSQL-backed lockout still apply. Five failed attempts trigger a 15-minute lockout. The Secure, HttpOnly, SameSite Strict cookie holds a revocable token with a 20-minute lifetime. Each new sign-in replaces the prior session. Session hashes bind the administrator account and password hash. The new hash format invalidates sessions issued before deployment.

Deploy Core before the standalone Control form. Core accepts the old form payload for rollout compatibility. Existing administrator email and password settings apply immediately. Enrollment uses the existing setup script and collects a password of at least 16 characters. The database retains the legacy counter column for schema compatibility.
