# Extension architecture and application manifest v1

[ADR 0008](../decisions/0008-declarative-extension-contract-first.md) records the first contract decision. The [developer package](../../packages/app-specification/) contains the Draft 2020-12 JSON Schema, TypeScript types and validation sample. The strict server model in `apps/api/src/schemas/extension_manifest.py` is authoritative. The manifest is separate from Core REST DTOs and MCP OAuth scopes.

## Application and contribution contract

| Field | Meaning |
| --- | --- |
| `manifestVersion` | Integer 1 selects this contract. |
| `id` | Stable `namespace.app-name` with two lowercase slug segments of up to 40 characters each. Registry admission will bind the identifier to the owning publisher. |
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

Read manifests by explicit version. Changes that break v1 consumers require a distinct contract version and an explicit migration with fixture coverage. Preserve accepted release manifests as immutable metadata. The planned install flow binds the approved artifact digest to its manifest and records exactly which permissions the workspace approved. Present permission changes before activation and require fresh consent for escalation.

The next slice adds separately reviewed registry, consent, installation and audit models. Workspace and project contribution rendering, extension storage APIs, runtime credentials, full VDK and marketplace delivery follow the [dependency-ordered roadmap](../state/PLATFORM_ROADMAP.md).
