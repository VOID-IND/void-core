"use client";

import { FormEvent, useRef, useEffect, useMemo, useState } from "react";
import { LayoutPanelTop, Plus, Trash2, X } from "lucide-react";
import {
  BoardNote, HostedModule, RecordItem,
} from "@void-platform/vdk";
import { Button } from "@/components/ui/button";
import { useRouter, useSearchParams } from "next/navigation";
import { useTabQueryParam } from "@/components/dashboard/tab-route-view";
import { BridgeError, type AppContext, type HostHandlers } from "./app-bridge";
import { destination, exportFile } from "./host-actions";
import { VoidApiError } from "@void-platform/vdk";
import { AppFrame, bridgeError } from "./app-frame";
import { host, installedApp, useHostedModules } from "./extension-client";
import { useQueryClient } from "@tanstack/react-query";
import { RecordLinks } from "./lattice-links";
import { SandboxPanel } from "./sandbox-panel";
import { WhiteboardModule } from "./whiteboard-module";

type NoteRecord = RecordItem<BoardNote>;
type Draft = { id?: string; note: BoardNote };

const focus = "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-text-secondary";
const field = `w-full rounded-[6px] border border-border-primary bg-canvas px-3 py-2 text-sm text-text-primary ${focus}`;

function message(error: unknown) {
  return error instanceof Error ? error.message : "Could not load the app.";
}

