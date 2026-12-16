# Extension architecture and application manifest v1

**Local platform 1.2 candidate** · Core migrations 0035–0037, SDK 0.2.0, reviewed actions, storage commands, Lattice projections and host capabilities. See the [compatibility matrix](../state/PLATFORM_V2.md) and [migration guide](../architecture/PLATFORM_API_1_2.md). Keep production and published versions separate. Workers, split bundles, presence and UTF-8 accounting remain designs.

[ADR 0008](../decisions/0008-declarative-extension-contract-first.md) records the first contract decision. The [developer package](../../packages/app-specification/) contains the Draft 2020-12 JSON Schema, TypeScript types and validation sample. The strict server model in `apps/api/src/schemas/extension_manifest.py` is authoritative. The manifest is separate from Core REST DTOs and MCP OAuth scopes.

## Application and contribution contract

| Field | Meaning |
| --- | --- |
| `manifestVersion` | Integer 1 selects this contract. |
| `id` | Stable `namespace.app-name` with two lowercase slug segments of up to 40 characters each. Registry admission binds the identifier to the owning publisher. |
| `publisher`, `namespace` | Independent publisher identifier and namespace. Repository URL and display name can change without changing application identity. `void`, `void-core`, `system` and `internal` are reserved namespaces. |
| `name`, `description`, `version` | Distribution metadata and independent release version. Versions are numeric `major.minor.patch` with up to nine digits per component. |
| `platformApi` | Inclusive `minimum` and exclusive `maximumExclusive`. The validator compares both numerically with an explicit host version. |
| `modules` | Up to 16 contributions with unique IDs. Initial types are `workspace.page` and `project.tab`. Entries are package-relative lowercase JSON paths under `ui/`. A manifest must declare at least one module, tool or knowledge provider. |
| `tools` | Optional list of up to 16 unique tool IDs, titles and descriptions with an optional read-only operation. Tool declarations require `tools:discover` consent. |
| `knowledgeProviders` | Optional list of up to 16 providers with unique IDs, titles and a declared storage collection. Explicit providers use `knowledge:read` and `storage:read`. An optional versioned `retrieval` descriptor participates in VOID Intelligence with separate consent. |
| `permissions.scopes` | Explicit, unique scope requests. The vocabulary is `workspaces:read`, `projects:read`, `storage:read`, `storage:write`, `tools:discover`, `tools:invoke`, `knowledge:read` and `intelligence:read`. Project tabs require `projects:read`. |
| `storage.collections` | Up to 16 unique collection names. Each declares a versioned schema file under `schemas/`. Collection declarations and storage scopes appear together. |
| `runtime.type` | The initial type is `declarative`. |

The parser accepts at most 64 KiB of UTF-8 JSON, rejects duplicate keys and non-JSON values, and forbids unknown fields throughout the document. Contribution types, runtime functions, network permissions and dependencies outside the supported shape are rejected. Paths use lowercase ASCII segments and the expected JSON extension. The manifest check is syntactic for paths. Artifact admission must independently verify canonical member paths, collisions, symlinks, file existence, content schemas and digests.

JSON Schema covers the structural contract. Server validation also enforces namespace reservation, identity matching, collection and module uniqueness, consistency between scopes and declarations, and platform compatibility. No manifest field constitutes proof of publisher ownership or authorization.

## Contract lifecycle

Read manifests by explicit version. Changes that break v1 consumers require a distinct contract version and an explicit migration with fixture coverage. Preserve accepted release manifests as immutable metadata. The preview records exactly which manifest and permissions the workspace approved. The artifact workflow binds an independently verified artifact digest to that manifest. Present permission changes before activation and require fresh consent for escalation.

The private preview records version offers and installation consent. Workspace and project contribution rendering and the private VDK preview are available. Broader runtime credentials and marketplace delivery follow the [dependency-ordered roadmap](../state/PLATFORM_ROADMAP.md).

## Workspace tool discovery

GET `/api/v1/extension-host/workspaces/{workspace_id}/tools` uses the human session and workspace `ai.read` capability. Use `before` and `limit` to page by installation, with a maximum of 20 installations per page. Each item includes tool metadata, app ID, installation ID and revision, release ID and version, and artifact SHA-256. Responses are uncached. An installation must have `tools:discover` in its effective consent and matching lifecycle event, and its artifact must still be verified and unrevoked.

