#!/usr/bin/env node
import { createHash } from "node:crypto";
import { realpath, readFile, stat, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { zipSync } from "fflate";
import { createVoidTransport } from "../index.mjs";

const MAX_PACKAGE = 512 * 1024;
// Code apps (runtime "sandbox"). Must match @void-platform/cli so local and server packs have the same digest.
const MAX_APP_PACKAGE = 4 * 1024 * 1024;
const MAX_APP_EXPANDED = 8 * 1024 * 1024;
const appScript = /^app\/(?:[a-z0-9]+(?:[-_][a-z0-9]+)*\/)*[a-z0-9]+(?:[-_][a-z0-9]+)*\.js$/;
const appStyle = /^app\/(?:[a-z0-9]+(?:[-_][a-z0-9]+)*\/)*[a-z0-9]+(?:[-_][a-z0-9]+)*\.css$/;
function memberLimit(path) {
  if (path === "app/tools.js") return 1024 * 1024;
  if (appScript.test(path)) return 5 * 1024 * 1024;
  if (appStyle.test(path)) return 1024 * 1024;
  return 256 * 1024;
}
const modulePath = /^ui\/(?:[a-z0-9]+(?:[-_][a-z0-9]+)*\/)*[a-z0-9]+(?:[-_][a-z0-9]+)*\.json$/;
const schemaPath = /^schemas\/(?:[a-z0-9]+(?:[-_][a-z0-9]+)*\/)*[a-z0-9]+(?:[-_][a-z0-9]+)*\.json$/;
const uuidPattern = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;

async function packageDirectory(directory) {
  const root = await realpath(directory);
  async function read(path, limit) {
    const file = resolve(root, path);
    if (await realpath(file) !== file) throw new Error(`Symlinked package member: ${path}`);
    const info = await stat(file);
    if (!info.isFile() || info.size > limit) throw new Error(`Unsupported package member: ${path}`);
    return readFile(file);
  }
  const manifestBytes = await read("void.manifest.json", 64 * 1024);
  const manifest = JSON.parse(manifestBytes);
  const tools = manifest.tools === undefined ? [] : manifest.tools;
  const providers = manifest.knowledgeProviders === undefined ? [] : manifest.knowledgeProviders;
  if (manifest.manifestVersion !== 1 || !Array.isArray(manifest.modules) ||
      manifest.modules.length > 16 || !Array.isArray(tools) || tools.length > 16 ||
      !Array.isArray(providers) || providers.length > 16 ||
      (manifest.modules.length === 0 && tools.length === 0 && providers.length === 0) ||
      !Array.isArray(manifest.storage?.collections) || manifest.storage.collections.length > 16) {
    throw new Error("Expected a VOID v1 manifest with a contribution and a storage collections array.");
  }
  const elements = manifest.elements ?? [];
  if (!Array.isArray(elements) || elements.length > 8 ||
      Boolean(elements.length) !== Boolean(manifest.permissions?.scopes?.includes("lattice:read"))) {
    throw new Error("Lattice requires an elements array and matching lattice:read consent.");
  }
  for (const element of elements) {
    if (element?.version !== 1 || !manifest.modules.some(m => m.id === element.moduleId) ||
        !manifest.storage.collections.some(c => c.name === element.collection) ||
        !manifest.permissions.scopes.includes("storage:read") ||
        !["entity", "visual", "document", "dataset"].includes(element.primitive) ||
        typeof element.type !== "string" || typeof element.titleField !== "string") {
      throw new Error("Invalid VEP v1 storage mapping.");
    }
  }
  for (const provider of providers) {
    const retrieval = provider?.retrieval;
    if (retrieval != null && (retrieval.version !== 1 || retrieval.kind !== "storage.collection")) {
      throw new Error("Unsupported VOID knowledge retrieval contract.");
    }
  }
  const sandbox = manifest.runtime?.type === "sandbox";
  const modules = sandbox ? [] : manifest.modules.map(({ entry }) => entry);
  const schemas = manifest.storage.collections.map(({ schemaPath }) => schemaPath);
  const bundle = sandbox ? [manifest.runtime.entry, ...(manifest.runtime.styles ? [manifest.runtime.styles] : [])] : [];
  if (!modules.every((path) => typeof path === "string" && modulePath.test(path)) ||
      !schemas.every((path) => typeof path === "string" && schemaPath.test(path)) ||
      (sandbox && (!appScript.test(bundle[0]) || (bundle[1] !== undefined && !appStyle.test(bundle[1])) ||
        manifest.modules.some((module) => module.entry !== undefined)))) {
    throw new Error("Manifest module or collection paths are outside the supported package layout.");
  }
  if (sandbox && manifest.tools?.some(t => t.operation?.type === "planner.v1")) bundle.push("app/tools.js");
  const entries = { "manifest.json": manifestBytes };
  let expanded = manifestBytes.length;
  for (const path of [...new Set([...modules, ...schemas, ...bundle])].sort()) {
    const bytes = await read(path, memberLimit(path));
    if (path.endsWith(".json")) JSON.parse(bytes);
    else if (bytes.length === 0) throw new Error(`Empty package member: ${path}`);
    expanded += bytes.length;
    if (expanded > (sandbox ? MAX_APP_EXPANDED : 2 * 1024 * 1024)) throw new Error("Package exceeds the expanded size limit.");
    entries[path] = bytes;
  }
  // Declarative packages stay stored (level 0) so existing release digests never change.
  const artifact = zipSync(entries, { level: sandbox ? 9 : 0, mtime: new Date(1980, 0, 1) });
  if (artifact.byteLength > (sandbox ? MAX_APP_PACKAGE : MAX_PACKAGE)) throw new Error("Package exceeds its size limit.");
  return { artifact, manifest, manifestBytes };
}

function post(data) {
  return { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) };
}

