"use client";

import { useQuery } from "@tanstack/react-query";
import { createHostClient, createVoidTransport, HostedModule, VoidApiError } from "@void-platform/vdk";
import type { AppStorage } from "./app-frame";
import type { JsonObject, RecordItem, RecordPage } from "./app-bridge";
import { API_BASE_URL, ApiClient } from "@/lib/api";

const options = {
  baseUrl: API_BASE_URL,
  getToken: () => ApiClient.getToken(),
  refreshSession: () => ApiClient.refreshSession(),
};

export const extensionHostEnabled = process.env.NEXT_PUBLIC_PRIVATE_APP_HOST_ENABLED === "true";
const apiUrl = new URL(API_BASE_URL);
const loopbackApi = ["localhost", "127.0.0.1", "[::1]"].includes(apiUrl.hostname);
const hostedApi = apiUrl.protocol === "https:" && apiUrl.origin === process.env.NEXT_PUBLIC_HOSTED_EXTENSION_API_ORIGIN;
const extensionPlatformAvailable = loopbackApi || hostedApi;
export const localCatalogEnabled = process.env.NEXT_PUBLIC_LOCAL_APP_CATALOG_ENABLED === "true" && extensionPlatformAvailable;
export const privateMarketplaceEnabled = process.env.NEXT_PUBLIC_PRIVATE_MARKETPLACE_ENABLED === "true" && extensionPlatformAvailable;
export const developerPortalEnabled = privateMarketplaceEnabled && process.env.NEXT_PUBLIC_DEVELOPER_PORTAL_ENABLED === "true";
export const centralMarketplaceEnabled = process.env.NEXT_PUBLIC_CENTRAL_MARKETPLACE_ENABLED === "true";
export const githubBuildsEnabled = developerPortalEnabled && process.env.NEXT_PUBLIC_GITHUB_BUILDS_ENABLED === "true";
export const sandboxUiEnabled = process.env.NEXT_PUBLIC_SANDBOXED_EXTENSION_UI_ENABLED === "true" && extensionPlatformAvailable;
export const marketEnabled = extensionHostEnabled && (localCatalogEnabled || privateMarketplaceEnabled);

export const host = createHostClient(options);
export const extensionRequest = createVoidTransport(options);

export function marketAppHref(appKey: string) {
  return `/dashboard/market/${encodeURIComponent(appKey)}`;
}

function hostedModulesStorageKey(workspaceId?: string, projectId?: string) {
  return `void_hosted_modules_${workspaceId ?? ""}_${projectId ?? ""}`;
}

function readStoredHostedModules(workspaceId?: string, projectId?: string): HostedModule[] | undefined {
  if (typeof window === "undefined" || !workspaceId) return undefined;
  try {
    const raw = window.sessionStorage.getItem(hostedModulesStorageKey(workspaceId, projectId));
    if (!raw) return undefined;
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : undefined;
  } catch {
    return undefined;
  }
}

export function useHostedModules(workspaceId?: string, projectId?: string) {
  return useQuery({
    queryKey: ["hosted-modules", workspaceId, projectId],
    initialData: () => readStoredHostedModules(workspaceId, projectId),
    initialDataUpdatedAt: 0,
    queryFn: async () => {
      const modules = (await host.modules(workspaceId!, projectId)).filter((module) =>
        module.type !== "sandbox-worker" || sandboxUiEnabled);
      if (typeof window !== "undefined" && workspaceId) {
        try {
          window.sessionStorage.setItem(
            hostedModulesStorageKey(workspaceId, projectId),
            JSON.stringify(modules),
          );
        } catch {
          // Ignore storage write errors
        }
      }
      return modules;
    },
    enabled: extensionHostEnabled && Boolean(workspaceId),
    retry: false,
  });
}

export function moduleHref(module: HostedModule) {
  return `/dashboard/apps/${module.installation_id}/${module.module_id}`;
}


