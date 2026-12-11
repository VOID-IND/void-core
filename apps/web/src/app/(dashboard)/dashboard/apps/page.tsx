"use client";

import { extensionHostEnabled, localCatalogEnabled, privateMarketplaceEnabled } from "@/components/extensions/extension-client";
import { MarketplaceReviews } from "@/components/extensions/marketplace-reviews";
import { WorkspaceAppCatalog } from "@/components/extensions/workspace-app-catalog";
import { HostedModuleArea } from "@/components/extensions/hosted-module-area";
import { useWorkspace } from "@/components/providers/workspace-provider";

export default function WorkspaceAppsPage() {
  const { activeWorkspace, user } = useWorkspace();

  return (
    <div className="min-w-0 space-y-5">
      <h1 className="text-2xl font-semibold tracking-tight text-text-primary">Apps</h1>
      {extensionHostEnabled && activeWorkspace ? (
        localCatalogEnabled ? (
          <div key={activeWorkspace.id} className="space-y-8">
            <WorkspaceAppCatalog workspaceId={activeWorkspace.id} />
            {privateMarketplaceEnabled && user && <MarketplaceReviews workspaceId={activeWorkspace.id} actorId={user.id} />}
          </div>
        ) :
          <HostedModuleArea key={activeWorkspace.id} workspaceId={activeWorkspace.id} />
      ) : <p className="text-sm text-text-secondary">Workspace apps are unavailable.</p>}
    </div>
  );
}
