import type { Whiteboard, WhiteboardElement } from "@void-platform/vdk";

export type ToolKind =
  | "select"
  | "hand"
  | "rectangle"
  | "diamond"
  | "ellipse"
  | "arrow"
  | "line"
  | "freedraw"
  | "text"
  | "eraser";

export type HandleKind =
  | "nw"
  | "n"
  | "ne"
  | "e"
  | "se"
  | "s"
  | "sw"
  | "w"
  | "start"
  | "end"
  | "rotate";

export type Point = { x: number; y: number };
export type ViewTransform = { panX: number; panY: number; zoom: number };

export type StyleState = {
  strokeColor: string;
  backgroundColor: string;
  fillStyle: "solid" | "hachure" | "cross-hatch";
  strokeWidth: number;
  strokeStyle: "solid" | "dashed" | "dotted";
  roughness: number;
  opacity: number;
  fontSize: number;
  fontFamily: "sans" | "mono" | "hand";
  roundness: boolean;
};

export const DEFAULT_STYLE: StyleState = {
  strokeColor: "#f4f4f5",
  backgroundColor: "transparent",
  fillStyle: "solid",
  strokeWidth: 2,
  strokeStyle: "solid",
  roughness: 1,
  opacity: 100,
  fontSize: 20,
  fontFamily: "hand",
  roundness: true,
};

export const STROKE_PALETTE = [
  "#f4f4f5",
  "#a1a1aa",
  "#ef4444",
  "#f97316",
  "#f59e0b",
  "#10b981",
  "#06b6d4",
  "#3b82f6",
  "#8b5cf6",
  "#ec4899",
];

export const FILL_PALETTE = [
  "transparent",
  "#18181b",
  "#27272a",
  "#7f1d1d",
  "#7c2d12",
  "#78350f",
  "#064e3b",
  "#164e63",
  "#1e3a8a",
  "#4c1d95",
];

export function makeElementId(): string {
  return `el_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 7)}`;
}

export function fontFamilyCss(family: WhiteboardElement["fontFamily"]): string {
  if (family === "mono") return "var(--font-mono), ui-monospace, monospace";
  if (family === "hand") return "'Comic Sans MS', 'Segoe Print', 'Bradley Hand', cursive, sans-serif";
  return "var(--font-sans), Inter, sans-serif";
}

export function measureLineWidth(
  line: string,
  fontSize: number,
  fontFamily: WhiteboardElement["fontFamily"]
): number {
  if (typeof document !== "undefined") {
    const canvas = document.createElement("canvas");
    const ctx = canvas.getContext("2d");
    if (ctx) {
      ctx.font = `${fontSize}px ${fontFamilyCss(fontFamily)}`;
      return ctx.measureText(line || " ").width;
    }
  }
  return Math.max(1, line.length) * fontSize * 0.6;
}

export function wrapTextLines(
  text: string,
  maxWidth: number | null,
  fontSize: number,
  fontFamily: WhiteboardElement["fontFamily"]
): string[] {
  const paragraphs = (text || "").split("\n");
  if (!maxWidth || maxWidth <= 20) return paragraphs;
  const out: string[] = [];
  for (const para of paragraphs) {
    if (!para) {
      out.push("");
      continue;
    }
    const words = para.split(/(\s+)/);
    let current = "";
    for (const tok of words) {
      const candidate = current + tok;
      if (current && measureLineWidth(candidate, fontSize, fontFamily) > maxWidth) {
        out.push(current.trimEnd());
        current = tok.trimStart();
      } else {
        current = candidate;
      }
    }
    out.push(current);
  }
  return out.length > 0 ? out : [""];
}

export function measureTextBounds(
  text: string,
  fontSize: number,
  fontFamily: WhiteboardElement["fontFamily"],
  fixedWidth?: number | null
): { w: number; h: number } {
  const lines = wrapTextLines(text || " ", fixedWidth ?? null, fontSize, fontFamily);
  const h = Math.max(Math.round(fontSize * 1.25), Math.round(lines.length * fontSize * 1.25));
  if (fixedWidth && fixedWidth > 20) {
    return { w: Math.round(fixedWidth), h };
  }
  const maxW = Math.max(...lines.map((l) => measureLineWidth(l || " ", fontSize, fontFamily)), 20);
  return { w: Math.max(24, Math.ceil(maxW + 6)), h };
}

