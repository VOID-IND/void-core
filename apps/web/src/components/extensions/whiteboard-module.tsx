"use client";

import { PointerEvent, useId, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import * as Dialog from "@radix-ui/react-dialog";
import { ArrowUpRight, Circle, Minus, Square, Type } from "lucide-react";
import { HostedModule, RecordItem, Whiteboard, WhiteboardElement } from "@void-platform/vdk";
import { Button } from "@/components/ui/button";
import { host } from "./extension-client";

const width = 1000;
const height = 600;
const maxElements = 40;
const tools = [
  { kind: "rectangle", label: "Rectangle", icon: Square },
  { kind: "ellipse", label: "Ellipse", icon: Circle },
  { kind: "text", label: "Text", icon: Type },
  { kind: "line", label: "Line", icon: Minus },
  { kind: "arrow", label: "Arrow", icon: ArrowUpRight },
] as const;
const field = "w-full rounded-md border border-border-primary bg-canvas px-3 py-2 text-sm text-text-primary focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-text-secondary";

type Point = { x: number; y: number };
type Draft = { id?: string; data: Whiteboard };

function pointOnBoard(event: PointerEvent<SVGSVGElement>): Point | null {
  const matrix = event.currentTarget.getScreenCTM();
  if (!matrix) return null;
  const { x, y } = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse());
  return { x: Math.round(Math.max(0, Math.min(width, x))), y: Math.round(Math.max(0, Math.min(height, y))) };
}

function shape(start: Point, end: Point, kind: WhiteboardElement["kind"], text: string): WhiteboardElement {
  const click = Math.hypot(end.x - start.x, end.y - start.y) < 5;
  return {
    kind, x: start.x, y: start.y,
    x2: click ? Math.min(width, start.x + 100) : end.x,
    y2: click && kind !== "line" && kind !== "arrow" ? Math.min(height, start.y + 64) : end.y,
    text: kind === "text" ? text : "",
  };
}

function Drawing({ element }: { element: WhiteboardElement }) {
  const { x, y, x2, y2, kind, text } = element;
  const w = Math.abs(x2 - x);
  const h = Math.abs(y2 - y);
  const stroke = { stroke: "currentColor", strokeWidth: 2, fill: "none" };
  if (kind === "rectangle") return <rect {...stroke} x={Math.min(x, x2)} y={Math.min(y, y2)} width={w} height={h} />;
  if (kind === "ellipse") return <ellipse {...stroke} cx={(x + x2) / 2} cy={(y + y2) / 2} rx={w / 2} ry={h / 2} />;
  if (kind === "text") return <text x={x} y={y} dominantBaseline="hanging" fontSize="21" fill="currentColor">{text}</text>;
  const angle = Math.atan2(y2 - y, x2 - x);
  const wing = (offset: number) => `${x2 - 15 * Math.cos(angle + offset)},${y2 - 15 * Math.sin(angle + offset)}`;
  return (
    <>
      <line {...stroke} x1={x} y1={y} x2={x2} y2={y2} />
      {kind === "arrow" && <polyline {...stroke} points={`${wing(-0.46)} ${x2},${y2} ${wing(0.46)}`} />}
    </>
  );
}