/** Fetches package bytes with the human session. The frame verifies them before running anything. */
async function fetchBytes(path: string, signal?: AbortSignal): Promise<Uint8Array> {
  const send = (token: string | null) => fetch(`${API_BASE_URL.replace(/\/$/, "")}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {}, cache: "no-store", credentials: "omit", redirect: "error", signal,
  });
  let response = await send(ApiClient.getToken());
  if (response.status === 401 && await ApiClient.refreshSession()) response = await send(ApiClient.getToken());
  if (!response.ok) {
    const body = await response.json().catch(() => null) as { detail?: unknown } | null;
    throw new VoidApiError(response.status, typeof body?.detail === "string" ? body.detail : "Could not load the app package.");
  }
  return new Uint8Array(await response.arrayBuffer());
}

function query(values: Record<string, string | number | undefined | null>) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) if (value !== undefined && value !== null) params.set(key, String(value));
  return params.size ? `?${params}` : "";
}

function jsonBody(method: string, data: unknown) {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) };
}

function recordStorage(base: (collection: string) => string, params: Record<string, string | number | undefined>): AppStorage {
  return {
    list: (c, { after, limit }) => extensionRequest(`${base(c)}${query({ ...params, after, limit })}`) as Promise<RecordPage>,
    get: (c, id) => extensionRequest(`${base(c)}/${id}${query(params)}`) as Promise<RecordItem>,
    create: (c, data: JsonObject) => extensionRequest(`${base(c)}${query(params)}`, jsonBody("POST", data)) as Promise<RecordItem>,
    replace: (c, id, data: JsonObject) => extensionRequest(`${base(c)}/${id}${query(params)}`, jsonBody("PUT", data)) as Promise<RecordItem>,
    remove: async (c, id) => { await extensionRequest(`${base(c)}/${id}${query(params)}`, { method: "DELETE" }); },
  };
}

/** An installed code app (`runtime.type: "sandbox"`). Every call is pinned to the installation revision. */
export function installedApp(workspaceId: string, module: HostedModule, projectId?: string) {
  const root = `/extension-host/workspaces/${workspaceId}/modules/${module.installation_id}/${module.module_id}/app`;
  const params = { revision: module.installation_revision, project_id: projectId };
  return {
    loadPackage: (signal: AbortSignal) => fetchBytes(`${root}/package${query(params)}`, signal),
    command: <T = unknown>(method: "commands" | "preferences" | "graph", data: unknown) =>
      extensionRequest(`${root}/${method}${query(params)}`, jsonBody("POST", data)) as Promise<T>,
    check: async () => { await extensionRequest(`${root}${query(params)}`, { method: "HEAD" }); },
    storage: recordStorage((c) => `${root}/collections/${c}/records`, params),
  };
}

export interface DevSession {
  id: string;
  workspace_id: string;
  app_id: string;
  name: string;
  version: string;
  revision: number;
  artifact_digest: string | null;
  requested_scopes: string[];
  approved_scopes: string[];
  needs_consent: boolean;
  modules: Array<{ id: string; type: "workspace.page" | "project.tab"; title: string }>;
  elements: Array<{ moduleId: string; collection: string; type: string; primitive: string }>;
  expires_at: string;
  path: string;
}

/** A creator-only live preview started by `void dev --live`. */
export const devSessions = {
  get: (id: string) => extensionRequest(`/dev-sessions/${id}`) as Promise<DevSession>,
  approve: (id: string, scopes: string[]) =>
    extensionRequest(`/dev-sessions/${id}/consent`, jsonBody("POST", { approved_scopes: scopes })) as Promise<DevSession>,
  stop: async (id: string) => { await extensionRequest(`/dev-sessions/${id}`, { method: "DELETE" }); },
  app(id: string, moduleId: string, projectId?: string) {
    return {
      loadPackage: (signal: AbortSignal) => fetchBytes(`/dev-sessions/${id}/package`, signal),
      storage: recordStorage((c) => `/dev-sessions/${id}/modules/${moduleId}/collections/${c}/records`, { project_id: projectId }),
    };
  },
};
