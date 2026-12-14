"use client";

import {
  PointerEvent as ReactPointerEvent,
  useCallback,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
} from "react";
import { RecordLinks } from "./lattice-links";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import * as Dialog from "@radix-ui/react-dialog";
import {
  ArrowDown,
  ArrowDownToLine,
  ArrowUp,
  ArrowUpRight,
  ArrowUpToLine,
  Circle,
  Copy,
  Diamond,
  Download,
  Eraser,
  Grid3X3,
  Hand,
  Lock,
  Magnet,
  Maximize2,
  Minimize2,
  Minus,
  MousePointer,
  Pencil,
  Redo2,
  RotateCcw,
  Square,
  Trash2,
  Type,
  Undo2,
  Unlock,
  X,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { HostedModule, RecordItem, Whiteboard, WhiteboardElement } from "@void-platform/vdk";
import { Button } from "@/components/ui/button";
import { host } from "./extension-client";
import {
  applyResize,
  cursorForHandle,
  DEFAULT_STYLE,
  elementInMarquee,
  FILL_PALETTE,
  fontFamilyCss,
  freedrawSvgPath,
  getHandlePositions,
  HandleKind,
  hitTestElement,
  hitTestHandle,
  makeElementId,
  measureTextBounds,
  moveElement,
  normalizeBounds,
  Point,
  rotatePoint,
  sketchLinePath,
  STROKE_PALETTE,
  strokeDashArray,
  StyleState,
  toLegacyV3Whiteboard,
  ToolKind,
  ViewTransform,
  wrapTextLines,
} from "./excalidraw-engine";

const MAX_ELEMENTS = 200;
const SNAP_SIZE = 20;

const TOOLS: Array<{ kind: ToolKind; label: string; keyHint: string; icon: typeof Square }> = [
  { kind: "hand", label: "Hand (pan)", keyHint: "H", icon: Hand },
  { kind: "select", label: "Selection", keyHint: "V", icon: MousePointer },
  { kind: "rectangle", label: "Rectangle", keyHint: "R", icon: Square },
  { kind: "diamond", label: "Diamond", keyHint: "D", icon: Diamond },
  { kind: "ellipse", label: "Ellipse", keyHint: "O", icon: Circle },
  { kind: "arrow", label: "Arrow", keyHint: "A", icon: ArrowUpRight },
  { kind: "line", label: "Line", keyHint: "L", icon: Minus },
  { kind: "freedraw", label: "Draw", keyHint: "P", icon: Pencil },
  { kind: "text", label: "Text", keyHint: "T", icon: Type },
  { kind: "eraser", label: "Eraser", keyHint: "E", icon: Eraser },
];

type Draft = { id?: string; data: Whiteboard };

type Interaction =
  | { mode: "pan"; startClient: Point; origPan: Point }
  | { mode: "draw"; startWorld: Point; currentWorld: Point }
  | { mode: "freedraw"; points: Point[] }
  | { mode: "marquee"; startWorld: Point; currentWorld: Point }
  | { mode: "move"; startWorld: Point; origElements: WhiteboardElement[]; selectedIndices: number[] }
  | { mode: "resize"; startWorld: Point; handle: HandleKind; origEl: WhiteboardElement; index: number }
  | { mode: "rotate"; center: Point; startAngle: number; origAngle: number; index: number }
  | { mode: "erase"; erased: Set<number> };

const field =
  "rounded-[6px] border border-border-primary bg-canvas px-2.5 py-1 text-xs text-text-primary focus-visible:outline focus-visible:outline-1 focus-visible:outline-border-strong";

function renderElementSvg(
  el: WhiteboardElement,
  idx: number,
  hatchId: string,
  crossHatchId: string,
  hideText = false
) {
  const strokeColor = el.strokeColor || "#f4f4f5";
  const bg = el.backgroundColor || "transparent";
  const sw = el.strokeWidth ?? 2;
  const dash = strokeDashArray(el.strokeStyle, sw);
  const roughness = el.roughness ?? 1;
  const opacity = (el.opacity ?? 100) / 100;
  const b = normalizeBounds(el);
  const cx = b.x + b.w / 2;
  const cy = b.y + b.h / 2;
  const transform = el.angle ? `rotate(${el.angle} ${cx} ${cy})` : undefined;

  let fillAttr = "none";
  if (bg !== "transparent") {
    if (el.fillStyle === "hachure") fillAttr = `url(#${hatchId}-${idx})`;
    else if (el.fillStyle === "cross-hatch") fillAttr = `url(#${crossHatchId}-${idx})`;
    else fillAttr = bg;
  }

  const strokeProps = {
    stroke: strokeColor,
    strokeWidth: sw,
    strokeDasharray: dash,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
    fill: fillAttr,
  };

  let body: React.ReactNode = null;

  if (el.kind === "rectangle") {
    const rx = el.roundness === false ? 0 : Math.min(12, Math.min(b.w, b.h) * 0.12);
    if (roughness > 0 && rx === 0) {
      const d = [
        sketchLinePath(b.x, b.y, b.x + b.w, b.y, roughness, idx * 10 + 1),
        sketchLinePath(b.x + b.w, b.y, b.x + b.w, b.y + b.h, roughness, idx * 10 + 2),
        sketchLinePath(b.x + b.w, b.y + b.h, b.x, b.y + b.h, roughness, idx * 10 + 3),
        sketchLinePath(b.x, b.y + b.h, b.x, b.y, roughness, idx * 10 + 4),
      ].join(" ");
      body = (
        <>
          {fillAttr !== "none" && <rect x={b.x} y={b.y} width={b.w} height={b.h} fill={fillAttr} stroke="none" />}
          <path d={d} {...strokeProps} fill="none" />
        </>
      );
    } else {
      body = <rect x={b.x} y={b.y} width={b.w} height={b.h} rx={rx} ry={rx} {...strokeProps} />;
    }
  } else if (el.kind === "diamond") {
    const top = { x: cx, y: b.y };
    const right = { x: b.x + b.w, y: cy };
    const bottom = { x: cx, y: b.y + b.h };
    const left = { x: b.x, y: cy };
    const pts = `${top.x},${top.y} ${right.x},${right.y} ${bottom.x},${bottom.y} ${left.x},${left.y}`;
    if (roughness > 0) {
      const d = [
        sketchLinePath(top.x, top.y, right.x, right.y, roughness, idx * 10 + 1),
        sketchLinePath(right.x, right.y, bottom.x, bottom.y, roughness, idx * 10 + 2),
        sketchLinePath(bottom.x, bottom.y, left.x, left.y, roughness, idx * 10 + 3),
        sketchLinePath(left.x, left.y, top.x, top.y, roughness, idx * 10 + 4),
      ].join(" ");
      body = (
        <>
          {fillAttr !== "none" && <polygon points={pts} fill={fillAttr} stroke="none" />}
          <path d={d} {...strokeProps} fill="none" />
        </>
      );
    } else {
      body = <polygon points={pts} {...strokeProps} />;
    }
  } else if (el.kind === "ellipse") {
    body = <ellipse cx={cx} cy={cy} rx={Math.max(1, b.w / 2)} ry={Math.max(1, b.h / 2)} {...strokeProps} />;
  } else if (el.kind === "line" || el.kind === "arrow") {
    const d = sketchLinePath(el.x, el.y, el.x2, el.y2, roughness, idx * 10 + 1);
    const angle = Math.atan2(el.y2 - el.y, el.x2 - el.x);
    const headLen = Math.max(12, sw * 5);
    const wing = (offset: number) =>
      `${el.x2 - headLen * Math.cos(angle + offset)},${el.y2 - headLen * Math.sin(angle + offset)}`;
    body = (
      <>
        <path d={d} {...strokeProps} fill="none" />
        {el.kind === "arrow" && (
          <polyline
            points={`${wing(-0.46)} ${el.x2},${el.y2} ${wing(0.46)}`}
            stroke={strokeColor}
            strokeWidth={sw}
            strokeLinecap="round"
            strokeLinejoin="round"
            fill="none"
          />
        )}
      </>
    );
  } else if (el.kind === "freedraw") {
    const pts = el.points && el.points.length > 0 ? el.points : [{ x: el.x, y: el.y }, { x: el.x2, y: el.y2 }];
    body = (
      <path
        d={freedrawSvgPath(pts)}
        stroke={strokeColor}
        strokeWidth={sw}
        strokeDasharray={dash}
        strokeLinecap="round"
        strokeLinejoin="round"
        fill="none"
      />
    );
  } else if (el.kind === "text" && !hideText) {
    const fs = el.fontSize ?? 20;
    const hasExplicitWidth = el.x2 > el.x + 12;
    const lines = wrapTextLines(el.text || "", hasExplicitWidth ? b.w : null, fs, el.fontFamily);
    body = (
      <text
        x={el.x}
        y={el.y + fs * 0.92}
        dominantBaseline="alphabetic"
        fontSize={fs}
        fontFamily={fontFamilyCss(el.fontFamily)}
        fill={strokeColor}
      >
        {lines.map((line, li) => (
          <tspan key={li} x={el.x} dy={li === 0 ? 0 : fs * 1.25}>
            {line || " "}
          </tspan>
        ))}
      </text>
    );
  }

  // Optional label inside rectangle/diamond/ellipse
  const hasShapeLabel =
    !hideText &&
    (el.kind === "rectangle" || el.kind === "diamond" || el.kind === "ellipse") &&
    Boolean(el.text?.trim());
  const fs = el.fontSize ?? 16;
  const labelLines = hasShapeLabel ? el.text.split("\n") : [];

  return (
    <g key={el.id || idx} data-element-kind={el.kind} opacity={opacity} transform={transform}>
      {bg !== "transparent" && (el.fillStyle === "hachure" || el.fillStyle === "cross-hatch") && (
        <defs>
          <pattern
            id={`${el.fillStyle === "hachure" ? hatchId : crossHatchId}-${idx}`}
            width="10"
            height="10"
            patternTransform="rotate(45 0 0)"
            patternUnits="userSpaceOnUse"
          >
            <line x1="0" y1="0" x2="0" y2="10" stroke={bg} strokeWidth="2.5" />
            {el.fillStyle === "cross-hatch" && <line x1="0" y1="0" x2="10" y2="0" stroke={bg} strokeWidth="2.5" />}
          </pattern>
        </defs>
      )}
      {body}
      {hasShapeLabel && (
        <text
          x={cx}
          y={cy - ((labelLines.length - 1) * fs * 1.25) / 2}
          textAnchor="middle"
          dominantBaseline="central"
          fontSize={fs}
          fontFamily={fontFamilyCss(el.fontFamily)}
          fill={strokeColor}
        >
          {labelLines.map((ln, li) => (
            <tspan key={li} x={cx} dy={li === 0 ? 0 : fs * 1.25}>
              {ln || " "}
            </tspan>
          ))}
        </text>
      )}
    </g>
  );
}

export function WhiteboardModule({
  module,
  workspaceId,
  projectId,
}: {
  module: HostedModule;
  workspaceId: string;
  projectId?: string;
}) {
  const boards = useMemo(
    () => host.whiteboards(workspaceId, module.installation_id, module.module_id, projectId),
    [workspaceId, module.installation_id, module.module_id, projectId]
  );
  const queryClient = useQueryClient();
  const gridId = useId();
  const hatchId = useId();
  const crossHatchId = useId();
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

  // Excalidraw Workspace State
  const [maximized, setMaximized] = useState(false);
  const [tool, setTool] = useState<ToolKind>("select");
  const [toolLocked, setToolLocked] = useState(false);
  const [style, setStyle] = useState<StyleState>(DEFAULT_STYLE);
  const [view, setView] = useState<ViewTransform>({ panX: 0, panY: 0, zoom: 1 });
  const [showGrid, setShowGrid] = useState(true);
  const [snapToGrid, setSnapToGrid] = useState(false);
  const [spacePressed, setSpacePressed] = useState(false);
  const [zoomInput, setZoomInput] = useState<string | null>(null);
  const [inspectorDismissed, setInspectorDismissed] = useState(false);
  const [hoverCursor, setHoverCursor] = useState<string | null>(null);

  // Selection, History, Clipboard, Inline Text
  const [selected, setSelected] = useState<number[]>([]);
  const [history, setHistory] = useState<WhiteboardElement[][]>([]);
  const [redoStack, setRedoStack] = useState<WhiteboardElement[][]>([]);
  const [clipboard, setClipboard] = useState<WhiteboardElement[]>([]);
  const [preview, setPreview] = useState<WhiteboardElement | null>(null);
  const [marqueeBox, setMarqueeBox] = useState<{ x: number; y: number; w: number; h: number } | null>(null);
  const [textInput, setTextInput] = useState(""); // quick-place text input for smoke.mjs compatibility
  const [inlineEdit, setInlineEdit] = useState<{
    index: number | null;
    isShapeLabel?: boolean;
    boxWidth?: number | null;
    wx: number;
    wy: number;
    value: string;
    fontSize: number;
    fontFamily: StyleState["fontFamily"];
    color: string;
  } | null>(null);

  const svgRef = useRef<SVGSVGElement | null>(null);
  const canvasAreaRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const textOpenedAtRef = useRef<number>(0);
  const interactionRef = useRef<Interaction | null>(null);

  const syncTextareaSize = useCallback(() => {
    const ta = textareaRef.current;
    if (!ta) return;
    if (inlineEdit?.boxWidth && inlineEdit.boxWidth > 20) {
      ta.style.width = `${Math.round(inlineEdit.boxWidth * view.zoom)}px`;
      ta.style.height = "auto";
      ta.style.height = `${Math.max(24, ta.scrollHeight)}px`;
    } else {
      ta.style.height = "auto";
      ta.style.width = "auto";
      ta.style.width = `${Math.max(32, ta.scrollWidth + 8)}px`;
      ta.style.height = `${Math.max(24, ta.scrollHeight)}px`;
    }
  }, [inlineEdit?.boxWidth, view.zoom]);

  useEffect(() => {
    if (!inlineEdit) return;
    textOpenedAtRef.current = performance.now();
    const raf = requestAnimationFrame(() => {
      const ta = textareaRef.current;
      if (!ta) return;
      ta.focus();
      if (inlineEdit.value) {
        ta.setSelectionRange(inlineEdit.value.length, inlineEdit.value.length);
      }
      syncTextareaSize();
    });
    return () => cancelAnimationFrame(raf);
  }, [inlineEdit?.index, inlineEdit?.wx, inlineEdit?.wy, syncTextareaSize]);

  const elements = draft?.data.elements ?? [];
  const canWrite = module.can_write && !busy;

  const commitElements = useCallback(
    (nextElements: WhiteboardElement[], pushHistory = true) => {
      if (!draft) return;
      if (pushHistory) {
        setHistory((h) => [...h.slice(-49), draft.data.elements]);
        setRedoStack([]);
      }
      setDraft({ ...draft, data: { ...draft.data, elements: nextElements } });
      setDirty(true);
      setStatus("");
    },
    [draft]
  );

  const undo = useCallback(() => {
    if (!draft || history.length === 0) return;
    const prev = history[history.length - 1];
    setHistory((h) => h.slice(0, -1));
    setRedoStack((r) => [...r, draft.data.elements]);
    setDraft({ ...draft, data: { ...draft.data, elements: prev } });
    setSelected([]);
    setDirty(true);
  }, [draft, history]);

  const redo = useCallback(() => {
    if (!draft || redoStack.length === 0) return;
    const next = redoStack[redoStack.length - 1];
    setRedoStack((r) => r.slice(0, -1));
    setHistory((h) => [...h, draft.data.elements]);
    setDraft({ ...draft, data: { ...draft.data, elements: next } });
    setSelected([]);
    setDirty(true);
  }, [draft, redoStack]);

  const clientToWorld = useCallback(
    (clientX: number, clientY: number, snap = false): Point => {
      const rect = svgRef.current?.getBoundingClientRect();
      if (!rect) return { x: 0, y: 0 };
      let wx = (clientX - rect.left - view.panX) / view.zoom;
      let wy = (clientY - rect.top - view.panY) / view.zoom;
      if (snap) {
        wx = Math.round(wx / SNAP_SIZE) * SNAP_SIZE;
        wy = Math.round(wy / SNAP_SIZE) * SNAP_SIZE;
      }
      return { x: Math.round(wx), y: Math.round(wy) };
    },
    [view]
  );

  const close = useCallback(() => {
    setDraft(null);
    setDirty(false);
    setClosing(false);
    setMaximized(false);
    setSelected([]);
    setHistory([]);
    setRedoStack([]);
    setInlineEdit(null);
    setError("");
    setStatus("");
  }, []);

  const open = async (item: RecordItem<Whiteboard>) => {
    setBusy(true);
    setError("");
    try {
      const saved = await boards.get(item.id);
      let loadedData = saved.data;
      // Restore local rich cache if backend only holds v0.3.0 fallback
      if (typeof window !== "undefined") {
        const cachedRaw = localStorage.getItem(`void_canvas_rich_${saved.id}`);
        if (cachedRaw) {
          try {
            const cached = JSON.parse(cachedRaw) as Whiteboard;
            if (cached.title === saved.data.title && cached.elements.length >= saved.data.elements.length) {
              loadedData = cached;
            }
          } catch {
            // ignore
          }
        }
      }
      setDraft({ id: saved.id, data: loadedData });
      setView({
        panX: loadedData.appState?.scrollX ?? 0,
        panY: loadedData.appState?.scrollY ?? 0,
        zoom: loadedData.appState?.zoom ?? 1,
      });
      setShowGrid(loadedData.appState?.gridEnabled ?? true);
      setSelected([]);
      setHistory([]);
      setRedoStack([]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not open whiteboard.");
    } finally {
      setBusy(false);
    }
  };

  const openedRecord = useRef("");
  useEffect(() => {
    const id = new URLSearchParams(window.location.search).get("record");
    if (!id || draft || busy || openedRecord.current === id) return;
    const record = list.data?.find(item => item.id === id);
    if (record) {
      openedRecord.current = id;
      void open(record);
    }
  }, [list.data, draft, busy]);

  const save = useCallback(async () => {
    if (!draft || !module.can_write || !draft.data.title.trim() || !dirty) return;
    setBusy(true);
    setError("");
    try {
      const payload: Whiteboard = {
        ...draft.data,
        title: draft.data.title.trim(),
        appState: {
          viewBackgroundColor: "#080809",
          scrollX: Math.round(view.panX),
          scrollY: Math.round(view.panY),
          zoom: Number(view.zoom.toFixed(2)),
          gridEnabled: showGrid,
        },
      };
      let saved: RecordItem<Whiteboard>;
      try {
        saved = draft.id ? await boards.replace(draft.id, payload) : await boards.create(payload);
        if (typeof window !== "undefined") {
          localStorage.removeItem(`void_canvas_rich_${saved.id}`);
        }
      } catch (err) {
        const msg = err instanceof Error ? err.message : "";
        // Graceful fallback if installation still uses v0.3.0 strict schema
        if (msg.toLowerCase().includes("schema") || msg.includes("422") || msg.includes("additionalProperties")) {
          const v3 = toLegacyV3Whiteboard(payload);
          saved = draft.id ? await boards.replace(draft.id, v3) : await boards.create(v3);
          if (typeof window !== "undefined") {
            localStorage.setItem(`void_canvas_rich_${saved.id}`, JSON.stringify(payload));
          }
          setDraft({ id: saved.id, data: payload });
          setDirty(false);
          setStatus("Whiteboard saved (v0.3.0 compatible + local rich cache).");
          await queryClient.invalidateQueries({ queryKey: key });
          return;
        }
        throw err;
      }
      setDraft({ id: saved.id, data: saved.data });
      setDirty(false);
      setStatus("Whiteboard saved.");
      await queryClient.invalidateQueries({ queryKey: key });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save whiteboard.");
    } finally {
      setBusy(false);
    }
  }, [boards, dirty, draft, key, module.can_write, queryClient, showGrid, view]);

  const deleteSelected = useCallback(() => {
    if (!draft || !canWrite || selected.length === 0) return;
    const selSet = new Set(selected);
    const next = draft.data.elements.filter((el, i) => !selSet.has(i) || el.locked);
    if (next.length !== draft.data.elements.length) {
      commitElements(next);
      setSelected([]);
    }
  }, [canWrite, commitElements, draft, selected]);

  const duplicateSelected = useCallback(() => {
    if (!draft || !canWrite || selected.length === 0) return;
    const clones = selected
      .map((i) => draft.data.elements[i])
      .filter(Boolean)
      .map((el) => ({ ...moveElement(el, 24, 24), id: makeElementId(), locked: false }));
    const available = MAX_ELEMENTS - draft.data.elements.length;
    if (available <= 0) return;
    const toAdd = clones.slice(0, available);
    const startIdx = draft.data.elements.length;
    commitElements([...draft.data.elements, ...toAdd]);
    setSelected(toAdd.map((_, idx) => startIdx + idx));
  }, [canWrite, commitElements, draft, selected]);

  const reorderSelected = (dir: "front" | "forward" | "backward" | "back") => {
    if (!draft || !canWrite || selected.length === 0) return;
    const selSet = new Set(selected);
    const picked = draft.data.elements.filter((_, i) => selSet.has(i));
    const rest = draft.data.elements.filter((_, i) => !selSet.has(i));
    let next: WhiteboardElement[];
    let nextSel: number[];
    if (dir === "front") {
      next = [...rest, ...picked];
      nextSel = picked.map((_, idx) => rest.length + idx);
    } else if (dir === "back") {
      next = [...picked, ...rest];
      nextSel = picked.map((_, idx) => idx);
    } else if (dir === "forward") {
      next = [...draft.data.elements];
      const sorted = [...selected].sort((a, b) => b - a);
      const mapped = new Map<number, number>();
      for (const i of sorted) {
        if (i < next.length - 1 && !selSet.has(i + 1)) {
          [next[i], next[i + 1]] = [next[i + 1], next[i]];
          mapped.set(i, i + 1);
        } else {
          mapped.set(i, i);
        }
      }
      nextSel = selected.map((i) => mapped.get(i) ?? i);
    } else {
      next = [...draft.data.elements];
      const sorted = [...selected].sort((a, b) => a - b);
      const mapped = new Map<number, number>();
      for (const i of sorted) {
        if (i > 0 && !selSet.has(i - 1)) {
          [next[i], next[i - 1]] = [next[i - 1], next[i]];
          mapped.set(i, i - 1);
        } else {
          mapped.set(i, i);
        }
      }
      nextSel = selected.map((i) => mapped.get(i) ?? i);
    }
    commitElements(next);
    setSelected(nextSel);
  };

  const updateSelectedStyle = (patch: Partial<StyleState>) => {
    setStyle((prev) => ({ ...prev, ...patch }));
    if (!draft || !canWrite || selected.length === 0) return;
    const selSet = new Set(selected);
    const next = draft.data.elements.map((el, i) => (selSet.has(i) ? { ...el, ...patch } : el));
    commitElements(next);
  };

  const commitInlineText = () => {
    if (!inlineEdit || !draft) return;
    const rawVal = inlineEdit.value;
    if (inlineEdit.index !== null) {
      const targetEl = draft.data.elements[inlineEdit.index];
      if (targetEl?.kind === "text" && !rawVal.trim()) {
        // Excalidraw removes empty standalone text elements on commit
        commitElements(draft.data.elements.filter((_, i) => i !== inlineEdit.index));
        setSelected([]);
      } else {
        const measured =
          targetEl?.kind === "text"
            ? measureTextBounds(rawVal, inlineEdit.fontSize, inlineEdit.fontFamily, inlineEdit.boxWidth)
            : null;
        const next = draft.data.elements.map((el, i) =>
          i === inlineEdit.index
            ? {
                ...el,
                text: rawVal,
                ...(measured ? { x2: el.x + measured.w, y2: el.y + measured.h } : {}),
                fontSize: inlineEdit.fontSize,
                fontFamily: inlineEdit.fontFamily,
                strokeColor: inlineEdit.color,
              }
            : el
        );
        commitElements(next);
      }
    } else if (rawVal.trim() && draft.data.elements.length < MAX_ELEMENTS) {
      const measured = measureTextBounds(rawVal, inlineEdit.fontSize, inlineEdit.fontFamily, inlineEdit.boxWidth);
      const newEl: WhiteboardElement = {
        id: makeElementId(),
        kind: "text",
        x: inlineEdit.wx,
        y: inlineEdit.wy,
        x2: inlineEdit.wx + measured.w,
        y2: inlineEdit.wy + measured.h,
        text: rawVal,
        strokeColor: inlineEdit.color,
        fontSize: inlineEdit.fontSize,
        fontFamily: inlineEdit.fontFamily,
        opacity: style.opacity,
      };
      const nextIdx = draft.data.elements.length;
      commitElements([...draft.data.elements, newEl]);
      if (!toolLocked) {
        setTool("select");
        setSelected([nextIdx]);
      }
    } else if (!toolLocked) {
      setTool("select");
    }
    setInlineEdit(null);
  };

  // Global keyboard shortcuts inside canvas
  useEffect(() => {
    if (!draft) return;
    const onKeyDown = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const inInput =
        target?.tagName === "INPUT" || target?.tagName === "TEXTAREA" || target?.isContentEditable;

      if (e.code === "Space" && !inInput) {
        e.preventDefault();
        setSpacePressed(true);
        return;
      }

      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        void save();
        return;
      }

      if ((e.metaKey || e.ctrlKey) && (e.key === "=" || e.key === "+" || e.key === "-" || e.key === "_" || e.key === "0")) {
        e.preventDefault();
        if (e.key === "0") {
          setView((v) => ({ ...v, zoom: 1 }));
        } else if (e.key === "-" || e.key === "_") {
          zoomAtPoint(view.zoom * 0.85);
        } else {
          zoomAtPoint(view.zoom * 1.15);
        }
        return;
      }

      if (inInput) return;

      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "z") {
        e.preventDefault();
        if (e.shiftKey) redo();
        else undo();
        return;
      }
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "y") {
        e.preventDefault();
        redo();
        return;
      }
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "d") {
        e.preventDefault();
        duplicateSelected();
        return;
      }
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "a") {
        e.preventDefault();
        setSelected(draft.data.elements.map((_, i) => i));
        setTool("select");
        return;
      }
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "c" && selected.length > 0) {
        e.preventDefault();
        setClipboard(selected.map((i) => draft.data.elements[i]).filter(Boolean));
        return;
      }
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "v" && clipboard.length > 0 && canWrite) {
        e.preventDefault();
        const available = MAX_ELEMENTS - draft.data.elements.length;
        if (available <= 0) return;
        const pasted = clipboard.slice(0, available).map((el) => ({
          ...moveElement(el, 28, 28),
          id: makeElementId(),
          locked: false,
        }));
        const start = draft.data.elements.length;
        commitElements([...draft.data.elements, ...pasted]);
        setSelected(pasted.map((_, i) => start + i));
        return;
      }

      if (e.key === "Backspace" || e.key === "Delete") {
        if (selected.length > 0) {
          e.preventDefault();
          deleteSelected();
        }
        return;
      }

      if (e.key === "Escape") {
        if (selected.length > 0) setSelected([]);
        else if (tool !== "select") setTool("select");
        else if (maximized) setMaximized(false);
        return;
      }

      if (e.altKey && e.key === "Enter") {
        e.preventDefault();
        setMaximized((m) => !m);
        return;
      }

      const k = e.key.toLowerCase();
      const map: Record<string, ToolKind> = {
        h: "hand",
        v: "select",
        "1": "select",
        r: "rectangle",
        "2": "rectangle",
        d: "diamond",
        "3": "diamond",
        o: "ellipse",
        "4": "ellipse",
        a: "arrow",
        "5": "arrow",
        l: "line",
        "6": "line",
        p: "freedraw",
        "7": "freedraw",
        t: "text",
        "8": "text",
        e: "eraser",
        "9": "eraser",
      };
      if (!e.metaKey && !e.ctrlKey && map[k]) {
        setTool(map[k]);
      } else if (!e.metaKey && !e.ctrlKey && k === "q") {
        setToolLocked((v) => !v);
      } else if (!e.metaKey && !e.ctrlKey && k === "g") {
        setShowGrid((g) => !g);
      }
    };

    const onKeyUp = (e: KeyboardEvent) => {
      if (e.code === "Space") setSpacePressed(false);
    };

    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
    };
  }, [
    canWrite,
    clipboard,
    commitElements,
    deleteSelected,
    draft,
    duplicateSelected,
    maximized,
    redo,
    save,
    selected,
    tool,
    undo,
  ]);

  const zoomAtPoint = (nextZoom: number, clientX?: number, clientY?: number) => {
    const clamped = Math.max(0.15, Math.min(4, nextZoom));
    const rect = svgRef.current?.getBoundingClientRect();
    if (!rect || clientX === undefined || clientY === undefined) {
      setView((v) => ({ ...v, zoom: clamped }));
      return;
    }
    const sx = clientX - rect.left;
    const sy = clientY - rect.top;
    setView((v) => {
      const wx = (sx - v.panX) / v.zoom;
      const wy = (sy - v.panY) / v.zoom;
      return {
        zoom: clamped,
        panX: sx - wx * clamped,
        panY: sy - wy * clamped,
      };
    });
  };

  const fitToScreen = () => {
    const rect = svgRef.current?.getBoundingClientRect();
    if (!rect || elements.length === 0) {
      setView({ panX: 0, panY: 0, zoom: 1 });
      return;
    }
    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    for (const el of elements) {
      const b = normalizeBounds(el);
      minX = Math.min(minX, b.x);
      minY = Math.min(minY, b.y);
      maxX = Math.max(maxX, b.x + b.w);
      maxY = Math.max(maxY, b.y + b.h);
    }
    const contentW = Math.max(100, maxX - minX);
    const contentH = Math.max(100, maxY - minY);
    const zoom = Math.max(0.2, Math.min(1.5, Math.min((rect.width - 160) / contentW, (rect.height - 160) / contentH)));
    setView({
      zoom,
      panX: rect.width / 2 - ((minX + maxX) / 2) * zoom,
      panY: rect.height / 2 - ((minY + maxY) / 2) * zoom,
    });
  };

  // Non-passive wheel & Safari gesture listeners so pinch/Ctrl+wheel ONLY zooms the canvas, never the page
  useEffect(() => {
    const area = canvasAreaRef.current;
    if (!draft || !area) return;

    const onWheel = (e: WheelEvent) => {
      // Allow normal vertical scrolling inside the left properties inspector
      const target = e.target as HTMLElement | null;
      if (target && target.closest("aside[aria-label='Element properties']") && !e.ctrlKey && !e.metaKey) {
        return;
      }
      e.preventDefault();
      if (e.ctrlKey || e.metaKey) {
        const factor = e.deltaY < 0 ? 1.1 : 0.9;
        const rect = svgRef.current?.getBoundingClientRect();
        if (!rect) return;
        const sx = e.clientX - rect.left;
        const sy = e.clientY - rect.top;
        setView((v) => {
          const nextZoom = Math.max(0.15, Math.min(4, v.zoom * factor));
          const wx = (sx - v.panX) / v.zoom;
          const wy = (sy - v.panY) / v.zoom;
          return {
            zoom: nextZoom,
            panX: sx - wx * nextZoom,
            panY: sy - wy * nextZoom,
          };
        });
      } else {
        setView((v) => ({ ...v, panX: v.panX - e.deltaX, panY: v.panY - e.deltaY }));
      }
    };

    const preventGesture = (e: Event) => {
      e.preventDefault();
    };

    area.addEventListener("wheel", onWheel, { passive: false });
    area.addEventListener("gesturestart", preventGesture, { passive: false });
    area.addEventListener("gesturechange", preventGesture, { passive: false });
    area.addEventListener("gestureend", preventGesture, { passive: false });
    return () => {
      area.removeEventListener("wheel", onWheel);
      area.removeEventListener("gesturestart", preventGesture);
      area.removeEventListener("gesturechange", preventGesture);
      area.removeEventListener("gestureend", preventGesture);
    };
  }, [draft]);

  const handlePointerDown = (e: ReactPointerEvent<SVGSVGElement>) => {
    if (!draft) return;
    if (inlineEdit) {
      commitInlineText();
      return;
    }

    // Middle mouse or Space+Drag or Hand tool => Pan
    if (e.button === 1 || spacePressed || tool === "hand") {
      e.currentTarget.setPointerCapture(e.pointerId);
      interactionRef.current = {
        mode: "pan",
        startClient: { x: e.clientX, y: e.clientY },
        origPan: { x: view.panX, y: view.panY },
      };
      return;
    }

    if (e.button !== 0 || !canWrite) return;
    const world = clientToWorld(e.clientX, e.clientY, snapToGrid);
    const exactWorld = clientToWorld(e.clientX, e.clientY, false);

    if (tool === "eraser") {
      e.currentTarget.setPointerCapture(e.pointerId);
      const hitIdx = [...elements].reverse().findIndex((el) => hitTestElement(el, exactWorld.x, exactWorld.y, 10 / view.zoom));
      const actualIdx = hitIdx === -1 ? -1 : elements.length - 1 - hitIdx;
      const erased = new Set<number>();
      if (actualIdx !== -1 && !elements[actualIdx].locked) erased.add(actualIdx);
      interactionRef.current = { mode: "erase", erased };
      return;
    }

    if (tool === "text") {
      e.preventDefault();
      if (textInput.trim() && elements.length < MAX_ELEMENTS) {
        const measured = measureTextBounds(textInput.trim(), style.fontSize, style.fontFamily);
        const el: WhiteboardElement = {
          id: makeElementId(),
          kind: "text",
          x: world.x,
          y: world.y,
          x2: world.x + measured.w,
          y2: world.y + measured.h,
          text: textInput.trim(),
          strokeColor: style.strokeColor,
          fontSize: style.fontSize,
          fontFamily: style.fontFamily,
          opacity: style.opacity,
        };
        const nextIdx = elements.length;
        commitElements([...elements, el]);
        setTextInput("");
        if (!toolLocked) {
          setTool("select");
          setSelected([nextIdx]);
        }
        return;
      }
      // If clicking directly on an existing text element, edit it in-place like Excalidraw
      const revIdx = [...elements]
        .reverse()
        .findIndex((el) => el.kind === "text" && hitTestElement(el, exactWorld.x, exactWorld.y, 8 / view.zoom));
      const existingIdx = revIdx === -1 ? -1 : elements.length - 1 - revIdx;
      if (existingIdx !== -1) {
        const existing = elements[existingIdx];
        const b = normalizeBounds(existing);
        setInlineEdit({
          index: existingIdx,
          isShapeLabel: false,
          boxWidth: existing.x2 > existing.x + 12 ? b.w : null,
          wx: existing.x,
          wy: existing.y,
          value: existing.text || "",
          fontSize: existing.fontSize ?? style.fontSize,
          fontFamily: existing.fontFamily ?? style.fontFamily,
          color: existing.strokeColor ?? style.strokeColor,
        });
        return;
      }
      // Allow click-and-drag with Text tool to create a fixed-width wrapped textbox, or single click for auto-width
      e.currentTarget.setPointerCapture(e.pointerId);
      interactionRef.current = { mode: "draw", startWorld: exactWorld, currentWorld: exactWorld };
      return;
    }

    if (tool === "select") {
      // 1. Check resize/rotate handles on single selected element
      if (selected.length === 1) {
        const idx = selected[0];
        const el = elements[idx];
        if (el && !el.locked) {
          const handle = hitTestHandle(el, exactWorld.x, exactWorld.y, view.zoom);
          if (handle === "rotate") {
            const b = normalizeBounds(el);
            const center = { x: b.x + b.w / 2, y: b.y + b.h / 2 };
            const startAngle = (Math.atan2(exactWorld.y - center.y, exactWorld.x - center.x) * 180) / Math.PI;
            e.currentTarget.setPointerCapture(e.pointerId);
            interactionRef.current = {
              mode: "rotate",
              center,
              startAngle,
              origAngle: el.angle ?? 0,
              index: idx,
            };
            return;
          }
          if (handle) {
            e.currentTarget.setPointerCapture(e.pointerId);
            setHoverCursor(cursorForHandle(handle));
            interactionRef.current = { mode: "resize", startWorld: world, handle, origEl: el, index: idx };
            return;
          }
        }
      }

      // 2. Hit test elements top-to-bottom
      const revIdx = [...elements]
        .reverse()
        .findIndex((el) => hitTestElement(el, exactWorld.x, exactWorld.y, 10 / view.zoom));
      const hitIdx = revIdx === -1 ? -1 : elements.length - 1 - revIdx;
      if (hitIdx !== -1) {
        let nextSel = selected;
        if (e.shiftKey) {
          nextSel = selected.includes(hitIdx) ? selected.filter((i) => i !== hitIdx) : [...selected, hitIdx];
        } else if (!selected.includes(hitIdx)) {
          nextSel = [hitIdx];
        }
        setSelected(nextSel);
        setInspectorDismissed(false);
        if (!elements[hitIdx].locked) {
          e.currentTarget.setPointerCapture(e.pointerId);
          setHoverCursor("move");
          interactionRef.current = {
            mode: "move",
            startWorld: world,
            origElements: elements,
            selectedIndices: nextSel,
          };
        }
        return;
      }

      // 3. Empty space => Deselect, close properties box, and start Marquee select
      if (!e.shiftKey) {
        setSelected([]);
        setInspectorDismissed(true);
      }
      e.currentTarget.setPointerCapture(e.pointerId);
      interactionRef.current = { mode: "marquee", startWorld: exactWorld, currentWorld: exactWorld };
      return;
    }

    if (elements.length >= MAX_ELEMENTS) return;

    if (tool === "freedraw") {
      e.currentTarget.setPointerCapture(e.pointerId);
      const pts = [exactWorld];
      interactionRef.current = { mode: "freedraw", points: pts };
      setPreview({
        kind: "freedraw",
        x: exactWorld.x,
        y: exactWorld.y,
        x2: exactWorld.x,
        y2: exactWorld.y,
        text: "",
        points: pts,
        ...style,
      });
      return;
    }

    // Shape / line / arrow
    e.currentTarget.setPointerCapture(e.pointerId);
    interactionRef.current = { mode: "draw", startWorld: world, currentWorld: world };
  };

  const handlePointerMove = (e: ReactPointerEvent<SVGSVGElement>) => {
    const act = interactionRef.current;
    if (!draft) return;

    if (!act) {
      if (tool === "select" && !spacePressed && canWrite) {
        const exact = clientToWorld(e.clientX, e.clientY, false);
        if (selected.length === 1) {
          const selEl = elements[selected[0]];
          if (selEl && !selEl.locked) {
            const h = hitTestHandle(selEl, exact.x, exact.y, view.zoom);
            if (h) {
              setHoverCursor(cursorForHandle(h));
              return;
            }
          }
        }
        const overEl = elements.some((el) => hitTestElement(el, exact.x, exact.y, 10 / view.zoom));
        setHoverCursor(overEl ? "move" : null);
      } else if (hoverCursor !== null) {
        setHoverCursor(null);
      }
      return;
    }

    if (act.mode === "pan") {
      setView((v) => ({
        ...v,
        panX: act.origPan.x + (e.clientX - act.startClient.x),
        panY: act.origPan.y + (e.clientY - act.startClient.y),
      }));
      return;
    }

    const world = clientToWorld(e.clientX, e.clientY, snapToGrid);
    const exactWorld = clientToWorld(e.clientX, e.clientY, false);

    if (act.mode === "erase") {
      const revIdx = [...elements]
        .reverse()
        .findIndex((el) => hitTestElement(el, exactWorld.x, exactWorld.y, 10 / view.zoom));
      const hitIdx = revIdx === -1 ? -1 : elements.length - 1 - revIdx;
      if (hitIdx !== -1 && !elements[hitIdx].locked) {
        act.erased.add(hitIdx);
      }
      return;
    }

    if (act.mode === "marquee") {
      act.currentWorld = exactWorld;
      const box = {
        x: Math.min(act.startWorld.x, exactWorld.x),
        y: Math.min(act.startWorld.y, exactWorld.y),
        w: Math.abs(exactWorld.x - act.startWorld.x),
        h: Math.abs(exactWorld.y - act.startWorld.y),
      };
      setMarqueeBox(box);
      const hits = elements.map((el, i) => (elementInMarquee(el, box) ? i : -1)).filter((i) => i !== -1);
      setSelected(hits);
      if (hits.length > 0) setInspectorDismissed(false);
      return;
    }

    if (act.mode === "move") {
      const dx = world.x - act.startWorld.x;
      const dy = world.y - act.startWorld.y;
      const selSet = new Set(act.selectedIndices);
      const next = act.origElements.map((el, i) => (selSet.has(i) && !el.locked ? moveElement(el, dx, dy) : el));
      setDraft({ ...draft, data: { ...draft.data, elements: next } });
      return;
    }

    if (act.mode === "resize") {
      const dx = world.x - act.startWorld.x;
      const dy = world.y - act.startWorld.y;
      const resized = applyResize(act.origEl, act.handle, dx, dy, e.shiftKey);
      const next = draft.data.elements.map((el, i) => (i === act.index ? resized : el));
      setDraft({ ...draft, data: { ...draft.data, elements: next } });
      return;
    }

    if (act.mode === "rotate") {
      const curAngle = (Math.atan2(exactWorld.y - act.center.y, exactWorld.x - act.center.x) * 180) / Math.PI;
      let nextAngle = Math.round(act.origAngle + (curAngle - act.startAngle));
      if (e.shiftKey) nextAngle = Math.round(nextAngle / 15) * 15;
      const next = draft.data.elements.map((el, i) => (i === act.index ? { ...el, angle: nextAngle } : el));
      setDraft({ ...draft, data: { ...draft.data, elements: next } });
      return;
    }

    if (act.mode === "freedraw") {
      const last = act.points[act.points.length - 1];
      if (Math.hypot(exactWorld.x - last.x, exactWorld.y - last.y) >= 2) {
        act.points.push(exactWorld);
        setPreview({
          kind: "freedraw",
          x: act.points[0].x,
          y: act.points[0].y,
          x2: exactWorld.x,
          y2: exactWorld.y,
          text: "",
          points: [...act.points],
          ...style,
        });
      }
      return;
    }

    if (act.mode === "draw") {
      let ex = world.x;
      let ey = world.y;
      if (e.shiftKey && (tool === "rectangle" || tool === "diamond" || tool === "ellipse")) {
        const size = Math.max(Math.abs(ex - act.startWorld.x), Math.abs(ey - act.startWorld.y));
        ex = act.startWorld.x + Math.sign(ex - act.startWorld.x || 1) * size;
        ey = act.startWorld.y + Math.sign(ey - act.startWorld.y || 1) * size;
      }
      act.currentWorld = { x: ex, y: ey };
      setPreview({
        kind: tool as WhiteboardElement["kind"],
        x: act.startWorld.x,
        y: act.startWorld.y,
        x2: ex,
        y2: ey,
        text: "",
        ...style,
      });
    }
  };

  const handlePointerUp = () => {
    const act = interactionRef.current;
    interactionRef.current = null;
    setMarqueeBox(null);
    setPreview(null);
    if (!act || !draft) return;

    if (act.mode === "erase" && act.erased.size > 0) {
      commitElements(elements.filter((_, i) => !act.erased.has(i)));
      setSelected([]);
      return;
    }

    if (act.mode === "move") {
      if (act.origElements !== draft.data.elements) {
        setHistory((h) => [...h.slice(-49), act.origElements]);
        setRedoStack([]);
        setDirty(true);
        setStatus("");
      }
      return;
    }

    if (act.mode === "resize" || act.mode === "rotate") {
      const prevArr = draft.data.elements.map((el, i) =>
        i === act.index ? (act.mode === "resize" ? act.origEl : { ...el, angle: act.origAngle }) : el
      );
      setHistory((h) => [...h.slice(-49), prevArr]);
      setRedoStack([]);
      setDirty(true);
      setStatus("");
      return;
    }

    if (act.mode === "freedraw" && act.points.length >= 2) {
      const xs = act.points.map((p) => p.x);
      const ys = act.points.map((p) => p.y);
      const newEl: WhiteboardElement = {
        id: makeElementId(),
        kind: "freedraw",
        x: Math.min(...xs),
        y: Math.min(...ys),
        x2: Math.max(...xs),
        y2: Math.max(...ys),
        text: "",
        points: act.points,
        ...style,
      };
      const idx = elements.length;
      commitElements([...elements, newEl]);
      if (!toolLocked) {
        setTool("select");
        setSelected([idx]);
      }
      return;
    }

    if (act.mode === "draw") {
      if (tool === "text") {
        const dragW = Math.abs(act.currentWorld.x - act.startWorld.x);
        const wx = Math.min(act.startWorld.x, act.currentWorld.x);
        const wy = Math.min(act.startWorld.y, act.currentWorld.y);
        setInlineEdit({
          index: null,
          isShapeLabel: false,
          boxWidth: dragW >= 24 ? Math.round(dragW) : null,
          wx,
          wy,
          value: "",
          fontSize: style.fontSize,
          fontFamily: style.fontFamily,
          color: style.strokeColor,
        });
        return;
      }
      const click = Math.hypot(act.currentWorld.x - act.startWorld.x, act.currentWorld.y - act.startWorld.y) < 5;
      const newEl: WhiteboardElement = {
        id: makeElementId(),
        kind: tool as WhiteboardElement["kind"],
        x: act.startWorld.x,
        y: act.startWorld.y,
        x2: click ? act.startWorld.x + 120 : act.currentWorld.x,
        y2: click && tool !== "line" && tool !== "arrow" ? act.startWorld.y + 72 : act.currentWorld.y,
        text: "",
        ...style,
      };
      const idx = elements.length;
      commitElements([...elements, newEl]);
      if (!toolLocked) {
        setTool("select");
        setSelected([idx]);
      }
    }
  };

  const handleDoubleClick = (e: ReactPointerEvent<SVGSVGElement>) => {
    if (!draft || !canWrite) return;
    const exact = clientToWorld(e.clientX, e.clientY, false);
    const revIdx = [...elements]
      .reverse()
      .findIndex((el) => hitTestElement(el, exact.x, exact.y, 10 / view.zoom));
    const idx = revIdx === -1 ? -1 : elements.length - 1 - revIdx;
    if (idx === -1) return;
    const el = elements[idx];
    if (el.kind === "text" || el.kind === "rectangle" || el.kind === "diamond" || el.kind === "ellipse") {
      const b = normalizeBounds(el);
      const isShape = el.kind !== "text";
      setInlineEdit({
        index: idx,
        isShapeLabel: isShape,
        boxWidth: isShape ? Math.max(40, b.w - 16) : el.x2 > el.x + 12 ? b.w : null,
        wx: isShape ? b.x + b.w / 2 : el.x,
        wy: isShape ? b.y + b.h / 2 : el.y,
        value: el.text || "",
        fontSize: el.fontSize ?? (isShape ? 16 : style.fontSize),
        fontFamily: el.fontFamily ?? style.fontFamily,
        color: el.strokeColor ?? style.strokeColor,
      });
    }
  };

  const exportSvg = () => {
    if (!svgRef.current || !draft) return;
    const clone = svgRef.current.cloneNode(true) as SVGSVGElement;
    clone.querySelectorAll("[data-editor-overlay='1']").forEach((n) => n.remove());
    const xml = new XMLSerializer().serializeToString(clone);
    const blob = new Blob([xml], { type: "image/svg+xml;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${(draft.data.title || "whiteboard").replace(/\s+/g, "-").toLowerCase()}.svg`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const exportPng = () => {
    if (!svgRef.current || !draft) return;
    const clone = svgRef.current.cloneNode(true) as SVGSVGElement;
    clone.querySelectorAll("[data-editor-overlay='1']").forEach((n) => n.remove());
    const rect = svgRef.current.getBoundingClientRect();
    clone.setAttribute("width", String(rect.width || 1200));
    clone.setAttribute("height", String(rect.height || 800));
    const xml = new XMLSerializer().serializeToString(clone);
    const img = new Image();
    img.onload = () => {
      const canvas = document.createElement("canvas");
      canvas.width = (rect.width || 1200) * 2;
      canvas.height = (rect.height || 800) * 2;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.fillStyle = "#080809";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.scale(2, 2);
      ctx.drawImage(img, 0, 0);
      canvas.toBlob((blob) => {
        if (!blob) return;
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `${(draft.data.title || "whiteboard").replace(/\s+/g, "-").toLowerCase()}.png`;
        a.click();
        URL.revokeObjectURL(url);
      }, "image/png");
    };
    img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(xml)}`;
  };

  const exportJson = () => {
    if (!draft) return;
    const blob = new Blob([JSON.stringify({ type: "orbit.canvas", version: 2, ...draft.data }, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${(draft.data.title || "whiteboard").replace(/\s+/g, "-").toLowerCase()}.orbitcanvas.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const activeStyle: StyleState =
    selected.length === 1 && elements[selected[0]]
      ? {
          strokeColor: elements[selected[0]].strokeColor ?? style.strokeColor,
          backgroundColor: elements[selected[0]].backgroundColor ?? style.backgroundColor,
          fillStyle: elements[selected[0]].fillStyle ?? style.fillStyle,
          strokeWidth: elements[selected[0]].strokeWidth ?? style.strokeWidth,
          strokeStyle: elements[selected[0]].strokeStyle ?? style.strokeStyle,
          roughness: elements[selected[0]].roughness ?? style.roughness,
          opacity: elements[selected[0]].opacity ?? style.opacity,
          fontSize: elements[selected[0]].fontSize ?? style.fontSize,
          fontFamily: elements[selected[0]].fontFamily ?? style.fontFamily,
          roundness: elements[selected[0]].roundness ?? style.roundness,
        }
      : style;

  const showInspector =
    canWrite &&
    !inspectorDismissed &&
    (selected.length > 0 || (tool !== "select" && tool !== "hand" && tool !== "eraser"));

  // List view when no board is open
  if (!draft) {
    return (
      <section aria-label={module.title} className="min-w-0 p-4 sm:p-6 space-y-4">
        <header className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-semibold tracking-tight text-text-primary">{module.title}</h2>
          {module.can_write && list.isSuccess && (
            <Button
              size="sm"
              disabled={busy}
              onClick={() => {
                setDraft({ data: { title: "", elements: [] } });
                setView({ panX: 0, panY: 0, zoom: 1 });
                setSelected([]);
                setHistory([]);
                setRedoStack([]);
                setDirty(true);
                setError("");
              }}
            >
              New whiteboard
            </Button>
          )}
        </header>
        {(error || list.isError) && (
          <p role="alert" className="text-sm text-semantic-danger">
            {error || list.error?.message}
          </p>
        )}
        <div className="divide-y divide-border-primary rounded-[8px] border border-border-primary bg-surface-primary overflow-hidden">
          {list.isPending && (
            <p role="status" className="p-4 text-sm text-text-secondary">
              Loading whiteboards…
            </p>
          )}
          {list.isSuccess && list.data.length === 0 && (
            <p className="p-4 text-sm text-text-secondary">No whiteboards yet.</p>
          )}
          {list.data?.map((item) => (
            <div key={item.id} className="flex items-center justify-between gap-3 px-4 py-3 hover:bg-surface-hover/50">
              <div className="min-w-0">
                <span className="block break-words text-sm font-medium text-text-primary">{item.data.title}</span>
                <span className="text-[11px] font-mono text-text-muted">
                  {item.data.elements.length} element{item.data.elements.length === 1 ? "" : "s"}
                </span>
              </div>
              <Button
                variant="secondary"
                size="sm"
                disabled={busy}
                onClick={() => void open(item)}
                aria-label={`Open ${item.data.title}`}
              >
                Open
              </Button>
            </div>
          ))}
        </div>
      </section>
    );
  }

  const gridStep = SNAP_SIZE * view.zoom;

  return (
    <section
      aria-label={module.title}
      className={
        maximized
          ? "fixed inset-0 z-50 flex flex-col bg-canvas overflow-hidden"
          : `relative flex flex-col bg-canvas overflow-hidden ${projectId ? "h-[700px] border border-border-primary rounded-[8px]" : "min-h-0 flex-1"}`
      }
    >
      {/* Top Document Bar */}
      <div className="flex min-h-11 shrink-0 flex-wrap items-center justify-between gap-2 border-b border-border-primary bg-surface-primary px-2 py-1.5 sm:px-3 z-40">
        <div className="flex items-center gap-1.5 sm:gap-2 min-w-0">
          {draft.id && module.lattice_enabled && <RecordLinks key={draft.id} workspace={workspaceId} id={draft.id}/>}
          <label className="flex items-center gap-2 text-xs text-text-secondary">
            <span className="sr-only">Whiteboard title</span>
            <input
              aria-label="Whiteboard title"
              placeholder="Untitled whiteboard"
              className={`${field} w-32 sm:w-56 font-medium`}
              maxLength={100}
              disabled={busy}
              readOnly={!module.can_write}
              value={draft.data.title}
              onChange={(e) => {
                setDraft({ ...draft, data: { ...draft.data, title: e.target.value } });
                setDirty(true);
                setStatus("");
              }}
            />
          </label>
          {module.can_write && (
            <Button
              size="sm"
              disabled={busy || !dirty || !draft.data.title.trim()}
              onClick={() => void save()}
            >
              Save whiteboard
            </Button>
          )}
          <span role="status" className="hidden md:inline text-[11px] font-mono text-text-muted">
            {error ? (
              <span className="text-semantic-danger">{error}</span>
            ) : (
              status || (dirty ? "Unsaved changes" : "Saved")
            )}
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setShowGrid((g) => !g)}
            aria-pressed={showGrid}
            aria-label="Toggle grid"
            title="Toggle background dotted grid (G)"
            className={`inline-flex items-center gap-1 px-2 py-1 rounded-[6px] border text-[11px] font-mono transition-colors ${
              showGrid
                ? "border-border-strong bg-surface-hover text-text-primary"
                : "border-border-primary bg-surface-secondary text-text-muted hover:text-text-primary"
            }`}
          >
            <Grid3X3 className="size-3.5" />
            <span className="hidden sm:inline">Grid</span>
          </button>
          <button
            type="button"
            onClick={() => setSnapToGrid((s) => !s)}
            title="Snap to grid"
            className={`p-1.5 rounded-[6px] border text-xs transition-colors ${
              snapToGrid
                ? "border-border-strong bg-surface-hover text-text-primary"
                : "border-transparent text-text-muted hover:text-text-primary"
            }`}
          >
            <Magnet className="size-3.5" />
          </button>
          <button
            type="button"
            onClick={exportPng}
            title="Export PNG"
            className="inline-flex items-center gap-1 px-2 py-1 rounded-[6px] border border-border-primary bg-surface-secondary text-[11px] font-mono text-text-secondary hover:text-text-primary"
          >
            <Download className="size-3" />
            <span>PNG</span>
          </button>
          <button
            type="button"
            onClick={exportSvg}
            title="Export SVG"
            className="hidden sm:inline-flex items-center gap-1 px-2 py-1 rounded-[6px] border border-border-primary bg-surface-secondary text-[11px] font-mono text-text-secondary hover:text-text-primary"
          >
            <span>SVG</span>
          </button>
          <button
            type="button"
            onClick={exportJson}
            title="Export .orbitcanvas.json"
            className="hidden sm:inline-flex items-center gap-1 px-2 py-1 rounded-[6px] border border-border-primary bg-surface-secondary text-[11px] font-mono text-text-secondary hover:text-text-primary"
          >
            <span>JSON</span>
          </button>
          <button
            type="button"
            onClick={() => setMaximized((m) => !m)}
            aria-label={maximized ? "Minimize canvas" : "Maximize canvas"}
            title={maximized ? "Minimize (Esc / Alt+Enter)" : "Maximize full screen (Alt+Enter)"}
            className="inline-flex items-center gap-1 px-2 py-1 rounded-[6px] border border-border-primary bg-surface-secondary text-[11px] font-mono text-text-primary hover:bg-surface-hover"
          >
            {maximized ? <Minimize2 className="size-3.5" /> : <Maximize2 className="size-3.5" />}
            <span className="hidden sm:inline">{maximized ? "Minimize" : "Maximize"}</span>
          </button>
          <Button
            size="sm"
            variant="secondary"
            disabled={busy}
            onClick={() => (dirty ? setClosing(true) : close())}
          >
            Close whiteboard
          </Button>
        </div>
      </div>

      {/* Main Canvas Area */}
      <div ref={canvasAreaRef} className="relative flex-1 min-h-0 overflow-hidden bg-canvas touch-none">
        {/* Floating Excalidraw Toolbar (Bottom slider on mobile, Top-Center on desktop) */}
        {module.can_write && (
          <div
            role="group"
            aria-label="Drawing tools"
            className="absolute bottom-2 left-2 right-2 md:bottom-auto md:top-3 md:left-1/2 md:right-auto md:-translate-x-1/2 z-20 flex items-center gap-0.5 rounded-[10px] border border-border-primary bg-surface-primary/95 backdrop-blur-md p-1 shadow-elevation-modal max-w-full md:max-w-[calc(100%-1.5rem)] overflow-x-auto snap-x touch-pan-x"
          >
            <button
              type="button"
              onClick={() => setToolLocked((v) => !v)}
              title="Keep selected tool active (Q)"
              aria-pressed={toolLocked}
              className={`shrink-0 snap-start p-1.5 rounded-[6px] transition-colors ${
                toolLocked ? "bg-surface-hover text-text-primary" : "text-text-muted hover:text-text-primary"
              }`}
            >
              {toolLocked ? <Lock className="size-3.5" /> : <Unlock className="size-3.5" />}
            </button>
            <div className="h-4 w-[1px] shrink-0 bg-border-subtle mx-0.5" />
            {TOOLS.map(({ kind, label, keyHint, icon: Icon }) => {
              const active = tool === kind;
              return (
                <button
                  key={kind}
                  type="button"
                  aria-label={label}
                  aria-pressed={active}
                  title={`${label} (${keyHint})`}
                  disabled={busy}
                  onClick={() => {
                    setTool(kind);
                    setInspectorDismissed(false);
                  }}
                  className={`relative shrink-0 snap-start flex items-center justify-center p-2 rounded-[6px] transition-colors ${
                    active
                      ? "bg-text-primary text-canvas"
                      : "text-text-secondary hover:bg-surface-hover hover:text-text-primary"
                  }`}
                >
                  <Icon className="size-4" />
                  <span className="sr-only">{label}</span>
                  <span
                    className={`hidden md:inline absolute bottom-0.5 right-1 text-[8px] font-mono leading-none ${
                      active ? "text-canvas/70" : "text-text-muted"
                    }`}
                  >
                    {keyHint}
                  </span>
                </button>
              );
            })}
            <div className="hidden md:block h-4 w-[1px] shrink-0 bg-border-subtle mx-0.5" />
            <Button
              size="sm"
              variant="ghost"
              disabled={!canWrite || elements.length >= MAX_ELEMENTS}
              onClick={() => {
                const kind: WhiteboardElement["kind"] =
                  tool === "select" || tool === "hand" || tool === "eraser" || tool === "freedraw"
                    ? "rectangle"
                    : (tool as WhiteboardElement["kind"]);
                const cx = Math.round((420 - view.panX) / view.zoom + (elements.length % 5) * 16);
                const cy = Math.round((245 - view.panY) / view.zoom + (elements.length % 5) * 16);
                const nextIdx = elements.length;
                commitElements([
                  ...elements,
                  {
                    id: makeElementId(),
                    kind,
                    x: cx,
                    y: cy,
                    x2: cx + 120,
                    y2: kind === "line" || kind === "arrow" ? cy : cy + 72,
                    text: kind === "text" ? textInput.trim() || "Text" : "",
                    ...style,
                  },
                ]);
                if (!toolLocked) {
                  setTool("select");
                  setSelected([nextIdx]);
                }
              }}
              className="hidden md:inline-flex text-[11px] h-7 px-2 whitespace-nowrap"
            >
              Place at center
            </Button>
            <Button
              size="sm"
              variant="ghost"
              disabled={!canWrite || elements.length === 0}
              onClick={() => commitElements(elements.slice(0, -1))}
              className="hidden md:inline-flex text-[11px] h-7 px-2 whitespace-nowrap"
            >
              Remove last
            </Button>
          </div>
        )}

        {/* Optional Quick Text Input for keyboard/smoke test parity */}
        {module.can_write && tool === "text" && (
          <div className="absolute top-2 md:top-16 left-1/2 -translate-x-1/2 z-10 flex items-center gap-2 rounded-[8px] border border-border-primary bg-surface-primary/95 px-2.5 py-1.5 shadow-lg">
            <label className="flex items-center gap-2 text-[11px] text-text-secondary">
              <span>Text to place</span>
              <input
                className={`${field} w-44`}
                maxLength={500}
                placeholder="Click board or type here..."
                value={textInput}
                onChange={(e) => setTextInput(e.target.value)}
              />
            </label>
          </div>
        )}

        {/* Floating Properties / Inspector Panel */}
        {showInspector && (
          <aside
            aria-label="Element properties"
            className="absolute top-2 left-2 right-2 max-h-[44vh] md:top-16 md:left-3 md:right-auto md:w-52 md:max-h-[calc(100%-5.5rem)] z-20 overflow-y-auto rounded-[10px] border border-border-primary bg-surface-primary/95 backdrop-blur-md p-3 space-y-3 shadow-elevation-modal text-xs"
          >
            <div className="flex items-center justify-between border-b border-border-subtle pb-1.5">
              <span className="text-[10px] font-mono uppercase tracking-wider text-text-secondary">Properties</span>
              <button
                type="button"
                aria-label="Close properties"
                onClick={() => setInspectorDismissed(true)}
                className="p-0.5 rounded text-text-muted hover:text-text-primary hover:bg-surface-hover"
              >
                <X className="size-3.5" />
              </button>
            </div>
            {/* Stroke Color */}
            <div className="space-y-1.5">
              <div className="text-[10px] font-mono uppercase tracking-wider text-text-muted">Stroke</div>
              <div className="flex flex-wrap items-center gap-1">
                {STROKE_PALETTE.map((c) => (
                  <button
                    key={c}
                    type="button"
                    aria-label={`Stroke color ${c}`}
                    onClick={() => updateSelectedStyle({ strokeColor: c })}
                    style={{ backgroundColor: c }}
                    className={`size-4 rounded-[4px] border ${
                      activeStyle.strokeColor === c ? "border-white ring-1 ring-white" : "border-border-strong"
                    }`}
                  />
                ))}
                <input
                  type="color"
                  aria-label="Custom stroke color"
                  value={activeStyle.strokeColor}
                  onChange={(e) => updateSelectedStyle({ strokeColor: e.target.value })}
                  className="size-5 cursor-pointer rounded border border-border-primary bg-transparent p-0"
                />
              </div>
            </div>

            {/* Background Fill */}
            <div className="space-y-1.5">
              <div className="text-[10px] font-mono uppercase tracking-wider text-text-muted">Background</div>
              <div className="flex flex-wrap items-center gap-1">
                {FILL_PALETTE.map((c) => (
                  <button
                    key={c}
                    type="button"
                    aria-label={`Fill color ${c}`}
                    onClick={() => updateSelectedStyle({ backgroundColor: c })}
                    style={
                      c === "transparent"
                        ? {
                            backgroundImage:
                              "linear-gradient(45deg, #272729 25%, transparent 25%), linear-gradient(-45deg, #272729 25%, transparent 25%)",
                            backgroundSize: "6px 6px",
                          }
                        : { backgroundColor: c }
                    }
                    className={`size-4 rounded-[4px] border ${
                      activeStyle.backgroundColor === c ? "border-white ring-1 ring-white" : "border-border-strong"
                    }`}
                  />
                ))}
                <input
                  type="color"
                  aria-label="Custom fill color"
                  value={activeStyle.backgroundColor === "transparent" ? "#18181b" : activeStyle.backgroundColor}
                  onChange={(e) => updateSelectedStyle({ backgroundColor: e.target.value })}
                  className="size-5 cursor-pointer rounded border border-border-primary bg-transparent p-0"
                />
              </div>
            </div>

            {/* Fill Style */}
            <div className="space-y-1">
              <div className="text-[10px] font-mono uppercase tracking-wider text-text-muted">Fill</div>
              <div className="grid grid-cols-3 gap-1">
                {(["solid", "hachure", "cross-hatch"] as const).map((fs) => (
                  <button
                    key={fs}
                    type="button"
                    onClick={() => updateSelectedStyle({ fillStyle: fs })}
                    className={`py-1 rounded-[5px] border text-[10px] capitalize ${
                      activeStyle.fillStyle === fs
                        ? "border-border-strong bg-surface-hover text-text-primary"
                        : "border-border-subtle text-text-muted hover:text-text-primary"
                    }`}
                  >
                    {fs === "cross-hatch" ? "Cross" : fs}
                  </button>
                ))}
              </div>
            </div>

            {/* Stroke Width & Style */}
            <div className="grid grid-cols-2 gap-2">
              <div className="space-y-1">
                <div className="text-[10px] font-mono uppercase tracking-wider text-text-muted">Width</div>
                <div className="flex gap-1">
                  {[1, 2, 4].map((w) => (
                    <button
                      key={w}
                      type="button"
                      onClick={() => updateSelectedStyle({ strokeWidth: w })}
                      className={`flex-1 py-1 rounded-[5px] border text-[10px] font-mono ${
                        activeStyle.strokeWidth === w
                          ? "border-border-strong bg-surface-hover text-text-primary"
                          : "border-border-subtle text-text-muted"
                      }`}
                    >
                      {w}
                    </button>
                  ))}
                </div>
              </div>
              <div className="space-y-1">
                <div className="text-[10px] font-mono uppercase tracking-wider text-text-muted">Stroke</div>
                <div className="flex gap-1">
                  {(["solid", "dashed", "dotted"] as const).map((ss) => (
                    <button
                      key={ss}
                      type="button"
                      onClick={() => updateSelectedStyle({ strokeStyle: ss })}
                      className={`flex-1 py-1 rounded-[5px] border text-[10px] ${
                        activeStyle.strokeStyle === ss
                          ? "border-border-strong bg-surface-hover text-text-primary"
                          : "border-border-subtle text-text-muted"
                      }`}
                    >
                      {ss[0].toUpperCase()}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            {/* Sloppiness & Edges */}
            <div className="grid grid-cols-2 gap-2">
              <div className="space-y-1">
                <div className="text-[10px] font-mono uppercase tracking-wider text-text-muted">Style</div>
                <div className="flex gap-1">
                  {[
                    { v: 0, l: "0" },
                    { v: 1, l: "1" },
                    { v: 2, l: "2" },
                  ].map((r) => (
                    <button
                      key={r.v}
                      type="button"
                      title={`Sloppiness ${r.l}`}
                      onClick={() => updateSelectedStyle({ roughness: r.v })}
                      className={`flex-1 py-1 rounded-[5px] border text-[10px] font-mono ${
                        activeStyle.roughness === r.v
                          ? "border-border-strong bg-surface-hover text-text-primary"
                          : "border-border-subtle text-text-muted"
                      }`}
                    >
                      {r.l}
                    </button>
                  ))}
                </div>
              </div>
              <div className="space-y-1">
                <div className="text-[10px] font-mono uppercase tracking-wider text-text-muted">Edges</div>
                <div className="flex gap-1">
                  {[
                    { v: false, l: "Sq" },
                    { v: true, l: "Rd" },
                  ].map((rd) => (
                    <button
                      key={String(rd.v)}
                      type="button"
                      onClick={() => updateSelectedStyle({ roundness: rd.v })}
                      className={`flex-1 py-1 rounded-[5px] border text-[10px] font-mono ${
                        activeStyle.roundness === rd.v
                          ? "border-border-strong bg-surface-hover text-text-primary"
                          : "border-border-subtle text-text-muted"
                      }`}
                    >
                      {rd.l}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            {/* Typography */}
            <div className="space-y-1.5">
              <div className="text-[10px] font-mono uppercase tracking-wider text-text-muted">Text</div>
              <div className="grid grid-cols-4 gap-1">
                {[14, 20, 28, 36].map((fs) => (
                  <button
                    key={fs}
                    type="button"
                    onClick={() => updateSelectedStyle({ fontSize: fs })}
                    className={`py-1 rounded-[5px] border text-[10px] font-mono ${
                      activeStyle.fontSize === fs
                        ? "border-border-strong bg-surface-hover text-text-primary"
                        : "border-border-subtle text-text-muted"
                    }`}
                  >
                    {fs}
                  </button>
                ))}
              </div>
              <div className="grid grid-cols-3 gap-1">
                {(["hand", "sans", "mono"] as const).map((ff) => (
                  <button
                    key={ff}
                    type="button"
                    onClick={() => updateSelectedStyle({ fontFamily: ff })}
                    className={`py-1 rounded-[5px] border text-[10px] capitalize ${
                      activeStyle.fontFamily === ff
                        ? "border-border-strong bg-surface-hover text-text-primary"
                        : "border-border-subtle text-text-muted"
                    }`}
                  >
                    {ff}
                  </button>
                ))}
              </div>
            </div>

            {/* Opacity */}
            <div className="space-y-1">
              <div className="flex justify-between text-[10px] font-mono text-text-muted">
                <span>OPACITY</span>
                <span>{activeStyle.opacity}%</span>
              </div>
              <input
                type="range"
                min={10}
                max={100}
                step={5}
                value={activeStyle.opacity}
                onChange={(e) => updateSelectedStyle({ opacity: Number(e.target.value) })}
                className="w-full accent-text-primary"
              />
            </div>

            {/* Layering & Actions */}
            {selected.length > 0 && (
              <div className="space-y-1.5 pt-2 border-t border-border-subtle">
                <div className="text-[10px] font-mono uppercase tracking-wider text-text-muted">Actions</div>
                <div className="grid grid-cols-4 gap-1">
                  <button
                    type="button"
                    title="Send to back"
                    onClick={() => reorderSelected("back")}
                    className="p-1.5 rounded-[5px] border border-border-subtle text-text-secondary hover:bg-surface-hover hover:text-text-primary flex justify-center"
                  >
                    <ArrowDownToLine className="size-3.5" />
                  </button>
                  <button
                    type="button"
                    title="Send backward"
                    onClick={() => reorderSelected("backward")}
                    className="p-1.5 rounded-[5px] border border-border-subtle text-text-secondary hover:bg-surface-hover hover:text-text-primary flex justify-center"
                  >
                    <ArrowDown className="size-3.5" />
                  </button>
                  <button
                    type="button"
                    title="Bring forward"
                    onClick={() => reorderSelected("forward")}
                    className="p-1.5 rounded-[5px] border border-border-subtle text-text-secondary hover:bg-surface-hover hover:text-text-primary flex justify-center"
                  >
                    <ArrowUp className="size-3.5" />
                  </button>
                  <button
                    type="button"
                    title="Bring to front"
                    onClick={() => reorderSelected("front")}
                    className="p-1.5 rounded-[5px] border border-border-subtle text-text-secondary hover:bg-surface-hover hover:text-text-primary flex justify-center"
                  >
                    <ArrowUpToLine className="size-3.5" />
                  </button>
                </div>
                <div className="flex gap-1">
                  <button
                    type="button"
                    onClick={duplicateSelected}
                    title="Duplicate (Cmd+D)"
                    className="flex-1 py-1 px-2 rounded-[5px] border border-border-subtle text-text-secondary hover:bg-surface-hover hover:text-text-primary inline-flex items-center justify-center gap-1 text-[10px]"
                  >
                    <Copy className="size-3" /> Dup
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      const selSet = new Set(selected);
                      const allLocked = selected.every((i) => elements[i]?.locked);
                      commitElements(
                        elements.map((el, i) => (selSet.has(i) ? { ...el, locked: !allLocked } : el))
                      );
                    }}
                    title="Toggle lock"
                    className="py-1 px-2 rounded-[5px] border border-border-subtle text-text-secondary hover:bg-surface-hover hover:text-text-primary"
                  >
                    <Lock className="size-3" />
                  </button>
                  <button
                    type="button"
                    onClick={deleteSelected}
                    title="Delete (Backspace)"
                    className="py-1 px-2 rounded-[5px] border border-border-subtle text-semantic-danger hover:bg-semantic-danger/10"
                  >
                    <Trash2 className="size-3" />
                  </button>
                </div>
              </div>
            )}
          </aside>
        )}

        {/* Infinite Blackboard SVG */}
        <svg
          ref={svgRef}
          role="img"
          aria-label="Whiteboard drawing"
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onDoubleClick={handleDoubleClick}
          onLostPointerCapture={handlePointerUp}
          style={{
            cursor:
              spacePressed || tool === "hand"
                ? undefined
                : hoverCursor || (tool === "select" ? "default" : tool === "text" ? "text" : "crosshair"),
          }}
          className={`block h-full w-full select-none touch-none bg-canvas text-text-primary ${
            spacePressed || tool === "hand" ? "cursor-grab active:cursor-grabbing" : ""
          }`}
        >
          {showGrid && (
            <defs>
              <pattern
                id={gridId}
                x={((view.panX % gridStep) + gridStep) % gridStep}
                y={((view.panY % gridStep) + gridStep) % gridStep}
                width={gridStep}
                height={gridStep}
                patternUnits="userSpaceOnUse"
              >
                <circle cx="1" cy="1" r={Math.max(0.8, view.zoom)} fill="#272729" />
              </pattern>
            </defs>
          )}
          {showGrid && <rect width="100%" height="100%" fill={`url(#${gridId})`} aria-hidden />}

          <g transform={`translate(${view.panX}, ${view.panY}) scale(${view.zoom})`}>
            {elements.map((el, idx) =>
              renderElementSvg(el, idx, hatchId, crossHatchId, inlineEdit?.index === idx)
            )}
            {preview && preview.kind === "text" ? (
              <rect
                x={Math.min(preview.x, preview.x2)}
                y={Math.min(preview.y, preview.y2)}
                width={Math.max(24, Math.abs(preview.x2 - preview.x))}
                height={Math.max(28, Math.abs(preview.y2 - preview.y))}
                fill="none"
                stroke="#6366f1"
                strokeWidth={1.25 / view.zoom}
                strokeDasharray={`${4 / view.zoom} ${3 / view.zoom}`}
              />
            ) : (
              preview && <g opacity={0.6}>{renderElementSvg(preview, 9999, hatchId, crossHatchId)}</g>
            )}

            {/* Selection Boxes & Resize/Rotate Handles */}
            <g data-editor-overlay="1">
              {selected.map((idx) => {
                const el = elements[idx];
                if (!el) return null;
                const b = normalizeBounds(el);
                const cx = b.x + b.w / 2;
                const cy = b.y + b.h / 2;
                const pad = 6 / view.zoom;
                const transform = el.angle ? `rotate(${el.angle} ${cx} ${cy})` : undefined;
                return (
                  <g key={`sel-${idx}`} transform={transform}>
                    <rect
                      x={b.x - pad}
                      y={b.y - pad}
                      width={b.w + pad * 2}
                      height={b.h + pad * 2}
                      fill="none"
                      stroke={el.locked ? "#f59e0b" : "#6366f1"}
                      strokeWidth={1.25 / view.zoom}
                      strokeDasharray={el.locked ? `${4 / view.zoom} ${3 / view.zoom}` : undefined}
                    />
                    {selected.length === 1 &&
                      !el.locked &&
                      getHandlePositions(el, view.zoom).map((h) => {
                        if (h.kind === "rotate") {
                          return (
                            <g key={h.kind}>
                              <line
                                x1={h.x}
                                y1={h.y + 16 / view.zoom}
                                x2={h.x}
                                y2={h.y}
                                stroke="#6366f1"
                                strokeWidth={1.25 / view.zoom}
                              />
                              <circle
                                cx={h.x}
                                cy={h.y}
                                r={4.5 / view.zoom}
                                fill="#080809"
                                stroke="#6366f1"
                                strokeWidth={1.5 / view.zoom}
                              />
                            </g>
                          );
                        }
                        const hs = 8 / view.zoom;
                        return (
                          <rect
                            key={h.kind}
                            x={h.x - hs / 2}
                            y={h.y - hs / 2}
                            width={hs}
                            height={hs}
                            rx={1.5 / view.zoom}
                            fill="#080809"
                            stroke="#6366f1"
                            strokeWidth={1.5 / view.zoom}
                          />
                        );
                      })}
                  </g>
                );
              })}

              {marqueeBox && (
                <rect
                  x={marqueeBox.x}
                  y={marqueeBox.y}
                  width={marqueeBox.w}
                  height={marqueeBox.h}
                  fill="rgba(99, 102, 241, 0.12)"
                  stroke="#6366f1"
                  strokeWidth={1 / view.zoom}
                />
              )}
            </g>
          </g>
        </svg>

        {/* Inline Excalidraw-style Transparent Auto-Resizing Textarea */}
        {inlineEdit && (
          <textarea
            ref={textareaRef}
            value={inlineEdit.value}
            rows={1}
            wrap={inlineEdit.boxWidth ? "soft" : "off"}
            onChange={(e) => {
              setInlineEdit({ ...inlineEdit, value: e.target.value });
              requestAnimationFrame(syncTextareaSize);
            }}
            onPointerDown={(e) => e.stopPropagation()}
            onBlur={() => {
              if (performance.now() - textOpenedAtRef.current < 160) {
                requestAnimationFrame(() => textareaRef.current?.focus());
                return;
              }
              commitInlineText();
            }}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                e.preventDefault();
                commitInlineText();
              } else if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
                e.preventDefault();
                commitInlineText();
              }
            }}
            style={{
              left: `${inlineEdit.wx * view.zoom + view.panX}px`,
              top: `${inlineEdit.wy * view.zoom + view.panY}px`,
              width: inlineEdit.boxWidth ? `${Math.round(inlineEdit.boxWidth * view.zoom)}px` : undefined,
              transform: inlineEdit.isShapeLabel ? "translate(-50%, -50%)" : undefined,
              textAlign: inlineEdit.isShapeLabel ? "center" : "left",
              fontSize: `${inlineEdit.fontSize * view.zoom}px`,
              fontFamily: fontFamilyCss(inlineEdit.fontFamily),
              color: inlineEdit.color,
              lineHeight: 1.25,
              whiteSpace: inlineEdit.boxWidth ? "pre-wrap" : "pre",
            }}
            className="absolute z-30 m-0 p-0 border border-dashed border-semantic-accent/40 bg-transparent outline-none resize-none overflow-hidden caret-white"
          />
        )}

        {/* Bottom-Left Zoom, Undo/Redo & Element Counter HUD */}
        <div className="absolute bottom-16 left-2 md:bottom-3 md:left-3 z-20 flex flex-wrap items-center gap-1.5 max-w-[calc(100%-1rem)]">
          <div className="flex items-center rounded-[8px] border border-border-primary bg-surface-primary/95 p-0.5 shadow-lg">
            <button
              type="button"
              aria-label="Zoom out"
              onClick={() => zoomAtPoint(view.zoom * 0.85)}
              className="p-1.5 text-text-secondary hover:text-text-primary"
            >
              <ZoomOut className="size-3.5" />
            </button>
            {zoomInput !== null ? (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const parsed = Number.parseFloat(zoomInput.replace("%", "").trim());
                  if (Number.isFinite(parsed) && parsed > 0) {
                    const rect = svgRef.current?.getBoundingClientRect();
                    zoomAtPoint(
                      parsed / 100,
                      rect ? rect.left + rect.width / 2 : undefined,
                      rect ? rect.top + rect.height / 2 : undefined
                    );
                  }
                  setZoomInput(null);
                }}
                className="flex items-center px-1"
              >
                <input
                  autoFocus
                  aria-label="Custom zoom percentage"
                  value={zoomInput}
                  onFocus={(e) => e.currentTarget.select()}
                  onChange={(e) => setZoomInput(e.target.value)}
                  onBlur={() => {
                    const parsed = Number.parseFloat(zoomInput.replace("%", "").trim());
                    if (Number.isFinite(parsed) && parsed > 0) {
                      const rect = svgRef.current?.getBoundingClientRect();
                      zoomAtPoint(
                        parsed / 100,
                        rect ? rect.left + rect.width / 2 : undefined,
                        rect ? rect.top + rect.height / 2 : undefined
                      );
                    }
                    setZoomInput(null);
                  }}
                  onKeyDown={(e) => {
                    if (e.key === "Escape") {
                      e.stopPropagation();
                      setZoomInput(null);
                    }
                  }}
                  className="w-12 rounded bg-canvas border border-border-strong px-1 py-0.5 text-center text-[11px] font-mono tabular-nums text-text-primary outline-none"
                />
                <span className="ml-0.5 text-[10px] font-mono text-text-muted">%</span>
              </form>
            ) : (
              <button
                type="button"
                onClick={() => setZoomInput(String(Math.round(view.zoom * 100)))}
                title="Click to enter custom zoom percentage (15%–400%)"
                className="px-2 py-1 text-[11px] font-mono tabular-nums text-text-primary hover:bg-surface-hover rounded"
              >
                {Math.round(view.zoom * 100)}%
              </button>
            )}
            <button
              type="button"
              aria-label="Zoom in"
              onClick={() => zoomAtPoint(view.zoom * 1.15)}
              className="p-1.5 text-text-secondary hover:text-text-primary"
            >
              <ZoomIn className="size-3.5" />
            </button>
            <button
              type="button"
              onClick={() => setView({ panX: 0, panY: 0, zoom: 1 })}
              title="Reset zoom & pan (100%)"
              className="px-1.5 py-1 text-[10px] font-mono text-text-secondary hover:text-text-primary border-l border-border-subtle"
            >
              1:1
            </button>
            <button
              type="button"
              onClick={fitToScreen}
              title="Fit to screen"
              className="px-2 py-1 text-[10px] font-mono text-text-secondary hover:text-text-primary border-l border-border-subtle"
            >
              Fit
            </button>
          </div>

          {canWrite && (
            <div className="flex items-center rounded-[8px] border border-border-primary bg-surface-primary/95 p-0.5 shadow-lg">
              <button
                type="button"
                aria-label="Undo"
                disabled={history.length === 0}
                onClick={undo}
                title="Undo (Cmd+Z)"
                className="p-1.5 text-text-secondary hover:text-text-primary disabled:opacity-35"
              >
                <Undo2 className="size-3.5" />
              </button>
              <button
                type="button"
                aria-label="Redo"
                disabled={redoStack.length === 0}
                onClick={redo}
                title="Redo (Cmd+Shift+Z)"
                className="p-1.5 text-text-secondary hover:text-text-primary disabled:opacity-35"
              >
                <Redo2 className="size-3.5" />
              </button>
              <button
                type="button"
                aria-label="Clear canvas"
                disabled={elements.length === 0}
                onClick={() => {
                  commitElements([]);
                  setSelected([]);
                }}
                title="Clear canvas"
                className="p-1.5 text-text-secondary hover:text-semantic-danger disabled:opacity-35"
              >
                <RotateCcw className="size-3.5" />
              </button>
            </div>
          )}

          <div className="hidden sm:block rounded-[8px] border border-border-primary bg-surface-primary/95 px-2.5 py-1.5 text-[11px] font-mono tabular-nums text-text-muted shadow-lg">
            {elements.length} / {MAX_ELEMENTS} elements
          </div>
        </div>
      </div>

      {/* Unsaved Changes Confirm Dialog */}
      <Dialog.Root open={closing} onOpenChange={setClosing}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60" />
          <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[calc(100%-2rem)] max-w-sm -translate-x-1/2 -translate-y-1/2 space-y-4 rounded-md border border-border-primary bg-surface-elevated p-5">
            <Dialog.Title className="text-base font-semibold">Discard unsaved changes?</Dialog.Title>
            <Dialog.Description className="text-sm text-text-secondary">
              Your last saved whiteboard will still be available.
            </Dialog.Description>
            <div className="flex flex-wrap justify-end gap-2">
              <Dialog.Close asChild>
                <Button variant="secondary" size="sm">
                  Keep editing
                </Button>
              </Dialog.Close>
              <Button variant="destructive" size="sm" onClick={close}>
                Discard changes
              </Button>
            </div>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </section>
  );
}
