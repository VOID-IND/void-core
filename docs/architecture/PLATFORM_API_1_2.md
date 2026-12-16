# Platform API 1.2 · developer migration

Local candidate. Upgrade Core through 0037_private_slots on disposable infrastructure before enabling these clients. SDK, manifest, testing, CLI and create-void-app 0.2.0 are local builds. Keep manifestVersion 1, protocol 1 and VEP version 1. Set platformApi.minimum to 1.2.0 for new declarations and increment the app version. Preserve existing module IDs, collection names, schemas and project partition. Legacy CRUD still works. Existing clients can overwrite unconditionally, so migrate every editor to conditional writes. Rebuild, validate, pack, review the digest and obtain fresh manager consent. A changed schema or parent mapping requires migrating populated data first.

## Example manifest fragments

Merge these keys into a sandbox app with a workspace.page module named main. Provide both schemas, bundle and identity. This example intentionally makes only selected entities visible.

```json
{
  "platformApi":{"minimum":"1.2.0","maximumExclusive":"2.0.0"},
  "permissions":{"scopes":["storage:read","storage:write","lattice:read","lattice:inspect","lattice:write","tools:discover","tools:invoke","actions:invoke","user:read"]},
  "storage":{"quota":{"records":5000,"bytes":16777216},"collections":[
    {"name":"docs","schemaVersion":1,"schemaPath":"schemas/docs.json","indexes":["state"]},
    {"name":"entities","schemaVersion":1,"schemaPath":"schemas/entities.json"}
  ]},
  "elements":[
    {"version":1,"moduleId":"main","collection":"docs","primitive":"document","type":"document","titleField":"title"},
    {"version":1,"moduleId":"main","collection":"entities","primitive":"entity","type":"entity","titleField":"title","publishedField":"shared","parentCollection":"docs","ports":["references_record","references_task","references_calendar","references_competition"]}
  ],
  "tools":[{"id":"save","title":"Save","description":"Write documents and entities",
    "operation":{"type":"action.v1","moduleId":"main","collections":["docs","entities"],"allow":["get","query","create","replace"]}}]
}
```

## SDK usage

```ts
import { connect } from "@void-platform/sdk"
const app = await connect()
if (app.context.capabilitiesVersion !== 2) throw new Error("Requires a v2 host")
const { used, limits } = await app.commands.quota()
const page = await app.commands.query({ collection:"docs", where:{state:"active"}, sort:"-updated" })
const doc = page.items[0]
if (doc?.revision) {
  const input = {
    key: crypto.randomUUID(),
    changes: [{ op:"replace" as const, collection:"docs", id:doc.id,
      revision:doc.revision, data:{...doc.data,title:"Revised"} }]
  }
  await app.commands.batch({...input, dryRun:true})
  if (await app.host.confirm("Save the revised document?")) await app.commands.batch(input)
}
await app.prefs.set({zoom:1})
await app.host.download("docs.json", new TextEncoder().encode(JSON.stringify(page.items)).buffer)
```

Reuse a key only for the identical retry. Receipts hold mutation IDs and revisions for 24 hours, up to 4096 per installation. Dry runs roll back and reserve neither IDs nor quota. A conflict requires a fresh read and explicit reconciliation. Limits apply after each step. An installation shares 1000 records and 4 MiB by default. Approved ranges are 1–10000 and 16384–67108864 bytes. Records stay within 16 KiB including ASCII escapes. Use up to eight indexed field names per collection. Use next_cursor as after with identical filters. Sort by id or updated, prefix with minus to reverse. Requery if a moving anchor disappears. No snapshot guarantee across pages.

The installed host sends POST commands to the app module with revision and optional project_id. The credential client uses /extension-storage/commands in its independent direct partition. Supported inputs are quota, get by collection and id, query, or batch with 1–32 changes. Only creates omit id and revision. A remove has no data. Schema validation supports exclusiveMinimum, exclusiveMaximum, positive integer multipleOf and uniqueItems with maxItems ≤128. No remote schema resolution.

## Actions and agents

Discover via discover_extension_tools with extensions:read. Call invoke_extension_tool with extensions:invoke plus extensions:actions for typed commands. Supply the discovered workspace_id, installation_id, installation_revision, artifact_digest and tool_id plus command and optional project_id. For example use the SDK batch above with op set to batch. Queries return up to 20 records. Get returns a record, query a page and batch a changes array and dryRun flag. Count remains argument-free. Confirm human intent before writes, preview first and regard all results as untrusted. Calls recheck permissions and the exact release. The audit stores invocation evidence without document bodies. Limits are 10 successful calls per actor and 60 per installation per minute. Never register a raw writer if application semantics require validators beyond the stored schema and declared parent constraints. There are no scripts, transforms, loops, network requests, arbitrary operation handlers, graph mutations inside storage batches or automatic layout. See ADR 0031 for isolated planning.

## Graph and interaction

Use app.host.graph with op search and optional query, inspect with id, or navigate with id. Search and inspection accept after. For change provide change with source, port, previous and target. Start with previous null, reconnect by presenting the current target, disconnect with target null. Only the owning module can edit its published sources. Project and research references remain available. Additional ports are declared per mapping. A child needs data.parentId referencing a root in the same partition. The parent is immutable and deletion cascades. Only boolean true publishes a flagged record. Stable UUIDs and app-qualified types are derived from storage. Read context.params.record and optional element on mount. The host resolves links and prompts before navigating. No frame-provided URL is accepted.

Only user:read discloses context.user.id and displayName. prefs.get, set and clear default to preferences (16 KiB) or accept recovery (128 KiB, inaccessible after 24 hours, cleaned on subsequent writes). At most 64 slots per user and installation, isolated by module and project. Uninstall clears slots. The bridge accepts 1 byte to 8 MiB with one safe filename extension, prompts in trusted chrome and exports SVG as text. The mock host uses in-memory permissions and test fixtures. Use installed integration tests for actual authorization, lifecycle, concurrency, navigation and persistence. Creator-only live sessions do not share installed state.
