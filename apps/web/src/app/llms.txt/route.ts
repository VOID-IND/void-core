import { articles, docsVersion, origin, rawFor } from "@/lib/public/content";

export const dynamic = "force-static";
export function GET() {
  const lines = [
    "# VOID", "> VOID is a workspace for projects, research, applications and authorized agents.", docsVersion,
    "", "## Human and agent guides", ...articles.map(article => `- [${article.title}](${origin}${rawFor(article)})`),
    "", "## Public context and specifications",
    `- [Complete agent context](${origin}/docs/agents/context.md)`,
    `- [Manifest v1 JSON Schema](${origin}/docs/spec/manifest.json)`,
    `- [Full public documentation](${origin}/llms-full.txt)`,
  ];
  return new Response(lines.join("\n") + "\n", { headers: { "Content-Type": "text/plain; charset=utf-8" } });
}
