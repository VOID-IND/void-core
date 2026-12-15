"use client";

import { useState } from "react";
import { BookOpen, Folder, ListChecks, PanelsTopLeft } from "lucide-react";

const resources = [
  {
    type: "Research",
    title: "Interviews",
    icon: BookOpen,
    detail:
      "Three interviews point to a problem. People lose their place when they switch tools.",
  },
  {
    type: "Project",
    title: "Atlas",
    icon: Folder,
    detail:
      "Atlas brings the team’s research, prototype and next task into one project.",
  },
  {
    type: "Task",
    title: "Test tabs",
    icon: ListChecks,
    detail:
      "Switch between the brief and the prototype. Check that the scroll position stays put.",
  },
  {
    type: "App record",
    title: "Wireframes",
    icon: PanelsTopLeft,
    detail:
      "A whiteboard from an installed app links the proposed tab design back to Atlas.",
  },
];

export function LatticeDemo() {
  const [active, select] = useState(1);
  const resource = resources[active];
  return (
    <section
      className="sample-graph"
      aria-label="Interactive example of Lattice"
    >
      <div className="sample-plane">
        <svg aria-hidden viewBox="0 0 500 280" preserveAspectRatio="none">
          {[
            "M90 52 C160 52 166 140 250 140",
            "M410 52 C350 52 354 140 250 140",
            "M405 227 C322 227 348 140 250 140",
          ].map((path, i) => (
            <path
              key={path}
              d={path}
              data-lit={active === 1 || active === [0, 2, 3][i]}
            />
          ))}
        </svg>
        {resources.map(({ icon: Icon, title }, i) => (
          <button
            key={title}
            type="button"
            onClick={() => select(i)}
            aria-pressed={active === i}
          >
            <Icon size={15} aria-hidden />
            {title}
          </button>
        ))}
      </div>
      <div aria-live="polite">
        <strong>
          {resource.type} · {resource.title}
        </strong>
        <p>{resource.detail}</p>
      </div>
    </section>
  );
}
