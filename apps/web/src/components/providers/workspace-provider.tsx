"use client";

import React, { createContext, useContext, useEffect, useState, useCallback } from "react";
import { useRouter } from "next/navigation";
import { ApiClient } from "@/lib/api";

export interface UserProfile {
  id: string;
  email?: string;
  display_name: string;
  avatar_url?: string;
  is_private_member: boolean;
  is_email_verified: boolean;
  developer_enabled?: boolean;
  scoped_workspace_id?: string;
  auth_provider?: string;
  occupation?: string;
  company_name?: string;
  designation?: string;
  bio?: string;
  location?: string;
  website_url?: string;
  github_url?: string;
  linkedin_url?: string;
  skills_tags?: string[];
  created_at?: string;
}

export interface WorkspaceItem {
  id: string;
  name: string;
  slug: string;
  description?: string;
  owner_id: string;
  allow_private_members: boolean;
  default_timezone: string;
  created_at: string;
  my_role?: string;
}

interface WorkspaceContextValue {
  user: UserProfile | null;
  workspaces: WorkspaceItem[];
  activeWorkspace: WorkspaceItem | null;
  loading: boolean;
  setActiveWorkspaceId: (id: string) => void;
  refreshWorkspaces: () => Promise<void>;
  setDeveloperPreference: (enabled: boolean) => Promise<void>;
  signOut: () => void;
}

const WorkspaceContext = createContext<WorkspaceContextValue | undefined>(undefined);

export function WorkspaceProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [user, setUser] = useState<UserProfile | null>(null);
  const [workspaces, setWorkspaces] = useState<WorkspaceItem[]>([]);
  const [activeWorkspaceId, setActiveIdState] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const warmWorkspaceRoutes = useCallback((wsId: string) => {
    ApiClient.prefetch(`/projects?workspace_id=${wsId}`);
    ApiClient.prefetch(`/competitions?workspace_id=${wsId}`);
    ApiClient.prefetch(`/researches?workspace_id=${wsId}`);
    ApiClient.prefetch(`/tasks?workspace_id=${wsId}`);
    ApiClient.prefetch(`/workspaces/${wsId}/members`);
  }, []);

  const loadContext = useCallback(async () => {
    // Hydrate synchronously from cache if available for instant page mount
    const cachedMe = ApiClient.getCached<UserProfile>("/auth/me");
    const cachedWs = ApiClient.getCached<WorkspaceItem[]>("/workspaces");
    if (cachedMe && cachedWs && cachedWs.length > 0) {
      setUser(cachedMe);
      setWorkspaces(cachedWs);
      const savedId = ApiClient.getActiveWorkspaceId();
      const matched = cachedWs.find((w) => w.id === savedId) || cachedWs[0];
      setActiveIdState(matched.id);
      setLoading(false);
      warmWorkspaceRoutes(matched.id);
    }

    try {
      const [meRes, wsRes] = await Promise.all([
        ApiClient.request<UserProfile>("/auth/me"),
        ApiClient.request<WorkspaceItem[]>("/workspaces"),
      ]);

      if (!meRes.success || !meRes.data) {
        ApiClient.clearTokens();
        router.replace("/login");
        return;
      }

      setUser(meRes.data);

      const list = wsRes.success && wsRes.data ? wsRes.data : [];
      if (list.length === 0) {
        router.replace("/onboarding/workspace");
        return;
      }

      setWorkspaces(list);
      const savedId = ApiClient.getActiveWorkspaceId();
      const matched = list.find((w) => w.id === savedId) || list[0];
      setActiveIdState(matched.id);
      ApiClient.setActiveWorkspaceId(matched.id);
      warmWorkspaceRoutes(matched.id);
    } catch {
      router.replace("/login");
    } finally {
      setLoading(false);
    }
  }, [router, warmWorkspaceRoutes]);

  useEffect(() => {
    loadContext();
  }, [loadContext]);

  const setActiveWorkspaceId = (id: string) => {
    setActiveIdState(id);
    ApiClient.setActiveWorkspaceId(id);
  };

  const signOut = () => {
    ApiClient.clearTokens();
    router.push("/login");
  };

  const activeWorkspace = workspaces.find((w) => w.id === activeWorkspaceId) || workspaces[0] || null;

  return (
    <WorkspaceContext.Provider
      value={{
        user,
        workspaces,
        activeWorkspace,
        loading,
        setActiveWorkspaceId,
        refreshWorkspaces: loadContext,
        setDeveloperPreference: async (enabled) => {
          const result = await ApiClient.request<UserProfile>("/auth/me/developer", {
            method: "PUT", body: JSON.stringify({ enabled }),
          });
          if (!result.success || !result.data) throw new Error(result.error?.message ?? "Developer access could not be changed.");
          setUser(result.data);
        },
        signOut,
      }}
    >
      {children}
    </WorkspaceContext.Provider>
  );
}

export function useWorkspace() {
  const ctx = useContext(WorkspaceContext);
  if (!ctx) {
    throw new Error("useWorkspace must be used within WorkspaceProvider");
  }
  return ctx;
}
