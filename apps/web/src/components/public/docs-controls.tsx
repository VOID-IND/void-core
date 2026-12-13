"use client";

import Link from "next/link";
import { Check, Copy, Search } from "lucide-react";
import { useId, useMemo, useState } from "react";

export type SearchEntry = { title: string; summary: string; group: string; href: string; keywords: string };

export function DocsSearch({ entries }: { entries: SearchEntry[] }) {
  const [query, setQuery] = useState("");
  const id = useId();
  const matches = useMemo(() => {
    const tokens = query.toLowerCase().trim().split(/\s+/).filter(Boolean);
    if (!tokens.length) return [];
    return entries.filter(entry => {
      const text = `${entry.title} ${entry.summary} ${entry.group} ${entry.keywords}`.toLowerCase();
      return tokens.every(term => text.includes(term));
    }).slice(0, 8);
  }, [entries, query]);
  return <search className="vp-search">
    <label className="vp-search-input"><Search size={18} aria-hidden /><span className="vp-sr">Search documentation</span>
      <input type="search" name="query" autoComplete="off" value={query} aria-controls={id} placeholder="Search documentation…"
        onChange={event => setQuery(event.target.value)} />
    </label>
    <div id={id}>
      {query.trim().length > 0 && <>
        <p className="vp-sr" aria-live="polite">{matches.length ? `${matches.length} results` : "No results"}</p>
        {matches.length > 0 ? <ul className="vp-search-results">{matches.map(item =>
          <li key={item.href}><Link href={item.href} onClick={() => setQuery("")}><strong>{item.title}</strong><span>{item.group} · {item.summary}</span></Link></li>
        )}</ul> : <p className="vp-search-empty">No matching pages. Try “manifest”, “MCP”, or “publish”.</p>}
      </>}
    </div>
  </search>;
}

export function CopyButton({ value, label = "Copy" }: { value: string; label?: string }) {
  const [status, setStatus] = useState<"ready" | "copied" | "error">("ready");
  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setStatus("copied");
    } catch {
      setStatus("error");
    }
  }
  return <button className="vp-copy" type="button" onClick={copy} aria-live="polite">
    {status === "copied" ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}
    {status === "copied" ? "Copied" : status === "error" ? "Copy unavailable" : label}
  </button>;
}

export function CommandVariants({ variants }: { variants: { label: string; value: string }[] }) {
  const [selected, setSelected] = useState(0);
  const id = useId();
  const current = variants[selected];
  return <div className="vp-code">
    <div>
      <fieldset className="vp-command-variants">
        <legend className="vp-sr">Operating system</legend>
        {variants.map((variant, index) => <label key={variant.label}>
          <input className="vp-sr" type="radio" name={id} value={index} checked={selected === index}
            onChange={() => setSelected(index)} />
          <span>{variant.label}</span>
        </label>)}
      </fieldset>
      <CopyButton key={current.label} value={current.value} />
    </div>
    <pre tabIndex={0}><code>{current.value}</code></pre>
  </div>;
}
