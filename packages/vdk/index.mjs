const routeSegment = /^[a-z0-9][a-z0-9-]{0,80}$/i;

function segment(value) {
  if (typeof value !== "string" || !routeSegment.test(value)) {
    throw new TypeError("Invalid VOID route identifier.");
  }
  return value;
}

export class VoidApiError extends Error {
  constructor(status, message) {
    super(message);
    this.name = "VoidApiError";
    this.status = status;
  }
}

export function createVoidTransport({ baseUrl, getToken, refreshSession, fetcher = globalThis.fetch }) {
  const url = new URL(baseUrl);
  const loopback = ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
  if (
    url.username || url.password || url.search || url.hash ||
    !(url.protocol === "https:" || (url.protocol === "http:" && loopback))
  ) {
    throw new TypeError("VOID API requires HTTPS or a local loopback URL.");
  }

  return async (path, options = {}) => {
    if (!path.startsWith("/") || path.startsWith("//") || path.includes("\\")) {
      throw new TypeError("Expected a VOID API path.");
    }
    const token = await getToken();
    if (!token) throw new VoidApiError(401, "A VOID access token is required.");
    const headers = new Headers(options.headers);
    headers.set("Authorization", `Bearer ${token}`);
    headers.set("Accept", "application/json");
    const target = `${url.href.replace(/\/$/, "")}${path}`;
    const fetchOptions = { ...options, headers, cache: "no-store", redirect: "error", credentials: "omit" };
    let response = await fetcher(target, fetchOptions);
    if (response.status === 401 && refreshSession && await refreshSession()) {
      const renewed = await getToken();
      if (renewed) {
        headers.set("Authorization", `Bearer ${renewed}`);
        response = await fetcher(target, fetchOptions);
      }
    }
    if (response.status === 204) return undefined;
    const payload = await response.json().catch(() => null);
    if (!response.ok || payload?.success !== true) {
      const detail = payload?.error?.message || payload?.detail;
      throw new VoidApiError(response.status, typeof detail === "string" ? detail : "VOID request failed.");
    }
    return payload.data;
  };
}

function query(options) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(options)) {
    if (value !== undefined && value !== null) params.set(key, String(value));
  }
  return params.size ? `?${params}` : "";
}

function json(method, data) {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) };
}

function records(request, path, context = {}) {
  return {
    list: ({ after, limit } = {}) => request(path + query({ ...context, after, limit })),
    create: (data) => request(path + query(context), json("POST", data)),
    replace: (id, data) => request(`${path}/${segment(id)}${query(context)}`, json("PUT", data)),
    remove: (id) => request(`${path}/${segment(id)}${query(context)}`, { method: "DELETE" }),
  };
}

export function createStorageClient(options) {
  const request = createVoidTransport(options);
  const root = "/extension-storage/collections";
  return {
    command: (body) => request("/extension-storage/commands", json("POST", body)),
    collections: () => request(root),
    collection(name) {
      const path = `${root}/${segment(name)}/records`;
      return { ...records(request, path), get: (id) => request(`${path}/${segment(id)}`) };
    },
  };
}

export function createHostClient(options) {
  const request = createVoidTransport(options);
  const root = (workspaceId) => `/extension-host/workspaces/${segment(workspaceId)}/modules`;
  return {
    async modules(workspaceId, projectId) {
      const modules = [];
      let cursor;
      do {
        const page = await request(root(workspaceId) + query({ project_id: projectId, before: cursor }));
        modules.push(...page.items);
        cursor = page.next_cursor;
      } while (cursor);
      return modules;
    },
    sandbox(workspaceId, installationId, moduleId, revision, signal) {
      if (!Number.isSafeInteger(revision) || revision < 1) throw new TypeError("A sandbox installation revision is required.");
      const modulePath = `/workspaces/${segment(workspaceId)}/modules/${segment(installationId)}/${segment(moduleId)}/sandbox`;
      const sourcePath = `/extension-host${modulePath}${query({ revision })}`;
      const recordPath = `/extension-storage${modulePath}/records`;
      const send = (path, options) => request(path, { ...options, signal });
      return {
        load: () => send(sourcePath),
        check: () => send(sourcePath, { method: "HEAD" }),
        records: {
          ...records(send, recordPath, { revision }),
          get: (id) => send(`${recordPath}/${segment(id)}${query({ revision })}`),
        },
      };
    },
    whiteboards(workspaceId, installationId, moduleId, projectId) {
      const path = `/extension-storage/workspaces/${segment(workspaceId)}/modules/${segment(installationId)}/${segment(moduleId)}/records`;
      const { list, create, replace } = records(request, path, { project_id: projectId });
      return {
        list, create, replace,
        get: (id) => request(`${path}/${segment(id)}` + query({ project_id: projectId })),
      };
    },
    board(workspaceId, installationId, moduleId, projectId) {
      const path = `${root(workspaceId)}/${segment(installationId)}/${segment(moduleId)}/notes`;
      return {
        ...records(request, path, { project_id: projectId }),
        get: (id) => request(`${path}/${segment(id)}` + query({ project_id: projectId })),
      };
    },
  };
}
