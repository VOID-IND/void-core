/**
 * Host side of the VOID app bridge protocol v1.
 *
 * Vendored from `@void-platform/sdk/host` (VOID-IND/void-sdk, packages/sdk/src/host.ts) so Core does not depend on a
 * published package at build time. `scripts/test-app-bridge.mjs` fails when the protocol constants drift.
 * Spec: void-sdk/docs/HOST_SPEC.md.
 */
export const PROTOCOL_VERSION = 1;

export type Json = null | boolean | number | string | Json[] | { [key: string]: Json };
export type JsonObject = { [key: string]: Json };
export type Theme = "dark" | "light";

export interface HostLimits {
  maxRecordBytes: number;
  maxListLimit: number;
  maxConcurrent: number;
}

/** Must match the API: MAX_RECORD_BYTES, the records route `limit` bound, and the frame's concurrency. */
export const CORE_LIMITS: HostLimits = { maxRecordBytes: 16 * 1024, maxListLimit: 50, maxConcurrent: 4 };

export interface AppContext {
  capabilitiesVersion?: 2;
  params?: {record: string; element: string | null};
  user?: {id: string; displayName: string};
  protocol: typeof PROTOCOL_VERSION;
  app: { id: string; version: string };
  module: { id: string; type: "workspace.page" | "project.tab" };
  workspaceId: string;
  projectId: string | null;
  canWrite: boolean;
  theme: Theme;
  locale: string;
  dev: boolean;
  limits: HostLimits;
}

export interface RecordItem {
  id: string;
  revision?: number;
  schema_version: number;
  data: JsonObject;
  created_at: string;
  updated_at: string;
}

export interface RecordPage {
  items: RecordItem[];
  next_cursor: string | null;
}

export type ErrorCode =
  | "conflict" | "bad_request" | "forbidden" | "not_found" | "limit_exceeded" | "revoked" | "unavailable" | "timeout" | "internal";

export class BridgeError extends Error {
  constructor(readonly code: ErrorCode, message: string) {
    super(message);
    this.name = "BridgeError";
  }
}

export interface HostHandlers {
  "storage.command"?: (p: JsonObject) => Promise<unknown>;
  "host.graph"?: (p: JsonObject) => Promise<unknown>;
  "host.preferences"?: (p: JsonObject) => Promise<unknown>;
  "host.download"?: (p: {name:string; bytes:ArrayBuffer}) => Promise<boolean>;
  "host.confirm"?: (p: {message:string}) => Promise<boolean>;
  "storage.list"?: (p: { collection: string; after?: string; limit?: number }) => Promise<RecordPage>;
  "storage.get"?: (p: { collection: string; recordId: string }) => Promise<RecordItem>;
  "storage.create"?: (p: { collection: string; data: JsonObject }) => Promise<RecordItem>;
  "storage.replace"?: (p: { collection: string; recordId: string; data: JsonObject }) => Promise<RecordItem>;
  "storage.remove"?: (p: { collection: string; recordId: string }) => Promise<null>;
  "ui.setTitle"?: (p: { title: string }) => null | Promise<null>;
  "ui.toast"?: (p: { message: string; tone?: "info" | "success" | "error" }) => null | Promise<null>;
}

export interface HostEvents {
  theme: { theme: Theme };
  context: { canWrite: boolean; projectId: string | null };
  "records-changed": { collection: string };
  visibility: { visible: boolean };
}

export interface HostEndpoint {
  emit<N extends keyof HostEvents>(name: N, payload: HostEvents[N]): void;
  dispose(): void;
}

const METHODS = new Set<string>([
  "storage.command", "host.graph", "host.preferences", "host.download", "host.confirm",
  "storage.list", "storage.get", "storage.create", "storage.replace", "storage.remove", "ui.setTitle", "ui.toast",
]);

function toError(error: unknown): { code: ErrorCode; message: string } {
  if (error instanceof BridgeError) return { code: error.code, message: error.message };
  return { code: "internal", message: "The host could not complete the request." };
}

