"use client";

import { useQuery } from "@tanstack/react-query";
import { createHostClient, createVoidTransport, HostedModule } from "@void-platform/vdk";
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
