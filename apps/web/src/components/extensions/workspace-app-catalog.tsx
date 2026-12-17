"use client";

import * as Dialog from "@radix-ui/react-dialog";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import Link from "next/link";
import { ArrowLeft, ArrowUpRight, Box, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { centralMarketplaceEnabled, extensionRequest, marketAppHref, moduleHref, useHostedModules } from "./extension-client";

type Scope = "workspaces:read" | "projects:read" | "storage:read" | "storage:write" | "tools:discover" | "tools:invoke" | "tools:execute" | "knowledge:read" | "intelligence:read" | "lattice:read" | "actions:invoke" | "lattice:inspect" | "lattice:write" | "user:read";
type Offer = {
  id: string;
  is_public?: boolean;
  version: {
    id: string; app_id: string; version: string; manifest_digest: string;
    manifest: {
      id: string; name: string; publisher: string; description?: string; permissions: { scopes: Scope[] };
      tools?: {id:string; operation?:{type:string; collections?:string[]; allow?:string[]}|null}[];
      storage?: { quota?: { records: number; bytes: number } };
      knowledgeProviders?: { id: string; title: string; collection: string; retrieval?: object | null }[];
    };
  };
  artifact: { digest: string; revoked_at: string | null } | null;
};
type Installation = {
  id: string; app_id: string; version_id: string; revision: number;
  status: "pending_verification" | "active" | "disabled" | "revoked"; artifact_revoked: boolean;
};
type Action = { type: "install"; offer: Offer } | { type: "update"; installation: Installation; offer: Offer } |
  { type: "uninstall"; name: string; installation: Installation } | { type: "withdraw"; offer: Offer };

const scopeNames: Record<Scope, string> = {
  "user:read": "Read your user ID and display name",
  "workspaces:read": "Read workspace details",
  "projects:read": "Show app views in projects you can access",
  "storage:read": "Read this app’s workspace storage",
  "storage:write": "Write to this app’s workspace storage",
  "tools:discover": "List this app’s tools in the workspace catalog",
  "tools:invoke": "Run this app’s declared tools",
  "knowledge:read": "Search this app’s declared knowledge collections",
  "lattice:inspect": "Inspect accessible workspace graph titles and relationships",
  "lattice:write": "Edit references owned by this app",
  "tools:execute": "Run reviewed app tools outside the browser. Authorized agents can read and change approved app records.",
  "actions:invoke": "Allow approved server actions to access declared records even when the app is closed",
  "lattice:read": "Show declared record titles and references in VOID Lattice",
  "intelligence:read": "Use eligible records from this app in VOID Intelligence answers",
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

export function WorkspaceAppCatalog({ workspaceId, view, canManage, appKey }: {
  workspaceId: string;
  view: "market" | "details" | "library";
  canManage: boolean;
  appKey?: string;
}) {
  const path = `/app-registry/workspaces/${workspaceId}`;
  const key = ["app-catalog", workspaceId];
  const client = useQueryClient();
  const [action, setAction] = useState<Action | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const modules = useHostedModules(canManage ? workspaceId : undefined);
  const catalog = useQuery({
    queryKey: [...key, canManage],
    queryFn: async () => {
      const [offers, installations, publications] = await Promise.all([
        listAll<Offer>(`${path}/${canManage ? "offers" : "market"}`),
        canManage ? listAll<Installation>(`${path}/installations`) : Promise.resolve([]),
        centralMarketplaceEnabled ? listAll<Offer>(`${path}/publications`) : Promise.resolve([]),
      ]);
      return { offers: [...new Map([...offers, ...publications].map((offer) => [offer.version.id, offer])).values()], installations };
    },
    retry: false,
  });
  const installations = new Map(
    (catalog.data?.installations ?? []).filter((item) => item.status !== "revoked").map((item) => [item.app_id, item]),
  );
  const apps = new Map<string, Offer>();
  for (const offer of catalog.data?.offers ?? []) {
    if (!offer.artifact || offer.artifact.revoked_at) continue;
    const previous = apps.get(offer.version.app_id);
    if (!previous || newer(offer, previous)) apps.set(offer.version.app_id, offer);
  }
  // Retain management controls when a publisher revokes the currently installed artifact.
  for (const offer of catalog.data?.offers ?? []) {
    if (!apps.has(offer.version.app_id) && installations.get(offer.version.app_id)?.version_id === offer.version.id) {
      apps.set(offer.version.app_id, offer);
    }
  }
  const terms = search.toLocaleLowerCase().trim().split(/\s+/).filter(Boolean);
  const entries = [...apps.values()].filter(({ version, artifact, is_public }) => {
    const { manifest } = version;
    if (view === "details") return manifest.id === appKey;
    if (view === "library") return installations.has(version.app_id);
    const keywords = [manifest.name, manifest.id, manifest.publisher, manifest.description].join(" ").toLocaleLowerCase();
    return (!centralMarketplaceEnabled || is_public) && artifact && !artifact.revoked_at &&
      terms.every((term) => keywords.includes(term));
  }).sort((a, b) => a.version.manifest.name.localeCompare(b.version.manifest.name));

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
    if (action?.type === "withdraw") {
      void apply(`${path}/offers/${action.offer.id}/withdraw`, {}, "Release removed from Market.");
    } else if (action && action.type !== "uninstall" && action.offer.artifact) {
      const { version, artifact } = action.offer;
      const release = {
        version_id: version.id, manifest_digest: version.manifest_digest, artifact_digest: artifact.digest,
      };
      const approval = { approved_scopes: version.manifest.permissions.scopes, consent: "approve" };
      if (action.type === "install") {
        void apply(`${path}/installations`, { ...release, ...approval }, `${version.manifest.name} installed.`);
      } else {
        void apply(`${path}/installations/${action.installation.id}/update`, {
          ...release, expected_revision: action.installation.revision, approval,
        }, `${version.manifest.name} updated.`);
      }
    } else if (action?.type === "uninstall") {
      void apply(`${path}/installations/${action.installation.id}/revoke`,
        { expected_revision: action.installation.revision }, `${action.name} uninstalled.`);
    }
  }

  let title = "";
  if (action?.type === "install") title = `Install ${action.offer.version.manifest.name}`;
  if (action?.type === "update") title = `Update ${action.offer.version.manifest.name} to ${action.offer.version.version}`;
  if (action?.type === "uninstall") title = `Uninstall ${action.name}`;
  if (action?.type === "withdraw") title = `Remove ${action.offer.version.manifest.name} ${action.offer.version.version} from Market`;
  const consentOffer = action?.type === "install" || action?.type === "update" ? action.offer : null;
  const knowledge = consentOffer?.version.manifest.knowledgeProviders?.filter((provider) => !!provider.retrieval) ?? [];

  return (
    <section aria-label={view === "library" ? "Installed apps" : "Application catalog"} className="space-y-5">
      {view === "market" && (
        <label className="relative block max-w-lg">
          <Search aria-hidden className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-text-secondary" />
          <Input type="search" value={search} onChange={(event) => setSearch(event.target.value)}
            aria-label="Search apps" placeholder="Search apps or publishers" className="pl-9" />
        </label>
      )}
      {view === "details" && (
        <Link href="/dashboard/market" className="inline-flex items-center gap-2 text-sm text-text-secondary hover:text-text-primary">
          <ArrowLeft aria-hidden className="size-4" /> Back to Market
        </Link>
      )}
      {catalog.isPending && <p role="status" className="text-sm text-text-secondary">Loading catalog…</p>}
      {catalog.isError && <p role="alert" className="text-sm text-semantic-danger">{catalog.error.message}</p>}
      {error && !action && <p role="alert" className="text-sm text-semantic-danger">{error}</p>}
      {status && <p role="status" className="text-sm text-text-secondary">{status}</p>}
      {catalog.isSuccess && entries.length === 0 && (
        <p className="rounded-md border border-border-primary p-5 text-sm text-text-secondary">
          {view === "library" ? "No apps are installed in this workspace." :
            view === "details" ? "This app is unavailable in this workspace." :
            terms.length > 0 ? "No apps match your search." : "No apps are available in this workspace."}
        </p>
      )}
      <ul
        className={
          view === "market" || view === "library"
            ? "grid gap-3 grid-cols-1 sm:grid-cols-2 lg:grid-cols-3"
            : "space-y-3"
        }
      >
        {entries.map((offer) => {
          const { version } = offer;
          const { manifest } = version;
          const installed = installations.get(version.app_id);
          const installedOffer = catalog.data?.offers.find((item) => item.version.id === installed?.version_id);
          const state = installed?.status;
          const canUpdate = !!installed && state === "active" && !!offer.artifact && !offer.artifact.revoked_at &&
            !!installedOffer && newer(offer, installedOffer);
          const label = installed?.artifact_revoked ? "Release revoked" :
            canUpdate ? "Update available" : state === "active" ? "Installed" : state === "disabled" ? "Disabled" : undefined;
          const launchable = modules.data?.filter((module) => module.installation_id === installed?.id) ?? [];
          const href = marketAppHref(manifest.id);
          if (view === "market") return (
            <li key={version.app_id} className="min-w-0">
              <Link href={href} className="group flex h-full min-w-0 flex-col gap-4 rounded-lg border border-border-primary bg-surface-primary p-5 transition-colors hover:border-border-strong hover:bg-surface-secondary focus-visible:outline focus-visible:outline-1 focus-visible:outline-border-strong">
                <div className="flex items-start justify-between gap-3">
                  <AppSymbol name={manifest.name} />
                  <ArrowUpRight aria-hidden className="size-4 text-text-secondary group-hover:text-text-primary" />
                </div>
                <div className="space-y-1">
                  <h2 className="break-words text-base font-semibold text-text-primary">{manifest.name}</h2>
                  <p className="break-words text-xs text-text-secondary">{manifest.publisher}</p>
                </div>
                {manifest.description && <p className="line-clamp-2 break-words text-sm leading-relaxed text-text-secondary">{manifest.description}</p>}
                <p className="mt-auto text-xs font-medium text-text-secondary">{label ?? "View app"}</p>
              </Link>
            </li>
          );
          return (
            <li
              key={version.app_id}
              className={
                view === "library"
                  ? "flex flex-col justify-between gap-4 sm:aspect-square rounded-lg border border-border-primary bg-surface-primary p-5 hover:border-border-strong transition-colors"
                  : "space-y-5 rounded-lg border border-border-primary bg-surface-primary p-5 sm:p-6"
              }
            >
              <div className={view === "library" ? "space-y-3 min-w-0" : "flex min-w-0 flex-wrap items-start gap-4"}>
                <div className={view === "library" ? "flex items-start justify-between gap-2" : ""}>
                  <AppSymbol name={manifest.name} />
                  {view === "library" && label && (
                    <span className="rounded border border-border-primary bg-surface-secondary px-2 py-0.5 text-[10px] font-mono text-text-secondary">
                      {label}
                    </span>
                  )}
                </div>
                <div className="min-w-0 space-y-1">
                  {view === "details" ? <h1 className="break-words text-3xl font-semibold tracking-tight">{manifest.name}</h1> :
                    <h2 className="break-words text-base font-semibold"><Link href={href} className="hover:underline">{manifest.name}</Link></h2>}
                  <p className="break-words text-xs text-text-secondary">{manifest.id} · {installedOffer?.version.version ?? version.version}</p>
                  {view === "library" && manifest.description && (
                    <p className="line-clamp-2 break-words text-xs leading-relaxed text-text-muted pt-1">{manifest.description}</p>
                  )}
                  {view === "details" && <p className="break-words text-xs text-text-secondary">Publisher {manifest.publisher}</p>}
                  {view !== "library" && label && <p className="text-sm font-medium text-text-primary">{label}</p>}
                </div>
              </div>
              <div className={view === "library" ? "flex flex-wrap items-center gap-1.5 pt-3 border-t border-border-subtle mt-auto" : "flex flex-wrap items-center gap-2"}>
                {launchable.map((module) => (
                  <Link key={module.module_id} href={moduleHref(module)}
                    className="inline-flex min-h-8 items-center rounded-md bg-text-primary px-3 text-xs font-medium text-canvas focus-visible:outline focus-visible:outline-offset-2">
                    {launchable.length === 1 ? "Open" : `Open ${module.title}`}
                  </Link>
                ))}
                {canManage && <>
                {(!installed || state === "pending_verification") && offer.artifact && !offer.artifact.revoked_at && (
                  <Button size="sm" disabled={busy} onClick={() => { setError(""); setAction({ type: "install", offer }); }}>Install</Button>
                )}
                {installed && canUpdate && (
                    <Button size="sm" disabled={busy}
                      onClick={() => { setError(""); setAction({ type: "update", offer, installation: installed }); }}>
                      Review update
                    </Button>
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
                {view === "details" && !installed && !offer.is_public && <Button size="sm" variant="ghost" disabled={busy}
                  onClick={() => { setError(""); setAction({ type: "withdraw", offer }); }}>Remove listing</Button>}
                </>}
                {!canManage && <p className="text-sm text-text-secondary">A workspace manager can install this app.</p>}
              </div>
              {view === "details" && (
                <div className="max-w-2xl space-y-3 border-t border-border-primary pt-5">
                  {manifest.description && <><h2 className="text-base font-semibold">About</h2>
                    <p className="break-words text-sm leading-relaxed text-text-secondary">{manifest.description}</p></>}
                  <h2 className="text-base font-semibold">Requested permissions</h2>
                  <p className="text-xs text-text-secondary">Release {version.version}</p>
                  {manifest.permissions.scopes.length === 0 ? <p className="text-sm text-text-secondary">No permissions requested.</p> : (
                    <ul className="space-y-1 text-sm text-text-secondary">
                      {manifest.permissions.scopes.map((scope) => <li key={scope}>{scopeNames[scope]}</li>)}
                    </ul>
                  )}
                </div>
              )}
            </li>
          );
        })}
      </ul>
      <Dialog.Root open={!!action} onOpenChange={(open) => { if (!open && !busy) { setAction(null); setError(""); } }}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60" />
          <Dialog.Content className="fixed left-1/2 top-1/2 z-50 max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] max-w-md -translate-x-1/2 -translate-y-1/2 space-y-4 overflow-y-auto rounded-md border border-border-primary bg-surface-elevated p-5">
            <Dialog.Title className="text-base font-semibold">{title}</Dialog.Title>
            <Dialog.Description className="text-sm text-text-secondary">
              {consentOffer ? "Review the permissions this release requests for the current workspace." :
                action?.type === "withdraw" ? "This release will stop appearing in this workspace’s Market." :
                  "The app and its data will become inaccessible. Installing again starts with fresh storage."}
            </Dialog.Description>
            {consentOffer && (
              <ul aria-label="Required permissions" className="space-y-2">
                {consentOffer.version.manifest.storage?.quota && <li>Installation limit · {consentOffer.version.manifest.storage.quota.records} records / {consentOffer.version.manifest.storage.quota.bytes} bytes</li>}
                {consentOffer.version.manifest.tools?.map(tool => (tool.operation?.type === "action.v1" || tool.operation?.type === "planner.v1") &&
                  <li key={tool.id}>Action {tool.id} · {tool.operation.allow?.join(", ")} on {tool.operation.collections?.join(", ")}</li>)}
                {consentOffer.version.manifest.permissions.scopes.map((scope) => (
                  <li key={scope} className="text-sm text-text-primary">
                    {scopeNames[scope]} <code className="break-words text-xs text-text-secondary">{scope}</code>
                    {scope === "intelligence:read" && knowledge.length > 0 && (
                      <ul aria-label="Eligible knowledge collections" className="mt-1 space-y-1 text-xs text-text-secondary">
                        {knowledge.map((provider) => <li key={provider.id}>{provider.title} · {provider.collection}</li>)}
                      </ul>
                    )}
                  </li>
                ))}
              </ul>
            )}
            {error && action && <p role="alert" className="text-sm text-semantic-danger">{error}</p>}
            <div className="flex flex-wrap justify-end gap-2">
              <Dialog.Close asChild><Button size="sm" variant="secondary" disabled={busy}>Cancel</Button></Dialog.Close>
              <Button size="sm" disabled={busy} variant={consentOffer ? "primary" : "destructive"} onClick={confirm}>
                {action?.type === "install" ? "Approve and install" :
                  action?.type === "update" ? "Approve and update" : action?.type === "withdraw" ? "Remove listing" : "Uninstall app"}
              </Button>
            </div>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </section>
  );
}

function AppSymbol({ name }: { name: string }) {
  const initials = name.match(/[\p{L}\p{N}]+/gu)?.slice(0, 2).map((word) => [...word][0]).join("").toUpperCase();
  return (
    <span aria-hidden className="grid size-12 shrink-0 place-items-center rounded-lg border border-border-primary bg-surface-secondary text-sm font-semibold text-text-primary">
      {initials || <Box className="size-5" />}
    </span>
  );
}
