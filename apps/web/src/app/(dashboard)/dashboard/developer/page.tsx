"use client";

import { centralMarketplaceEnabled, developerPortalEnabled } from "@/components/extensions/extension-client";
import { PublisherDashboard } from "@/components/extensions/publisher-dashboard";
import { useWorkspace } from "@/components/providers/workspace-provider";

export default function DeveloperPage() {
  const { activeWorkspace, user, loading } = useWorkspace();

  if (loading) return <p role="status" className="text-sm text-text-secondary">Loading…</p>;
  if (!developerPortalEnabled || !user?.is_email_verified || user.is_private_member || !activeWorkspace ||
      (centralMarketplaceEnabled && !user.developer_enabled)) {
    return <p className="text-sm text-text-secondary">The developer portal requires a verified account and a local marketplace workspace.</p>;
  }

  return <PublisherDashboard key={user.id} actorId={user.id} workspace={activeWorkspace} />;
}
