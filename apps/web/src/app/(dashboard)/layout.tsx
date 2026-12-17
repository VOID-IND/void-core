"use client";

import "./workspace.css";
import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  DashboardTabBar,
  DashboardTabPanels,
  DashboardTabsProvider,
  useDashboardTabs,
} from "@/components/dashboard/dashboard-tabs";
import { centralMarketplaceEnabled, developerPortalEnabled, extensionHostEnabled, marketEnabled, moduleHref, useHostedModules } from "@/components/extensions/extension-client";
import { usePathname, useRouter } from "next/navigation";
import {
  Network,
  FolderKanban,
  LayoutPanelTop,
  Code2,
  Trophy,
  CheckSquare,
  Calendar,
  Layers,
  Settings,
  Users,
  Search,
  Store,
  Bell,
  BellOff,
  PanelLeftClose,
  PanelLeft,
  ChevronDown,
  ChevronRight,
  Plus,
  LogOut,
  Check,
  UserCircle,
  Bot,
  BookOpen,
  Compass,
  Activity,
  MessageSquare,
  Trash2,
  X,
} from "lucide-react";
import { WorkspaceProvider, useWorkspace } from "@/components/providers/workspace-provider";
import { CommandSearchModal } from "@/components/search/command-search-modal";
import { ApiClient } from "@/lib/api";

interface NotificationItem {
  id: string;
  title: string;
  body?: string | null;
  resource_type?: string | null;
  resource_id?: string | null;
  is_read: boolean;
  created_at: string;
}

function DashboardShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, workspaces, activeWorkspace, loading, setActiveWorkspaceId, signOut } = useWorkspace();
  const canManageApps = extensionHostEnabled && !!activeWorkspace && !!user && !user.is_private_member &&
    (activeWorkspace.owner_id === user.id || ["owner", "co_owner", "admin"].includes(activeWorkspace.my_role ?? ""));
  const hostedModules = useHostedModules(canManageApps ? activeWorkspace?.id : undefined);

  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [switcherOpen, setSwitcherOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [desktopNotifEnabled, setDesktopNotifEnabled] = useState(false);
  const [showNotifPrompt, setShowNotifPrompt] = useState(false);
  const [openSections, setOpenSections] = useState({
    personal: true,
    workspace: true,
    apps: true,
    management: true,
  });
  const toggleSection = (key: keyof typeof openSections) =>
    setOpenSections((prev) => ({ ...prev, [key]: !prev[key] }));
  const [browserPerm, setBrowserPerm] = useState<NotificationPermission | "unsupported">("default");
  const seenNotifIdsRef = useRef<Set<string>>(new Set());
  const initialNotifLoadDoneRef = useRef(false);
  const hasPushSubRef = useRef(false);

  const subscribeWebPush = useCallback(async () => {
    if (
      typeof window === "undefined" ||
      !("serviceWorker" in navigator) ||
      !("PushManager" in window) ||
      window.Notification.permission !== "granted"
    ) {
      return;
    }
    try {
      const reg = await navigator.serviceWorker.ready;
      let sub = await reg.pushManager.getSubscription();
      if (!sub) {
        const keyRes = await ApiClient.request<{ public_key: string }>("/push/vapid-public-key");
        if (!keyRes.success || !keyRes.data?.public_key) return;
        const b64 = keyRes.data.public_key.replace(/-/g, "+").replace(/_/g, "/");
        const pad = "=".repeat((4 - (b64.length % 4)) % 4);
        const raw = window.atob(b64 + pad);
        const appKey = new Uint8Array(raw.length);
        for (let i = 0; i < raw.length; i++) appKey[i] = raw.charCodeAt(i);
        sub = await reg.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: appKey,
        });
      }
      const jsonSub = sub.toJSON();
      if (jsonSub.endpoint && jsonSub.keys?.p256dh && jsonSub.keys?.auth) {
        hasPushSubRef.current = true;
        await ApiClient.request("/push/subscribe", {
          method: "POST",
          body: JSON.stringify({
            endpoint: jsonSub.endpoint,
            keys: { p256dh: jsonSub.keys.p256dh, auth: jsonSub.keys.auth },
          }),
        });
      }
    } catch {
      // Ignore push subscription errors on unsupported environments
    }
  }, []);

  const unsubscribeWebPush = useCallback(async () => {
    if (typeof window === "undefined" || !("serviceWorker" in navigator) || !("PushManager" in window)) {
      return;
    }
    try {
      const reg = await navigator.serviceWorker.ready;
      const sub = await reg.pushManager.getSubscription();
      if (sub) {
        const endpoint = sub.endpoint;
        await sub.unsubscribe();
        hasPushSubRef.current = false;
        await ApiClient.request("/push/unsubscribe", {
          method: "POST",
          body: JSON.stringify({ endpoint }),
        });
      }
    } catch {
      // Ignore
    }
  }, []);

  useEffect(() => {
    if (typeof window === "undefined") return;
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    }
    if (!("Notification" in window)) {
      setBrowserPerm("unsupported");
      return;
    }
    setBrowserPerm(window.Notification.permission);
    const storedEnabled = localStorage.getItem("void_desktop_notif_enabled");
    if (window.Notification.permission === "granted" && storedEnabled !== "false") {
      setDesktopNotifEnabled(true);
      if (storedEnabled === null) {
        localStorage.setItem("void_desktop_notif_enabled", "true");
      }
    }
    const promptHandled = localStorage.getItem("void_notif_prompt_handled") === "true";
    if (!promptHandled && window.Notification.permission === "default") {
      setShowNotifPrompt(true);
    }
  }, []);

  useEffect(() => {
    if (user && desktopNotifEnabled) {
      subscribeWebPush();
    }
  }, [user, desktopNotifEnabled, subscribeWebPush]);

  const handleAllowNotifications = async () => {
    if (typeof window === "undefined" || !("Notification" in window)) return;
    localStorage.setItem("void_notif_prompt_handled", "true");
    setShowNotifPrompt(false);
    try {
      const perm = await window.Notification.requestPermission();
      setBrowserPerm(perm);
      const granted = perm === "granted";
      setDesktopNotifEnabled(granted);
      localStorage.setItem("void_desktop_notif_enabled", String(granted));
      if (granted) {
        await subscribeWebPush();
      }
    } catch {
      setDesktopNotifEnabled(false);
    }
  };

  const handleDenyNotifications = () => {
    if (typeof window !== "undefined") {
      localStorage.setItem("void_notif_prompt_handled", "true");
      localStorage.setItem("void_desktop_notif_enabled", "false");
    }
    setDesktopNotifEnabled(false);
    setShowNotifPrompt(false);
  };

  const toggleDesktopNotifications = async () => {
    if (typeof window === "undefined" || !("Notification" in window)) return;
    if (desktopNotifEnabled) {
      setDesktopNotifEnabled(false);
      localStorage.setItem("void_desktop_notif_enabled", "false");
      await unsubscribeWebPush();
      return;
    }
    if (window.Notification.permission === "granted") {
      setDesktopNotifEnabled(true);
      localStorage.setItem("void_desktop_notif_enabled", "true");
      await subscribeWebPush();
      return;
    }
    if (window.Notification.permission === "default") {
      await handleAllowNotifications();
    } else {
      setBrowserPerm(window.Notification.permission);
    }
  };

  useEffect(() => {
    if (typeof window !== "undefined" && window.innerWidth < 768) {
      setSidebarOpen(false);
    }
  }, []);

  useEffect(() => {
    if (typeof window !== "undefined" && window.innerWidth < 768) {
      setSidebarOpen(false);
    }
  }, [pathname]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setSearchOpen((prev) => !prev);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const navigateForNotification = useCallback(
    (notif: NotificationItem) => {
      if (notif.resource_type === "competition" && notif.resource_id) {
        router.push(`/dashboard/competitions/${notif.resource_id}`);
      } else if (notif.resource_type === "project" && notif.resource_id) {
        router.push(`/dashboard/projects/${notif.resource_id}`);
      } else if (notif.resource_type === "chat" && notif.resource_id) {
        router.push(`/dashboard/chat?thread=${notif.resource_id}`);
      } else {
        router.push("/dashboard/calendar");
      }
    },
    [router]
  );

  const loadNotifications = useCallback(async () => {
    if (!user) return;
    const qs = activeWorkspace ? `?workspace_id=${activeWorkspace.id}` : "";
    const res = await ApiClient.request<NotificationItem[]>(`/notifications${qs}`);
    if (res.success && res.data) {
      const items = res.data;
      if (!initialNotifLoadDoneRef.current) {
        items.forEach((n) => seenNotifIdsRef.current.add(n.id));
        initialNotifLoadDoneRef.current = true;
      } else {
        const newlyArrived = items.filter(
          (n) => !n.is_read && !seenNotifIdsRef.current.has(n.id)
        );
        items.forEach((n) => seenNotifIdsRef.current.add(n.id));
        if (
          desktopNotifEnabled &&
          typeof window !== "undefined" &&
          "Notification" in window &&
          window.Notification.permission === "granted"
        ) {
          newlyArrived
            .filter((n) => !(hasPushSubRef.current && n.resource_type === "chat"))
            .slice(0, 3)
            .forEach(async (n) => {
            const targetUrl =
              n.resource_type === "competition" && n.resource_id
                ? `/dashboard/competitions/${n.resource_id}`
                : n.resource_type === "project" && n.resource_id
                ? `/dashboard/projects/${n.resource_id}`
                : n.resource_type === "chat" && n.resource_id
                ? `/dashboard/chat?thread=${n.resource_id}`
                : "/dashboard/calendar";
            const opts = {
              body: n.body || "New update in VOID",
              icon: "/icon.svg",
              badge: "/icon.svg",
              tag: n.id,
              data: { url: targetUrl },
            };
            try {
              if ("serviceWorker" in navigator) {
                const reg = await navigator.serviceWorker.ready;
                if (reg && "showNotification" in reg) {
                  await reg.showNotification(n.title, opts);
                  return;
                }
              }
            } catch {
              // Fallback to Window Notification
            }
            try {
              const osNotif = new window.Notification(n.title, opts);
              osNotif.onclick = () => {
                window.focus();
                navigateForNotification(n);
                osNotif.close();
              };
            } catch {
              // Ignore OS notification errors
            }
          });
        }
      }
      setNotifications(items);
    }
  }, [user, activeWorkspace, desktopNotifEnabled, navigateForNotification]);

  useEffect(() => {
    loadNotifications();
    if (!user) return;
    const timer = setInterval(loadNotifications, 12000);
    const onSwMessage = (ev: MessageEvent) => {
      if (ev.data?.type === "VOID_PUSH_RECEIVED") {
        loadNotifications();
      }
    };
    if (typeof navigator !== "undefined" && "serviceWorker" in navigator) {
      navigator.serviceWorker.addEventListener("message", onSwMessage);
    }
    return () => {
      clearInterval(timer);
      if (typeof navigator !== "undefined" && "serviceWorker" in navigator) {
        navigator.serviceWorker.removeEventListener("message", onSwMessage);
      }
    };
  }, [loadNotifications, user]);

  useEffect(() => {
    if (!user) return;
    const ping = () => {
      ApiClient.request("/chat/presence/heartbeat", { method: "POST" });
    };
    ping();
    const hb = setInterval(ping, 25000);
    return () => clearInterval(hb);
  }, [user]);

  const unreadCount = notifications.filter((n) => !n.is_read).length;

  const markNotificationRead = async (notif: NotificationItem, navigate = true) => {
    if (!notif.is_read) {
      await ApiClient.request(`/notifications/${notif.id}/read`, { method: "POST" });
      setNotifications((prev) =>
        prev.map((n) => (n.id === notif.id ? { ...n, is_read: true } : n))
      );
    }
    if (navigate) {
      setNotifOpen(false);
      navigateForNotification(notif);
    }
  };

  const markAllRead = async () => {
    const qs = activeWorkspace ? `?workspace_id=${activeWorkspace.id}` : "";
    const res = await ApiClient.request(`/notifications/read-all${qs}`, { method: "POST" });
    if (res.success) {
      setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })));
    }
  };

  const clearAllNotifications = async () => {
    const qs = activeWorkspace ? `?workspace_id=${activeWorkspace.id}` : "";
    const res = await ApiClient.request(`/notifications${qs}`, { method: "DELETE" });
    if (res.success) {
      setNotifications([]);
    }
  };

  const navItemClass = (href: string) => {
    const active =
      href === "/dashboard" || href === "/dashboard/apps"
        ? pathname === href
        : pathname === href || pathname.startsWith(href + "/");
    return `workspace-item flex items-center gap-2.5 px-2 py-1.5 rounded-[6px] transition-colors ${
      active
        ? "workspace-current bg-surface-secondary text-text-primary font-medium"
        : "text-text-secondary hover:bg-surface-hover hover:text-text-primary"
    }`;
  };

  const initial = user?.display_name?.charAt(0).toUpperCase() || "V";

  const { openTab } = useDashboardTabs();
  const isFullBleed =
    (pathname.startsWith("/dashboard/apps/") && pathname !== "/dashboard/apps") ||
    pathname === "/dashboard/lattice";

  return (
    <div className="workspace-shell h-[100dvh] overflow-hidden bg-canvas text-text-primary flex flex-col font-sans">
      {/* Top Application Bar */}
      <header className="sticky top-0 h-12 border-b border-border-subtle bg-surface-primary/95 backdrop-blur-md px-3 sm:px-4 flex items-center justify-between gap-2 z-50 flex-shrink-0">
        <div className="flex items-center gap-2 sm:gap-3 min-w-0">
          <button
            onClick={() => setSidebarOpen(!sidebarOpen)}
            className="p-1.5 rounded-[4px] text-text-muted hover:text-text-primary hover:bg-surface-secondary transition-colors shrink-0"
            aria-label="Toggle sidebar" aria-expanded={sidebarOpen} aria-controls="workspace-sidebar"
          >
            {sidebarOpen ? <PanelLeftClose className="w-4 h-4" /> : <PanelLeft className="w-4 h-4" />}
          </button>

          <Link href="/" aria-label="VOID homepage" className="flex items-center gap-2 font-bold text-sm tracking-tight text-text-primary hover:opacity-80 transition-opacity shrink-0">
            <div className="w-4 h-4 rounded-[2px] bg-text-primary flex items-center justify-center">
              <div className="w-1.5 h-1.5 bg-canvas rounded-[0.5px]" />
            </div>
            <span className="hidden sm:inline">VOID</span>
          </Link>
          {marketEnabled && activeWorkspace && (
            <Link href="/dashboard/market" aria-current={pathname.startsWith("/dashboard/market") ? "page" : undefined}
              className="flex shrink-0 items-center gap-1.5 rounded-md border border-border-primary px-2 py-1 text-xs font-medium text-text-primary hover:bg-surface-secondary">
              <Store aria-hidden className="size-3.5" /> Market
            </Link>
          )}

          <div className="h-4 w-[1px] bg-border-primary mx-0.5 sm:mx-1 shrink-0" />

          {/* Live Workspace Switcher */}
          <div className="relative min-w-0">
            <button
              type="button"
              onClick={() => setSwitcherOpen((o) => !o)}
              className="flex items-center gap-1.5 px-2 py-1 rounded-[4px] hover:bg-surface-secondary cursor-pointer text-xs font-medium text-text-secondary hover:text-text-primary transition-colors max-w-full"
            >
              <span className="truncate max-w-[130px] sm:max-w-[260px] md:max-w-none">
                {loading
                  ? "Loading..."
                  : activeWorkspace
                  ? `${activeWorkspace.name} (${activeWorkspace.my_role || "member"})`
                  : "Workspace"}
              </span>
              <ChevronDown className="w-3 h-3 text-text-muted shrink-0" />
            </button>

            {switcherOpen && (
              <div className="workspace-popover absolute left-0 mt-1.5 w-72 rounded-[8px] border border-border-primary bg-surface-elevated shadow-elevation-modal py-1.5 z-50">
                <div className="px-3 py-1 text-[10px] font-mono uppercase tracking-wider text-text-muted">
                  Workspaces
                </div>
                {workspaces.map((ws) => (
                  <button
                    key={ws.id}
                    type="button"
                    onClick={() => {
                      setActiveWorkspaceId(ws.id);
                      setSwitcherOpen(false);
                    }}
                    className="w-full px-3 py-1.5 text-left text-xs flex items-center justify-between hover:bg-surface-hover text-text-primary gap-2"
                  >
                    <span className="truncate">
                      {ws.name}{" "}
                      <span className="font-mono text-[11px] text-text-muted">
                        ({ws.my_role || "member"})
                      </span>
                    </span>
                    {ws.id === activeWorkspace?.id && (
                      <Check className="w-3.5 h-3.5 text-semantic-success flex-shrink-0" />
                    )}
                  </button>
                ))}
                {!user?.is_private_member && (
                  <div className="mt-1 pt-1 border-t border-border-subtle">
                    <Link
                      href="/onboarding/workspace"
                      onClick={() => setSwitcherOpen(false)}
                      className="w-full px-3 py-1.5 text-xs flex items-center gap-2 text-text-secondary hover:text-text-primary hover:bg-surface-hover"
                    >
                      <Plus className="w-3.5 h-3.5" />
                      <span>Create new workspace</span>
                    </Link>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>

        {/* Center / Search Cmd+K */}
        <button
          type="button"
          onClick={() => setSearchOpen(true)}
          className="hidden sm:flex items-center gap-2 bg-surface-secondary/70 border border-border-subtle rounded-[6px] px-3 py-1 text-xs text-text-muted w-72 justify-between cursor-pointer hover:border-border-strong hover:text-text-secondary transition-colors"
        >
          <div className="flex items-center gap-2">
            <Search className="w-3.5 h-3.5" />
            <span>Search workspace…</span>
          </div>
          <span className="font-mono text-[10px] bg-surface-primary px-1.5 py-0.5 rounded border border-border-subtle">
            ⌘K
          </span>
        </button>

        {/* User / Notifications */}
        <div className="workspace-actions flex items-center gap-2 sm:gap-3 relative">
          <button
            type="button"
            onClick={() => setSearchOpen(true)}
            className="sm:hidden p-1.5 text-text-muted hover:text-text-primary transition-colors"
            aria-label="Search workspace"
          >
            <Search className="w-4 h-4" />
          </button>
          <div className="relative">
            <button
              type="button"
              onClick={() => {
                const next = !notifOpen;
                setNotifOpen(next);
                if (next) loadNotifications();
              }}
              className="p-1.5 text-text-muted hover:text-text-primary transition-colors relative"
              aria-label="Notifications"
            >
              <Bell className="w-4 h-4" />
              {unreadCount > 0 && (
                <span className="absolute top-1 right-1 w-1.5 h-1.5 rounded-full bg-semantic-warning" />
              )}
            </button>
            {notifOpen && (
              <div className="workspace-popover absolute right-0 mt-1.5 w-80 sm:w-96 rounded-[8px] border border-border-primary bg-surface-elevated shadow-elevation-modal py-2 z-50">
                <div className="px-3 pb-2 border-b border-border-subtle space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] font-mono uppercase tracking-wider text-text-muted">
                      Notifications {unreadCount > 0 ? `(${unreadCount})` : ""}
                    </span>
                    <div className="flex items-center gap-2.5">
                      {unreadCount > 0 && (
                        <button
                          type="button"
                          onClick={markAllRead}
                          className="text-[11px] font-mono text-text-secondary hover:text-text-primary"
                        >
                          Mark all read
                        </button>
                      )}
                      {notifications.length > 0 && (
                        <button
                          type="button"
                          onClick={clearAllNotifications}
                          className="text-[11px] font-mono text-text-muted hover:text-semantic-danger flex items-center gap-1"
                        >
                          <Trash2 className="w-3 h-3" />
                          <span>Clear all</span>
                        </button>
                      )}
                    </div>
                  </div>

                  {/* Desktop Notifications On/Off Toggle */}
                  <div className="flex items-center justify-between px-2 py-1.5 rounded-[5px] bg-surface-primary border border-border-subtle">
                    <div className="flex items-center gap-1.5 text-[11px] text-text-secondary">
                      {desktopNotifEnabled ? (
                        <Bell className="w-3 h-3 text-semantic-success" />
                      ) : (
                        <BellOff className="w-3 h-3 text-text-muted" />
                      )}
                      <span>
                        {browserPerm === "denied"
                          ? "Blocked in browser settings"
                          : browserPerm === "unsupported"
                          ? "Browser alerts unsupported"
                          : "Desktop & Chat Alerts"}
                      </span>
                    </div>
                    {browserPerm !== "denied" && browserPerm !== "unsupported" && (
                      <div className="flex items-center gap-1.5">
                        {desktopNotifEnabled && (
                          <button
                            type="button"
                            onClick={async () => {
                              await subscribeWebPush();
                              await ApiClient.request("/push/test", { method: "POST" });
                            }}
                            className="px-2 py-0.5 rounded text-[10px] font-mono border border-border-primary bg-surface-secondary text-text-secondary hover:text-text-primary"
                          >
                            Test
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={toggleDesktopNotifications}
                          className={`px-2 py-0.5 rounded text-[10px] font-mono border transition-colors ${
                            desktopNotifEnabled
                              ? "bg-white text-[#080809] border-white font-medium"
                              : "bg-surface-secondary text-text-muted border-border-primary hover:text-text-primary"
                          }`}
                        >
                          {desktopNotifEnabled ? "On" : "Off"}
                        </button>
                      </div>
                    )}
                  </div>
                </div>

                <div className="max-h-72 overflow-y-auto divide-y divide-border-subtle">
                  {notifications.length === 0 ? (
                    <div className="px-3 py-5 text-center text-xs text-text-muted font-mono">
                      No notifications yet.
                    </div>
                  ) : (
                    notifications.slice(0, 20).map((n) => (
                      <div
                        key={n.id}
                        className="w-full px-3 py-2 hover:bg-surface-hover transition-colors flex items-start gap-2"
                      >
                        <button
                          type="button"
                          onClick={() => markNotificationRead(n, true)}
                          className="flex-1 min-w-0 text-left flex items-start gap-2"
                        >
                          <span
                            className={`mt-1.5 w-1.5 h-1.5 rounded-full flex-shrink-0 ${
                              n.is_read ? "bg-transparent" : "bg-text-primary"
                            }`}
                          />
                          <div className="min-w-0">
                            <div className="text-xs font-medium text-text-primary truncate">
                              {n.title}
                            </div>
                            <div className="text-[11px] text-text-muted line-clamp-2 mt-0.5">
                              {n.body}
                            </div>
                          </div>
                        </button>
                        {!n.is_read && (
                          <button
                            type="button"
                            onClick={() => markNotificationRead(n, false)}
                            title="Mark as read"
                            className="p-1 rounded text-text-muted hover:text-text-primary flex-shrink-0"
                          >
                            <Check className="w-3 h-3" />
                          </button>
                        )}
                      </div>
                    ))
                  )}
                </div>
              </div>
            )}
          </div>
          <Link
            href="/dashboard/profile"
            title={`${user?.display_name || "User"} — My Profile`}
            className="w-6 h-6 rounded-full bg-surface-elevated border border-border-primary hover:border-border-strong flex items-center justify-center text-[11px] font-mono font-medium text-text-primary transition-colors"
          >
            {initial}
          </Link>
          <button
            type="button"
            onClick={signOut}
            title="Sign out"
            className="p-1.5 rounded-[4px] text-text-muted hover:text-text-primary hover:bg-surface-secondary transition-colors"
          >
            <LogOut className="w-3.5 h-3.5" />
          </button>
        </div>
      </header>

      {/* Workspace Tri-Pane Body */}
      <div className="workspace-body flex flex-1 min-h-0 overflow-hidden relative">
        {sidebarOpen && (
          <div
            className="fixed inset-0 top-12 z-40 bg-black/60 backdrop-blur-[2px] md:hidden"
            onClick={() => setSidebarOpen(false)}
          />
        )}
        <aside
          id="workspace-sidebar" inert={!sidebarOpen} aria-hidden={!sidebarOpen}
          onClickCapture={(e) => {
            if (!(e.metaKey || e.ctrlKey)) return;
            const anchor = (e.target as HTMLElement).closest("a");
            const href = anchor?.getAttribute("href");
            if (href && href.startsWith("/dashboard")) {
              e.preventDefault();
              openTab(href, anchor?.textContent?.trim() || undefined);
            }
          }}
          onAuxClickCapture={(e) => {
            if (e.button !== 1) return;
            const anchor = (e.target as HTMLElement).closest("a");
            const href = anchor?.getAttribute("href");
            if (href && href.startsWith("/dashboard")) {
              e.preventDefault();
              openTab(href, anchor?.textContent?.trim() || undefined);
            }
          }}
          className={`fixed top-12 bottom-0 left-0 z-50 w-64 border-r border-border-subtle bg-surface-primary transition-transform duration-200 ease-out md:static md:top-auto md:bottom-auto md:z-auto md:translate-x-0 md:flex-shrink-0 md:overflow-hidden md:transition-all ${
            sidebarOpen
              ? "translate-x-0 pointer-events-auto md:w-60 md:opacity-100"
              : "-translate-x-full pointer-events-none md:w-0 md:opacity-0 md:border-r-0"
          }`}
        >
          <div className="w-64 md:w-60 h-full p-3 flex flex-col justify-between overflow-y-auto overscroll-contain text-xs">
            <div className="space-y-4">
              {/* Personal Scope */}
              <div>
                <button
                  type="button"
                  onClick={() => toggleSection("personal")}
                  aria-expanded={openSections.personal}
                  className="w-full flex items-center justify-between text-sm font-semibold text-white tracking-wide px-2 py-1 mb-1 rounded-[4px] hover:bg-surface-hover/50 transition-colors"
                >
                  <span>Personal</span>
                  {openSections.personal ? (
                    <ChevronDown className="w-3.5 h-3.5 text-text-muted" />
                  ) : (
                    <ChevronRight className="w-3.5 h-3.5 text-text-muted" />
                  )}
                </button>
                {openSections.personal && (
                  <div className="space-y-0.5">
                    <Link href="/dashboard" className={navItemClass("/dashboard")}>
                      <Layers className="w-4 h-4 text-text-secondary" />
                      <span>Today & Command</span>
                    </Link>
                    <Link href="/dashboard/tasks" className={navItemClass("/dashboard/tasks")}>
                      <CheckSquare className="w-4 h-4 text-text-muted" />
                      <span>Tasks & Issues</span>
                    </Link>
                    <Link href="/dashboard/calendar" className={navItemClass("/dashboard/calendar")}>
                      <Calendar className="w-4 h-4 text-text-muted" />
                      <span>Calendar & Deadlines</span>
                    </Link>
                    <Link href="/dashboard/ai" className={navItemClass("/dashboard/ai")}>
                      <Bot className="w-4 h-4 text-text-muted" />
                      <span>Void Agent</span>
                    </Link>
                    {!centralMarketplaceEnabled && developerPortalEnabled && user?.is_email_verified && !user.is_private_member && (
                      <Link href="/dashboard/developer" className={navItemClass("/dashboard/developer")}>
                        <Code2 aria-hidden className="w-4 h-4 text-text-muted" />
                        <span>Developer portal</span>
                      </Link>
                    )}
                    <Link href="/dashboard/profile" className={navItemClass("/dashboard/profile")}>
                      <UserCircle className="w-4 h-4 text-text-muted" />
                      <span>My Profile</span>
                    </Link>
                  </div>
                )}
              </div>

              {centralMarketplaceEnabled && developerPortalEnabled && user?.developer_enabled && user.is_email_verified && !user.is_private_member && (
                <div>
                  <div className="mb-2 px-2 text-sm font-semibold tracking-wide text-text-primary">Developer</div>
                  <div className="space-y-0.5">
                    <Link href="/dashboard/developer" className={navItemClass("/dashboard/developer")}>
                      <Code2 aria-hidden className="size-4 text-text-muted" />
                      <span>Publisher overview</span>
                    </Link>
                  </div>
                </div>
              )}

              {/* Workspace Scope */}
              <div>
                <button
                  type="button"
                  onClick={() => toggleSection("workspace")}
                  aria-expanded={openSections.workspace}
                  className="w-full flex items-center justify-between text-sm font-semibold text-white tracking-wide px-2 py-1 mb-1 rounded-[4px] hover:bg-surface-hover/50 transition-colors"
                >
                  <span>Workspace</span>
                  {openSections.workspace ? (
                    <ChevronDown className="w-3.5 h-3.5 text-text-muted" />
                  ) : (
                    <ChevronRight className="w-3.5 h-3.5 text-text-muted" />
                  )}
                </button>
                {openSections.workspace && (
                  <div className="space-y-0.5">
                    <Link href="/dashboard/lattice" className={navItemClass("/dashboard/lattice")}>
                      <Network className="w-4 h-4 text-text-muted" />
                      <span>Lattice</span>
                    </Link>
                    <Link href="/dashboard/projects" className={navItemClass("/dashboard/projects")}>
                      <FolderKanban className="w-4 h-4 text-text-muted" />
                      <span>Projects</span>
                    </Link>
                    <Link href="/dashboard/competitions" className={navItemClass("/dashboard/competitions")}>
                      <Trophy className="w-4 h-4 text-text-muted" />
                      <span>Hackathons & Events</span>
                    </Link>
                    <Link href="/dashboard/researches" className={navItemClass("/dashboard/researches")}>
                      <BookOpen className="w-4 h-4 text-text-muted" />
                      <span>Researches</span>
                    </Link>
                    <Link href="/dashboard/discover" className={navItemClass("/dashboard/discover")}>
                      <Compass className="w-4 h-4 text-text-muted" />
                      <span>Discover</span>
                    </Link>
                    <Link href="/dashboard/chat" className={navItemClass("/dashboard/chat")}>
                      <MessageSquare className="w-4 h-4 text-text-muted" />
                      <span>Chat</span>
                    </Link>
                    <Link href="/dashboard/ai-usage" className={navItemClass("/dashboard/ai-usage")}>
                      <Activity className="w-4 h-4 text-text-muted" />
                      <span>AI Usage & Quotas</span>
                    </Link>
                  </div>
                )}
              </div>

              {/* My Apps Scope */}
              {canManageApps && (
                <div>
                  <button
                    type="button"
                    onClick={() => toggleSection("apps")}
                    aria-expanded={openSections.apps}
                    className="w-full flex items-center justify-between text-sm font-semibold text-white tracking-wide px-2 py-1 mb-1 rounded-[4px] hover:bg-surface-hover/50 transition-colors"
                  >
                    <span>My Apps</span>
                    {openSections.apps ? (
                      <ChevronDown className="w-3.5 h-3.5 text-text-muted" />
                    ) : (
                      <ChevronRight className="w-3.5 h-3.5 text-text-muted" />
                    )}
                  </button>
                  {openSections.apps && (
                    <div className="space-y-0.5">
                      <Link href="/dashboard/apps" className={navItemClass("/dashboard/apps")}>
                        <LayoutPanelTop aria-hidden className="w-4 h-4 text-text-muted" />
                        <span>All Apps</span>
                      </Link>
                      {hostedModules.data?.map((module) => {
                        const href = moduleHref(module);
                        return (
                          <Link key={href} href={href} className={navItemClass(href)} aria-current={pathname === href ? "page" : undefined}>
                            <LayoutPanelTop aria-hidden className="w-4 h-4 shrink-0 text-text-muted" />
                            <span className="truncate">{module.title}</span>
                          </Link>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}

              {/* Management Scope */}
              <div>
                <button
                  type="button"
                  onClick={() => toggleSection("management")}
                  aria-expanded={openSections.management}
                  className="w-full flex items-center justify-between text-sm font-semibold text-white tracking-wide px-2 py-1 mb-1 rounded-[4px] hover:bg-surface-hover/50 transition-colors"
                >
                  <span>Management</span>
                  {openSections.management ? (
                    <ChevronDown className="w-3.5 h-3.5 text-text-muted" />
                  ) : (
                    <ChevronRight className="w-3.5 h-3.5 text-text-muted" />
                  )}
                </button>
                {openSections.management && (
                  <div className="space-y-0.5">
                    <Link href="/dashboard/members" className={navItemClass("/dashboard/members")}>
                      <Users className="w-4 h-4 text-text-muted" />
                      <span>Members & Private IDs</span>
                    </Link>
                    <Link href="/dashboard/settings" className={navItemClass("/dashboard/settings")}>
                      <Settings className="w-4 h-4 text-text-muted" />
                      <span>Settings & CapBAC</span>
                    </Link>
                  </div>
                )}
              </div>
            </div>

            <div className="pt-3 border-t border-border-subtle text-[11px] text-text-muted font-mono flex items-center justify-between">
              <span className="truncate">{user?.display_name || "Connecting..."}</span>
              <span className="w-2 h-2 rounded-full bg-semantic-success flex-shrink-0" />
            </div>
          </div>
        </aside>

        {!sidebarOpen && !isFullBleed && (
          <nav aria-label="Workspace shortcuts" className="compact-rail">
            {([
              ["/dashboard", "Today & Command", Layers],
              ["/dashboard/tasks", "Tasks & Issues", CheckSquare],
              ["/dashboard/calendar", "Calendar & Deadlines", Calendar],
              ["/dashboard/ai", "Void Agent", Bot],
              ["/dashboard/lattice", "Lattice", Network],
              ["/dashboard/projects", "Projects", FolderKanban],
              ["/dashboard/researches", "Researches", BookOpen],
              ["/dashboard/chat", "Chat", MessageSquare],
            ] as const).map(([href, label, Icon]) => <Link key={href} href={href}
              title={label} aria-label={label} aria-current={pathname === href ? "page" : undefined}
              onClick={event => {
                if (event.ctrlKey || event.metaKey) {event.preventDefault(); openTab(href, label);}
              }}
              onAuxClick={event => {
                if (event.button === 1) {event.preventDefault(); openTab(href, label);}
              }}
              className={navItemClass(href)}><Icon aria-hidden size={17}/></Link>)}
          </nav>
        )}
        <main className="flex-1 min-w-0 flex flex-col overflow-hidden bg-canvas">
          <DashboardTabBar />
          <DashboardTabPanels />
        </main>
      </div>

      <CommandSearchModal
        open={searchOpen}
        onClose={() => setSearchOpen(false)}
        workspaceId={activeWorkspace?.id}
        workspaceName={activeWorkspace?.name}
      />

      {/* First-Time Desktop Notification Permission Prompt */}
      {showNotifPrompt && (
        <div className="fixed bottom-4 right-4 z-50 w-[calc(100vw-2rem)] max-w-sm rounded-[18px] border border-border-strong bg-surface-elevated p-4 shadow-2xl space-y-3">
          <div className="flex items-start justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-medium text-text-primary">
              <Bell className="w-4 h-4 text-text-secondary flex-shrink-0" />
              <span>Enable VOID Desktop Alerts?</span>
            </div>
            <button
              type="button"
              onClick={handleDenyNotifications}
              className="text-text-muted hover:text-text-primary"
              aria-label="Dismiss notification prompt"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
          <p className="text-[11px] text-text-secondary leading-relaxed">
            Get instant alerts for hackathon deadlines, schedule reminders, and workspace chat messages &amp; @mentions. You can change this anytime from the top-bar Bell icon.
          </p>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={handleDenyNotifications}
              className="px-3 py-1.5 rounded-[6px] border border-border-primary text-xs text-text-secondary hover:text-text-primary"
            >
              Deny
            </button>
            <button
              type="button"
              onClick={handleAllowNotifications}
              className="px-3 py-1.5 rounded-[6px] bg-white text-[#080809] hover:bg-zinc-200 text-xs font-medium"
            >
              Allow
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  const [queryClient] = useState(() => new QueryClient());
  return (
    <WorkspaceProvider>
      <QueryClientProvider client={queryClient}>
        <DashboardTabsProvider>
          <DashboardShell>{children}</DashboardShell>
        </DashboardTabsProvider>
      </QueryClientProvider>
    </WorkspaceProvider>
  );
}