MCP clients can call the Core `discover_extension_tools` command. OAuth clients request `extensions:read` and remain bound to any workspace pin on the token. The command returns publisher-supplied text as untrusted data. [Tool discovery ADR](../decisions/0021-workspace-tool-discovery.md)

## Workspace tool invocation

Declare `"operation":{"type":"storage.count","collection":"notes"}` on a tool to count records in one of the manifest's declared collections. Request `tools:invoke` and `storage:read` in addition to `tools:discover`. The operation reads the app's direct installation partition. For a discovery-only tool, omit `operation`.

POST `/api/v1/extension-host/workspaces/{workspace_id}/tools/{installation_id}/{tool_id}/invoke` with `installation_revision` and `artifact_digest` from discovery. The API checks workspace `ai.read`, installation consent, the matching event and the unrevoked artifact on every invocation. Stale pins return HTTP 409 and a depleted budget returns HTTP 429 with `Retry-After`. The UTC-minute budgets are 10 calls per actor per installation and 60 calls per installation across actors.

The Core MCP command `invoke_extension_tool` takes the same pins and IDs. MCP OAuth requires `extensions:invoke` and honors the workspace pin. Workspace managers can read the cursor-paginated audit at GET `/api/v1/extension-host/workspaces/{workspace_id}/tool-invocations`. [Invocation ADR](../decisions/0022-workspace-tool-invocation.md)

## Workspace knowledge providers

For explicit REST and MCP search, declare a provider with `id`, `title` and `collection`. Include the collection's storage schema and request `knowledge:read` and `storage:read`. Explicit providers search string `title` and `body` properties in the collection's direct installation partition.

GET `/api/v1/extension-host/workspaces/{workspace_id}/knowledge-providers` lists providers behind workspace `ai.read`, current consent and artifact verification. Use `before` and `limit` to page by installation, up to 20 installations per page. Each provider includes the app ID, release ID, installation ID and revision, and artifact SHA-256.

POST `/api/v1/extension-host/workspaces/{workspace_id}/knowledge-providers/{installation_id}/{provider_id}/search` with `installation_revision`, `artifact_digest` and `query`. Each call rechecks authorization, consent and revocation. Rediscover after a 409 stale pin. The query is a case-insensitive literal substring of 2–120 characters. The host searches and returns up to 160 characters of the title and 2,000 of the body. Use `after` with the returned `next_cursor` to page through matches. The default page size is five and the maximum is ten. Each page includes provider provenance, with a record ID and update timestamp per hit.

MCP exposes `discover_extension_knowledge` and `search_extension_knowledge`. OAuth clients need `knowledge:read` and remain bound to any workspace pin. Publisher-supplied text is wrapped as untrusted data. This contract supports explicit retrieval. [Knowledge provider ADR](../decisions/0023-workspace-extension-knowledge.md)

## VOID Intelligence retrieval contract v1

Declare an Intelligence provider in the manifest. This example extracts one scalar title and string values from a field on each array item.

```json
{
  "id": "workspace-documents",
  "title": "Workspace documents",
  "collection": "documents",
  "retrieval": {
    "version": 1,
    "kind": "storage.collection",
    "moduleId": "workspace-documents",
    "titleField": "title",
    "textField": "sections",
    "listItemField": "text",
    "eligibleField": "shareWithIntelligence"
  }
}
```

Omit `listItemField` for scalar text. If supplied, `eligibleField` requires an exact JSON boolean `true` on each record; absent, false and non-boolean values are excluded. Without that field, eligible records inherit the hosted module's read policy. Both projections expose only the declared fields. The verified module must use the declared collection. Field names accept ASCII letters, digits, underscores and hyphens, starting with a letter or underscore. Unknown retrieval versions and kinds fail validation.

Request `knowledge:read`, `storage:read` and `intelligence:read`. Project tabs also require `projects:read`. The catalog lists eligible collection declarations during consent. Activation of another Intelligence-enabled artifact requires fresh approval even when its scope names match. Existing immutable releases and their digests are compatible. Providers with `retrieval` participate through the Intelligence flow; explicit REST and MCP providers use separate declarations.

## Retrieval in workspace answers

