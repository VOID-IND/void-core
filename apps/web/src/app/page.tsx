import type { Metadata } from "next";
import { Box, FileText, GitBranch, Layers3 } from "lucide-react";
import { DashboardPreview } from "@/components/public/dashboard-preview";
import { Journey, SourceMap } from "@/components/public/journey";
import { Threads, WorkspaceArt } from "@/components/public/threads";
import { NextPaths } from "@/components/public/sections";
import { PublicShell, SiteLink } from "@/components/public/shell";

export const metadata: Metadata = {
  title: { absolute: "VOID — The programmable workspace" },
  description: "Plan projects, keep research, install reviewed applications, and connect authorized AI agents inside one workspace.",
  alternates: { canonical: "/" },
};

const surfaces = [
  { id: "planning", icon: Layers3, title: "Projects and tasks", body: "Give ongoing work a home. Track deadlines, relations, and the next action." },
  { id: "ingestion", icon: FileText, title: "Research and competitions", body: "Keep the evidence, briefs, and submission work beside the plans they inform." },
  { id: "workspace-os", icon: Box, title: "Apps and agents", body: "Add the tools you need and grant controlled access to the people and software that use them." },
];

export default function HomePage() {
  return <PublicShell>
    <section className="vp-bound vp-hero">
      <div className="vp-hero-copy">
        <p className="vp-overline"><span className="vp-dot" /> The programmable workspace</p>
        <h1>A workspace you can build on<span>.</span></h1>
        <p>Bring projects, research, and deadlines together. Extend your workspace with apps and AI agents.</p>
        <div className="vp-actions"><SiteLink href="/register" strong>Create a workspace</SiteLink><SiteLink href="/docs">Read the docs</SiteLink></div>
      </div>
      <Threads />
      <DashboardPreview />
    </section>
    <section className="vp-bound vp-section vp-platform" id="platform" aria-labelledby="platform-title">
      <div className="vp-section-head" id="capabilities"><p className="vp-overline">THE WORKSPACE</p><h2 id="platform-title">Keep the work and its context together.</h2></div>
      <div className="vp-surface-grid">{surfaces.map(({ id, icon: Icon, title, body }) =>
        <article key={title} id={id}><WorkspaceArt id={id}/><Icon size={21} aria-hidden /><h3>{title}</h3><p>{body}</p></article>)}</div>
    </section>
    <section className="vp-dark" id="market">
      <div className="vp-bound vp-section vp-split">
        <div><p className="vp-overline">APPLICATIONS</p><h2>Choose what your workspace can do.</h2>
          <p>Market brings reviewed releases into VOID. A manager sees what each app requests before it can run in the workspace.</p>
          <SiteLink href="/marketplace">Explore Marketplace</SiteLink></div>
        <Journey kind="install" />
      </div>
    </section>
    <section className="vp-bound vp-section vp-build" id="developers">
      <div className="vp-section-head"><p className="vp-overline">FOR DEVELOPERS</p><h2>Ship a VOID app from your own repository.</h2></div>
      <p className="vp-lede">The VDK packages your manifest, module descriptions, and storage schemas. A verified release goes through review before it can appear in Market.</p>
      <Journey kind="publish" />
      <SiteLink href="/developers">Start building</SiteLink>
    </section>
    <section className="vp-dark" id="agents">
      <div className="vp-bound vp-section vp-split vp-intelligence">
        <div id="agent"><p className="vp-overline">INTELLIGENCE</p><h2>Follow an answer back to its source.</h2>
          <p>Apps can declare which records are eligible for retrieval. VOID checks current access, then cites the records used to answer.</p>
          <SiteLink href="/docs/human/intelligence">How citations work</SiteLink></div>
        <SourceMap />
        <div className="vp-agent-rail"><GitBranch size={21} aria-hidden /><div><h3>Connect an external agent over MCP.</h3><p>Discover available workspace capabilities and authorize the client with scoped access.</p></div><SiteLink href="/docs/human/mcp">Connect an MCP client</SiteLink></div>
      </div>
    </section>
    <section className="vp-bound vp-section vp-orbit">
      <div className="vp-section-head"><p className="vp-overline">ORBIT APPLICATIONS</p><h2>Built with the same contracts.</h2></div>
      <div className="vp-orbit-list">
        <article><h3>ORBIT Canvas</h3><p>Workspace and project whiteboards.</p></article>
        <article><h3>ORBIT Snippets</h3><p>A library for reusable text, commands, and code.</p></article>
        <article><h3>ORBIT Repository</h3><p>A manually curated repository catalogue and project references.</p></article>
      </div>
      <p className="vp-note">Availability depends on the releases approved in Market.</p>
      <SiteLink href="/docs/human/architecture">Read the platform architecture</SiteLink>
    </section>
    <NextPaths />
    <section className="vp-bound vp-final"><h2>Start with one workspace.</h2><SiteLink href="/register" strong>Create a workspace</SiteLink></section>
  </PublicShell>;
}
