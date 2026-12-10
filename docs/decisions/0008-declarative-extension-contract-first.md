# ADR 0008 · Declarative extension contract first

**Status** Accepted for local foundation work on 2026-12-11.

VOID needs a stable extension interface before adding installation, storage and untrusted execution. Keep the modular monolith from ADR 0006 and add a separate developer contract package. Use strict Pydantic models as the server validation authority and export a JSON Schema Draft 2020-12 artifact. TypeScript types expose the developer-facing shape.

Version 1 initially supports declarative workspace pages and project tabs. Use an explicit inclusive minimum and exclusive maximum platform API version. Model publisher and namespace separately and reserve VOID system namespaces. A contract validates its declarations. A future registry proves publisher ownership and records the manifest at an immutable release digest.

The initial runtime has no network, processes or third-party backend functions. Core will render declarative contributions. Custom UI requires a separately reviewed browser boundary and managed execution requires explicit owner approval. Extension identities and scopes are independent of human/MCP credentials.

Keep logical app storage in Core PostgreSQL behind scoped APIs. Defer external storage and physical app schemas to dedicated review. Marketplace, custom UI, authentication and installation policies remain unexposed during contract validation. This choice reduces the first slice to separately testable contracts, with installation and authorization as the next transactional increment.

Changing existing field semantics requires a new manifest version or an explicitly compatible migration. Reject unknown versions and capabilities, preserve old supported versions, and use explicit, tested migrations between them. Installation updates require permission diff, consent on escalation and retention of the previously approved release until transition succeeds.
