"use client";

import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import type { WorkspaceItem } from "@/components/providers/workspace-provider";
import { centralMarketplaceEnabled, extensionRequest, githubBuildsEnabled } from "./extension-client";
import { BuildAttemptLogs } from "./publisher-build-logs";

type Publisher = { id: string; name: string; slug: string; namespace: string };
type RepoLink = { id: string; app_key: string; repository: string };
type Build = {
  id: string;
  repository: string;
  commit_sha: string;
  status: "queued" | "running" | "completed" | "failed" | "cancelled";
  attempts: number;
  error: string | null;
  submission_id: string | null;
};
type Submission = {
  id: string;
  repository: string;
  commit_sha: string;
  status: "pending" | "approved" | "rejected";
  review_note: string | null;
  artifact_digest: string;
  build: { tree_sha: string; runner: string } | null;
  version: { version: string; manifest: { name: string } };
};

const field = "mt-1 block w-full min-w-0 rounded-md border border-border-primary bg-canvas px-3 py-2 text-sm text-text-primary focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-text-secondary";
const panel = "min-w-0 space-y-4 border border-border-primary bg-surface-primary p-4";
const pageSize = 25;
const appIdPattern = /^[a-z][a-z0-9]*(?:-[a-z0-9]+)*\.[a-z][a-z0-9]*(?:-[a-z0-9]+)*$/;
const repositoryPattern = /^[a-z0-9][a-z0-9-]{0,38}\/[a-z0-9][a-z0-9_.-]{0,99}$/;
const githubAppSlug = process.env.NEXT_PUBLIC_MARKETPLACE_GITHUB_APP_SLUG ?? "";
const githubInstallUrl = /^[a-z0-9][a-z0-9-]{0,99}$/.test(githubAppSlug)
  ? `https://github.com/apps/${githubAppSlug}/installations/new` : null;
const statusLabel: Record<Submission["status"], string> = {
  pending: "Pending review", approved: "Approved", rejected: "Rejected",
};
const buildStatus: Record<Build["status"], string> = {
  queued: "Queued", running: "Building", completed: "Submitted for review", failed: "Build failed", cancelled: "Cancelled",
};