export function normalizeBounds(el: WhiteboardElement): { x: number; y: number; w: number; h: number } {
  if (el.kind === "freedraw" && el.points && el.points.length > 0) {
    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    for (const p of el.points) {
      if (p.x < minX) minX = p.x;
      if (p.y < minY) minY = p.y;
      if (p.x > maxX) maxX = p.x;
      if (p.y > maxY) maxY = p.y;
    }
    return { x: minX, y: minY, w: Math.max(4, maxX - minX), h: Math.max(4, maxY - minY) };
  }
  if (el.kind === "text") {
    const fs = el.fontSize ?? 20;
    const hasExplicitWidth = el.x2 > el.x + 12;
    const measured = measureTextBounds(
      el.text || " ",
      fs,
      el.fontFamily,
      hasExplicitWidth ? el.x2 - el.x : null
    );
    return {
      x: el.x,
      y: el.y,
      w: hasExplicitWidth ? Math.max(24, el.x2 - el.x) : measured.w,
      h: Math.max(measured.h, el.y2 > el.y ? el.y2 - el.y : measured.h),
    };
  }
  const x = Math.min(el.x, el.x2);
  const y = Math.min(el.y, el.y2);
  const w = Math.abs(el.x2 - el.x);
  const h = Math.abs(el.y2 - el.y);
  return { x, y, w, h };
}

function distToSegment(px: number, py: number, x1: number, y1: number, x2: number, y2: number): number {
  const dx = x2 - x1;
  const dy = y2 - y1;
  const lenSq = dx * dx + dy * dy;
  if (lenSq === 0) return Math.hypot(px - x1, py - y1);
  let t = ((px - x1) * dx + (py - y1) * dy) / lenSq;
  t = Math.max(0, Math.min(1, t));
  return Math.hypot(px - (x1 + t * dx), py - (y1 + t * dy));
}

export function rotatePoint(px: number, py: number, cx: number, cy: number, angleDeg: number): Point {
  if (!angleDeg) return { x: px, y: py };
  const rad = (angleDeg * Math.PI) / 180;
  const cos = Math.cos(rad);
  const sin = Math.sin(rad);
  const dx = px - cx;
  const dy = py - cy;
  return { x: cx + dx * cos - dy * sin, y: cy + dx * sin + dy * cos };
}