function NoteBoard({
  module, workspaceId, projectId,
}: {
  module: HostedModule;
  workspaceId: string;
  projectId?: string;
}) {
  const board = useMemo(
    () => host.board(workspaceId, module.installation_id, module.module_id, projectId),
    [workspaceId, module.installation_id, module.module_id, projectId],
  );
  const [linked, setLinked] = useState("");
  const [items, setItems] = useState<NoteRecord[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [deleting, setDeleting] = useState<NoteRecord | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let current = true;
    const id = new URLSearchParams(window.location.search).get("record");
    setLinked("");
    Promise.all([board.list(), id ? board.get(id).catch(() => null) : null]).then(([page, record]) => {
      if (!current) return;
      if (id && !record) setError("Linked note unavailable.");
      if (record) {
        setLinked(record.id);
      }
      setItems(record ? [record, ...page.items.filter(item => item.id !== record.id)] : page.items);
      setCursor(page.next_cursor);
      setLoaded(true);
    }).catch((err: unknown) => {
      if (current) setError(message(err));
    });
    return () => { current = false; };
  }, [board]);

  useEffect(() => {
    if (linked) document.getElementById("note-" + linked)?.focus();
  }, [linked]);

  async function loadMore() {
    if (!cursor || busy) return;
    setBusy(true);
    setError("");
    try {
      const page = await board.list({ after: cursor });
      setItems((previous) => {
        const ids = new Set(previous.map((item) => item.id));
        return [...previous, ...page.items.filter((item) => !ids.has(item.id))];
      });
      setCursor(page.next_cursor);
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!draft || !draft.note.title.trim()) return;
    setBusy(true);
    setError("");
    try {
      const saved = draft.id
        ? await board.replace(draft.id, draft.note)
        : await board.create(draft.note);
      setItems((previous) => draft.id
        ? previous.map((item) => item.id === saved.id ? saved : item)
        : [...previous, saved]);
      setDraft(null);
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!deleting) return;
    setBusy(true);
    setError("");
    try {
      await board.remove(deleting.id);
      setItems((previous) => previous.filter((item) => item.id !== deleting.id));
      if (draft?.id === deleting.id) setDraft(null);
      setDeleting(null);
    } catch (err) {
      setError(message(err));
      setDeleting(null);
    } finally {
      setBusy(false);
    }
  }

  const unassigned = items.filter((item) => !module.lanes.some((lane) => lane.id === item.data.lane));
  const lanes = [
    ...module.lanes.map((lane) => ({
      ...lane, notes: items.filter((item) => item.data.lane === lane.id),
    })),
    ...(unassigned.length ? [{ id: "other-notes", title: "Unassigned", notes: unassigned }] : []),
  ];
  const columns = lanes.length === 1 ? "" : lanes.length === 2
    ? "sm:grid-cols-2"
    : lanes.length === 3 ? "sm:grid-cols-2 lg:grid-cols-3" : "sm:grid-cols-2 xl:grid-cols-4";

  return (
    <section aria-label={module.title} className="min-w-0 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <LayoutPanelTop aria-hidden className="h-5 w-5 text-text-secondary" />
          <h2 className="text-lg font-semibold tracking-tight text-text-primary">{module.title}</h2>
        </div>
        {module.can_write && loaded && (
          <Button className={focus} size="sm" disabled={busy || !!draft} onClick={() => {
            setError("");
            setDraft({ note: { title: "", body: "", lane: module.lanes[0].id } });
          }}>
            <Plus aria-hidden className="mr-1 h-4 w-4" /> New note
          </Button>
        )}
      </div>
      {error && <p role="alert" className="text-sm text-semantic-danger">{error}</p>}
      {!loaded && !error && <p role="status" className="text-sm text-text-secondary">Loading notes…</p>}
      {draft && (
        <form onSubmit={save} aria-label={draft.id ? "Edit note" : "New note"} className="space-y-3 border border-border-primary bg-surface-primary p-4">
          <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_10rem]">
            <label className="space-y-1.5 text-sm font-medium text-text-secondary">
              <span>Title</span>
              <input className={field} required maxLength={100} autoFocus value={draft.note.title}
                onChange={(event) => setDraft({ ...draft, note: { ...draft.note, title: event.target.value } })} />
            </label>
            <label className="space-y-1.5 text-sm font-medium text-text-secondary">
              <span>Lane</span>
              <select className={field} value={draft.note.lane}
                onChange={(event) => setDraft({ ...draft, note: { ...draft.note, lane: event.target.value } })}>
                {module.lanes.map((lane) => <option key={lane.id} value={lane.id}>{lane.title}</option>)}
              </select>
            </label>
          </div>
          <label className="block space-y-1.5 text-sm font-medium text-text-secondary">
            <span>Note</span>
            <textarea className={field} maxLength={1000} rows={3} value={draft.note.body}
              onChange={(event) => setDraft({ ...draft, note: { ...draft.note, body: event.target.value } })} />
          </label>
          <div className="flex justify-end gap-2">
            <Button className={focus} size="sm" variant="ghost" type="button" disabled={busy} onClick={() => setDraft(null)}>Cancel</Button>
            <Button className={focus} size="sm" type="submit" disabled={busy || !draft.note.title.trim()}>Save note</Button>
          </div>
        </form>
      )}
      {loaded && (
        <div className={`grid min-w-0 gap-px overflow-hidden border border-border-primary bg-border-primary ${columns}`}>
          {lanes.map((lane) => (
            <section key={lane.id} aria-label={lane.title} className="min-w-0 bg-surface-primary">
              <div className="flex items-center justify-between gap-2 border-b border-border-subtle px-4 py-3">
                <h3 className="text-sm font-medium text-text-primary">{lane.title}</h3>
                <span aria-label={`${lane.notes.length} loaded notes`} className="text-xs tabular-nums text-text-secondary">
                  {lane.notes.length}
                </span>
              </div>
              <div className="min-h-24 space-y-2 p-3">
                {lane.notes.length === 0 && <p className="px-1 py-2 text-sm text-text-secondary">No notes</p>}
                {lane.notes.map((item) => (
                  <article key={item.id} id={"note-"+item.id} tabIndex={-1} aria-label={item.data.title} className="min-w-0 focus:outline focus:outline-2 border border-border-primary bg-surface-secondary p-3">
                    <div className="flex items-start justify-between gap-2">
                      {module.can_write ? (
                        <button type="button" className={`min-w-0 break-words text-left text-sm font-medium text-text-primary ${focus}`}
                          disabled={busy || !!draft} onClick={() => setDraft({ id: item.id, note: {
                            ...item.data, lane: module.lanes.some((option) => option.id === item.data.lane)
                              ? item.data.lane : module.lanes[0].id,
                          } })}>
                          {item.data.title}
                        </button>
                      ) : <h4 className="min-w-0 break-words text-sm font-medium text-text-primary">{item.data.title}</h4>}
                      {module.can_write && (
                        <button type="button" aria-label={`Delete note ${item.data.title}`} disabled={busy || !!draft}
                          className={`shrink-0 p-1 text-text-secondary hover:text-text-primary ${focus}`}
                          onClick={() => setDeleting(item)}>
                          <Trash2 aria-hidden className="h-4 w-4" />
                        </button>
                      )}
                    </div>
                    {module.lattice_enabled && (linked === item.id
                      ? <RecordLinks workspace={workspaceId} id={item.id} />
                      : <button className="text-xs underline" onClick={() => setLinked(item.id)}>Lattice links</button>)}
                    {item.data.body && <p className="mt-1 whitespace-pre-wrap break-words text-sm text-text-secondary">{item.data.body}</p>}
                  </article>
                ))}
              </div>
            </section>
          ))}
        </div>
      )}
      {cursor && <Button className={focus} variant="secondary" size="sm" disabled={busy} onClick={loadMore}>Load more notes</Button>}
      {deleting && (
        <div role="group" aria-label="Confirm note deletion" className="flex flex-wrap items-center justify-between gap-3 border border-border-primary bg-surface-primary p-3">
          <p className="min-w-0 break-words text-sm text-text-secondary">Delete “{deleting.data.title}”?</p>
          <div className="flex gap-2">
            <Button className={focus} size="sm" variant="ghost" autoFocus disabled={busy} onClick={() => setDeleting(null)}>Cancel</Button>
            <Button className={focus} size="sm" variant="destructive" disabled={busy} onClick={remove}>Delete note</Button>
          </div>
        </div>
      )}
    </section>
  );
}

