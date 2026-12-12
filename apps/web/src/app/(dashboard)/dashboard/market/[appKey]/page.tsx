import { WorkspaceMarket } from "@/components/extensions/workspace-market";

export default async function MarketAppPage({ params }: { params: Promise<{ appKey: string }> }) {
  const { appKey } = await params;
  return <WorkspaceMarket appKey={appKey} />;
}