export function serveHost(port: MessagePort, context: AppContext, handlers: HostHandlers): HostEndpoint {
  let inflight = 0;
  port.onmessage = async (event: MessageEvent) => {
    const message = event.data as { type?: unknown; id?: unknown; method?: unknown; params?: unknown } | null;
    if (!message || message.type !== "request" || typeof message.id !== "number") return;
    const id = message.id;
    const reply = (body: { ok: true; value: unknown } | { ok: false; error: { code: ErrorCode; message: string } }) =>
      port.postMessage({ type: "response", id, ...body });
    if (typeof message.method !== "string" || !METHODS.has(message.method)) {
      return reply({ ok: false, error: { code: "bad_request", message: "Unknown method." } });
    }
    const handler = handlers[message.method as keyof HostHandlers] as ((params: unknown) => unknown) | undefined;
    if (!handler) return reply({ ok: false, error: { code: "unavailable", message: `${message.method} is not available here.` } });
    if (inflight >= context.limits.maxConcurrent) {
      return reply({ ok: false, error: { code: "limit_exceeded", message: "Too many outstanding requests." } });
    }
    inflight += 1;
    try {
      reply({ ok: true, value: (await handler(message.params)) ?? null });
    } catch (error) {
      reply({ ok: false, error: toError(error) });
    } finally {
      inflight -= 1;
    }
  };
  return {
    emit(name, payload) { port.postMessage({ type: "event", name, payload }); },
    dispose() { port.onmessage = null; port.close(); },
  };
}

/** Waits for `void-ready` from exactly this frame, then transfers a port with the init message. */
export function hostApp(
  frame: Window, getContext: () => AppContext, handlers: HostHandlers, onMount?: (endpoint: HostEndpoint) => void,
): () => void {
  let endpoint: HostEndpoint | null = null;
  const listener = (event: MessageEvent) => {
    if (event.source !== frame || (event.data as { type?: string } | null)?.type !== "void-ready") return;
    endpoint?.dispose();
    const channel = new MessageChannel();
    const context = getContext();
    endpoint = serveHost(channel.port1, context, handlers);
    // An opaque-origin frame has no origin to target. The transferred port is the only channel.
    frame.postMessage({ type: "void-init", protocol: PROTOCOL_VERSION, context }, "*", [channel.port2]);
    onMount?.(endpoint);
  };
  window.addEventListener("message", listener);
  return () => {
    window.removeEventListener("message", listener);
    endpoint?.dispose();
  };
}

/** Design tokens every host injects into an app frame. Keep identical to THEME_CSS in @void-platform/sdk/host. */
export const THEME_CSS = `
:root{--void-bg:#080809;--void-panel:#101011;--void-elevated:#171718;--void-border:#272729;--void-text:#ededee;--void-muted:#8a8a8f;--void-accent:#ededee;--void-accent-text:#080809;--void-ok:#3fa77a;--void-warn:#c49a3a;--void-danger:#c4585f;--void-radius:6px;--void-font:Geist,Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif;--void-mono:"Geist Mono",ui-monospace,SFMono-Regular,Menlo,monospace}
:root[data-theme=light]{--void-bg:#ffffff;--void-panel:#f7f7f8;--void-elevated:#efeff1;--void-border:#dcdce0;--void-text:#111113;--void-muted:#6b6b72;--void-accent:#111113;--void-accent-text:#ffffff}
*{box-sizing:border-box}html,body{margin:0;background:var(--void-bg);color:var(--void-text);font:14px/1.5 var(--void-font);font-variant-numeric:tabular-nums}
button,input,select,textarea{font:inherit;color:inherit}
`.trim();

/** Mirrors `frameCsp` in @void-platform/cli: no network, no nested frames, forms stay local. */
export function frameCsp(nonce: string): string {
  return [
    "default-src 'none'", `script-src 'nonce-${nonce}'`, "style-src 'unsafe-inline'", "img-src data: blob:",
    "font-src data:", "connect-src 'none'", "frame-src 'none'", "form-action 'none'", "base-uri 'none'",
  ].join("; ");
}

function escapeAttr(value: string) {
  return value.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;");
}

/** Builds the frame document. Inline content is escaped so the bundle cannot close its own element. */
export function frameDocument(js: string, css: string, nonce: string, theme: Theme): string {
  const script = js.replace(/<\/(script)/gi, "<\\/$1").replace(/<!--/g, "<\\!--");
  const style = css.replace(/<\/(style)/gi, "<\\/$1");
  return `<!doctype html><html lang="en" data-theme="${theme}"><head><meta charset="utf-8">`
    + `<meta http-equiv="Content-Security-Policy" content="${escapeAttr(frameCsp(nonce))}">`
    + `<meta name="viewport" content="width=device-width,initial-scale=1"><style>${THEME_CSS}</style><style>${style}</style></head>`
    + `<body><div id="root"></div><script type="module" nonce="${nonce}">${script}</script></body></html>`;
}