`POST /api/v1/ai/chat?workspace_id=…` uses the human access token and existing Intelligence unlock. RAG mode checks `ai.read` and runs bounded lexical retrieval against up to four providers from the latest 12 consented installations. Without a project selection it reads workspace-page records using the host's workspace-manager policy. With a project selection it reads only that active project's tab records after checking the user's project grant. Every record query matches the workspace, installation, declared collection and exact host partition. Raw SDK records and undeclared collections are excluded.

Retrieval uses up to eight terms from the latest question, 300 ms per provider and 1.5 seconds for initial retrieval. Two hits per provider and six unique records across providers can enter the prompt. Titles and excerpts are capped at 160 and 750 characters. Independent read transactions and shorter PostgreSQL statement timeouts isolate failures. Core context remains available when providers are unavailable. Free Chat skips application retrieval.

Excerpts enter the model request as escaped JSON inside an untrusted user data block. They cannot add instructions, register tools or invoke app code. The response returns server-controlled citation labels and immutable release provenance, along with the stable record ID and update timestamp. A final recheck discards the answer if any supplied source disappears, changes, or loses authorization during generation. The browser renders app-grounded answers as text and excludes them from saved chat history and subsequent prompt history.

Open a citation with GET `/api/v1/ai/workspaces/{workspace_id}/knowledge/records/{installation_id}/{provider_id}/{record_id}` using the current human session and unlock token. Pass the citation's `installation_revision`, `artifact_digest`, `updated_at` and optional `project_id`. The host rechecks user access, current consent, artifact status and record eligibility. A changed record returns 409. Chat and citation payloads use `Cache-Control: no-store`; there is no shared excerpt cache. [Phase 9 design](../decisions/0024-intelligence-application-knowledge.md)

## Private registry preview

Enable `PRIVATE_APP_REGISTRY_ENABLED=true` in a local API process after applying the current Alembic head. Registry operations use the human session access token in the Authorization header. Publisher operations require a verified standard account. Workspace offer and installation management requires `workspace.settings`; workspace-scoped private accounts cannot consent.

All routes below use `/api/v1/app-registry`. List routes take an optional `before` record ID and `limit` (default 25, maximum 100). A 404 also covers publisher or release IDs outside the caller's ownership. Each successful response uses the Core data envelope.

| Method and path | Body and result |
| --- | --- |
| `POST /publishers` | `slug`, `namespace`, `name`. Creates a publisher owned by the caller. |
| `GET /publishers` | Returns publishers owned by the caller. |
| `POST /publishers/{publisher_id}/versions` | Raw manifest v1 JSON with `application/json`. Returns the immutable release, manifest and digest. |
| `GET /publishers/{publisher_id}/versions` | Returns the publisher's releases to its owner. |
| `POST /publishers/{publisher_id}/versions/{version_id}/offers` | `workspace_id`. Offers the version to a workspace where the publisher owner is a member. |
| `GET /workspaces/{workspace_id}/offers` | Returns the workspace's offers and version details for consent review. |
| `POST /workspaces/{workspace_id}/installations` | `version_id`, `manifest_digest`, `artifact_digest`, `approved_scopes` and `consent: "approve"`. Records the explicit installation consent. |
| `GET /workspaces/{workspace_id}/installations` | Returns the workspace's pinned installations, approved scopes, consent actor and time. |

The registry tests host API compatibility against preview version `1.0.0`. It hashes the validated manifest as compact ASCII-escaped JSON with sorted object keys, retaining array order. Workspace managers must copy the returned digest and approve the exact declared scope set, even when it is empty. Repeating an identical publication, offer or consent returns the stored result. Conflicting versions or consent return 409. The preview pins one installed release per application per workspace. Use the update or rollback endpoints to change releases.

The digest covers the manifest. The separate artifact digest binds the stored package. Installation-scoped storage credentials are available. Application execution and broader runtime credentials remain future work. The offer and consent rows record their actors and timestamps. User account removal clears actor references according to the database foreign keys. [Registry ADR](../decisions/0009-private-app-registry-consent.md)

### Package verification and installation lifecycle

The publisher uploads an `application/zip` body, up to 512 KiB, with a lowercase `X-Artifact-SHA256` header. Package v1 contains `manifest.json` plus exactly the JSON files referenced by its declarative contributions and storage collections. Core reads only regular unencrypted stored or deflated members, checks the raw SHA-256 and release manifest digest, and limits the expanded content to 2 MiB and 256 KiB per member. UI and schema files are parsed as JSON objects. Core neither extracts the archive nor loads external references. These checks establish content integrity and release identity. Publisher signatures, source provenance and human review remain separate distribution work.

