import { articles, docsVersion, markdown } from "@/lib/public/content";

export const dynamic = "force-static";
export function GET() {
  return new Response(`# VOID public documentation\n\n${docsVersion}\n\n${articles.map(markdown).join("\n\n---\n\n")}\n`, {
    headers: { "Content-Type": "text/plain; charset=utf-8" },
  });
}
