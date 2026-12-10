# ADR 0011 · Installation-scoped credentials and logical storage

**Status** Accepted for local implementation on 2026-12-11.

Workspace managers can explicitly issue five-minute storage-only bearer credentials with a subset of the installation's consented storage scopes. Core stores their SHA-256 hashes and the installation revision. Every request resolves workspace and installation from the credential and rechecks the active installation, current grant, expiry, revision and artifact revocation. The token cannot be exchanged or used as a Core or MCP credential.

Store collection records in shared PostgreSQL tables. A collection row is materialized on first write from the manifest declaration in the pinned verified package. A composite foreign key binds each collection to an installation and every record to that collection and workspace. The last delete removes the empty materialized collection. There is no tenant identifier in the storage API's record or collection paths.

Use a bounded Draft 2020-12 profile with a vetted validator. Reject reference, pattern, combinator and unsupported keywords. Validate new package schemas during artifact admission and check legacy schemas at issuance. Validate each write against the declared schema, apply per-installation count and byte quotas, and expose UUID keyset pagination.

Share installation row locks with lifecycle operations. Mutations serialize quota checks with writes, revocation and updates. Reads acquire a shared lock. A storage contract change requires empty storage until a reviewed data migration workflow exists. Lifecycle revision changes invalidate earlier tokens, including after a rollback to the same release. Revocation blocks access and retains records for future workspace retention tools. [JSON Schema validator documentation](https://python-jsonschema.readthedocs.io/en/stable/validate/)
