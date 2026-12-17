"use client";
import { useEffect, useRef, useState } from "react";
import { unzipSync } from "fflate";
import { VoidApiError } from "@void-platform/vdk";
import {
  BridgeError, CORE_LIMITS, frameDocument, hostApp, PROTOCOL_VERSION,
  type AppContext, type ErrorCode, type HostEndpoint, type HostHandlers, type JsonObject, type RecordItem, type RecordPage,
} from "./app-bridge";

const UUID = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
const HEARTBEAT_MS = 5000;
const STARTUP_MS = 15000;

/** Collection-scoped record API. Core rechecks permissions on every call. */
export interface AppStorage {
  list(collection: string, options: { after?: string; limit?: number }): Promise<RecordPage>;
  get(collection: string, recordId: string): Promise<RecordItem>;
  create(collection: string, data: JsonObject): Promise<RecordItem>;
  replace(collection: string, recordId: string, data: JsonObject): Promise<RecordItem>;
  remove(collection: string, recordId: string): Promise<void>;
}

export interface AppFrameProps {
  operations?: HostHandlers;
  title: string;
  /** Exact package bytes. */
  loadPackage(signal: AbortSignal): Promise<Uint8Array>;
  /** The reviewed SHA-256. The bundle never runs when the bytes differ. */
  expectedDigest: string;
  context: Omit<AppContext, "protocol" | "theme" | "locale" | "limits">;
  storage: AppStorage;
  /** Liveness probe. Rejecting unmounts the frame, for example after revocation or an update. */
  check?: () => Promise<void>;
  onUnavailable?: () => void;
  className?: string;
}

interface Loaded {
  html: string;
  collections: Set<string>;
}

async function sha256(bytes: Uint8Array): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", bytes as BufferSource);
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

function plain(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && Object.getPrototypeOf(value) === Object.prototype;
}

/** Reads the verified package. The manifest inside it, not the network, decides which files run. */
export async function unpackApp(bytes: Uint8Array, expectedDigest: string, appId: string): Promise<{ js: string; css: string; collections: Set<string> }> {
  if ((await sha256(bytes)) !== expectedDigest) throw new Error("The app package does not match its reviewed digest.");
  const files = unzipSync(bytes);
  const decode = (path: string) => new TextDecoder("utf-8", { fatal: true }).decode(files[path]);
  const manifest = JSON.parse(decode("manifest.json")) as {
    id?: string; runtime?: { type?: string; entry?: string; styles?: string }; storage?: { collections?: Array<{ name: string }> };
  };
  if (manifest.id !== appId || manifest.runtime?.type !== "sandbox" || typeof manifest.runtime.entry !== "string" || !files[manifest.runtime.entry]) {
    throw new Error("The app package is not a runnable VOID app.");
  }
  const styles = manifest.runtime.styles;
  return {
    js: decode(manifest.runtime.entry),
    css: styles && files[styles] ? decode(styles) : "",
    collections: new Set((manifest.storage?.collections ?? []).map((c) => c.name)),
  };
}

export function bridgeError(error: unknown): BridgeError {
  if (error instanceof BridgeError) return error;
  if (error instanceof VoidApiError) {
    const code: ErrorCode =
      error.status === 403 ? "forbidden"
        : error.status === 404 ? "not_found"
          : error.status === 409 ? "revoked"
            : error.status === 413 || error.status === 429 ? "limit_exceeded"
              : error.status === 400 || error.status === 422 ? "bad_request"
                : "internal";
    // Core's 4xx details describe the failed rule only; 5xx details stay inside the host.
    return new BridgeError(code, error.status < 500 ? error.message : "VOID could not complete the request.");
  }
  return new BridgeError("internal", "VOID could not complete the request.");
}

export function handlersFor(storage: AppStorage, collections: Set<string>, canWrite: () => boolean, onToast: (m: string, tone: string) => void): HostHandlers {
  const collection = (value: unknown) => {
    if (typeof value !== "string" || !collections.has(value)) throw new BridgeError("forbidden", "Collection is not declared in the manifest.");
    return value;
  };
  const recordId = (value: unknown) => {
    if (typeof value !== "string" || !UUID.test(value)) throw new BridgeError("bad_request", "A valid record id is required.");
    return value;
  };
  const record = (value: unknown): JsonObject => {
    if (!plain(value)) throw new BridgeError("bad_request", "Records must be plain JSON objects.");
    const raw = JSON.stringify(value);
    if (new TextEncoder().encode(raw).byteLength > CORE_LIMITS.maxRecordBytes) throw new BridgeError("limit_exceeded", "Record exceeds the 16 KiB limit.");
    return JSON.parse(raw) as JsonObject;
  };
  const write = () => { if (!canWrite()) throw new BridgeError("forbidden", "You do not have permission to change this data."); };
  const wrap = <P, R>(fn: (p: P) => Promise<R>) => async (p: P) => {
    if (!plain(p)) throw new BridgeError("bad_request", "Invalid parameters.");
    try { return await fn(p); } catch (error) { throw bridgeError(error); }
  };
  return {
    "storage.list": wrap(async (p) => {
      const { after, limit } = p;
      if (limit !== undefined && (!Number.isInteger(limit) || limit < 1 || limit > CORE_LIMITS.maxListLimit)) {
        throw new BridgeError("bad_request", `limit must be between 1 and ${CORE_LIMITS.maxListLimit}.`);
      }
      return storage.list(collection(p.collection), { after: after === undefined ? undefined : recordId(after), limit });
    }),
    "storage.get": wrap(async (p) => storage.get(collection(p.collection), recordId(p.recordId))),
    "storage.create": wrap(async (p) => { write(); return storage.create(collection(p.collection), record(p.data)); }),
    "storage.replace": wrap(async (p) => { write(); return storage.replace(collection(p.collection), recordId(p.recordId), record(p.data)); }),
    "storage.remove": wrap(async (p) => { write(); await storage.remove(collection(p.collection), recordId(p.recordId)); return null; }),
    "ui.setTitle": () => null,
    "ui.toast": (p) => {
      if (plain(p) && typeof p.message === "string") onToast(p.message.slice(0, 200), typeof p.tone === "string" ? p.tone : "info");
      return null;
    },
  };
}

