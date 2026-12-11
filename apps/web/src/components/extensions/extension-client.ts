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
const loopbackApi = ["localhost", "127.0.0.1", "[::1]"].includes(new URL(API_BASE_URL).hostname);
export const localCatalogEnabled = process.env.NEXT_PUBLIC_LOCAL_APP_CATALOG_ENABLED === "true" && loopbackApi;
export const privateMarketplaceEnabled = process.env.NEXT_PUBLIC_PRIVATE_MARKETPLACE_ENABLED === "true" && loopbackApi;
export const developerPortalEnabled = privateMarketplaceEnabled && process.env.NEXT_PUBLIC_DEVELOPER_PORTAL_ENABLED === "true";
export const githubBuildsEnabled = developerPortalEnabled && process.env.NEXT_PUBLIC_GITHUB_BUILDS_ENABLED === "true";
export const sandboxUiEnabled = process.env.NEXT_PUBLIC_SANDBOXED_EXTENSION_UI_ENABLED === "true" && loopbackApi;

export const host = createHostClient(options);
export const extensionRequest = createVoidTransport(options);

export function useHostedModules(workspaceId?: string, projectId?: string) {
  return useQuery({
    queryKey: ["hosted-modules", workspaceId, projectId],
    queryFn: async () => (await host.modules(workspaceId!, projectId)).filter((module) =>
      module.type !== "sandbox-worker" || sandboxUiEnabled),
    enabled: extensionHostEnabled && Boolean(workspaceId),
    retry: false,
  });
}

export function moduleHref(module: HostedModule) {
  return `/dashboard/apps/${module.installation_id}/${module.module_id}`;
}
