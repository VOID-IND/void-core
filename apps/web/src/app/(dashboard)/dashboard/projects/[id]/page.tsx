"use client";

import React, { useEffect, useState, useCallback } from "react";
import { useParams, useRouter } from "next/navigation";
import { useTabSegment } from "@/components/dashboard/tab-route-view";
import Link from "next/link";
import {
  ArrowLeft,
  CheckCircle2,
  Circle,
  ExternalLink,
  FileText,
  FolderGit2,
  Globe,
  Palette,
  Plus,
  Presentation,
  Save,
  Shield,
  Trash2,
  Users,
  Video,
  X,
  Eye,
  Pencil,
  Share2,
  Braces,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ConfirmDeleteModal } from "@/components/ui/confirm-delete-modal";
import { ShareBriefModal } from "@/components/share/share-brief-modal";
import { ProjectBriefView } from "@/components/brief/brief-views";
import { JsonPopulateModal, ProjectJsonPayload } from "@/components/import/json-populate-modal";
import { WaveformLoader } from "@/components/ui/waveform-loader";
import { MarkdownEditor } from "@/components/ui/markdown-editor";
import { HostedModuleArea } from "@/components/extensions/hosted-module-area";
import { StickyNotesBoard } from "@/components/sticky-notes/sticky-notes-board";
import { useWorkspace } from "@/components/providers/workspace-provider";
import { ApiClient } from "@/lib/api";

interface NamedLink {
  label: string;
  url: string;
}

interface TechStackCategory {
  name: string;
  tags: string[];
}

interface ProjectDetail {
  id: string;
  name: string;
  slug: string;
  short_description?: string;
  purpose?: string;
  github_url?: string;
  deployment_url?: string;
  demo_video_url?: string;
  docs_url?: string;
  pitch_deck_url?: string;
  figma_url?: string;
  tech_stack?: string;
  readme_markdown?: string;
  start_date?: string;
  target_date?: string;
  status: string;
  priority: string;
  progress_strategy: string;
  custom_field_values?: Record<string, unknown>;
  my_role?: string;
}

function getLinkList(
  cfv: Record<string, unknown> | undefined,
  key: string,
  fallbackUrl?: string,
  defaultLabel = "Primary"
): NamedLink[] {
  const raw = cfv?.[key];
  if (Array.isArray(raw)) {
    return raw
      .filter((item): item is { label?: unknown; url?: unknown } => Boolean(item && typeof item === "object"))
      .map((item) => ({
        label: typeof item.label === "string" ? item.label : "",
        url: typeof item.url === "string" ? item.url : "",
      }))
      .filter((item) => item.url.trim().length > 0);
  }
  return fallbackUrl ? [{ label: defaultLabel, url: fallbackUrl }] : [];
}

function getTechCategories(
  cfv: Record<string, unknown> | undefined,
  fallbackStack?: string
): TechStackCategory[] {
  const raw = cfv?.tech_stack_categories;
  if (Array.isArray(raw)) {
    return raw
      .filter((item): item is { name?: unknown; tags?: unknown } => Boolean(item && typeof item === "object"))
      .map((item) => ({
        name: typeof item.name === "string" ? item.name : "",
        tags: Array.isArray(item.tags)
          ? item.tags.filter((t): t is string => typeof t === "string" && t.trim().length > 0)
          : [],
      }))
      .filter((cat) => cat.name.trim().length > 0);
  }
  if (fallbackStack && fallbackStack.trim()) {
    const tags = fallbackStack.split(",").map((s) => s.trim()).filter(Boolean);
    if (tags.length > 0) return [{ name: "Stack", tags }];
  }
  return [];
}

interface ProgressData {
  project_id: string;
  strategy: string;
  progress_percent: number;
  total_tasks: number;
  completed_tasks: number;
}

interface TaskItem {
  id: string;
  title: string;
  status: string;
  priority: string;
  assignee_id?: string;
  assignee_name?: string;
}

interface ResourceMember {
  grant_id: string;
  user_id: string;
  display_name: string;
  email?: string;
  is_private_member: boolean;
  role: string;
  is_inherited: boolean;
}

interface WorkspaceMember {
  user_id: string;
  display_name?: string;
  email?: string;
  role: string;
}

