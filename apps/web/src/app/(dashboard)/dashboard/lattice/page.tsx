"use client";

import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Network, GripHorizontal, RefreshCw, Minus, Plus } from "lucide-react";
import { useWorkspace } from "@/components/providers/workspace-provider";
import { ApiClient } from "@/lib/api";
import {
  useLiveLattice,
  readLatticePage,
} from "@/components/extensions/use-live-lattice";
import { EndpointPicker } from "@/components/extensions/lattice-links";
import { useSearchParams } from "next/navigation";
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
const label = (port: string) => port.replaceAll("_", " ");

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
  const params = useSearchParams();
  const [anchor, setAnchor] = useState(params.get("focus") || "");
  const [history, setHistory] = useState<string[]>([]);
  const [search, setSearch] = useState("");
  const [wire, setWire] = useState<{ from: Point; to: Point } | null>(null);
  const plane = useRef<HTMLDivElement>(null);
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
  function restoreFocus() {
    if (originControl.current?.isConnected) originControl.current.focus();
    else viewport.current?.focus();
  }
  const [listMode, setListMode] = useState(false);
  const inspector = useRef<HTMLElement>(null);
  const originControl = useRef<HTMLElement | null>(null);
  function inspect() {
    originControl.current = document.activeElement as HTMLElement;
    inspector.current?.focus();
  }
  const live = useLiveLattice(
    endpoint + "?" + query,
    graph.isError ? undefined : graph.data?.watch,
    graph.refetch,
  );
  const [compact, setCompact] = useState(false);
  useEffect(() => {
    const media = window.matchMedia("(max-width: 700px)");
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
  const [busy, saving] = useState(false);
  const drag = useRef<{ id: string; start: Point; origin: Point } | null>(null);
  const viewport = useRef<HTMLDivElement>(null);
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
      }
    } catch {
      status("Could not restore this view.");
    }
  }, [storageKey]);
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
  if (graph.isError)
    return (
      <div className="p-6">
        Lattice is unavailable. Check workspace access.{" "}
        <button onClick={() => graph.refetch()}>Retry</button>{" "}
        <a href="/dashboard/lattice">All elements</a>
      </div>
    );
  if (!graph.data) return <div className="p-6">Loading Lattice…</div>;
  const { nodes, edges, ports } = graph.data;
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
      y: 40 + (compact ? index : row) * 196,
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
          y: 40 + (row + Math.floor(i / 3)) * 196,
        };
      });
      row += Math.ceil(members.length / 3) + 0.25;
    }
    place(grouped);
    viewport.current?.scrollTo(0, 0);
  }
  const displayZoom = compact ? Math.max(0.85, zoom) : zoom;
  const width = Math.max(
    compact ? 288 : 620,
    ...Object.values(positions).map((p) => p.x + 270),
  );
  const height = Math.max(
    510,
    ...Object.values(positions).map((p) => p.y + 210),
  );
  const outputs = (node: NodeData) =>
    !node.editable
      ? []
      : Object.keys(ports).filter((k) => ports[k][0] === node.kind);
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
  async function apply(next: string, reverse = false) {
    const change = reverse ? undo : changeFor(next);
    if (!change) return;
    if (busy) return;
    saving(true);
    try {
      const result = await ApiClient.request(endpoint, {
        method: "POST",
        body: JSON.stringify(change),
      });
      if (result.success) {
        setUndo(
          reverse
            ? null
            : { ...change, previous: change.target, target: change.previous },
        );
        choose(change.source);
        inspector.current?.focus();
        status(reverse ? "Relationship restored." : "Relationship saved.");
      } else
        status(
          result.error?.message ||
            "Unable to save. Check for conflicting links or a dependency cycle.",
        );
      await graph.refetch();
    } finally {
      saving(false);
    }
  }
  return (
    <section className="lattice">
      <header>
        <Network aria-hidden size={22} />
        <h1>Lattice</h1>
        <span role="status">
          {visible.length} elements · {live ? "Live" : "Periodic refresh"}
        </span>
        <button aria-pressed={listMode} onClick={() => setListMode(!listMode)}>
          List view
        </button>
        <button className="lt-skip" onClick={inspect}>
          Skip to inspector
        </button>
        <button aria-label="Refresh graph" onClick={() => graph.refetch()}>
          <RefreshCw aria-hidden size={15} />
        </button>
        <input
          type="search"
          aria-label="Search elements"
          maxLength={120}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              setSearch(filter);
              setFilter("");
              setAnchor("");
              setHistory([]);
              setKind("");
              setFocus(false);
              choose("");
            }
          }}
          placeholder="Search all with Enter…"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
        />
        {search && (
          <button
            onClick={() => {
              setSearch("");
              setHistory([]);
            }}
          >
            Clear “{search}” ×
          </button>
        )}
        {anchor && (
          <button
            onClick={() => {
              setAnchor("");
              setHistory([]);
              choose("");
            }}
          >
            All elements
          </button>
        )}
        {!!history.length && (
          <button
            onClick={() => {
              setHistory(history.slice(0, -1));
              choose(anchor);
            }}
          >
            Previous page
          </button>
        )}
        {graph.data.next_cursor && (
          <button
            onClick={() => {
              setHistory([...history, graph.data!.next_cursor!]);
              choose(anchor);
            }}
          >
            Next page
          </button>
        )}
        {graph.data.edges_truncated && (
          <span>Showing 1,000 links. Open a neighborhood for details.</span>
        )}
        <select
          aria-label="Element type"
          value={kind}
          onChange={(e) => setKind(e.target.value)}
        >
          <option value="">All types</option>
          {[...new Set(nodes.map((n) => n.type))].map((k) => (
            <option key={k}>{k}</option>
          ))}
        </select>
        <button
          onClick={() => {
            setPathEnd("");
            place({});
            scale(1);
            setKind("");
            setFilter("");
            setFocus(false);
            viewport.current?.scrollTo(0, 0);
          }}
        >
          Reset layout
        </button>
        {!compact && <button onClick={cluster}>Group connected</button>}
        <button
          onClick={() => {
            const view = viewport.current;
            if (view) {
              scale(
                Math.max(
                  0.2,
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
          Fit graph
        </button>
        <button
          onClick={() => {
            try {
              localStorage.setItem(
                storageKey,
                JSON.stringify({ layout, kind, zoom }),
              );
              status("View saved on this browser.");
            } catch {
              status("Browser storage unavailable.");
            }
          }}
        >
          Save on device
        </button>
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
          }}
        />
      </header>
      <p className="mb-2">
        Drag a header to arrange elements, or focus a title and use arrow keys.
        Hold Shift for larger steps.
      </p>
      <div className="lt-body">
        <div
          className="lt-viewport"
          ref={viewport}
          tabIndex={0}
          role="region"
          aria-label={listMode ? "Element list" : "Workspace graph"}
        >
          {!visible.length && (
            <p className="p-6">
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
                      inspect();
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
                        inspect();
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
                      stroke="#93c5fd"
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
                    const index = outputs(lookup.get(e.source)!).indexOf(
                      e.port,
                    );
                    const x = a.x + 218,
                      y = a.y + (index < 0 ? 52 : 91 + index * 32);
                    const end = b.y + 52;
                    const lane = Math.min(a.y, b.y) - 20;
                    const route =
                      b.x > x && b.x - x < 300
                        ? `M${x} ${y} C${x + 45} ${y} ${b.x - 45} ${end} ${b.x} ${end}`
                        : `M${x} ${y} Q${x + 23} ${y} ${x + 23} ${y - 20} V${lane + 12} Q${x + 23} ${lane} ${x + 11} ${lane} H${b.x - 10} Q${b.x - 22} ${lane} ${b.x - 22} ${lane + 12} V${end - 15} Q${b.x - 22} ${end} ${b.x} ${end}`;
                    return (
                      <path
                        key={e.source + e.port + e.target}
                        d={route}
                        fill="none"
                        stroke={
                          selected === e.source || selected === e.target
                            ? "#8bbcff"
                            : "#596878"
                        }
                        strokeWidth="2"
                        strokeDasharray={index < 0 ? "5 4" : undefined}
                      >
                        <title>{label(e.port)}</title>
                      </path>
                    );
                  })}
                </svg>
                {visible.map((node) => {
                  const pos = positions[node.id];
                  return (
                    <article
                      key={node.id}
                      aria-label={node.title + " · " + node.type}
                      data-element={node.id}
                      data-compatible={compatible(node)}
                      data-active={selected === node.id}
                      style={{ left: pos.x, top: pos.y }}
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
                        }}
                        title={node.title}
                        data-target={compatible(node)}
                        onClick={() =>
                          compatible(node)
                            ? setTarget(node.id)
                            : choose(node.id)
                        }
                      >
                        {node.title}
                      </button>
                      {outputs(node).map((key) => (
                        <button
                          key={key}
                          className="lt-output"
                          aria-description={
                            "From " +
                            node.title +
                            ". Press Enter to choose a destination in the inspector."
                          }
                          aria-pressed={selected === node.id && port === key}
                          onPointerDown={(event) => {
                            if (event.button !== 0 || busy) return;
                            start(node.id, key);
                            event.currentTarget.setPointerCapture(
                              event.pointerId,
                            );
                            const from = {
                              x: pos.x + 218,
                              y: pos.y + 91 + outputs(node).indexOf(key) * 32,
                            };
                            setWire({ from, to: from });
                          }}
                          onPointerMove={(event) => {
                            const rect = plane.current?.getBoundingClientRect();
                            if (!wire || !rect) return;
                            setWire({
                              ...wire,
                              to: {
                                x: (event.clientX - rect.left) / displayZoom,
                                y: (event.clientY - rect.top) / displayZoom,
                              },
                            });
                          }}
                          onPointerCancel={() => setWire(null)}
                          onLostPointerCapture={() => setWire(null)}
                          onPointerUp={(event) => {
                            setWire(null);
                            const hit = document
                              .elementFromPoint(event.clientX, event.clientY)
                              ?.closest<HTMLElement>("[data-element]")
                              ?.dataset.element;
                            const n = hit && lookup.get(hit);
                            if (n && compatible(n)) {
                              setTarget(n.id);
                              status("Confirm the selected destination below.");
                            } else if (hit && hit !== node.id)
                              status("Incompatible destination.");
                          }}
                          onClick={(event) => {
                            if (event.detail === 0) {
                              start(node.id, key);
                              inspect();
                            }
                          }}
                        >
                          {label(key)}
                        </button>
                      ))}
                    </article>
                  );
                })}
              </div>
            </div>
          )}
        </div>
        <aside
          aria-label="Relationship inspector"
          onKeyDown={(event) => {
            if (event.key !== "Escape") return;
            event.preventDefault();
            choose(selected);
            restoreFocus();
          }}
          ref={inspector}
          tabIndex={-1}
        >
          <div className="lt-tools">
            <button
              aria-label="Zoom out"
              disabled={displayZoom <= (compact ? 0.85 : 0.2)}
              onClick={() => scale(Math.max(0.2, displayZoom - 0.15))}
            >
              <Minus size={16} aria-hidden />
            </button>
            <span aria-live="polite">{Math.round(displayZoom * 100)}%</span>
            <button
              aria-label="Zoom in"
              disabled={displayZoom >= 1.8}
              onClick={() => scale(Math.min(1.8, displayZoom + 0.15))}
            >
              <Plus size={16} aria-hidden />
            </button>
          </div>
          <h2>{source?.title || "Inspector"}</h2>
          {!source && (
            <p>
              Select a title to inspect its links. Drag the dotted handle to
              move a node. Choose an output to connect it.
            </p>
          )}
          {source && (
            <>
              <p>
                {source.type} · {source.primitive}
              </p>
              {source.installation && (
                <a
                  className="block underline"
                  href={
                    source.project
                      ? `/dashboard/projects/${source.project}?app=${source.installation}:${source.module}&record=${source.id}#project-apps`
                      : `/dashboard/apps/${source.installation}/${source.module}?record=${source.id}`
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
                  pathEnd ? pathOptions.findIndex((n) => n.id === pathEnd) : ""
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
        </aside>
      </div>
    </section>
  );
}
