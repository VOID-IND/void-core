"use client";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ApiClient } from "@/lib/api";
import { EndpointPicker } from "@/components/extensions/lattice-links";

type Point = { x: number; y: number };
type Settings = {
  layout: Record<string, Point>;
  kind: string;
  zoom: number;
  search: string;
  anchor: string | null;
  after: string | null;
  scroll: Point;
};
type Saved = { name: string; revision: number; settings: Settings };

async function read<T>(url: string, init: RequestInit = {}) {
  const response = await ApiClient.request<T>(url, {
    ...init,
    cache: "no-store",
  });
  if (!response.data)
    throw new Error(response.error?.message || "Request failed");
  return response.data;
}

export function PersonalViews({
  scope,
  url,
  snapshot,
  restore,
}: {
  scope: string;
  url: string;
  snapshot: () => Settings;
  restore: (settings: Settings) => void;
}) {
  const [name, setName] = useState("");
  const [pending, setPending] = useState(false);
  const [notice, report] = useState("");
  const views = useQuery({
    queryKey: [scope, "views"],
    gcTime: 0,
    retry: false,
    refetchOnWindowFocus: false,
    queryFn: () => read<Saved[]>(url),
  });
  const existing = views.data?.find((v) => v.name === name.trim());
  async function change(remove?: Saved) {
    if (remove && !window.confirm("Delete view “" + remove.name + "”?")) return;
    setPending(true);
    try {
      if (remove)
        await read(
          url +
            "?" +
            new URLSearchParams({
              name: remove.name,
              revision: String(remove.revision),
            }),
          { method: "DELETE" },
        );
      else
        await read(url, {
          method: "PUT",
          body: JSON.stringify({
            name: name.trim(),
            revision: existing?.revision ?? 0,
            settings: snapshot(),
          }),
        });
      setName("");
      report(remove ? "View deleted." : "View saved.");
    } catch (e) {
      report(e instanceof Error ? e.message : "Unable to save view.");
    } finally {
      await views.refetch();
      setPending(false);
    }
  }
  return (
    <details className="lt-views">
      <summary>My views</summary>
      <form
        className="lt-tools"
        onSubmit={(e) => {
          e.preventDefault();
          void change();
        }}
      >
        <input
          aria-label="View name"
          placeholder="Name this view"
          maxLength={60}
          value={name}
          onChange={(e) => {
            report("");
            setName(e.target.value);
          }}
        />
        <button
          disabled={pending || !views.data || views.isError || !name.trim()}
        >
          {existing ? "Replace view" : "Save named view"}
        </button>
      </form>
      <p role="status">{views.isError ? "Views unavailable." : notice}</p>
      {!views.isError &&
        views.data?.map((v) => (
          <div className="lt-tools" key={v.name}>
            <button onClick={() => restore(v.settings)}>{v.name}</button>
            <button
              disabled={pending}
              aria-label={"Delete " + v.name}
              onClick={() => change(v)}
            >
              Delete
            </button>
          </div>
        ))}
    </details>
  );
}

type Route = {
  nodes: { id: string; via: string | null; title: string }[];
  truncated: boolean;
};
export function Trace({
  workspace,
  scope,
  start,
}: {
  workspace: string;
  scope: string;
  start: string;
}) {
  const [end, setEnd] = useState("");
  const [direction, setDirection] = useState("either");
  const params = new URLSearchParams({ start, end, direction, depth: "8" });
  const route = useQuery({
    queryKey: [scope, "trace", params.toString()],
    enabled: !!end,
    retry: false,
    gcTime: 0,
    refetchInterval: 15000,
    queryFn: () => read<Route>("/lattice/" + workspace + "/path?" + params),
  });
  return (
    <>
      <select
        aria-label="Trace direction"
        value={direction}
        onChange={(e) => setDirection(e.target.value)}
      >
        <option value="either">Either direction</option>
        <option value="incoming">Incoming only</option>
        <option value="outgoing">Outgoing only</option>
      </select>
      <EndpointPicker
        workspace={workspace}
        source={start}
        kind=""
        value={end}
        onChange={setEnd}
      />
      <div aria-live="polite">
        {end &&
          (route.isError ? (
            "Path unavailable"
          ) : !route.data ? (
            "Tracing…"
          ) : route.data.truncated ? (
            "Search limit reached. Try a closer destination."
          ) : !route.data.nodes.length ? (
            "No visible path within eight hops."
          ) : (
            <ol aria-label="Path across pages">
              {route.data.nodes.map((n) => (
                <li key={n.id}>
                  {n.via && <p>{n.via.replaceAll("_", " ")}</p>}
                  <a
                    className="underline"
                    href={"/dashboard/lattice?focus=" + n.id}
                  >
                    {n.title}
                  </a>
                </li>
              ))}
            </ol>
          ))}
      </div>
    </>
  );
}
