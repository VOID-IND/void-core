import type { Metadata } from "next";
import { Journey } from "@/components/public/journey";
import { Intro } from "@/components/public/sections";
import { PublicShell, SiteLink } from "@/components/public/shell";

export const metadata: Metadata = {
  title: "About VOID", description: "Why VOID connects work, evidence, and software within a workspace boundary.",
  alternates: { canonical: "/about" },
};

export default function About() {
  return <PublicShell>
    <Intro label="ABOUT VOID" title="Work has a context. Keep it close.">
      <p>The project plan, its research, the people working on it, and the tools they use belong together. VOID is built around that idea.</p>
    </Intro>
    <section className="vp-dark"><div className="vp-bound vp-section vp-split vp-about-story">
      <div><p className="vp-overline">THE PRODUCT</p><h2>The workspace is the starting point.</h2></div>
      <div><p>VOID began with projects, competitions, research, and tasks. As the workspace grew, independent apps became a way to add new surfaces without making every team use the same tools.</p>
        <p>Workspace permissions shape what people, apps, and agents can do. Releases are verified, scopes are visible, and links to source records can be followed.</p></div>
    </div></section>
    <section className="vp-bound vp-section">
      <div className="vp-section-head"><p className="vp-overline">THE PLATFORM</p><h2>Separate ownership. Shared contracts.</h2></div>
      <Journey kind="platform" />
      <p className="vp-lede">Applications can have their own repositories and release cycles. The host, storage, and permission checks give them a predictable place to run.</p>
      <SiteLink href="/docs/human/architecture">Explore the architecture</SiteLink>
    </section>
  </PublicShell>;
}
