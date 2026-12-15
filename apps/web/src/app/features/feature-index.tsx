"use client";

import { useState } from "react";
import { ArrowUpRight, Search } from "lucide-react";
import Link from "next/link";
import { featureGroups } from "@/lib/public/features";

export function FeatureIndex() {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("All");
  const groups = featureGroups
    .filter((group) => category === "All" || category === group.title)
    .map((group) => ({
      ...group,
      features: group.features.filter((item) =>
        [group.title, ...item]
          .join(" ")
          .toLowerCase()
          .includes(query.trim().toLowerCase()),
      ),
    }))
    .filter((group) => group.features.length);
  return (
    <section className="vp-bound catalog" aria-label="Feature directory">
      <div className="catalog-bar">
        <label>
          <Search size={16} aria-hidden />
          <input
            aria-label="Search features"
            type="search"
            name="features"
            autoComplete="off"
            placeholder="Search features…"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
        </label>
        {["All", ...featureGroups.map((group) => group.title)].map((name) => (
          <button
            type="button"
            key={name}
            aria-pressed={name === category}
            onClick={() => setCategory(name)}
          >
            {name}
          </button>
        ))}
      </div>
      <span className="vp-sr" role="status">
        {groups.reduce((sum, group) => sum + group.features.length, 0)} features
      </span>
      {groups.map((group) => (
        <section key={group.title}>
          <div>
            <h2>{group.title}</h2>
            <Link href={"/docs/human/" + group.guide}>
              Read guide <ArrowUpRight size={15} aria-hidden />
            </Link>
          </div>
          <dl>
            {group.features.map(([name, description]) => (
              <div key={name}>
                <dt>{name}</dt>
                <dd>{description}</dd>
              </div>
            ))}
          </dl>
        </section>
      ))}
      {!groups.length && (
        <p>
          No matching features.{" "}
          <button
            onClick={() => {
              setQuery("");
              setCategory("All");
            }}
          >
            Clear filters
          </button>
        </p>
      )}
    </section>
  );
}
