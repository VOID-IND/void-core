"use client";
import { useState } from "react";
import {
  GitBranch,
  Package,
  ShieldCheck,
  LayoutGrid,
  FileCode,
  Check,
  Lock,
  KeyRound,
} from "lucide-react";

const stages = {
  publish: [
    [
      GitBranch,
      "Source",
      "Link your repository",
      "Choose a commit so reviewers can trace the release back to the exact source.",
    ],
    [
      FileCode,
      "SDK",
      "Declare capabilities",
      "Run void validate and void pack to check the manifest and package the declared files.",
    ],
    [
      ShieldCheck,
      "Review",
      "Verify the release",
      "VOID checks the artifact before a reviewer decides whether to approve it.",
    ],
    [
      LayoutGrid,
      "Market",
      "Reach workspaces",
      "Managers can discover an approved release and inspect its permissions before installing.",
    ],
  ],
  install: [
    [
      Package,
      "Release",
      "Choose a reviewed version",
      "Check the publisher and version in Market.",
    ],
    [
      KeyRound,
      "Scopes",
      "Inspect requested access",
      "Review the permissions this release needs to operate in your workspace.",
    ],
    [
      Check,
      "Consent",
      "Approve the installation",
      "A workspace manager grants access. A later increase in permissions requires fresh consent.",
    ],
    [
      LayoutGrid,
      "My Apps",
      "Manage access",
      "Open the app from the sidebar, disable it or uninstall it from this workspace.",
    ],
  ],
  platform: [
    [
      GitBranch,
      "Publisher",
      "Independent ownership",
      "Publishers maintain their own source, manifests and release history.",
    ],
    [
      ShieldCheck,
      "Release",
      "Verified artifacts",
      "Version and digest identify the package that went through review.",
    ],
    [
      Lock,
      "Workspace",
      "Isolated storage",
      "Each installation has its own records, even when two workspaces use the same app.",
    ],
    [
      KeyRound,
      "Agent",
      "Scoped access",
      "An agent can retrieve eligible records only while the user and installation retain access.",
    ],
  ],
} as const;

export function Journey({ kind }: { kind: keyof typeof stages }) {
  const [index, set] = useState(0);
  const [, , title, detail] = stages[kind][index];
  return (
    <div className="vp-journey">
      <div>
        {stages[kind].map(([Icon, name], i) => (
          <button key={name} aria-pressed={index === i} onClick={() => set(i)}>
            <Icon size={20} />
            {name}
          </button>
        ))}
      </div>
      <section key={index} aria-live="polite">
        <span>0{index + 1} / 04</span>
        <h3>{title}</h3>
        <p>{detail}</p>
      </section>
    </div>
  );
}

export function SourceMap() {
  const [access, toggle] = useState(true);
  return (
    <div className="vp-map" data-on={access}>
      <p>Where is the beta plan?</p>
      <svg viewBox="0 0 320 100" aria-hidden>
        {[40, 160, 280].map((x, i) => (
          <g key={x}>
            <path
              d={`M${x} 10 C${x} 70 160 30 160 90`}
              stroke={i === 1 && access ? "#82e6bf" : "#444"}
              fill="none"
              strokeDasharray="4 4"
            />
            <circle
              cx={x}
              cy="10"
              r="6"
              fill={i === 1 && access ? "#82e6bf" : "#666"}
            />
          </g>
        ))}
        <circle cx="160" cy="90" r="8" fill={access ? "#89b6ff" : "#666"} />
      </svg>
      <div aria-live="polite">
        {access
          ? "Atlas launch board · ORBIT Canvas"
          : "No accessible source found"}
      </div>
      <button onClick={() => toggle(!access)}>
        {access ? "Revoke" : "Restore"} demo access
      </button>
    </div>
  );
}
