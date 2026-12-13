import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { ModeLanding } from "@/components/public/docs";

type Props = { params: Promise<{ mode: string }> };
export function generateStaticParams() {
  return [{ mode: "human" }, { mode: "agents" }];
}
export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { mode } = await params;
  if (mode !== "human" && mode !== "agents") notFound();
  return { title: mode === "human" ? "Human documentation" : "Agent documentation",
    description: mode === "human" ? "Guide to using and extending VOID." : "Public prompts and reusable technical context packages for coding agents.",
    alternates: { canonical: `/docs/${mode}` } };
}
export default async function Page({ params }: Props) {
  const { mode } = await params;
  if (mode !== "human" && mode !== "agents") notFound();
  return <ModeLanding mode={mode} />;
}