export function AppFrame({ operations, title, loadPackage, expectedDigest, context, storage, check, onUnavailable, className }: AppFrameProps) {
  const frame = useRef<HTMLIFrameElement>(null);
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [error, setError] = useState("");
  const [toasts, setToasts] = useState<Array<{ id: number; message: string; tone: string }>>([]);
  const latest = useRef({ storage, check, onUnavailable, context });
  latest.current = { storage, check, onUnavailable, context };

  useEffect(() => {
    const abort = new AbortController();
    setLoaded(null);
    setError("");
    loadPackage(abort.signal)
      .then((bytes) => unpackApp(bytes, expectedDigest, context.app.id))
      .then(({ js, css, collections }) => {
        if (abort.signal.aborted) return;
        const nonce = btoa(String.fromCharCode(...crypto.getRandomValues(new Uint8Array(16))));
        setLoaded({ html: frameDocument(js, css, nonce, "dark"), collections });
      })
      .catch((reason: unknown) => {
        if (!abort.signal.aborted) setError(reason instanceof Error ? reason.message : "This app could not be loaded.");
      });
    return () => abort.abort();
    // The package is content-addressed: the digest identifies everything that matters.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [expectedDigest, context.app.id]);

  useEffect(() => {
    const target = frame.current?.contentWindow;
    if (!loaded || !target) return;
    let endpoint: HostEndpoint | null = null;
    let stopped = false;
    let heartbeat: ReturnType<typeof setTimeout> | undefined;
    const startup = setTimeout(() => { if (!endpoint) setError("This app did not start. It must call connect() from @void-platform/sdk."); }, STARTUP_MS);
    const toast = (message: string, tone: string) => {
      const id = Date.now() + Math.random();
      setToasts((list) => [...list.slice(-2), { id, message, tone }]);
      setTimeout(() => setToasts((list) => list.filter((t) => t.id !== id)), 4000);
    };
    const handlers = handlersFor(
      { list: (...a) => latest.current.storage.list(...a), get: (...a) => latest.current.storage.get(...a),
        create: (...a) => latest.current.storage.create(...a), replace: (...a) => latest.current.storage.replace(...a),
        remove: (...a) => latest.current.storage.remove(...a) },
      loaded.collections, () => latest.current.context.canWrite, toast,
    );
    Object.assign(handlers, operations);
    const stop = hostApp(target, () => ({
      ...latest.current.context, protocol: PROTOCOL_VERSION, theme: "dark",
      locale: navigator.language || "en", limits: CORE_LIMITS,
    }), handlers, (mounted) => {
      endpoint = mounted;
      clearTimeout(startup);
    });
    const beat = async () => {
      if (!latest.current.check || stopped) return;
      try {
        await latest.current.check();
        if (!stopped) heartbeat = setTimeout(beat, HEARTBEAT_MS);
      } catch {
        if (stopped) return;
        stop();
        setLoaded(null);
        setError("This app is no longer available here.");
        latest.current.onUnavailable?.();
      }
    };
    heartbeat = setTimeout(beat, HEARTBEAT_MS);
    // Dashboard tabs keep hidden panels mounted. Tell the app when it is on screen.
    const observer = new IntersectionObserver(([entry]) => endpoint?.emit("visibility", { visible: Boolean(entry?.isIntersecting) }));
    if (frame.current) observer.observe(frame.current);
    return () => {
      stopped = true;
      clearTimeout(startup);
      clearTimeout(heartbeat);
      observer.disconnect();
      stop();
    };
  }, [loaded]);

  return (
    <div className={className ?? "relative flex min-h-[32rem] flex-1 flex-col"}>
      {loaded && !error ? (
        <iframe
          ref={frame}
          title={title}
          // No allow-same-origin: the app gets an opaque origin and no access to VOID's storage or cookies.
          sandbox="allow-scripts allow-forms"
          allow="fullscreen"
          allowFullScreen
          referrerPolicy="no-referrer"
          className="block min-h-[32rem] w-full flex-1 border border-border-primary bg-canvas"
          srcDoc={loaded.html}
        />
      ) : (
        <p role={error ? "alert" : "status"} className="text-sm text-text-secondary">{error || "Loading app…"}</p>
      )}
      {toasts.length > 0 && (
        <div aria-live="polite" className="pointer-events-none absolute bottom-3 left-3 flex flex-col gap-2">
          {toasts.map((t) => (
            <div key={t.id} className={`rounded-[6px] border bg-surface-elevated px-3 py-2 text-sm text-text-primary ${
              t.tone === "error" ? "border-semantic-danger" : t.tone === "success" ? "border-semantic-success" : "border-border-primary"}`}>
              {t.message}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
