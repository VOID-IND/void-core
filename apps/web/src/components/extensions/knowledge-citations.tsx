"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { ApiClient } from "@/lib/api";

export interface KnowledgeCitation {
  label: string;
  app_id: string;
  record_id: string;
  updated_at: string;
  pin: {
    workspace_id: string;
    project_id: string | null;
    provider_id: string;
    installation_id: string;
    installation_revision: number;
    artifact_digest: string;
  };
}

interface RecordExcerpt {
  title: string;
  body: string;
}

export function KnowledgeCitations({ citations, agentToken }: { citations: KnowledgeCitation[]; agentToken: string }) {
  const [selected, setSelected] = useState<string>();
  const [loading, setLoading] = useState(false);
  const [record, setRecord] = useState<RecordExcerpt>();
  const [error, setError] = useState(false);

  async function open(citation: KnowledgeCitation) {
    if (loading) return;
    setRecord(undefined);
    setError(false);
    if (selected === citation.label) {
      setSelected(undefined);
      return;
    }
    setSelected(citation.label);
    setLoading(true);
    const { pin } = citation;
    const params = new URLSearchParams({
      installation_revision: String(pin.installation_revision),
      artifact_digest: pin.artifact_digest,
      updated_at: citation.updated_at,
    });
    if (pin.project_id) params.set("project_id", pin.project_id);
    try {
      const result = await ApiClient.request<RecordExcerpt>(
        `/ai/workspaces/${pin.workspace_id}/knowledge/records/${pin.installation_id}/${pin.provider_id}/${citation.record_id}?${params}`,
        { cache: "no-store", headers: { "X-Void-Agent-Token": agentToken } },
      );
      if (!result.success || !result.data) setError(true);
      else setRecord(result.data);
    } catch {
      setError(true);
    } finally {
      setLoading(false);
    }
  }

  return (
    <section aria-label="Application sources" className="mt-3 min-w-0 space-y-2 border-t border-border-subtle pt-2">
      <div className="flex flex-wrap gap-2">
        {citations.map((citation) => (
          <Button key={citation.label} type="button" size="sm" variant="secondary"
            className="h-auto min-h-7 max-w-full break-all py-1 text-left"
            aria-expanded={citation.label === selected} aria-disabled={loading} onClick={() => void open(citation)}>
            [{citation.label}] {citation.app_id}
          </Button>
        ))}
      </div>
      {loading && <p role="status" className="text-xs text-text-secondary">Checking source access…</p>}
      {error && <p role="status" className="text-xs text-text-secondary">This source is unavailable or has changed.</p>}
      {record && (
        <div className="space-y-1 break-words text-sm">
          <p className="font-medium text-text-primary">{record.title}</p>
          <p className="whitespace-pre-wrap text-text-secondary">{record.body}</p>
        </div>
      )}
    </section>
  );
}
