"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { extensionHostEnabled } from "@/components/extensions/extension-client";
import { HostedModuleArea } from "@/components/extensions/hosted-module-area";
import { useWorkspace } from "@/components/providers/workspace-provider";

export default function WorkspaceModulePage() {
  const { installationId, moduleId } = useParams<{ installationId: string; moduleId: string }>();
  const { activeWorkspace } = useWorkspace();
  return (
    <div className="min-w-0 space-y-4">
      <Link href="/dashboard/apps" className="text-sm text-text-secondary hover:text-text-primary">Back to apps</Link>
      {extensionHostEnabled && activeWorkspace && (
        <HostedModuleArea key={activeWorkspace.id} workspaceId={activeWorkspace.id} moduleKey={`${installationId}:${moduleId}`} />
      )}
    </div>
  );
}
