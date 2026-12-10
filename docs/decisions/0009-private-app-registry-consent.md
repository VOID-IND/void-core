# ADR 0009 · Publisher ownership and private workspace consent

**Status** Accepted for local implementation on 2026-12-11.

A verified standard account owns a publisher with a unique slug and reserved namespace. This is the initial ownership model. Publisher teams and ownership transfers can extend it later. Stable application keys combine the owning namespace and the manifest name segment. A publisher can publish a new version for its own application and explicitly offer it to a workspace where the publisher owner is a member.

Publishing stores the validated manifest and a SHA-256 digest of its normalized JSON. The app/version pair is unique and PostgreSQL rejects updates and deletes of version rows. Replaying identical publication is safe. A change requires a new version. The digest binds consent to manifest content. A later artifact admission workflow will separately verify and pin the distribution artifact.

Consent is a workspace management action requiring a standard user's access token and the existing `workspace.settings` capability. A consent request includes an explicit approval action, the offered version, the manifest digest and its exact scope set. An installation pins that release and records the actor, scopes and time. Composite foreign keys require the offer to belong to the same workspace and the version to belong to the recorded application. PostgreSQL uniqueness and conflict handling make matching retries idempotent and prevent another version from replacing an installation.

This registry is private and disabled by default. Its operations do not issue app credentials or execute application code. Update, revocation, artifact review and runtime authorization require their own contracts. UUIDv7 identifiers follow RFC 9562 on Python 3.12. [UUID standard](https://www.rfc-editor.org/info/rfc9562/)
