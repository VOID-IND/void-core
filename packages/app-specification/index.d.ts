export type ExtensionScopeV1 =
  | "workspaces:read"
  | "projects:read"
  | "storage:read"
  | "storage:write"
  | "tools:discover"
  | "tools:invoke";

export type ExtensionModuleTypeV1 = "workspace.page" | "project.tab";

export interface ExtensionModuleV1 {
  id: string;
  type: ExtensionModuleTypeV1;
  title: string;
  entry: string;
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
  operation?: { type: "storage.count"; collection: string } | null;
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
  permissions: {
    scopes: ExtensionScopeV1[];
  };
  runtime: {
    type: "declarative";
  };
  storage: {
    collections: ExtensionCollectionV1[];
  };
}
