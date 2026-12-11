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
  type: "note-board" | "whiteboard";
  lanes: { id: string; title: string }[];
  can_write: boolean;
}
export type WhiteboardElement = {
  kind: "rectangle" | "ellipse" | "text" | "line" | "arrow";
  x: number;
  y: number;
  x2: number;
  y2: number;
  text: string;
};
export type Whiteboard = { title: string; elements: WhiteboardElement[] };
export type BoardNote = { title: string; body: string; lane: string };
export class VoidApiError extends Error {
  constructor(status: number, message: string);
  readonly status: number;
}
export function createVoidTransport(
  options: ClientOptions,
): <T>(path: string, options?: RequestInit) => Promise<T>;
export function createStorageClient(options: ClientOptions): {
  collections(): Promise<{ name: string; schema_version: number }[]>;
  collection<T extends JsonObject = JsonObject>(name: string): RecordClient<T> & {
    get(id: string): Promise<RecordItem<T>>;
  };
};
export function createHostClient(options: ClientOptions): {
  modules(workspaceId: string, projectId?: string): Promise<HostedModule[]>;
  whiteboards(workspaceId: string, installationId: string, moduleId: string, projectId?: string):
    Pick<RecordClient<Whiteboard>, "list" | "create" | "replace"> & { get(id: string): Promise<RecordItem<Whiteboard>> };
  board(workspaceId: string, installationId: string, moduleId: string, projectId?: string): RecordClient<BoardNote>;
};
