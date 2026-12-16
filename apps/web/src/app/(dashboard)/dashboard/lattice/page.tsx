"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BookmarkCheck,
  Check,
  ChevronLeft,
  ChevronRight,
  Expand,
  Filter,
  FolderKanban,
  GripHorizontal,
  Layers,
  List,
  Minus,
  Network,
  PanelRight,
  Plus,
  RefreshCw,
  RotateCcw,
  Scan,
  Search,
  Shrink,
  Undo2,
  Workflow,
  X,
} from "lucide-react";
import { useWorkspace } from "@/components/providers/workspace-provider";
import { ApiClient } from "@/lib/api";
import {
  useLiveLattice,
  readLatticePage,
} from "@/components/extensions/use-live-lattice";
import { EndpointPicker } from "@/components/extensions/lattice-links";
import { useSearchParams } from "next/navigation";
import { useTabQueryParam } from "@/components/dashboard/tab-route-view";
import "./lattice.css";
import { PersonalViews, Trace } from "./views";

type NodeData = {
  id: string;
  title: string;
  kind: string;
  type: string;
  primitive: string;
  editable: boolean;
  current: Record<string, { id: string; title: string }>;
  ports?: string[] | null;
  parent?: string | null;
  installation?: string;
  module?: string;
  project?: string;
};
type Wire = { source: string; target: string; port: string };
type Graph = {
  watch?: string;
  revision?: string;
  nodes: NodeData[];
  next_cursor: string | null;
  edges_truncated: boolean;
  edges: Wire[];
  ports: Record<string, [string, string]>;
};
type Point = { x: number; y: number };
type Layout = Record<string, Point>;
type DockPanel = "search" | "filter" | "views" | null;

const label = (port: string) => port.replaceAll("_", " ");
const clamp = (value: number, min: number, max: number) =>
  Math.max(min, Math.min(max, value));

const PORT_COLORS: Record<string, string> = {
  research_project: "#a78bfa",
  research_event: "#f59e0b",
  depends_on: "#38bdf8",
  references_project: "#34d399",
  references_research: "#fb7185",
};
const FALLBACK_PORT_COLORS = [
  "#a78bfa",
  "#38bdf8",
  "#34d399",
  "#f59e0b",
  "#fb7185",
  "#e879f9",
];
function portColor(port: string, editable = true): string {
  if (!editable) return "#52525b";
  if (PORT_COLORS[port]) return PORT_COLORS[port];
  let hash = 0;
  for (let i = 0; i < port.length; i++) {
    hash = (hash * 31 + port.charCodeAt(i)) >>> 0;
  }
  return FALLBACK_PORT_COLORS[hash % FALLBACK_PORT_COLORS.length];
}

function DockButton({
  tip,
  pressed,
  disabled,
  accent,
  onClick,
  children,
}: {
  tip: string;
  pressed?: boolean;
  disabled?: boolean;
  accent?: "save";
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <span className="lt-tip-wrap">
      <button
        type="button"
        className="lt-icon-btn"
        data-accent={accent}
        aria-label={tip}
        aria-pressed={pressed}
        disabled={disabled}
        onClick={onClick}
      >
        {children}
      </button>
      <span className="lt-tip" role="tooltip">
        {tip}
      </span>
    </span>
  );
}

export default function Lattice() {
  const { activeWorkspace, user } = useWorkspace();
  if (!activeWorkspace || !user) return null;
  return (
    <Explorer
      workspace={activeWorkspace.id}
      key={user.id + activeWorkspace.id}
      storageKey={"void:lattice:v1:" + user.id + ":" + activeWorkspace.id}
    />
  );
}