export default function ProjectDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const projectId = useTabSegment(2, params.id);
  const { activeWorkspace } = useWorkspace();
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [deletingProject, setDeletingProject] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [viewMode, setViewMode] = useState<"view" | "edit">("view");
  const [shareOpen, setShareOpen] = useState(false);
  const [jsonOpen, setJsonOpen] = useState(false);

  const [project, setProject] = useState<ProjectDetail | null>(null);
  const [progress, setProgress] = useState<ProgressData | null>(null);
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [projectMembers, setProjectMembers] = useState<ResourceMember[]>([]);
  const [wsMembers, setWsMembers] = useState<WorkspaceMember[]>([]);
  const [loading, setLoading] = useState(true);

  // Editable project fields
  const [editDesc, setEditDesc] = useState("");
  const [editPurpose, setEditPurpose] = useState("");
  const [editReadme, setEditReadme] = useState("");
  const [editDemoVideoUrl, setEditDemoVideoUrl] = useState("");
  const [editPitchDeckUrl, setEditPitchDeckUrl] = useState("");
  const [editFigmaUrl, setEditFigmaUrl] = useState("");
  const [editGithubLinks, setEditGithubLinks] = useState<NamedLink[]>([]);
  const [editDeploymentLinks, setEditDeploymentLinks] = useState<NamedLink[]>([]);
  const [editDocsLinks, setEditDocsLinks] = useState<NamedLink[]>([]);
  const [editImportantLinks, setEditImportantLinks] = useState<NamedLink[]>([]);
  const [editTechCategories, setEditTechCategories] = useState<TechStackCategory[]>([]);
  const [newCategoryName, setNewCategoryName] = useState("");
  const [tagDrafts, setTagDrafts] = useState<Record<number, string>>({});
  const [editStartDate, setEditStartDate] = useState("");
  const [editTargetDate, setEditTargetDate] = useState("");
  const [editPriority, setEditPriority] = useState("medium");
  const [editStatus, setEditStatus] = useState("planned");
  const [savingProject, setSavingProject] = useState(false);

  // Task form
  const [newTaskTitle, setNewTaskTitle] = useState("");
  const [newTaskPriority, setNewTaskPriority] = useState("medium");
  const [newTaskAssignee, setNewTaskAssignee] = useState("");
  const [creating, setCreating] = useState(false);

  // Access grant form
  const [grantUserId, setGrantUserId] = useState("");
  const [grantRole, setGrantRole] = useState("viewer");
  const [granting, setGranting] = useState(false);

  const loadAll = useCallback(async () => {
    if (!activeWorkspace || !projectId) return;
    const projEp = `/projects/${projectId}?workspace_id=${activeWorkspace.id}`;
    const progEp = `/projects/${projectId}/progress?workspace_id=${activeWorkspace.id}`;
    const tasksEp = `/tasks?workspace_id=${activeWorkspace.id}&project_id=${projectId}`;
    const pmEp = `/projects/${projectId}/members?workspace_id=${activeWorkspace.id}`;
    const wmEp = `/workspaces/${activeWorkspace.id}/members`;

    const cachedProj = ApiClient.getCached<ProjectDetail>(projEp);
    if (cachedProj) {
      setProject(cachedProj);
      const cachedProg = ApiClient.getCached<ProgressData>(progEp);
      const cachedTasks = ApiClient.getCached<TaskItem[]>(tasksEp);
      const cachedPm = ApiClient.getCached<ResourceMember[]>(pmEp);
      const cachedWm = ApiClient.getCached<WorkspaceMember[]>(wmEp);
      if (cachedProg) setProgress(cachedProg);
      if (cachedTasks) setTasks(cachedTasks);
      if (cachedPm) setProjectMembers(cachedPm);
      if (cachedWm) setWsMembers(cachedWm);
      setLoading(false);
    } else {
      setLoading(true);
    }
    try {
      const [projRes, progRes, tasksRes, pmRes, wmRes] = await Promise.all([
        ApiClient.request<ProjectDetail>(projEp),
        ApiClient.request<ProgressData>(progEp),
        ApiClient.request<TaskItem[]>(tasksEp),
        ApiClient.request<ResourceMember[]>(pmEp),
        ApiClient.request<WorkspaceMember[]>(wmEp),
      ]);
      if (projRes.success && projRes.data) {
        const p = projRes.data;
        setProject(p);
        setEditDesc(p.short_description || "");
        setEditPurpose(p.purpose || "");
        setEditReadme(p.readme_markdown || "");
        setEditDemoVideoUrl(p.demo_video_url || "");
        setEditPitchDeckUrl(p.pitch_deck_url || "");
        setEditFigmaUrl(p.figma_url || "");
        setEditGithubLinks(getLinkList(p.custom_field_values, "github_links", p.github_url, "Main Repo"));
        setEditDeploymentLinks(getLinkList(p.custom_field_values, "deployment_links", p.deployment_url, "Production"));
        setEditDocsLinks(getLinkList(p.custom_field_values, "docs_links", p.docs_url, "Docs"));
        setEditImportantLinks(getLinkList(p.custom_field_values, "important_links", undefined, "Link"));
        setEditTechCategories(getTechCategories(p.custom_field_values, p.tech_stack));
        setTagDrafts({});
        setEditStartDate(p.start_date || "");
        setEditTargetDate(p.target_date || "");
        setEditPriority(p.priority || "medium");
        setEditStatus(p.status);
      }
      if (progRes.success && progRes.data) setProgress(progRes.data);
      if (tasksRes.success && tasksRes.data) setTasks(tasksRes.data);
      if (pmRes.success && pmRes.data) setProjectMembers(pmRes.data);
      if (wmRes.success && wmRes.data) setWsMembers(wmRes.data);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, projectId]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const role = project?.my_role || "viewer";
  const canEdit = ["owner", "co_owner", "admin", "maintainer", "editor", "contributor"].includes(role);
  const canEditProjectMeta = ["owner", "co_owner", "admin", "maintainer", "editor"].includes(role);
  const canManageMembers = ["owner", "co_owner", "admin", "maintainer"].includes(role);
  const canDeleteProject = ["owner", "co_owner", "admin"].includes(role);

  const handleDeleteProject = async () => {
    if (!activeWorkspace || !project || !canDeleteProject) return;
    setDeletingProject(true);
    setDeleteError(null);
    try {
      const res = await ApiClient.request(
        `/projects/${project.id}?workspace_id=${activeWorkspace.id}`,
        { method: "DELETE" }
      );
      if (!res.success) {
        setDeleteError(res.error?.message || "Failed to delete project.");
        return;
      }
      setConfirmDelete(false);
      router.push("/dashboard/projects");
    } finally {
      setDeletingProject(false);
    }
  };

  const handleSaveProjectMeta = async () => {
    if (!activeWorkspace || !project) return;
    setSavingProject(true);
    try {
      const cleanGithubLinks = editGithubLinks
        .map((l) => ({ label: l.label.trim(), url: l.url.trim() }))
        .filter((l) => l.url.length > 0);
      const cleanDeploymentLinks = editDeploymentLinks
        .map((l) => ({ label: l.label.trim(), url: l.url.trim() }))
        .filter((l) => l.url.length > 0);
      const cleanDocsLinks = editDocsLinks
        .map((l) => ({ label: l.label.trim(), url: l.url.trim() }))
        .filter((l) => l.url.length > 0);
      const cleanImportantLinks = editImportantLinks
        .map((l) => ({ label: l.label.trim(), url: l.url.trim() }))
        .filter((l) => l.url.length > 0);
      const cleanTechCategories = editTechCategories
        .map((c) => ({
          name: c.name.trim(),
          tags: c.tags.map((t) => t.trim()).filter(Boolean),
        }))
        .filter((c) => c.name.length > 0);

      const flattenedStack = cleanTechCategories.flatMap((c) => c.tags).join(", ");

      await ApiClient.request(`/projects/${project.id}?workspace_id=${activeWorkspace.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          short_description: editDesc || null,
          purpose: editPurpose || null,
          readme_markdown: editReadme || null,
          github_url: cleanGithubLinks[0]?.url || null,
          deployment_url: cleanDeploymentLinks[0]?.url || null,
          demo_video_url: editDemoVideoUrl || null,
          docs_url: cleanDocsLinks[0]?.url || null,
          pitch_deck_url: editPitchDeckUrl || null,
          figma_url: editFigmaUrl || null,
          tech_stack: flattenedStack || null,
          start_date: editStartDate || null,
          target_date: editTargetDate || null,
          priority: editPriority,
          status: editStatus,
          custom_field_values: {
            ...(project.custom_field_values || {}),
            github_links: cleanGithubLinks,
            deployment_links: cleanDeploymentLinks,
            docs_links: cleanDocsLinks,
            important_links: cleanImportantLinks,
            tech_stack_categories: cleanTechCategories,
          },
        }),
      });
      await loadAll();
      setViewMode("view");
    } finally {
      setSavingProject(false);
    }
  };

  const handleAddTask = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !newTaskTitle.trim() || !canEdit) return;
    setCreating(true);
    try {
      const res = await ApiClient.request<TaskItem>("/tasks", {
        method: "POST",
        body: JSON.stringify({
          workspace_id: activeWorkspace.id,
          project_id: projectId,
          title: newTaskTitle.trim(),
          priority: newTaskPriority,
          assignee_id: newTaskAssignee || undefined,
        }),
      });
      if (res.success && res.data) {
        setNewTaskTitle("");
        setNewTaskAssignee("");
        await loadAll();
      }
    } finally {
      setCreating(false);
    }
  };

  const toggleTask = async (task: TaskItem) => {
    if (!canEdit) return;
    const nextStatus = task.status === "done" ? "todo" : "done";
    await ApiClient.request(`/tasks/${task.id}`, {
      method: "PATCH",
      body: JSON.stringify({ status: nextStatus }),
    });
    await loadAll();
  };

  const deleteTask = async (taskId: string) => {
    if (!canEdit) return;
    await ApiClient.request(`/tasks/${taskId}`, { method: "DELETE" });
    await loadAll();
  };

  const assignTask = async (taskId: string, assigneeId: string) => {
    if (!canEdit) return;
    await ApiClient.request(`/tasks/${taskId}`, {
      method: "PATCH",
      body: JSON.stringify({ assignee_id: assigneeId || null }),
    });
    await loadAll();
  };

  const handleGrantAccess = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !grantUserId) return;
    setGranting(true);
    try {
      await ApiClient.request(`/projects/${projectId}/members?workspace_id=${activeWorkspace.id}`, {
        method: "POST",
        body: JSON.stringify({ user_id: grantUserId, role: grantRole }),
      });
      setGrantUserId("");
      await loadAll();
    } finally {
      setGranting(false);
    }
  };

  const handleRevokeAccess = async (userId: string) => {
    if (!activeWorkspace) return;
    await ApiClient.request(`/projects/${projectId}/members/${userId}?workspace_id=${activeWorkspace.id}`, {
      method: "DELETE",
    });
    await loadAll();
  };

  if (loading) {
    return (
      <div className="py-16 flex justify-center">
        <WaveformLoader label="Loading project..." />
      </div>
    );
  }

  if (!project) {
    return (
      <div className="text-xs text-text-secondary py-8">
        Project not found or you do not have access.{" "}
        <Link href="/dashboard/projects" className="underline text-text-primary">
          Back to projects
        </Link>
      </div>
    );
  }

  const eligibleMembers = wsMembers.filter((m) => !["owner", "co_owner", "admin"].includes(m.role));

  return (
    <div className="space-y-6">
      <Link
        href="/dashboard/projects"
        className="inline-flex items-center gap-1.5 text-xs text-text-muted hover:text-text-primary transition-colors"
      >
        <ArrowLeft className="w-3.5 h-3.5" />
        <span>Projects</span>
      </Link>

      {/* Header & Editable Project Metadata */}
      <div className="p-6 rounded-[12px] border border-border-primary bg-surface-primary shadow-specular-top space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h1 className="text-xl font-medium tracking-tight text-text-primary">{project.name}</h1>
            <p className="text-[11px] font-mono text-text-muted mt-0.5">
              Your access role: <span className="text-text-primary capitalize">{role}</span>
              {role === "viewer" && " (Read-only)"}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
            {canEditProjectMeta ? (
              <select
                value={editStatus}
                onChange={(e) => setEditStatus(e.target.value)}
                className="h-8 rounded-[6px] bg-surface-secondary border border-border-primary px-2.5 text-xs capitalize text-text-primary"
              >
                <option value="planned">planned</option>
                <option value="active">active</option>
                <option value="paused">paused</option>
                <option value="completed">completed</option>
              </select>
            ) : (
              <span className="px-2 py-1 rounded border border-border-subtle bg-surface-secondary capitalize text-text-muted">
                {project.status}
              </span>
            )}
            <button
              type="button"
              onClick={() => setShareOpen(true)}
              className="h-8 px-2.5 rounded-[6px] border border-border-primary bg-surface-secondary text-text-secondary hover:text-text-primary inline-flex items-center gap-1.5 transition-colors"
            >
              <Share2 className="w-3.5 h-3.5" />
              <span>Share</span>
            </button>

            {canEditProjectMeta && (
              <>
                <button
                  type="button"
                  onClick={() => setJsonOpen(true)}
                  title="Populate or overwrite from JSON"
                  className="h-8 px-2.5 rounded-[6px] border border-border-primary bg-surface-secondary text-text-secondary hover:text-text-primary inline-flex items-center gap-1.5 transition-colors"
                >
                  <Braces className="w-3.5 h-3.5" />
                  <span>JSON</span>
                </button>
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
              </>
            )}

            {canDeleteProject && (
              <>
                <button
                  type="button"
                  onClick={() => {
                    setDeleteError(null);
                    setConfirmDelete(true);
                  }}
                  title="Delete project"
                  className="h-8 px-2.5 rounded-[6px] border border-border-primary bg-surface-secondary text-text-muted hover:text-semantic-danger hover:border-semantic-danger/40 inline-flex items-center gap-1.5 transition-colors"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                  <span>Delete</span>
                </button>
                <ConfirmDeleteModal
                  open={confirmDelete}
                  entityType="project"
                  targetName={project.name}
                  description={`This will permanently delete the project "${project.name}" and its tasks, branches, and member grants.`}
                  loading={deletingProject}
                  error={deleteError}
                  onClose={() => setConfirmDelete(false)}
                  onConfirm={handleDeleteProject}
                />
              </>
            )}
          </div>
        </div>

        {/* Description & Documentation (Edit Mode vs Parsed Brief View Mode) */}
        {viewMode === "edit" && canEditProjectMeta ? (
          <div className="space-y-4">
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <div>
                <label className="block text-[11px] font-mono uppercase tracking-wider text-text-muted mb-1.5">
                  Summary &amp; Description (Markdown)
                </label>
                <MarkdownEditor
                  value={editDesc}
                  onChange={setEditDesc}
                  minHeight={104}
                  placeholder="Describe the project scope, architecture, and deliverables..."
                />
              </div>
              <div>
                <label className="block text-[11px] font-mono uppercase tracking-wider text-text-muted mb-1.5">
                  Purpose &amp; Problem Statement (Markdown)
                </label>
                <MarkdownEditor
                  value={editPurpose}
                  onChange={setEditPurpose}
                  minHeight={104}
                  placeholder="Why does this project exist? Key problem & target outcome..."
                />
              </div>
            </div>

            {/* Links & Stack */}
            <div className="pt-3 border-t border-border-subtle space-y-4">
              <div className="text-[11px] font-mono uppercase tracking-wider text-text-muted">
                Links, Media &amp; Categorized Tech Stack
              </div>

              {/* Multi-Link Groups: GitHub, Deployment, Docs, Important Links */}
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
                {[
                  {
                    title: "GitHub Repositories",
                    placeholderLabel: "Label (e.g. Frontend)",
                    placeholderUrl: "https://github.com/org/repo",
                    items: editGithubLinks,
                    setItems: setEditGithubLinks,
                  },
                  {
                    title: "Live Deployments",
                    placeholderLabel: "Label (e.g. Production)",
                    placeholderUrl: "https://app.example.com",
                    items: editDeploymentLinks,
                    setItems: setEditDeploymentLinks,
                  },
                  {
                    title: "Documentation Links",
                    placeholderLabel: "Label (e.g. API Docs)",
                    placeholderUrl: "https://docs.example.com",
                    items: editDocsLinks,
                    setItems: setEditDocsLinks,
                  },
                  {
                    title: "Important Links",
                    placeholderLabel: "Label (e.g. Linear, Notion)",
                    placeholderUrl: "https://...",
                    items: editImportantLinks,
                    setItems: setEditImportantLinks,
                  },
                ].map((group) => (
                  <div
                    key={group.title}
                    className="p-3 rounded-[8px] border border-border-subtle bg-surface-secondary/20 space-y-2"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-[11px] font-medium text-text-secondary">
                        {group.title}
                      </span>
                      <button
                        type="button"
                        onClick={() => group.setItems([...group.items, { label: "", url: "" }])}
                        className="inline-flex items-center gap-1 text-[11px] font-mono text-text-muted hover:text-text-primary transition-colors"
                      >
                        <Plus className="w-3 h-3" />
                        <span>Add</span>
                      </button>
                    </div>
                    {group.items.length === 0 ? (
                      <p className="text-[11px] text-text-muted py-1">No links added yet.</p>
                    ) : (
                      <div className="space-y-1.5">
                        {group.items.map((item, idx) => (
                          <div key={idx} className="flex items-center gap-1.5">
                            <Input
                              value={item.label}
                              onChange={(e) => {
                                const next = [...group.items];
                                next[idx] = { ...next[idx], label: e.target.value };
                                group.setItems(next);
                              }}
                              placeholder={group.placeholderLabel}
                              className="w-28 shrink-0"
                            />
                            <Input
                              value={item.url}
                              onChange={(e) => {
                                const next = [...group.items];
                                next[idx] = { ...next[idx], url: e.target.value };
                                group.setItems(next);
                              }}
                              placeholder={group.placeholderUrl}
                              className="flex-1 min-w-0"
                            />
                            <button
                              type="button"
                              onClick={() => group.setItems(group.items.filter((_, i) => i !== idx))}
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
                ))}
              </div>

              {/* Single Media / Design Links & Dates */}
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
                <div>
                  <label className="text-[11px] text-text-muted block mb-1">Demo Video URL</label>
                  <Input
                    value={editDemoVideoUrl}
                    onChange={(e) => setEditDemoVideoUrl(e.target.value)}
                    placeholder="https://youtu.be/..."
                  />
                </div>
                <div>
                  <label className="text-[11px] text-text-muted block mb-1">Pitch Deck / Slides</label>
                  <Input
                    value={editPitchDeckUrl}
                    onChange={(e) => setEditPitchDeckUrl(e.target.value)}
                    placeholder="https://slides.example.com"
                  />
                </div>
                <div>
                  <label className="text-[11px] text-text-muted block mb-1">Figma / Design</label>
                  <Input
                    value={editFigmaUrl}
                    onChange={(e) => setEditFigmaUrl(e.target.value)}
                    placeholder="https://figma.com/file/..."
                  />
                </div>
                <div>
                  <label className="text-[11px] text-text-muted block mb-1">Start Date</label>
                  <Input
                    type="date"
                    value={editStartDate}
                    onChange={(e) => setEditStartDate(e.target.value)}
                  />
                </div>
                <div>
                  <label className="text-[11px] text-text-muted block mb-1">Target Date</label>
                  <Input
                    type="date"
                    value={editTargetDate}
                    onChange={(e) => setEditTargetDate(e.target.value)}
                  />
                </div>
              </div>

              {/* Category-wise Tech Stack Builder */}
              <div className="p-3.5 rounded-[8px] border border-border-subtle bg-surface-secondary/20 space-y-3">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div>
                    <div className="text-[11px] font-medium text-text-secondary">
                      Tech Stack Categories
                    </div>
                    <div className="text-[11px] text-text-muted">
                      Create categories (e.g. Frontend, Backend, Database) and add tech tags under each.
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <Input
                      value={newCategoryName}
                      onChange={(e) => setNewCategoryName(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") {
                          e.preventDefault();
                          const trimmed = newCategoryName.trim();
                          if (!trimmed) return;
                          setEditTechCategories([...editTechCategories, { name: trimmed, tags: [] }]);
                          setNewCategoryName("");
                        }
                      }}
                      placeholder="New category (e.g. Frontend)"
                      className="w-48"
                    />
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      onClick={() => {
                        const trimmed = newCategoryName.trim();
                        if (!trimmed) return;
                        setEditTechCategories([...editTechCategories, { name: trimmed, tags: [] }]);
                        setNewCategoryName("");
                      }}
                    >
                      <Plus className="w-3.5 h-3.5 mr-1" />
                      Category
                    </Button>
                  </div>
                </div>

                {editTechCategories.length === 0 ? (
                  <p className="text-[11px] text-text-muted">
                    No categories yet. Add a category above to organize your tech stack.
                  </p>
                ) : (
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    {editTechCategories.map((cat, catIdx) => {
                      const addTagsFromDraft = () => {
                        const raw = (tagDrafts[catIdx] || "").trim();
                        if (!raw) return;
                        const incoming = raw
                          .split(",")
                          .map((t) => t.trim())
                          .filter(Boolean);
                        if (incoming.length === 0) return;
                        const existingLower = new Set(cat.tags.map((t) => t.toLowerCase()));
                        const merged = [
                          ...cat.tags,
                          ...incoming.filter((t) => !existingLower.has(t.toLowerCase())),
                        ];
                        const next = [...editTechCategories];
                        next[catIdx] = { ...cat, tags: merged };
                        setEditTechCategories(next);
                        setTagDrafts((prev) => ({ ...prev, [catIdx]: "" }));
                      };

                      return (
                        <div
                          key={catIdx}
                          className="p-3 rounded-[8px] border border-border-primary bg-surface-primary space-y-2.5"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <Input
                              value={cat.name}
                              onChange={(e) => {
                                const next = [...editTechCategories];
                                next[catIdx] = { ...cat, name: e.target.value };
                                setEditTechCategories(next);
                              }}
                              className="h-7 text-xs font-medium flex-1"
                            />
                            <button
                              type="button"
                              onClick={() =>
                                setEditTechCategories(
                                  editTechCategories.filter((_, i) => i !== catIdx)
                                )
                              }
                              title="Remove category"
                              className="p-1 rounded text-text-muted hover:text-semantic-danger transition-colors"
                            >
                              <X className="w-3.5 h-3.5" />
                            </button>
                          </div>

                          <div className="flex flex-wrap gap-1.5">
                            {cat.tags.map((tag, tagIdx) => (
                              <span
                                key={tagIdx}
                                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[5px] border border-border-primary bg-surface-secondary text-[11px] font-mono text-text-primary"
                              >
                                <span>{tag}</span>
                                <button
                                  type="button"
                                  onClick={() => {
                                    const next = [...editTechCategories];
                                    next[catIdx] = {
                                      ...cat,
                                      tags: cat.tags.filter((_, i) => i !== tagIdx),
                                    };
                                    setEditTechCategories(next);
                                  }}
                                  className="text-text-muted hover:text-semantic-danger transition-colors"
                                  aria-label={`Remove ${tag}`}
                                >
                                  <X className="w-2.5 h-2.5" />
                                </button>
                              </span>
                            ))}
                          </div>

                          <div className="flex items-center gap-1.5">
                            <Input
                              value={tagDrafts[catIdx] || ""}
                              onChange={(e) =>
                                setTagDrafts((prev) => ({ ...prev, [catIdx]: e.target.value }))
                              }
                              onKeyDown={(e) => {
                                if (e.key === "Enter") {
                                  e.preventDefault();
                                  addTagsFromDraft();
                                }
                              }}
                              placeholder="Add tag (e.g. Next.js, Tailwind CSS)"
                              className="h-7 text-xs flex-1"
                            />
                            <Button
                              type="button"
                              size="sm"
                              variant="secondary"
                              onClick={addTagsFromDraft}
                              className="h-7 px-2.5 text-[11px]"
                            >
                              Add
                            </Button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>

            {/* Long-form README / Technical Documentation */}
            <div className="pt-3 border-t border-border-subtle">
              <div className="flex items-center justify-between mb-1.5">
                <label className="block text-[11px] font-mono uppercase tracking-wider text-text-muted">
                  Technical Documentation &amp; README (Markdown)
                </label>
                <div className="flex items-center gap-2">
                  <select
                    value={editPriority}
                    onChange={(e) => setEditPriority(e.target.value)}
                    className="h-7 rounded-[6px] bg-surface-secondary border border-border-primary px-2 text-[11px] font-mono capitalize text-text-primary"
                  >
                    <option value="low">low priority</option>
                    <option value="medium">medium priority</option>
                    <option value="high">high priority</option>
                    <option value="urgent">urgent priority</option>
                  </select>
                  <Button
                    size="sm"
                    variant="primary"
                    onClick={handleSaveProjectMeta}
                    disabled={savingProject}
                    className="gap-1.5"
                  >
                    <Save className="w-3.5 h-3.5" />
                    <span>{savingProject ? "Saving..." : "Save Documentation"}</span>
                  </Button>
                </div>
              </div>
              <MarkdownEditor
                value={editReadme}
                onChange={setEditReadme}
                minHeight={160}
                placeholder="# Architecture&#10;Document setup steps, API contracts, environment variables, and key design decisions..."
              />
            </div>
          </div>
        ) : (
          <ProjectBriefView
            project={{
              ...project,
              tasks_summary: progress
                ? { total: progress.total_tasks, completed: progress.completed_tasks }
                : null,
            }}
          />
        )}

        {activeWorkspace && (
          <ShareBriefModal
            open={shareOpen}
            resourceType="project"
            resourceId={project.id}
            workspaceId={activeWorkspace.id}
            resourceTitle={project.name}
            canEdit={canEditProjectMeta}
            onClose={() => setShareOpen(false)}
          />
        )}

        <JsonPopulateModal<ProjectJsonPayload>
          open={jsonOpen}
          entityType="project"
          mode="populate"
          onClose={() => setJsonOpen(false)}
          onApply={(data) => {
            if (data.short_description !== undefined) setEditDesc(data.short_description || "");
            if (data.purpose !== undefined) setEditPurpose(data.purpose || "");
            if (data.readme_markdown !== undefined) setEditReadme(data.readme_markdown || "");
            if (data.demo_video_url !== undefined) setEditDemoVideoUrl(data.demo_video_url || "");
            if (data.pitch_deck_url !== undefined) setEditPitchDeckUrl(data.pitch_deck_url || "");
            if (data.figma_url !== undefined) setEditFigmaUrl(data.figma_url || "");
            if (Array.isArray(data.github_links)) {
              setEditGithubLinks(
                data.github_links.map((l) => ({ label: l.label || "", url: l.url || "" }))
              );
            }
            if (Array.isArray(data.deployment_links)) {
              setEditDeploymentLinks(
                data.deployment_links.map((l) => ({ label: l.label || "", url: l.url || "" }))
              );
            }
            if (Array.isArray(data.docs_links)) {
              setEditDocsLinks(
                data.docs_links.map((l) => ({ label: l.label || "", url: l.url || "" }))
              );
            }
            if (Array.isArray(data.important_links)) {
              setEditImportantLinks(
                data.important_links.map((l) => ({ label: l.label || "", url: l.url || "" }))
              );
            }
            if (Array.isArray(data.tech_stack_categories)) {
              setEditTechCategories(
                data.tech_stack_categories.map((c) => ({
                  name: c.name || "",
                  tags: Array.isArray(c.tags) ? c.tags : [],
                }))
              );
            }
            if (data.start_date !== undefined) setEditStartDate(data.start_date || "");
            if (data.target_date !== undefined) setEditTargetDate(data.target_date || "");
            if (data.priority) setEditPriority(data.priority);
            if (data.status) setEditStatus(data.status);
            setViewMode("edit");
            setJsonOpen(false);
          }}
        />

        {/* Quick Links & Categorized Tech Stack Bar (shown in Edit mode as live preview) */}
        {viewMode === "edit" && canEditProjectMeta && (() => {
          const githubLinks = getLinkList(project.custom_field_values, "github_links", project.github_url, "GitHub");
          const deploymentLinks = getLinkList(project.custom_field_values, "deployment_links", project.deployment_url, "Live Deployment");
          const docsLinks = getLinkList(project.custom_field_values, "docs_links", project.docs_url, "Docs");
          const techCats = getTechCategories(project.custom_field_values, project.tech_stack);
          const hasAny =
            githubLinks.length > 0 ||
            deploymentLinks.length > 0 ||
            docsLinks.length > 0 ||
            Boolean(project.demo_video_url) ||
            Boolean(project.pitch_deck_url) ||
            Boolean(project.figma_url) ||
            techCats.length > 0;
          if (!hasAny) return null;

          return (
            <div className="pt-3 border-t border-border-subtle space-y-3">
              <div className="flex flex-wrap items-center gap-2">
                {githubLinks.map((item, idx) => (
                  <a
                    key={`gh-${idx}`}
                    href={item.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[6px] border border-border-subtle bg-surface-secondary/50 hover:bg-surface-hover text-xs text-text-primary transition-colors"
                  >
                    <FolderGit2 className="w-3.5 h-3.5 text-text-muted" />
                    <span>{item.label || "GitHub"}</span>
                    <ExternalLink className="w-3 h-3 text-text-muted" />
                  </a>
                ))}
                {deploymentLinks.map((item, idx) => (
                  <a
                    key={`dep-${idx}`}
                    href={item.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[6px] border border-border-subtle bg-surface-secondary/50 hover:bg-surface-hover text-xs text-text-primary transition-colors"
                  >
                    <Globe className="w-3.5 h-3.5 text-text-muted" />
                    <span>{item.label || "Live Deployment"}</span>
                    <ExternalLink className="w-3 h-3 text-text-muted" />
                  </a>
                ))}
                {docsLinks.map((item, idx) => (
                  <a
                    key={`doc-${idx}`}
                    href={item.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[6px] border border-border-subtle bg-surface-secondary/50 hover:bg-surface-hover text-xs text-text-primary transition-colors"
                  >
                    <FileText className="w-3.5 h-3.5 text-text-muted" />
                    <span>{item.label || "Docs"}</span>
                    <ExternalLink className="w-3 h-3 text-text-muted" />
                  </a>
                ))}
                {project.demo_video_url && (
                  <a
                    href={project.demo_video_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[6px] border border-border-subtle bg-surface-secondary/50 hover:bg-surface-hover text-xs text-text-primary transition-colors"
                  >
                    <Video className="w-3.5 h-3.5 text-text-muted" />
                    <span>Demo Video</span>
                    <ExternalLink className="w-3 h-3 text-text-muted" />
                  </a>
                )}
                {project.pitch_deck_url && (
                  <a
                    href={project.pitch_deck_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[6px] border border-border-subtle bg-surface-secondary/50 hover:bg-surface-hover text-xs text-text-primary transition-colors"
                  >
                    <Presentation className="w-3.5 h-3.5 text-text-muted" />
                    <span>Pitch Deck</span>
                    <ExternalLink className="w-3 h-3 text-text-muted" />
                  </a>
                )}
                {project.figma_url && (
                  <a
                    href={project.figma_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-[6px] border border-border-subtle bg-surface-secondary/50 hover:bg-surface-hover text-xs text-text-primary transition-colors"
                  >
                    <Palette className="w-3.5 h-3.5 text-text-muted" />
                    <span>Figma</span>
                    <ExternalLink className="w-3 h-3 text-text-muted" />
                  </a>
                )}
              </div>

              {techCats.length > 0 && (
                <div className="flex flex-wrap gap-3 pt-1">
                  {techCats.map((cat, idx) => (
                    <div
                      key={idx}
                      className="flex flex-wrap items-center gap-1.5 px-2.5 py-1.5 rounded-[8px] border border-border-subtle bg-surface-secondary/20"
                    >
                      <span className="text-[11px] font-mono text-text-muted uppercase tracking-wider mr-1">
                        {cat.name}:
                      </span>
                      {cat.tags.map((tag, tIdx) => (
                        <span
                          key={tIdx}
                          className="px-2 py-0.5 rounded-[5px] border border-border-primary bg-surface-primary text-[11px] font-mono text-text-primary"
                        >
                          {tag}
                        </span>
                      ))}
                    </div>
                  ))}
                </div>
              )}
            </div>
          );
        })()}

        {/* Real-time Progress Bar */}
        {progress && (
          <div className="pt-3 border-t border-border-subtle">
            <div className="flex items-center justify-between text-xs font-mono mb-2">
              <span className="text-text-muted">
                Progress ({progress.strategy.replace("_", " ")})
              </span>
              <span className="text-text-primary tabular-nums">
                {progress.progress_percent}% · {progress.completed_tasks}/{progress.total_tasks} tasks
              </span>
            </div>
            <div className="w-full h-1.5 rounded-full bg-surface-secondary overflow-hidden">
              <div
                className="h-full bg-semantic-success transition-all duration-300"
                style={{ width: `${progress.progress_percent}%` }}
              />
            </div>
          </div>
        )}
      </div>

      {process.env.NEXT_PUBLIC_PRIVATE_APP_HOST_ENABLED === "true" && activeWorkspace && (
        <HostedModuleArea key={`${activeWorkspace.id}:${project.id}`}
          workspaceId={activeWorkspace.id} projectId={project.id} />
      )}

      {/* Add Task Inline Form (only in Edit mode) */}
      {viewMode === "edit" && canEdit && (
        <form onSubmit={handleAddTask} className="flex flex-wrap sm:flex-nowrap gap-2">
          <Input
            value={newTaskTitle}
            onChange={(e) => setNewTaskTitle(e.target.value)}
            placeholder="Add a task to this project..."
            className="flex-1 min-w-[200px]"
          />
          <select
            value={newTaskAssignee}
            onChange={(e) => setNewTaskAssignee(e.target.value)}
            className="h-8 rounded-[6px] bg-surface-primary border border-border-primary px-2.5 text-xs text-text-primary"
          >
            <option value="">Unassigned</option>
            {wsMembers.map((m) => (
              <option key={m.user_id} value={m.user_id}>
                {m.display_name || m.email}
              </option>
            ))}
          </select>
          <select
            value={newTaskPriority}
            onChange={(e) => setNewTaskPriority(e.target.value)}
            className="h-8 rounded-[6px] bg-surface-primary border border-border-primary px-2.5 text-xs text-text-primary"
          >
            <option value="low">Low</option>
            <option value="medium">Medium</option>
            <option value="high">High</option>
            <option value="urgent">Urgent</option>
          </select>
          <Button type="submit" size="md" disabled={creating} className="gap-1.5">
            <Plus className="w-3.5 h-3.5" />
            <span>Add</span>
          </Button>
        </form>
      )}

      {/* Tasks List */}
      <div className="border border-border-primary rounded-[12px] bg-surface-primary overflow-hidden">
        {tasks.length === 0 ? (
          <div className="p-8 text-center text-xs text-text-muted">
            No tasks in this project yet.
          </div>
        ) : (
          tasks.map((t) => (
            <div
              key={t.id}
              className="px-4 py-2.5 border-b border-border-subtle last:border-b-0 flex items-center justify-between hover:bg-surface-hover transition-colors text-xs"
            >
              <button
                type="button"
                disabled={!canEdit}
                onClick={() => toggleTask(t)}
                className="flex items-center gap-3 min-w-0 text-left flex-1 disabled:cursor-default"
              >
                {t.status === "done" ? (
                  <CheckCircle2 className="w-4 h-4 text-semantic-success flex-shrink-0" />
                ) : (
                  <Circle className="w-4 h-4 text-text-muted flex-shrink-0" />
                )}
                <span className={`truncate ${t.status === "done" ? "line-through text-text-muted" : "text-text-primary"}`}>
                  {t.title}
                </span>
              </button>

              <div className="flex items-center gap-3 flex-shrink-0">
                {canEdit ? (
                  <select
                    value={t.assignee_id || ""}
                    onChange={(e) => assignTask(t.id, e.target.value)}
                    className="h-6 rounded-[4px] bg-surface-secondary border border-border-subtle px-1.5 text-[11px] font-mono text-text-secondary"
                  >
                    <option value="">Unassigned</option>
                    {wsMembers.map((m) => (
                      <option key={m.user_id} value={m.user_id}>
                        {m.display_name || m.email}
                      </option>
                    ))}
                  </select>
                ) : (
                  t.assignee_name && (
                    <span className="font-mono text-[11px] text-text-secondary">
                      @{t.assignee_name}
                    </span>
                  )
                )}
                <span className="font-mono text-[10px] uppercase text-text-muted">
                  {t.priority}
                </span>
                {canEdit && (
                  <button
                    type="button"
                    onClick={() => deleteTask(t.id)}
                    className="p-1 text-text-muted hover:text-semantic-danger transition-colors"
                    title="Delete task"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
            </div>
          ))
        )}
      </div>

      {/* Team & Manual Access Grants (only in Edit mode) */}
      {viewMode === "edit" && canManageMembers && (
        <div className="p-5 rounded-[12px] border border-border-primary bg-surface-primary shadow-specular-top space-y-4">
          <div>
            <h2 className="text-sm font-medium text-text-primary flex items-center gap-2">
              <Users className="w-4 h-4 text-text-secondary" />
              <span>Team & Access Control</span>
            </h2>
            <p className="text-[11px] text-text-muted mt-0.5">
              Grant workspace members explicit Viewer or Editor access to this project.
            </p>
          </div>

          <form onSubmit={handleGrantAccess} className="flex flex-col sm:flex-row gap-2">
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
              <option value="contributor">Contributor (Tasks + Branches)</option>
              <option value="editor">Editor (Edit & Save)</option>
              <option value="maintainer">Maintainer (Full Control)</option>
            </select>
            <Button type="submit" size="sm" variant="secondary" disabled={!grantUserId || granting}>
              {granting ? "Granting..." : "Grant Access"}
            </Button>
          </form>

          {projectMembers.length > 0 && (
            <div className="space-y-1.5 pt-2 border-t border-border-subtle">
              {projectMembers.map((pm) => (
                <div
                  key={pm.grant_id}
                  className="px-3 py-2 rounded-[6px] border border-border-subtle bg-surface-secondary/30 flex items-center justify-between text-xs"
                >
                  <div className="flex items-center gap-2">
                    <Shield className="w-3.5 h-3.5 text-text-muted" />
                    <span className="text-text-primary font-medium">{pm.display_name}</span>
                    {pm.is_inherited && (
                      <span className="font-mono text-[10px] text-semantic-accent">
                        (Inherited from Hackathon)
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-3">
                    <span className="font-mono text-[11px] capitalize text-text-secondary">
                      {pm.role}
                    </span>
                    {!pm.is_inherited && (
                      <button
                        type="button"
                        onClick={() => handleRevokeAccess(pm.user_id)}
                        className="text-[11px] text-text-muted hover:text-semantic-danger"
                      >
                        Revoke
                      </button>
                    )}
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
          resourceType="project"
          resourceId={project.id}
          readOnly={viewMode === "view"}
        />
      )}
    </div>
  );
}
