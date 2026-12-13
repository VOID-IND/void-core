"use client";

import Link from "next/link";
import { useRef } from "react";

export function MobileMenu({ links }: { links: { href: string; label: string }[] }) {
  const disclosure = useRef<HTMLDetailsElement>(null);
  const trigger = useRef<HTMLElement>(null);
  return <details className="vp-mobile-nav" ref={disclosure} onKeyDown={event => {
    if (event.key !== "Escape" || !disclosure.current?.open) return;
    disclosure.current.open = false;
    trigger.current?.focus();
  }}>
    <summary ref={trigger}><span>Menu</span><span aria-hidden>+</span></summary>
    <nav aria-label="Mobile navigation">
      {[...links, { href: "/login", label: "Sign in" }, { href: "/register", label: "Create workspace ↗" }]
        .map(item => <Link key={item.href} href={item.href} onClick={() => {
          if (disclosure.current) disclosure.current.open = false;
        }}>{item.label}</Link>)}
    </nav>
  </details>;
}
