"use client";

import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useWorkspace } from "@/components/providers/workspace-provider";
import { useLiveLattice, readLatticePage } from "./use-live-lattice";
import { ApiClient } from "@/lib/api";

type Entry = { id: string; title: string; editable: boolean };
type Page = {
  watch?: string;
  revision?: string;
  nodes: Entry[];
  edges: { source: string; target: string; port: string }[];
  next_cursor: string | null;
};

function usePage(workspace: string, params: URLSearchParams) {
  const { user } = useWorkspace();
  const url = "/lattice/" + workspace + "?" + params.toString();
  const result = useQuery<Page>({
    queryKey: ["lattice-links", user?.id, url],
    gcTime: 0,
    retry: false,
    refetchInterval: params.has("focus") ? 45000 : 15000,
    queryFn: ({ client, queryKey, signal }) =>
      readLatticePage<Page>(url, client.getQueryData<Page>(queryKey), signal),
  });
  useLiveLattice(
    url,
    params.has("focus") && !result.isError ? result.data?.watch : undefined,
    result.refetch,
  );
  return result;
}

export function EndpointPicker({
  workspace,
  kind,
  source,
  value,
  onChange,
}: {
  workspace: string;
  kind: string;
  source: string;
  value: string;
  onChange: (id: string) => void;
}) {
  const [search, setSearch] = useState("");
  const [term, setTerm] = useState("");
  const [history, setHistory] = useState<string[]>([]);
  useEffect(() => {
    const timer = setTimeout(() => {
      setTerm(search);
      setHistory([]);
    }, 250);
    return () => clearTimeout(timer);
  }, [search]);
  const params = new URLSearchParams({ search: term, limit: "40" });
  if (kind) params.set("kind", kind);
  if (history.length) params.set("after", history[history.length - 1]);
  const page = usePage(workspace, params);
  const next = page.data?.next_cursor;
  const options = page.isError
    ? []
    : (page.data?.nodes ?? []).filter((n) => n.id !== source);
  const index = options.findIndex((n) => n.id === value);
  return (
    <div className="flex flex-wrap items-center gap-2 my-2">
      <input
        className="w-full rounded-lg border border-border-primary bg-canvas p-2"
        aria-label="Search destinations"
        maxLength={120}
        value={search}
        placeholder="Search all destinations"
        onChange={(e) => {
          setSearch(e.target.value);
          onChange("");
        }}
      />
      <select
        className="w-full rounded-lg border border-border-primary bg-canvas p-2"
        aria-label="Destination"
        value={value ? index : ""}
        onChange={(e) =>
          onChange(e.target.selectedOptions[0]?.dataset.id ?? "")
        }
      >
        <option value="">
          {page.isError
            ? "Unavailable"
            : page.isLoading
              ? "Loading…"
              : "Choose destination"}
        </option>
        {options.map((n, i) => (
          <option value={i} data-id={n.id} key={n.id}>
            {n.title}
          </option>
        ))}
        {value && index === -1 && (
          <option value={-1} data-id={value}>
            Selected graph destination
          </option>
        )}
      </select>
      {!!history.length && (
        <button
          onClick={() => {
            onChange("");
            setHistory(history.slice(0, -1));
          }}
        >
          Previous destinations
        </button>
      )}
      {next && (
        <button
          onClick={() => {
            onChange("");
            setHistory([...history, next]);
          }}
        >
          More destinations
        </button>
      )}
    </div>
  );
}

export function RecordLinks({
  workspace,
  id,
}: {
  workspace: string;
  id: string;
}) {
  const graph = usePage(
    workspace,
    new URLSearchParams({ focus: id, limit: "8" }),
  );
  const [kind, setKind] = useState("project");
  const [target, setTarget] = useState("");
  const [message, setMessage] = useState("");
  const [pending, setPending] = useState(false);
  const node = graph.data?.nodes.find((n) => n.id === id);
  if (!node || graph.isError) return null;
  const port = "references_" + kind;
  const previous = graph.data?.edges.find(
    (e) => e.source === id && e.port === port,
  )?.target;
  async function save(next: string | null) {
    setPending(true);
    try {
      const result = await ApiClient.request("/lattice/" + workspace, {
        method: "POST",
        body: JSON.stringify({
          source: id,
          port,
          target: next,
          previous: previous ?? null,
        }),
      });
      setMessage(
        result.success
          ? "Reference saved."
          : result.error?.message || "Unable to save reference.",
      );
      setTarget("");
      await graph.refetch();
    } finally {
      setPending(false);
    }
  }
  return (
    <details className="relative text-xs">
      <summary className="cursor-pointer px-3 py-2">Lattice</summary>
      <div className="absolute left-0 top-full w-72 max-w-[82vw] rounded-xl border border-border-primary bg-surface-primary shadow-xl p-4 space-y-3">
        <a
          className="underline"
          href={"/dashboard/lattice?focus=" + id}
          target="_blank"
          rel="noreferrer"
        >
          Open in Lattice ↗
        </a>
        {graph.data?.edges.map((edge) => (
          <p key={edge.port}>
            {edge.port.replaceAll("_", " ")} ·{" "}
            {graph.data?.nodes.find((n) => n.id === edge.target)?.title}
          </p>
        ))}
        {node.editable && (
          <fieldset disabled={pending}>
            <select
              aria-label="Reference type"
              className="bg-canvas p-2 rounded-lg"
              value={kind}
              onChange={(e) => {
                setKind(e.target.value);
                setTarget("");
                setMessage("");
              }}
            >
              <option value="project">Project</option>
              <option value="research">Research</option>
            </select>
            <EndpointPicker
              key={kind}
              workspace={workspace}
              kind={kind}
              source={id}
              value={target}
              onChange={setTarget}
            />
            <button
              className="bg-white text-black rounded-lg p-2 disabled:opacity-40"
              disabled={!target || target === previous}
              onClick={() => save(target)}
            >
              {previous ? "Reconnect" : "Connect"}
            </button>
            {previous && (
              <button className="ml-3" onClick={() => save(null)}>
                Disconnect
              </button>
            )}
          </fieldset>
        )}
        <p role="status">{message}</p>
      </div>
    </details>
  );
}
