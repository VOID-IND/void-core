import { packageMarkdown, packs } from "@/lib/public/content";

export function GET(request: Request) {
  const slug = new URL(request.url).searchParams.get("pack") ?? "complete";
  const pack = packs.find(item => item.slug === slug);
  if (!pack) return new Response("Unknown context package.\n", { status: 404 });
  return new Response(packageMarkdown(pack.slugs), {
    headers: { "Content-Type": "text/markdown; charset=utf-8", "X-Content-Type-Options": "nosniff" },
  });
}
