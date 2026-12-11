"use client";

import * as Dialog from "@radix-ui/react-dialog";
import { useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { extensionRequest } from "./extension-client";

type Decision = "approved" | "rejected";
type ReviewStatus = "pending" | Decision;
type Submission = {
  id: string;
  repository: string;
  commit_sha: string;
  artifact_digest: string;
  build: { tree_sha: string; runner: string } | null;
  submitted_by: string | null;
  review_note: string | null;
  version: {
    version: string;
    manifest: { id: string; name: string; permissions: { scopes: string[] } };
  };
};

const tabs: Array<{ value: ReviewStatus; label: string }> = [
  { value: "pending", label: "Pending" },
  { value: "approved", label: "Approved" },
  { value: "rejected", label: "Rejected" },
];
const pageSize = 25;

export function MarketplaceReviews({ workspaceId, actorId }: { workspaceId: string; actorId: string }) {
  const [status, setStatus] = useState<ReviewStatus>("pending");
  const [target, setTarget] = useState<Submission | null>(null);
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [feedback, setFeedback] = useState("");
  const [busy, setBusy] = useState(false);
  const client = useQueryClient();
  const path = `/marketplace/workspaces/${workspaceId}/submissions`;
  const key = ["marketplace-submissions", workspaceId];
  const query = useInfiniteQuery({
    queryKey: [...key, status],
    initialPageParam: "",
    queryFn: ({ pageParam }) => {
      const params = new URLSearchParams({ status, limit: String(pageSize) });
      if (pageParam) params.set("before", pageParam);
      return extensionRequest<Submission[]>(`${path}?${params}`);
    },
    getNextPageParam: (last) => last.length === pageSize ? last.at(-1)?.id : undefined,
    retry: false,
  });
  const items = query.data?.pages.flat() ?? [];

  async function review(decision: Decision) {
    if (!target || busy) return;
    setBusy(true);
    setError("");
    try {
      await extensionRequest(`${path}/${target.id}/review`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision, artifact_digest: target.artifact_digest, review_note: note.trim() || null }),
      });
      setFeedback(`${target.version.manifest.name} ${decision}.`);
      setTarget(null);
      await Promise.all([
        client.invalidateQueries({ queryKey: key }),
        client.invalidateQueries({ queryKey: ["app-catalog", workspaceId] }),
      ]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not review this submission.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-label="Marketplace reviews" className="space-y-3 border-t border-border-primary pt-4">
      <h2 className="text-base font-semibold text-text-primary">Marketplace reviews</h2>
      <div role="group" aria-label="Filter reviews" className="flex flex-wrap gap-2">
        {tabs.map((tab) => (
          <Button key={tab.value} size="sm" variant={status === tab.value ? "secondary" : "ghost"}
            aria-pressed={status === tab.value} onClick={() => setStatus(tab.value)}>{tab.label}</Button>
        ))}
      </div>
      {query.isPending && <p role="status" className="text-sm text-text-secondary">Loading submissions…</p>}
      {query.isError && <p role="alert" className="text-sm text-semantic-danger">{query.error.message}</p>}
      {feedback && <p role="status" className="text-sm text-text-secondary">{feedback}</p>}
      {query.isSuccess && !items.length && <p className="text-sm text-text-secondary">No {status} submissions.</p>}
      {items.length > 0 && (
        <ul className="divide-y divide-border-primary">
          {items.map((item) => (
            <li key={item.id} className="flex flex-wrap items-start justify-between gap-3 py-3">
              <div className="min-w-0 space-y-1">
                <h3 className="text-sm font-medium">{item.version.manifest.name} <span className="text-text-secondary">{item.version.version}</span></h3>
                <p className="break-words text-xs text-text-secondary">{item.repository} · <code>{item.commit_sha.slice(0, 12)}</code></p>
                {item.review_note && <p className="break-words text-sm text-text-secondary">{item.review_note}</p>}
              </div>
              {status === "pending" && (item.submitted_by === actorId ? (
                <p className="text-sm text-text-secondary">Awaiting another manager</p>
              ) : (
                <Button size="sm" variant="secondary" onClick={() => {
                  setTarget(item);
                  setError("");
                  setNote("");
                }}>Review</Button>
              ))}
            </li>
          ))}
        </ul>
      )}
      {query.hasNextPage && <Button size="sm" variant="secondary" disabled={query.isFetchingNextPage}
        onClick={() => void query.fetchNextPage()}>Load more submissions</Button>}
      <Dialog.Root open={!!target} onOpenChange={(open) => { if (!open && !busy) setTarget(null); }}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60" />
          <Dialog.Content className="fixed left-1/2 top-1/2 z-50 max-h-[90dvh] w-[calc(100%-2rem)] max-w-lg -translate-x-1/2 -translate-y-1/2 space-y-4 overflow-y-auto rounded-md border border-border-primary bg-surface-elevated p-5">
            <Dialog.Title className="text-base font-semibold">Review {target?.version.manifest.name}</Dialog.Title>
            <Dialog.Description className="text-sm text-text-secondary">Approval makes this verified release available to this workspace.</Dialog.Description>
            {target && (
              <dl className="space-y-2 text-sm">
                <div>
                  <dt className="font-medium">Source commit</dt>
                  <dd><a className="break-all text-text-secondary underline underline-offset-4 hover:text-text-primary"
                    href={`https://github.com/${target.repository}/tree/${target.commit_sha}`}
                    target="_blank" rel="noreferrer">
                    {target.repository}
                    <code className="block text-xs">{target.commit_sha}</code>
                  </a></dd>
                </div>
                <div><dt className="font-medium">Artifact SHA-256</dt>
                  <dd className="break-all font-mono text-xs text-text-secondary">{target.artifact_digest}</dd></div>
                {target.build && <div><dt className="font-medium">GitHub build</dt>
                  <dd className="break-all text-text-secondary">
                    {target.build.runner}
                    <div className="text-xs">Tree <code>{target.build.tree_sha}</code></div>
                  </dd>
                </div>}
                <div><dt className="font-medium">Requested permissions</dt>
                  <dd className="break-words text-text-secondary">{target.version.manifest.permissions.scopes.join(", ") || "None"}</dd></div>
              </dl>
            )}
            <label className="block space-y-1 text-sm">
              <span>Review note</span>
              <textarea className="w-full rounded-md border border-border-primary bg-canvas p-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-text-secondary"
                value={note} maxLength={1000} rows={3} disabled={busy} onChange={(event) => setNote(event.target.value)} />
              <span className="text-xs text-text-secondary">A note is required to reject a submission.</span>
            </label>
            {error && <p role="alert" className="text-sm text-semantic-danger">{error}</p>}
            <div className="flex flex-wrap justify-end gap-2">
              <Dialog.Close asChild><Button size="sm" variant="secondary" disabled={busy}>Cancel</Button></Dialog.Close>
              <Button size="sm" variant="destructive" disabled={busy || !note.trim()} onClick={() => void review("rejected")}>Reject</Button>
              <Button size="sm" disabled={busy} onClick={() => void review("approved")}>Approve</Button>
            </div>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </section>
  );
}
