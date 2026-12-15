"use client";

import React from "react";
import dynamic from "next/dynamic";
import { WorkspaceMarket } from "@/components/extensions/workspace-market";

const Loading = () => (
  <div className="p-6 text-xs font-mono text-text-muted">Loading…</div>
);

const DashboardHome = dynamic(() => import("@/app/(dashboard)/dashboard/page"), { loading: Loading });
const AiUsagePage = dynamic(() => import("@/app/(dashboard)/dashboard/ai-usage/page"), { loading: Loading });
const AiPage = dynamic(() => import("@/app/(dashboard)/dashboard/ai/page"), { loading: Loading });
const AppsPage = dynamic(() => import("@/app/(dashboard)/dashboard/apps/page"), { loading: Loading });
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

  if (path === "/dashboard") return <DashboardHome />;
  if (path === "/dashboard/ai-usage") return <AiUsagePage />;
  if (path === "/dashboard/ai") return <AiPage />;
  if (path === "/dashboard/apps") return <AppsPage />;
  if (path.startsWith("/dashboard/apps/")) return <HostedAppPage />;
  if (path === "/dashboard/calendar") return <CalendarPage />;
  if (path === "/dashboard/chat") return <ChatPage />;
  if (path === "/dashboard/competitions") return <CompetitionsPage />;
  if (path.startsWith("/dashboard/competitions/")) return <CompetitionDetailPage />;
  if (path === "/dashboard/developer") return <DeveloperPage />;
  if (path === "/dashboard/discover") return <DiscoverPage />;
  if (path === "/dashboard/lattice") return <LatticePage />;
  if (path === "/dashboard/market") return <WorkspaceMarket />;
  if (path.startsWith("/dashboard/market/")) {
    const appKey = decodeURIComponent(path.slice("/dashboard/market/".length).split("/")[0] || "");
    return <WorkspaceMarket appKey={appKey} />;
  }
  if (path === "/dashboard/members") return <MembersPage />;
  if (path === "/dashboard/profile") return <ProfilePage />;
  if (path === "/dashboard/projects") return <ProjectsPage />;
  if (path.startsWith("/dashboard/projects/")) return <ProjectDetailPage />;
  if (path === "/dashboard/researches") return <ResearchesPage />;
  if (path.startsWith("/dashboard/researches/")) return <ResearchDetailPage />;
  if (path === "/dashboard/settings") return <SettingsPage />;
  if (path === "/dashboard/tasks") return <TasksPage />;

  return <DashboardHome />;
});
