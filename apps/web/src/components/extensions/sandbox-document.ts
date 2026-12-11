import type { JsonObject, SandboxControl, SandboxEvent, SandboxWorkerApi } from "@void-platform/vdk";

// Serialized only from Core code. The publisher script arrives over the port and runs in the worker.
function workerRuntime(canWrite: boolean) {
  const listeners: Array<(event: SandboxEvent) => void> = [];
  const pending = new Map<number, { resolve: (data: unknown) => void; reject: (error: Error) => void }>();
  let nextId = 0;
  self.addEventListener("message", ({ data }: MessageEvent) => {
    if (data.type === "event") {
      for (const listener of listeners) listener(data.event);
    } else if (data.type === "storage-result") {
      const request = pending.get(data.id);
      if (!request) return;
      pending.delete(data.id);
      if (data.ok) request.resolve(data.value);
      else request.reject(new Error(data.error));
    }
  });

  function request(operation: string, args = {}) {
    if (pending.size >= 4) return Promise.reject(new Error("Too many outstanding requests."));
    const id = ++nextId;
    return new Promise((resolve, reject) => {
      pending.set(id, { resolve, reject });
      self.postMessage({ type: "storage", id, operation, args });
    });
  }

  const api = Object.freeze({
    canWrite,
    render: (controls: SandboxControl[]) => self.postMessage({ type: "view", controls }),
    onEvent: (listener: (event: SandboxEvent) => void) => { listeners.push(listener); },
    storage: Object.freeze({
      list: (options = {}) => request("list", options),
      get: (recordId: string) => request("get", { recordId }),
      create: (data: JsonObject) => request("create", { data }),
      replace: (recordId: string, data: JsonObject) => request("replace", { recordId, data }),
      remove: (recordId: string) => request("remove", { recordId }),
    }),
  });
  Object.defineProperty(self, "voidUI", { value: api as SandboxWorkerApi });
}

function frameRuntime(runtime: string) {
  const root = document.querySelector("main")!;
  let worker: Worker | undefined;
  let port: MessagePort | undefined;
  let ready = false;
  let messageWindow = 0;
  let messageCount = 0;

  function showFailure() {
    worker?.terminate();
    port?.postMessage({ type: "frame-failed" });
    port?.close();
    root.textContent = "This app could not start.";
  }

  function render(controls: unknown) {
    if (!Array.isArray(controls) || controls.length > 64 || !worker) return;
    const fragment = document.createDocumentFragment();
    const ids = new Set<string>();
    let focusId: string | undefined;
    if (document.activeElement instanceof HTMLElement) focusId = document.activeElement.dataset.controlId;
    let restore: HTMLElement | undefined;
    for (const control of controls as SandboxControl[]) {
      if (!control || typeof control.id !== "string" || !/^[a-zA-Z0-9_-]{1,80}$/.test(control.id) || ids.has(control.id)) return;
      ids.add(control.id);
      const send = (event: SandboxEvent) => worker?.postMessage({ type: "event", event });
      let element: HTMLElement;
      let focusTarget: HTMLElement;
      if (control.type === "text" && typeof control.text === "string" && control.text.length <= 400) {
        const text = document.createElement("p");
        text.textContent = control.text;
        element = focusTarget = text;
      } else if (control.type === "button" && typeof control.label === "string" && control.label.length <= 120) {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = control.label;
        button.disabled = control.disabled === true;
        button.addEventListener("click", () => send({ type: "press", id: control.id }));
        element = focusTarget = button;
      } else if (control.type === "input" && typeof control.label === "string" && control.label.length <= 120 &&
                 typeof control.value === "string" && control.value.length <= 400) {
        const label = document.createElement("label");
        label.textContent = control.label;
        const input = document.createElement("input");
        input.type = "text";
        input.maxLength = 400;
        input.value = control.value;
        input.addEventListener("input", () => send({ type: "input", id: control.id, value: input.value }));
        label.append(input);
        element = label;
        focusTarget = input;
      } else return;
      focusTarget.dataset.controlId = control.id;
      if (focusId === control.id) restore = focusTarget;
      fragment.append(element);
    }
    root.replaceChildren(fragment);
    restore?.focus();
    if (!ready) {
      ready = true;
      port?.postMessage({ type: "frame-ready" });
    }
  }

  const init = (event: MessageEvent) => {
    if (event.source !== parent || event.data?.type !== "void-sandbox-init" || event.ports.length !== 1) return;
    if (typeof event.data.script !== "string" || event.data.script.length > 32768) return;
    removeEventListener("message", init);
    port = event.ports[0];
    const source = new Blob([`"use strict";\n(${runtime})(${event.data.canWrite === true});\n`, event.data.script],
      { type: "text/javascript" });
    const url = URL.createObjectURL(source);
    try {
      worker = new Worker(url);
    } catch {
      showFailure();
      return;
    } finally {
      URL.revokeObjectURL(url);
    }
    worker.onmessage = ({ data }) => {
      const now = performance.now();
      if (now - messageWindow > 1000) {
        messageWindow = now;
        messageCount = 0;
      }
      if (++messageCount > 120) {
        showFailure();
        return;
      }
      if (data?.type === "view") render(data.controls);
      if (data?.type === "storage") port?.postMessage(data);
    };
    worker.onerror = (event) => {
      event.preventDefault();
      showFailure();
    };
    port.onmessage = ({ data }) => { worker?.postMessage(data); };
  };
  addEventListener("message", init);
}

export function sandboxDocument(nonce: string) {
  const runtime = JSON.stringify(workerRuntime.toString()).replaceAll("<", "\\u003c");
  return `<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'nonce-${nonce}'; style-src 'nonce-${nonce}'; worker-src blob:; connect-src 'none'; frame-src 'none'; base-uri 'none'; form-action 'none'">
<style nonce="${nonce}">
  :root { color-scheme: dark; background: #101011; color: #f4f4f5; font: 14px/1.5 Inter, system-ui, sans-serif }
  body { margin: 0; padding: 16px }
  main { display: grid; justify-items: start; gap: 12px; overflow-wrap: anywhere }
  p { margin: 0 }
  label { display: grid; gap: 4px; width: min(100%, 28rem); color: #a1a1a5 }
  input,button { box-sizing: border-box; border: 1px solid #38383b; border-radius: 6px; padding: 7px 10px; font: inherit }
  input { background: #080809; color: inherit; width: 100% }
  button { background: #f4f4f5; color: #080809; cursor: pointer }
  button:disabled { opacity: .55; cursor: default }
  :focus-visible { outline: 2px solid #a1a1a5; outline-offset: 2px }
</style><main aria-label="Extension content">Loading extension…</main>
<script nonce="${nonce}">(${frameRuntime.toString()})(${runtime});</script></html>`;
}
