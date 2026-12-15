import assert from "node:assert/strict";

const base = new URL(process.env.VOID_WEB_URL ?? "http://127.0.0.1:3137");
assert(["127.0.0.1", "localhost", "[::1]"].includes(base.hostname), "Use a local website build.");
const get = (path) => fetch(new URL(path, base));

for (const path of ["/", "/features", "/terms", "/privacy", "/docs/human/tabs", "/docs/human/planning", "/about", "/developers", "/marketplace", "/docs", "/docs/human", "/docs/agents", "/login", "/register"]) {
  const response = await get(path);
  assert.equal(response.status, 200, path);
  assert.match(response.headers.get("content-type"), /text\/html/);
}

const index = await (await get("/llms.txt")).text();
const rawPaths = [...index.matchAll(/\]\(https?:\/\/[^/]+(\/docs\/raw\/[a-z\-/]+)\)/g)].map(([, path]) => path);
assert.equal(new Set(rawPaths).size, rawPaths.length);
assert(rawPaths.length >= 12);
const publicDocuments = await Promise.all(rawPaths.map(async path => {
  const response = await get(path);
  assert.equal(response.status, 200, path);
  assert.match(response.headers.get("content-type"), /text\/markdown/);
  return response.text();
}));
const full = await (await get("/llms-full.txt")).text();
const agent = await (await get("/docs/agents/context.md")).text();
const pack = await (await get("/docs/agents/context.md?pack=builder")).text();
assert.match(full, /# Dashboard tabs/);
assert.match(full, /lattice_manage_view/);
assert.match(full, /npm create void-app@latest/);
assert.doesNotMatch(full, /with the VDK|in the local preview/);
assert.match(pack, /# Build an application/);
assert.doesNotMatch(pack, /# Prepare a marketplace submission/);
assert.equal((await get("/docs/agents/context.md?pack=unknown")).status, 404);
assert.equal((await get("/docs/raw/human/internal")).status, 404);

for (const output of [index, full, agent, pack, ...publicDocuments]) {
  assert.doesNotMatch(output, /CONTROL_(?:SERVICE_KEY|ADMIN_PASSWORD_HASH)|BEGIN (?:RSA )?PRIVATE KEY|\/api\/v1\/control|AGENT_HANDOFF|DATABASE_URL|\/Users\//);
}

const schema = await get("/docs/spec/manifest.json");
assert.equal(schema.status, 200);
assert.equal((await schema.json()).properties.manifestVersion.const, 1);
const og = await get("/opengraph-image");
assert.equal(og.status, 200);
assert.match(og.headers.get("content-type"), /image\/png/);
const sitemap = await (await get("/sitemap.xml")).text();
assert.match(sitemap, /\/docs\/agents\/publisher/);
assert.doesNotMatch(sitemap, /dashboard|\/share\/|\/oauth\//);
const robots = await (await get("/robots.txt")).text();
assert.match(robots, /Disallow: \/dashboard/);
console.log(`Public smoke passed for ${rawPaths.length} article exports, links, schema, social image and crawl boundaries.`);