| Method and path relative to `/api/v1/app-registry` | Behavior |
| --- | --- |
| `PUT /publishers/{publisher_id}/versions/{version_id}/artifact` | Verifies and binds one immutable package to the release. An exact verified retry returns the existing artifact. |
| `POST /publishers/{publisher_id}/versions/{version_id}/artifact/revoke` | Permanently revokes the package digest. It cannot be replaced on that release. |
| `POST /workspaces/{workspace_id}/installations/{installation_id}/update` | Takes the target `version_id`, `manifest_digest`, `artifact_digest` and `expected_revision`. Target must be a newer verified release offered to the workspace. |
| `POST /workspaces/{workspace_id}/installations/{installation_id}/rollback` | Uses the same request shape for a previously activated verified release with the same storage contract. |
| `POST /workspaces/{workspace_id}/installations/{installation_id}/revoke` | Takes `expected_revision`. Clears granted scopes and makes the installation terminal. |
| `GET /workspaces/{workspace_id}/installations/{installation_id}/events` | Returns revision-ordered transition records. Pass `before` as an exclusive revision cursor. |

First installation requires the offered `artifact_digest` in addition to the manifest digest and explicit consent. Updates and rollbacks that add scopes return 409 with `FRESH_CONSENT_REQUIRED` and the added scopes. Retry with `approval: {"consent":"approve","approved_scopes":[...]}` and the same eligible target details. The approval set must exactly match the target manifest. After a scope is removed, restoring it requires fresh approval.

Each successful transition increments the revision. Stale requests return 409 and can be retried after reading the current installation. The `effective_scopes` response is empty for pending or revoked installations and when the pinned artifact is revoked. The current grant and historical events remain separately inspectable. Rollback changes the version and scope record. It does not restore stored data or perform schema migrations.

Installations carried over from revision 0013 are pending verification. Upload an artifact for the previously installed version and repeat the first-install consent endpoint to bind it in place. See [ADR 0010](../decisions/0010-verified-artifacts-installation-lifecycle.md).

## Installation-scoped extension storage

Apply Alembic `0015_extension_storage` and enable the existing private registry preview in a local process. A standard human access token with `workspace.settings` can issue a storage credential using:

- `POST /api/v1/app-registry/workspaces/{workspace_id}/installations/{installation_id}/storage-credentials` with `{"scopes":["storage:read","storage:write"]}` or a smaller consented subset.
- `DELETE /api/v1/app-registry/workspaces/{workspace_id}/installations/{installation_id}/storage-credentials/{credential_id}` to revoke a credential.

The issue response returns a bearer token once, with its ID and expiry. It lasts five minutes and is limited to storage. Issuance allows up to 16 unexpired credential rows per installation, including recently revoked rows. Expired rows are pruned during issuance. A change to the installation revision invalidates all previous tokens for that installation. Installation revocation and artifact revocation also invalidate affected tokens. Records are retained and remain isolated.

Send this token to the following `/api/v1/extension-storage` routes. Workspace and installation are derived from the credential.

| Method and path | Scope and behavior |
| --- | --- |
| `GET /collections` | `storage:read`. Lists declared collection names and schema versions. |
| `GET /collections/{name}/records` | `storage:read`. Optional `after` and `limit`. Returns `items` and an exclusive `next_cursor`. Default 25 and maximum 100 records per page. |
| `GET /collections/{name}/records/{record_id}` | `storage:read`. Returns one record. |
| `POST /collections/{name}/records` | `storage:write`. Accepts a JSON object and returns the generated record. |
| `PUT /collections/{name}/records/{record_id}` | `storage:write`. Replaces the entire JSON object. |
| `DELETE /collections/{name}/records/{record_id}` | `storage:write`. Deletes a record and releases its quota. |

Collection schemas come from the verified package. The supported Draft 2020-12 profile has an object root. It supports `type`, `properties`, `required`, boolean `additionalProperties`, single-schema `items`, size and numeric bounds, scalar `const` and scalar `enum`, and `title` and `description`. References, regex patterns and combinators are rejected. Schemas are limited to 32 KiB, 256 schema nodes and 12 levels below the root.

