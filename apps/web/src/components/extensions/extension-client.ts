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
export const localCatalogEnabled = process.env.NEXT_PUBLIC_LOCAL_APP_CATALOG_ENABLED === "true" &&
  /^https?:\/\/(localhost|127\.0\.0\.1|\[::1\])(?=[:/]|$)/.test(API_BASE_URL);

export const host = createHostClient(options);
export const extensionRequest = createVoidTransport(options);

export function useHostedModules(workspaceId?: string, projectId?: string) {
  return useQuery({
    queryKey: ["hosted-modules", workspaceId, projectId],
    queryFn: () => host.modules(workspaceId!, projectId),
    enabled: extensionHostEnabled && Boolean(workspaceId),
    retry: false,
  });
}

export function moduleHref(module: HostedModule) {
  return `/dashboard/apps/${module.installation_id}/${module.module_id}`;
}
