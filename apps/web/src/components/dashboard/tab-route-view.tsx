"use client";

import React, { createContext, useContext } from "react";
import dynamic from "next/dynamic";
import { WorkspaceMarket } from "@/components/extensions/workspace-market";

const TabHrefContext = createContext<string | null>(null);

export function useTabSegment(index: number, fallback?: string): string {
  const tabHref = useContext(TabHrefContext);
  if (!tabHref) return fallback || "";
  const path = tabHref.split("?")[0].split("#")[0];
  const parts = path.split("/").filter(Boolean);
  return parts[index] ?? fallback ?? "";
}

export function useTabQueryParam(
  key: string,
  fallback: string | null = null,
): string | null {
  const tabHref = useContext(TabHrefContext);
  if (!tabHref) return fallback;
  const qIndex = tabHref.indexOf("?");
  if (qIndex === -1) return null;
  const search = tabHref.slice(qIndex + 1).split("#")[0];
  return new URLSearchParams(search).get(key);
}

const Loading = () => (
  <div className="p-6 text-xs font-mono text-text-muted">Loading…</div>
);

const DashboardHome = dynamic(() => import("@/app/(dashboard)/dashboard/page"), { loading: Loading });
const AiUsagePage = dynamic(() => import("@/app/(dashboard)/dashboard/ai-usage/page"), { loading: Loading });
const AiPage = dynamic(() => import("@/app/(dashboard)/dashboard/ai/page"), { loading: Loading });
const AppsPage = dynamic(() => import("@/app/(dashboard)/dashboard/apps/page"), { loading: Loading });
const DevSessionPage = dynamic(
  () => import("@/app/(dashboard)/dashboard/apps/dev/[sessionId]/page"),
  { loading: Loading },
);
const HostedAppPage = dynamic(
  () => import("@/app/(dashboard)/dashboard/apps/[installationId]/[moduleId]/page"),
  { loading: Loading },
);
const CalendarPage = dynamic(() => import("@/app/(dashboard)/dashboard/calendar/page"), { loading: Loading });
const ChatPage = dynamic(() => import("@/app/(dashboard)/dashboard/chat/page"), { loading: Loading });
const CompetitionsPage = dynamic(() => import("@/app/(dashboard)/dashboard/competitions/page"), { loading: Loading });
const CompetitionDetailPage = dynamic(
  () => import("@/app/(dashboard)/dashboard/competitions/[id]/page"),
  { loading: Loading },
);
const DeveloperPage = dynamic(() => import("@/app/(dashboard)/dashboard/developer/page"), { loading: Loading });
const DiscoverPage = dynamic(() => import("@/app/(dashboard)/dashboard/discover/page"), { loading: Loading });
const LatticePage = dynamic(() => import("@/app/(dashboard)/dashboard/lattice/page"), { loading: Loading });
const MembersPage = dynamic(() => import("@/app/(dashboard)/dashboard/members/page"), { loading: Loading });
const ProfilePage = dynamic(() => import("@/app/(dashboard)/dashboard/profile/page"), { loading: Loading });
const ProjectsPage = dynamic(() => import("@/app/(dashboard)/dashboard/projects/page"), { loading: Loading });
const ProjectDetailPage = dynamic(
  () => import("@/app/(dashboard)/dashboard/projects/[id]/page"),
  { loading: Loading },
);
const ResearchesPage = dynamic(() => import("@/app/(dashboard)/dashboard/researches/page"), { loading: Loading });
const ResearchDetailPage = dynamic(
  () => import("@/app/(dashboard)/dashboard/researches/[id]/page"),
  { loading: Loading },
);
const SettingsPage = dynamic(() => import("@/app/(dashboard)/dashboard/settings/page"), { loading: Loading });
const TasksPage = dynamic(() => import("@/app/(dashboard)/dashboard/tasks/page"), { loading: Loading });

export function isFullBleedRoute(href: string): boolean {
  const path = href.split("?")[0].split("#")[0];
  return (
    (path.startsWith("/dashboard/apps/") && path !== "/dashboard/apps") ||
    path === "/dashboard/lattice"
  );
}

export const TabRouteView = React.memo(function TabRouteView({
  href,
}: {
  href: string;
}) {
  const path = href.split("?")[0].split("#")[0];

  let node: React.ReactNode;
  if (path === "/dashboard") node = <DashboardHome />;
  else if (path === "/dashboard/ai-usage") node = <AiUsagePage />;
  else if (path === "/dashboard/ai") node = <AiPage />;
  else if (path === "/dashboard/apps") node = <AppsPage />;
  else if (path.startsWith("/dashboard/apps/dev/")) node = <DevSessionPage />;
  else if (path.startsWith("/dashboard/apps/")) node = <HostedAppPage />;
  else if (path === "/dashboard/calendar") node = <CalendarPage />;
  else if (path === "/dashboard/chat") node = <ChatPage />;
  else if (path === "/dashboard/competitions") node = <CompetitionsPage />;
  else if (path.startsWith("/dashboard/competitions/")) node = <CompetitionDetailPage />;
  else if (path === "/dashboard/developer") node = <DeveloperPage />;
  else if (path === "/dashboard/discover") node = <DiscoverPage />;
  else if (path === "/dashboard/lattice") node = <LatticePage />;
  else if (path === "/dashboard/market") node = <WorkspaceMarket />;
  else if (path.startsWith("/dashboard/market/")) {
    const appKey = decodeURIComponent(path.slice("/dashboard/market/".length).split("/")[0] || "");
    node = <WorkspaceMarket appKey={appKey} />;
  } else if (path === "/dashboard/members") node = <MembersPage />;
  else if (path === "/dashboard/profile") node = <ProfilePage />;
  else if (path === "/dashboard/projects") node = <ProjectsPage />;
  else if (path.startsWith("/dashboard/projects/")) node = <ProjectDetailPage />;
  else if (path === "/dashboard/researches") node = <ResearchesPage />;
  else if (path.startsWith("/dashboard/researches/")) node = <ResearchDetailPage />;
  else if (path === "/dashboard/settings") node = <SettingsPage />;
  else if (path === "/dashboard/tasks") node = <TasksPage />;
  else node = <DashboardHome />;

  return <TabHrefContext.Provider value={href}>{node}</TabHrefContext.Provider>;
});
