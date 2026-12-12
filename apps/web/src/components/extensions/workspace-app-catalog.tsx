"use client";

import * as Dialog from "@radix-ui/react-dialog";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { extensionRequest } from "./extension-client";

type Scope = "workspaces:read" | "projects:read" | "storage:read" | "storage:write" | "tools:discover" | "tools:invoke" | "knowledge:read";
type Offer = {
  id: string;
  version: {
    id: string; app_id: string; version: string; manifest_digest: string;
    manifest: { id: string; name: string; publisher: string; description?: string; permissions: { scopes: Scope[] } };
  };
  artifact: { digest: string; revoked_at: string | null } | null;
};
type Installation = {
  id: string; app_id: string; version_id: string; revision: number;
  status: "pending_verification" | "active" | "disabled" | "revoked"; artifact_revoked: boolean;
};
type Action = { type: "install"; offer: Offer } | { type: "uninstall"; name: string; installation: Installation };

const scopeNames: Record<Scope, string> = {
  "workspaces:read": "Read workspace details",
  "projects:read": "Show app views in projects you can access",
  "storage:read": "Read this app’s workspace storage",
  "storage:write": "Write to this app’s workspace storage",
  "tools:discover": "List this app’s tools in the workspace catalog",
  "tools:invoke": "Run this app’s declared read-only tools",
  "knowledge:read": "Search this app’s declared knowledge collections",
};

async function listAll<T extends { id: string }>(path: string) {
  const items: T[] = [];
  let before: string | undefined;
  do {
    const page: T[] = await extensionRequest(`${path}?limit=100${before ? `&before=${before}` : ""}`);
    items.push(...page);
    before = page.length === 100 ? page.at(-1)?.id : undefined;
  } while (before);
  return items;
}

function newer(first: Offer, second: Offer) {
  const a = first.version.version.split(".").map(Number);
  const b = second.version.version.split(".").map(Number);
  return (a[0] - b[0] || a[1] - b[1] || a[2] - b[2]) > 0;
}

