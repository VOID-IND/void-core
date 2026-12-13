"use client";

import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import { useEffect, useState } from "react";
import { ApiClient } from "@/lib/api";
import { MobileMenu } from "./mobile-menu";

const signIn = { href: "/login", label: "Sign in" };
const createWorkspace = { href: "/register", label: "Create workspace" };
const dashboard = { href: "/dashboard", label: "Dashboard" };

export function PublicAuthNavigation({ links }: { links: { href: string; label: string }[] }) {
  const [signedIn, setSignedIn] = useState(false);

  useEffect(() => {
    function checkSession() {
      setSignedIn(ApiClient.hasSession());
    }

    checkSession();
    window.addEventListener("pageshow", checkSession);
    window.addEventListener("storage", checkSession);
    return () => {
      window.removeEventListener("pageshow", checkSession);
      window.removeEventListener("storage", checkSession);
    };
  }, []);

  const primary = signedIn ? dashboard : createWorkspace;
  return <>
    <div className="vp-auth">
      {!signedIn && <Link href={signIn.href}>{signIn.label}</Link>}
      <Link className="vp-button" href={primary.href}>
        {primary.label}<ArrowUpRight size={15} aria-hidden />
      </Link>
    </div>
    <MobileMenu links={links} accountLinks={signedIn ? [dashboard] : [signIn, createWorkspace]} />
  </>;
}