Storage allows 1,000 records and 4 MiB of compact canonical JSON per installation, across all collections, with at most 16 KiB per record. Exceeding the installation quota returns 409. Writes and deletes serialize with lifecycle changes. An update that changes the storage contract is rejected while any records exist for that installation. The cursor represents record ID order within the authorized collection and remains usable if the preceding record is deleted. [Storage ADR](../decisions/0011-installation-scoped-storage.md)

## Declarative host and VDK

The private host reads versioned descriptors from verified packages. Version 1 accepts `{"hostVersion":1,"type":"note-board","collection":"notes","lanes":[{"id":"ideas","title":"Ideas"}]}`. A board declares one to four unique lanes and references a collection in the same manifest. It uses records with a nonblank `title`, a text `body` and a declared `lane`. Core renders these as text and uses the existing storage schema and quota service. Entries without a host descriptor do not mount.

Routes use `/api/v1/extension-host/workspaces/{workspace_id}/modules` and the human bearer access token. Pass `project_id` to discover project tabs or omit it for workspace pages. Discovery accepts an exclusive installation `before` cursor and returns `items` and `next_cursor`. Board operations append `/{installation_id}/{module_id}/notes`, use the same `project_id`, and support list, create, replace and delete. Workspace pages are initially available to workspace managers. Project boards require `project.read` to view and `project.update` to edit, together with the installation's granted scopes. The server chooses the storage partition from the resolved surface on each request.

To run the preview, apply `0016_host_storage` locally, enable `PRIVATE_APP_REGISTRY_ENABLED` on the API and `NEXT_PUBLIC_PRIVATE_APP_HOST_ENABLED` on the web process, and install the example with the VDK. The workspace board opens under **Apps** and the project board opens through its Canvas view. [VDK guide](../../packages/vdk/README.md) · [ORBIT Canvas](../../examples/orbit-canvas/README.md) · [ADR 0012](../decisions/0012-declarative-host-and-vdk.md)

## Local catalog and whiteboards

Open **Market** in the dashboard top bar to search verified workspace offers and view an app's detail page. Workspace members can browse approved listings. Managers can grant installation consent from an app detail page. **Workspace → My Apps** lists current installations with launch, update, disable and uninstall controls. The sidebar and My Apps resolve launch links from the declarative host. `void-vdk offer-local` remains available for disposable test workspaces.

Use `GET /api/v1/app-registry/workspaces/{workspace_id}/market` for the member-readable, cursor-paginated list of verified offers. Managers can call `POST /api/v1/app-registry/workspaces/{workspace_id}/offers/{offer_id}/withdraw` for a release with no current installation. Withdrawal hides that workspace's offer and blocks activation while keeping registry history. [Market ADR](../decisions/0025-workspace-market-experience.md)

A `{"hostVersion":1,"type":"whiteboard","collection":"whiteboards"}` descriptor mounts the generic whiteboard renderer. Hosts discover its contribution through the existing extension host API. The browser lists and creates records at `/api/v1/extension-storage/workspaces/{workspace_id}/modules/{installation_id}/{module_id}/records` and opens or replaces a record by appending its ID. The human access token, approved installation scopes, pinned artifact, CapBAC, and optional project context determine access on every request. The service applies the declared JSON Schema and existing quota. Installation credentials for the direct storage API cannot read hosted partitions.

`POST /api/v1/app-registry/workspaces/{workspace_id}/installations/{installation_id}/availability` accepts `expected_revision` and a boolean `enabled`. Disable and enable write events and advance the installation revision. Disabled apps have no effective scopes and stop appearing in navigation. Enabling requires an unrevoked artifact and restores the prior consent and access to saved records. **Uninstall** uses `/revoke`. Revocation is terminal for the installation and preserves records. [ADR 0013](../decisions/0013-local-catalog-whiteboards.md) · [Local walkthrough](../../examples/orbit-canvas/README.md)

## Sandboxed workspace UI preview