function post(body: object): RequestInit {
  return { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

async function listAll<T extends { id: string }>(path: string) {
  const items: T[] = [];
  let before: string | undefined;
  do {
    const params = new URLSearchParams({ limit: "100" });
    if (before) params.set("before", before);
    const rows = await extensionRequest<T[]>(`${path}?${params}`);
    items.push(...rows);
    before = rows.length === 100 ? rows.at(-1)?.id : undefined;
  } while (before);
  return items;
}

function LinkedPublisher({ publisher, workspace, actorId }: {
  publisher: Publisher; workspace: WorkspaceItem; actorId: string;
}) {
  const [repositoryId, setRepositoryId] = useState("");
  const [appKeyInput, setAppKeyInput] = useState("");
  const appKey = appKeyInput.trim().toLowerCase();
  const validAppKey = appIdPattern.test(appKey) && appKey.startsWith(publisher.namespace + ".");
  const proof = JSON.stringify({ app_id: appKey, publisher_id: publisher.id }, null, 2) + "\n";
  const [busy, setBusy] = useState(false);
  const [building, setBuilding] = useState(false);
  const [openLogs, setOpenLogs] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [feedback, setFeedback] = useState("");
  const client = useQueryClient();
  const base = `/developer-portal/publishers/${publisher.id}`;
  const buildsPath = `${base}/workspaces/${workspace.id}/builds`;
  const linksKey = ["developer-repositories", actorId, publisher.id];
  const releasesKey = ["developer-submissions", actorId, publisher.id, workspace.id];
  const repositories = useQuery({
    queryKey: linksKey, queryFn: () => listAll<RepoLink>(`${base}/repositories`), retry: false,
  });
  const releases = useInfiniteQuery({
    queryKey: releasesKey,
    initialPageParam: "",
    queryFn: ({ pageParam }) => {
      const params = new URLSearchParams({ limit: String(pageSize) });
      if (pageParam) params.set("before", pageParam);
      return extensionRequest<Submission[]>(`${base}/workspaces/${workspace.id}/submissions?${params}`);
    },
    getNextPageParam: (last) => last.length === pageSize ? last.at(-1)?.id : undefined,
    retry: false,
  });
  const builds = useInfiniteQuery({
    queryKey: ["developer-builds", actorId, publisher.id, workspace.id],
    enabled: githubBuildsEnabled,
    initialPageParam: "",
    queryFn: ({ pageParam }) => {
      const params = new URLSearchParams({ limit: String(pageSize) });
      if (pageParam) params.set("before", pageParam);
      return extensionRequest<Build[]>(`${buildsPath}?${params}`);
    },
    getNextPageParam: (last) => last.length === pageSize ? last.at(-1)?.id : undefined,
    refetchInterval: (query) => query.state.data?.pages.some((page) =>
      page.some((item) => item.status === "queued" || item.status === "running")) ? 1500 : false,
    retry: false,
  });
  const completedBuilds = builds.data?.pages.flat().map((item) => item.submission_id).filter(Boolean).join(",");
  useEffect(() => {
    if (completedBuilds) {
      void client.invalidateQueries({ queryKey: ["developer-submissions", actorId, publisher.id, workspace.id] });
      void client.invalidateQueries({ queryKey: ["marketplace-submissions", workspace.id] });
    }
  }, [client, completedBuilds, actorId, publisher.id, workspace.id]);
  const links = repositories.data ?? [];
  const selected = links.find((link) => link.id === repositoryId) ?? links[0];

  async function act(operation: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setError("");
    setFeedback("");
    try {
      await operation();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not complete the publisher action.");
    } finally {
      setBusy(false);
    }
  }

  function linkRepository(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    const repository = String(values.get("repository")).trim().toLowerCase()
      .replace(/^https:\/\/github\.com\//, "").replace(/\/$/, "").replace(/\.git$/, "");
    if (!validAppKey || !repositoryPattern.test(repository)) {
      setFeedback("");
      setError(!validAppKey
        ? `Enter the App ID from your manifest, such as ${publisher.namespace}.app-name.`
        : "Enter a GitHub repository as owner/repository or its HTTPS URL.");
      return;
    }
    void act(async () => {
      const link = await extensionRequest<RepoLink>(`${base}/repositories`, post({ app_key: appKey, repository }));
      client.setQueryData<RepoLink[]>(linksKey, (items) => [
        link, ...(items ?? []).filter((item) => item.id !== link.id),
      ]);
      setRepositoryId(link.id);
      setFeedback(`${link.repository} linked.`);
      setAppKeyInput("");
      form.reset();
    });
  }

  function submitRelease(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected) return;
    const form = event.currentTarget;
    const values = new FormData(form);
    const submitter = (event.nativeEvent as SubmitEvent).submitter;
    const build = githubBuildsEnabled && submitter?.getAttribute("value") === "build";
    const packageFile = values.get("package");
    if (!build && (!(packageFile instanceof File) || packageFile.size === 0 || packageFile.size > 4 * 1024 * 1024)) {
      setFeedback("");
      setError("Select a .voidapp package of up to 4 MiB.");
      return;
    }
    setBuilding(build);
    void act(async () => {
      const params = {
        workspace_id: workspace.id, commit_sha: String(values.get("commit_sha")).trim().toLowerCase(),
      };
      const path = `${base}/repositories/${selected.id}`;
      if (build) {
        const result = await extensionRequest<Build>(`${path}/builds`, post(params));
        await builds.refetch();
        setFeedback(`Build request accepted for ${result.commit_sha.slice(0, 12)}.`);
      } else {
        const result = await extensionRequest<Submission>(`${path}/submissions?${new URLSearchParams(params)}`, {
          method: "POST", headers: { "Content-Type": "application/zip" }, body: packageFile,
        });
        await Promise.all([
          client.invalidateQueries({ queryKey: releasesKey }),
          client.invalidateQueries({ queryKey: ["marketplace-submissions", workspace.id] }),
        ]);
        setFeedback(`${result.version.manifest.name} ${result.version.version} · ${statusLabel[result.status]}`);
      }
      form.reset();
    }).finally(() => setBuilding(false));
  }

  return (
    <div className="space-y-5">
      {(error || repositories.isError) && <p role="alert" className="text-sm text-semantic-danger">{error || repositories.error?.message}</p>}
      {feedback && <p role="status" className="text-sm text-text-primary">{feedback}</p>}
      <div className="grid gap-4 lg:grid-cols-2">
        <section id="repositories" aria-label="GitHub repositories" className={panel}>
          <h2 className="text-base font-semibold">GitHub repositories</h2>
          {repositories.isPending && <p role="status" className="text-sm text-text-secondary">Loading links…</p>}
          {links.length > 0 && (
            <ul className="divide-y divide-border-subtle">
              {links.map((link) => (
                <li key={link.id} className="space-y-0.5 py-2 text-sm">
                  <p className="break-words font-medium">{link.app_key}</p>
                  <a href={`https://github.com/${link.repository}`} target="_blank" rel="noreferrer"
                    className="break-all text-xs text-text-secondary underline underline-offset-4">{link.repository}</a>
                </li>
              ))}
            </ul>
          )}
          <form onSubmit={linkRepository} className="space-y-3">
            <label className="block text-sm text-text-secondary">App ID
              <input className={field} name="app_key" required maxLength={81} placeholder={`${publisher.namespace}.app-name`}
                value={appKeyInput} onChange={(event) => setAppKeyInput(event.target.value)} />
            </label>
            <label className="block text-sm text-text-secondary">GitHub repository
              <input className={field} name="repository" required maxLength={170} placeholder="owner/repository or GitHub URL" />
            </label>
            {centralMarketplaceEnabled && (
              <details className="space-y-2 text-sm text-text-secondary">
                <summary className="cursor-pointer">Set up a self-service link</summary>
                <p>Commit the publisher proof as <code>void-publisher.json</code> at the root of your default branch.</p>
                {githubInstallUrl && <p>For a private repository, first
                  {" "}<a className="underline underline-offset-4" href={githubInstallUrl} target="_blank" rel="noreferrer">install the VOID GitHub App</a>
                  {" "}and select that repository.</p>}
                {validAppKey ? (
                  <a className="inline-block underline underline-offset-4" download="void-publisher.json"
                    href={`data:application/json;charset=utf-8,${encodeURIComponent(proof)}`}>Download publisher proof</a>
                ) : <p>Enter your app ID above to generate its proof.</p>}
              </details>
            )}
            <Button size="sm" type="submit" disabled={busy}>Link repository</Button>
          </form>
        </section>
        <section id="submit-release" aria-label="Submit a release" className={panel}>
          <h2 className="text-base font-semibold">Submit a release</h2>
          {!selected ? <p className="text-sm text-text-secondary">Link an approved repository to submit a release.</p> : (
            <form onSubmit={submitRelease} className="space-y-3">
              <label className="block text-sm text-text-secondary">Linked repository
                <select className={field} value={selected.id} disabled={busy}
                  onChange={(event) => setRepositoryId(event.target.value)}>
                  {links.map((link) => <option key={link.id} value={link.id}>{link.app_key} · {link.repository}</option>)}
                </select>
              </label>
              <label className="block text-sm text-text-secondary">Commit SHA
                <input className={field} name="commit_sha" required minLength={40} maxLength={40}
                  pattern="[0-9a-fA-F]{40}" spellCheck={false} />
              </label>
              {githubBuildsEnabled && (
                <Button size="sm" type="submit" value="build" disabled={busy}>
                  {building ? "Queueing…" : "Build and submit"}
                </Button>
              )}
              <label className="block text-sm text-text-secondary">Release package
                <input
                  className={`${field} p-1.5 text-xs text-text-secondary file:mr-3 file:rounded-md file:border file:border-border-subtle file:bg-surface-secondary file:px-3 file:py-1.5 file:text-xs file:font-medium file:text-text-primary hover:file:bg-surface-hover file:cursor-pointer file:transition-colors`}
                  name="package"
                  type="file"
                  accept=".voidapp,application/zip"
                  required={!githubBuildsEnabled}
                />
              </label>
              <Button size="sm" type="submit" value="upload" variant={githubBuildsEnabled ? "secondary" : "primary"}
                disabled={busy}>{githubBuildsEnabled ? "Upload and submit" : "Submit for review"}</Button>
            </form>
          )}
        </section>
      </div>
      {githubBuildsEnabled && (
        <section aria-label="Builds" className={panel}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-semibold">Builds</h2>
            <Button size="sm" variant="secondary" disabled={builds.isFetching}
              onClick={() => void builds.refetch()}>Refresh builds</Button>
          </div>
          {builds.isPending && <p role="status" className="text-sm text-text-secondary">Loading builds…</p>}
          {builds.isError && <p role="alert" className="text-sm text-semantic-danger">{builds.error.message}</p>}
          {builds.isSuccess && builds.data.pages[0]?.length === 0 && (
            <p className="text-sm text-text-secondary">No builds for this workspace.</p>
          )}
          {!!builds.data?.pages[0]?.length && (
            <ul className="divide-y divide-border-primary">
              {builds.data.pages.flat().map((item) => (
                <li key={item.id} className="space-y-3 py-3 text-sm">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0 space-y-1">
                      <a className="break-all text-text-secondary underline underline-offset-4" target="_blank" rel="noreferrer"
                        href={`https://github.com/${item.repository}/tree/${item.commit_sha}`}>
                        {item.repository} · <code className="whitespace-nowrap">{item.commit_sha.slice(0, 12)}</code>
                      </a>
                      <p className="text-xs tabular-nums text-text-secondary" aria-live="polite">
                        {buildStatus[item.status]} · Attempt {item.status === "queued" ? item.attempts + 1 : item.attempts}
                      </p>
                      {item.error && <p className="break-words text-semantic-danger">{item.error}</p>}
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {item.attempts > 0 && (
                        <Button size="sm" variant="secondary" aria-expanded={openLogs === item.id}
                          onClick={() => setOpenLogs(openLogs === item.id ? null : item.id)}>
                          {openLogs === item.id ? "Hide logs" : "View logs"}
                        </Button>
                      )}
                      {(item.status === "queued" || item.status === "running") && (
                        <Button size="sm" variant="secondary" disabled={busy} onClick={() => void act(async () => {
                          const attempt = item.status === "queued" ? item.attempts + 1 : item.attempts;
                          await extensionRequest<Build>(`${buildsPath}/${item.id}/cancel`, post({ attempt }));
                          await builds.refetch();
                        })}>Cancel build</Button>
                      )}
                      {(item.status === "failed" || item.status === "cancelled") && (
                        <Button size="sm" variant="secondary" disabled={busy} onClick={() => void act(async () => {
                          await extensionRequest<Build>(`${buildsPath}/${item.id}/retry`, post({ expected_attempt: item.attempts }));
                          await builds.refetch();
                        })}>Retry build</Button>
                      )}
                    </div>
                  </div>
                  {openLogs === item.id && (
                    <BuildAttemptLogs path={`${buildsPath}/${item.id}`} actorId={actorId} attempts={item.attempts}
                      running={item.status === "running"} />
                  )}
                </li>
              ))}
            </ul>
          )}
          {builds.hasNextPage && <Button size="sm" variant="secondary" disabled={builds.isFetching}
            onClick={() => void builds.fetchNextPage()}>Load older builds</Button>}
        </section>
      )}
      <section id="release-history" aria-label="Release history" className={panel}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-semibold">Release history</h2>
          <Button size="sm" variant="secondary" disabled={releases.isFetching} onClick={() => void releases.refetch()}>Refresh status</Button>
        </div>
        {releases.isPending && <p role="status" className="text-sm text-text-secondary">Loading submissions…</p>}
        {releases.isError && <p role="alert" className="text-sm text-semantic-danger">{releases.error.message}</p>}
        {releases.isSuccess && releases.data.pages[0]?.length === 0 && (
          <p className="text-sm text-text-secondary">No releases submitted to this workspace.</p>
        )}
        {!!releases.data?.pages[0]?.length && (
          <ul className="divide-y divide-border-primary">
            {releases.data.pages.flat().map((item) => (
              <li key={item.id} className="flex flex-wrap items-start justify-between gap-2 py-3 text-sm">
                <div className="min-w-0 space-y-1">
                  <p className="break-words font-medium">{item.version.manifest.name} {item.version.version}</p>
                  <a className="break-all text-xs text-text-secondary underline underline-offset-4" target="_blank" rel="noreferrer"
                    href={`https://github.com/${item.repository}/tree/${item.commit_sha}`}>{item.repository} · {item.commit_sha.slice(0, 12)}</a>
                  {item.build && <p className="break-all text-xs text-text-secondary">
                    {item.build.runner} · Artifact <code>{item.artifact_digest}</code>
                  </p>}
                  {item.review_note && <p className="break-words text-text-secondary">{item.review_note}</p>}
                </div>
                <p className="text-text-primary">{statusLabel[item.status]}</p>
              </li>
            ))}
          </ul>
        )}
        {releases.hasNextPage && <Button size="sm" variant="secondary" disabled={releases.isFetching}
          onClick={() => void releases.fetchNextPage()}>Load more releases</Button>}
      </section>
    </div>
  );
}

export function PublisherDashboard({ actorId, workspace }: { actorId: string; workspace: WorkspaceItem }) {
  const [publisherId, setPublisherId] = useState("");
  const [creating, setCreating] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const client = useQueryClient();
  const key = ["developer-publishers", actorId];
  const publishers = useQuery({
    queryKey: key, queryFn: () => listAll<Publisher>("/app-registry/publishers"), retry: false,
  });
  const choices = publishers.data ?? [];
  const selected = choices.find((publisher) => publisher.id === publisherId) ?? choices[0];
  const showOnboarding = creating || (publishers.isSuccess && !selected);

  async function createPublisher(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    const values = new FormData(event.currentTarget);
    try {
      const publisher = await extensionRequest<Publisher>("/app-registry/publishers", post({
        name: String(values.get("name")).trim(), slug: String(values.get("slug")).trim(),
        namespace: String(values.get("namespace")).trim(),
      }));
      client.setQueryData<Publisher[]>(key, (items) => [publisher, ...(items ?? [])]);
      setPublisherId(publisher.id);
      setCreating(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create the publisher.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="min-w-0 space-y-5">
      <header className="space-y-1">
        <h1 className="text-2xl font-semibold tracking-tight">Developer portal</h1>
        <p className="text-sm text-text-secondary">
          {centralMarketplaceEnabled ? "Submit verified releases to VOID Control." : `Review workspace · ${workspace.name}`}
        </p>
      </header>
      {publishers.isPending && <p role="status" className="text-sm text-text-secondary">Loading publishers…</p>}
      {publishers.isError && <p role="alert" className="text-sm text-semantic-danger">{publishers.error.message}</p>}
      {selected && !creating && (
        <div className="flex flex-wrap items-end gap-3">
          <label className="block min-w-0 flex-auto text-sm text-text-secondary">Publisher
            <select className={field} value={selected.id} onChange={(event) => setPublisherId(event.target.value)}>
              {choices.map((publisher) => <option key={publisher.id} value={publisher.id}>{publisher.name} · {publisher.namespace}</option>)}
            </select>
          </label>
          <Button variant="secondary" size="sm" onClick={() => setCreating(true)}>New publisher</Button>
        </div>
      )}
      {showOnboarding ? (
        <section className={panel} aria-label="Publisher onboarding">
          <h2 className="text-base font-semibold">Create a publisher</h2>
          <form onSubmit={createPublisher} className="space-y-3">
            <div className="grid gap-3 sm:grid-cols-3">
              <label className="text-sm text-text-secondary">Publisher name
                <input className={field} name="name" required maxLength={80} />
              </label>
              <label className="text-sm text-text-secondary">Publisher slug
                <input className={field} name="slug" required maxLength={40} />
              </label>
              <label className="text-sm text-text-secondary">App namespace
                <input className={field} name="namespace" required maxLength={40} />
              </label>
            </div>
            {error && <p role="alert" className="text-sm text-semantic-danger">{error}</p>}
            <div className="flex gap-2">
              {selected && <Button variant="secondary" size="sm" type="button" disabled={busy}
                onClick={() => { setCreating(false); setError(""); }}>Cancel</Button>}
              <Button size="sm" type="submit" disabled={busy}>Create publisher</Button>
            </div>
          </form>
        </section>
      ) : selected && <LinkedPublisher key={`${selected.id}:${workspace.id}`} publisher={selected} workspace={workspace} actorId={actorId} />}
    </div>
  );
}
