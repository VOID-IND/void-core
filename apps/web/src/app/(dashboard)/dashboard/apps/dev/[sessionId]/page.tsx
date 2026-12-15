"use client";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { useTabSegment } from "@/components/dashboard/tab-route-view";
import { AppFrame } from "@/components/extensions/app-frame";
import { devSessions, extensionHostEnabled, type DevSession } from "@/components/extensions/extension-client";
import { useWorkspace } from "@/components/providers/workspace-provider";
import { Button } from "@/components/ui/button";
import { ApiClient } from "@/lib/api";

const focus = "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-text-secondary";

const SCOPE_TEXT: Record<string, string> = {
  "workspaces:read": "Read basic workspace details",
  "projects:read": "Run inside projects you can open",
  "storage:read": "Read records this app stores",
  "storage:write": "Create, change and delete records this app stores",
  "tools:discover": "List its tools to VOID Intelligence and MCP clients",
  "tools:invoke": "Let VOID Intelligence and MCP clients run its tools",
  "knowledge:read": "Offer its records as searchable knowledge",
  "intelligence:read": "Contribute records to VOID Intelligence answers",
  "lattice:read": "Show its records in Lattice",
};

function Consent({ session, onApproved }: { session: DevSession; onApproved: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return (
    <section aria-labelledby="dev-consent" className="max-w-xl space-y-4 rounded-[6px] border border-border-primary bg-surface-primary p-5">
      <h2 id="dev-consent" className="text-sm font-semibold text-text-primary">Allow this development build?</h2>
      <p className="text-sm text-text-secondary">
        {session.name} {session.version} has not been reviewed. It runs only for you in this workspace, with no network
        access. It asks to:
      </p>
      <ul className="space-y-1.5 text-sm text-text-primary">
        {session.requested_scopes.map((scope) => (
          <li key={scope} className="flex justify-between gap-4 border-b border-border-subtle pb-1.5">
            <span>{SCOPE_TEXT[scope] ?? scope}</span>
            <code className="font-mono text-xs text-text-muted">{scope}</code>
          </li>
        ))}
      </ul>
      {error && <p role="alert" className="text-sm text-semantic-danger">{error}</p>}
      <Button className={focus} disabled={busy} onClick={async () => {
        setBusy(true);
        setError("");
        try {
          await devSessions.approve(session.id, session.requested_scopes);
          onApproved();
        } catch (reason) {
          setError(reason instanceof Error ? reason.message : "Could not approve.");
        } finally {
          setBusy(false);
        }
      }}>Allow and open</Button>
    </section>
  );
}

export default function DevSessionPage() {
  const routeParams = useParams<{ sessionId: string }>();
  const sessionId = useTabSegment(3, routeParams.sessionId);
  const { activeWorkspace } = useWorkspace();
  const router = useRouter();
  const client = useQueryClient();
  const [moduleId, setModuleId] = useState<string | null>(null);
  const [projectId, setProjectId] = useState<string>("");

  // `void dev --live` uploads a new revision on every save. Polling keeps this simple on serverless hosting.
  const session = useQuery({
    queryKey: ["dev-session", sessionId],
    queryFn: () => devSessions.get(sessionId),
    refetchInterval: 2000,
    retry: false,
    enabled: extensionHostEnabled && Boolean(sessionId),
  });
  const data = session.data;
  const active = data?.modules.find((m) => m.id === moduleId) ?? data?.modules[0];
  const projects = useQuery({
    queryKey: ["dev-session-projects", data?.workspace_id],
    queryFn: async () => (await ApiClient.request<Array<{ id: string; name: string }>>(`/projects?workspace_id=${data!.workspace_id}`)).data ?? [],
    enabled: active?.type === "project.tab" && Boolean(data?.workspace_id),
  });
  const project = active?.type === "project.tab" ? projectId || projects.data?.[0]?.id || "" : "";
  const api = useMemo(
    () => (data && active ? devSessions.app(data.id, active.id, project || undefined) : null),
    [data?.id, active?.id, project], // eslint-disable-line react-hooks/exhaustive-deps
  );

  const wrongWorkspace = data && activeWorkspace && data.workspace_id !== activeWorkspace.id;

  return (
    <div className="flex h-full min-h-0 flex-1 flex-col">
      <div className="flex h-9 shrink-0 items-center justify-between gap-3 border-b border-border-subtle bg-surface-primary px-3">
        <Link href="/dashboard/apps" className="inline-flex items-center gap-1.5 text-xs font-medium text-text-secondary transition-colors hover:text-text-primary">
          <ArrowLeft className="size-3.5" />
          <span>Back to apps</span>
        </Link>
        {data && (
          <div className="flex min-w-0 items-center gap-3 text-xs text-text-secondary">
            <span className="rounded-[4px] border border-semantic-warning/50 px-1.5 py-0.5 font-medium text-semantic-warning">Development build</span>
            <span className="truncate">{data.name} {data.version} · revision {data.revision} · visible only to you</span>
            <Button variant="ghost" size="sm" className={focus} onClick={async () => {
              await devSessions.stop(data.id).catch(() => undefined);
              router.push("/dashboard/apps");
            }}>Stop</Button>
          </div>
        )}
      </div>
      <div className="flex min-h-0 flex-1 flex-col gap-4 p-4">
        {session.isPending && <p role="status" className="text-sm text-text-secondary">Loading live session…</p>}
        {session.isError && (
          <p role="alert" className="text-sm text-text-secondary">
            This live session ended or belongs to another account. Run <code className="font-mono">void dev --live</code> again.
          </p>
        )}
        {wrongWorkspace && (
          <p role="alert" className="text-sm text-semantic-warning">This session runs in another workspace. Switch workspaces to open it.</p>
        )}
        {data && !wrongWorkspace && data.revision === 0 && (
          <p role="status" className="text-sm text-text-secondary">Waiting for the first build from <code className="font-mono">void dev --live</code>…</p>
        )}
        {data && !wrongWorkspace && data.revision > 0 && data.needs_consent && (
          <Consent session={data} onApproved={() => void client.invalidateQueries({ queryKey: ["dev-session", sessionId] })} />
        )}
        {data && !wrongWorkspace && data.revision > 0 && !data.needs_consent && active && api && data.artifact_digest && (
          <>
            <div role="group" aria-label="Module" className="flex flex-wrap items-center gap-2 border-b border-border-primary pb-2">
              {data.modules.map((m) => (
                <Button key={m.id} className={focus} size="sm" variant={m.id === active.id ? "secondary" : "ghost"}
                  aria-pressed={m.id === active.id} onClick={() => setModuleId(m.id)}>
                  {m.title}<span className="ml-1.5 text-text-muted">{m.type === "project.tab" ? "project tab" : "page"}</span>
                </Button>
              ))}
              {active.type === "project.tab" && (
                <select aria-label="Project" value={project} onChange={(e) => setProjectId(e.target.value)}
                  className={`ml-auto rounded-[6px] border border-border-primary bg-canvas px-2 py-1 text-sm text-text-primary ${focus}`}>
                  {(projects.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                </select>
              )}
            </div>
            {data.elements.length === 0 && (
              <p className="text-xs text-text-muted">
                No element mappings. Add <code className="font-mono">elements</code> to the manifest so records appear in Lattice once installed.
              </p>
            )}
            {active.type === "project.tab" && !project ? (
              <p className="text-sm text-text-secondary">Create a project to preview this tab.</p>
            ) : (
              <AppFrame
                key={`${data.revision}:${active.id}:${project}`}
                title={`${data.name} (development)`}
                expectedDigest={data.artifact_digest}
                loadPackage={api.loadPackage}
                storage={api.storage}
                context={{
                  app: { id: data.app_id, version: data.version },
                  module: { id: active.id, type: active.type },
                  workspaceId: data.workspace_id, projectId: project || null,
                  canWrite: data.approved_scopes.includes("storage:write"), dev: true,
                }}
              />
            )}
          </>
        )}
      </div>
    </div>
  );
}
