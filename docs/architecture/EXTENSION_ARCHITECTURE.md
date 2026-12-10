# Extension architecture and application manifest v1

[ADR 0008](../decisions/0008-declarative-extension-contract-first.md) records the first contract decision. The [developer package](../../packages/app-specification/) contains the Draft 2020-12 JSON Schema, TypeScript types and validation sample. The strict server model in `apps/api/src/schemas/extension_manifest.py` is authoritative. The manifest is separate from Core REST DTOs and MCP OAuth scopes.

## Application and contribution contract

| Field | Meaning |
| --- | --- |
| `manifestVersion` | Integer 1 selects this contract. |
| `id` | Stable `namespace.app-name` with two lowercase slug segments of up to 40 characters each. Registry admission binds the identifier to the owning publisher. |
| `publisher`, `namespace` | Independent publisher identifier and namespace. Repository URL and display name can change without changing application identity. `void`, `void-core`, `system` and `internal` are reserved namespaces. |
| `name`, `description`, `version` | Distribution metadata and independent release version. Versions are numeric `major.minor.patch` with up to nine digits per component. |
| `platformApi` | Inclusive `minimum` and exclusive `maximumExclusive`. The validator compares both numerically with an explicit host version. |
| `modules` | One to 16 contributions with unique IDs. Initial types are `workspace.page` and `project.tab`. Entries are package-relative lowercase JSON paths under `ui/`. |
| `permissions.scopes` | Explicit, unique scope requests. The initial vocabulary is `workspaces:read`, `projects:read`, `storage:read` and `storage:write`. Project tabs require `projects:read`. |
| `storage.collections` | Up to 16 unique collection names. Each declares a versioned schema file under `schemas/`. Collection declarations and storage scopes appear together. |
| `runtime.type` | The initial type is `declarative`. |

The parser accepts at most 64 KiB of UTF-8 JSON, rejects duplicate keys and non-JSON values, and forbids unknown fields throughout the document. Contribution types, runtime functions, network permissions and dependencies outside the supported shape are rejected. Paths use lowercase ASCII segments and the expected JSON extension. The manifest check is syntactic for paths. Artifact admission must independently verify canonical member paths, collisions, symlinks, file existence, content schemas and digests.

JSON Schema covers the structural contract. Server validation also enforces namespace reservation, identity matching, collection and module uniqueness, consistency between scopes and declarations, and platform compatibility. No manifest field constitutes proof of publisher ownership or authorization.

## Contract lifecycle

Read manifests by explicit version. Changes that break v1 consumers require a distinct contract version and an explicit migration with fixture coverage. Preserve accepted release manifests as immutable metadata. The preview records exactly which manifest and permissions the workspace approved. The planned artifact workflow binds an independently verified artifact digest to that manifest. Present permission changes before activation and require fresh consent for escalation.

The private preview records version offers and installation consent. Workspace and project contribution rendering, extension storage APIs, runtime credentials, full VDK and marketplace delivery follow the [dependency-ordered roadmap](../state/PLATFORM_ROADMAP.md).

## Private registry preview

Enable `PRIVATE_APP_REGISTRY_ENABLED=true` in a local API process after applying Alembic `0013_app_registry`. Registry operations use the human session access token in the Authorization header. Publisher operations require a verified standard account. Workspace offer and installation management requires `workspace.settings`; workspace-scoped private accounts cannot consent.

All routes below use `/api/v1/app-registry`. List routes take an optional `before` record ID and `limit` (default 25, maximum 100). A 404 also covers publisher or release IDs outside the caller's ownership. Each successful response uses the Core data envelope.

| Method and path | Body and result |
| --- | --- |
| `POST /publishers` | `slug`, `namespace`, `name`. Creates a publisher owned by the caller. |
| `GET /publishers` | Returns publishers owned by the caller. |
| `POST /publishers/{publisher_id}/versions` | Raw manifest v1 JSON with `application/json`. Returns the immutable release, manifest and digest. |
| `GET /publishers/{publisher_id}/versions` | Returns the publisher's releases to its owner. |
| `POST /publishers/{publisher_id}/versions/{version_id}/offers` | `workspace_id`. Offers the version to a workspace where the publisher owner is a member. |
| `GET /workspaces/{workspace_id}/offers` | Returns the workspace's offers and version details for consent review. |
| `POST /workspaces/{workspace_id}/installations` | `version_id`, `manifest_digest`, `approved_scopes` and `consent: "approve"`. Records the explicit installation consent. |
| `GET /workspaces/{workspace_id}/installations` | Returns the workspace's pinned installations, approved scopes, consent actor and time. |

The registry tests host API compatibility against preview version `1.0.0`. It hashes the validated manifest as compact ASCII-escaped JSON with sorted object keys, retaining array order. Workspace managers must copy the returned digest and approve the exact declared scope set, even when it is empty. Repeating an identical publication, offer or consent returns the stored result. Conflicting versions or consent return 409. The preview supports one installed release per application per workspace. Installing a different release requires a future update workflow.

The digest covers the manifest. Artifact storage, content verification, execution and application credentials are future work. The offer and consent rows record their actors and timestamps. User account removal clears actor references according to the database foreign keys. [Registry ADR](../decisions/0009-private-app-registry-consent.md)
