# ADR 0012 · Declarative host and VDK

**Status** Accepted for local implementation on 2026-12-11.

Core renders data-only `note-board` descriptors loaded from a verified, active installation artifact. The host admits explicit `hostVersion: 1` descriptors with known components and manifest-declared collections. Legacy entries without a host descriptor remain valid packages and do not mount in the host. A renderer never imports code or evaluates markup from a package.

The human session API resolves workspace or project surfaces on the server. Workspace app pages require the workspace management capability in this preview. Project tabs require project read access and editing requires the project update capability. The installation must have consented to the relevant scopes and must still pin an unrevoked artifact.

Hosted notes and direct VDK records share the installation quota and schema validator, while their record queries use separate partitions. Host-only partitions are `workspace` and `project:<uuid>`. The direct installation credential API sees the original empty partition. Hosting does not mint storage credentials for the browser. A project viewer receives only their authorized board access.

The private VDK supplies a deterministic package builder, a loopback-only install workflow with explicit scope approval, a storage client and a human session client for the host. ORBIT Canvas verifies both contribution points using a text-note board. More complex canvas primitives and isolated custom UI require separate versioned contracts.
