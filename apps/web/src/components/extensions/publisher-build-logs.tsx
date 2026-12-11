"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { extensionRequest } from "./extension-client";

type LogLine = { position: number; message: string; created_at: string };

export function BuildAttemptLogs({ path, actorId, attempts, running }: {
  path: string; actorId: string; attempts: number; running: boolean;
}) {
  const [selected, setSelected] = useState<number | null>(null);
  const attempt = selected ?? attempts;
  const active = running && attempt === attempts;
  const logs = useQuery({
    queryKey: ["developer-build-logs", actorId, path, attempt, active],
    queryFn: () => extensionRequest<LogLine[]>(`${path}/logs?attempt=${attempt}`),
    refetchInterval: active ? 1000 : false,
    retry: false,
  });

  return (
    <section aria-label="Build logs" className="space-y-3 border-t border-border-subtle pt-3 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-medium text-text-primary">Attempt {attempt} logs</h3>
        {attempts > 1 && (
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="secondary" disabled={attempt <= 1}
              onClick={() => setSelected(attempt - 1)}>Previous attempt</Button>
            <Button size="sm" variant="secondary" disabled={attempt >= attempts}
              onClick={() => setSelected(attempt + 1 === attempts ? null : attempt + 1)}>Next attempt</Button>
          </div>
        )}
      </div>
      {logs.isPending && <p role="status" className="text-text-secondary">Loading logs…</p>}
      {logs.isError && <p role="alert" className="text-semantic-danger">{logs.error.message}</p>}
      {logs.data?.length === 0 && <p className="text-text-secondary">No logs were recorded for this attempt.</p>}
      {!!logs.data?.length && (
        <ol className="divide-y divide-border-subtle font-mono text-xs text-text-secondary">
          {logs.data.map((line) => (
            <li key={line.position} className="flex flex-wrap items-baseline gap-x-3 gap-y-1 py-2">
              <time className="tabular-nums" dateTime={line.created_at}>{line.created_at.slice(11, 19)} UTC</time>
              <span className="min-w-0 break-words">{line.message}</span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
