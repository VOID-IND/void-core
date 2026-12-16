export type Json = null | boolean | number | string | Json[] | { [key: string]: Json };
export type JsonObject = { [key: string]: Json };
export interface ClientOptions {
  /** Absolute base URL including /api/v1. */
  baseUrl: string;
  getToken: () => string | null | Promise<string | null>;
  refreshSession?: () => Promise<boolean>;
  fetcher?: typeof fetch;
}
export interface RecordItem<T extends JsonObject> {
  id: string;
  revision?: number;
  schema_version: number;
  data: T;
  created_at: string;
  updated_at: string;
}
export interface RecordPage<T extends JsonObject> {
  items: RecordItem<T>[];
  next_cursor: string | null;
}
export interface RecordClient<T extends JsonObject> {
  list(options?: { after?: string; limit?: number }): Promise<RecordPage<T>>;
  create(data: T): Promise<RecordItem<T>>;
  replace(id: string, data: T): Promise<RecordItem<T>>;
  remove(id: string): Promise<void>;
}
export interface HostedModule {
  installation_id: string;
  version_id: string;
  module_id: string;
  title: string;
  type: "note-board" | "whiteboard" | "sandbox-worker" | "app";
  installation_revision: number;
  lanes: { id: string; title: string }[];
  can_write: boolean;
  lattice_enabled?: boolean;
  /** Set for code apps (`type: "app"`). */
  app_id?: string | null;
  app_version?: string | null;
  artifact_digest?: string | null;
}
export type WhiteboardElement = {
  id?: string;
  kind: "rectangle" | "diamond" | "ellipse" | "text" | "line" | "arrow" | "freedraw";
  x: number;
  y: number;
  x2: number;
  y2: number;
  text: string;
  strokeColor?: string;
  backgroundColor?: string;
  fillStyle?: "solid" | "hachure" | "cross-hatch";
  strokeWidth?: number;
  strokeStyle?: "solid" | "dashed" | "dotted";
  roughness?: number;
  opacity?: number;
  fontSize?: number;
  fontFamily?: "sans" | "mono" | "hand";
  roundness?: boolean;
  angle?: number;
  locked?: boolean;
  points?: { x: number; y: number }[];
};
export type Whiteboard = {
  title: string;
  elements: WhiteboardElement[];
  appState?: {
    viewBackgroundColor?: string;
    scrollX?: number;
    scrollY?: number;
    zoom?: number;
    gridEnabled?: boolean;
  };
};
export type BoardNote = { title: string; body: string; lane: string };
export class VoidApiError extends Error {
  constructor(status: number, message: string);
  readonly status: number;
}
export function createVoidTransport(
  options: ClientOptions,
): <T>(path: string, options?: RequestInit) => Promise<T>;
export function createStorageClient(options: ClientOptions): {
  command(body: JsonObject): Promise<JsonObject>;
  collections(): Promise<{ name: string; schema_version: number }[]>;
  collection<T extends JsonObject = JsonObject>(name: string): RecordClient<T> & {
    get(id: string): Promise<RecordItem<T>>;
  };
};
export function createHostClient(options: ClientOptions): {
  modules(workspaceId: string, projectId?: string): Promise<HostedModule[]>;
  sandbox(workspaceId: string, installationId: string, moduleId: string, revision: number, signal?: AbortSignal): {
    load(): Promise<{ script: string; can_write: boolean }>;
    check(): Promise<void>;
    records: RecordClient<JsonObject> & { get(id: string): Promise<RecordItem<JsonObject>> };
  };
  whiteboards(workspaceId: string, installationId: string, moduleId: string, projectId?: string):
    Pick<RecordClient<Whiteboard>, "list" | "create" | "replace"> & { get(id: string): Promise<RecordItem<Whiteboard>> };
  board(workspaceId: string, installationId: string, moduleId: string, projectId?: string): RecordClient<BoardNote> & { get(id:string): Promise<RecordItem<BoardNote>> };
};


export type SandboxControl =
  | { type: "text"; id: string; text: string }
  | { type: "input"; id: string; label: string; value: string }
  | { type: "button"; id: string; label: string; disabled?: boolean };
export type SandboxEvent = { id: string; type: "input"; value: string } | { id: string; type: "press" };

/** The voidUI global injected into a verified classic worker script. */
export interface SandboxWorkerApi {
  readonly canWrite: boolean;
  render(controls: SandboxControl[]): void;
  onEvent(listener: (event: SandboxEvent) => void): void;
  storage: RecordClient<JsonObject> & { get(id: string): Promise<RecordItem<JsonObject>> };
}

export interface ElementProviderV1 {
  version: 1;
  moduleId: string;
  collection: string;
  type: string;
  primitive: "visual" | "document" | "entity" | "dataset";
  titleField: string;
}
