"use client";

import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { useParams } from "next/navigation";
import { useTabSegment } from "@/components/dashboard/tab-route-view";
import { extensionHostEnabled } from "@/components/extensions/extension-client";
import { HostedModuleArea } from "@/components/extensions/hosted-module-area";
import { useWorkspace } from "@/components/providers/workspace-provider";

export default function WorkspaceModulePage() {
  const routeParams = useParams<{ installationId: string; moduleId: string }>();
  const installationId = useTabSegment(2, routeParams.installationId);
  const moduleId = useTabSegment(3, routeParams.moduleId);
  const { activeWorkspace } = useWorkspace();
  return (
    <div className="flex h-full min-h-0 flex-1 flex-col">
      <div className="flex h-9 shrink-0 items-center justify-between border-b border-border-subtle bg-surface-primary px-3">
        <Link
          href="/dashboard/apps"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-text-secondary hover:text-text-primary transition-colors"
        >
          <ArrowLeft className="size-3.5" />
          <span>Back to apps</span>
        </Link>
      </div>
      <div className="flex min-h-0 flex-1 flex-col">
        {extensionHostEnabled && activeWorkspace && (
          <HostedModuleArea key={activeWorkspace.id} workspaceId={activeWorkspace.id} moduleKey={`${installationId}:${moduleId}`} />
        )}
      </div>
    </div>
  );
}