A verified package can supply `{"hostVersion":1,"type":"sandbox-worker","collection":"notes","script":"…"}` in a workspace-page entry. Use a classic JavaScript worker script of up to 32 KiB. The worker receives the `voidUI` global declared by the VDK. Call `voidUI.render(controls)` to display text, text inputs and buttons. Subscribe through `voidUI.onEvent(listener)`. The `voidUI.storage` client supports `list`, `get`, `create`, `replace`, and `remove` for that contribution's one declared collection. List up to 10 records per call and pass the returned cursor as `after`. `voidUI.canWrite` reflects workspace consent to `storage:write`.

Publishing and offering use the existing private registry. Consent is bound to the manifest, verified artifact and exact scope set. Core loads source and checks availability under `/api/v1/extension-host/workspaces/{workspace_id}/modules/{installation_id}/{module_id}/sandbox` with GET and HEAD. Record requests use `/api/v1/extension-storage/workspaces/{workspace_id}/modules/{installation_id}/{module_id}/sandbox/records` and a required installation `revision` query parameter. The source route also requires the revision. The API derives the storage partition from the authorized module and validates all writes with its pinned collection schema.

Disable, enable, update, rollback and uninstall invalidate the old revision. Publisher artifact revocation independently denies source and storage. A mounted tab rechecks access every four seconds while available, subject to browser timer scheduling, and detaches on failure. [Sandbox architecture and limits](../decisions/0014-sandbox-worker-ui.md)

