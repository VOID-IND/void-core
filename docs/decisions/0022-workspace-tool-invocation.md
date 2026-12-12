# ADR 0022 — Workspace Tool Invocation

- Status: Accepted
- Date: 2026-12-12

The first invokable operation is `storage.count`. A reviewed manifest may bind a tool to one declared collection using `operation: {"type":"storage.count","collection":"notes"}`. Discovery-only releases retain their digest and remain discoverable. Operation declarations require `tools:discover`, `tools:invoke` and `storage:read`. A scope increase follows the existing fresh-consent flow.

REST and the Core MCP command `invoke_extension_tool` use the same service. A human caller needs workspace `ai.read`. MCP OAuth also needs `extensions:invoke` and remains bound to the token's workspace pin. The caller supplies the installation revision and artifact digest from discovery. Every call rechecks the current workspace, active installation, consent event, exact release and unrevoked artifact before running the operation. The handler returns the count in the installation's direct storage partition. It receives no record selector or input arguments and makes no outbound requests.

Invocation takes the installation lock before reading and locking the artifact, following lifecycle lock order. Under that lock, the service enforces 10 successful calls per actor and 60 across callers per installation in each UTC minute. The audit row and quota use the same transaction. Authenticated callers targeting a known installation can produce at most one scope or lifecycle rejection and one limit rejection per actor and installation per minute. Audit rows record IDs, pins, time and outcome. Workspace managers can page through their workspace's audit. Record contents and tool results are excluded from the audit.

Migration `0023_tool_invocations` adds one audit and accounting table. The operation fits the existing Vercel API on Hobby and uses no hosted build worker or paid service.
