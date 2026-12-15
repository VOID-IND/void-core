import { PublicShell, SiteLink } from "@/components/public/shell";

export const metadata = {
  title: "Terms & Conditions",
  alternates: { canonical: "/terms" },
};

export default function Policy() {
  return (
    <PublicShell>
      <article className="vp-bound policy">
        <p className="vp-overline">VOID / LEGAL</p>
        <h1>Terms &amp; Conditions</h1>
        <section className="space-y-1.5">
          <h2 className="text-xs font-semibold text-white">
            1. Acceptable Use
          </h2>
          <p>
            You are responsible for the content, project documentation, and
            external URLs you submit into VOID. Do not use URL ingestion to
            probe internal networks or unauthorized endpoints.
          </p>
        </section>
        <section className="space-y-1.5">
          <h2 className="text-xs font-semibold text-white">
            2. Workspace Ownership &amp; Access
          </h2>
          <p>
            Workspace owners control member invitations, private identities, and
            resource-level viewer/editor/maintainer grants.
          </p>
        </section>
        <section className="space-y-1.5">
          <h2 className="text-xs font-semibold text-white">
            3. Service Availability
          </h2>
          <p>
            VOID is provided as-is for personal and team productivity, hackathon
            tracking, and project documentation. Always maintain external
            backups of critical repositories and submissions.
          </p>
        </section>
        <section className="space-y-1.5">
          <h2 className="text-xs font-semibold text-white">4. Contact</h2>
          <p>
            Questions regarding these terms can be directed to{" "}
            <a
              href="mailto:rijurajdatta8@gmail.com"
              className="text-white underline"
            >
              rijurajdatta8@gmail.com
            </a>
            .
          </p>
        </section>
        <SiteLink href="/privacy">Privacy policy</SiteLink>
      </article>
    </PublicShell>
  );
}