export function WorkspaceAppCatalog({ workspaceId }: { workspaceId: string }) {
  const path = `/app-registry/workspaces/${workspaceId}`;
  const key = ["app-catalog", workspaceId];
  const client = useQueryClient();
  const [action, setAction] = useState<Action | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const catalog = useQuery({
    queryKey: key,
    queryFn: async () => {
      const [offers, installations] = await Promise.all([
        listAll<Offer>(`${path}/offers`), listAll<Installation>(`${path}/installations`),
      ]);
      return { offers, installations };
    },
    retry: false,
  });
  const apps = new Map<string, Offer>();
  for (const offer of catalog.data?.offers ?? []) {
    if (!offer.artifact || offer.artifact.revoked_at) continue;
    const previous = apps.get(offer.version.app_id);
    if (!previous || newer(offer, previous)) apps.set(offer.version.app_id, offer);
  }
  // Retain management controls when a publisher revokes the currently installed artifact.
  for (const offer of catalog.data?.offers ?? []) {
    if (!apps.has(offer.version.app_id) &&
        catalog.data?.installations.some((item) => item.version_id === offer.version.id)) {
      apps.set(offer.version.app_id, offer);
    }
  }

  async function apply(route: string, data: object, success: string) {
    setBusy(true);
    setError("");
    setStatus("");
    try {
      await extensionRequest(route, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
      });
      setAction(null);
      setStatus(success);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not change the installation.");
    } finally {
      await Promise.all([
        client.invalidateQueries({ queryKey: key }),
        client.invalidateQueries({ queryKey: ["hosted-modules", workspaceId] }),
        client.invalidateQueries({ queryKey: ["extension-whiteboards", workspaceId] }),
      ]);
      setBusy(false);
    }
  }

  function confirm() {
    if (action?.type === "install" && action.offer.artifact) {
      const { version, artifact } = action.offer;
      void apply(`${path}/installations`, {
        version_id: version.id, manifest_digest: version.manifest_digest, artifact_digest: artifact.digest,
        approved_scopes: version.manifest.permissions.scopes, consent: "approve",
      }, `${version.manifest.name} installed.`);
    } else if (action?.type === "uninstall") {
      void apply(`${path}/installations/${action.installation.id}/revoke`,
        { expected_revision: action.installation.revision }, `${action.name} uninstalled.`);
    }
  }

  let title = "";
  if (action?.type === "install") title = `Install ${action.offer.version.manifest.name}`;
  if (action?.type === "uninstall") title = `Uninstall ${action.name}`;

  return (
    <section aria-label="Application catalog" className="space-y-4">
      <h2 className="text-base font-semibold text-text-primary">Catalog</h2>
      {catalog.isPending && <p role="status" className="text-sm text-text-secondary">Loading catalog…</p>}
      {catalog.isError && <p role="alert" className="text-sm text-semantic-danger">{catalog.error.message}</p>}
      {error && !action && <p role="alert" className="text-sm text-semantic-danger">{error}</p>}
      {status && <p role="status" className="text-sm text-text-secondary">{status}</p>}
      {catalog.isSuccess && apps.size === 0 && <p className="text-sm text-text-secondary">No app releases have been offered to this workspace.</p>}
      <ul className="divide-y divide-border-primary">
        {[...apps.values()].map((offer) => {
          const { version } = offer;
          const { manifest } = version;
          const installed = catalog.data?.installations.find((item) => item.app_id === version.app_id);
          const state = installed?.status;
          const label = state === "revoked" ? "Uninstalled" : installed?.artifact_revoked ? "Release revoked" :
            state === "active" ? "Installed" : state === "disabled" ? "Disabled" : undefined;
          return (
            <li key={version.app_id} className="flex flex-wrap items-start justify-between gap-3 py-4">
              <div className="min-w-0 space-y-1">
                <h3 className="text-sm font-semibold text-text-primary">{manifest.name}</h3>
                <p className="break-words text-xs text-text-secondary">{manifest.id} · {version.version}</p>
                {manifest.description && <p className="break-words text-sm text-text-secondary">{manifest.description}</p>}
                {label && <p className="text-sm font-medium text-text-primary">{label}</p>}
              </div>
              <div className="flex flex-wrap gap-2">
                {(!installed || state === "pending_verification") && offer.artifact && !offer.artifact.revoked_at && (
                  <Button size="sm" disabled={busy} onClick={() => { setError(""); setAction({ type: "install", offer }); }}>Install</Button>
                )}
                {installed && (state === "active" || state === "disabled") && !installed.artifact_revoked && (
                  <Button size="sm" variant="secondary" disabled={busy} onClick={() => {
                    const enabled = state === "disabled";
                    void apply(`${path}/installations/${installed.id}/availability`,
                      { expected_revision: installed.revision, enabled }, `${manifest.name} ${enabled ? "enabled" : "disabled"}.`);
                  }}>{state === "disabled" ? "Enable" : "Disable"}</Button>
                )}
                {installed && state !== "revoked" && <Button size="sm" variant="ghost" disabled={busy}
                  onClick={() => { setError(""); setAction({ type: "uninstall", name: manifest.name, installation: installed }); }}>Uninstall</Button>}
              </div>
            </li>
          );
        })}
      </ul>
      <Dialog.Root open={!!action} onOpenChange={(open) => { if (!open && !busy) { setAction(null); setError(""); } }}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60" />
          <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 space-y-4 rounded-md border border-border-primary bg-surface-elevated p-5">
            <Dialog.Title className="text-base font-semibold">{title}</Dialog.Title>
            <Dialog.Description className="text-sm text-text-secondary">
              {action?.type === "install" ? "Review the permissions this app requests for the current workspace." :
                "This removes the app from this workspace and revokes access to its retained data. Uninstallation is permanent for this installation."}
            </Dialog.Description>
            {action?.type === "install" && (
              <ul aria-label="Required permissions" className="space-y-2">
                {action.offer.version.manifest.permissions.scopes.map((scope) => (
                  <li key={scope} className="text-sm text-text-primary">
                    {scopeNames[scope]} <code className="break-words text-xs text-text-secondary">{scope}</code>
                  </li>
                ))}
              </ul>
            )}
            {error && action && <p role="alert" className="text-sm text-semantic-danger">{error}</p>}
            <div className="flex flex-wrap justify-end gap-2">
              <Dialog.Close asChild><Button size="sm" variant="secondary" disabled={busy}>Cancel</Button></Dialog.Close>
              <Button size="sm" disabled={busy} variant={action?.type === "uninstall" ? "destructive" : "primary"} onClick={confirm}>
                {action?.type === "install" ? "Approve and install" : "Uninstall app"}
              </Button>
            </div>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </section>
  );
}
