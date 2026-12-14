"use client";

import { useEffect, useState } from "react";
import { ApiClient } from "@/lib/api";

// A hosted poll may reuse only the exact user, workspace and filter query
// that the server just reauthorized. A missing page is never an empty success.
export async function readLatticePage<T extends { revision?: string }>(
  url: string,
  previous: T | undefined,
  signal: AbortSignal,
): Promise<T> {
  const suffix = previous?.revision ? "&since=" + previous.revision : "";
  const response = await ApiClient.request<T | { unchanged: true }>(
    url + suffix,
    { cache: "no-store", signal },
  );
  if (!response.data)
    throw new Error(response.error?.message || "Graph unavailable");
  if ("unchanged" in response.data) {
    if (!previous?.revision) throw new Error("Missing graph revision");
    return previous;
  }
  return response.data;
}

// Watch only a fingerprint of the current authorized page. Always read through
// the normal query on changes to avoid overwriting a concurrent local edit.
export function useLiveLattice(
  url: string,
  watch: string | undefined,
  refresh: () => Promise<unknown>,
) {
  const [fallback, setFallback] = useState(false);
  useEffect(() => {
    if (!watch) return;
    const controller = new AbortController();
    const signal = controller.signal;
    async function listen() {
      while (!signal.aborted) {
        const result = await ApiClient.request<{ unchanged?: boolean }>(
          url + "&since=" + watch,
          { signal, cache: "no-store" },
        );
        if (signal.aborted) return;
        setFallback(!result.success);
        if (result.data?.unchanged) continue;
        await refresh();
        if (signal.aborted) return;
        if (!result.success)
          await new Promise((resolve) => setTimeout(resolve, 5000));
      }
    }
    void listen();
    return () => controller.abort();
  }, [url, watch, refresh]);
  return !!watch && !fallback;
}
