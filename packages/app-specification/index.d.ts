export type ExtensionScopeV1 =
  | "workspaces:read"
  | "projects:read"
  | "storage:read"
  | "storage:write"
  | "tools:discover"
  | "tools:invoke"
  | "tools:execute"
  | "actions:invoke"
  | "knowledge:read"
  | "intelligence:read";

export type ExtensionModuleTypeV1 = "workspace.page" | "project.tab";

export interface ExtensionModuleV1 {
  id: string;
  type: ExtensionModuleTypeV1;
  title: string;
  entry?: string;
}

export interface ExtensionCollectionV1 {
  name: string;
  schemaPath: string;
  schemaVersion: number;
}

export interface ExtensionToolV1 {
  id: string;
  title: string;
  description: string;
  operation?: { type: "storage.count"; collection: string } | ({
    moduleId: string;
    collections: string[];
    allow: ("get" | "query" | "create" | "replace" | "remove")[];
  } & ({type:"action.v1"} | {type:"planner.v1"; inputSchema:object; outputSchema:object})) | null;
}

export interface ExtensionKnowledgeProviderV1 {
  id: string;
  title: string;
  collection: string;
  retrieval?: CollectionKnowledgeV1 | null;
}

export interface CollectionKnowledgeV1 {
  version: 1;
  kind: "storage.collection";
  moduleId: string;
  titleField: string;
  textField: string;
  listItemField?: string | null;
  eligibleField?: string | null;
}

export interface ExtensionManifestV1 {
  manifestVersion: 1;
  id: string;
  publisher: string;
  namespace: string;
  name: string;
  description: string;
  version: string;
  platformApi: {
    minimum: string;
    maximumExclusive: string;
  };
  modules: ExtensionModuleV1[];
  tools?: ExtensionToolV1[];
  knowledgeProviders?: ExtensionKnowledgeProviderV1[];
  permissions: {
    scopes: ExtensionScopeV1[];
  };
  runtime: {
    type: "declarative";
  } | { type: "sandbox"; entry: string; styles?: string };
  storage: {
    collections: ExtensionCollectionV1[];
  };
}
