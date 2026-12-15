import Link from "next/link";
import type { ReactNode } from "react";
import "./account.css";

export default function AccountLayout({ children }: { children: ReactNode }) {
  return <main className="account-scene">
    <div className="account-frame">
      <div className="account-content">{children}</div>
      <div className="orrery" aria-hidden="true">
        <div className="star-field" />
        <div className="meridian"><span/><span/><span/></div>
        <div className="planet" />
        <div className="orbit-line" />
        <div className="moon" />
        <div className="satellite" />
        <div className="orbit-signature"><i/> VOID</div>
      </div>
    </div>
    <nav aria-label="Account resources"><Link href="/">Home</Link><Link href="/privacy">Privacy</Link><Link href="/terms">Terms</Link></nav>
  </main>;
}
