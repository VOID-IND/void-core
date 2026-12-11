# ADR 0021 — Workspace Tool Discovery

- Status: Accepted
- Date: 2026-12-12

Manifest v1 can declare a bounded set of tool IDs, titles and descriptions with `tools:discover`. Existing manifests keep their canonical digests. A tool-only application can package just its manifest. Discovery adds neither executable handlers nor external URLs to the manifest contract.

Read the catalog through the human extension-host API or the Core MCP command `discover_extension_tools`. Both use the workspace `ai.read` capability. MCP OAuth also requires `extensions:read` and respects the token's workspace pin. Publisher text in MCP results is marked as untrusted. Declared app tools are metadata in the response and are not dispatched as MCP commands.

Each result binds a tool to the current installation revision, release and artifact digest. The query requires active status, installation consent for the scope, the matching lifecycle event and the exact unrevoked artifact. Disabling or revoking an installation or revoking its artifact removes the tools from the next discovery request. This uses the existing registry tables.
