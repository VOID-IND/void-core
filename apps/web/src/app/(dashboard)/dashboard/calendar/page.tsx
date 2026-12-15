"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  BellRing,
  Calendar as CalendarIcon,
  ChevronLeft,
  ChevronRight,
  Clock,
  List,
  LayoutGrid,
  Plus,
  Trash2,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { DateTimePicker } from "@/components/ui/date-time-picker";
import { WaveformLoader } from "@/components/ui/waveform-loader";
import { useWorkspace } from "@/components/providers/workspace-provider";
import { ApiClient } from "@/lib/api";
import { getDeadlineUrgency } from "@/lib/deadlines";
import { dismissWarningKeys, getConflictKey, getDismissedWarningKeys } from "@/lib/warnings";

interface ProjectedCalendarItem {
  id: string;
  source_id: string;
  source_type: string;
  title: string;
  start_at: string;
  end_at?: string | null;
  status?: string | null;
  priority?: string | null;
  timezone: string;
  url?: string | null;
}

interface ConflictWarning {
  kind: string;
  severity: string;
  title: string;
  description: string;
}

interface ReminderItem {
  id: string;
  title: string;
  resource_type: string;
  remind_at: string;
  channel: string;
  status: string;
}

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

const ITEM_TYPE_LABEL: Record<string, string> = {
  task: "Task",
  competition_registration: "Reg",
  competition_deadline: "Comp",
  round: "Round",
  event: "Event",
};