export function WhiteboardModule({ module, workspaceId, projectId }: {
  module: HostedModule;
  workspaceId: string;
  projectId?: string;
}) {
  const boards = useMemo(() => host.whiteboards(workspaceId, module.installation_id, module.module_id, projectId),
    [workspaceId, module.installation_id, module.module_id, projectId]);
  const queryClient = useQueryClient();
  const gridId = useId();
  const key = ["extension-whiteboards", workspaceId, module.installation_id, module.module_id, projectId];
  const list = useQuery({
    queryKey: key,
    queryFn: async () => {
      const items: RecordItem<Whiteboard>[] = [];
      let cursor: string | undefined;
      do {
        const page = await boards.list({ after: cursor, limit: 100 });
        items.push(...page.items);
        cursor = page.next_cursor ?? undefined;
      } while (cursor);
      return items;
    },
    retry: false,
  });

  const [draft, setDraft] = useState<Draft | null>(null);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [closing, setClosing] = useState(false);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [tool, setTool] = useState<WhiteboardElement["kind"]>("rectangle");
  const [text, setText] = useState("");
  const [preview, setPreview] = useState<WhiteboardElement | null>(null);
  const pointer = useRef<{ id: number; start: Point } | null>(null);
  const drawingEnabled = !!draft && module.can_write && !busy && draft.data.elements.length < maxElements &&
    (tool !== "text" || Boolean(text.trim()));

  function edit(data: Whiteboard) {
    if (!draft) return;
    setDraft({ ...draft, data });
    setDirty(true);
    setStatus("");
  }

  function append(element: WhiteboardElement) {
    if (!draft || !drawingEnabled) return;
    edit({ ...draft.data, elements: [...draft.data.elements, element] });
  }

  function close() {
    setDraft(null);
    setDirty(false);
    setClosing(false);
    setError("");
    setStatus("");
  }

  async function open(item: RecordItem<Whiteboard>) {
    setBusy(true);
    setError("");
    try {
      const saved = await boards.get(item.id);
      setDraft({ id: saved.id, data: saved.data });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not open whiteboard.");
    } finally {
      setBusy(false);
    }
  }

  async function save() {
    if (!draft || !module.can_write || !draft.data.title.trim() || !dirty) return;
    setBusy(true);
    setError("");
    try {
      const data = { ...draft.data, title: draft.data.title.trim() };
      const saved = draft.id ? await boards.replace(draft.id, data) : await boards.create(data);
      setDraft({ id: saved.id, data: saved.data });
      setDirty(false);
      setStatus("Whiteboard saved.");
      await queryClient.invalidateQueries({ queryKey: key });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save whiteboard.");
    } finally {
      setBusy(false);
    }
  }

  function finishDrawing(event: PointerEvent<SVGSVGElement>) {
    if (pointer.current?.id !== event.pointerId) return;
    const end = pointOnBoard(event);
    if (end) append(shape(pointer.current.start, end, tool, text.trim()));
    pointer.current = null;
    setPreview(null);
  }

  return (
    <section aria-label={module.title} className="min-w-0 space-y-4">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold tracking-tight text-text-primary">{module.title}</h2>
        {!draft && module.can_write && list.isSuccess && (
          <Button size="sm" disabled={busy} onClick={() => {
            setDraft({ data: { title: "", elements: [] } });
            setDirty(true);
            setError("");
          }}>New whiteboard</Button>
        )}
      </header>
      {(error || list.isError) && <p role="alert" className="text-sm text-semantic-danger">{error || list.error?.message}</p>}
      {!draft ? (
        <div className="divide-y divide-border-primary border border-border-primary bg-surface-primary">
          {list.isPending && <p role="status" className="p-4 text-sm text-text-secondary">Loading whiteboards…</p>}
          {list.isSuccess && list.data.length === 0 && <p className="p-4 text-sm text-text-secondary">No whiteboards yet.</p>}
          {list.data?.map((item) => (
            <div key={item.id} className="flex items-center justify-between gap-3 px-4 py-3">
              <span className="min-w-0 break-words text-sm font-medium">{item.data.title}</span>
              <Button variant="secondary" size="sm" disabled={busy} onClick={() => void open(item)}
                aria-label={`Open ${item.data.title}`}>Open</Button>
            </div>
          ))}
        </div>
      ) : (
        <>
          <div className="flex flex-wrap items-end gap-2">
            <label className="min-w-44 flex-1 space-y-1 text-sm text-text-secondary">
              <span>Whiteboard title</span>
              <input className={field} maxLength={100} disabled={busy} readOnly={!module.can_write}
                value={draft.data.title} onChange={(event) => edit({ ...draft.data, title: event.target.value })} />
            </label>
            {module.can_write && <Button size="sm" disabled={busy || !dirty || !draft.data.title.trim()} onClick={() => void save()}>
              Save whiteboard
            </Button>}
            <Button size="sm" variant="secondary" disabled={busy} onClick={() => dirty ? setClosing(true) : close()}>Close whiteboard</Button>
          </div>
          {module.can_write && (
            <div role="group" aria-label="Drawing tools" className="flex flex-wrap items-center gap-1.5">
              {tools.map(({ kind, label, icon: Icon }) => (
                <Button key={kind} size="sm" variant={tool === kind ? "secondary" : "ghost"} aria-pressed={tool === kind}
                  disabled={busy} onClick={() => setTool(kind)}>
                  <Icon aria-hidden className="mr-1.5 size-4" />{label}
                </Button>
              ))}
              <Button size="sm" variant="ghost" disabled={!drawingEnabled} onClick={() => {
                const start = { x: 420 + (draft.data.elements.length % 5) * 14, y: 245 + (draft.data.elements.length % 5) * 14 };
                append(shape(start, start, tool, text.trim()));
              }}>Place at center</Button>
              <Button size="sm" variant="ghost" disabled={busy || !draft.data.elements.length}
                onClick={() => edit({ ...draft.data, elements: draft.data.elements.slice(0, -1) })}>Remove last</Button>
            </div>
          )}
          {module.can_write && tool === "text" && (
            <label className="block max-w-md space-y-1 text-sm text-text-secondary">
              <span>Text to place</span>
              <input className={field} maxLength={80} disabled={busy} value={text} onChange={(event) => setText(event.target.value)} />
            </label>
          )}
          <svg role="img" aria-label="Whiteboard drawing" viewBox={`0 0 ${width} ${height}`}
            className={`block w-full select-none border border-border-primary bg-canvas text-text-primary ${drawingEnabled ? "touch-none cursor-crosshair" : ""}`}
            onPointerDown={(event) => {
              if (!drawingEnabled || pointer.current || event.button !== 0) return;
              const start = pointOnBoard(event);
              if (!start) return;
              pointer.current = { id: event.pointerId, start };
              event.currentTarget.setPointerCapture(event.pointerId);
            }}
            onPointerMove={(event) => {
              if (pointer.current?.id !== event.pointerId) return;
              const end = pointOnBoard(event);
              if (end) setPreview(shape(pointer.current.start, end, tool, text.trim()));
            }}
            onPointerUp={finishDrawing}
            onLostPointerCapture={() => { pointer.current = null; setPreview(null); }}>
            <defs>
              <pattern id={gridId} width="24" height="24" patternUnits="userSpaceOnUse">
                <circle cx="1" cy="1" r="1" fill="currentColor" className="text-border-strong" />
              </pattern>
            </defs>
            <rect width={width} height={height} fill={`url(#${gridId})`} aria-hidden />
            {draft.data.elements.map((element, index) => (
              <g key={index} data-element-kind={element.kind}><Drawing element={element} /></g>
            ))}
            {preview && <g opacity={0.55}><Drawing element={preview} /></g>}
          </svg>
          <div className="flex flex-wrap justify-between gap-2 text-sm text-text-secondary">
            <p role="status">{status || (dirty ? "Unsaved changes" : "Saved")}</p>
            <p className="tabular-nums">{draft.data.elements.length} / {maxElements} elements</p>
          </div>
        </>
      )}
      <Dialog.Root open={closing} onOpenChange={setClosing}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60" />
          <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[calc(100%-2rem)] max-w-sm -translate-x-1/2 -translate-y-1/2 space-y-4 rounded-md border border-border-primary bg-surface-elevated p-5">
            <Dialog.Title className="text-base font-semibold">Discard unsaved changes?</Dialog.Title>
            <Dialog.Description className="text-sm text-text-secondary">Your last saved whiteboard will still be available.</Dialog.Description>
            <div className="flex flex-wrap justify-end gap-2">
              <Dialog.Close asChild><Button variant="secondary" size="sm">Keep editing</Button></Dialog.Close>
              <Button variant="destructive" size="sm" onClick={close}>Discard changes</Button>
            </div>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </section>
  );
}
