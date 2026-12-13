import { articles, markdown } from "@/lib/public/content";

export function generateStaticParams() {
  return articles.map(({ mode, slug }) => ({ mode, slug }));
}
export const dynamic = "force-static";
export async function GET(_: Request, { params }: { params: Promise<{ mode: string; slug: string }> }) {
  const { mode, slug } = await params;
  const article = articles.find(item => item.mode === mode && item.slug === slug);
  if (!article) return new Response("Unknown article.\n", { status: 404 });
  return new Response(markdown(article) + "\n", {
    headers: { "Content-Type": "text/markdown; charset=utf-8", "X-Content-Type-Options": "nosniff" },
  });
}
