import Link from "next/link";
import type { ReactNode } from "react";
import { ArrowUpRight } from "lucide-react";
import "./public.css";
import { MobileMenu } from "./mobile-menu";

const links = [
  { href: "/#platform", label: "Platform" },
  { href: "/marketplace", label: "Marketplace" },
  { href: "/developers", label: "Developers" },
  { href: "/docs", label: "Docs" },
  { href: "/about", label: "About" },
];

function Brand() {
  return <Link className="vp-brand" href="/" aria-label="VOID homepage">
    <span className="vp-mark" aria-hidden />VOID
  </Link>;
}

export function SiteLink({ href, children, strong = false }: { href: string; children: ReactNode; strong?: boolean }) {
  return <Link className={strong ? "vp-button" : "vp-inline"} href={href}>{children}<ArrowUpRight size={15} aria-hidden /></Link>;
}

export function PublicShell({ children }: { children: ReactNode }) {
  return <div className="vp">
    <a className="vp-skip" href="#main-content">Skip to content</a>
    <header className="vp-header">
      <div className="vp-bound vp-bar">
        <Brand />
        <nav className="vp-nav" aria-label="Main navigation">
          {links.map(item => <Link key={item.href} href={item.href}>{item.label}</Link>)}
        </nav>
        <div className="vp-auth"><Link href="/login">Sign in</Link><SiteLink href="/register" strong>Create workspace</SiteLink></div>
        <MobileMenu links={links} />
      </div>
    </header>
    <main id="main-content" tabIndex={-1}>{children}</main>
    <footer className="vp-footer">
      <div className="vp-bound vp-footer-inner">
        <div><Brand /><p>Workspace software by VOID-IND.</p></div>
        <div className="vp-footer-nav">
          <nav aria-label="Platform"><h2>Platform</h2><Link href="/#platform">Overview</Link><Link href="/marketplace">Marketplace</Link><Link href="/about">About VOID</Link></nav>
          <nav aria-label="Developer resources"><h2>Build</h2><Link href="/developers">Developers</Link><Link href="/docs/human/vdk">VDK guide</Link><a href="https://github.com/VOID-IND">GitHub ↗</a></nav>
          <nav aria-label="Documentation"><h2>Read</h2><Link href="/docs">Human Docs</Link><Link href="/docs/agents">Agent Docs</Link><Link href="/llms.txt">Machine-readable index</Link><Link id="changelog" href="/docs/human/changelog">Platform updates</Link></nav>
        </div>
      </div>
      <div className="vp-bound vp-footer-note">VOID <span aria-hidden>◎</span> Designed around the workspace.</div>
    </footer>
  </div>;
}