function toDateKey(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export default function CalendarPage() {
  const { activeWorkspace, loading: wsLoading } = useWorkspace();
  const [viewMode, setViewMode] = useState<"month" | "agenda">("month");
  const [cursorDate, setCursorDate] = useState<Date>(() => {
    const now = new Date();
    return new Date(now.getFullYear(), now.getMonth(), 1);
  });

  const [items, setItems] = useState<ProjectedCalendarItem[]>([]);
  const [competitionDeadlines, setCompetitionDeadlines] = useState<ProjectedCalendarItem[]>([]);
  const [conflicts, setConflicts] = useState<ConflictWarning[]>([]);
  const [reminders, setReminders] = useState<ReminderItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Event modal state
  const [showEventModal, setShowEventModal] = useState(false);
  const [evtTitle, setEvtTitle] = useState("");
  const [evtType, setEvtType] = useState("milestone");
  const [evtStart, setEvtStart] = useState("");
  const [evtEnd, setEvtEnd] = useState("");
  const [evtDesc, setEvtDesc] = useState("");
  const [savingEvent, setSavingEvent] = useState(false);

  // Reminder modal state
  const [showReminderModal, setShowReminderModal] = useState(false);
  const [remTitle, setRemTitle] = useState("");
  const [remResourceType, setRemResourceType] = useState("custom");
  const [remResourceId, setRemResourceId] = useState<string | null>(null);
  const [remAt, setRemAt] = useState("");
  const [remMsg, setRemMsg] = useState("");
  const [savingReminder, setSavingReminder] = useState(false);

  const monthRange = useMemo(() => {
    const start = new Date(cursorDate.getFullYear(), cursorDate.getMonth(), 1);
    start.setDate(start.getDate() - 7);
    const end = new Date(cursorDate.getFullYear(), cursorDate.getMonth() + 1, 0, 23, 59, 59);
    end.setDate(end.getDate() + 7);
    return { start, end };
  }, [cursorDate]);

  const loadCalendarData = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams({
        workspace_id: activeWorkspace.id,
        start_at: monthRange.start.toISOString(),
        end_at: monthRange.end.toISOString(),
      });
      const [evRes, dlRes, confRes, remRes] = await Promise.all([
        ApiClient.request<ProjectedCalendarItem[]>(`/calendar/events?${params.toString()}`),
        ApiClient.request<ProjectedCalendarItem[]>(
          `/calendar/deadlines?workspace_id=${activeWorkspace.id}`
        ),
        ApiClient.request<ConflictWarning[]>(
          `/calendar/intelligence/conflicts?workspace_id=${activeWorkspace.id}`
        ),
        ApiClient.request<ReminderItem[]>(`/reminders?workspace_id=${activeWorkspace.id}`),
      ]);
      if (evRes.success && evRes.data) setItems(evRes.data);
      else if (!evRes.success) setError(evRes.error?.message || "Failed to load calendar.");
      if (dlRes.success && dlRes.data) setCompetitionDeadlines(dlRes.data);
      if (confRes.success && confRes.data) {
        const dismissed = getDismissedWarningKeys(activeWorkspace.id);
        setConflicts(confRes.data.filter((c) => !dismissed.has(getConflictKey(c))));
      }
      if (remRes.success && remRes.data) setReminders(remRes.data);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, monthRange]);

  useEffect(() => {
    loadCalendarData();
  }, [loadCalendarData]);

  const itemsByDay = useMemo(() => {
    const map = new Map<string, ProjectedCalendarItem[]>();
    for (const item of items) {
      const key = toDateKey(new Date(item.start_at));
      const arr = map.get(key) || [];
      arr.push(item);
      map.set(key, arr);
    }
    return map;
  }, [items]);

  const calendarCells = useMemo(() => {
    const year = cursorDate.getFullYear();
    const month = cursorDate.getMonth();
    const firstDay = new Date(year, month, 1);
    const startOffset = firstDay.getDay();
    const daysInMonth = new Date(year, month + 1, 0).getDate();
    const totalCells = Math.ceil((startOffset + daysInMonth) / 7) * 7;
    const cells: { date: Date; inMonth: boolean }[] = [];
    for (let i = 0; i < totalCells; i++) {
      const d = new Date(year, month, 1 - startOffset + i);
      cells.push({ date: d, inMonth: d.getMonth() === month });
    }
    return cells;
  }, [cursorDate]);

  const handleCreateEvent = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !evtTitle.trim() || !evtStart) return;
    setSavingEvent(true);
    setError(null);
    try {
      const res = await ApiClient.request(`/calendar/events?workspace_id=${activeWorkspace.id}`, {
        method: "POST",
        body: JSON.stringify({
          title: evtTitle.trim(),
          event_type: evtType,
          start_at: evtStart,
          end_at: evtEnd || null,
          description: evtDesc.trim() || null,
          all_day: false,
        }),
      });
      if (!res.success) {
        setError(res.error?.message || "Could not create calendar event.");
        return;
      }
      setEvtTitle("");
      setEvtDesc("");
      setEvtStart("");
      setEvtEnd("");
      setShowEventModal(false);
      await loadCalendarData();
    } finally {
      setSavingEvent(false);
    }
  };

  const handleDeleteCustomEvent = async (sourceId: string) => {
    const res = await ApiClient.request(`/calendar/events/${sourceId}`, { method: "DELETE" });
    if (res.success) {
      await loadCalendarData();
    }
  };

  const handleCreateReminder = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !remTitle.trim() || !remAt) return;
    setSavingReminder(true);
    setError(null);
    try {
      const res = await ApiClient.request(`/reminders?workspace_id=${activeWorkspace.id}`, {
        method: "POST",
        body: JSON.stringify({
          resource_type: remResourceType,
          resource_id: remResourceId,
          title: remTitle.trim(),
          remind_at: remAt,
          channel: "in_app",
        }),
      });
      if (!res.success) {
        setError(res.error?.message || "Could not schedule reminder.");
        return;
      }
      setRemTitle("");
      setRemResourceType("custom");
      setRemResourceId(null);
      setRemMsg("");
      setRemAt("");
      setShowReminderModal(false);
      await loadCalendarData();
    } finally {
      setSavingReminder(false);
    }
  };

  const handleCancelReminder = async (id: string) => {
    const res = await ApiClient.request(`/reminders/${id}`, { method: "DELETE" });
    if (res.success) {
      await loadCalendarData();
    }
  };

  if (wsLoading || !activeWorkspace) {
    return (
      <div className="py-16 flex justify-center">
        <WaveformLoader label="Loading unified calendar..." />
      </div>
    );
  }

  const todayKey = toDateKey(new Date());
  const monthLabel = cursorDate.toLocaleDateString(undefined, {
    month: "long",
    year: "numeric",
  });

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-5 border-b border-border-subtle">
        <div>
          <h1 className="text-2xl font-medium tracking-tight text-text-primary">
            Calendar & Deadlines
          </h1>
          <p className="text-xs text-text-muted font-mono mt-1">
            Unified schedule across tasks, competitions, rounds & milestones in {activeWorkspace.name}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center rounded-[6px] border border-border-primary bg-surface-primary p-0.5">
            <button
              type="button"
              onClick={() => setViewMode("month")}
              className={`px-2.5 py-1 text-xs rounded-[4px] flex items-center gap-1.5 transition-colors ${
                viewMode === "month"
                  ? "bg-surface-secondary text-text-primary font-medium"
                  : "text-text-muted hover:text-text-primary"
              }`}
            >
              <LayoutGrid className="w-3.5 h-3.5" />
              <span>Month</span>
            </button>
            <button
              type="button"
              onClick={() => setViewMode("agenda")}
              className={`px-2.5 py-1 text-xs rounded-[4px] flex items-center gap-1.5 transition-colors ${
                viewMode === "agenda"
                  ? "bg-surface-secondary text-text-primary font-medium"
                  : "text-text-muted hover:text-text-primary"
              }`}
            >
              <List className="w-3.5 h-3.5" />
              <span>Agenda</span>
            </button>
          </div>

          <Button
            size="sm"
            variant="secondary"
            className="gap-1.5"
            onClick={() => setShowReminderModal(true)}
          >
            <BellRing className="w-3.5 h-3.5" />
            <span>Set Reminder</span>
          </Button>
          <Button
            size="sm"
            variant="primary"
            className="gap-1.5"
            onClick={() => setShowEventModal(true)}
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Add Event</span>
          </Button>
        </div>
      </div>

      {error && (
        <div className="p-3 rounded-[8px] border border-semantic-danger/30 bg-semantic-danger/10 text-xs text-semantic-danger">
          {error}
        </div>
      )}

      {/* Conflict Intelligence Banner */}
      {conflicts.length > 0 && (
        <div className="p-4 rounded-[10px] border border-border-primary bg-surface-primary space-y-2.5">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-medium text-text-primary">
              <AlertTriangle className="w-4 h-4 text-semantic-warning" />
              <span>Schedule Intelligence · {conflicts.length} detected</span>
            </div>
            <button
              type="button"
              onClick={() => {
                if (!activeWorkspace) return;
                dismissWarningKeys(activeWorkspace.id, conflicts.map(getConflictKey));
                setConflicts([]);
              }}
              className="text-[11px] font-mono text-text-secondary hover:text-text-primary transition-colors"
            >
              Mark all read
            </button>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
            {conflicts.map((c, idx) => (
              <div
                key={`${c.kind}-${idx}`}
                className="p-2.5 rounded-[6px] border border-border-subtle bg-surface-secondary/50 flex items-start justify-between gap-3"
              >
                <div className="min-w-0">
                  <div className="text-xs font-medium text-text-primary truncate">{c.title}</div>
                  <div className="text-[11px] text-text-muted mt-0.5">{c.description}</div>
                </div>
                <div className="flex items-center gap-1.5 shrink-0">
                  <span
                    className={`text-[10px] font-mono uppercase px-1.5 py-0.5 rounded border border-border-subtle ${
                      c.severity === "danger" ? "text-semantic-danger" : "text-semantic-warning"
                    }`}
                  >
                    {c.severity}
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      if (!activeWorkspace) return;
                      const key = getConflictKey(c);
                      dismissWarningKeys(activeWorkspace.id, [key]);
                      setConflicts((prev) => prev.filter((item) => getConflictKey(item) !== key));
                    }}
                    className="text-[10px] font-mono px-2 py-1 rounded border border-border-primary bg-surface-primary hover:bg-surface-hover text-text-secondary hover:text-text-primary transition-colors"
                  >
                    Mark read
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Month Navigation */}
      <div className="flex flex-wrap gap-3 items-center justify-between">
        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant="secondary"
            onClick={() =>
              setCursorDate(new Date(cursorDate.getFullYear(), cursorDate.getMonth() - 1, 1))
            }
            aria-label="Previous month"
          >
            <ChevronLeft className="w-3.5 h-3.5" />
          </Button>
          <span className="text-sm font-medium text-text-primary min-w-[110px] sm:min-w-[140px] text-center">
            {monthLabel}
          </span>
          <Button
            size="sm"
            variant="secondary"
            onClick={() =>
              setCursorDate(new Date(cursorDate.getFullYear(), cursorDate.getMonth() + 1, 1))
            }
            aria-label="Next month"
          >
            <ChevronRight className="w-3.5 h-3.5" />
          </Button>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => {
              const now = new Date();
              setCursorDate(new Date(now.getFullYear(), now.getMonth(), 1));
            }}
          >
            Today
          </Button>
        </div>
        <span className="text-xs font-mono text-text-muted">
          {loading ? "Syncing..." : `${items.length} items in window`}
        </span>
      </div>

      {/* Main Calendar View */}
      {viewMode === "month" ? (
        <div className="rounded-[10px] border border-border-primary bg-surface-primary overflow-x-auto">
          <div className="min-w-[640px]">
          <div className="grid grid-cols-7 border-b border-border-subtle bg-surface-secondary/50">
            {WEEKDAYS.map((day) => (
              <div
                key={day}
                className="px-2.5 py-2 text-[11px] font-mono uppercase tracking-wider text-text-muted border-r last:border-r-0 border-border-subtle"
              >
                {day}
              </div>
            ))}
          </div>
          <div className="grid grid-cols-7">
            {calendarCells.map(({ date, inMonth }) => {
              const key = toDateKey(date);
              const dayItems = itemsByDay.get(key) || [];
              const isToday = key === todayKey;
              return (
                <div
                  key={key}
                  className={`min-h-[112px] p-2 border-r border-b border-border-subtle flex flex-col gap-1 ${
                    inMonth ? "bg-surface-primary" : "bg-canvas/60 text-text-muted/60"
                  }`}
                >
                  <div className="flex items-center justify-between mb-0.5">
                    <span
                      className={`text-[11px] font-mono px-1.5 py-0.5 rounded-[4px] ${
                        isToday
                          ? "bg-text-primary text-canvas font-semibold"
                          : inMonth
                          ? "text-text-secondary"
                          : "text-text-muted/60"
                      }`}
                    >
                      {date.getDate()}
                    </span>
                    {dayItems.length > 0 && (
                      <span className="text-[10px] font-mono text-text-muted">
                        {dayItems.length}
                      </span>
                    )}
                  </div>
                  <div className="space-y-1 overflow-y-auto max-h-[84px]">
                    {dayItems.slice(0, 3).map((item) => {
                      const urgency = getDeadlineUrgency(item.start_at);
                      return (
                        <Link
                          key={item.id}
                          href={item.url || "/dashboard/calendar"}
                          className="block px-1.5 py-1 rounded-[4px] border border-border-subtle bg-surface-secondary/70 hover:bg-surface-hover transition-colors"
                        >
                          <div className="flex items-center justify-between gap-1">
                            <span className="text-[9px] font-mono text-text-muted uppercase truncate">
                              {ITEM_TYPE_LABEL[item.source_type] || item.source_type}
                            </span>
                            <span
                              className={`text-[8px] leading-none font-mono px-1 py-[2px] rounded-full flex-shrink-0 ${urgency.pillClassName}`}
                            >
                              {urgency.label}
                            </span>
                          </div>
                          <div className="text-[11px] text-text-primary truncate font-medium mt-0.5">
                            {item.title}
                          </div>
                        </Link>
                      );
                    })}
                    {dayItems.length > 3 && (
                      <button
                        type="button"
                        onClick={() => setViewMode("agenda")}
                        className="text-[10px] font-mono text-text-muted hover:text-text-primary px-1"
                      >
                        +{dayItems.length - 3} more
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
          </div>
        </div>
      ) : (
        <div className="rounded-[10px] border border-border-primary bg-surface-primary divide-y divide-border-subtle">
          {items.length === 0 ? (
            <div className="p-8 text-center text-xs text-text-muted font-mono">
              No scheduled items in this window.
            </div>
          ) : (
            items.map((item) => {
              const urgency = getDeadlineUrgency(item.start_at);
              return (
                <div
                  key={item.id}
                  className="p-3.5 flex items-center justify-between gap-4 hover:bg-surface-secondary/30 transition-colors"
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <CalendarIcon className="w-4 h-4 text-text-muted flex-shrink-0" />
                    <div className="min-w-0">
                      <Link
                        href={item.url || "/dashboard/calendar"}
                        className="text-xs font-medium text-text-primary hover:underline truncate block"
                      >
                        {item.title}
                      </Link>
                      <div className="text-[11px] font-mono text-text-muted mt-0.5">
                        {new Date(item.start_at).toLocaleString()} ·{" "}
                        {ITEM_TYPE_LABEL[item.source_type] || item.source_type}
                        {item.status ? ` · ${item.status}` : ""}
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-2 flex-shrink-0">
                    <span
                      className={`text-[9px] leading-none font-mono px-1.5 py-[3px] rounded-full ${urgency.pillClassName}`}
                    >
                      {urgency.label}
                    </span>
                    {item.source_type === "event" && (
                      <button
                        type="button"
                        onClick={() => handleDeleteCustomEvent(item.source_id)}
                        className="p-1.5 text-text-muted hover:text-semantic-danger rounded-[4px] hover:bg-surface-secondary transition-colors"
                        title="Delete event"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                </div>
              );
            })
          )}
        </div>
      )}

      {/* Scheduled Reminders List */}
      <div className="p-5 rounded-[10px] border border-border-primary bg-surface-primary space-y-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Clock className="w-4 h-4 text-text-secondary" />
            <h2 className="text-sm font-medium text-text-primary">Scheduled Reminders</h2>
          </div>
          <span className="text-[11px] font-mono text-text-muted">{reminders.length} total</span>
        </div>

        {reminders.length === 0 ? (
          <div className="py-5 text-center border border-dashed border-border-subtle rounded-[8px] text-xs text-text-muted">
            No reminders scheduled. Click &ldquo;Set Reminder&rdquo; to schedule an in-app alert.
          </div>
        ) : (
          <div className="divide-y divide-border-subtle border border-border-subtle rounded-[8px]">
            {reminders.map((r) => (
              <div key={r.id} className="px-3.5 py-2.5 flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="text-xs font-medium text-text-primary truncate">{r.title}</div>
                  <div className="text-[11px] font-mono text-text-muted mt-0.5">
                    {new Date(r.remind_at).toLocaleString()} · {r.channel}
                  </div>
                </div>
                <div className="flex items-center gap-2 flex-shrink-0">
                  <span
                    className={`text-[10px] font-mono uppercase px-1.5 py-0.5 rounded border border-border-subtle ${
                      r.status === "sent"
                        ? "text-semantic-success"
                        : r.status === "cancelled"
                        ? "text-text-muted"
                        : "text-text-secondary"
                    }`}
                  >
                    {r.status}
                  </span>
                  {r.status === "pending" && (
                    <button
                      type="button"
                      onClick={() => handleCancelReminder(r.id)}
                      className="p-1 text-text-muted hover:text-semantic-danger"
                      title="Cancel reminder"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Add Event Modal */}
      {showEventModal && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <div className="w-full max-w-md rounded-[12px] border border-border-primary bg-surface-elevated p-5 space-y-4 shadow-elevation-modal">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-medium text-text-primary">Add Calendar Event</h3>
              <button
                type="button"
                onClick={() => setShowEventModal(false)}
                className="text-text-muted hover:text-text-primary"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={handleCreateEvent} className="space-y-3">
              <div>
                <label className="block text-[11px] font-mono text-text-muted mb-1">Title</label>
                <input
                  type="text"
                  required
                  value={evtTitle}
                  onChange={(e) => setEvtTitle(e.target.value)}
                  placeholder="Demo pitch rehearsal"
                  className="w-full px-3 py-1.5 text-xs rounded-[6px] border border-border-primary bg-surface-primary text-text-primary focus:outline-none focus:border-border-strong"
                />
              </div>
              <div>
                <label className="block text-[11px] font-mono text-text-muted mb-1">Type</label>
                <select
                  value={evtType}
                  onChange={(e) => setEvtType(e.target.value)}
                  className="w-full px-3 py-1.5 text-xs rounded-[6px] border border-border-primary bg-surface-primary text-text-primary focus:outline-none focus:border-border-strong"
                >
                  <option value="milestone">Milestone</option>
                  <option value="hackathon">Hackathon</option>
                  <option value="meeting">Meeting</option>
                  <option value="deadline">Deadline</option>
                </select>
              </div>
              <div>
                <label className="block text-[11px] font-mono text-text-muted mb-1">Start</label>
                <DateTimePicker value={evtStart} onChange={setEvtStart} placeholder="Pick start date & time" />
              </div>
              <div>
                <label className="block text-[11px] font-mono text-text-muted mb-1">
                  End (optional)
                </label>
                <DateTimePicker value={evtEnd} onChange={setEvtEnd} placeholder="Pick end date & time" />
              </div>
              <div>
                <label className="block text-[11px] font-mono text-text-muted mb-1">
                  Notes (optional)
                </label>
                <textarea
                  rows={2}
                  value={evtDesc}
                  onChange={(e) => setEvtDesc(e.target.value)}
                  className="w-full px-3 py-1.5 text-xs rounded-[6px] border border-border-primary bg-surface-primary text-text-primary focus:outline-none focus:border-border-strong"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="secondary" size="sm" onClick={() => setShowEventModal(false)}>
                  Cancel
                </Button>
                <Button type="submit" variant="primary" size="sm" disabled={savingEvent || !evtStart}>
                  {savingEvent ? "Saving..." : "Create Event"}
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Set Reminder Modal */}
      {showReminderModal && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
          <div className="w-full max-w-lg rounded-[12px] border border-border-primary bg-surface-elevated p-5 space-y-4 shadow-elevation-modal max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-medium text-text-primary">Schedule Reminder</h3>
              <button
                type="button"
                onClick={() => setShowReminderModal(false)}
                className="text-text-muted hover:text-text-primary"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* Competition & Round Deadlines Picker */}
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-mono uppercase tracking-wider text-text-muted">
                  Competition &amp; Round Deadlines ({competitionDeadlines.length})
                </span>
                <span className="text-[10px] font-mono text-text-muted">Click to prefill</span>
              </div>
              {competitionDeadlines.length === 0 ? (
                <div className="p-3 rounded-[6px] border border-dashed border-border-subtle text-[11px] text-text-muted font-mono">
                  No competition or round deadlines found for your accessible competitions.
                </div>
              ) : (
                <div className="max-h-48 overflow-y-auto divide-y divide-border-subtle rounded-[8px] border border-border-subtle bg-surface-primary">
                  {competitionDeadlines.map((dl) => {
                    const urgency = getDeadlineUrgency(dl.start_at);
                    const isSelected = remResourceId === dl.source_id && remTitle === dl.title;
                    return (
                      <button
                        key={dl.id}
                        type="button"
                        onClick={() => {
                          setRemTitle(dl.title);
                          setRemResourceType(dl.source_type === "round" ? "round" : "competition");
                          setRemResourceId(dl.source_id);
                          const dlTime = new Date(dl.start_at).getTime();
                          const dayBefore = dlTime - 24 * 60 * 60 * 1000;
                          const targetTime = dayBefore > Date.now() ? dayBefore : dlTime;
                          setRemAt(new Date(targetTime).toISOString());
                        }}
                        className={`w-full px-3 py-2 text-left flex items-center justify-between gap-3 transition-colors ${
                          isSelected ? "bg-surface-secondary" : "hover:bg-surface-hover"
                        }`}
                      >
                        <div className="min-w-0">
                          <div className="text-xs font-medium text-text-primary truncate">
                            {dl.title}
                          </div>
                          <div className="text-[10px] font-mono text-text-muted mt-0.5">
                            {new Date(dl.start_at).toLocaleString()}
                          </div>
                        </div>
                        <span
                          className={`text-[10px] font-mono px-2 py-0.5 rounded-full flex-shrink-0 ${urgency.pillClassName}`}
                        >
                          {urgency.label}
                        </span>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            <form onSubmit={handleCreateReminder} className="space-y-3 pt-1 border-t border-border-subtle">
              <div>
                <label className="block text-[11px] font-mono text-text-muted mb-1">Title</label>
                <input
                  type="text"
                  required
                  value={remTitle}
                  onChange={(e) => setRemTitle(e.target.value)}
                  placeholder="Submit hackathon video before cutoff"
                  className="w-full px-3 py-1.5 text-xs rounded-[6px] border border-border-primary bg-surface-primary text-text-primary focus:outline-none focus:border-border-strong"
                />
              </div>
              <div>
                <label className="block text-[11px] font-mono text-text-muted mb-1">Remind At</label>
                <DateTimePicker value={remAt} onChange={setRemAt} placeholder="Pick reminder date & time" />
              </div>
              <div>
                <label className="block text-[11px] font-mono text-text-muted mb-1">
                  Message (optional)
                </label>
                <textarea
                  rows={2}
                  value={remMsg}
                  onChange={(e) => setRemMsg(e.target.value)}
                  className="w-full px-3 py-1.5 text-xs rounded-[6px] border border-border-primary bg-surface-primary text-text-primary focus:outline-none focus:border-border-strong"
                />
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="secondary" size="sm" onClick={() => setShowReminderModal(false)}>
                  Cancel
                </Button>
                <Button type="submit" variant="primary" size="sm" disabled={savingReminder || !remAt}>
                  {savingReminder ? "Scheduling..." : "Schedule"}
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
