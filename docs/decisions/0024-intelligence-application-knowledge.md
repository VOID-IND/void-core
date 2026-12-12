# ADR 0024 — Application Knowledge in VOID Intelligence

**Status** Accepted for local implementation · 2026-12-12

Phase 9 integrates application knowledge into the existing workspace answer flow. The VDK manifest can opt a collection in through the versioned `storage.collection` retrieval descriptor. A verified hosted module supplies the authoritative collection and partition. Core projects the declared fields and optionally requires a per-record eligibility flag. Workspace managers approve the new `intelligence:read` scope. Activating a different artifact with that scope requires fresh approval because the artifact controls the records and fields eligible for disclosure.

Reuse the registry lifecycle, installation storage and declarative host. Each read checks the current human user's workspace capability, active installation revision, consent event, verified artifact and applicable hosted module permission. Project records inherit the selected project's CapBAC read grant. Workspace-page records inherit the existing workspace-manager policy. The record query enforces the exact partition and optional boolean eligibility independently of model output.

Use bounded PostgreSQL lexical search with short independent read transactions and no shared result cache. Recheck sources after generation and on every citation open. Put excerpts in an escaped untrusted user data block and resolve only labels tied to the server's retrieval set. The browser does not retain sourced replies in local chat history. A previous response already seen by a human cannot be withdrawn.

ORBIT Canvas supplies the first real application release using the contract. This implementation adds no schema migration, network provider, paid service, or worker. Future semantic or external adapters can add a versioned discriminator while retaining these authorization, budgeting and provenance boundaries. Application-provided tools remain on the distinct invocation contract.
