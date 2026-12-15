import Link from "next/link";
import { ArrowLeft, ArrowRight, Download } from "lucide-react";
import type { ReactNode } from "react";
import { articles, docsVersion, hrefFor, packageMarkdown, packs, rawFor, type Article, type Mode } from "@/lib/public/content";
import { CommandVariants, CopyButton, DocsSearch } from "./docs-controls";
import { Flow } from "./diagrams";
import { SiteLink } from "./shell";

const entry = {
  human: { name: "Human Docs", title: "Build and use VOID", summary: "Workspace guides, application development, release review, and remote MCP." },
  agents: { name: "Agent Docs", title: "Context your agent can use", summary: "Copy a focused prompt, read the relevant contracts, or download a context package." },
};

const index = articles.map(article => ({
  title: article.title, summary: article.summary, group: entry[article.mode].name, href: hrefFor(article),
  keywords: article.sections.flatMap(section => [section.title, ...(section.paragraphs ?? []), ...(section.steps ?? [])]).join(" "),
}));

function ModeSelector({ mode }: { mode: Mode }) {
  return <nav className="vp-modes" aria-label="Documentation mode">
    {(["human", "agents"] as const).map(key =>
      <Link key={key} href={`/docs/${key}`} aria-current={key === mode ? "page" : undefined}>{entry[key].name}</Link>)}
  </nav>;
}

function ArticleLinks({ mode, current }: { mode: Mode; current?: string }) {
  const docs = articles.filter(article => article.mode === mode);
  return <nav className="vp-doc-links" aria-label="Documentation pages">
    {[...new Set(docs.map(article => article.group))].map(group =>
      <div key={group}><h2>{group}</h2>{docs.filter(article => article.group === group).map(article =>
        <Link key={article.slug} href={hrefFor(article)} aria-current={article.slug === current ? "page" : undefined}>{article.title}</Link>)}</div>)}
  </nav>;
}

export function DocsFrame({ mode, current, children, toc }: { mode: Mode; current?: string; children: ReactNode; toc?: ReactNode }) {
  return <div className="vp-bound vp-docs">
    <aside className="vp-doc-sidebar"><ModeSelector mode={mode} /><ArticleLinks mode={mode} current={current} /></aside>
    <div className="vp-doc-content">
      <div className="vp-doc-mobile"><ModeSelector mode={mode} /><details><summary>Browse documentation</summary><ArticleLinks mode={mode} current={current} /></details></div>
      <div className="vp-doc-toolbar"><Link href="/docs">Docs</Link><span aria-hidden>/</span><Link href={`/docs/${mode}`}>{entry[mode].name}</Link></div>
      <DocsSearch entries={index} />
      {children}
    </div>
    {toc && <aside className="vp-toc">{toc}</aside>}
  </div>;
}

export function DocsLanding() {
  return <div className="vp-bound vp-doc-home">
    <p className="vp-overline">{docsVersion}</p><h1>Documentation</h1>
    <p className="vp-lede">Learn the workspace, build an application, or give an agent the contracts it needs to work with VOID.</p>
    <DocsSearch entries={index} />
    <div className="vp-doc-choices">
      <article><h2>Human Docs</h2><p>{entry.human.summary}</p><SiteLink href="/docs/human">Read the guides</SiteLink></article>
      <article><h2>Agent Docs</h2><p>{entry.agents.summary}</p><SiteLink href="/docs/agents">Get agent context</SiteLink></article>
    </div>
    <div className="vp-quick-links"><h2>Start with a task</h2>
      {["quickstart", "tabs", "lattice", "marketplace", "vdk", "mcp"].map(slug => {
        const item = articles.find(article => article.mode === "human" && article.slug === slug)!;
        return <SiteLink key={slug} href={hrefFor(item)}>{item.title}</SiteLink>;
      })}
    </div>
  </div>;
}

export function ModeLanding({ mode }: { mode: Mode }) {
  return <DocsFrame mode={mode}>
    <h1>{entry[mode].title}</h1><p className="vp-doc-summary">{entry[mode].summary}</p>
    {mode === "agents" ? <>
      <h2>Context packages</h2>
      <div className="vp-packs">{packs.map(pack => {
        const content = packageMarkdown(pack.slugs);
        return <article key={pack.slug}><div><h3>{pack.title}</h3><p>{pack.description}</p><span>{content.length.toLocaleString("en")} characters · {docsVersion}</span></div>
          <div className="vp-pack-actions"><CopyButton value={content} label="Copy context" />
            <a href={`/docs/agents/context.md?pack=${pack.slug}`} download={`void-${pack.slug}.md`}><Download size={14} aria-hidden /> Markdown</a></div></article>;
      })}</div>
    </> : <div className="vp-mode-index">{articles.filter(item => item.mode === mode).map(item =>
      <section key={item.slug}><SiteLink href={hrefFor(item)}>{item.title}</SiteLink><p>{item.summary}</p></section>)}</div>}
  </DocsFrame>;
}

function CodeBlock({ value, prompt }: { value: string; prompt: boolean }) {
  return <div className="vp-code"><div><span>{prompt ? "Prompt" : "Command / configuration"}</span><CopyButton value={value} /></div>
    <pre tabIndex={0}><code>{value}</code></pre></div>;
}

function SectionLinks({ article, ids }: { article: Article; ids: string[] }) {
  return <nav aria-label="On this page">{article.sections.map((section, index) =>
    <a key={section.title} href={`#${ids[index]}`}>{section.title}</a>)}</nav>;
}

export function DocsArticle({ article }: { article: Article }) {
  const ids = article.sections.map(section => section.title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/-$/, ""));
  const group = articles.filter(item => item.mode === article.mode);
  const index = group.indexOf(article);
  const previous = group[index - 1], next = group[index + 1];
  return <DocsFrame mode={article.mode} current={article.slug} toc={<><h2>On this page</h2><SectionLinks article={article} ids={ids} /></>}>
    <article className="vp-article">
      <p className="vp-overline">{article.group}</p><h1>{article.title}</h1><p className="vp-doc-summary">{article.summary}</p>
      <a className="vp-download" href={rawFor(article)} download={`${article.slug}.md`}><Download size={15} aria-hidden /> Markdown</a>
      <details className="vp-mobile-toc"><summary>On this page</summary><SectionLinks article={article} ids={ids} /></details>
      {article.sections.map((section, index) => <section key={section.title} id={ids[index]}>
        <h2>{section.title}</h2>
        {section.paragraphs?.map(paragraph => <p key={paragraph}>{paragraph}</p>)}
        {section.steps && <ol>{section.steps.map(step => <li key={step}>{step}</li>)}</ol>}
        {section.diagram && <Flow labels={section.diagram} />}
        {section.code && <CodeBlock value={section.code} prompt={article.mode === "agents"} />}
        {section.commands && <CommandVariants variants={section.commands} />}
      </section>)}
      {article.slug === "manifest" && article.mode === "human" && <SiteLink href="/docs/spec/manifest.json">Manifest v1 JSON Schema</SiteLink>}
    </article>
    <nav className="vp-article-pager" aria-label="Adjacent documentation">
      {previous ? <Link href={hrefFor(previous)}><ArrowLeft size={15} aria-hidden /><span>{previous.title}</span></Link> : <span />}
      {next && <Link href={hrefFor(next)}><span>{next.title}</span><ArrowRight size={15} aria-hidden /></Link>}
    </nav>
  </DocsFrame>;
}
