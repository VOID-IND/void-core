import { PublicShell, SiteLink } from "@/components/public/shell";
import { Intro } from "@/components/public/sections";
import { FeatureIndex } from "./feature-index";

export const metadata = {
  title: "Features",
  alternates: { canonical: "/features" },
};

export default function Features() {
  return (
    <PublicShell>
      <Intro label="FEATURES" title="Inside the workspace.">
        <p>
          Start with a project, trace a decision back to its source or build a
          tool your team can install. Explore what you can do in VOID.
        </p>
      </Intro>
      <FeatureIndex />
      <section className="vp-bound vp-final">
        <h2>Make it yours.</h2>
        <SiteLink strong href="/register">
          Create a workspace
        </SiteLink>
      </section>
    </PublicShell>
  );
}
