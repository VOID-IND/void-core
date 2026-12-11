"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { type HostedModule, type JsonObject, VoidApiError } from "@void-platform/vdk";
import { host } from "./extension-client";
import { sandboxDocument } from "./sandbox-document";

const uuid = /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i;
const unavailable = "This extension is no longer available.";
type Session = ReturnType<typeof host.sandbox>;
type Source = Awaited<ReturnType<Session["load"]>>;
type MountedSource = Source & { document: string };

function object(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && Object.getPrototypeOf(value) === Object.prototype;
}

function hasKeys(args: Record<string, unknown>, keys: string[]) {
  return Object.keys(args).every((key) => keys.includes(key));
}

function recordId(value: unknown) {
  if (typeof value !== "string" || !uuid.test(value)) throw new Error("A valid record ID is required.");
  return value;
}

function recordData(value: unknown): JsonObject {
  if (!object(value)) throw new Error("An object is required.");
  const raw = JSON.stringify(value);
  if (new TextEncoder().encode(raw).byteLength > 16 * 1024) throw new Error("Record exceeds the 16 KiB limit.");
  return JSON.parse(raw) as JsonObject;
}

function handleStorage(session: Session, kind: unknown, args: unknown, canWrite: boolean) {
  if (!object(args)) throw new Error("Invalid storage arguments.");
  if (kind === "list" && hasKeys(args, ["after", "limit"])) {
    const { after, limit } = args;
    const cursor = after === undefined ? undefined : recordId(after);
    if (limit !== undefined && (typeof limit !== "number" || !Number.isInteger(limit) || limit < 1 || limit > 10)) {
      throw new Error("List limit must be between 1 and 10.");
    }
    return session.records.list({ after: cursor, limit });
  }
  if (kind === "get" && hasKeys(args, ["recordId"])) return session.records.get(recordId(args.recordId));
  if (!canWrite) throw new Error("This extension does not have storage write permission.");
  if (kind === "create" && hasKeys(args, ["data"])) return session.records.create(recordData(args.data));
  if (kind === "replace" && hasKeys(args, ["recordId", "data"])) {
    return session.records.replace(recordId(args.recordId), recordData(args.data));
  }
  if (kind === "remove" && hasKeys(args, ["recordId"])) return session.records.remove(recordId(args.recordId));
  throw new Error("Unknown storage operation or arguments.");
}

export function SandboxPanel({ module, workspaceId }: { module: HostedModule; workspaceId: string }) {
  const [source, setSource] = useState<MountedSource | null>(null);
  const [error, setError] = useState("");
  const ref = useRef<HTMLIFrameElement>(null);
  const connect = useRef<(target: Window, source: MountedSource) => void>(null);
  const client = useQueryClient();

  useEffect(() => {
    const abort = new AbortController();
    const session = host.sandbox(workspaceId, module.installation_id, module.module_id, module.installation_revision, abort.signal);
    let port: MessagePort | undefined;
    let heartbeat: ReturnType<typeof setTimeout> | undefined;
    let startup: ReturnType<typeof setTimeout> | undefined;
    let pending = 0;
    let recent: number[] = [];

    function close(message?: string) {
      if (abort.signal.aborted) return;
      abort.abort();
      clearTimeout(heartbeat);
      clearTimeout(startup);
      port?.close();
      connect.current = null;
      if (message) {
        setSource(null);
        setError(message);
      }
    }

    async function check() {
      const deadline = setTimeout(() => close(unavailable), 8000);
      try {
        await session.check();
        if (!abort.signal.aborted) heartbeat = setTimeout(() => void check(), 4000);
      } catch {
        close(unavailable);
      } finally {
        clearTimeout(deadline);
      }
    }

    connect.current = (target, doc) => {
      if (abort.signal.aborted) return;
      if (port) {
        close(unavailable);
        return;
      }
      const channel = new MessageChannel();
      port = channel.port1;
      const reply = (response: object) => {
        if (!abort.signal.aborted) port?.postMessage({ type: "storage-result", ...response });
      };
      port.onmessage = async ({ data }: MessageEvent<unknown>) => {
        if (!object(data) || abort.signal.aborted) return;
        if (data.type === "frame-ready") {
          clearTimeout(startup);
          return;
        }
        if (data.type === "frame-failed") {
          close("This extension could not start.");
          return;
        }
        if (data.type !== "storage" || typeof data.id !== "number" || !Number.isSafeInteger(data.id) || data.id < 1) return;
        const id = data.id;
        const now = performance.now();
        recent = recent.filter((time) => now - time < 10_000);
        if (pending >= 4 || recent.length >= 30) {
          reply({ id, ok: false, error: "Storage requests are limited." });
          return;
        }
        recent.push(now);
        pending++;
        try {
          reply({ id, ok: true, value: await handleStorage(session, data.operation, data.args, doc.can_write) });
        } catch (err) {
          if (err instanceof VoidApiError && [401, 403, 404, 409].includes(err.status)) {
            // Missing records and quota conflicts can occur in an otherwise active installation.
            await session.check().catch(() => close(unavailable));
          }
          reply({ id, ok: false, error: err instanceof Error ? err.message : "Storage request failed." });
        } finally {
          pending--;
        }
      };
      target.postMessage({ type: "void-sandbox-init", script: doc.script, canWrite: doc.can_write }, "*", [channel.port2]);
      heartbeat = setTimeout(() => void check(), 4000);
    };

    startup = setTimeout(() => close("This extension could not start."), 12000);
    void session.load().then((loaded) => {
      if (!abort.signal.aborted) setSource({ ...loaded, document: sandboxDocument(crypto.randomUUID()) });
    }).catch(() => close(unavailable));
    return () => close();
  }, [module.installation_id, module.installation_revision, module.module_id, workspaceId]);

  useEffect(() => {
    if (error === unavailable) void client.invalidateQueries({ queryKey: ["hosted-modules", workspaceId] });
  }, [client, error, workspaceId]);

  return (
    <section className="min-w-0 space-y-4" aria-label={module.title}>
      <h2 className="text-lg font-semibold tracking-tight text-text-primary">{module.title}</h2>
      {source && !error ? (
        <iframe ref={ref} title={`${module.title} extension`} sandbox="allow-scripts" referrerPolicy="no-referrer"
          className="block h-[27rem] w-full border border-border-primary bg-surface-primary"
          srcDoc={source.document}
          onLoad={() => {
            const target = ref.current?.contentWindow;
            if (target) connect.current?.(target, source);
          }} />
      ) : <p role={error ? "alert" : "status"} className="text-sm text-text-secondary">{error || "Loading extension…"}</p>}
    </section>
  );
}
