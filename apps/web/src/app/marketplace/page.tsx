import type { Metadata } from "next";
import { Journey } from "@/components/public/journey";
import { Intro } from "@/components/public/sections";
import { PublicShell, SiteLink } from "@/components/public/shell";

export const metadata: Metadata = {
  title: "VOID Marketplace", description: "Discover reviewed applications, workspace consent and installation controls in VOID Market.",
  alternates: { canonical: "/marketplace" },
};

export default function Marketplace() {
  return <PublicShell>
    <Intro label="MARKETPLACE" title="Add the tools your work calls for.">
      <p>Open Market inside a workspace to browse available releases. Each listing describes what it adds and the permissions it asks for.</p>
      <div className="vp-actions"><SiteLink href="/dashboard/market" strong>Open workspace Market</SiteLink><SiteLink href="/docs/human/marketplace">Installation guide</SiteLink></div>
    </Intro>
    <section className="vp-dark"><div className="vp-bound vp-section">
      <h2>Every installation is a workspace decision.</h2><Journey kind="install" />
      <p>Managers control installation, updates, and access from My Apps.</p>
    </div></section>
    <section className="vp-bound vp-section"><h2>Building an application?</h2><p className="vp-lede">Use the Developer Portal to link the source repository and submit a verified release.</p><SiteLink href="/docs/human/publishing">Read the publishing guide</SiteLink></section>
  </PublicShell>;
}
