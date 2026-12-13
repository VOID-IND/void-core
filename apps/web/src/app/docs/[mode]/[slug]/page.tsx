import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { DocsArticle } from "@/components/public/docs";
import { articles, hrefFor } from "@/lib/public/content";

type Props = { params: Promise<{ mode: string; slug: string }> };
export function generateStaticParams() {
  return articles.map(({ mode, slug }) => ({ mode, slug }));
}
async function articleFor(params: Props["params"]) {
  const { mode, slug } = await params;
  return articles.find(item => item.mode === mode && item.slug === slug) ?? notFound();
}
export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const article = await articleFor(params);
  return { title: article.title, description: article.summary, alternates: { canonical: hrefFor(article) } };
}
export default async function Page({ params }: Props) {
  return <DocsArticle article={await articleFor(params)} />;
}
