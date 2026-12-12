# ADR 0023 — Workspace Extension Knowledge

**Status** Accepted · 2026-12-12

Publishers may declare knowledge providers that read from a named collection in their own installation. Workspace managers approve `knowledge:read` and `storage:read`. Both discovery and search require the caller's workspace `ai.read` capability, matching installation consent, and a verified, unrevoked release artifact. Search pins the consent revision and artifact digest from discovery and takes shared locks on the installation and artifact in lifecycle order.

The host searches bounded string fields in the direct installation partition through the storage service. The source identifies the app, provider, installation, release and artifact. Each hit identifies the record and its update time. Core MCP requires its own OAuth scope and treats publisher text as untrusted data.

Use PostgreSQL's existing JSONB records for the first provider contract. This keeps retrieval within the current deployment and preserves existing manifest digests. The contract covers explicit lookups. Automatic context selection, search indexes and external retrieval require separate decisions about relevance, limits and data handling.
