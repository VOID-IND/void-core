# ADR 0010 · Verified packages and installation lifecycle

**Status** Accepted for local implementation on 2026-12-11.

A private declarative release can bind one immutable ZIP package. An authenticated publisher supplies the package bytes and SHA-256. Core hashes the bytes, checks the embedded manifest against the immutable release, validates the declared member inventory and stores the verified bytes. The package parser reads bounded JSON members in memory. It performs no extraction, script execution, build or external resolution.

The preview stores packages in PostgreSQL to keep the size-bounded admission, registration and version pinning transactional without a new service. A PostgreSQL check binds the stored digest to the bytes. A trigger allows only one-way artifact revocation after admission. Artifact signing, publisher provenance, human review and external storage belong to the later distribution workflow.

Every active installation pins a verified version and artifact digest. Existing metadata-only installations enter pending verification and require a verified artifact plus explicit consent before activation. All transitions use the workspace capability, an installation row lock and an expected revision. Successful changes record the actor, version, artifact, scopes and fresh-consent status in the same transaction.

Updates target a numerically newer offered release of the same app. Rollback targets an earlier activated artifact from the installation history and rejects storage-contract changes. Any transition that adds scopes relative to the current grant requires fresh approval of the exact requested set and target digests. Revoking an installation clears its effective scope and ends its lifecycle. Publisher artifact revocation blocks use of that digest across workspaces and prevents activation or rollback to it. A workspace manager can recover an affected installation by selecting another eligible version.
