import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { createHostClient, createStorageClient, createVoidTransport, VoidApiError } from "../../packages/vdk/index.mjs";

const [baseUrl, workspaceId, projectId, installationId] = process.argv.slice(2);
const token = process.env.VOID_ACCESS_TOKEN;
if (!baseUrl || !workspaceId || !projectId || !installationId || !token ||
    !["127.0.0.1", "localhost", "[::1]"].includes(new URL(baseUrl).hostname)) {
  throw new Error("Run with VOID_ACCESS_TOKEN and arguments: loopback-api-url workspace-id project-id installation-id.");
}

const options = { baseUrl, getToken: () => token };
const transport = createVoidTransport(options);
const host = createHostClient(options);
const workspace = host.board(workspaceId, installationId, "workspace-canvas");
const project = host.board(workspaceId, installationId, "project-canvas", projectId);
const credentials = `/app-registry/workspaces/${workspaceId}/installations/${installationId}/storage-credentials`;
const credential = await transport(credentials, {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({ scopes: ["storage:read", "storage:write"] }),
});
const storage = createStorageClient({ baseUrl, getToken: () => credential.token }).collection("notes");
const suffix = randomUUID().slice(0, 8);
const created = [];

try {
  assert.ok((await host.modules(workspaceId)).some((item) =>
    item.installation_id === installationId && item.module_id === "workspace-canvas"));
  assert.ok((await host.modules(workspaceId, projectId)).some((item) =>
    item.installation_id === installationId && item.module_id === "project-canvas"));

  const note = { title: `Canvas smoke ${suffix}`, body: "", lane: "ideas" };
  const workspaceNote = await workspace.create(note);
  created.push([workspace, workspaceNote.id]);
  const projectNote = await project.create(note);
  created.push([project, projectNote.id]);
  const sdkNote = await storage.create(note);
  created.push([storage, sdkNote.id]);

  assert.deepEqual((await storage.get(sdkNote.id)).data, note);
  await assert.rejects(storage.get(projectNote.id), (error) => error instanceof VoidApiError && error.status === 404);
  await assert.rejects(
    project.replace(workspaceNote.id, note), (error) => error instanceof VoidApiError && error.status === 404,
  );
  assert.equal((await project.replace(projectNote.id, { ...note, lane: "decisions" })).data.lane, "decisions");
  console.log("Canvas workspace and project modules, VDK storage, and partition isolation passed.");
} finally {
  try {
    await Promise.all(created.map(([collection, id]) => collection.remove(id)));
  } finally {
    await transport(`${credentials}/${credential.id}`, { method: "DELETE" });
  }
}
