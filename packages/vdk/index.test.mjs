import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { unzipSync } from "fflate";
import { createHostClient, createStorageClient, createVoidTransport } from "./index.mjs";

test("storage sends installation credentials only to explicitly scoped record routes", async () => {
  const requests = [];
  const storage = createStorageClient({
    baseUrl: "http://127.0.0.1:3800/api/v1",
    getToken: () => "synthetic-storage-token",
    fetcher: async (url, options) => {
      requests.push({ url, options });
      return options.method === "DELETE"
        ? new Response(null, { status: 204 })
        : Response.json({ success: true, data: { items: [], next_cursor: null } });
    },
  });
  const notes = storage.collection("notes");
  await notes.list({ after: "record-id", limit: 10 });
  await notes.create({ title: "VDK note" });
  await notes.remove("record-id");
  assert.equal(requests[0].url, "http://127.0.0.1:3800/api/v1/extension-storage/collections/notes/records?after=record-id&limit=10");
  assert.equal(requests[0].options.headers.get("Authorization"), "Bearer synthetic-storage-token");
  assert.equal(requests[0].options.redirect, "error");
  assert.equal(requests[0].options.cache, "no-store");
  assert.equal(requests[1].options.body, '{"title":"VDK note"}');
  assert.throws(() => storage.collection(".."), TypeError);
});

test("host binds the project to every operation and retries human session refresh once", async () => {
  let token = "old";
  const requests = [];
  const host = createHostClient({
    baseUrl: "https://void.example/api/v1",
    getToken: () => token,
    refreshSession: async () => {
      token = "renewed";
      return true;
    },
    fetcher: async (url, options) => {
      requests.push([url, options.headers.get("Authorization")]);
      return requests.length === 1 ? Response.json({ detail: "Expired" }, { status: 401 })
        : Response.json({ success: true, data: { items: [], next_cursor: null } });
    },
  });
  await host.board("workspace", "installation", "canvas", "project").list();
  const expected = "https://void.example/api/v1/extension-host/workspaces/workspace/modules/installation/canvas/notes?project_id=project";
  assert.deepEqual(requests, [[expected, "Bearer old"], [expected, "Bearer renewed"]]);
  await host.board("workspace", "installation", "canvas", "project").get("record");
  assert.deepEqual(requests.at(-1), [expected.replace("notes?", "notes/record?"), "Bearer renewed"]);
  assert.throws(() => createVoidTransport({ baseUrl: "http://void.example", getToken: () => token }), TypeError);
  const send = createVoidTransport({ baseUrl: "https://void.example", getToken: () => token });
  await assert.rejects(send("//example.org/path"), TypeError);
});

test("Canvas packages are reproducible and include only the declared members", async () => {
  const temp = await mkdtemp(join(tmpdir(), "void-vdk-test-"));
  try {
    const cli = fileURLToPath(new URL("./bin/void-vdk.mjs", import.meta.url));
    const app = fileURLToPath(new URL("../../examples/orbit-canvas", import.meta.url));
    const one = join(temp, "one.voidapp");
    const two = join(temp, "two.voidapp");
    for (const target of [one, two]) execFileSync(process.execPath, [cli, "pack", app, target]);
    const bytes = await readFile(one);
    assert.deepEqual(bytes, await readFile(two));
    const members = unzipSync(bytes);
    assert.deepEqual(Object.keys(members).sort(), ["manifest.json", "schemas/whiteboard.json", "ui/canvas.json"]);
    const manifest = JSON.parse(Buffer.from(members["manifest.json"]));
    assert.equal(manifest.id, "orbit.canvas");
    assert.deepEqual(manifest.knowledgeProviders.map(({ collection, retrieval }) => ({
      collection, version: retrieval.version, kind: retrieval.kind,
    })), [
      { collection: "whiteboards", version: 1, kind: "storage.collection" },
      { collection: "whiteboards", version: 1, kind: "storage.collection" },
    ]);
  } finally {
    await rm(temp, { force: true, recursive: true });
  }
});

test("a tool-only release packages its manifest without executable files", async () => {
  const temp = await mkdtemp(join(tmpdir(), "void-vdk-tool-test-"));
  try {
    const sample = new URL("../app-specification/examples/notes.manifest.json", import.meta.url);
    const manifest = {
      ...JSON.parse(await readFile(sample, "utf8")),
      modules: [],
      permissions: { scopes: ["tools:discover"] },
      storage: { collections: [] },
      tools: [{ id: "find-notes", title: "Find notes", description: "Find matching notes." }],
    };
    await writeFile(join(temp, "void.manifest.json"), JSON.stringify(manifest));
    const cli = fileURLToPath(new URL("./bin/void-vdk.mjs", import.meta.url));
    const output = join(temp, "release.voidapp");
    execFileSync(process.execPath, [cli, "pack", temp, output]);
    const members = unzipSync(await readFile(output));
    assert.deepEqual(Object.keys(members), ["manifest.json"]);
    assert.deepEqual(JSON.parse(Buffer.from(members["manifest.json"])), manifest);
  } finally {
    await rm(temp, { force: true, recursive: true });
  }
});

test("module discovery advances through filtered installation pages", async () => {
  const requests = [];
  const client = createHostClient({
    baseUrl: "https://void.example/api/v1",
    getToken: () => "synthetic-human-token",
    fetcher: async (url) => {
      requests.push(url);
      const data = requests.length === 1
        ? { items: [], next_cursor: "installation-cursor" }
        : { items: [{ module_id: "project-canvas" }], next_cursor: null };
      return Response.json({ success: true, data });
    },
  });
  assert.deepEqual(await client.modules("workspace", "project"), [{ module_id: "project-canvas" }]);
  assert.equal(new URL(requests[1]).searchParams.get("before"), "installation-cursor");
});

test("sandbox storage and source requests keep the installed revision and abort signal", async () => {
  const calls = [];
  const controller = new AbortController();
  const client = createHostClient({
    baseUrl: "https://void.example/api/v1",
    getToken: () => "human-session",
    fetcher: async (url, options) => {
      calls.push({ url, signal: options.signal, method: options.method ?? "GET" });
      return options.method === "HEAD" ? new Response(null, { status: 204 }) :
        Response.json({ success: true, data: null });
    },
  });
  const sandbox = client.sandbox("workspace", "installation", "panel", 3, controller.signal);
  await sandbox.load();
  await sandbox.check();
  await sandbox.records.list({ limit: 5 });
  await sandbox.records.get("record-id");
  const root = "https://void.example/api/v1";
  const scope = "/workspaces/workspace/modules/installation/panel/sandbox";
  assert.deepEqual(calls, [
    { url: `${root}/extension-host${scope}?revision=3`, signal: controller.signal, method: "GET" },
    { url: `${root}/extension-host${scope}?revision=3`, signal: controller.signal, method: "HEAD" },
    { url: `${root}/extension-storage${scope}/records?revision=3&limit=5`, signal: controller.signal, method: "GET" },
    { url: `${root}/extension-storage${scope}/records/record-id?revision=3`, signal: controller.signal, method: "GET" },
  ]);
  assert.throws(() => client.sandbox("workspace", "installation", "panel", 0), TypeError);
});
