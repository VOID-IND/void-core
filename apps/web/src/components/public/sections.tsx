import { LineStudy } from "./line-study";
import type { ReactNode } from "react";
import { SiteLink } from "./shell";

export function Intro({ label, title, children }: { label: string; title: string; children: ReactNode }) {
  return <section className="vp-bound vp-intro"><LineStudy label={label}/>
    <p className="vp-overline">{label}</p><h1>{title}</h1><div className="vp-intro-copy">{children}</div>
  </section>;
}

export function NextPaths() {
  return <section className="vp-bound vp-next">
    <h2>Where do you want to start?</h2>
    <div className="vp-paths">
      <div><h3>Use VOID</h3><p>Set up a workspace and add what you need.</p><SiteLink href="/docs/human/quickstart">Workspace quickstart</SiteLink></div>
      <div><h3>Build an app</h3><p>Declare a module, package it, and send it for review.</p><SiteLink href="/docs/human/vdk">SDK quickstart</SiteLink></div>
      <div><h3>Connect an agent</h3><p>Authorize a remote client for a workspace.</p><SiteLink href="/docs/human/mcp">MCP guide</SiteLink></div>
    </div>
  </section>;
}