export function hitTestElement(el: WhiteboardElement, wx: number, wy: number, tolerance = 8): boolean {
  const b = normalizeBounds(el);
  const cx = b.x + b.w / 2;
  const cy = b.y + b.h / 2;
  const pt = el.angle ? rotatePoint(wx, wy, cx, cy, -el.angle) : { x: wx, y: wy };
  const px = pt.x;
  const py = pt.y;

  if (el.kind === "line" || el.kind === "arrow") {
    return distToSegment(px, py, el.x, el.y, el.x2, el.y2) <= tolerance + (el.strokeWidth ?? 2);
  }
  if (el.kind === "freedraw" && el.points && el.points.length > 0) {
    for (let i = 0; i < el.points.length - 1; i++) {
      if (
        distToSegment(
          px,
          py,
          el.points[i].x,
          el.points[i].y,
          el.points[i + 1].x,
          el.points[i + 1].y
        ) <=
        tolerance + (el.strokeWidth ?? 2)
      ) {
        return true;
      }
    }
    return Math.hypot(px - el.points[0].x, py - el.points[0].y) <= tolerance;
  }
  if (el.kind === "ellipse") {
    const rx = Math.max(1, b.w / 2);
    const ry = Math.max(1, b.h / 2);
    const norm = ((px - cx) ** 2) / ((rx + tolerance) ** 2) + ((py - cy) ** 2) / ((ry + tolerance) ** 2);
    if (el.backgroundColor && el.backgroundColor !== "transparent") {
      return norm <= 1;
    }
    const innerNorm =
      rx > tolerance && ry > tolerance
        ? ((px - cx) ** 2) / ((rx - tolerance) ** 2) + ((py - cy) ** 2) / ((ry - tolerance) ** 2)
        : 0;
    return norm <= 1 && (innerNorm >= 1 || rx <= tolerance * 2 || ry <= tolerance * 2);
  }
  if (el.kind === "diamond") {
    const rx = Math.max(1, b.w / 2);
    const ry = Math.max(1, b.h / 2);
    const d = Math.abs(px - cx) / (rx + tolerance) + Math.abs(py - cy) / (ry + tolerance);
    return d <= 1.05;
  }
  if (el.kind === "text") {
    return px >= b.x - tolerance && px <= b.x + b.w + tolerance && py >= b.y - tolerance && py <= b.y + b.h + tolerance;
  }
  // rectangle
  const inside =
    px >= b.x - tolerance && px <= b.x + b.w + tolerance && py >= b.y - tolerance && py <= b.y + b.h + tolerance;
  if (!inside) return false;
  if (el.backgroundColor && el.backgroundColor !== "transparent") return true;
  if (el.text && el.text.trim()) return true;
  const nearEdge =
    px <= b.x + tolerance ||
    px >= b.x + b.w - tolerance ||
    py <= b.y + tolerance ||
    py >= b.y + b.h - tolerance;
  return nearEdge || b.w < tolerance * 3 || b.h < tolerance * 3;
}

export function elementInMarquee(
  el: WhiteboardElement,
  box: { x: number; y: number; w: number; h: number }
): boolean {
  const b = normalizeBounds(el);
  return !(b.x + b.w < box.x || b.x > box.x + box.w || b.y + b.h < box.y || b.y > box.y + box.h);
}

export function getHandlePositions(el: WhiteboardElement, zoom: number): Array<{ kind: HandleKind; x: number; y: number }> {
  if (el.kind === "line" || el.kind === "arrow") {
    return [
      { kind: "start", x: el.x, y: el.y },
      { kind: "end", x: el.x2, y: el.y2 },
    ];
  }
  const b = normalizeBounds(el);
  const pad = 6 / zoom;
  const x1 = b.x - pad;
  const y1 = b.y - pad;
  const x2 = b.x + b.w + pad;
  const y2 = b.y + b.h + pad;
  const mx = (x1 + x2) / 2;
  const my = (y1 + y2) / 2;
  if (el.kind === "text") {
    // Excalidraw textboxes have 6 resize handles (4 corners + left/right sides) + rotate
    return [
      { kind: "nw", x: x1, y: y1 },
      { kind: "ne", x: x2, y: y1 },
      { kind: "e", x: x2, y: my },
      { kind: "se", x: x2, y: y2 },
      { kind: "sw", x: x1, y: y2 },
      { kind: "w", x: x1, y: my },
      { kind: "rotate", x: mx, y: y1 - 22 / zoom },
    ];
  }
  return [
    { kind: "nw", x: x1, y: y1 },
    { kind: "n", x: mx, y: y1 },
    { kind: "ne", x: x2, y: y1 },
    { kind: "e", x: x2, y: my },
    { kind: "se", x: x2, y: y2 },
    { kind: "s", x: mx, y: y2 },
    { kind: "sw", x: x1, y: y2 },
    { kind: "w", x: x1, y: my },
    { kind: "rotate", x: mx, y: y1 - 22 / zoom },
  ];
}

export function cursorForHandle(handle: HandleKind): string {
  switch (handle) {
    case "nw":
    case "se":
      return "nwse-resize";
    case "ne":
    case "sw":
      return "nesw-resize";
    case "n":
    case "s":
      return "ns-resize";
    case "e":
    case "w":
      return "ew-resize";
    case "rotate":
    case "start":
    case "end":
      return "grab";
  }
}

