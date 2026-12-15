# Public website and documentation

Next.js App Router renders public pages independently of the signed-in dashboard. `components/public` owns the shell, CSS, diagrams and interactive documentation controls. Public CSS is scoped to the public wrapper. The redesign adds no runtime package dependencies and uses no new backend or paid infrastructure.

## Routes

- `/`, `/about`, `/developers`, `/marketplace`, `/features`, `/privacy` and `/terms` are statically rendered. The marketplace page links into the existing authenticated catalog.
- `/docs` introduces Human and Agent Docs. `/docs/human` and `/docs/agents` group existing public contracts by audience. Child slugs render reviewed guides and prompts.
- `/docs/raw/{mode}/{slug}`, `/llms.txt`, `/llms-full.txt`, and `/docs/agents/context.md?pack=builder` serialize the same allowlisted public content.
- `/docs/spec/manifest.json` exposes only the public VDK manifest schema. Sitemap and robots rules separate public discovery from workspace and authentication surfaces.

## Content and controls

Review `apps/web/src/lib/public/content.ts` as public material. Keep search and Markdown exports generated from that module. Never import internal architecture, repository files, operational credentials, or user content into the public corpus. Interactive search runs locally over a bounded index. Code snippets and context are copied with the browser clipboard API and downloadable as Markdown. Validate links and supported command syntax against the actual platform.

The homepage dashboard, access graph and release walkthroughs use component-local state and fixed example data. They do not read workspace records, request credentials, install software or send queries. Reloading resets the demo. Keep them independent of authenticated layouts and data hooks. The shared shell and public articles remain server-rendered with small client controls for interactions.

## Local verification

From VOID Core, install locked dependencies with `pnpm install --frozen-lockfile` if needed. Run `pnpm --filter @void/web exec next dev --hostname 127.0.0.1 --port 3137` or build and start using the workspace web scripts. Run `node apps/web/tests/public-docs-smoke.mjs` while the local instance is running. The smoke checks public routes, auth entry points, Markdown allowlisting, schema, social image and crawling metadata. Review the site at desktop, tablet and phone widths with keyboard and reduced motion. Prefer a production-mode local build for performance timing and record the browser and throttling settings.

The security model continues to rely on the existing backend for protected routes. Robots rules only guide crawlers. Private repository self-service is described as configuration-dependent.

## December 2026 web design

Public pages share the shell, local WebP sculpture and SVG contour illustrations. The dashboard and Lattice examples use fixed data. The searchable directory reads reviewed feature descriptions from `src/lib/public/features.ts`. Public articles and agent exports continue to share `src/lib/public/content.ts`. Keep the existing `/docs/human/vdk` link stable for the public SDK quickstart.

The account layout wraps the existing sign-in, registration, invitations, consent and onboarding routes. The dashboard shell keeps the existing tab provider and mounted panels. Page-level styling uses `data-view="page"` to avoid applying resource list styles to full-bleed Lattice and hosted app content. The compact desktop rail gives way to the mobile drawer on narrow screens.