function InstalledApp({ module, workspaceId, projectId }: { module: HostedModule; workspaceId: string; projectId?: string }) {
  const client = useQueryClient();
  const api = useMemo(() => installedApp(workspaceId, module, projectId), [workspaceId, module, projectId]);
  const router = useRouter();
  const params = useSearchParams();
  const record = useTabQueryParam("record", params.get("record"));
  const element = useTabQueryParam("element", params.get("element"));
  const [extra, setExtra] = useState<Partial<AppContext> | null>();
  const pending = useRef<((approved:boolean)=>void) | null>(null);
  const [prompt, setPrompt] = useState("");
  useEffect(() => {
    let live = true;
    setExtra(undefined);
    Promise.all([
      api.command<Pick<AppContext,"user"|"capabilitiesVersion">>("preferences",{op:"context"}),
      record ? api.command<AppContext["params"]>("graph",{op:"open",id:record,element}) : undefined,
    ]).then(([ctx,params]) => {
      if (live) setExtra({...ctx,params});
    }).catch(() => { if (live) setExtra(null); });
    return () => { live = false; pending.current?.(false); };
  }, [api,record,element]);
  if (!module.artifact_digest || !module.app_id) return null;
  if (!extra) return extra === null ? <p role="alert">App or linked element unavailable.</p> : <p role="status">Opening app…</p>;
  function ask(text:string) {
    if (pending.current || document.hidden) throw new BridgeError("unavailable","Interaction unavailable.");
    setPrompt(text);
    return new Promise<boolean>((resolve) => {
      const timer = setTimeout(() => pending.current?.(false), 12000);
      pending.current = (ok) => {
        clearTimeout(timer);
        pending.current = null;
        setPrompt("");
        resolve(ok);
      };
    });
  }
  const operations: HostHandlers = {
    "storage.command": (body) => api.command("commands", body).catch(e => {
      if (e instanceof VoidApiError && e.status === 409) throw new BridgeError("conflict",e.message);
      throw bridgeError(e);
    }),
    "host.preferences": (body) => api.command("preferences",body).catch(e => { throw bridgeError(e); }),
    "host.graph": async (body) => {
      if (body.op === "navigate" && !await ask("Open a linked workspace item?")) return {opened:false};
      const node = await api.command<Parameters<typeof destination>[0]>("graph",body).catch(e => { throw bridgeError(e); });
      if (body.op !== "navigate") return node;
      router.push(destination(node));
      return {opened:true};
    },
    "host.confirm": async ({message}) => {
      if (typeof message !== "string" || !message.trim() || message.length > 180) throw new BridgeError("bad_request","Invalid message.");
      await api.check();
      return ask(message);
    },
    "host.download": async ({name,bytes}) => {
      const file = exportFile(name,bytes);
      if (!await ask(`Save ${file.name} (${file.blob.size} bytes)?`)) return false;
      await api.check();
      const anchor = document.createElement("a");
      anchor.download = file.name;
      anchor.href = URL.createObjectURL(file.blob);
      anchor.click();
      setTimeout(() => URL.revokeObjectURL(anchor.href),30000);
      return true;
    },
  };
  return <>
    {prompt && <div role="group" aria-label="App request" className="flex flex-wrap items-center gap-3 rounded-xl border p-3">
      <span className="break-all">{module.app_id} asks <bdi>{prompt}</bdi></span>
      <Button onClick={() => pending.current?.(false)}>Cancel</Button>
      <Button onClick={() => pending.current?.(true)}>Allow</Button>
    </div>}
    <AppFrame
      operations={operations}
      title={module.title}
      expectedDigest={module.artifact_digest}
      loadPackage={api.loadPackage}
      check={api.check}
      storage={api.storage}
      onUnavailable={() => void client.invalidateQueries({ queryKey: ["hosted-modules", workspaceId] })}
      context={{
        ...extra,
        app: { id: module.app_id, version: module.app_version ?? "" },
        module: { id: module.module_id, type: projectId ? "project.tab" : "workspace.page" },
        workspaceId, projectId: projectId ?? null, canWrite: module.can_write, dev: false,
      }}
    />
  </>;
}