function Explorer({
  workspace,
  storageKey,
}: {
  workspace: string;
  storageKey: string;
}) {
  const endpoint = "/lattice/" + workspace;
  const queryClient = useQueryClient();
  const params = useSearchParams();
  const tabFocus = useTabQueryParam("focus", params.get("focus"));
  const [anchor, setAnchor] = useState(tabFocus || "");
  const [history, setHistory] = useState<string[]>([]);
  const [search, setSearch] = useState("");
  const [wire, setWire] = useState<{
    source: string;
    port: string;
    from: Point;
    to: Point;
    moved: boolean;
  } | null>(null);
  const [hoveredTarget, setHoveredTarget] = useState<string | null>(null);
  const [hoveredEdge, setHoveredEdge] = useState<string | null>(null);
  const plane = useRef<HTMLDivElement>(null);
  const bodyRef = useRef<HTMLDivElement>(null);
  const query = new URLSearchParams();
  if (anchor) query.set("focus", anchor);
  if (search) query.set("search", search);
  if (history.length) query.set("after", history[history.length - 1]);
  const graph = useQuery<Graph>({
    queryKey: [storageKey, query.toString()],
    gcTime: 0,
    retry: false,
    refetchInterval: (q) => (q.state.data?.watch ? 45000 : 15000),
    queryFn: ({ client, queryKey, signal }) =>
      readLatticePage<Graph>(
        endpoint + "?" + query,
        client.getQueryData<Graph>(queryKey),
        signal,
      ),
  });

  const [listMode, setListMode] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [dockPanel, setDockPanel] = useState<DockPanel>(null);
  const inspector = useRef<HTMLElement>(null);
  const originControl = useRef<HTMLElement | null>(null);
  const viewport = useRef<HTMLDivElement>(null);

  function restoreFocus() {
    if (originControl.current?.isConnected) originControl.current.focus();
    else viewport.current?.focus();
  }

  function openInspector(focusPanel = false) {
    if (!inspectorOpen) {
      originControl.current = document.activeElement as HTMLElement;
    }
    setInspectorOpen(true);
    setDockPanel(null);
    if (focusPanel) {
      requestAnimationFrame(() => inspector.current?.focus());
    }
  }

  function closeInspector() {
    setInspectorOpen(false);
    restoreFocus();
  }

  const live = useLiveLattice(
    endpoint + "?" + query,
    graph.isError ? undefined : graph.data?.watch,
    graph.refetch,
  );

  const [compact, setCompact] = useState(false);
  useEffect(() => {
    const media = window.matchMedia("(max-width: 768px)");
    const resize = () => setCompact(media.matches);
    resize();
    media.addEventListener("change", resize);
    return () => media.removeEventListener("change", resize);
  }, []);

  const [filter, setFilter] = useState("");
  const [kind, setKind] = useState("");
  const [selected, select] = useState(anchor);
  const [port, setPort] = useState("");
  const [previous, setPrevious] = useState("");
  const [target, setTarget] = useState("");
  const [tracing, setTracing] = useState(false);
  const [pathEnd, setPathEnd] = useState("");
  const [depth, setDepth] = useState(1);
  const [focus, setFocus] = useState(false);
  const [layout, place] = useState<Layout>({});
  const [zoom, scale] = useState(1);
  const [message, status] = useState("");
  const [undo, setUndo] = useState<{
    source: string;
    port: string;
    previous: string | null;
    target: string | null;
  } | null>(null);
  const [draftEdits, setDraftEdits] = useState<
    {
      source: string;
      port: string;
      previous: string | null;
      target: string | null;
    }[]
  >([]);
  const [savedLayout, setSavedLayout] = useState<Layout>({});
  const [layoutDirty, setLayoutDirty] = useState(false);
  const [busy, saving] = useState(false);

  // Floating inspector drag state
  const [inspectorPos, setInspectorPos] = useState<Point | null>(null);
  const [draggingInspector, setDraggingInspector] = useState(false);
  const [inspectorAnnounce, setInspectorAnnounce] = useState("");
  const inspectorDrag = useRef<{ offsetX: number; offsetY: number } | null>(
    null,
  );

  function clampInspectorPos(x: number, y: number): Point {
    const container = bodyRef.current;
    const panel = inspector.current;
    if (!container || !panel) return { x: Math.max(12, x), y: Math.max(12, y) };
    const maxX = Math.max(12, container.clientWidth - panel.offsetWidth - 12);
    const maxY = Math.max(12, container.clientHeight - panel.offsetHeight - 12);
    return { x: clamp(x, 12, maxX), y: clamp(y, 12, maxY) };
  }

  useEffect(() => {
    if (!inspectorOpen || inspectorPos !== null) return;
    const container = bodyRef.current;
    if (!container) return;
    const defaultX = compact
      ? 12
      : Math.max(12, container.clientWidth - 326);
    const defaultY = compact ? 12 : 16;
    setInspectorPos({ x: defaultX, y: defaultY });
  }, [inspectorOpen, inspectorPos, compact]);

  useEffect(() => {
    const onResize = () => {
      setInspectorPos((pos) => (pos ? clampInspectorPos(pos.x, pos.y) : pos));
    };
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);

  useEffect(() => {
    setInspectorPos((pos) => (pos ? clampInspectorPos(pos.x, pos.y) : pos));
  }, [fullscreen]);

  // Node drag & canvas pan/pinch state
  const drag = useRef<{ id: string; start: Point; origin: Point } | null>(null);
  const activePointers = useRef<Map<number, Point>>(new Map());
  const panState = useRef<{
    pointerId: number;
    startX: number;
    startY: number;
    scrollLeft: number;
    scrollTop: number;
    moved: boolean;
  } | null>(null);
  const pinchState = useRef<{
    dist: number;
    midX: number;
    midY: number;
    zoom: number;
  } | null>(null);
  const [panning, setPanning] = useState(false);

  function choose(id: string, output = "", old = "") {
    setPathEnd("");
    select(id);
    setPort(output);
    setPrevious(old);
    setTarget("");
    status("");
  }

  useEffect(() => {
    try {
      const raw = localStorage.getItem(storageKey);
      if (!raw) return;
      const saved = JSON.parse(raw);
      if (
        typeof saved.kind === "string" &&
        typeof saved.zoom === "number" &&
        saved.layout &&
        Object.values(saved.layout as Layout).every(
          (p) => Number.isFinite(p.x) && Number.isFinite(p.y),
        )
      ) {
        if (!anchor) setKind(saved.kind);
        scale(saved.zoom);
        place(saved.layout);
        setSavedLayout(saved.layout);
      }
    } catch {
      status("Could not restore this view.");
    }
  }, [storageKey, anchor]);

  const pendingScroll = useRef<Point | null>(null);
  useEffect(() => {
    if (graph.data && viewport.current && pendingScroll.current) {
      viewport.current.scrollTo(
        pendingScroll.current.x,
        pendingScroll.current.y,
      );
      pendingScroll.current = null;
    }
  }, [graph.data, layout, zoom]);

  const minZoom = compact ? 0.45 : 0.2;
  const displayZoom = clamp(zoom, minZoom, 1.8);

  function zoomAt(nextZoom: number, clientX?: number, clientY?: number) {
    const view = viewport.current;
    const clamped = clamp(nextZoom, minZoom, 1.8);
    if (!view || clientX === undefined || clientY === undefined) {
      scale(clamped);
      return;
    }
    const rect = view.getBoundingClientRect();
    const offsetX = clientX - rect.left;
    const offsetY = clientY - rect.top;
    const worldX = (view.scrollLeft + offsetX) / displayZoom;
    const worldY = (view.scrollTop + offsetY) / displayZoom;
    scale(clamped);
    requestAnimationFrame(() => {
      if (!viewport.current) return;
      viewport.current.scrollLeft = worldX * clamped - offsetX;
      viewport.current.scrollTop = worldY * clamped - offsetY;
    });
  }

  if (graph.isError)
    return (
      <div className="p-6 text-text-primary">
        Lattice is unavailable. Check workspace access.{" "}
        <button
          className="ml-2 px-3 py-1 rounded border border-border-primary"
          onClick={() => graph.refetch()}
        >
          Retry
        </button>{" "}
        <a className="ml-2 underline" href="/dashboard/lattice">
          All elements
        </a>
      </div>
    );
  if (!graph.data) return <div className="p-6 text-text-muted">Loading Lattice…</div>;

  const { nodes: rawNodes, edges: rawEdges, ports } = graph.data;
  const rawLookup = new Map(rawNodes.map((n) => [n.id, n]));
  const edges: Wire[] = [...rawEdges];
  const nodeCurrentOverrides = new Map<
    string,
    Record<string, { id: string; title: string }>
  >();

  for (const d of draftEdits) {
    for (let i = edges.length - 1; i >= 0; i--) {
      const e = edges[i];
      if (
        e.source === d.source &&
        e.port === d.port &&
        (d.port !== "depends_on" || e.target === d.previous)
      ) {
        edges.splice(i, 1);
      }
    }
    if (d.target) {
      edges.push({ source: d.source, target: d.target, port: d.port });
    }
    const baseCurrent =
      nodeCurrentOverrides.get(d.source) ??
      { ...(rawLookup.get(d.source)?.current ?? {}) };
    if (d.target) {
      const tgt = rawLookup.get(d.target);
      baseCurrent[d.port] = {
        id: d.target,
        title: tgt?.title ?? d.target,
      };
    } else {
      delete baseCurrent[d.port];
    }
    nodeCurrentOverrides.set(d.source, baseCurrent);
  }

  const nodes = rawNodes.map((n) =>
    nodeCurrentOverrides.has(n.id)
      ? { ...n, current: nodeCurrentOverrides.get(n.id)! }
      : n,
  );
  const lookup = new Map(nodes.map((n) => [n.id, n]));
  const source = lookup.get(selected);
  const pathOptions = nodes.filter((n) => n.id !== selected);
  const links = edges.filter(
    (e) => e.source === selected || e.target === selected,
  );
  const near = new Set([
    selected,
    ...links.flatMap((e) => [e.source, e.target]),
  ]);
  for (let i = 1; focus && i < depth; i++) {
    const frontier = new Set(near);
    for (const edge of edges) {
      if (frontier.has(edge.source)) near.add(edge.target);
      if (frontier.has(edge.target)) near.add(edge.source);
    }
  }
  const path = new Set<string>();
  if (source && pathEnd && lookup.has(pathEnd)) {
    const parents = new Map([[selected, ""]]);
    const queue = [selected];
    for (const current of queue) {
      if (current === pathEnd) break;
      for (const edge of edges) {
        const other =
          edge.source === current
            ? edge.target
            : edge.target === current
              ? edge.source
              : "";
        if (other && !parents.has(other)) {
          parents.set(other, current);
          queue.push(other);
        }
      }
    }
    if (parents.has(pathEnd)) {
      for (let id = pathEnd; id; id = parents.get(id) ?? "") path.add(id);
    }
  }
  const visible = nodes.filter(
    (n) =>
      (path.size ? path.has(n.id) : !focus || !source || near.has(n.id)) &&
      (!kind || kind === n.type) &&
      n.title.toLowerCase().includes(filter.toLowerCase()),
  );
  const positions: Layout = {};
  const columns = [...new Set(visible.map((n) => n.type))].reverse();
  const counts = new Map<string, number>();
  for (const [index, node] of visible.entries()) {
    const row = counts.get(node.type) || 0;
    counts.set(node.type, row + 1);
    positions[node.id] = layout[node.id] || {
      x: compact ? 32 : 36 + columns.indexOf(node.type) * 292,
      y: 72 + (compact ? index : row) * 196,
    };
  }

  function cluster() {
    const remaining = new Set(visible.map((n) => n.id));
    const grouped: Layout = {};
    let row = 0;
    for (const root of remaining) {
      remaining.delete(root);
      const members = [root];
      for (const id of members) {
        for (const edge of edges) {
          const adjacent =
            edge.source === id
              ? edge.target
              : edge.target === id
                ? edge.source
                : "";
          if (remaining.delete(adjacent)) members.push(adjacent);
        }
      }
      members.forEach((id, i) => {
        grouped[id] = {
          x: 36 + (i % 3) * 292,
          y: 72 + (row + Math.floor(i / 3)) * 196,
        };
      });
      row += Math.ceil(members.length / 3) + 0.25;
    }
    place(grouped);
    setLayoutDirty(true);
    viewport.current?.scrollTo(0, 0);
  }

  const width = Math.max(
    compact ? 320 : 680,
    ...Object.values(positions).map((p) => p.x + 280),
  );
  const height = Math.max(
    540,
    ...Object.values(positions).map((p) => p.y + 220),
  );
  const outputs = (node: NodeData) =>
    !node.editable
      ? []
      : Object.keys(ports).filter((k) => ports[k][0] === node.kind && (node.kind !== "record" ||
          ["references_project","references_research"].includes(k) || node.ports?.includes(k)));
  const compatible = (node: NodeData) =>
    !!source?.editable &&
    ports[port]?.[0] === source.kind &&
    ports[port]?.[1] === node.kind &&
    node.id !== selected;

  function start(id: string, key: string) {
    choose(id, key, lookup.get(id)?.current[key]?.id);
  }

  const changeFor = (next: string) => ({
    source: selected,
    port,
    previous: previous || null,
    target: next || null,
  });

  async function commitConnection(
    change: {
      source: string;
      port: string;
      previous: string | null;
      target: string | null;
    },
    options: { reverse?: boolean; focusInspector?: boolean } = {},
  ) {
    if (busy) return;
    saving(true);
    try {
      const result = await ApiClient.request(endpoint, {
        method: "POST",
        body: JSON.stringify(change),
      });
      if (result.success) {
        setUndo(
          options.reverse
            ? null
            : { ...change, previous: change.target, target: change.previous },
        );
        choose(change.source);
        if (options.focusInspector) inspector.current?.focus();
        status(
          options.reverse
            ? "Relationship restored."
            : change.target
              ? "Relationship saved."
              : "Relationship disconnected.",
        );
        await Promise.all([
          graph.refetch(),
          queryClient.invalidateQueries(),
        ]);
      } else {
        status(
          result.error?.message ||
            "Unable to save. Check for conflicting links or a dependency cycle.",
        );
        await graph.refetch();
      }
    } finally {
      saving(false);
    }
  }

  function stageEdit(change: {
    source: string;
    port: string;
    previous: string | null;
    target: string | null;
  }) {
    setDraftEdits((prev) => [...prev, change]);
    status(
      change.target
        ? "Staged connection. Save changes or revert."
        : "Staged disconnect. Save changes or revert.",
    );
  }

  async function saveAllChanges() {
    if (busy) return;
    saving(true);
    try {
      let lastCommitted: {
        source: string;
        port: string;
        previous: string | null;
        target: string | null;
      } | null = null;
      const remaining = [...draftEdits];
      while (remaining.length) {
        const change = remaining[0];
        const result = await ApiClient.request(endpoint, {
          method: "POST",
          body: JSON.stringify(change),
        });
        if (!result.success) {
          setDraftEdits(remaining);
          status(
            result.error?.message ||
              "Unable to save. Check for conflicting links or a dependency cycle.",
          );
          await graph.refetch();
          return;
        }
        lastCommitted = {
          ...change,
          previous: change.target,
          target: change.previous,
        };
        remaining.shift();
      }
      setDraftEdits([]);
      try {
        localStorage.setItem(
          storageKey,
          JSON.stringify({ layout, kind, zoom }),
        );
        setSavedLayout(layout);
        setLayoutDirty(false);
      } catch {
        // Ignore storage errors if relationship save succeeded
      }
      if (lastCommitted) setUndo(lastCommitted);
      await Promise.all([graph.refetch(), queryClient.invalidateQueries()]);
      status("Changes saved across workspace.");
    } finally {
      saving(false);
    }
  }

  async function revertChanges() {
    if (busy) return;
    if (draftEdits.length > 0) {
      setDraftEdits((prev) => prev.slice(0, -1));
      status("Reverted last edit.");
      return;
    }
    if (layoutDirty) {
      place(savedLayout);
      setLayoutDirty(false);
      status("Reverted layout.");
      return;
    }
    if (undo) {
      await commitConnection(undo, { reverse: true });
    }
  }

  async function apply(next: string, reverse = false) {
    const change = reverse ? undo : changeFor(next);
    if (!change) return;
    await commitConnection(change, {
      reverse,
      focusInspector: inspectorOpen,
    });
  }

  function handleCanvasPointerDown(e: React.PointerEvent<HTMLDivElement>) {
    if (listMode) return;
    const targetEl = e.target as HTMLElement;
    if (
      targetEl.closest(
        "article, .lt-dock, .lt-popover, .lt-inspector, .lt-edge-hit, .lt-edge-disconnect, button, input, select, a",
      )
    ) {
      return;
    }
    const view = viewport.current;
    if (!view) return;
    activePointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });

    if (activePointers.current.size === 2) {
      panState.current = null;
      setPanning(false);
      const pts = [...activePointers.current.values()];
      pinchState.current = {
        dist: Math.hypot(pts[1].x - pts[0].x, pts[1].y - pts[0].y),
        midX: (pts[0].x + pts[1].x) / 2,
        midY: (pts[0].y + pts[1].y) / 2,
        zoom: displayZoom,
      };
      return;
    }

    if (e.button !== 0 && e.pointerType === "mouse") return;
    view.setPointerCapture(e.pointerId);
    panState.current = {
      pointerId: e.pointerId,
      startX: e.clientX,
      startY: e.clientY,
      scrollLeft: view.scrollLeft,
      scrollTop: view.scrollTop,
      moved: false,
    };
  }

  function handleCanvasPointerMove(e: React.PointerEvent<HTMLDivElement>) {
    if (listMode) return;
    const view = viewport.current;
    if (!view) return;

    if (activePointers.current.has(e.pointerId)) {
      activePointers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    }

    if (activePointers.current.size === 2 && pinchState.current) {
      const pts = [...activePointers.current.values()];
      const dist = Math.hypot(pts[1].x - pts[0].x, pts[1].y - pts[0].y);
      const midX = (pts[0].x + pts[1].x) / 2;
      const midY = (pts[0].y + pts[1].y) / 2;
      if (pinchState.current.dist > 0) {
        const nextZoom = pinchState.current.zoom * (dist / pinchState.current.dist);
        zoomAt(nextZoom, midX, midY);
      }
      return;
    }

    const p = panState.current;
    if (!p || p.pointerId !== e.pointerId) return;
    const dx = e.clientX - p.startX;
    const dy = e.clientY - p.startY;
    if (!p.moved && Math.hypot(dx, dy) > 4) {
      p.moved = true;
      setPanning(true);
    }
    if (p.moved) {
      view.scrollLeft = p.scrollLeft - dx;
      view.scrollTop = p.scrollTop - dy;
    }
  }

  function handleCanvasPointerUp(e: React.PointerEvent<HTMLDivElement>) {
    activePointers.current.delete(e.pointerId);
    if (activePointers.current.size < 2) {
      pinchState.current = null;
    }
    const p = panState.current;
    if (p && p.pointerId === e.pointerId) {
      const wasClick = !p.moved;
      panState.current = null;
      setPanning(false);
      if (wasClick) {
        setDockPanel(null);
        setHoveredEdge(null);
        if (inspectorOpen) setInspectorOpen(false);
      }
    }
  }

  function handleCanvasWheel(e: React.WheelEvent<HTMLDivElement>) {
    if (listMode) return;
    if (e.ctrlKey || e.metaKey) {
      e.preventDefault();
      const factor = Math.exp(-e.deltaY * 0.01);
      zoomAt(displayZoom * factor, e.clientX, e.clientY);
    }
  }

  const nodeTypes = [...new Set(nodes.map((n) => n.type))];

  return (
    <section className="lattice" data-fullscreen={fullscreen}>
      <button
        type="button"
        className="lt-skip"
        onClick={() => openInspector(true)}
      >
        Skip to inspector
      </button>

      <div className="lt-body" ref={bodyRef}>
        {/* Floating Dock (Top on desktop, Bottom on mobile) */}
        <nav className="lt-dock" aria-label="Lattice controls">
          <span className="lt-tip-wrap">
            <button
              type="button"
              className="lt-dock-status"
              aria-label={`${visible.length} elements · ${live ? "Live sync" : "Periodic refresh"}. Click to sync.`}
              onClick={() => {
                void graph.refetch();
                status("Synced workspace elements.");
              }}
            >
              <span
                className="lt-live-dot"
                data-live={live}
                data-syncing={graph.isFetching}
                aria-hidden
              />
              <span>{visible.length}</span>
            </button>
            <span className="lt-tip" role="tooltip">
              {visible.length} elements · {live ? "Live sync" : "Periodic refresh"}
              {graph.data.edges_truncated ? " · 1,000 links max" : ""} · Click to sync
            </span>
          </span>

          <span className="lt-dock-sep" aria-hidden />

          <DockButton
            tip={listMode ? "Graph view" : "List view"}
            pressed={listMode}
            onClick={() => setListMode(!listMode)}
          >
            {listMode ? <Network size={15} aria-hidden /> : <List size={15} aria-hidden />}
          </DockButton>

          <DockButton tip="Refresh graph" onClick={() => graph.refetch()}>
            <RefreshCw size={15} aria-hidden />
          </DockButton>

          <DockButton
            tip="Search elements"
            pressed={dockPanel === "search" || Boolean(search || filter)}
            onClick={() =>
              setDockPanel((p) => (p === "search" ? null : "search"))
            }
          >
            <Search size={15} aria-hidden />
          </DockButton>

          <DockButton
            tip="Filter by type"
            pressed={dockPanel === "filter" || Boolean(kind)}
            onClick={() =>
              setDockPanel((p) => (p === "filter" ? null : "filter"))
            }
          >
            <Filter size={15} aria-hidden />
          </DockButton>

          {anchor && (
            <DockButton
              tip="All elements"
              onClick={() => {
                setAnchor("");
                setHistory([]);
                choose("");
              }}
            >
              <Layers size={15} aria-hidden />
            </DockButton>
          )}

          {!!history.length && (
            <DockButton
              tip="Previous page"
              onClick={() => {
                setHistory(history.slice(0, -1));
                choose(anchor);
              }}
            >
              <ChevronLeft size={15} aria-hidden />
            </DockButton>
          )}

          {graph.data.next_cursor && (
            <DockButton
              tip="Next page"
              onClick={() => {
                setHistory([...history, graph.data!.next_cursor!]);
                choose(anchor);
              }}
            >
              <ChevronRight size={15} aria-hidden />
            </DockButton>
          )}

          <span className="lt-dock-sep" aria-hidden />

          <DockButton
            tip="Reset layout"
            onClick={() => {
              setPathEnd("");
              place({});
              setLayoutDirty(true);
              scale(1);
              setKind("");
              setFilter("");
              setFocus(false);
              viewport.current?.scrollTo(0, 0);
            }}
          >
            <RotateCcw size={15} aria-hidden />
          </DockButton>

          {!compact && (
            <DockButton tip="Group connected" onClick={cluster}>
              <Workflow size={15} aria-hidden />
            </DockButton>
          )}

          <DockButton
            tip="Fit graph"
            onClick={() => {
              const view = viewport.current;
              if (view) {
                scale(
                  Math.max(
                    minZoom,
                    Math.min(
                      1,
                      view.clientWidth / width,
                      view.clientHeight / height,
                    ),
                  ),
                );
                view.scrollTo(0, 0);
              }
            }}
          >
            <Scan size={15} aria-hidden />
          </DockButton>

          <DockButton
            tip="Zoom out"
            disabled={displayZoom <= minZoom}
            onClick={() => zoomAt(displayZoom - 0.15)}
          >
            <Minus size={15} aria-hidden />
          </DockButton>

          <span className="lt-dock-zoom" aria-live="polite">
            {Math.round(displayZoom * 100)}%
          </span>

          <DockButton
            tip="Zoom in"
            disabled={displayZoom >= 1.8}
            onClick={() => zoomAt(displayZoom + 0.15)}
          >
            <Plus size={15} aria-hidden />
          </DockButton>

          <span className="lt-dock-sep" aria-hidden />

          <DockButton
            tip={
              draftEdits.length > 0 || layoutDirty
                ? "Revert edit"
                : undo
                  ? `Revert ${label(undo.port)}`
                  : "Nothing to revert"
            }
            disabled={busy || (!draftEdits.length && !layoutDirty && !undo)}
            onClick={() => void revertChanges()}
          >
            <Undo2 size={15} aria-hidden />
          </DockButton>

          <DockButton
            tip={
              draftEdits.length > 0 || layoutDirty
                ? "Save changes"
                : "Save on device"
            }
            accent={draftEdits.length > 0 || layoutDirty ? "save" : undefined}
            disabled={busy}
            onClick={() => {
              if (draftEdits.length > 0 || layoutDirty) {
                void saveAllChanges();
              } else {
                try {
                  localStorage.setItem(
                    storageKey,
                    JSON.stringify({ layout, kind, zoom }),
                  );
                  setSavedLayout(layout);
                  status("View saved on this browser.");
                  openInspector();
                } catch {
                  status("Browser storage unavailable.");
                  openInspector();
                }
              }
            }}
          >
            {draftEdits.length > 0 || layoutDirty ? (
              <Check size={15} aria-hidden />
            ) : (
              <BookmarkCheck size={15} aria-hidden />
            )}
          </DockButton>

          <DockButton
            tip="My views"
            pressed={dockPanel === "views"}
            onClick={() =>
              setDockPanel((p) => (p === "views" ? null : "views"))
            }
          >
            <FolderKanban size={15} aria-hidden />
          </DockButton>

          <DockButton
            tip={inspectorOpen ? "Close inspector" : "Open inspector"}
            pressed={inspectorOpen}
            onClick={() => {
              if (inspectorOpen) closeInspector();
              else openInspector(true);
            }}
          >
            <PanelRight size={15} aria-hidden />
          </DockButton>

          <DockButton
            tip={fullscreen ? "Minimize" : "Fullscreen"}
            pressed={fullscreen}
            onClick={() => setFullscreen((v) => !v)}
          >
            {fullscreen ? (
              <Shrink size={15} aria-hidden />
            ) : (
              <Expand size={15} aria-hidden />
            )}
          </DockButton>
        </nav>

        {/* Dock Popovers */}
        {dockPanel === "search" && (
          <div className="lt-popover" role="dialog" aria-label="Search elements">
            <div className="lt-popover-row">
              <input
                type="search"
                aria-label="Search elements"
                autoFocus
                maxLength={120}
                onKeyDown={(e) => {
                  if (e.key === "Escape") {
                    setDockPanel(null);
                    return;
                  }
                  if (e.key === "Enter") {
                    setSearch(filter);
                    setFilter("");
                    setAnchor("");
                    setHistory([]);
                    setKind("");
                    setFocus(false);
                    choose("");
                    setDockPanel(null);
                  }
                }}
                placeholder="Search all with Enter…"
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
              />
              {search && (
                <button
                  type="button"
                  onClick={() => {
                    setSearch("");
                    setHistory([]);
                  }}
                >
                  Clear “{search}” ×
                </button>
              )}
            </div>
          </div>
        )}

        {dockPanel === "filter" && (
          <div className="lt-popover" role="dialog" aria-label="Filter element type">
            <div className="lt-popover-row">
              <select
                aria-label="Element type"
                value={kind}
                onChange={(e) => {
                  setKind(e.target.value);
                  setDockPanel(null);
                }}
              >
                <option value="">All types</option>
                {nodeTypes.map((k) => (
                  <option key={k} value={k}>
                    {k}
                  </option>
                ))}
              </select>
            </div>
          </div>
        )}

        {dockPanel === "views" && (
          <div className="lt-popover" role="dialog" aria-label="Saved views">
            <PersonalViews
              scope={storageKey}
              url={endpoint + "/views"}
              snapshot={() => ({
                layout,
                kind,
                zoom,
                anchor: anchor || null,
                search,
                after: history.at(-1) || null,
                scroll: {
                  x: viewport.current?.scrollLeft || 0,
                  y: viewport.current?.scrollTop || 0,
                },
              })}
              restore={(v) => {
                pendingScroll.current = v.scroll;
                setSearch(v.search);
                setFilter("");
                setKind(v.kind);
                scale(v.zoom);
                place({ ...v.layout });
                setAnchor(v.anchor || "");
                setHistory(v.after ? [v.after] : []);
                setFocus(false);
                choose(v.anchor || "");
                setDockPanel(null);
              }}
            />
          </div>
        )}

        {/* Full-bleed Pan & Pinch-Zoom Canvas */}
        <div
          className="lt-viewport"
          ref={viewport}
          tabIndex={0}
          role="region"
          data-list={listMode}
          data-panning={panning}
          aria-label={listMode ? "Element list" : "Workspace graph"}
          onPointerDown={handleCanvasPointerDown}
          onPointerMove={handleCanvasPointerMove}
          onPointerUp={handleCanvasPointerUp}
          onPointerCancel={handleCanvasPointerUp}
          onWheel={handleCanvasWheel}
        >
          {!visible.length && (
            <p className="p-6 pt-20 text-center text-text-muted">
              {nodes.length
                ? "No matching elements."
                : "Create a project or research paper to begin."}
            </p>
          )}
          {listMode ? (
            <ul className="lt-list">
              {visible.map((n) => (
                <li key={n.id}>
                  <span>{n.type}</span>
                  <button
                    aria-pressed={selected === n.id}
                    onClick={() => {
                      choose(n.id);
                      openInspector(true);
                    }}
                  >
                    {n.title}
                  </button>
                  {outputs(n).map((k) => (
                    <button
                      key={k}
                      aria-label={label(k) + " from " + n.title}
                      onClick={() => {
                        start(n.id, k);
                        openInspector(true);
                      }}
                    >
                      {label(k)}
                    </button>
                  ))}
                </li>
              ))}
            </ul>
          ) : (
            <div
              style={{
                width: width * displayZoom,
                height: height * displayZoom,
                overflow: "hidden",
              }}
            >
              <div
                ref={plane}
                style={{
                  position: "relative",
                  width,
                  height,
                  transform: "scale(" + displayZoom + ")",
                  transformOrigin: "0 0",
                }}
              >
                {wire && (
                  <svg
                    className="lt-wire"
                    width={width}
                    height={height}
                    aria-hidden
                  >
                    <path
                      d={`M${wire.from.x} ${wire.from.y} C${wire.from.x + 80} ${wire.from.y} ${wire.to.x - 80} ${wire.to.y} ${wire.to.x} ${wire.to.y}`}
                      stroke={portColor(wire.port, true)}
                      strokeWidth="3"
                      fill="none"
                    />
                  </svg>
                )}
                <svg width={width} height={height} aria-hidden>
                  {edges.map((e) => {
                    const a = positions[e.source],
                      b = positions[e.target];
                    if (!a || !b) return null;
                    const srcNode = lookup.get(e.source);
                    const index = outputs(srcNode!).indexOf(e.port);
                    const isEditableEdge =
                      Boolean(ports[e.port]) && Boolean(srcNode?.editable);
                    const edgeId = e.source + ":" + e.port + ":" + e.target;
                    const x = a.x + 218,
                      y = a.y + (index < 0 ? 52 : 91 + index * 32);
                    const end = b.y + 52;
                    const lane = Math.min(a.y, b.y) - 20;
                    const route =
                      b.x > x && b.x - x < 300
                        ? `M${x} ${y} C${x + 45} ${y} ${b.x - 45} ${end} ${b.x} ${end}`
                        : `M${x} ${y} Q${x + 23} ${y} ${x + 23} ${y - 20} V${lane + 12} Q${x + 23} ${lane} ${x + 11} ${lane} H${b.x - 10} Q${b.x - 22} ${lane} ${b.x - 22} ${lane + 12} V${end - 15} Q${b.x - 22} ${end} ${b.x} ${end}`;
                    const strokeColor =
                      hoveredEdge === edgeId
                        ? "#f87171"
                        : portColor(e.port, isEditableEdge);
                    return (
                      <g key={edgeId}>
                        <path
                          d={route}
                          fill="none"
                          stroke={strokeColor}
                          strokeOpacity={
                            selected === e.source ||
                            selected === e.target ||
                            hoveredEdge === edgeId
                              ? 1
                              : 0.72
                          }
                          strokeWidth={hoveredEdge === edgeId ? "3" : "2"}
                          strokeDasharray={index < 0 ? "5 4" : undefined}
                        >
                          <title>
                            {label(e.port)}
                            {isEditableEdge ? " (Alt+click to disconnect)" : ""}
                          </title>
                        </path>
                        {isEditableEdge && (
                          <path
                            className="lt-edge-hit"
                            d={route}
                            onPointerEnter={() => setHoveredEdge(edgeId)}
                            onPointerLeave={() =>
                              setHoveredEdge((cur) =>
                                cur === edgeId ? null : cur,
                              )
                            }
                            onClick={(event) => {
                              event.stopPropagation();
                              if (event.altKey) {
                                stageEdit({
                                  source: e.source,
                                  port: e.port,
                                  previous: e.target,
                                  target: null,
                                });
                              } else {
                                setHoveredEdge((cur) =>
                                  cur === edgeId ? null : edgeId,
                                );
                              }
                            }}
                          />
                        )}
                      </g>
                    );
                  })}
                </svg>
                {edges.map((e) => {
                  const a = positions[e.source],
                    b = positions[e.target];
                  if (!a || !b) return null;
                  const srcNode = lookup.get(e.source);
                  const index = outputs(srcNode!).indexOf(e.port);
                  const isEditableEdge =
                    Boolean(ports[e.port]) && Boolean(srcNode?.editable);
                  const edgeId = e.source + ":" + e.port + ":" + e.target;
                  if (!isEditableEdge || hoveredEdge !== edgeId) return null;
                  const x = a.x + 218,
                    y = a.y + (index < 0 ? 52 : 91 + index * 32);
                  const end = b.y + 52;
                  const midX = (x + b.x) / 2;
                  const midY =
                    b.x > x && b.x - x < 300
                      ? (y + end) / 2
                      : Math.min(a.y, b.y) - 20;
                  return (
                    <button
                      key={"disconnect-" + edgeId}
                      type="button"
                      className="lt-edge-disconnect"
                      style={{ left: midX, top: midY }}
                      aria-label={`Disconnect ${label(e.port)}`}
                      title={`Disconnect ${label(e.port)}`}
                      onPointerEnter={() => setHoveredEdge(edgeId)}
                      onClick={(event) => {
                        event.stopPropagation();
                        setHoveredEdge(null);
                        stageEdit({
                          source: e.source,
                          port: e.port,
                          previous: e.target,
                          target: null,
                        });
                      }}
                    >
                      <X size={12} aria-hidden />
                    </button>
                  );
                })}
                {visible.map((node) => {
                  const pos = positions[node.id];
                  return (
                    <article
                      key={node.id}
                      aria-label={node.title + " · " + node.type}
                      data-element={node.id}
                      data-compatible={compatible(node)}
                      data-drop-hover={hoveredTarget === node.id}
                      data-active={selected === node.id}
                      style={{
                        left: pos.x,
                        top: pos.y,
                        ["--drop-color" as string]: wire
                          ? portColor(wire.port, true)
                          : portColor(port, true),
                      }}
                    >
                      <div
                        className="lt-grip"
                        aria-hidden="true"
                        onPointerDown={(e) => {
                          e.currentTarget.setPointerCapture(e.pointerId);
                          drag.current = {
                            id: node.id,
                            origin: pos,
                            start: { x: e.clientX, y: e.clientY },
                          };
                        }}
                        onLostPointerCapture={() => {
                          drag.current = null;
                        }}
                        onPointerMove={(e) => {
                          const d = drag.current;
                          if (d?.id !== node.id) return;
                          const x = Math.max(
                            8,
                            d.origin.x + (e.clientX - d.start.x) / displayZoom,
                          );
                          const y = Math.max(
                            8,
                            d.origin.y + (e.clientY - d.start.y) / displayZoom,
                          );
                          place((old) => ({ ...old, [node.id]: { x, y } }));
                          setLayoutDirty(true);
                        }}
                      >
                        <span>{node.type}</span>
                        <GripHorizontal size={16} />
                      </div>
                      <button
                        className="lt-title"
                        aria-pressed={selected === node.id}
                        aria-keyshortcuts="ArrowUp ArrowDown ArrowLeft ArrowRight"
                        onKeyDown={(event) => {
                          const step = event.shiftKey ? 48 : 8;
                          const move: Record<string, number[]> = {
                            ArrowUp: [0, -step],
                            ArrowDown: [0, step],
                            ArrowLeft: [-step, 0],
                            ArrowRight: [step, 0],
                          };
                          const delta = move[event.key];
                          if (
                            !delta ||
                            event.altKey ||
                            event.metaKey ||
                            event.ctrlKey
                          )
                            return;
                          event.preventDefault();
                          status(
                            node.title +
                              " moved " +
                              event.key.slice(5).toLowerCase() +
                              " " +
                              step +
                              " pixels.",
                          );
                          place((old) => ({
                            ...old,
                            [node.id]: {
                              x: Math.max(8, pos.x + delta[0]),
                              y: Math.max(8, pos.y + delta[1]),
                            },
                          }));
                          setLayoutDirty(true);
                        }}
                        title={node.title}
                        data-target={compatible(node)}
                        onClick={() => {
                          if (compatible(node)) {
                            setTarget(node.id);
                          } else {
                            choose(node.id);
                          }
                          openInspector();
                        }}
                      >
                        {node.title}
                      </button>
                      {outputs(node).map((key) => {
                        const pinClr = portColor(key, true);
                        const currentTarget = node.current[key]?.id;
                        return (
                          <button
                            key={key}
                            className="lt-output"
                            style={{ ["--pin-color" as string]: pinClr }}
                            aria-description={
                              "From " +
                              node.title +
                              ". Drag to a compatible element to connect, Alt+click to disconnect, or press Enter for the inspector."
                            }
                            aria-pressed={selected === node.id && port === key}
                            onPointerDown={(event) => {
                              if (event.button !== 0 || busy) return;
                              if (event.altKey && currentTarget) {
                                event.preventDefault();
                                stageEdit({
                                  source: node.id,
                                  port: key,
                                  previous: currentTarget,
                                  target: null,
                                });
                                return;
                              }
                              start(node.id, key);
                              event.currentTarget.setPointerCapture(
                                event.pointerId,
                              );
                              const from = {
                                x: pos.x + 218,
                                y: pos.y + 91 + outputs(node).indexOf(key) * 32,
                              };
                              setWire({
                                source: node.id,
                                port: key,
                                from,
                                to: from,
                                moved: false,
                              });
                            }}
                            onPointerMove={(event) => {
                              const rect = plane.current?.getBoundingClientRect();
                              if (!wire || !rect) return;
                              const to = {
                                x: (event.clientX - rect.left) / displayZoom,
                                y: (event.clientY - rect.top) / displayZoom,
                              };
                              const moved =
                                wire.moved ||
                                Math.hypot(
                                  to.x - wire.from.x,
                                  to.y - wire.from.y,
                                ) > 6;
                              setWire({ ...wire, to, moved });
                              const hit = document
                                .elementFromPoint(event.clientX, event.clientY)
                                ?.closest<HTMLElement>("[data-element]")
                                ?.dataset.element;
                              const n = hit && lookup.get(hit);
                              setHoveredTarget(
                                n && compatible(n) ? n.id : null,
                              );
                            }}
                            onPointerCancel={() => {
                              setWire(null);
                              setHoveredTarget(null);
                            }}
                            onLostPointerCapture={() => {
                              setWire(null);
                              setHoveredTarget(null);
                            }}
                            onPointerUp={(event) => {
                              const activeWire = wire;
                              setWire(null);
                              setHoveredTarget(null);
                              const hit = document
                                .elementFromPoint(event.clientX, event.clientY)
                                ?.closest<HTMLElement>("[data-element]")
                                ?.dataset.element;
                              const n = hit && lookup.get(hit);
                              if (n && compatible(n)) {
                                const prevId =
                                  key === "depends_on"
                                    ? null
                                    : node.current[key]?.id || null;
                                if (prevId !== n.id) {
                                  stageEdit({
                                    source: node.id,
                                    port: key,
                                    previous: prevId,
                                    target: n.id,
                                  });
                                }
                              } else if (hit && hit !== node.id) {
                                status("Incompatible destination.");
                              } else if (!activeWire?.moved) {
                                openInspector();
                              }
                            }}
                            onClick={(event) => {
                              if (event.detail === 0) {
                                start(node.id, key);
                                openInspector(true);
                              }
                            }}
                          >
                            <span>{label(key)}</span>
                            <span className="lt-pin" aria-hidden />
                          </button>
                        );
                      })}
                    </article>
                  );
                })}
              </div>
            </div>
          )}
        </div>

        {/* Floating Draggable Inspector */}
        {inspectorOpen && (
          <aside
            className="lt-inspector"
            aria-label="Relationship inspector"
            style={
              inspectorPos
                ? { left: inspectorPos.x, top: inspectorPos.y }
                : { right: 16, top: 16 }
            }
            onKeyDown={(event) => {
              if (event.key !== "Escape") return;
              event.preventDefault();
              closeInspector();
            }}
            ref={inspector}
            tabIndex={-1}
          >
            <div className="lt-inspector-head">
              <button
                type="button"
                className="lt-inspector-grip"
                data-dragging={draggingInspector}
                aria-label="Move inspector. Use arrow keys to move."
                onPointerDown={(e) => {
                  if (e.button !== 0 && e.pointerType === "mouse") return;
                  const panel = inspector.current;
                  if (!panel) return;
                  const rect = panel.getBoundingClientRect();
                  inspectorDrag.current = {
                    offsetX: e.clientX - rect.left,
                    offsetY: e.clientY - rect.top,
                  };
                  e.currentTarget.setPointerCapture(e.pointerId);
                  setDraggingInspector(true);
                }}
                onPointerMove={(e) => {
                  const d = inspectorDrag.current;
                  const container = bodyRef.current;
                  if (!d || !container) return;
                  const containerRect = container.getBoundingClientRect();
                  const next = clampInspectorPos(
                    e.clientX - containerRect.left - d.offsetX,
                    e.clientY - containerRect.top - d.offsetY,
                  );
                  setInspectorPos(next);
                }}
                onLostPointerCapture={() => {
                  inspectorDrag.current = null;
                  setDraggingInspector(false);
                }}
                onKeyDown={(e) => {
                  const step = e.shiftKey ? 48 : 15;
                  const deltas: Record<string, [number, number]> = {
                    ArrowUp: [0, -step],
                    ArrowDown: [0, step],
                    ArrowLeft: [-step, 0],
                    ArrowRight: [step, 0],
                  };
                  const delta = deltas[e.key];
                  if (!delta) return;
                  e.preventDefault();
                  e.stopPropagation();
                  setInspectorPos((prev) => {
                    const cur = prev || { x: 16, y: 16 };
                    return clampInspectorPos(cur.x + delta[0], cur.y + delta[1]);
                  });
                  setInspectorAnnounce(
                    "Inspector moved " + e.key.slice(5).toLowerCase(),
                  );
                }}
              >
                <GripHorizontal size={16} aria-hidden />
              </button>
              <h2 className="lt-inspector-title">
                {source?.title || "Inspector"}
              </h2>
              <button
                type="button"
                className="lt-icon-btn"
                aria-label="Close inspector"
                onClick={closeInspector}
              >
                <X size={15} aria-hidden />
              </button>
            </div>

            <div className="lt-sr-only" aria-live="polite">
              {inspectorAnnounce}
            </div>

            <div className="lt-inspector-body">
              {!source && (
                <p>
                  Select an element to inspect its links. Drag a header to move
                  a node, drag the canvas to pan, or pinch to zoom.
                </p>
              )}
              {source && (
                <>
                  <p>
                    {source.type} · {source.primitive}
                  </p>
                  {source.installation && (
                    <a
                      className="block underline mb-2"
                      href={
                        source.project
                          ? `/dashboard/projects/${source.project}?app=${source.installation}:${source.module}&record=${source.parent ?? source.id}${source.parent ? `&element=${source.id}` : ""}#project-apps`
                          : `/dashboard/apps/${source.installation}/${source.module}?record=${source.parent ?? source.id}${source.parent ? `&element=${source.id}` : ""}`
                      }
                    >
                      Open record ↗
                    </a>
                  )}
                  <button
                    onClick={() => {
                      setAnchor(selected);
                      setHistory([]);
                      setSearch("");
                      setFilter("");
                      setKind("");
                      setFocus(false);
                      choose(selected);
                    }}
                  >
                    Load neighborhood
                  </button>
                  <button aria-pressed={focus} onClick={() => setFocus(!focus)}>
                    {focus ? "Show all" : "Focus neighbors"}
                  </button>
                  <select
                    aria-label="Find path"
                    value={
                      pathEnd
                        ? pathOptions.findIndex((n) => n.id === pathEnd)
                        : ""
                    }
                    onChange={(e) => {
                      setPathEnd(e.target.selectedOptions[0]?.dataset.id ?? "");
                      setFocus(false);
                      setFilter("");
                      setKind("");
                    }}
                  >
                    <option value="">Find path to…</option>
                    {pathOptions.map((n, i) => (
                      <option key={n.id} value={i} data-id={n.id}>
                        {n.title}
                      </option>
                    ))}
                  </select>
                  <details
                    key={selected}
                    onToggle={(e) => setTracing(e.currentTarget.open)}
                  >
                    <summary>Trace across pages</summary>
                    {tracing && (
                      <Trace
                        scope={storageKey}
                        workspace={workspace}
                        start={selected}
                      />
                    )}
                  </details>
                  {pathEnd && (
                    <p>
                      {path.size
                        ? String(path.size - 1) + " hops · either direction"
                        : "No path in this view"}
                    </p>
                  )}
                  {focus && (
                    <select
                      aria-label="Neighborhood depth"
                      value={depth}
                      onChange={(event) => setDepth(Number(event.target.value))}
                    >
                      {[1, 2, 3].map((n) => (
                        <option value={n} key={n}>
                          {n} hops
                        </option>
                      ))}
                    </select>
                  )}
                  {port && (
                    <fieldset disabled={busy}>
                      <legend>{label(port)}</legend>
                      {previous && (
                        <p>
                          Current ·{" "}
                          {lookup.get(previous)?.title ||
                            (source.current[port]?.id === previous
                              ? source.current[port].title
                              : "Unavailable")}
                        </p>
                      )}
                      <EndpointPicker
                        key={selected + port}
                        workspace={workspace}
                        kind={ports[port][1]}
                        source={selected}
                        value={target}
                        onChange={setTarget}
                      />
                      {target && lookup.has(target) && (
                        <p>Destination · {lookup.get(target)?.title}</p>
                      )}
                      <button
                        disabled={!target || target === previous}
                        onClick={() => apply(target)}
                      >
                        {previous ? "Reconnect" : "Connect"}
                      </button>
                      {previous && (
                        <button onClick={() => apply("")}>Disconnect</button>
                      )}
                      <button
                        onClick={() => {
                          choose(selected);
                          restoreFocus();
                        }}
                      >
                        Cancel
                      </button>
                    </fieldset>
                  )}
                  <h3>Relationships · {links.length}</h3>
                  {links.map((e) => {
                    const other = e.source === selected ? e.target : e.source;
                    return (
                      <div key={e.source + e.port + e.target}>
                        <p>
                          {e.source === selected ? "Outgoing ·" : "Incoming ·"}{" "}
                          {label(e.port)}
                        </p>
                        <button onClick={() => choose(other)}>
                          {lookup.get(other)?.title}
                        </button>
                        {ports[e.port] && lookup.get(e.source)?.editable && (
                          <button
                            aria-label={
                              "Edit " +
                              label(e.port) +
                              " with " +
                              lookup.get(other)?.title
                            }
                            onClick={() => choose(e.source, e.port, e.target)}
                          >
                            Edit
                          </button>
                        )}
                      </div>
                    );
                  })}
                </>
              )}
              <p role="status">{message}</p>
              {undo && source?.editable && undo.source === selected && !port && (
                <button disabled={busy} onClick={() => apply("", true)}>
                  Undo {label(undo.port)}
                </button>
              )}
            </div>
          </aside>
        )}
      </div>
    </section>
  );
}
