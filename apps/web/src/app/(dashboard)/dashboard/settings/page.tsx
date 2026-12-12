"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { KeyRound, Save, Settings, Shield, ShieldCheck, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { WaveformLoader } from "@/components/ui/waveform-loader";
import { ConfirmDeleteModal } from "@/components/ui/confirm-delete-modal";
import { useWorkspace } from "@/components/providers/workspace-provider";
import { ApiClient } from "@/lib/api";
import { centralMarketplaceEnabled, developerPortalEnabled } from "@/components/extensions/extension-client";

interface ResourceGrantItem {
  id: string;
  user_id: string;
  user_name: string;
  resource_type: string;
  resource_id: string;
  resource_name: string;
  role: string;
  is_inherited: boolean;
}

interface CapbacSnapshot {
  my_workspace_role: string;
  my_capabilities: string[];
  workspace_roles: Record<string, string[]>;
  resource_roles: Record<string, string[]>;
  resource_grants: ResourceGrantItem[];
}

export default function SettingsCapbacPage() {
  const router = useRouter();
  const { activeWorkspace, user, refreshWorkspaces, setDeveloperPreference, loading: wsLoading } = useWorkspace();
  const [developerBusy, setDeveloperBusy] = useState(false);
  const [developerError, setDeveloperError] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [timezone, setTimezone] = useState("UTC");
  const [allowPrivate, setAllowPrivate] = useState(true);
  const [saving, setSaving] = useState(false);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false);
  const [deletingWorkspace, setDeletingWorkspace] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const [capbac, setCapbac] = useState<CapbacSnapshot | null>(null);
  const [loadingCapbac, setLoadingCapbac] = useState(true);

  const loadData = useCallback(async () => {
    if (!activeWorkspace) return;
    setName(activeWorkspace.name);
    setDescription(activeWorkspace.description || "");
    setTimezone(activeWorkspace.default_timezone || "UTC");
    setAllowPrivate(activeWorkspace.allow_private_members ?? true);

    setLoadingCapbac(true);
    try {
      const res = await ApiClient.request<CapbacSnapshot>(
        `/workspaces/${activeWorkspace.id}/capbac`
      );
      if (res.success && res.data) {
        setCapbac(res.data);
      }
    } finally {
      setLoadingCapbac(false);
    }
  }, [activeWorkspace]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const canEditSettings = ["owner", "co_owner", "admin"].includes(activeWorkspace?.my_role || "");
  const isOwner = activeWorkspace?.my_role === "owner";

  const handleDeleteWorkspace = async () => {
    if (!activeWorkspace || !isOwner) return;
    setDeletingWorkspace(true);
    setDeleteError(null);
    try {
      const res = await ApiClient.request(`/workspaces/${activeWorkspace.id}`, {
        method: "DELETE",
      });
      if (!res.success) {
        setDeleteError(res.error?.message || "Failed to delete workspace.");
        return;
      }
      setConfirmDeleteOpen(false);
      await refreshWorkspaces();
      router.push("/dashboard");
    } finally {
      setDeletingWorkspace(false);
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !canEditSettings) return;
    setSaving(true);
    setError(null);
    setSavedMsg(null);
    try {
      const res = await ApiClient.request(`/workspaces/${activeWorkspace.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          name: name.trim(),
          description: description.trim() || null,
          default_timezone: timezone.trim() || "UTC",
          allow_private_members: allowPrivate,
        }),
      });
      if (!res.success) {
        setError(res.error?.message || "Failed to update workspace settings.");
        return;
      }
      await refreshWorkspaces();
      setSavedMsg("Workspace settings saved.");
    } finally {
      setSaving(false);
    }
  };

  if (wsLoading || !activeWorkspace) {
    return (
      <div className="py-16 flex justify-center">
        <WaveformLoader label="Loading workspace settings & CapBAC..." />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="pb-5 border-b border-border-subtle">
        <h1 className="text-xl font-medium tracking-tight text-text-primary">
          Settings &amp; CapBAC
        </h1>
        <p className="text-xs text-text-muted mt-1 font-mono">
          {activeWorkspace.name} · Capability-Based Access Control &amp; Workspace Configuration
        </p>
      </div>

      {centralMarketplaceEnabled && developerPortalEnabled && user?.is_email_verified && !user.is_private_member && (
        <section aria-labelledby="developer-settings" className="rounded-lg border border-border-primary bg-surface-primary p-5">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="max-w-lg space-y-1">
              <h2 id="developer-settings" className="text-sm font-semibold">Become a developer</h2>
              <p className="text-xs text-text-secondary">Create publishers, connect GitHub repositories, and submit apps to VOID Control for review.</p>
            </div>
            <Button role="switch" aria-label="Become a developer" aria-checked={Boolean(user.developer_enabled)}
              variant={user.developer_enabled ? "primary" : "secondary"} disabled={developerBusy}
              onClick={async () => {
                setDeveloperBusy(true);
                setDeveloperError("");
                try { await setDeveloperPreference(!user.developer_enabled); }
                catch (error) { setDeveloperError(error instanceof Error ? error.message : "Developer access could not be changed."); }
                finally { setDeveloperBusy(false); }
              }}>{user.developer_enabled ? "On" : "Off"}</Button>
          </div>
          {developerError && <p role="alert" className="mt-3 text-xs text-semantic-danger">{developerError}</p>}
        </section>
      )}

      {/* Workspace Settings Card */}
      <form
        onSubmit={handleSave}
        className="p-5 rounded-[12px] border border-border-primary bg-surface-primary shadow-specular-top space-y-4"
      >
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 text-sm font-medium text-text-primary">
            <Settings className="w-4 h-4 text-text-secondary" />
            <span>Workspace Configuration</span>
          </div>
          {!canEditSettings && (
            <span className="text-[11px] font-mono text-text-muted">Read-only ({activeWorkspace.my_role})</span>
          )}
        </div>

        {error && (
          <div className="p-2.5 rounded-[6px] bg-semantic-danger/10 border border-semantic-danger/30 text-xs text-semantic-danger">
            {error}
          </div>
        )}
        {savedMsg && (
          <div className="p-2.5 rounded-[6px] bg-semantic-success/10 border border-semantic-success/30 text-xs text-semantic-success">
            {savedMsg}
          </div>
        )}

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs text-text-secondary mb-1.5">Workspace Name</label>
            <Input
              required
              disabled={!canEditSettings}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </div>
          <div>
            <label className="block text-xs text-text-secondary mb-1.5">Default Timezone</label>
            <Input
              disabled={!canEditSettings}
              value={timezone}
              onChange={(e) => setTimezone(e.target.value)}
              placeholder="UTC"
            />
          </div>
        </div>

        <div>
          <label className="block text-xs text-text-secondary mb-1.5">Description</label>
          <textarea
            rows={2}
            disabled={!canEditSettings}
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Workspace purpose or team scope..."
            className="w-full p-2.5 rounded-[6px] border border-border-primary bg-surface-secondary/30 text-xs text-text-primary placeholder:text-text-muted focus:outline-none focus:border-border-strong disabled:opacity-60"
          />
        </div>

        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-2 border-t border-border-subtle">
          <label className="inline-flex items-center gap-2 text-xs text-text-secondary cursor-pointer">
            <input
              type="checkbox"
              disabled={!canEditSettings}
              checked={allowPrivate}
              onChange={(e) => setAllowPrivate(e.target.checked)}
            />
            <span>Allow workspace-scoped private member identities</span>
          </label>

          {canEditSettings && (
            <Button type="submit" size="sm" disabled={saving} className="gap-1.5">
              <Save className="w-3.5 h-3.5" />
              <span>{saving ? "Saving..." : "Save Settings"}</span>
            </Button>
          )}
        </div>
      </form>

      {/* My Effective Workspace Capabilities */}
      <div className="p-5 rounded-[12px] border border-border-primary bg-surface-primary shadow-specular-top space-y-3">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 text-sm font-medium text-text-primary">
            <ShieldCheck className="w-4 h-4 text-text-secondary" />
            <span>Your Workspace Capabilities</span>
          </div>
          <span className="text-[11px] font-mono uppercase px-2 py-0.5 rounded border border-border-subtle bg-surface-secondary text-text-primary">
            Role: {capbac?.my_workspace_role || activeWorkspace.my_role || "member"}
          </span>
        </div>

        {loadingCapbac ? (
          <div className="text-xs font-mono text-text-muted">Loading capabilities...</div>
        ) : (
          <div className="flex flex-wrap gap-1.5">
            {(capbac?.my_capabilities || []).map((cap) => (
              <span
                key={cap}
                className="px-2 py-0.5 rounded-[4px] border border-border-subtle bg-surface-secondary/50 text-[11px] font-mono text-text-secondary"
              >
                {cap}
              </span>
            ))}
          </div>
        )}
      </div>

      {/* CapBAC Role Matrix */}
      {capbac && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="p-5 rounded-[12px] border border-border-primary bg-surface-primary shadow-specular-top space-y-3">
            <div className="flex items-center gap-2 text-sm font-medium text-text-primary">
              <Shield className="w-4 h-4 text-text-secondary" />
              <span>Workspace Role Matrix</span>
            </div>
            <div className="space-y-2.5">
              {Object.entries(capbac.workspace_roles).map(([role, caps]) => (
                <div
                  key={role}
                  className="p-3 rounded-[8px] border border-border-subtle bg-surface-secondary/20 space-y-1.5"
                >
                  <div className="text-xs font-mono font-medium uppercase text-text-primary">
                    {role}
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {caps.map((c) => (
                      <span
                        key={c}
                        className="px-1.5 py-0.5 rounded bg-surface-primary border border-border-subtle text-[10px] font-mono text-text-muted"
                      >
                        {c}
                      </span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="p-5 rounded-[12px] border border-border-primary bg-surface-primary shadow-specular-top space-y-3">
            <div className="flex items-center gap-2 text-sm font-medium text-text-primary">
              <KeyRound className="w-4 h-4 text-text-secondary" />
              <span>Resource Role Matrix (Projects &amp; Hackathons)</span>
            </div>
            <div className="space-y-2.5">
              {Object.entries(capbac.resource_roles).map(([role, caps]) => (
                <div
                  key={role}
                  className="p-3 rounded-[8px] border border-border-subtle bg-surface-secondary/20 space-y-1.5"
                >
                  <div className="text-xs font-mono font-medium uppercase text-text-primary">
                    {role}
                  </div>
                  <div className="flex flex-wrap gap-1">
                    {caps.map((c) => (
                      <span
                        key={c}
                        className="px-1.5 py-0.5 rounded bg-surface-primary border border-border-subtle text-[10px] font-mono text-text-muted"
                      >
                        {c}
                      </span>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Active Resource Access Grants */}
      {capbac && (
        <div className="p-5 rounded-[12px] border border-border-primary bg-surface-primary shadow-specular-top space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-medium text-text-primary">
              Active Resource Access Grants (Direct &amp; Inherited)
            </h2>
            <span className="text-[11px] font-mono text-text-muted">
              {capbac.resource_grants.length} grant{capbac.resource_grants.length === 1 ? "" : "s"}
            </span>
          </div>

          {capbac.resource_grants.length === 0 ? (
            <div className="py-6 text-center border border-dashed border-border-subtle rounded-[8px] text-xs text-text-muted">
              No explicit or inherited resource grants in this workspace yet.
            </div>
          ) : (
            <div className="border border-border-subtle rounded-[8px] overflow-x-auto">
              <div className="min-w-[540px] divide-y divide-border-subtle">
                {capbac.resource_grants.map((g) => (
                  <div
                    key={g.id}
                    className="px-3.5 py-2.5 grid grid-cols-12 items-center text-xs"
                  >
                    <div className="col-span-4 font-medium text-text-primary truncate pr-2">
                      {g.user_name}
                    </div>
                    <div className="col-span-4 font-mono text-[11px] text-text-secondary truncate pr-2">
                      {g.resource_type}: {g.resource_name}
                    </div>
                    <div className="col-span-2 font-mono text-[11px] capitalize text-text-primary">
                      {g.role}
                    </div>
                    <div className="col-span-2 text-right font-mono text-[10px] text-text-muted">
                      {g.is_inherited ? "Inherited" : "Direct"}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {/* Danger Zone — Strictly Owner Only */}
      {isOwner && (
        <div className="p-5 rounded-[12px] border border-semantic-danger/30 bg-surface-primary">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <h2 className="text-sm font-medium text-text-primary flex items-center gap-2">
                <Trash2 className="w-4 h-4 text-semantic-danger" />
                <span>Delete Workspace</span>
              </h2>
              <p className="text-xs text-text-muted mt-0.5">
                Permanently delete <span className="text-text-primary font-mono">{activeWorkspace.name}</span> and all its projects, hackathons, tasks, and member grants. Only the workspace owner can perform this action.
              </p>
            </div>
            <Button
              type="button"
              variant="secondary"
              onClick={() => {
                setDeleteError(null);
                setConfirmDeleteOpen(true);
              }}
              className="border-semantic-danger/40 text-semantic-danger hover:bg-semantic-danger/10 shrink-0"
            >
              Delete Workspace
            </Button>
          </div>
        </div>
      )}

      <ConfirmDeleteModal
        open={confirmDeleteOpen}
        entityType="workspace"
        targetName={activeWorkspace.name}
        description={`This will permanently delete the workspace "${activeWorkspace.name}" along with all projects, hackathons, tasks, and member grants.`}
        loading={deletingWorkspace}
        error={deleteError}
        onClose={() => setConfirmDeleteOpen(false)}
        onConfirm={handleDeleteWorkspace}
      />
    </div>
  );
}