export function HostedModuleArea({ workspaceId, projectId, moduleKey }: {
  workspaceId: string;
  projectId?: string;
  moduleKey?: string;
}) {
  const query = useHostedModules(workspaceId, projectId);
  const selectedLink = useTabQueryParam("app",useSearchParams().get("app"));
  const [selected, setSelected] = useState<string | null>(null);
  useEffect(() => {
    if (projectId) setSelected(selectedLink);
  }, [projectId,selectedLink]);
  const keyOf = (module: HostedModule) => `${module.installation_id}:${module.module_id}`;
  if (query.isPending) return projectId ? null : <p role="status" className="text-sm text-text-secondary">Loading apps…</p>;
  if (query.isError) return <p role="alert" className="text-sm text-semantic-danger">{message(query.error)}</p>;
  const modules = query.data;
  const selection = moduleKey ?? selected;
  const active = selection ? modules.find((module) => keyOf(module) === selection) : !projectId ? modules[0] : undefined;
  if (moduleKey && !active) return <p className="text-sm text-text-secondary">This app is unavailable in this workspace.</p>;
  if (!modules.length) return projectId ? null : <p className="text-sm text-text-secondary">No workspace apps are installed.</p>;
  return (
    <section
      id={projectId ? "project-apps" : undefined}
      aria-label={projectId ? "Project apps" : "Workspace apps"}
      className={
        (active?.type === "whiteboard" || active?.type === "app") && moduleKey
          ? "flex min-h-0 flex-1 flex-col"
          : "min-w-0 space-y-4"
      }
    >
      {(!moduleKey && (projectId || modules.length > 1)) && (
        <div role="group" aria-label="App views" className="flex flex-wrap items-center gap-2 border-b border-border-primary pb-2">
          {modules.map((module) => (
            <Button key={keyOf(module)} className={focus} variant={module === active ? "secondary" : "ghost"} size="sm"
              aria-pressed={module === active} onClick={() => setSelected(keyOf(module))}>
              {module.title}
            </Button>
          ))}
          {projectId && active && (
            <Button className={focus} variant="ghost" size="sm" aria-label="Close app view" onClick={() => setSelected(null)}>
              <X aria-hidden className="h-4 w-4" />
            </Button>
          )}
        </div>
      )}
      {active?.type === "sandbox-worker" && (
        <SandboxPanel key={`${workspaceId}:${keyOf(active)}:${active.installation_revision}`}
          module={active} workspaceId={workspaceId} />
      )}
      {active?.type === "whiteboard" && (
        <WhiteboardModule key={`${workspaceId}:${projectId}:${keyOf(active)}:${active.installation_revision}`} module={active}
          workspaceId={workspaceId} projectId={projectId} />
      )}
      {active?.type === "app" && (
        <InstalledApp key={`${workspaceId}:${projectId}:${keyOf(active)}:${active.installation_revision}`} module={active}
          workspaceId={workspaceId} projectId={projectId} />
      )}
      {active?.type === "note-board" && (
        <NoteBoard key={`${workspaceId}:${projectId}:${keyOf(active)}:${active.installation_revision}`} module={active}
          workspaceId={workspaceId} projectId={projectId} />
      )}
    </section>
  );
}
