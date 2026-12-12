"use client";

import Link from "next/link";
import { extensionHostEnabled, marketEnabled } from "@/components/extensions/extension-client";
import { WorkspaceAppCatalog } from "@/components/extensions/workspace-app-catalog";
import { HostedModuleArea } from "@/components/extensions/hosted-module-area";
import { useWorkspace } from "@/components/providers/workspace-provider";

export default function WorkspaceAppsPage() {
  const { activeWorkspace, user } = useWorkspace();
  const canManage = !!activeWorkspace && !!user && !user.is_private_member &&
    (activeWorkspace.owner_id === user.id || ["owner", "co_owner", "admin"].includes(activeWorkspace.my_role ?? ""));

  return (
    <div className="min-w-0 space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold tracking-tight text-text-primary">All Apps</h1>
        {marketEnabled && <Link className="text-sm font-medium text-text-secondary hover:text-text-primary" href="/dashboard/market">Browse Market</Link>}
      </div>
      {extensionHostEnabled && activeWorkspace ? (
        marketEnabled && canManage ? (
          <WorkspaceAppCatalog key={activeWorkspace.id} workspaceId={activeWorkspace.id} view="library" canManage />
        ) :
          <HostedModuleArea key={activeWorkspace.id} workspaceId={activeWorkspace.id} />
      ) : <p className="text-sm text-text-secondary">Workspace apps are unavailable.</p>}
    </div>
  );
}
