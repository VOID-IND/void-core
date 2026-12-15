"use client";

import React, { useEffect, useState, useCallback } from "react";
import { useParams, useRouter } from "next/navigation";
import { useTabSegment } from "@/components/dashboard/tab-route-view";
import Link from "next/link";
import {
  ArrowLeft,
  FolderGit2,
  Lock,
  Plus,
  Unlink,
  Flag,
  Layers,
  Users,
  Shield,
  Trash2,
  Eye,
  Pencil,
  Share2,
  Save,
  Braces,
  X,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ConfirmDeleteModal } from "@/components/ui/confirm-delete-modal";
import { ShareBriefModal } from "@/components/share/share-brief-modal";
import { HackathonBriefView } from "@/components/brief/brief-views";
import { CompetitionJsonPayload, JsonPopulateModal } from "@/components/import/json-populate-modal";
import { MarkdownEditor } from "@/components/ui/markdown-editor";
import { WaveformLoader } from "@/components/ui/waveform-loader";
import { DateTimePicker } from "@/components/ui/date-time-picker";
import { StickyNotesBoard } from "@/components/sticky-notes/sticky-notes-board";
import { getDeadlineUrgency } from "@/lib/deadlines";
import { useWorkspace } from "@/components/providers/workspace-provider";
import { ApiClient } from "@/lib/api";

interface TrackItem {
  id: string;
  name: string;
  prize_details?: string;
}

interface RoundItem {
  id: string;
  name: string;
  round_order: number;
  status: string;
  deadline?: string;
  deliverables?: string;
}

interface LinkedProject {
  link_id: string;
  project_id: string;
  project_name: string;
  project_slug: string;
  project_status: string;
  inherit_permissions: boolean;
}

interface SubmissionItem {
  id: string;
  title: string;
  repo_url?: string;
  live_url?: string;
  demo_video_url?: string;
  pitch_deck_url?: string;
  is_frozen: boolean;
  content_hash: string;
  submitted_at: string;
}

interface CompetitionDetail {
  id: string;
  name: string;
  organizer?: string;
  short_description?: string;
  official_website?: string;
  registration_url?: string;
  submission_url?: string;
  status: string;
  format: string;
  location?: string;
  prize_pool?: string;
  rules_summary?: string;
  judging_criteria?: string;
  team_size_min?: number;
  team_size_max?: number;
  submission_deadline?: string;
  custom_field_values?: Record<string, unknown>;
  my_role?: string;
  tracks: TrackItem[];
  rounds: RoundItem[];
  linked_projects: LinkedProject[];
  submissions: SubmissionItem[];
}

interface WorkspaceProject {
  id: string;
  name: string;
}

interface ResourceMember {
  grant_id: string;
  user_id: string;
  display_name: string;
  role: string;
}

interface WorkspaceMember {
  user_id: string;
  display_name?: string;
  email?: string;
  role: string;
}

const LIFECYCLE_STAGES = [
  "discovered",
  "registered",
  "building",
  "ready_for_submission",
  "submitted",
  "finalist",
  "winner",
];