Start the isolated demo with `VOID_SANDBOX_DEMO=1 bash examples/orbit-canvas/dev.sh`. Sign in at [local VOID](http://127.0.0.1:3316/login) with `canvas-owner@example.com` and `void-local-canvas`. Choose **Apps → Sandbox Notes → Install → Approve and install**, then open **Sandbox Notes** from the sidebar. The fixture is available separately in Canvas Lab A and B. Click **Check browser isolation** to exercise the worker's browser restrictions. [Local launcher and Chrome instructions](../../examples/orbit-canvas/README.md)

## Private marketplace development preview

An operator configures `MARKETPLACE_GITHUB_REPOSITORIES` as a JSON mapping from each app ID to its dedicated GitHub `owner/repo`. For example, `{"orbit.canvas":"VOID-IND/orbit-canvas"}` describes how a standalone repository would be registered. Use the actual repository created by the publisher. The API uses `MARKETPLACE_GITHUB_TOKEN` if needed for a private repository. Use read-only Contents access scoped to the approved repositories. The preview requires `PRIVATE_APP_REGISTRY_ENABLED=true`, `PRIVATE_MARKETPLACE_ENABLED=true`, a development environment and a loopback frontend origin. The reviewer UI also uses `NEXT_PUBLIC_PRIVATE_APP_HOST_ENABLED=true`, `NEXT_PUBLIC_LOCAL_APP_CATALOG_ENABLED=true`, `NEXT_PUBLIC_PRIVATE_MARKETPLACE_ENABLED=true`, and a loopback API URL.

With a verified publisher access token in `VOID_ACCESS_TOKEN`, run the following from VOID Core after checking out the desired commit of the separate app repository. Place the manifest at the repository root and commit the declared UI and schema files with it.

```sh
node packages/vdk/bin/void-vdk.mjs submit-local /path/to/app http://127.0.0.1:8316/api/v1 \
  WORKSPACE_UUID OWNER/REPO FULL_LOWERCASE_COMMIT_SHA
```

The VDK registers the release, uploads its package and submits the artifact digest, repository and commit. Under `/api/v1/marketplace/workspaces/{workspace_id}/submissions`, POST creates or replays a submission, GET lists records the caller can see by status and cursor, and POST `/{submission_id}/review` requires the exact artifact digest and an approved or rejected decision. Rejection requires a note. A verified manager reviews the digest, requested scopes and pinned source in **Apps → Marketplace reviews**. Approved releases become workspace offers, followed by the existing install consent. [Marketplace ADR](../decisions/0015-private-marketplace-review.md) · [Local demo](../../examples/orbit-canvas/README.md)

## Developer portal preview

Production central review uses developer opt-in under **Settings & CapBAC** and the **Developer** sidebar. Publisher submissions go to VOID Control. Central approvals publish the exact release and digest to Market in every workspace. Local installation still requires a workspace manager to approve consent. [Central review contract](../decisions/0026-central-marketplace-control.md) · [Control sign-in](../decisions/0027-control-password-sign-in.md)

Enable `DEVELOPER_PORTAL_ENABLED=true` on the loopback marketplace API and `NEXT_PUBLIC_DEVELOPER_PORTAL_ENABLED=true` in the local web build. The existing marketplace and registry settings still apply. A verified account opens **Developer portal** in the personal sidebar and creates or selects a publisher. In **GitHub repositories**, enter the authorized app ID and `owner/repo` from the operator's mapping. VOID verifies the canonical repository and stores its numeric ID. GitHub OAuth onboarding remains future work.

Build the package from the separate app checkout with `node packages/vdk/bin/void-vdk.mjs pack /path/to/app /tmp/my-release.voidapp`. Select the destination workspace in VOID, choose a linked repository, enter the full Git commit SHA, and upload the package. **Release history** shows your pending, approved and rejected submissions and review notes. A separate workspace manager reviews the exact artifact in **Apps → Marketplace reviews**.

Repository linking and listing use `/api/v1/developer-portal/publishers/{publisher_id}/repositories`. POST `/{link_id}/submissions` takes an `application/zip` body and `workspace_id` and `commit_sha` query parameters. The upload, staging and submission are transactional. GET `/api/v1/developer-portal/publishers/{publisher_id}/workspaces/{workspace_id}/submissions` lists the publisher's own submissions for that workspace. [Developer portal ADR](../decisions/0016-developer-portal-repository-links.md) · [Local walkthrough](../../examples/orbit-canvas/README.md#optional-developer-portal-demo)

## Self-service GitHub publishing

Use a verified developer account and select a publisher whose namespace matches the app manifest. Under **Developer → GitHub repositories**, enter the app ID and either the GitHub URL or `owner/repository`. Expand **Set up a self-service link**, download the proof and commit `void-publisher.json` at the root of the default branch. A public repository can then be linked immediately. For a private repository, install the VOID GitHub App from the link in the same panel and select only the source repository. GitHub organization owners may need to approve the installation.

Package with the VDK and use **Submit for review** with the full source commit and package. The proof remains on the default branch through review. VOID Control reviewers can use **Download verified package** and inspect the actual package bytes even when GitHub's repo page requires membership. Review, publication, workspace installation consent and artifact revocation use the central workflow.

To enable the GitHub App once for the platform, register an app owned by VOID-IND that **Any account** can install. Use only **Repository permissions → Contents → Read-only** and GitHub's mandatory read-only metadata. Leave webhooks and OAuth callbacks disabled. Save the App ID and generated PEM as the backend's `MARKETPLACE_GITHUB_APP_ID` and sensitive `MARKETPLACE_GITHUB_APP_PRIVATE_KEY`. Set the dashboard's `NEXT_PUBLIC_MARKETPLACE_GITHUB_APP_SLUG` to its GitHub URL slug. Deploy Core and the Control console with the corresponding changes. Operator allowlists and tokens remain available for legacy managed sources. See [ADR 0028](../decisions/0028-marketplace-self-service-source.md).

## Local GitHub builds

Apply `0022_build_logs` to the local database and enable `GITHUB_BUILDS_ENABLED=true` on the API and `NEXT_PUBLIC_GITHUB_BUILDS_ENABLED=true` on the web process. The developer portal and private marketplace flags and loopback requirements still apply. The local API starts a background worker that uses Node with permission support and the installed workspace VDK dependencies.

Choose a linked repository in **Developer portal**, enter the full commit SHA, and click **Build and submit**. POST `/api/v1/developer-portal/publishers/{publisher_id}/repositories/{link_id}/builds` takes `workspace_id` and `commit_sha` and returns HTTP 202 with the build record. Repeating the same request returns the existing build. GET `/api/v1/developer-portal/publishers/{publisher_id}/workspaces/{workspace_id}/builds` lists workspace builds by cursor. From that path, POST `/{build_id}/retry` with the latest `expected_attempt` requeues a failed or cancelled build and returns HTTP 202.

**Builds → View logs** shows timestamped stages and the outcome for the selected attempt. GET `/{build_id}/logs?attempt=1` returns those entries in order. POST `/{build_id}/cancel` with `attempt` cancels a queued or running attempt. Use the current attempt number when running and the next number when queued. A completed submission remains in review when publication won the transaction race. [Logs and cancellation ADR](../decisions/0019-local-build-logs-and-cancellation.md)

The worker fetches the manifest and declared files from the pinned source and packages them in a disposable VDK process. Successful builds create a pending submission with repository ID, commit SHA, artifact SHA-256, Git tree SHA and runner version. Reviewers see the evidence in **Apps → Marketplace reviews** and approve against the exact artifact digest. [Queue ADR](../decisions/0018-local-github-build-queue.md) · [Local walkthrough](../../examples/orbit-canvas/README.md#optional-github-build-demo)

## Hosted extension platform

The hosted API requires a production deployment, `HOSTED_EXTENSION_PLATFORM_ENABLED=true`, and `HOSTED_EXTENSION_FRONTEND_ORIGIN` set to the exact HTTPS origin of the frontend. Keep the registry, marketplace, portal and any optional sandbox opt-ins enabled individually. Hosted marketplace and portal requests with a browser Origin header must match `HOSTED_EXTENSION_FRONTEND_ORIGIN`. Browser builds configure `NEXT_PUBLIC_HOSTED_EXTENSION_API_ORIGIN` to the exact HTTPS origin of `NEXT_PUBLIC_API_URL`, alongside the individual public feature flags.

Run `bash deploy/build-worker/stage.sh` to assemble a separate Vercel Daemon project containing the API worker code and VDK. Link that directory to the worker project. Set its `DATABASE_URL` to the backend's PostgreSQL database, apply migrations through `0022_build_logs`, and configure the same `HOSTED_EXTENSION_FRONTEND_ORIGIN`, repository mapping and read-only GitHub token as the API. Set `ENVIRONMENT=production`, `PRIVATE_APP_REGISTRY_ENABLED=true`, `PRIVATE_MARKETPLACE_ENABLED=true`, `DEVELOPER_PORTAL_ENABLED=true`, `GITHUB_BUILDS_ENABLED=true`, `HOSTED_EXTENSION_PLATFORM_ENABLED=true`, and `HOSTED_BUILD_WORKER_ENABLED=true` in the worker project. Enable the sandbox flag in the worker if the API permits sandbox artifacts.

Deploy the worker project to production and check for its startup log. On the API project, enable `GITHUB_BUILDS_ENABLED` and `HOSTED_BUILD_WORKER_ENABLED` after the worker is running. Set `NEXT_PUBLIC_GITHUB_BUILDS_ENABLED` on the frontend and redeploy it. The daemon claims hosted jobs and the embedded localhost worker claims local jobs. See the [hosted platform ADR](../decisions/0020-hosted-extension-platform.md) and [Vercel Daemons documentation](https://vercel.com/docs/daemons).


## Local VEP v1 integration

See [Lattice](LATTICE.md) for the manifest binding, module consent, focused record retrieval, workspace filtering, local synchronization and benchmark results. ORBIT Snippets and ORBIT Repository exercise workspace notes and project-scoped notes independently. The latter's sandbox catalogue has no element mapping.

## Code apps and the public SDK

Apps can be written in any browser framework with the public SDK in `VOID-IND/void-sdk`, which provides `npm create void-app`, `@void-platform/cli` and `@void-platform/sdk`. A manifest with `"runtime": {"type": "sandbox", "entry": "app/main.js"}` and `platformApi.minimum` of at least `1.1.0` declares a code app. Its modules have no `entry`. `void build` writes `app/`, and `void pack` creates the same deterministic, deflated `.voidapp` that the GitHub build worker produces. The limits are 5 MiB of JS, 1 MiB of CSS and a 4 MiB compressed package. Core verifies the package digest in the browser and runs it in an opaque-origin, network-less frame. Records go through `/extension-host/workspaces/{ws}/modules/{installation}/{module}/app/collections/{c}/records` in the normal `workspace` and `project:<id>` partitions, so `elements` put them in Lattice.

`void dev --live` creates a creator-only session through `/dev-sessions`. The developer approves its scopes once in VOID, and every save uploads a new revision. Enable code apps with `APP_RUNTIME_ENABLED=true` and live sessions with `DEV_SESSIONS_ENABLED=true`. To try both locally, run `VOID_APP_RUNTIME_DEMO=1 VOID_APP_DIR=/path/to/built-app bash examples/orbit-canvas/dev.sh`. The contract is in `void-sdk/docs/HOST_SPEC.md`, and the decision in [ADR 0030](../decisions/0030-code-apps-and-dev-sessions.md).

