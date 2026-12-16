import { BridgeError } from "./app-bridge";

export function exportFile(name: unknown, bytes: unknown) {
  if (
    typeof name !== "string" ||
    !/^[a-z0-9][a-z0-9_-]{0,79}\.(png|json|pdf|svg|txt)$/i.test(name) ||
    /^(con|nul|aux|prn|com\d|lpt\d)\./i.test(name) ||
    !(bytes instanceof ArrayBuffer) ||
    !bytes.byteLength ||
    bytes.byteLength > 8 * 1024 * 1024
  ) {
    throw new BridgeError("bad_request", "Invalid file name, format or size.");
  }
  // SVG is an active document. Export it as source text to prevent accidental execution.
  return {
    name: /\.svg$/i.test(name) ? name + ".txt" : name,
    blob: new Blob([bytes], { type: "application/octet-stream" }),
  };
}

export function destination(node: {
  kind: string;
  id: string;
  installation?: string;
  module?: string;
  parent?: string;
  project?: string;
}) {
  const { kind, id, installation, module, parent, project } = node;
  if (kind === "record" && installation && module) {
    const record = "record=" + (parent || id) + (parent ? "&element=" + id : "");
    return project
      ? `/dashboard/projects/${project}?app=${installation}:${module}&${record}#project-apps`
      : `/dashboard/apps/${installation}/${module}?${record}`;
  }
  return `/dashboard/lattice?focus=${encodeURIComponent(id)}`;
}