export function hitTestHandle(el: WhiteboardElement, wx: number, wy: number, zoom: number): HandleKind | null {
  const b = normalizeBounds(el);
  const cx = b.x + b.w / 2;
  const cy = b.y + b.h / 2;
  const pt = el.angle ? rotatePoint(wx, wy, cx, cy, -el.angle) : { x: wx, y: wy };
  const r = 12 / zoom;
  for (const h of getHandlePositions(el, zoom)) {
    if (Math.hypot(pt.x - h.x, pt.y - h.y) <= r) return h.kind;
  }
  return null;
}

export function moveElement(el: WhiteboardElement, dx: number, dy: number): WhiteboardElement {
  return {
    ...el,
    x: Math.round(el.x + dx),
    y: Math.round(el.y + dy),
    x2: Math.round(el.x2 + dx),
    y2: Math.round(el.y2 + dy),
    points: el.points?.map((p) => ({ x: Math.round(p.x + dx), y: Math.round(p.y + dy) })),
  };
}

export function applyResize(
  orig: WhiteboardElement,
  handle: HandleKind,
  dx: number,
  dy: number,
  keepAspect = false
): WhiteboardElement {
  if (orig.kind === "line" || orig.kind === "arrow") {
    if (handle === "start") {
      return { ...orig, x: Math.round(orig.x + dx), y: Math.round(orig.y + dy) };
    }
    if (handle === "end") {
      return { ...orig, x2: Math.round(orig.x2 + dx), y2: Math.round(orig.y2 + dy) };
    }
  }
  const b = normalizeBounds(orig);
  let x1 = b.x;
  let y1 = b.y;
  let x2 = b.x + b.w;
  let y2 = b.y + b.h;

  if (handle.includes("w")) x1 += dx;
  if (handle.includes("e")) x2 += dx;
  if (handle.includes("n")) y1 += dy;
  if (handle.includes("s")) y2 += dy;

  if (keepAspect && b.w > 0 && b.h > 0) {
    const ratio = b.w / b.h;
    const nw = Math.abs(x2 - x1);
    const nh = Math.abs(y2 - y1);
    if (nw / nh > ratio) {
      const targetH = nw / ratio;
      if (handle.includes("n")) y1 = y2 - targetH;
      else y2 = y1 + targetH;
    } else {
      const targetW = nh * ratio;
      if (handle.includes("w")) x1 = x2 - targetW;
      else x2 = x1 + targetW;
    }
  }

  const nx1 = Math.round(Math.min(x1, x2));
  const ny1 = Math.round(Math.min(y1, y2));
  const nx2 = Math.round(Math.max(x1, x2));
  const ny2 = Math.round(Math.max(y1, y2));

  if (orig.kind === "freedraw" && orig.points && orig.points.length > 0) {
    const sx = b.w > 0 ? (nx2 - nx1) / b.w : 1;
    const sy = b.h > 0 ? (ny2 - ny1) / b.h : 1;
    return {
      ...orig,
      x: nx1,
      y: ny1,
      x2: nx2,
      y2: ny2,
      points: orig.points.map((p) => ({
        x: Math.round(nx1 + (p.x - b.x) * sx),
        y: Math.round(ny1 + (p.y - b.y) * sy),
      })),
    };
  }

  if (orig.kind === "text") {
    const origFontSize = orig.fontSize ?? 20;
    // Side handles (e / w) adjust wrap width without scaling font size
    if (handle === "e" || handle === "w") {
      const newW = Math.max(40, handle === "e" ? b.w + dx : b.w - dx);
      const newX = handle === "w" ? b.x + b.w - newW : b.x;
      const wrapped = measureTextBounds(orig.text || " ", origFontSize, orig.fontFamily, newW);
      return {
        ...orig,
        x: Math.round(newX),
        y: Math.round(b.y),
        x2: Math.round(newX + newW),
        y2: Math.round(b.y + wrapped.h),
      };
    }
    // Corner handles scale fontSize & box proportionally using dominant drag axis
    const scaleX = b.w > 0 ? (nx2 - nx1) / b.w : 1;
    const scaleY = b.h > 0 ? (ny2 - ny1) / b.h : 1;
    const rawScale = Math.abs(scaleX - 1) > Math.abs(scaleY - 1) ? scaleX : scaleY;
    const scale = Math.max(0.25, Math.min(6, rawScale));
    const nextFontSize = Math.max(10, Math.min(96, Math.round(origFontSize * scale)));
    const newW = Math.max(24, Math.round(b.w * scale));
    const newH = Math.max(Math.round(nextFontSize * 1.25), Math.round(b.h * scale));
    const anchoredX = handle.includes("w") ? b.x + b.w - newW : b.x;
    const anchoredY = handle.includes("n") ? b.y + b.h - newH : b.y;
    return {
      ...orig,
      x: Math.round(anchoredX),
      y: Math.round(anchoredY),
      x2: Math.round(anchoredX + newW),
      y2: Math.round(anchoredY + newH),
      fontSize: nextFontSize,
    };
  }

  return { ...orig, x: nx1, y: ny1, x2: nx2, y2: ny2 };
}

