import type { Metadata } from "next";
import { Journey } from "@/components/public/journey";
import { Intro, NextPaths } from "@/components/public/sections";
import { PublicShell, SiteLink } from "@/components/public/shell";

export const metadata: Metadata = {
  title: "Build on VOID", description: "Build independent application modules using the VOID Development Kit and workspace contracts.",
  alternates: { canonical: "/developers" },
};

export default function Developers() {
  return <PublicShell>
    <Intro label="DEVELOPERS" title="Give your application a workspace.">
      <p>Build and version an app independently, describe its capabilities in a manifest, and submit a reproducible package to Market.</p>
      <div className="vp-actions"><SiteLink href="/docs/human/vdk" strong>VDK quickstart</SiteLink><SiteLink href="/docs/agents">Agent Docs</SiteLink></div>
    </Intro>
    <section className="vp-dark"><div className="vp-bound vp-section">
      <h2>From source to a reviewed release.</h2><Journey kind="publish" />
      <SiteLink href="/docs/human/publishing">Publishing guide</SiteLink>
    </div></section>
    <NextPaths />
  </PublicShell>;
}
