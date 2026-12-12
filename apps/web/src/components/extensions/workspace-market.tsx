"use client";

import Link from "next/link";
import { centralMarketplaceEnabled, marketEnabled, privateMarketplaceEnabled } from "./extension-client";
import { MarketplaceReviews } from "./marketplace-reviews";
import { WorkspaceAppCatalog } from "./workspace-app-catalog";
import { useWorkspace } from "@/components/providers/workspace-provider";

export function WorkspaceMarket({ appKey }: { appKey?: string }) {
  const { activeWorkspace, user, loading } = useWorkspace();
  if (loading) return <p role="status" className="text-sm text-text-secondary">Loading Market…</p>;
  if (!marketEnabled || !activeWorkspace || !user) {
    return <p className="text-sm text-text-secondary">Market is unavailable in this workspace.</p>;
  }
  const canManage = !user.is_private_member &&
    (activeWorkspace.owner_id === user.id || ["owner", "co_owner", "admin"].includes(activeWorkspace.my_role ?? ""));
  return (
    <div className="mx-auto min-w-0 max-w-5xl space-y-7">
      {!appKey && (
        <header className="flex flex-wrap items-end justify-between gap-3">
          <div className="space-y-1">
            <h1 className="text-3xl font-semibold tracking-tight">Market</h1>
            <p className="text-sm text-text-secondary">Apps available in {activeWorkspace.name}</p>
          </div>
          {canManage && <Link href="/dashboard/apps" className="text-sm font-medium text-text-secondary hover:text-text-primary">Open My Apps</Link>}
        </header>
      )}
      <WorkspaceAppCatalog key={`${activeWorkspace.id}/${appKey ?? ""}`} workspaceId={activeWorkspace.id}
        view={appKey ? "details" : "market"} appKey={appKey} canManage={canManage} />
      {!appKey && canManage && privateMarketplaceEnabled && !centralMarketplaceEnabled && (
        <MarketplaceReviews workspaceId={activeWorkspace.id} actorId={user.id} />
      )}
    </div>
  );
}
