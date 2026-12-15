import { LatticeDemo } from "@/components/public/lattice-demo";
import type { Metadata } from "next";
import { Box, FileText, GitBranch, Layers3 } from "lucide-react";
import { DashboardPreview } from "@/components/public/dashboard-preview";
import { Journey, SourceMap } from "@/components/public/journey";
import { Continuum } from "@/components/public/continuum";
import { WorkspaceArt } from "@/components/public/threads";
import { NextPaths } from "@/components/public/sections";
import { PublicShell, SiteLink } from "@/components/public/shell";

export const metadata: Metadata = {
  title: { absolute: "VOID — The programmable workspace" },
  description:
    "Plan projects, keep research, install reviewed applications, and connect authorized AI agents inside one workspace.",
  alternates: { canonical: "/" },
};

const surfaces = [
  {
    id: "planning",
    icon: Layers3,
    title: "Projects and tasks",
    body: "Give ongoing work a home. Track deadlines, relations, and the next action.",
  },
  {
    id: "ingestion",
    icon: FileText,
    title: "Research and competitions",
    body: "Keep the evidence, briefs, and submission work beside the plans they inform.",
  },
  {
    id: "workspace-os",
    icon: Box,
    title: "Apps and agents",
    body: "Add the tools you need and grant controlled access to the people and software that use them.",
  },
];

export default function HomePage() {
  return (
    <PublicShell>
      <section className="vp-bound horizon">
        <div className="horizon-copy">
          <a href="/docs/human/changelog" className="release-link">
            <span>New</span> Build apps with the VOID SDK{" "}
            <span aria-hidden>↗</span>
          </a>
          <h1>
            Your work,
            <br />
            <span>connected.</span>
          </h1>
          <p>
            Plan projects, map relationships with Lattice, and ask AI questions
            it can answer with sources. All in a workspace you can extend with
            your own apps.
          </p>
          <div className="vp-actions">
            <SiteLink href="/register" strong>
              Get started
            </SiteLink>
            <SiteLink href="#preview">Try the dashboard</SiteLink>
          </div>
        </div>
        <Continuum />
      </section>
      <section
        className="vp-bound hands-on"
        id="preview"
        aria-label="Interactive dashboard preview"
      >
        <div className="demo-caption">
          <span>Workspace preview</span>
          <span>Interactive demo · Sample data</span>
        </div>
        <DashboardPreview />
      </section>
      <section
        className="vp-bound vp-section vp-platform"
        id="platform"
        aria-labelledby="platform-title"
      >
        <div className="vp-section-head" id="capabilities">
          <p className="vp-overline">THE WORKSPACE</p>
          <h2 id="platform-title">From a first idea to a working app.</h2>
        </div>
        <div className="vp-surface-grid">
          {surfaces.map(({ id, icon: Icon, title, body }) => (
            <article key={title} id={id}>
              <WorkspaceArt id={id} />
              <Icon size={21} aria-hidden />
              <h3>{title}</h3>
              <p>{body}</p>
            </article>
          ))}
        </div>
        <SiteLink href="/features">Explore all features</SiteLink>
      </section>
      <section className="vp-bound vp-section vp-split lattice-story">
        <div>
          <p className="vp-overline">VOID LATTICE</p>
          <h2>See why the work matters.</h2>
          <p>
            Trace a task back to the interviews that shaped it. Select a node in
            this example to follow the links between a project, a document and
            an app record.
          </p>
          <SiteLink href="/docs/human/lattice">Explore Lattice</SiteLink>
        </div>
        <LatticeDemo />
      </section>
      <section className="vp-dark" id="market">
        <div className="vp-bound vp-section vp-split">
          <div>
            <p className="vp-overline">APPLICATIONS</p>
            <h2>Choose what your workspace can do.</h2>
            <p>
              Market brings reviewed releases into VOID. A manager sees what
              each app requests before it can run in the workspace.
            </p>
            <SiteLink href="/marketplace">Explore Marketplace</SiteLink>
          </div>
          <Journey kind="install" />
        </div>
      </section>
      <section className="vp-bound vp-section vp-build" id="developers">
        <div className="vp-section-head">
          <p className="vp-overline">FOR DEVELOPERS</p>
          <h2>Ship a VOID app from your own repository.</h2>
        </div>
        <p className="vp-lede">
          Start with React or vanilla TypeScript. Preview your app in a private
          live session, then submit a verified build to VOID Control for review.
        </p>
        <pre className="start-command">
          <code>npm create void-app@latest my-app</code>
        </pre>
        <Journey kind="publish" />
        <SiteLink href="/developers">Start building</SiteLink>
      </section>
      <section className="vp-dark" id="agents">
        <div className="vp-bound vp-section vp-split vp-intelligence">
          <div id="agent">
            <p className="vp-overline">INTELLIGENCE</p>
            <h2>Follow an answer back to its source.</h2>
            <p>
              Apps can declare which records are eligible for retrieval. VOID
              checks current access, then cites the records used to answer.
            </p>
            <SiteLink href="/docs/human/intelligence">
              How citations work
            </SiteLink>
          </div>
          <SourceMap />
          <div className="vp-agent-rail">
            <GitBranch size={21} aria-hidden />
            <div>
              <h3>Connect an external agent over MCP.</h3>
              <p>
                Discover available workspace capabilities and authorize the
                client with scoped access.
              </p>
            </div>
            <SiteLink href="/docs/human/mcp">Connect an MCP client</SiteLink>
          </div>
        </div>
      </section>
      <section className="vp-bound vp-section vp-orbit">
        <div className="vp-section-head">
          <p className="vp-overline">ORBIT APPLICATIONS</p>
          <h2>Built with the same contracts.</h2>
        </div>
        <div className="vp-orbit-list">
          <article>
            <h3>ORBIT Canvas</h3>
            <p>Workspace and project whiteboards.</p>
          </article>
          <article>
            <h3>ORBIT Snippets</h3>
            <p>A library for reusable text, commands, and code.</p>
          </article>
          <article>
            <h3>ORBIT Repository</h3>
            <p>
              A manually curated repository catalogue and project references.
            </p>
          </article>
        </div>
        <p className="vp-note">
          Availability depends on the releases approved in Market.
        </p>
        <SiteLink href="/docs/human/architecture">
          Read the platform architecture
        </SiteLink>
      </section>
      <NextPaths />
      <section className="vp-bound vp-final">
        <h2>Start with one workspace.</h2>
        <SiteLink href="/register" strong>
          Create a workspace
        </SiteLink>
      </section>
    </PublicShell>
  );
}