export default function CompetitionDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const compId = useTabSegment(2, params.id);
  const { activeWorkspace } = useWorkspace();
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deletingComp, setDeletingComp] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<"view" | "edit">("view");
  const [shareOpen, setShareOpen] = useState(false);
  const [jsonOpen, setJsonOpen] = useState(false);
  const [pendingTracks, setPendingTracks] = useState<Array<{ name: string; description?: string; prize_details?: string }>>([]);
  const [pendingRounds, setPendingRounds] = useState<Array<{ name: string; round_order?: number; deadline?: string; deliverables?: string }>>([]);

  // Editable brief fields
  const [editOrganizer, setEditOrganizer] = useState("");
  const [editPrizePool, setEditPrizePool] = useState("");
  const [editLocation, setEditLocation] = useState("");
  const [editWebsite, setEditWebsite] = useState("");
  const [editRegUrl, setEditRegUrl] = useState("");
  const [editSubUrl, setEditSubUrl] = useState("");
  const [editShortDesc, setEditShortDesc] = useState("");
  const [editRules, setEditRules] = useState("");
  const [editJudging, setEditJudging] = useState("");
  const [editDeadline, setEditDeadline] = useState("");
  const [editRegDeadline, setEditRegDeadline] = useState("");
  const [editStartAt, setEditStartAt] = useState("");
  const [editEndAt, setEditEndAt] = useState("");
  const [editStatus, setEditStatus] = useState("discovered");
  const [editFormat, setEditFormat] = useState("online");
  const [editTeamMin, setEditTeamMin] = useState<number | undefined>(undefined);
  const [editTeamMax, setEditTeamMax] = useState<number | undefined>(undefined);
  const [editImportantLinks, setEditImportantLinks] = useState<Array<{ label: string; url: string }>>([]);
  const [savingBrief, setSavingBrief] = useState(false);

  const [comp, setComp] = useState<CompetitionDetail | null>(null);
  const [allProjects, setAllProjects] = useState<WorkspaceProject[]>([]);
  const [compMembers, setCompMembers] = useState<ResourceMember[]>([]);
  const [wsMembers, setWsMembers] = useState<WorkspaceMember[]>([]);
  const [loading, setLoading] = useState(true);

  // Forms
  const [selectedProjectId, setSelectedProjectId] = useState("");
  const [grantUserId, setGrantUserId] = useState("");
  const [grantRole, setGrantRole] = useState("contributor");
  const [trackName, setTrackName] = useState("");
  const [roundName, setRoundName] = useState("");
  const [roundDeadline, setRoundDeadline] = useState("");
  const [subTitle, setSubTitle] = useState("");
  const [repoUrl, setRepoUrl] = useState("");
  const [liveUrl, setLiveUrl] = useState("");
  const [videoUrl, setVideoUrl] = useState("");
  const [pitchUrl, setPitchUrl] = useState("");

  const loadAll = useCallback(async () => {
    if (!activeWorkspace || !compId) return;
    const compEp = `/competitions/${compId}?workspace_id=${activeWorkspace.id}`;
    const projEp = `/projects?workspace_id=${activeWorkspace.id}`;
    const cmEp = `/competitions/${compId}/members?workspace_id=${activeWorkspace.id}`;
    const wmEp = `/workspaces/${activeWorkspace.id}/members`;

    const cachedComp = ApiClient.getCached<CompetitionDetail>(compEp);
    if (cachedComp) {
      setComp(cachedComp);
      const cachedProj = ApiClient.getCached<WorkspaceProject[]>(projEp);
      const cachedCm = ApiClient.getCached<ResourceMember[]>(cmEp);
      const cachedWm = ApiClient.getCached<WorkspaceMember[]>(wmEp);
      if (cachedProj) setAllProjects(cachedProj);
      if (cachedCm) setCompMembers(cachedCm);
      if (cachedWm) setWsMembers(cachedWm);
      setLoading(false);
    } else {
      setLoading(true);
    }
    try {
      const [compRes, projRes, cmRes, wmRes] = await Promise.all([
        ApiClient.request<CompetitionDetail>(compEp),
        ApiClient.request<WorkspaceProject[]>(projEp),
        ApiClient.request<ResourceMember[]>(cmEp),
        ApiClient.request<WorkspaceMember[]>(wmEp),
      ]);
      if (compRes.success && compRes.data) {
        const c = compRes.data;
        setComp(c);
        setEditOrganizer(c.organizer || "");
        setEditPrizePool(c.prize_pool || "");
        setEditLocation(c.location || "");
        setEditWebsite(c.official_website || "");
        setEditRegUrl(c.registration_url || "");
        setEditSubUrl(c.submission_url || "");
        setEditShortDesc(c.short_description || "");
        setEditRules(c.rules_summary || "");
        setEditJudging(c.judging_criteria || "");
        setEditDeadline(c.submission_deadline || "");
        setEditStatus(c.status || "discovered");
        setEditFormat(c.format || "online");
        setEditTeamMin(c.team_size_min);
        setEditTeamMax(c.team_size_max);
        const rawImp = c.custom_field_values?.important_links;
        setEditImportantLinks(
          Array.isArray(rawImp)
            ? rawImp
                .filter((i): i is { label?: string; url?: string } => Boolean(i && typeof i === "object"))
                .map((i) => ({ label: i.label || "", url: i.url || "" }))
                .filter((i) => i.url.trim().length > 0)
            : []
        );
      }
      if (projRes.success && projRes.data) setAllProjects(projRes.data);
      if (cmRes.success && cmRes.data) setCompMembers(cmRes.data);
      if (wmRes.success && wmRes.data) setWsMembers(wmRes.data);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, compId]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const updateStatus = async (newStatus: string) => {
    if (!activeWorkspace || !comp) return;
    setComp({ ...comp, status: newStatus });
    await ApiClient.request(`/competitions/${comp.id}?workspace_id=${activeWorkspace.id}`, {
      method: "PATCH",
      body: JSON.stringify({ status: newStatus }),
    });
  };

  const updateDeadline = async (newDeadlineIso: string) => {
    if (!activeWorkspace || !comp) return;
    setComp({ ...comp, submission_deadline: newDeadlineIso || undefined });
    await ApiClient.request(`/competitions/${comp.id}?workspace_id=${activeWorkspace.id}`, {
      method: "PATCH",
      body: JSON.stringify({ submission_deadline: newDeadlineIso || null }),
    });
  };

  const handleLinkProject = async () => {
    if (!activeWorkspace || !selectedProjectId) return;
    await ApiClient.request(
      `/competitions/${compId}/projects/${selectedProjectId}/link?workspace_id=${activeWorkspace.id}&inherit_permissions=true`,
      { method: "POST" }
    );
    setSelectedProjectId("");
    await loadAll();
  };

  const handleUnlink = async (projectId: string) => {
    if (!activeWorkspace) return;
    await ApiClient.request(
      `/competitions/${compId}/projects/${projectId}/link?workspace_id=${activeWorkspace.id}`,
      { method: "DELETE" }
    );
    await loadAll();
  };

  const handleAddTrack = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !trackName.trim()) return;
    await ApiClient.request(`/competitions/${compId}/tracks?workspace_id=${activeWorkspace.id}`, {
      method: "POST",
      body: JSON.stringify({ name: trackName.trim() }),
    });
    setTrackName("");
    await loadAll();
  };

  const handleAddRound = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !roundName.trim()) return;
    await ApiClient.request(`/competitions/${compId}/rounds?workspace_id=${activeWorkspace.id}`, {
      method: "POST",
      body: JSON.stringify({
        name: roundName.trim(),
        round_order: (comp?.rounds.length || 0) + 1,
        deadline: roundDeadline || null,
      }),
    });
    setRoundName("");
    setRoundDeadline("");
    await loadAll();
  };

  const updateRoundDeadline = async (roundId: string, newDeadlineIso: string) => {
    if (!activeWorkspace || !comp) return;
    setComp({
      ...comp,
      rounds: comp.rounds.map((r) =>
        r.id === roundId ? { ...r, deadline: newDeadlineIso || undefined } : r
      ),
    });
    await ApiClient.request(
      `/competitions/${compId}/rounds/${roundId}?workspace_id=${activeWorkspace.id}`,
      {
        method: "PATCH",
        body: JSON.stringify({ deadline: newDeadlineIso || null }),
      }
    );
  };

  const handleFreezeSubmission = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !subTitle.trim()) return;
    await ApiClient.request(`/competitions/${compId}/submissions?workspace_id=${activeWorkspace.id}`, {
      method: "POST",
      body: JSON.stringify({
        project_id: comp?.linked_projects[0]?.project_id || undefined,
        title: subTitle.trim(),
        repo_url: repoUrl || undefined,
        live_url: liveUrl || undefined,
        demo_video_url: videoUrl || undefined,
        pitch_deck_url: pitchUrl || undefined,
      }),
    });
    setSubTitle("");
    setRepoUrl("");
    setLiveUrl("");
    setVideoUrl("");
    setPitchUrl("");
    await loadAll();
  };

  const handleGrantMember = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !grantUserId) return;
    await ApiClient.request(`/competitions/${compId}/members?workspace_id=${activeWorkspace.id}`, {
      method: "POST",
      body: JSON.stringify({ user_id: grantUserId, role: grantRole }),
    });
    setGrantUserId("");
    await loadAll();
  };

  const handleRevokeMember = async (userId: string) => {
    if (!activeWorkspace) return;
    await ApiClient.request(`/competitions/${compId}/members/${userId}?workspace_id=${activeWorkspace.id}`, {
      method: "DELETE",
    });
    await loadAll();
  };

  if (loading) {
    return (
      <div className="py-16 flex justify-center">
        <WaveformLoader label="Loading hackathon..." />
      </div>
    );
  }

  if (!comp) {
    return (
      <div className="text-xs text-text-secondary py-8">
        Competition not found.{" "}
        <Link href="/dashboard/competitions" className="underline text-text-primary">
          Back to competitions
        </Link>
      </div>
    );
  }

  const unlinkedProjects = allProjects.filter(
    (p) => !comp.linked_projects.some((lp) => lp.project_id === p.id)
  );
  const compRole = comp.my_role || "viewer";
  const canEditComp = ["owner", "co_owner", "admin", "maintainer", "editor"].includes(compRole);
  const canManageCompMembers = ["owner", "co_owner", "admin", "maintainer"].includes(compRole);
  const canDeleteComp = ["owner", "co_owner", "admin"].includes(compRole);

  const handleSaveBrief = async () => {
    if (!activeWorkspace || !comp || !canEditComp) return;
    setSavingBrief(true);
    try {
      await ApiClient.request(`/competitions/${comp.id}?workspace_id=${activeWorkspace.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          organizer: editOrganizer || null,
          prize_pool: editPrizePool || null,
          location: editLocation || null,
          official_website: editWebsite || null,
          registration_url: editRegUrl || null,
          submission_url: editSubUrl || null,
          short_description: editShortDesc || null,
          rules_summary: editRules || null,
          judging_criteria: editJudging || null,
          submission_deadline: editDeadline || null,
          registration_deadline: editRegDeadline || null,
          competition_start_at: editStartAt || null,
          competition_end_at: editEndAt || null,
          status: editStatus || undefined,
          format: editFormat || undefined,
          team_size_min: editTeamMin,
          team_size_max: editTeamMax,
          custom_field_values: {
            ...(comp.custom_field_values || {}),
            important_links: editImportantLinks
              .map((l) => ({ label: l.label.trim(), url: l.url.trim() }))
              .filter((l) => l.url.length > 0),
          },
        }),
      });
      if (pendingTracks.length > 0 || pendingRounds.length > 0) {
        await Promise.all([
          ...pendingTracks.map((t) =>
            ApiClient.request(`/competitions/${comp.id}/tracks?workspace_id=${activeWorkspace.id}`, {
              method: "POST",
              body: JSON.stringify(t),
            })
          ),
          ...pendingRounds.map((r, idx) =>
            ApiClient.request(`/competitions/${comp.id}/rounds?workspace_id=${activeWorkspace.id}`, {
              method: "POST",
              body: JSON.stringify({ ...r, round_order: r.round_order || idx + 1 }),
            })
          ),
        ]);
        setPendingTracks([]);
        setPendingRounds([]);
      }
      await loadAll();
      setViewMode("view");
    } finally {
      setSavingBrief(false);
    }
  };

  const handleDeleteComp = async () => {
    if (!activeWorkspace || !comp || !canDeleteComp) return;
    setDeletingComp(true);
    setDeleteError(null);
    try {
      const res = await ApiClient.request(
        `/competitions/${comp.id}?workspace_id=${activeWorkspace.id}`,
        { method: "DELETE" }
      );
      if (!res.success) {
        setDeleteError(res.error?.message || "Failed to delete hackathon.");
        return;
      }
      setConfirmDelete(false);
      router.push("/dashboard/competitions");
    } finally {
      setDeletingComp(false);
    }
  };

  return (
    <div className="space-y-6">
      <Link
        href="/dashboard/competitions"
        className="inline-flex items-center gap-1.5 text-xs text-text-muted hover:text-text-primary transition-colors"
      >
        <ArrowLeft className="w-3.5 h-3.5" />
        <span>Hackathons & Competitions</span>
      </Link>

      {/* Header */}
      <div className="p-6 rounded-[12px] border border-border-primary bg-surface-primary shadow-specular-top flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-medium tracking-tight text-text-primary">{comp.name}</h1>
          <p className="text-xs text-text-muted font-mono mt-1">
            {comp.organizer || "Independent"} · {comp.format}
            {comp.prize_pool ? ` · ${comp.prize_pool}` : ""}
          </p>
          <p className="text-[11px] font-mono text-text-muted mt-1">
            Your access role: <span className="text-text-primary capitalize">{compRole}</span>
            {compRole === "viewer" && " (Read-only)"}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 sm:gap-3 w-full sm:w-auto">
          <div className="flex items-center gap-2">
            <span className="text-[11px] font-mono text-text-muted">Deadline:</span>
            {canEditComp ? (
              <DateTimePicker
                value={comp.submission_deadline || ""}
                onChange={updateDeadline}
                placeholder="Set deadline"
                className="w-52"
              />
            ) : (
              <span className="text-xs font-mono text-text-primary">
                {comp.submission_deadline
                  ? new Date(comp.submission_deadline).toLocaleString()
                  : "Not set"}
              </span>
            )}
          </div>

          <div className="flex items-center gap-2">
            <span className="text-[11px] font-mono text-text-muted">Stage:</span>
            {canEditComp ? (
              <select
                value={comp.status}
                onChange={(e) => updateStatus(e.target.value)}
                className="h-8 rounded-[6px] bg-surface-secondary border border-border-primary px-2.5 text-xs font-mono capitalize text-text-primary"
              >
                {LIFECYCLE_STAGES.map((st) => (
                  <option key={st} value={st}>
                    {st.replace(/_/g, " ")}
                  </option>
                ))}
              </select>
            ) : (
              <span className="px-2 py-1 rounded border border-border-subtle bg-surface-secondary text-xs font-mono capitalize text-text-primary">
                {comp.status.replace(/_/g, " ")}
              </span>
            )}
          </div>

          <button
            type="button"
            onClick={() => setShareOpen(true)}
            className="h-8 px-2.5 rounded-[6px] border border-border-primary bg-surface-secondary text-text-secondary hover:text-text-primary inline-flex items-center gap-1.5 font-mono text-[11px] transition-colors"
          >
            <Share2 className="w-3.5 h-3.5" />
            <span>Share</span>
          </button>

          {canEditComp && (
            <>
              <button
                type="button"
                onClick={() => setJsonOpen(true)}
                title="Populate or overwrite from JSON"
                className="h-8 px-2.5 rounded-[6px] border border-border-primary bg-surface-secondary text-text-secondary hover:text-text-primary inline-flex items-center gap-1.5 font-mono text-[11px] transition-colors"
              >
                <Braces className="w-3.5 h-3.5" />
                <span>JSON</span>
              </button>
              <div className="inline-flex items-center rounded-[6px] border border-border-primary bg-surface-secondary p-0.5 font-mono text-[11px]">
              <button
                type="button"
                onClick={() => setViewMode("view")}
                className={`px-2 py-1 rounded-[4px] inline-flex items-center gap-1 transition-colors ${
                  viewMode === "view"
                    ? "bg-surface-primary text-text-primary"
                    : "text-text-muted hover:text-text-primary"
                }`}
              >
                <Eye className="w-3 h-3" />
                <span>View</span>
              </button>
              <button
                type="button"
                onClick={() => setViewMode("edit")}
                className={`px-2 py-1 rounded-[4px] inline-flex items-center gap-1 transition-colors ${
                  viewMode === "edit"
                    ? "bg-surface-primary text-text-primary"
                    : "text-text-muted hover:text-text-primary"
                }`}
              >
                <Pencil className="w-3 h-3" />
                <span>Edit</span>
              </button>
            </div>
            </>
          )}

          {canDeleteComp && (
            <>
              <button
                type="button"
                onClick={() => {
                  setDeleteError(null);
                  setConfirmDelete(true);
                }}
                title="Delete hackathon"
                className="h-8 px-2.5 rounded-[6px] border border-border-primary bg-surface-secondary text-text-muted hover:text-semantic-danger hover:border-semantic-danger/40 inline-flex items-center gap-1.5 font-mono text-[11px] transition-colors"
              >
                <Trash2 className="w-3.5 h-3.5" />
                <span>Delete</span>
              </button>
              <ConfirmDeleteModal
                open={confirmDelete}
                entityType="hackathon"
                targetName={comp.name}
                description={`This will permanently delete the hackathon "${comp.name}" along with its tracks, rounds, and submission snapshots.`}
                loading={deletingComp}
                error={deleteError}
                onClose={() => setConfirmDelete(false)}
                onConfirm={handleDeleteComp}
              />
            </>
          )}
        </div>
      </div>

      {/* Hackathon Brief (View Mode vs Edit Mode) */}
      <div className="p-6 rounded-[12px] border border-border-primary bg-surface-primary shadow-specular-top space-y-4">
        {viewMode === "edit" && canEditComp ? (
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <div className="text-[11px] font-mono uppercase tracking-wider text-text-muted">
                Edit Hackathon Brief
              </div>
              <Button size="sm" onClick={handleSaveBrief} disabled={savingBrief} className="gap-1.5">
                <Save className="w-3.5 h-3.5" />
                <span>{savingBrief ? "Saving..." : "Save Brief"}</span>
              </Button>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <label className="text-[11px] text-text-muted block mb-1">Organizer</label>
                <Input value={editOrganizer} onChange={(e) => setEditOrganizer(e.target.value)} placeholder="ETHGlobal / MLH" />
              </div>
              <div>
                <label className="text-[11px] text-text-muted block mb-1">Prize Pool</label>
                <Input value={editPrizePool} onChange={(e) => setEditPrizePool(e.target.value)} placeholder="$50,000" />
              </div>
              <div>
                <label className="text-[11px] text-text-muted block mb-1">Location</label>
                <Input value={editLocation} onChange={(e) => setEditLocation(e.target.value)} placeholder="San Francisco / Online" />
              </div>
              <div>
                <label className="text-[11px] text-text-muted block mb-1">Official Website</label>
                <Input value={editWebsite} onChange={(e) => setEditWebsite(e.target.value)} placeholder="https://hackathon.dev" />
              </div>
              <div>
                <label className="text-[11px] text-text-muted block mb-1">Registration URL</label>
                <Input value={editRegUrl} onChange={(e) => setEditRegUrl(e.target.value)} placeholder="https://hackathon.dev/register" />
              </div>
              <div>
                <label className="text-[11px] text-text-muted block mb-1">Submission Portal URL</label>
                <Input value={editSubUrl} onChange={(e) => setEditSubUrl(e.target.value)} placeholder="https://devpost.com/..." />
              </div>
              <div>
                <label className="text-[11px] text-text-muted block mb-1">Submission Deadline</label>
                <DateTimePicker
                  value={editDeadline}
                  onChange={setEditDeadline}
                  placeholder="Set submission deadline"
                />
              </div>
              <div>
                <label className="text-[11px] text-text-muted block mb-1">Format</label>
                <select
                  value={editFormat}
                  onChange={(e) => setEditFormat(e.target.value)}
                  className="w-full h-8 rounded-[6px] bg-surface-secondary border border-border-primary px-2.5 text-xs capitalize text-text-primary"
                >
                  <option value="online">Online</option>
                  <option value="offline">Offline</option>
                  <option value="hybrid">Hybrid</option>
                </select>
              </div>
            </div>

            {/* Important Links (unlimited labeled links) */}
            <div className="p-3 rounded-[8px] border border-border-subtle bg-surface-secondary/20 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-medium text-text-secondary">
                  Important Links
                </span>
                <button
                  type="button"
                  onClick={() =>
                    setEditImportantLinks([...editImportantLinks, { label: "", url: "" }])
                  }
                  className="inline-flex items-center gap-1 text-[11px] font-mono text-text-muted hover:text-text-primary transition-colors"
                >
                  <Plus className="w-3 h-3" />
                  <span>Add Link</span>
                </button>
              </div>
              {editImportantLinks.length === 0 ? (
                <p className="text-[11px] text-text-muted py-1">
                  No important links added yet (e.g. Discord, Starter Kit, Rules PDF, Devpost).
                </p>
              ) : (
                <div className="space-y-1.5">
                  {editImportantLinks.map((item, idx) => (
                    <div key={idx} className="flex items-center gap-1.5">
                      <Input
                        value={item.label}
                        onChange={(e) => {
                          const next = [...editImportantLinks];
                          next[idx] = { ...next[idx], label: e.target.value };
                          setEditImportantLinks(next);
                        }}
                        placeholder="Label (e.g. Discord)"
                        className="w-32 sm:w-44 shrink-0"
                      />
                      <Input
                        value={item.url}
                        onChange={(e) => {
                          const next = [...editImportantLinks];
                          next[idx] = { ...next[idx], url: e.target.value };
                          setEditImportantLinks(next);
                        }}
                        placeholder="https://..."
                        className="flex-1 min-w-0"
                      />
                      <button
                        type="button"
                        onClick={() =>
                          setEditImportantLinks(
                            editImportantLinks.filter((_, i) => i !== idx)
                          )
                        }
                        title="Remove link"
                        className="p-1.5 rounded-[6px] text-text-muted hover:text-semantic-danger transition-colors shrink-0"
                      >
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
            <div>
              <label className="text-[11px] font-mono uppercase tracking-wider text-text-muted block mb-1.5">
                Overview (Markdown)
              </label>
              <MarkdownEditor value={editShortDesc} onChange={setEditShortDesc} minHeight={100} placeholder="Describe the hackathon theme, goals, and key notes..." />
            </div>
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <div>
                <label className="text-[11px] font-mono uppercase tracking-wider text-text-muted block mb-1.5">
                  Rules Summary (Markdown)
                </label>
                <MarkdownEditor value={editRules} onChange={setEditRules} minHeight={100} placeholder="Eligibility, open-source rules, team constraints..." />
              </div>
              <div>
                <label className="text-[11px] font-mono uppercase tracking-wider text-text-muted block mb-1.5">
                  Judging Criteria (Markdown)
                </label>
                <MarkdownEditor value={editJudging} onChange={setEditJudging} minHeight={100} placeholder="Technical execution, design, impact..." />
              </div>
            </div>
          </div>
        ) : (
          <HackathonBriefView comp={comp} />
        )}
      </div>

      {activeWorkspace && (
        <ShareBriefModal
          open={shareOpen}
          resourceType="competition"
          resourceId={comp.id}
          workspaceId={activeWorkspace.id}
          resourceTitle={comp.name}
          canEdit={canEditComp}
          onClose={() => setShareOpen(false)}
        />
      )}

      <JsonPopulateModal<CompetitionJsonPayload>
        open={jsonOpen}
        entityType="competition"
        mode="populate"
        onClose={() => setJsonOpen(false)}
        onApply={(data) => {
          if (data.organizer !== undefined) setEditOrganizer(data.organizer || "");
          if (data.prize_pool !== undefined) setEditPrizePool(data.prize_pool || "");
          if (data.location !== undefined) setEditLocation(data.location || "");
          if (data.official_website !== undefined) setEditWebsite(data.official_website || "");
          if (data.registration_url !== undefined) setEditRegUrl(data.registration_url || "");
          if (data.submission_url !== undefined) setEditSubUrl(data.submission_url || "");
          if (data.short_description !== undefined) setEditShortDesc(data.short_description || "");
          if (data.rules_summary !== undefined) setEditRules(data.rules_summary || "");
          if (data.judging_criteria !== undefined) setEditJudging(data.judging_criteria || "");
          if (data.submission_deadline !== undefined) setEditDeadline(data.submission_deadline || "");
          if (data.registration_deadline !== undefined) setEditRegDeadline(data.registration_deadline || "");
          if (data.competition_start_at !== undefined) setEditStartAt(data.competition_start_at || "");
          if (data.competition_end_at !== undefined) setEditEndAt(data.competition_end_at || "");
          if (data.status) setEditStatus(data.status);
          if (data.format) setEditFormat(data.format);
          if (data.team_size_min !== undefined) setEditTeamMin(data.team_size_min);
          if (data.team_size_max !== undefined) setEditTeamMax(data.team_size_max);
          if (Array.isArray(data.tracks)) setPendingTracks(data.tracks.filter((t) => t?.name?.trim()));
          if (Array.isArray(data.rounds)) setPendingRounds(data.rounds.filter((r) => r?.name?.trim()));
          if (Array.isArray(data.important_links)) {
            setEditImportantLinks(
              data.important_links.map((l) => ({ label: l.label || "", url: l.url || "" }))
            );
          }
          setViewMode("edit");
          setJsonOpen(false);
        }}
      />

      {/* Linked Projects & Permission Inheritance */}
      <div className="p-5 rounded-[12px] border border-border-primary bg-surface-primary shadow-specular-top space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-medium text-text-primary flex items-center gap-2">
              <FolderGit2 className="w-4 h-4 text-text-secondary" />
              <span>Linked Projects & Permission Inheritance</span>
            </h2>
            <p className="text-[11px] text-text-muted mt-0.5">
              Competition members automatically inherit access to linked projects (revoked cleanly on unlink).
            </p>
          </div>

          {viewMode === "edit" && canEditComp && unlinkedProjects.length > 0 && (
            <div className="flex items-center gap-2">
              <select
                value={selectedProjectId}
                onChange={(e) => setSelectedProjectId(e.target.value)}
                className="h-8 rounded-[6px] bg-surface-secondary border border-border-primary px-2.5 text-xs text-text-primary"
              >
                <option value="">Select project to link...</option>
                {unlinkedProjects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
              <Button size="sm" variant="secondary" onClick={handleLinkProject} disabled={!selectedProjectId}>
                Link
              </Button>
            </div>
          )}
        </div>

        {comp.linked_projects.length === 0 ? (
          <div className="text-xs text-text-muted font-mono py-3 border border-dashed border-border-subtle rounded-[6px] text-center">
            No projects linked yet.
          </div>
        ) : (
          <div className="space-y-2">
            {comp.linked_projects.map((lp) => (
              <div
                key={lp.link_id}
                className="p-3 rounded-[6px] border border-border-subtle bg-surface-secondary/40 flex items-center justify-between text-xs"
              >
                <Link href={`/dashboard/projects/${lp.project_id}`} className="font-medium text-text-primary hover:underline">
                  {lp.project_name}
                </Link>
                <div className="flex items-center gap-3">
                  <span className="font-mono text-[10px] text-semantic-success">
                    {lp.inherit_permissions ? "Inheriting access" : "Isolated"}
                  </span>
                  {viewMode === "edit" && canEditComp && (
                    <button
                      type="button"
                      onClick={() => handleUnlink(lp.project_id)}
                      className="p-1 text-text-muted hover:text-semantic-danger transition-colors"
                      title="Unlink project"
                    >
                      <Unlink className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Tracks & Rounds Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {/* Tracks */}
        <div className="p-5 rounded-[12px] border border-border-primary bg-surface-primary shadow-specular-top space-y-3">
          <h2 className="text-sm font-medium text-text-primary flex items-center gap-2">
            <Layers className="w-4 h-4 text-text-secondary" />
            <span>Tracks</span>
          </h2>
          {viewMode === "edit" && canEditComp && (
            <form onSubmit={handleAddTrack} className="flex gap-2">
              <Input
                value={trackName}
                onChange={(e) => setTrackName(e.target.value)}
                placeholder="Add track (e.g. AI / Earth Action)"
                className="flex-1"
              />
              <Button type="submit" size="sm" variant="secondary">
                <Plus className="w-3.5 h-3.5" />
              </Button>
            </form>
          )}
          <div className="space-y-1.5">
            {comp.tracks.map((tr) => (
              <div key={tr.id} className="px-3 py-2 rounded-[6px] border border-border-subtle bg-surface-secondary/30 text-xs text-text-primary">
                {tr.name}
              </div>
            ))}
          </div>
        </div>

        {/* Rounds */}
        <div className="p-5 rounded-[12px] border border-border-primary bg-surface-primary shadow-specular-top space-y-3">
          <h2 className="text-sm font-medium text-text-primary flex items-center gap-2">
            <Flag className="w-4 h-4 text-text-secondary" />
            <span>Competition Rounds</span>
          </h2>
          {viewMode === "edit" && canEditComp && (
            <form onSubmit={handleAddRound} className="space-y-2">
              <div className="flex gap-2">
                <Input
                  value={roundName}
                  onChange={(e) => setRoundName(e.target.value)}
                  placeholder="Add round (e.g. Idea Submission)"
                  className="flex-1"
                />
                <Button type="submit" size="sm" variant="secondary">
                  <Plus className="w-3.5 h-3.5" />
                </Button>
              </div>
              <DateTimePicker
                value={roundDeadline}
                onChange={setRoundDeadline}
                placeholder="Round deadline (optional)"
              />
            </form>
          )}
          <div className="space-y-2">
            {comp.rounds.map((rnd) => {
              const urgency = rnd.deadline ? getDeadlineUrgency(rnd.deadline, comp.status) : null;
              return (
                <div
                  key={rnd.id}
                  className="px-3 py-2 rounded-[6px] border border-border-subtle bg-surface-secondary/30 text-xs space-y-1.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-text-primary font-medium">
                      {rnd.round_order}. {rnd.name}
                    </span>
                    <div className="flex items-center gap-2">
                      {urgency && (
                        <span
                          style={urgency.pillStyle}
                          className={`text-[10px] font-mono px-1.5 py-0.5 rounded-full ${urgency.pillClassName}`}
                        >
                          {urgency.label}
                        </span>
                      )}
                      <span className="font-mono text-[10px] uppercase text-text-muted">
                        {rnd.status}
                      </span>
                    </div>
                  </div>
                  {canEditComp ? (
                    <DateTimePicker
                      value={rnd.deadline || ""}
                      onChange={(iso) => updateRoundDeadline(rnd.id, iso)}
                      placeholder="Set round deadline"
                    />
                  ) : (
                    rnd.deadline && (
                      <div className="text-[11px] font-mono text-text-muted">
                        Deadline: {new Date(rnd.deadline).toLocaleString()}
                      </div>
                    )
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Frozen Submission Snapshots */}
      <div className="p-5 rounded-[12px] border border-border-primary bg-surface-primary shadow-specular-top space-y-4">
        <div>
          <h2 className="text-sm font-medium text-text-primary flex items-center gap-2">
            <Lock className="w-4 h-4 text-text-secondary" />
            <span>Frozen Submission Snapshots</span>
          </h2>
          <p className="text-[11px] text-text-muted mt-0.5">
            Capture an immutable SHA-256 snapshot of your submitted deliverables. Later project updates never mutate frozen records.
          </p>
        </div>

        {viewMode === "edit" && canEditComp && (
          <form onSubmit={handleFreezeSubmission} className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-2">
            <Input
              required
              value={subTitle}
              onChange={(e) => setSubTitle(e.target.value)}
              placeholder="Submission title (e.g. Final MVP v1.0)"
            />
            <Input
              value={repoUrl}
              onChange={(e) => setRepoUrl(e.target.value)}
              placeholder="GitHub repo URL"
            />
            <Input
              value={liveUrl}
              onChange={(e) => setLiveUrl(e.target.value)}
              placeholder="Live deployment URL"
            />
            <Input
              value={videoUrl}
              onChange={(e) => setVideoUrl(e.target.value)}
              placeholder="Demo video URL"
            />
            <Input
              value={pitchUrl}
              onChange={(e) => setPitchUrl(e.target.value)}
              placeholder="Pitch deck URL"
            />
            <Button type="submit" variant="primary" className="w-full sm:w-auto">
              Freeze Submission Snapshot
            </Button>
          </form>
        )}

        {comp.submissions.length > 0 && (
          <div className="space-y-2 pt-3 border-t border-border-subtle">
            {comp.submissions.map((sub) => (
              <div
                key={sub.id}
                className="p-3.5 rounded-[8px] border border-border-subtle bg-surface-secondary/40 text-xs space-y-1.5"
              >
                <div className="flex items-center justify-between">
                  <span className="font-medium text-text-primary flex items-center gap-1.5">
                    <Lock className="w-3.5 h-3.5 text-semantic-success" />
                    {sub.title}
                  </span>
                  <span className="font-mono text-[10px] text-text-muted tabular-nums">
                    SHA256: {sub.content_hash.slice(0, 12)}...
                  </span>
                </div>
                <div className="flex flex-wrap gap-3 font-mono text-[11px] text-text-secondary">
                  {sub.repo_url && <span>Repo: {sub.repo_url}</span>}
                  {sub.live_url && <span>Live: {sub.live_url}</span>}
                  {sub.demo_video_url && <span>Video: {sub.demo_video_url}</span>}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Team & Competition Access Control (only in Edit mode) */}
      {viewMode === "edit" && canManageCompMembers && (
        <div className="p-5 rounded-[12px] border border-border-primary bg-surface-primary shadow-specular-top space-y-4">
          <div>
            <h2 className="text-sm font-medium text-text-primary flex items-center gap-2">
              <Users className="w-4 h-4 text-text-secondary" />
              <span>Team &amp; Hackathon Access Control</span>
            </h2>
            <p className="text-[11px] text-text-muted mt-0.5">
              Granting a workspace member access here also propagates inherited access to linked projects.
            </p>
          </div>

          <form onSubmit={handleGrantMember} className="flex flex-col sm:flex-row gap-2">
            <select
              value={grantUserId}
              onChange={(e) => setGrantUserId(e.target.value)}
              className="flex-1 h-8 rounded-[6px] bg-surface-secondary border border-border-primary px-2.5 text-xs text-text-primary"
            >
              <option value="">Select workspace member...</option>
              {wsMembers
                .filter((m) => !["owner", "co_owner", "admin"].includes(m.role))
                .map((m) => (
                  <option key={m.user_id} value={m.user_id}>
                    {m.display_name || m.email || m.user_id}
                  </option>
                ))}
            </select>
            <select
              value={grantRole}
              onChange={(e) => setGrantRole(e.target.value)}
              className="h-8 rounded-[6px] bg-surface-secondary border border-border-primary px-2.5 text-xs text-text-primary"
            >
              <option value="viewer">Viewer (Read-only)</option>
              <option value="contributor">Contributor</option>
              <option value="editor">Editor (Edit &amp; Save)</option>
              <option value="maintainer">Maintainer</option>
            </select>
            <Button type="submit" size="sm" variant="secondary" disabled={!grantUserId}>
              Grant Access
            </Button>
          </form>

          {compMembers.length > 0 && (
            <div className="space-y-1.5 pt-2 border-t border-border-subtle">
              {compMembers.map((cm) => (
                <div
                  key={cm.grant_id}
                  className="px-3 py-2 rounded-[6px] border border-border-subtle bg-surface-secondary/30 flex items-center justify-between text-xs"
                >
                  <div className="flex items-center gap-2">
                    <Shield className="w-3.5 h-3.5 text-text-muted" />
                    <span className="text-text-primary font-medium">{cm.display_name}</span>
                  </div>
                  <div className="flex items-center gap-3">
                    <span className="font-mono text-[11px] capitalize text-text-secondary">{cm.role}</span>
                    <button
                      type="button"
                      onClick={() => handleRevokeMember(cm.user_id)}
                      className="text-[11px] text-text-muted hover:text-semantic-danger"
                    >
                      Revoke
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {activeWorkspace && (
        <StickyNotesBoard
          workspaceId={activeWorkspace.id}
          resourceType="competition"
          resourceId={comp.id}
          readOnly={viewMode === "view"}
        />
      )}
    </div>
  );
}
