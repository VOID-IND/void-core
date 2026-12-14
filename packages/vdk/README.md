# VOID Development Kit

The private `@void-platform/vdk` preview exposes a JavaScript client with TypeScript declarations and the `void-vdk` CLI. It targets Node 20+ and modern browsers.

## Package an app

Create `void.manifest.json` and the UI and schema files it references. The CLI reads exactly those files, uses a fixed ZIP timestamp, and writes a new `.voidapp` file.

```sh
node packages/vdk/bin/void-vdk.mjs pack examples/orbit-canvas /tmp/orbit-canvas.voidapp
```

The private API is authoritative for manifest, artifact and schema validation.

## Install in a local test workspace

Enable the private preview on a migrated loopback API. Use a local human access token for a verified workspace manager. Inspect the example manifest's scopes before approving with the command.

```sh
node packages/vdk/bin/void-vdk.mjs install-local examples/orbit-canvas \
  http://127.0.0.1:8000/api/v1 WORKSPACE_ID --approve-manifest-scopes
```

The command uses `VOID_ACCESS_TOKEN` and prints the installation record. It creates or reuses the caller's publisher, publishes the manifest, uploads the package, offers the release, and records consent for the exact release and scopes.

## Offer a release for installation in the local UI

Use `offer-local` with the same arguments as `install-local`, except for the approval flag. It publishes and verifies the package and creates a workspace offer. The workspace manager reviews permissions and grants consent in **Apps → Install**. [Local Canvas walkthrough](../../examples/orbit-canvas/README.md)

## Submit a GitHub release for private review

Use `submit-local <app-directory> <loopback-api-url> <workspace-id> <owner/repo> <commit-sha>`. Set `VOID_ACCESS_TOKEN` to the local verified publisher's session token. Checkout the full commit of the approved standalone repository. VOID compares the resulting package with the GitHub source bytes. A different workspace manager reviews the submission in **Apps → Marketplace reviews**. [Private marketplace guide](../../docs/architecture/EXTENSION_ARCHITECTURE.md#private-marketplace-development-preview)

## Use extension storage

Pass a short-lived storage credential issued by a workspace manager. Keep it in process or client memory and obtain a new credential through the registry when it expires.

```ts
import { createStorageClient } from "@void-platform/vdk";

const store = createStorageClient({ baseUrl, getToken: () => storageToken });
const notes = store.collection<{ title: string; body: string; lane: string }>("notes");

const saved = await notes.create({ title: "Draft decision", body: "", lane: "ideas" });
const page = await notes.list({ limit: 25 });
await notes.replace(saved.id, { ...saved.data, lane: "decisions" });
```

`createHostClient` uses a human access token to list a workspace or project's declarative modules and read or change note records on an authorized board. Hosted board records and direct SDK records have separate storage partitions.

## Contribute knowledge to VOID Intelligence

Add `knowledgeProviders[].retrieval` to the manifest using contract `version: 1` and `kind: "storage.collection"`. Bind it to a hosted module and its declared collection. Name the title and excerpt fields, and use `listItemField` to extract text from the objects in an array. Use `eligibleField` to require an explicit boolean opt-in on individual records.

Request `knowledge:read`, `storage:read` and `intelligence:read`. Project modules also require `projects:read`. A workspace manager reviews the eligible collection declarations and approves the exact release. Intelligence applies the module's current user access policies during retrieval and when a citation is opened. [Provider contract and example](../../docs/architecture/EXTENSION_ARCHITECTURE.md#void-intelligence-retrieval-contract-v1)

Run `pnpm --filter @void-platform/vdk test` for client and Canvas packaging checks. [fflate ZIP API](https://github.com/101arrowz/fflate/blob/master/docs/functions/zipSync.md)

## VOID Element Protocol v1 · local preview

For a declarative module backed by a collection, request storage:read and lattice:read. Project tabs also require projects:read. Add one mapping per module and storage partition to the manifest.

```json
{"elements":[{"version":1,"moduleId":"notes","collection":"notes","type":"note","primitive":"document","titleField":"title"}]}
```

The module ID and collection must match the packaged descriptor. Use a string title field. Types are qualified by the app ID. Supported primitives are visual, document, entity and dataset. Managers must approve a new artifact when mappings change. See [Lattice](../../docs/architecture/LATTICE.md).


A hosted note board can reopen a mapped record with `host.board(workspaceId, installationId, moduleId, projectId).get(recordId)`. Preserve the original project ID. Discovery advertises `lattice_enabled` for eligible modules. The server rechecks access on each read. A sandbox worker cannot opt its collection into Lattice. See [the local integration guide](../../docs/architecture/LATTICE.md) for workspace and project examples.