async function stageLocal(directory, baseUrl, workspaceId, { install, repository, commitSha } = {}) {
  const parsed = new URL(baseUrl);
  if (!["localhost", "127.0.0.1", "[::1]"].includes(parsed.hostname) || !uuidPattern.test(workspaceId)) {
    throw new Error("Local staging requires a loopback API URL and a workspace UUID.");
  }
  const token = process.env.VOID_ACCESS_TOKEN;
  if (!token) throw new Error("Set VOID_ACCESS_TOKEN to a local human session access token.");
  const request = createVoidTransport({ baseUrl, getToken: () => token });
  const { artifact, manifest, manifestBytes } = await packageDirectory(directory);
  const registry = "/app-registry";
  const publishers = await request(`${registry}/publishers?limit=100`);
  const publisher = publishers.find((item) => item.slug === manifest.publisher) ??
    await request(`${registry}/publishers`, post({
      slug: manifest.publisher, namespace: manifest.namespace, name: manifest.publisher,
    }));
  const versions = `${registry}/publishers/${publisher.id}/versions`;
  const release = await request(versions, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: manifestBytes,
  });
  const digest = createHash("sha256").update(artifact).digest("hex");
  await request(`${versions}/${release.id}/artifact`, {
    method: "PUT", headers: { "Content-Type": "application/zip", "X-Artifact-SHA256": digest }, body: artifact,
  });
  if (repository) {
    const result = await request(`/marketplace/workspaces/${workspaceId}/submissions`, post({
      publisher_id: publisher.id, version_id: release.id, artifact_digest: digest, repository, commit_sha: commitSha,
    }));
    process.stdout.write(JSON.stringify(result) + "\n");
    return;
  }
  await request(`${versions}/${release.id}/offers`, post({ workspace_id: workspaceId }));
  if (!install) {
    process.stdout.write(JSON.stringify({ workspace_id: workspaceId, app: manifest.id, version: release.version }) + "\n");
    return;
  }
  const result = await request(`${registry}/workspaces/${workspaceId}/installations`, post({
    consent: "approve", version_id: release.id, manifest_digest: release.manifest_digest,
    artifact_digest: digest, approved_scopes: manifest.permissions.scopes,
  }));
  process.stdout.write(JSON.stringify(result) + "\n");
}

async function main([command, directory, target, workspaceId, option, commitSha, extra]) {
  if (command === "pack" && directory && target && !workspaceId) {
    const { artifact } = await packageDirectory(directory);
    await writeFile(target, artifact, { flag: "wx" });
    return;
  }
  if (command === "install-local" && directory && target && workspaceId && option === "--approve-manifest-scopes" && !commitSha) {
    await stageLocal(directory, target, workspaceId, { install: true });
    return;
  }
  if (command === "offer-local" && directory && target && workspaceId && !option) {
    await stageLocal(directory, target, workspaceId);
    return;
  }
  if (command === "submit-local" && directory && target && workspaceId && option && commitSha && !extra) {
    if (!/^[a-z0-9][a-z0-9-]{0,38}\/[a-z0-9][a-z0-9_.-]{0,99}$/i.test(option) || !/^[a-f0-9]{40}$/.test(commitSha)) {
      throw new Error("Supply a GitHub owner/repository and a full lowercase commit SHA.");
    }
    await stageLocal(directory, target, workspaceId, { repository: option, commitSha });
    return;
  }
  throw new Error(
    "Usage: void-vdk pack <app-directory> <output.voidapp>\n" +
    "       void-vdk submit-local <app-directory> <loopback-api-url> <workspace-id> <owner/repo> <commit-sha>\n" +
    "       void-vdk offer-local <app-directory> <loopback-api-url> <workspace-id>\n" +
    "       void-vdk install-local <app-directory> <loopback-api-url> <workspace-id> --approve-manifest-scopes",
  );
}

main(process.argv.slice(2)).catch((error) => {
  process.stderr.write(`${error.message}\n`);
  process.exitCode = 1;
});
