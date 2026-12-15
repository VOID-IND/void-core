"use client";

import React, { useEffect, useState, useCallback, useMemo } from "react";
import Link from "next/link";
import {
  FolderKanban,
  CheckCircle2,
  Plus,
  ArrowRight,
  Circle,
  AlertTriangle,
  CalendarClock,
  Trophy,
  BookOpen,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { WaveformLoader } from "@/components/ui/waveform-loader";
import { useWorkspace } from "@/components/providers/workspace-provider";
import { ApiClient } from "@/lib/api";
import { getDeadlineUrgency } from "@/lib/deadlines";
import { dismissWarningKeys, getConflictKey, getDismissedWarningKeys } from "@/lib/warnings";

interface ProjectItem {
  id: string;
  name: string;
  slug: string;
  status: string;
  priority: string;
  short_description?: string;
}

interface TaskItem {
  id: string;
  project_id?: string | null;
  project_name?: string | null;
  competition_id?: string | null;
  competition_name?: string | null;
  title: string;
  status: string;
  priority: string;
  due_date?: string | null;
  assignee_id?: string | null;
  created_by?: string;
  created_at?: string;
}

interface CompetitionItem {
  id: string;
  name: string;
  organizer?: string;
  status: string;
  format: string;
  submission_deadline?: string | null;
}

interface ProjectedDeadlineItem {
  id: string;
  title: string;
  source_type: string;
  start_at: string;
  url?: string | null;
}

interface ConflictWarning {
  kind: string;
  severity: string;
  title: string;
  description: string;
}

interface ResearchItem {
  id: string;
  title: string;
}

interface BoardEntry {
  type: "project" | "research" | "competition";
  id: string;
}

export default function DashboardPage() {
  const { user, activeWorkspace, loading: wsLoading } = useWorkspace();
  const [projects, setProjects] = useState<ProjectItem[]>([]);
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [competitions, setCompetitions] = useState<CompetitionItem[]>([]);
  const [researches, setResearches] = useState<ResearchItem[]>([]);
  const [compDeadlines, setCompDeadlines] = useState<ProjectedDeadlineItem[]>([]);
  const [conflicts, setConflicts] = useState<ConflictWarning[]>([]);
  const [loadingData, setLoadingData] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [boardItems, setBoardItems] = useState<BoardEntry[]>([]);
  const [showBoardPicker, setShowBoardPicker] = useState(false);
  const [boardPickValue, setBoardPickValue] = useState("");

  const boardStorageKey = user && activeWorkspace ? `void_my_board:${user.id}:${activeWorkspace.id}` : null;

  useEffect(() => {
    if (!boardStorageKey || typeof window === "undefined") return;
    try {
      const raw = localStorage.getItem(boardStorageKey);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (Array.isArray(parsed)) setBoardItems(parsed);
      } else {
        setBoardItems([]);
      }
    } catch {
      setBoardItems([]);
    }
  }, [boardStorageKey]);

  const saveBoardItems = (next: BoardEntry[]) => {
    setBoardItems(next);
    if (boardStorageKey && typeof window !== "undefined") {
      try {
        localStorage.setItem(boardStorageKey, JSON.stringify(next));
      } catch {
        // Ignore quota errors
      }
    }
  };

  const loadData = useCallback(async () => {
    if (!activeWorkspace) return;
    const projEp = `/projects?workspace_id=${activeWorkspace.id}`;
    const taskEp = `/tasks?workspace_id=${activeWorkspace.id}`;
    const compEp = `/competitions?workspace_id=${activeWorkspace.id}`;
    const resEp = `/researches?workspace_id=${activeWorkspace.id}`;
    const dlEp = `/calendar/deadlines?workspace_id=${activeWorkspace.id}`;
    const confEp = `/calendar/intelligence/conflicts?workspace_id=${activeWorkspace.id}`;

    const cProj = ApiClient.getCached<ProjectItem[]>(projEp);
    const cTask = ApiClient.getCached<TaskItem[]>(taskEp);
    const cComp = ApiClient.getCached<CompetitionItem[]>(compEp);
    const cRes = ApiClient.getCached<ResearchItem[]>(resEp);
    if (cProj) setProjects(cProj);
    if (cTask) setTasks(cTask);
    if (cComp) setCompetitions(cComp);
    if (cRes) setResearches(cRes);
    if (!cProj && !cTask && !cComp) setLoadingData(true);

    try {
      const [projRes, taskRes, compRes, resRes, dlRes, confRes] = await Promise.all([
        ApiClient.request<ProjectItem[]>(projEp),
        ApiClient.request<TaskItem[]>(taskEp),
        ApiClient.request<CompetitionItem[]>(compEp),
        ApiClient.request<ResearchItem[]>(resEp),
        ApiClient.request<ProjectedDeadlineItem[]>(dlEp),
        ApiClient.request<ConflictWarning[]>(confEp),
      ]);
      if (projRes.success && projRes.data) setProjects(projRes.data);
      if (taskRes.success && taskRes.data) setTasks(taskRes.data);
      if (compRes.success && compRes.data) setCompetitions(compRes.data);
      if (resRes.success && resRes.data) setResearches(resRes.data);
      if (dlRes.success && dlRes.data) setCompDeadlines(dlRes.data);
      if (confRes.success && confRes.data) {
        const dismissed = getDismissedWarningKeys(activeWorkspace.id);
        setConflicts(confRes.data.filter((c) => !dismissed.has(getConflictKey(c))));
      }
    } finally {
      setLoadingData(false);
    }
  }, [activeWorkspace]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const upcomingDeadlines = useMemo(() => {
    const taskDeadlines: ProjectedDeadlineItem[] = tasks
      .filter((t) => t.due_date && !["done", "cancelled"].includes(t.status))
      .map((t) => ({
        id: `task-dl:${t.id}`,
        title: t.title,
        source_type: "task",
        start_at: t.due_date!,
        url: t.project_id
          ? `/dashboard/projects/${t.project_id}`
          : t.competition_id
          ? `/dashboard/competitions/${t.competition_id}`
          : "/dashboard/tasks",
      }));

    return [...compDeadlines, ...taskDeadlines].sort(
      (a, b) => new Date(a.start_at).getTime() - new Date(b.start_at).getTime()
    );
  }, [compDeadlines, tasks]);

  const myTasks = useMemo(() => {
    if (!user) return tasks;
    const mine = tasks.filter(
      (t) => t.assignee_id === user.id || (!t.assignee_id && t.created_by === user.id)
    );
    return [...mine].sort((a, b) => {
      const ta = a.created_at ? new Date(a.created_at).getTime() : 0;
      const tb = b.created_at ? new Date(b.created_at).getTime() : 0;
      return tb - ta;
    });
  }, [tasks, user]);

  const updateTaskStatus = async (task: TaskItem, nextStatus: string) => {
    setActionError(null);
    const prevStatus = task.status;
    setTasks((prev) => prev.map((t) => (t.id === task.id ? { ...t, status: nextStatus } : t)));
    const res = await ApiClient.request(`/tasks/${task.id}`, {
      method: "PATCH",
      body: JSON.stringify({ status: nextStatus }),
    });
    if (!res.success) {
      setTasks((prev) => prev.map((t) => (t.id === task.id ? { ...t, status: prevStatus } : t)));
      setActionError(res.error?.message || "You do not have permission to modify this task.");
    }
  };

  const toggleTask = async (task: TaskItem) => {
    const nextStatus = task.status === "done" ? "not_started" : "done";
    await updateTaskStatus(task, nextStatus);
  };

  if (wsLoading || !activeWorkspace) {
    return (
      <div className="py-16 flex justify-center">
        <WaveformLoader label="Loading workspace command center..." />
      </div>
    );
  }

  return (
    <div className="command-home space-y-6">
      {/* Top Welcome & Quick Actions */}
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 pb-5 border-b border-border-subtle">
        <div>
          <p className="workspace-kicker">{activeWorkspace.name}</p>
          <h1 className="text-2xl font-medium tracking-tight text-text-primary">
            Today&apos;s Command Center
          </h1>

        </div>
        {["owner", "co_owner", "admin"].includes(activeWorkspace.my_role || "") && (
          <div className="flex items-center gap-2">
            <Link href="/dashboard/projects">
              <Button size="sm" variant="secondary" className="gap-1.5">
                <Plus className="w-3.5 h-3.5" />
                <span>New Project</span>
              </Button>
            </Link>
            <Link href="/dashboard/tasks">
              <Button size="sm" variant="primary" className="gap-1.5">
                <Plus className="w-3.5 h-3.5" />
                <span>New Task</span>
              </Button>
            </Link>
          </div>
        )}
      </div>
      <nav className="command-stats" aria-label="Workspace overview">
        {([
          ["Tasks", tasks.length, "tasks", CheckCircle2],
          ["Upcoming deadlines", upcomingDeadlines.length, "calendar", CalendarClock],
          ["Projects", projects.length, "projects", FolderKanban],
          ["Competitions", competitions.length, "competitions", Trophy],
        ] as const).map(([name, count, route, Icon]) => (
          <Link key={route} href={"/dashboard/" + route}>
            <Icon aria-hidden size={16}/><span>{name}</span><strong>{count}</strong>
          </Link>
        ))}
      </nav>


      {actionError && (
        <div className="p-3 rounded-[8px] bg-semantic-danger/10 border border-semantic-danger/30 text-xs text-semantic-danger">
          {actionError}
        </div>
      )}

      {conflicts.length > 0 && (
        <div className="p-3.5 rounded-[10px] border border-border-primary bg-surface-primary flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-start gap-2.5">
            <AlertTriangle className="w-4 h-4 text-semantic-warning mt-0.5 flex-shrink-0" />
            <div>
              <div className="text-xs font-medium text-text-primary">
                {conflicts.length} schedule conflict{conflicts.length > 1 ? "s" : ""} or overdue alert
                {conflicts.length > 1 ? "s" : ""}
              </div>
              <div className="text-[11px] text-text-muted mt-0.5">
                {conflicts[0].title} — {conflicts[0].description}
              </div>
            </div>
          </div>
          <div className="flex items-center gap-2 flex-shrink-0">
            <Button
              size="sm"
              variant="secondary"
              onClick={() => {
                if (!activeWorkspace) return;
                dismissWarningKeys(activeWorkspace.id, conflicts.map(getConflictKey));
                setConflicts([]);
              }}
            >
              Mark all read
            </Button>
            <Link href="/dashboard/calendar">
              <Button size="sm" variant="secondary" className="gap-1.5">
                <span>Inspect Calendar</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </Button>
            </Link>
          </div>
        </div>
      )}

      {/* My Board (macOS-style folder shortcuts) */}
      <div className="p-5 rounded-[12px] border border-border-primary bg-surface-primary shadow-specular-top space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-medium text-text-primary">My Board</h2>
            <p className="text-[11px] text-text-muted">
              Pin projects, research papers, or events for quick desktop-style access.
            </p>
          </div>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => setShowBoardPicker((v) => !v)}
            className="gap-1.5"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>{showBoardPicker ? "Done" : "Add to Board"}</span>
          </Button>
        </div>

        {showBoardPicker && (
          <div className="p-3 rounded-[8px] border border-border-subtle bg-surface-secondary/30 flex flex-col sm:flex-row gap-2">
            <select
              value={boardPickValue}
              onChange={(e) => setBoardPickValue(e.target.value)}
              className="flex-1 h-8 rounded-[6px] bg-surface-primary border border-border-primary px-2.5 text-xs text-text-primary"
            >
              <option value="">Select a project, research paper, or event...</option>
              {projects.length > 0 && (
                <optgroup label="Projects">
                  {projects
                    .filter((p) => !boardItems.some((b) => b.type === "project" && b.id === p.id))
                    .map((p) => (
                      <option key={`project:${p.id}`} value={`project:${p.id}`}>
                        {p.name}
                      </option>
                    ))}
                </optgroup>
              )}
              {researches.length > 0 && (
                <optgroup label="Researches">
                  {researches
                    .filter((r) => !boardItems.some((b) => b.type === "research" && b.id === r.id))
                    .map((r) => (
                      <option key={`research:${r.id}`} value={`research:${r.id}`}>
                        {r.title}
                      </option>
                    ))}
                </optgroup>
              )}
              {competitions.length > 0 && (
                <optgroup label="Hackathons & Events">
                  {competitions
                    .filter((c) => !boardItems.some((b) => b.type === "competition" && b.id === c.id))
                    .map((c) => (
                      <option key={`competition:${c.id}`} value={`competition:${c.id}`}>
                        {c.name}
                      </option>
                    ))}
                </optgroup>
              )}
            </select>
            <Button
              type="button"
              size="sm"
              disabled={!boardPickValue}
              onClick={() => {
                if (!boardPickValue) return;
                const [type, id] = boardPickValue.split(":") as [BoardEntry["type"], string];
                if (!type || !id) return;
                if (!boardItems.some((b) => b.type === type && b.id === id)) {
                  saveBoardItems([...boardItems, { type, id }]);
                }
                setBoardPickValue("");
              }}
            >
              Pin Folder
            </Button>
          </div>
        )}

        {(() => {
          const resolved = boardItems
            .map((entry) => {
              if (entry.type === "project") {
                const p = projects.find((x) => x.id === entry.id);
                return p ? { ...entry, label: p.name, href: `/dashboard/projects/${p.id}`, kindLabel: "Project" } : null;
              }
              if (entry.type === "research") {
                const r = researches.find((x) => x.id === entry.id);
                return r ? { ...entry, label: r.title, href: `/dashboard/researches/${r.id}`, kindLabel: "Research" } : null;
              }
              const c = competitions.find((x) => x.id === entry.id);
              return c ? { ...entry, label: c.name, href: `/dashboard/competitions/${c.id}`, kindLabel: "Event" } : null;
            })
            .filter((x): x is NonNullable<typeof x> => Boolean(x));

          if (resolved.length === 0) {
            return (
              <div className="py-6 text-center border border-dashed border-border-subtle rounded-[8px] text-xs text-text-muted">
                Your board is empty. Click <span className="text-text-primary font-mono">+ Add to Board</span> to pin folders here.
              </div>
            );
          }

          return (
            <div className="grid grid-cols-3 sm:grid-cols-4 md:grid-cols-6 lg:grid-cols-7 gap-4 pt-1">
              {resolved.map((item) => (
                <div key={`${item.type}:${item.id}`} className="group relative flex flex-col items-center">
                  <button
                    type="button"
                    onClick={() =>
                      saveBoardItems(
                        boardItems.filter((b) => !(b.type === item.type && b.id === item.id))
                      )
                    }
                    title={`Remove ${item.label} from board`}
                    className="absolute -top-1.5 right-1 z-10 w-5 h-5 rounded-full bg-surface-elevated border border-border-primary text-text-muted hover:text-semantic-danger flex items-center justify-center opacity-80 sm:opacity-0 group-hover:opacity-100 transition-opacity"
                  >
                    <X className="w-3 h-3" />
                  </button>

                  <Link
                    href={item.href}
                    className="flex flex-col items-center w-full focus:outline-none"
                  >
                    {/* macOS-style monochromatic folder */}
                    <div className="w-20 sm:w-24 flex flex-col items-start transition-transform duration-150 group-hover:-translate-y-0.5">
                      <div className="w-8 h-2.5 rounded-t-[5px] bg-[#202024] border border-b-0 border-border-primary ml-1" />
                      <div className="w-full h-16 rounded-[9px] rounded-tl-[3px] border border-border-primary group-hover:border-border-strong bg-gradient-to-b from-[#1d1d21] to-[#111113] shadow-[inset_0_1px_0_rgba(255,255,255,0.06)] flex items-center justify-center">
                        {item.type === "project" ? (
                          <FolderKanban className="w-6 h-6 text-text-secondary group-hover:text-text-primary transition-colors" />
                        ) : item.type === "research" ? (
                          <BookOpen className="w-6 h-6 text-text-secondary group-hover:text-text-primary transition-colors" />
                        ) : (
                          <Trophy className="w-6 h-6 text-text-secondary group-hover:text-text-primary transition-colors" />
                        )}
                      </div>
                    </div>

                    <span className="mt-2 text-[11px] font-medium text-text-primary text-center line-clamp-2 leading-tight w-full px-0.5">
                      {item.label}
                    </span>
                    <span className="text-[9px] font-mono uppercase tracking-wider text-text-muted mt-0.5">
                      {item.kindLabel}
                    </span>
                  </Link>
                </div>
              ))}
            </div>
          );
        })()}
      </div>

      {/* 2x2 Fixed-Height Internally Scrollable Command Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        {/* Card 1: Member's Tasks */}
        <div className="h-[320px] p-5 rounded-[12px] border border-border-primary bg-surface-primary shadow-specular-top flex flex-col">
          <div className="flex items-center justify-between mb-3 flex-shrink-0">
            <div className="flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 text-text-secondary" />
              <h2 className="text-sm font-medium text-text-primary">My Tasks</h2>
            </div>
            <Link
              href="/dashboard/tasks"
              className="text-xs font-mono text-text-muted hover:text-text-primary flex items-center gap-1"
            >
              <span>View all</span>
              <ArrowRight className="w-3 h-3" />
            </Link>
          </div>

          <div className="flex-1 min-h-0 overflow-y-auto pr-1 space-y-1.5">
            {loadingData ? (
              <div className="text-xs text-text-muted font-mono py-4">Loading tasks...</div>
            ) : myTasks.length === 0 ? (
              <div className="h-full flex flex-col items-center justify-center text-center border border-dashed border-border-subtle rounded-[8px] p-4">
                <p className="text-xs text-text-muted mb-2">No tasks assigned to you yet.</p>
                <Link href="/dashboard/tasks">
                  <Button size="sm" variant="secondary">
                    Open Tasks
                  </Button>
                </Link>
              </div>
            ) : (
              myTasks.map((t) => (
                <div
                  key={t.id}
                  className="px-3 py-2 rounded-[6px] border border-border-subtle bg-surface-secondary/30 hover:bg-surface-secondary transition-colors flex items-center justify-between gap-2"
                >
                  <button
                    type="button"
                    onClick={() => toggleTask(t)}
                    className="flex items-center gap-2.5 min-w-0 text-left"
                  >
                    {t.status === "done" ? (
                      <CheckCircle2 className="w-4 h-4 text-semantic-success flex-shrink-0" />
                    ) : (
                      <Circle className="w-4 h-4 text-text-muted hover:text-text-primary flex-shrink-0" />
                    )}
                    <div className="min-w-0">
                      <div
                        className={`text-xs truncate ${
                          t.status === "done" ? "line-through text-text-muted" : "text-text-primary"
                        }`}
                      >
                        {t.title}
                      </div>
                      {(t.project_name || t.competition_name) && (
                        <div className="text-[10px] font-mono text-text-muted truncate">
                          {[t.project_name, t.competition_name].filter(Boolean).join(" · ")}
                        </div>
                      )}
                    </div>
                  </button>
                  <select
                    value={t.status === "todo" ? "not_started" : t.status}
                    onChange={(e) => updateTaskStatus(t, e.target.value)}
                    className="h-6 rounded-full bg-surface-primary border border-border-subtle px-2 text-[10px] font-mono text-text-secondary flex-shrink-0 focus:outline-none"
                  >
                    <option value="not_started">Not Started</option>
                    <option value="started">Started</option>
                    <option value="in_progress">In Progress</option>
                    <option value="blocked">Blocked</option>
                    <option value="review">In Review</option>
                    <option value="done">Done</option>
                  </select>
                </div>
              ))
            )}
          </div>
        </div>

        {/* Card 2: Upcoming Deadlines */}
        <div className="h-[320px] p-5 rounded-[12px] border border-border-primary bg-surface-primary shadow-specular-top flex flex-col">
          <div className="flex items-center justify-between mb-3 flex-shrink-0">
            <div className="flex items-center gap-2">
              <CalendarClock className="w-4 h-4 text-text-secondary" />
              <h2 className="text-sm font-medium text-text-primary">Upcoming Deadlines</h2>
            </div>
            <Link
              href="/dashboard/calendar"
              className="text-xs font-mono text-text-muted hover:text-text-primary flex items-center gap-1"
            >
              <span>Calendar</span>
              <ArrowRight className="w-3 h-3" />
            </Link>
          </div>

          <div className="flex-1 min-h-0 overflow-y-auto pr-1 space-y-2">
            {loadingData ? (
              <div className="text-xs text-text-muted font-mono py-4">Loading deadlines...</div>
            ) : upcomingDeadlines.length === 0 ? (
              <div className="h-full flex flex-col items-center justify-center text-center border border-dashed border-border-subtle rounded-[8px] p-4">
                <p className="text-xs text-text-muted mb-2">No upcoming deadlines scheduled.</p>
                <Link href="/dashboard/calendar">
                  <Button size="sm" variant="secondary">
                    Open Calendar
                  </Button>
                </Link>
              </div>
            ) : (
              upcomingDeadlines.map((dl) => {
                const urgency = getDeadlineUrgency(dl.start_at);
                return (
                  <Link
                    key={dl.id}
                    href={dl.url || "/dashboard/calendar"}
                    className="p-2.5 rounded-[6px] border border-border-subtle bg-surface-secondary/40 hover:bg-surface-secondary transition-colors flex items-center justify-between gap-3"
                  >
                    <div className="min-w-0">
                      <div className="text-xs font-medium text-text-primary truncate">
                        {dl.title}
                      </div>
                      <div className="text-[11px] font-mono text-text-muted mt-0.5 truncate">
                        {new Date(dl.start_at).toLocaleString()}
                      </div>
                    </div>
                    <span
                      className={`text-[10px] leading-none font-mono px-2 py-[3px] rounded-full flex-shrink-0 ${urgency.pillClassName}`}
                    >
                      {urgency.label}
                    </span>
                  </Link>
                );
              })
            )}
          </div>
        </div>

        {/* Card 3: Latest Projects */}
        <div className="h-[320px] p-5 rounded-[12px] border border-border-primary bg-surface-primary shadow-specular-top flex flex-col">
          <div className="flex items-center justify-between mb-3 flex-shrink-0">
            <div className="flex items-center gap-2">
              <FolderKanban className="w-4 h-4 text-text-secondary" />
              <h2 className="text-sm font-medium text-text-primary">Latest Projects</h2>
            </div>
            <Link
              href="/dashboard/projects"
              className="text-xs font-mono text-text-muted hover:text-text-primary flex items-center gap-1"
            >
              <span>View all</span>
              <ArrowRight className="w-3 h-3" />
            </Link>
          </div>

          <div className="flex-1 min-h-0 overflow-y-auto pr-1 space-y-2">
            {loadingData ? (
              <div className="text-xs text-text-muted font-mono py-4">Loading projects...</div>
            ) : projects.length === 0 ? (
              <div className="h-full flex flex-col items-center justify-center text-center border border-dashed border-border-subtle rounded-[8px] p-4">
                <p className="text-xs text-text-muted mb-2">
                  No projects in {activeWorkspace.name} yet.
                </p>
                <Link href="/dashboard/projects">
                  <Button size="sm" variant="secondary">
                    Open Projects
                  </Button>
                </Link>
              </div>
            ) : (
              projects.map((p) => (
                <Link
                  key={p.id}
                  href={`/dashboard/projects/${p.id}`}
                  className="p-3 rounded-[6px] border border-border-subtle bg-surface-secondary/40 hover:bg-surface-secondary transition-colors flex items-center justify-between"
                >
                  <div className="min-w-0 pr-3">
                    <div className="font-medium text-xs text-text-primary truncate">{p.name}</div>
                    <div className="text-[11px] text-text-muted font-mono mt-0.5 truncate">
                      /{p.slug} · {p.priority} priority
                    </div>
                  </div>
                  <span className="text-[11px] font-mono text-text-secondary capitalize flex-shrink-0">
                    {p.status}
                  </span>
                </Link>
              ))
            )}
          </div>
        </div>

        {/* Card 4: Latest Hackathons */}
        <div className="h-[320px] p-5 rounded-[12px] border border-border-primary bg-surface-primary shadow-specular-top flex flex-col">
          <div className="flex items-center justify-between mb-3 flex-shrink-0">
            <div className="flex items-center gap-2">
              <Trophy className="w-4 h-4 text-text-secondary" />
              <h2 className="text-sm font-medium text-text-primary">Latest Hackathons</h2>
            </div>
            <Link
              href="/dashboard/competitions"
              className="text-xs font-mono text-text-muted hover:text-text-primary flex items-center gap-1"
            >
              <span>View all</span>
              <ArrowRight className="w-3 h-3" />
            </Link>
          </div>

          <div className="flex-1 min-h-0 overflow-y-auto pr-1 space-y-2">
            {loadingData ? (
              <div className="text-xs text-text-muted font-mono py-4">Loading hackathons...</div>
            ) : competitions.length === 0 ? (
              <div className="h-full flex flex-col items-center justify-center text-center border border-dashed border-border-subtle rounded-[8px] p-4">
                <p className="text-xs text-text-muted mb-2">
                  No hackathons or competitions tracked yet.
                </p>
                <Link href="/dashboard/competitions">
                  <Button size="sm" variant="secondary">
                    Open Competitions
                  </Button>
                </Link>
              </div>
            ) : (
              competitions.map((c) => {
                const urgency = c.submission_deadline
                  ? getDeadlineUrgency(c.submission_deadline, c.status)
                  : null;
                return (
                  <Link
                    key={c.id}
                    href={`/dashboard/competitions/${c.id}`}
                    className="p-3 rounded-[6px] border border-border-subtle bg-surface-secondary/40 hover:bg-surface-secondary transition-colors flex items-center justify-between gap-3"
                  >
                    <div className="min-w-0">
                      <div className="font-medium text-xs text-text-primary truncate">{c.name}</div>
                      <div className="text-[11px] text-text-muted font-mono mt-0.5 truncate">
                        {c.organizer || "Independent"} · {c.status.replace(/_/g, " ")}
                      </div>
                    </div>
                    {urgency ? (
                      <span
                        style={urgency.pillStyle}
                        className={`text-[10px] leading-none font-mono px-2 py-[3px] rounded-full flex-shrink-0 ${urgency.pillClassName}`}
                      >
                        {urgency.label}
                      </span>
                    ) : (
                      <span className="text-[11px] font-mono text-text-muted capitalize flex-shrink-0">
                        {c.format}
                      </span>
                    )}
                  </Link>
                );
              })
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
