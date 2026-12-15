"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useTabSegment } from "@/components/dashboard/tab-route-view";
import {
  ArrowLeft,
  Check,
  Eye,
  FolderKanban,
  Pencil,
  Save,
  Share2,
  Shield,
  Trash2,
  Trophy,
  Users,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { WaveformLoader } from "@/components/ui/waveform-loader";
import { ConfirmDeleteModal } from "@/components/ui/confirm-delete-modal";
import { ShareBriefModal } from "@/components/share/share-brief-modal";
import { DocPage, GoogleDocsEditor } from "@/components/research/google-docs-editor";
import { useWorkspace } from "@/components/providers/workspace-provider";
import { ApiClient } from "@/lib/api";

interface ResearchDetail {
  id: string;
  workspace_id: string;
  project_id?: string | null;
  competition_id?: string | null;
  project_name?: string | null;
  competition_name?: string | null;
  title: string;
  summary?: string | null;
  pages: DocPage[];
  my_role?: string;
}

interface SimpleOption {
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

export default function ResearchDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const researchId = useTabSegment(2, params.id);
  const { activeWorkspace } = useWorkspace();

  const [research, setResearch] = useState<ResearchDetail | null>(null);
  const [projects, setProjects] = useState<SimpleOption[]>([]);
  const [competitions, setCompetitions] = useState<SimpleOption[]>([]);
  const [members, setMembers] = useState<ResourceMember[]>([]);
  const [wsMembers, setWsMembers] = useState<WorkspaceMember[]>([]);
  const [loading, setLoading] = useState(true);

  const [viewMode, setViewMode] = useState<"view" | "edit">("view");
  const [title, setTitle] = useState("");
  const [summary, setSummary] = useState("");
  const [projectId, setProjectId] = useState("");
  const [competitionId, setCompetitionId] = useState("");
  const [pages, setPages] = useState<DocPage[]>([{ id: "page-1", title: "Page 1", html: "<p></p>" }]);

  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [shareOpen, setShareOpen] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const [grantUserId, setGrantUserId] = useState("");
  const [grantRole, setGrantRole] = useState("viewer");
  const [granting, setGranting] = useState(false);

  const loadAll = useCallback(async () => {
    if (!activeWorkspace || !researchId) return;
    const resEp = `/researches/${researchId}?workspace_id=${activeWorkspace.id}`;
    const projEp = `/projects?workspace_id=${activeWorkspace.id}`;
    const compEp = `/competitions?workspace_id=${activeWorkspace.id}`;
    const rmEp = `/researches/${researchId}/members?workspace_id=${activeWorkspace.id}`;
    const wmEp = `/workspaces/${activeWorkspace.id}/members`;

    const cachedRes = ApiClient.getCached<ResearchDetail>(resEp);
    if (cachedRes) {
      setResearch(cachedRes);
      setTitle(cachedRes.title);
      setSummary(cachedRes.summary || "");
      setProjectId(cachedRes.project_id || "");
      setCompetitionId(cachedRes.competition_id || "");
      setPages(
        cachedRes.pages && cachedRes.pages.length > 0
          ? cachedRes.pages
          : [{ id: "page-1", title: "Page 1", html: "<p></p>" }]
      );
      const cachedProj = ApiClient.getCached<SimpleOption[]>(projEp);
      const cachedComp = ApiClient.getCached<SimpleOption[]>(compEp);
      const cachedRm = ApiClient.getCached<ResourceMember[]>(rmEp);
      const cachedWm = ApiClient.getCached<WorkspaceMember[]>(wmEp);
      if (cachedProj) setProjects(cachedProj);
      if (cachedComp) setCompetitions(cachedComp);
      if (cachedRm) setMembers(cachedRm);
      if (cachedWm) setWsMembers(cachedWm);
      setLoading(false);
    } else {
      setLoading(true);
    }
    try {
      const [resRes, projRes, compRes, rmRes, wmRes] = await Promise.all([
        ApiClient.request<ResearchDetail>(resEp),
        ApiClient.request<SimpleOption[]>(projEp),
        ApiClient.request<SimpleOption[]>(compEp),
        ApiClient.request<ResourceMember[]>(rmEp),
        ApiClient.request<WorkspaceMember[]>(wmEp),
      ]);
      if (resRes.success && resRes.data) {
        const r = resRes.data;
        setResearch(r);
        setTitle(r.title);
        setSummary(r.summary || "");
        setProjectId(r.project_id || "");
        setCompetitionId(r.competition_id || "");
        setPages(
          r.pages && r.pages.length > 0
            ? r.pages
            : [{ id: "page-1", title: "Page 1", html: "<p></p>" }]
        );
      }
      if (projRes.success && projRes.data) setProjects(projRes.data);
      if (compRes.success && compRes.data) setCompetitions(compRes.data);
      if (rmRes.success && rmRes.data) setMembers(rmRes.data);
      if (wmRes.success && wmRes.data) setWsMembers(wmRes.data);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, researchId]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const role = research?.my_role || "viewer";
  const canEdit = ["owner", "co_owner", "admin", "maintainer", "editor", "contributor"].includes(role);
  const canManageMembers = ["owner", "co_owner", "admin", "maintainer"].includes(role);
  const canDelete = ["owner", "co_owner", "admin", "maintainer"].includes(role);

  const handleSave = async () => {
    if (!activeWorkspace || !research || !canEdit) return;
    setSaving(true);
    setSaved(false);
    try {
      const res = await ApiClient.request<ResearchDetail>(
        `/researches/${research.id}?workspace_id=${activeWorkspace.id}`,
        {
          method: "PATCH",
          body: JSON.stringify({
            title: title.trim() || research.title,
            summary: summary.trim() || null,
            project_id: projectId || null,
            competition_id: competitionId || null,
            clear_project: !projectId,
            clear_competition: !competitionId,
            pages,
          }),
        }
      );
      if (res.success && res.data) {
        setResearch(res.data);
        setSaved(true);
        setTimeout(() => setSaved(false), 2500);
      }
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async () => {
    if (!activeWorkspace || !research || !canDelete) return;
    setDeleting(true);
    setDeleteError(null);
    try {
      const res = await ApiClient.request(
        `/researches/${research.id}?workspace_id=${activeWorkspace.id}`,
        { method: "DELETE" }
      );
      if (!res.success) {
        setDeleteError(res.error?.message || "Failed to delete research paper.");
        return;
      }
      setConfirmDelete(false);
      router.push("/dashboard/researches");
    } finally {
      setDeleting(false);
    }
  };

  const handleGrant = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !grantUserId) return;
    setGranting(true);
    try {
      await ApiClient.request(`/researches/${researchId}/members?workspace_id=${activeWorkspace.id}`, {
        method: "POST",
        body: JSON.stringify({ user_id: grantUserId, role: grantRole }),
      });
      setGrantUserId("");
      await loadAll();
    } finally {
      setGranting(false);
    }
  };

  const handleRevoke = async (userId: string) => {
    if (!activeWorkspace) return;
    await ApiClient.request(`/researches/${researchId}/members/${userId}?workspace_id=${activeWorkspace.id}`, {
      method: "DELETE",
    });
    await loadAll();
  };

  if (loading) {
    return (
      <div className="py-16 flex justify-center">
        <WaveformLoader label="Loading research paper..." />
      </div>
    );
  }

  if (!research) {
    return (
      <div className="text-xs text-text-secondary py-8">
        Research paper not found or you do not have access.{" "}
        <Link href="/dashboard/researches" className="underline text-text-primary">
          Back to researches
        </Link>
      </div>
    );
  }

  const eligibleMembers = wsMembers.filter((m) => !["owner", "co_owner", "admin"].includes(m.role));

  return (
    <div className="space-y-6">
      <Link
        href="/dashboard/researches"
        className="inline-flex items-center gap-1.5 text-xs text-text-muted hover:text-text-primary transition-colors"
      >
        <ArrowLeft className="w-3.5 h-3.5" />
        <span>Researches</span>
      </Link>

      {/* Document Header */}
      <div className="p-5 sm:p-6 rounded-[12px] border border-border-primary bg-surface-primary shadow-specular-top space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-4">
          <div className="min-w-0 flex-1 space-y-2">
            {viewMode === "edit" && canEdit ? (
              <div className="space-y-2">
                <Input
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  className="text-base font-medium"
                  placeholder="Research document title"
                />
                <Input
                  value={summary}
                  onChange={(e) => setSummary(e.target.value)}
                  placeholder="Abstract or short summary (optional)"
                />
              </div>
            ) : (
              <div>
                <h1 className="text-xl font-medium tracking-tight text-text-primary break-words">
                  {research.title}
                </h1>
                {research.summary && (
                  <p className="text-xs text-text-secondary mt-1 leading-relaxed">{research.summary}</p>
                )}
              </div>
            )}

            {/* Linked Project / Hackathon */}
            {viewMode === "edit" && canEdit ? (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-1">
                <div>
                  <label className="text-[10px] font-mono uppercase tracking-wider text-text-muted block mb-1">
                    Linked Project (Optional)
                  </label>
                  <select
                    value={projectId}
                    onChange={(e) => setProjectId(e.target.value)}
                    className="w-full h-8 rounded-[6px] bg-surface-secondary border border-border-primary px-2.5 text-xs text-text-primary"
                  >
                    <option value="">None</option>
                    {projects.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="text-[10px] font-mono uppercase tracking-wider text-text-muted block mb-1">
                    Linked Hackathon (Optional)
                  </label>
                  <select
                    value={competitionId}
                    onChange={(e) => setCompetitionId(e.target.value)}
                    className="w-full h-8 rounded-[6px] bg-surface-secondary border border-border-primary px-2.5 text-xs text-text-primary"
                  >
                    <option value="">None</option>
                    {competitions.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
            ) : (
              <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono">
                <span className="text-text-muted">
                  Role: <span className="text-text-primary capitalize">{role}</span>
                </span>
                {research.project_id && research.project_name && (
                  <Link
                    href={`/dashboard/projects/${research.project_id}`}
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-border-subtle bg-surface-secondary hover:bg-surface-hover text-text-primary"
                  >
                    <FolderKanban className="w-3 h-3 text-text-muted" />
                    <span>{research.project_name}</span>
                  </Link>
                )}
                {research.competition_id && research.competition_name && (
                  <Link
                    href={`/dashboard/competitions/${research.competition_id}`}
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-border-subtle bg-surface-secondary hover:bg-surface-hover text-text-primary"
                  >
                    <Trophy className="w-3 h-3 text-text-muted" />
                    <span>{research.competition_name}</span>
                  </Link>
                )}
              </div>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2 font-mono text-[11px] shrink-0">
            <button
              type="button"
              onClick={() => setShareOpen(true)}
              className="h-8 px-2.5 rounded-[6px] border border-border-primary bg-surface-secondary text-text-secondary hover:text-text-primary inline-flex items-center gap-1.5 transition-colors"
            >
              <Share2 className="w-3.5 h-3.5" />
              <span>Share</span>
            </button>

            {canEdit && (
              <>
                <div className="inline-flex items-center rounded-[6px] border border-border-primary bg-surface-secondary p-0.5">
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

                {viewMode === "edit" && (
                  <Button
                    type="button"
                    size="sm"
                    disabled={saving}
                    onClick={handleSave}
                    className={
                      saved
                        ? "bg-semantic-success text-white hover:bg-semantic-success/90 border-0 gap-1.5"
                        : "gap-1.5"
                    }
                  >
                    {saved ? (
                      <>
                        <Check className="w-3.5 h-3.5" />
                        <span>Saved</span>
                      </>
                    ) : (
                      <>
                        <Save className="w-3.5 h-3.5" />
                        <span>{saving ? "Saving..." : "Save Doc"}</span>
                      </>
                    )}
                  </Button>
                )}
              </>
            )}

            {canDelete && (
              <>
                <button
                  type="button"
                  onClick={() => {
                    setDeleteError(null);
                    setConfirmDelete(true);
                  }}
                  title="Delete research paper"
                  className="h-8 px-2.5 rounded-[6px] border border-border-primary bg-surface-secondary text-text-muted hover:text-semantic-danger hover:border-semantic-danger/40 inline-flex items-center gap-1.5 transition-colors"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                  <span>Delete</span>
                </button>
                <ConfirmDeleteModal
                  open={confirmDelete}
                  entityType="research"
                  targetName={research.title}
                  description={`This will permanently delete the research paper "${research.title}" and all its pages.`}
                  loading={deleting}
                  error={deleteError}
                  onClose={() => setConfirmDelete(false)}
                  onConfirm={handleDelete}
                />
              </>
            )}
          </div>
        </div>
      </div>

      {/* Google Docs Multi-Page WYSIWYG Canvas */}
      <GoogleDocsEditor
        pages={pages}
        editable={viewMode === "edit" && canEdit}
        onChange={setPages}
      />

      {/* Team & Access Control (only in Edit mode) */}
      {viewMode === "edit" && canManageMembers && (
        <div className="max-w-[816px] mx-auto p-5 rounded-[12px] border border-border-primary bg-surface-primary shadow-specular-top space-y-4">
          <div>
            <h2 className="text-sm font-medium text-text-primary flex items-center gap-2">
              <Users className="w-4 h-4 text-text-secondary" />
              <span>Team &amp; Research Access Control</span>
            </h2>
            <p className="text-[11px] text-text-muted mt-0.5">
              Owners and co-owners have automatic access. Grant workspace members explicit access to this research paper.
            </p>
          </div>

          <form onSubmit={handleGrant} className="flex flex-col sm:flex-row gap-2">
            <select
              value={grantUserId}
              onChange={(e) => setGrantUserId(e.target.value)}
              className="flex-1 h-8 rounded-[6px] bg-surface-secondary border border-border-primary px-2.5 text-xs text-text-primary"
            >
              <option value="">Select workspace member...</option>
              {eligibleMembers.map((m) => (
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
              <option value="contributor">Contributor (Edit Doc)</option>
              <option value="editor">Editor (Edit &amp; Share)</option>
              <option value="maintainer">Maintainer (Full Control)</option>
            </select>
            <Button type="submit" size="sm" variant="secondary" disabled={!grantUserId || granting}>
              {granting ? "Granting..." : "Grant Access"}
            </Button>
          </form>

          {members.length > 0 && (
            <div className="space-y-1.5 pt-2 border-t border-border-subtle">
              {members.map((rm) => (
                <div
                  key={rm.grant_id}
                  className="px-3 py-2 rounded-[6px] border border-border-subtle bg-surface-secondary/30 flex items-center justify-between text-xs"
                >
                  <div className="flex items-center gap-2">
                    <Shield className="w-3.5 h-3.5 text-text-muted" />
                    <span className="text-text-primary font-medium">{rm.display_name}</span>
                  </div>
                  <div className="flex items-center gap-3">
                    <span className="font-mono text-[11px] capitalize text-text-secondary">{rm.role}</span>
                    <button
                      type="button"
                      onClick={() => handleRevoke(rm.user_id)}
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
        <ShareBriefModal
          open={shareOpen}
          resourceType="research"
          resourceId={research.id}
          workspaceId={activeWorkspace.id}
          resourceTitle={research.title}
          canEdit={canEdit}
          onClose={() => setShareOpen(false)}
        />
      )}
    </div>
  );
}
