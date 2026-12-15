import { PublicShell, SiteLink } from "@/components/public/shell";

export const metadata = {
  title: "Privacy Policy",
  alternates: { canonical: "/privacy" },
};

export default function Policy() {
  return (
    <PublicShell>
      <article className="vp-bound policy">
        <p className="vp-overline">VOID / LEGAL</p>
        <h1>Privacy Policy</h1>
        <section className="space-y-1.5">
          <h2 className="text-xs font-semibold text-white">1. Data We Store</h2>
          <p>
            VOID stores the account, profile, workspace, project, task,
            competition, sticky note, research, chat, application, and
            scheduling data you explicitly create or authorize inside your
            workspaces.
          </p>
        </section>
        <section className="space-y-1.5">
          <h2 className="text-xs font-semibold text-white">
            2. Multi-Tenant &amp; CapBAC Isolation
          </h2>
          <p>
            Workspace data is strictly isolated per tenant and filtered by
            Capability-Based Access Control. Invited members cannot view
            projects, tasks, or competitions unless explicitly granted access.
          </p>
        </section>
        <section className="space-y-1.5">
          <h2 className="text-xs font-semibold text-white">
            3. Local Chat Storage &amp; AI
          </h2>
          <p>
            Void Agent chat histories are stored locally in your browser&apos;s{" "}
            <code className="font-mono text-white">localStorage</code> and can
            be deleted at any time. When using Gemini models, only the prompt
            and selected authorized RAG context are sent for generation.
          </p>
        </section>
        <section>
          <h2>4. Applications and browser storage</h2>
          <p>
            Dashboard tabs are stored in this browser session by workspace.
            Installed apps use workspace storage under the permissions granted
            at installation. An app can declare records for Lattice or AI
            retrieval. Access depends on installation status, consent and your
            permissions. Live development sessions use separate records.
          </p>
        </section>
        <section className="space-y-1.5">
          <h2 className="text-xs font-semibold text-white">5. Contact</h2>
          <p>
            For privacy or data removal inquiries, email{" "}
            <a
              href="mailto:rijurajdatta8@gmail.com"
              className="text-white underline"
            >
              rijurajdatta8@gmail.com
            </a>
            .
          </p>
        </section>
        <SiteLink href="/terms">Terms and conditions</SiteLink>
      </article>
    </PublicShell>
  );
}
