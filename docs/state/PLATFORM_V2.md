# Platform API 1.2 · implementation plan and compatibility matrix

## Isolated MCP planners · 2026-12-17

[ADR 0035](../decisions/0035-isolated-planners.md) adds opt-in planner.v1 to Core and VDK 0.3.0.
AXIOM 0.5.0 exercises G1 for workspace generic graph creation and limited edits via OAuth MCP.
Vercel production uses a deny-all Sandbox per invocation. Local driver and MCP tests passed. Live Vercel and ChatGPT verification pending.
No migration or package publication. Earlier platform notes below describe the original baseline.
Reviewed Core a43c925, SDK 4cd8476 and the local orbit-axiom manifest and schemas. The gap report describes intended application behavior too. Its local checkout does not contain a complete release bundle. Tests must use actual schema files, and clearly distinguish a test harness from a shipped editor.

|Stage|Gap|Source finding and planned resolution|
|---|---|---|
|1|G2|extension_storage_service.py limits all partitions to 1000 records and 4 MiB. Keep defaults, add approved bounded overrides and usage.|
|1|G7, G8|save already serializes through installation authorization but has no client revision or batch boundary. Add locked conditional mutations, atomic batches and replay protection.|
|1|G9|page only seeks a UUID. Add indexed field equality and deterministic sort cursors. Keep 50 rows, 4 bridge calls and 16 KiB records as protective ceilings.|
|1|G16|extension_storage_schema restricts keywords and manifest caps collections at 16. Expand safe validation only. Keep external references, general regex and recursive composition unavailable.|
|2|G1|extension_tools and MCP already discover app declarations centrally. Only storage.count executes. Add typed reviewed commands, never arbitrary code.|
|3|G4, G6|lattice.PORTS has project and research references only for records. Extend typed targets, inspection and guarded edits.|
|3|G5|extension_manifest enforces unique module and partition. Keep the latter, add selective child collections. App types are already namespaced in lattice.projection.|
|3–4|G12|Lattice constructs record URLs. The frame context loses them. Pass only validated record and entity identities.|
|4|G3, G15|app-frame only allows scripts and forms. File inputs already work. Add host-confirmed downloads and interaction without relaxing CSP.|
|4|G10, G11|protocol.AppContext omits user, and opaque frames lack persistent browser storage. Add minimal context and scoped private data.|
|5|G13, G14|frameCsp and cli/build.ts constrain workers and inline assets. Design reviewed asset graphs and isolated workers.|
|5|G17, G18|records-changed is no presence channel. canonical_json uses ASCII escapes. Design collaboration and versioned byte accounting without changing legacy digests.|

Run local PostgreSQL migration and focused rollback, race, quota and isolation tests before moving from storage to actions. Then test discovery and audit, graph lifecycle, bridge and sandbox parity, and packaging in that order. Finish with legacy suites and release documentation. No publication or hosted changes.

## Compatibility after local implementation

|Gap|Availability in 1.2|Remaining application work or boundary|
|---|---|---|
|G1|Headless action.v1 and existing storage.count through the central invoker|Declare allowed operations. No arbitrary document engine, Zod code or geometry execution.|
|G2|Consent-bound quota and usage|Request an override or keep existing defaults.|
|G3|Host-confirmed file export|PNG, PDF, JSON and text. Active SVG exports as .svg.txt. Keep browser file input for import.|
|G4|Authorized graph search, inspection and compare-and-set edits|Declare inspection and write scopes.|
|G5|Multiple mappings per sandbox module|Use separate child records with publication flags. Internal JSON stays private.|
|G6|Registered directional references to visible records and Core resources|One target per port. Arbitrary custom predicates are unsupported.|
|G7|Revision preconditions under database locks|Move editing clients off unconditional legacy PUT.|
|G8|Atomic, idempotent batches|Group up to 32 mutations and 256 KiB. Stage larger immutable chunks before the final conditional index swap.|
|G9|GIN indexed equality and seek pages|Up to four filters. Sort by ID or update time, no free-text search.|
|G10|Optional user ID and display name|Requires explicit user:read.|
|G11|Private preferences and expiring recovery|Server-backed, no offline guarantee.|
|G12|Verified record and child links|Read context.params on mount. Links never open another installation's data in the current frame.|
|G13–14|Design only|Keep the single bundle and cooperative scheduling.|
|G15|Host confirmation and entity navigation|No popups, arbitrary URLs, native prompts or modal grants.|
|G16|Bounded uniqueness and numeric constraints|16 collections and restricted schema profile retained.|
|G17–18|Design only|No presence or accounting change. SDK validation now counts escaped Unicode.|

See [runtime design](../decisions/0033-reviewed-runtime-assets.md) and [developer guide](../architecture/PLATFORM_API_1_2.md). The local reference test builds a minimal entry against the sibling app's unmodified collection schemas and tests original and upgraded manifests. It checks packaging, artifact verification, pinned source comparison using an in-process GitHub fixture, private marketplace submission, independent approval, installation, download and a frame-independent write and query. It does not execute the AXIOM editor.