export function strokeDashArray(style: WhiteboardElement["strokeStyle"], width: number): string | undefined {
  if (style === "dashed") return `${width * 4} ${width * 3}`;
  if (style === "dotted") return `${width} ${width * 2.5}`;
  return undefined;
}

function jitter(seed: number, amount: number): number {
  const s = Math.sin(seed * 12.9898 + 78.233) * 43758.5453;
  return ((s - Math.floor(s)) * 2 - 1) * amount;
}

export function sketchLinePath(x1: number, y1: number, x2: number, y2: number, roughness: number, seed = 1): string {
  if (roughness <= 0) return `M ${x1} ${y1} L ${x2} ${y2}`;
  const amp = roughness * 1.4;
  const mx = (x1 + x2) / 2 + jitter(seed + 1, amp);
  const my = (y1 + y2) / 2 + jitter(seed + 2, amp);
  const q1 = `M ${x1 + jitter(seed + 3, amp * 0.5)} ${y1 + jitter(seed + 4, amp * 0.5)} Q ${mx} ${my} ${x2 + jitter(seed + 5, amp * 0.5)} ${y2 + jitter(seed + 6, amp * 0.5)}`;
  if (roughness < 1.2) return q1;
  const mx2 = (x1 + x2) / 2 + jitter(seed + 7, amp * 1.1);
  const my2 = (y1 + y2) / 2 + jitter(seed + 8, amp * 1.1);
  return `${q1} M ${x1} ${y1} Q ${mx2} ${my2} ${x2} ${y2}`;
}

export function freedrawSvgPath(points: Point[]): string {
  if (points.length === 0) return "";
  if (points.length === 1) return `M ${points[0].x} ${points[0].y} L ${points[0].x + 0.1} ${points[0].y + 0.1}`;
  let d = `M ${points[0].x} ${points[0].y}`;
  for (let i = 1; i < points.length - 1; i++) {
    const mx = (points[i].x + points[i + 1].x) / 2;
    const my = (points[i].y + points[i + 1].y) / 2;
    d += ` Q ${points[i].x} ${points[i].y} ${mx} ${my}`;
  }
  const last = points[points.length - 1];
  d += ` L ${last.x} ${last.y}`;
  return d;
}

/**
 * Down-project rich Excalidraw document to strict v0.3.0 schema
 * if the workspace still runs an older 0.3.0 manifest installation.
 */
export function toLegacyV3Whiteboard(data: Whiteboard): Whiteboard {
  const mapKind = (k: WhiteboardElement["kind"]): "rectangle" | "ellipse" | "text" | "line" | "arrow" => {
    if (k === "diamond") return "rectangle";
    if (k === "freedraw") return "line";
    return k;
  };
  const clamp = (v: number) => Math.max(0, Math.min(1000, Math.round(v)));
  return {
    title: data.title.slice(0, 100),
    elements: data.elements.slice(0, 40).map((el) => ({
      kind: mapKind(el.kind),
      x: clamp(el.x),
      y: clamp(el.y),
      x2: clamp(el.x2),
      y2: clamp(el.y2),
      text: (el.text || "").slice(0, 80),
    })),
  };
}
