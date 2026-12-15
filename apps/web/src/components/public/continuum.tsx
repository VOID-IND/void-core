"use client";

import Image from "next/image";
import Link from "next/link";
import { Network, Blocks, Sparkles } from "lucide-react";

const destinations = [
  { title: "Lattice", icon: Network, slug: "lattice" },
  { title: "Intelligence", icon: Sparkles, slug: "intelligence" },
  { title: "Apps", icon: Blocks, slug: "marketplace" },
];

export function Continuum() {
  return (
    <nav
      className="continuum"
      aria-label="Explore connected features"
      onPointerMove={(event) => {
        if (event.pointerType !== "mouse") return;
        const el = event.currentTarget;
        const bounds = el.getBoundingClientRect();
        el.style.setProperty(
          "--turn",
          ((event.clientX - bounds.left) / bounds.width - 0.5) * 22 + "deg",
        );
        el.style.setProperty(
          "--lift",
          ((event.clientY - bounds.top) / bounds.height - 0.5) * -16 + "deg",
        );
      }}
      onPointerLeave={(event) => {
        event.currentTarget.style.removeProperty("--turn");
        event.currentTarget.style.removeProperty("--lift");
      }}
    >
      <div className="sculpture">
        <Image
          priority
          unoptimized
          src="/continuum.webp"
          width={1280}
          height={1280}
          alt=""
        />
      </div>
      {destinations.map(({ title, icon: Icon, slug }) => (
        <Link key={slug} href={"/docs/human/" + slug}>
          <Icon size={15} aria-hidden />
          {title}
        </Link>
      ))}
    </nav>
  );
}
