"use client";

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  BookOpen,
  Bot,
  Calendar,
  CheckSquare,
  Code2,
  Compass,
  FolderKanban,
  History,
  Layers,
  LayoutPanelTop,
  MessageSquare,
  Network,
  Plus,
  Settings,
  Store,
  Trophy,
  UserCircle,
  Users,
  X,
} from "lucide-react";
import type { HostedModule } from "@void-platform/vdk";
import { useWorkspace } from "@/components/providers/workspace-provider";
import { useHostedModules } from "@/components/extensions/extension-client";
import { isFullBleedRoute, TabRouteView } from "@/components/dashboard/tab-route-view";

export interface DashboardTab {
  id: string;
  href: string;
  title: string;
  iconKey: string;
}

interface TabContextValue {
  tabs: DashboardTab[];
  activeTabId: string;
  mountedIds: string[];
  closedTabs: DashboardTab[];
  openTab: (href?: string, title?: string) => void;
  activateTab: (id: string) => void;
  closeTab: (id: string) => void;
  restoreClosedTab: (id?: string) => void;
  setActiveTabTitle: (title: string) => void;
}

const TabContext = createContext<TabContextValue | undefined>(undefined);

const MAX_CLOSED_TABS = 20;

function makeId() {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `tab-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function resolveRouteMeta(
  href: string,
  hostedModules?: HostedModule[],
): { title: string; iconKey: string } {
  const path = href.split("?")[0].split("#")[0];

  if (path.startsWith("/dashboard/apps/")) {
    const parts = path.split("/").filter(Boolean);
    const installationId = parts[2];
    const moduleId = parts[3];
    const mod = hostedModules?.find(
      (m) => m.installation_id === installationId && m.module_id === moduleId,
    );
    return { title: mod?.title || "App", iconKey: "apps" };
  }

  const staticRoutes: Record<string, { title: string; iconKey: string }> = {
    "/dashboard": { title: "Today & Command", iconKey: "today" },
    "/dashboard/tasks": { title: "Tasks & Issues", iconKey: "tasks" },
    "/dashboard/calendar": { title: "Calendar", iconKey: "calendar" },
    "/dashboard/ai": { title: "Void Agent", iconKey: "ai" },
    "/dashboard/developer": { title: "Developer", iconKey: "developer" },
    "/dashboard/profile": { title: "My Profile", iconKey: "profile" },
    "/dashboard/lattice": { title: "Lattice", iconKey: "lattice" },
    "/dashboard/projects": { title: "Projects", iconKey: "projects" },
    "/dashboard/competitions": { title: "Hackathons", iconKey: "competitions" },
    "/dashboard/researches": { title: "Researches", iconKey: "researches" },
    "/dashboard/discover": { title: "Discover", iconKey: "discover" },
    "/dashboard/chat": { title: "Chat", iconKey: "chat" },
    "/dashboard/ai-usage": { title: "AI Usage", iconKey: "ai-usage" },
    "/dashboard/apps": { title: "All Apps", iconKey: "apps" },
    "/dashboard/market": { title: "Market", iconKey: "market" },
    "/dashboard/members": { title: "Members", iconKey: "members" },
    "/dashboard/settings": { title: "Settings", iconKey: "settings" },
  };

  if (staticRoutes[path]) return staticRoutes[path];
  if (path.startsWith("/dashboard/projects/")) return { title: "Project", iconKey: "projects" };
  if (path.startsWith("/dashboard/competitions/")) return { title: "Event", iconKey: "competitions" };
  if (path.startsWith("/dashboard/researches/")) return { title: "Research", iconKey: "researches" };
  if (path.startsWith("/dashboard/market/")) return { title: "Market App", iconKey: "market" };
  return { title: "Workspace", iconKey: "today" };
}

function TabIcon({ iconKey }: { iconKey: string }) {
  const cls = "w-3.5 h-3.5 shrink-0 text-text-muted";
  switch (iconKey) {
    case "tasks":
      return <CheckSquare className={cls} aria-hidden />;
    case "calendar":
      return <Calendar className={cls} aria-hidden />;
    case "ai":
      return <Bot className={cls} aria-hidden />;
    case "developer":
      return <Code2 className={cls} aria-hidden />;
    case "profile":
      return <UserCircle className={cls} aria-hidden />;
    case "lattice":
      return <Network className={cls} aria-hidden />;
    case "projects":
      return <FolderKanban className={cls} aria-hidden />;
    case "competitions":
      return <Trophy className={cls} aria-hidden />;
    case "researches":
      return <BookOpen className={cls} aria-hidden />;
    case "discover":
      return <Compass className={cls} aria-hidden />;
    case "chat":
      return <MessageSquare className={cls} aria-hidden />;
    case "ai-usage":
      return <Activity className={cls} aria-hidden />;
    case "apps":
      return <LayoutPanelTop className={cls} aria-hidden />;
    case "market":
      return <Store className={cls} aria-hidden />;
    case "members":
      return <Users className={cls} aria-hidden />;
    case "settings":
      return <Settings className={cls} aria-hidden />;
    default:
      return <Layers className={cls} aria-hidden />;
  }
}

export function DashboardTabsProvider({
  children,
}: {
  children: React.ReactNode;
}) {
  const { activeWorkspace } = useWorkspace();
  const workspaceId = activeWorkspace?.id;
  const hostedModulesQuery = useHostedModules(workspaceId);
  const hostedModules = hostedModulesQuery.data;
  const pathname = usePathname();
  const router = useRouter();
  const [currentHref, setCurrentHref] = useState(pathname);

  useEffect(() => {
    const qs = typeof window !== "undefined" ? window.location.search : "";
    setCurrentHref(qs ? `${pathname}${qs}` : pathname);
  }, [pathname]);

  const storageKey = `void_dashboard_tabs_v1_${workspaceId || "default"}`;
  const [tabs, setTabs] = useState<DashboardTab[]>(() => {
    const meta = resolveRouteMeta(currentHref, hostedModules);
    return [{ id: "tab-initial", href: currentHref, title: meta.title, iconKey: meta.iconKey }];
  });
  const [activeTabId, setActiveTabId] = useState<string>("tab-initial");
  const [mountedIds, setMountedIds] = useState<string[]>(["tab-initial"]);
  const [closedTabs, setClosedTabs] = useState<DashboardTab[]>([]);
  const hydratedKeyRef = useRef<string>("");
  const skipNextRouteSyncRef = useRef(false);

  const ensureMounted = useCallback((id: string) => {
    setMountedIds((prev) => (prev.includes(id) ? prev : [...prev, id]));
  }, []);

  // Hydrate tabs from sessionStorage per workspace
  useEffect(() => {
    if (hydratedKeyRef.current === storageKey) return;
    hydratedKeyRef.current = storageKey;
    try {
      const raw = window.sessionStorage.getItem(storageKey);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed?.tabs) && parsed.tabs.length > 0) {
          const restoredTabs: DashboardTab[] = parsed.tabs;
          const active =
            restoredTabs.find((t) => t.id === parsed.activeTabId) || restoredTabs[0];
          const meta = resolveRouteMeta(currentHref, hostedModules);
          // Sync the active tab to the current URL on mount
          const synced = restoredTabs.map((t) =>
            t.id === active.id
              ? { ...t, href: currentHref, title: meta.title, iconKey: meta.iconKey }
              : t,
          );
          setTabs(synced);
          setActiveTabId(active.id);
          setMountedIds([active.id]);
          setClosedTabs(Array.isArray(parsed.closedTabs) ? parsed.closedTabs : []);
          return;
        }
      }
    } catch {
      // Ignore storage read errors
    }
    const meta = resolveRouteMeta(currentHref, hostedModules);
    const id = makeId();
    setTabs([{ id, href: currentHref, title: meta.title, iconKey: meta.iconKey }]);
    setActiveTabId(id);
    setMountedIds([id]);
    setClosedTabs([]);
  }, [storageKey, currentHref, hostedModules]);

  // Persist tabs to sessionStorage
  useEffect(() => {
    if (hydratedKeyRef.current !== storageKey) return;
    try {
      window.sessionStorage.setItem(
        storageKey,
        JSON.stringify({ tabs, activeTabId, closedTabs }),
      );
    } catch {
      // Ignore storage write errors
    }
  }, [storageKey, tabs, activeTabId, closedTabs]);

  // Keep active tab synced with Next.js route changes
  useEffect(() => {
    if (skipNextRouteSyncRef.current) {
      skipNextRouteSyncRef.current = false;
      return;
    }
    const meta = resolveRouteMeta(currentHref, hostedModules);
    setTabs((prev) =>
      prev.map((tab) =>
        tab.id === activeTabId
          ? { ...tab, href: currentHref, title: meta.title, iconKey: meta.iconKey }
          : tab,
      ),
    );
  }, [currentHref, activeTabId, hostedModules]);

  const openTab = useCallback(
    (href = "/dashboard", title?: string) => {
      const meta = resolveRouteMeta(href, hostedModules);
      const next: DashboardTab = {
        id: makeId(),
        href,
        title: title || meta.title,
        iconKey: meta.iconKey,
      };
      skipNextRouteSyncRef.current = true;
      setTabs((prev) => [...prev, next]);
      setActiveTabId(next.id);
      ensureMounted(next.id);
      if (href !== currentHref) {
        router.push(href);
      }
    },
    [hostedModules, currentHref, router, ensureMounted],
  );

  const activateTab = useCallback(
    (id: string) => {
      const target = tabs.find((t) => t.id === id);
      if (!target || id === activeTabId) return;
      const alreadyMounted = mountedIds.includes(id);
      setActiveTabId(id);
      ensureMounted(id);
      if (typeof window !== "undefined" && window.location.pathname + window.location.search !== target.href) {
        if (alreadyMounted) {
          // Instant switch without Next.js router navigation so hidden tabs keep full state
          window.history.replaceState(null, "", target.href);
        } else {
          skipNextRouteSyncRef.current = true;
          router.push(target.href);
        }
      }
    },
    [tabs, activeTabId, mountedIds, router, ensureMounted],
  );

  const closeTab = useCallback(
    (id: string) => {
      const idx = tabs.findIndex((t) => t.id === id);
      if (idx === -1) return;
      const closing = tabs[idx];
      setClosedTabs((prev) => [closing, ...prev.filter((c) => c.id !== closing.id)].slice(0, MAX_CLOSED_TABS));
      setMountedIds((prev) => prev.filter((m) => m !== id));

      if (tabs.length === 1) {
        const meta = resolveRouteMeta("/dashboard", hostedModules);
        const fresh: DashboardTab = {
          id: makeId(),
          href: "/dashboard",
          title: meta.title,
          iconKey: meta.iconKey,
        };
        skipNextRouteSyncRef.current = true;
        setTabs([fresh]);
        setActiveTabId(fresh.id);
        setMountedIds([fresh.id]);
        if (currentHref !== "/dashboard") router.push("/dashboard");
        return;
      }

      const nextTabs = tabs.filter((t) => t.id !== id);
      setTabs(nextTabs);

      if (id === activeTabId) {
        const nextActive = nextTabs[Math.min(idx, nextTabs.length - 1)];
        const alreadyMounted = mountedIds.includes(nextActive.id);
        setActiveTabId(nextActive.id);
        ensureMounted(nextActive.id);
        if (typeof window !== "undefined" && window.location.pathname + window.location.search !== nextActive.href) {
          if (alreadyMounted) {
            window.history.replaceState(null, "", nextActive.href);
          } else {
            skipNextRouteSyncRef.current = true;
            router.push(nextActive.href);
          }
        }
      }
    },
    [tabs, activeTabId, mountedIds, hostedModules, currentHref, router, ensureMounted],
  );

  const restoreClosedTab = useCallback(
    (id?: string) => {
      if (closedTabs.length === 0) return;
      const target = id ? closedTabs.find((c) => c.id === id) : closedTabs[0];
      if (!target) return;
      const restored: DashboardTab = { ...target, id: makeId() };
      setClosedTabs((prev) => prev.filter((c) => c.id !== target.id));
      skipNextRouteSyncRef.current = true;
      setTabs((prev) => [...prev, restored]);
      setActiveTabId(restored.id);
      ensureMounted(restored.id);
      if (restored.href !== currentHref) {
        router.push(restored.href);
      }
    },
    [closedTabs, currentHref, router, ensureMounted],
  );

  const setActiveTabTitle = useCallback(
    (title: string) => {
      if (!title.trim()) return;
      setTabs((prev) =>
        prev.map((t) => (t.id === activeTabId ? { ...t, title: title.trim() } : t)),
      );
    },
    [activeTabId],
  );

  const value = useMemo(
    () => ({
      tabs,
      activeTabId,
      mountedIds,
      closedTabs,
      openTab,
      activateTab,
      closeTab,
      restoreClosedTab,
      setActiveTabTitle,
    }),
    [tabs, activeTabId, mountedIds, closedTabs, openTab, activateTab, closeTab, restoreClosedTab, setActiveTabTitle],
  );

  return <TabContext.Provider value={value}>{children}</TabContext.Provider>;
}

export function useDashboardTabs() {
  const ctx = useContext(TabContext);
  if (!ctx) {
    throw new Error("useDashboardTabs must be used within DashboardTabsProvider");
  }
  return ctx;
}

export function DashboardTabBar() {
  const {
    tabs,
    activeTabId,
    closedTabs,
    openTab,
    activateTab,
    closeTab,
    restoreClosedTab,
  } = useDashboardTabs();
  const [historyOpen, setHistoryOpen] = useState(false);
  const tabRefs = useRef<Record<string, HTMLDivElement | null>>({});
  const historyRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = tabRefs.current[activeTabId];
    el?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [activeTabId]);

  useEffect(() => {
    if (!historyOpen) return;
    const onDown = (e: MouseEvent) => {
      if (!historyRef.current?.contains(e.target as Node)) {
        setHistoryOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setHistoryOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [historyOpen]);

  return (
    <div
      className="h-9 shrink-0 border-b border-border-subtle bg-surface-primary flex items-center select-none z-20"
      aria-label="Open workspace tabs"
    >
      {/* Scrollable single-row tab strip */}
      <div
        role="tablist"
        aria-label="Dashboard tabs"
        className="flex-1 min-w-0 h-full flex items-stretch overflow-x-auto overflow-y-hidden [scrollbar-width:none] [&::-webkit-scrollbar]:hidden touch-pan-x"
      >
        {tabs.map((tab) => {
          const isActive = tab.id === activeTabId;
          return (
            <div
              key={tab.id}
              ref={(node) => {
                tabRefs.current[tab.id] = node;
              }}
              className={`group relative flex items-center min-w-[116px] max-w-[184px] sm:min-w-[132px] sm:max-w-[210px] shrink-0 border-r border-border-subtle transition-colors duration-150 ${
                isActive
                  ? "bg-canvas text-text-primary"
                  : "bg-surface-primary text-text-secondary hover:bg-surface-secondary hover:text-text-primary"
              }`}
            >
              {isActive && (
                <span
                  aria-hidden
                  className="pointer-events-none absolute inset-x-0 bottom-0 border-b-2 border-text-primary"
                />
              )}
              <button
                type="button"
                role="tab"
                aria-selected={isActive}
                onClick={() => activateTab(tab.id)}
                onAuxClick={(e) => {
                  if (e.button === 1) {
                    e.preventDefault();
                    closeTab(tab.id);
                  }
                }}
                className="flex-1 min-w-0 h-full px-2.5 flex items-center gap-2 text-left text-xs font-medium truncate focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-text-secondary"
              >
                <TabIcon iconKey={tab.iconKey} />
                <span className="truncate">{tab.title}</span>
              </button>
              <button
                type="button"
                aria-label={`Close ${tab.title}`}
                onClick={(e) => {
                  e.stopPropagation();
                  closeTab(tab.id);
                }}
                className={`mr-1.5 p-1 rounded-[4px] text-text-muted hover:text-text-primary hover:bg-surface-hover transition-opacity duration-100 ${
                  isActive
                    ? "opacity-100"
                    : "opacity-75 sm:opacity-0 sm:group-hover:opacity-100 sm:group-focus-within:opacity-100"
                }`}
              >
                <X className="w-3 h-3" aria-hidden />
              </button>
            </div>
          );
        })}
      </div>

      {/* Pinned New Tab & Recently Closed controls */}
      <div className="shrink-0 h-full flex items-center gap-0.5 px-1.5 border-l border-border-subtle bg-surface-primary">
        <button
          type="button"
          onClick={() => openTab("/dashboard")}
          aria-label="New tab"
          title="New tab"
          className="p-1.5 rounded-[5px] text-text-muted hover:text-text-primary hover:bg-surface-hover transition-colors"
        >
          <Plus className="w-3.5 h-3.5" aria-hidden />
        </button>

        <div className="relative" ref={historyRef}>
          <button
            type="button"
            disabled={closedTabs.length === 0}
            onClick={() => setHistoryOpen((v) => !v)}
            aria-label="Recently closed tabs"
            aria-expanded={historyOpen}
            title={
              closedTabs.length > 0
                ? `Restore recently closed (${closedTabs.length})`
                : "No recently closed tabs"
            }
            className="p-1.5 rounded-[5px] text-text-muted hover:text-text-primary hover:bg-surface-hover disabled:opacity-35 disabled:pointer-events-none transition-colors"
          >
            <History className="w-3.5 h-3.5" aria-hidden />
          </button>

          {historyOpen && closedTabs.length > 0 && (
            <div
              role="menu"
              aria-label="Recently closed tabs"
              className="absolute right-0 top-full mt-1.5 w-64 max-w-[calc(100vw-1rem)] rounded-[8px] border border-border-primary bg-surface-elevated shadow-2xl py-1 z-50"
            >
              <div className="px-2.5 py-1.5 flex items-center justify-between border-b border-border-subtle">
                <span className="text-[11px] font-mono text-text-muted uppercase tracking-wider">
                  Recently closed
                </span>
                <button
                  type="button"
                  onClick={() => {
                    restoreClosedTab();
                    setHistoryOpen(false);
                  }}
                  className="text-[11px] font-medium text-text-primary hover:underline"
                >
                  Reopen last
                </button>
              </div>
              <div className="max-h-60 overflow-y-auto py-0.5">
                {closedTabs.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      restoreClosedTab(item.id);
                      setHistoryOpen(false);
                    }}
                    className="w-full px-2.5 py-1.5 text-left text-xs text-text-secondary hover:text-text-primary hover:bg-surface-hover flex items-center gap-2 transition-colors"
                  >
                    <TabIcon iconKey={item.iconKey} />
                    <span className="truncate flex-1">{item.title}</span>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export function DashboardTabPanels() {
  const { tabs, activeTabId, mountedIds } = useDashboardTabs();
  const mountedSet = useMemo(() => new Set(mountedIds), [mountedIds]);

  return (
    <>
      {tabs
        .filter((tab) => mountedSet.has(tab.id) || tab.id === activeTabId)
        .map((tab) => {
          const isActive = tab.id === activeTabId;
          const fullBleed = isFullBleedRoute(tab.href);
          return (
            <div
              key={tab.id}
              role="tabpanel"
              aria-hidden={!isActive}
              className={
                !isActive
                  ? "hidden"
                  : fullBleed
                    ? "flex-1 min-h-0 flex flex-col overflow-hidden"
                    : "flex-1 min-h-0 overflow-y-auto bg-surface-secondary/20 p-4 sm:p-6 md:p-8"
              }
            >
              {fullBleed ? (
                <TabRouteView href={tab.href} />
              ) : (
                <div className="max-w-5xl mx-auto">
                  <TabRouteView href={tab.href} />
                </div>
              )}
            </div>
          );
        })}
    </>
  );
}
