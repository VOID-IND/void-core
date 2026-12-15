"use client";

import { useState } from "react";
import {
  Activity,
  CheckCircle2,
  Circle,
  FileText,
  Folder,
  Layers3,
  ListChecks,
  Search,
  Store,
  PanelLeft,
  ChevronDown,
  ArrowUpRight,
} from "lucide-react";

const views = [
  { name: "Today & Command", short: "Today", icon: Layers3 },
  { name: "Tasks & Issues", short: "Tasks", icon: ListChecks },
  { name: "Projects", short: "Projects", icon: Folder },
  { name: "Research", short: "Research", icon: FileText },
];
const tasks = [
  ["Review navigation flows", "Atlas", "Today"],
  ["Publish the API guide", "Beacon", "Today"],
  ["Plan the beta rollout", "Atlas", "Tomorrow"],
  ["Collect interview notes", "Prism", "Friday"],
];
const notes = [
  [
    "Atlas",
    "Navigation study",
    "Participants found the project switcher faster when it stayed beside the workspace name.",
  ],
  [
    "Beacon",
    "Developer interviews",
    "Teams asked for a working request example before the endpoint reference.",
  ],
  [
    "Prism",
    "Beta feedback",
    "Three teams requested a shared space for interview transcripts.",
  ],
];
const apps = ["Canvas", "Repository", "Snippets"];

function ActivityChart({ completed }: { completed: number }) {
  const [day, select] = useState(6);
  const values = [3, 7, 5, 10, 8, 14, 11 + completed];
  const days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  const y = (i: number) => 100 - values[i] * 6;
  const curve = values.reduce(
    (d, _, i) =>
      i
        ? d +
          " C" +
          (i * 50 - 25) +
          " " +
          y(i - 1) +
          " " +
          (i * 50 - 25) +
          " " +
          y(i) +
          " " +
          i * 50 +
          " " +
          y(i)
        : "M0 " + y(0),
    "",
  );
  return (
    <div className="vp-chart">
      <strong>
        <Activity size={15} /> Workspace activity
      </strong>
      <output>
        {days[day]} · {values[day]} actions
      </output>
      <svg viewBox="0 0 300 100" preserveAspectRatio="none" aria-hidden>
        <defs>
          <linearGradient id="activity-fill" x2="0" y2="1">
            <stop stopColor="#78abff" stopOpacity=".35" />
            <stop offset="1" stopColor="#78abff" stopOpacity="0" />
          </linearGradient>
        </defs>
        {[20, 50, 80].map((n) => (
          <path
            key={n}
            d={`M0 ${n}h300`}
            stroke="#ffffff15"
            strokeDasharray="4 4"
          />
        ))}
        <path d={curve + " V100 H0 Z"} fill="url(#activity-fill)" />
        <path
          d={curve}
          className="vp-trace"
          fill="none"
          stroke="#89b6ff"
          strokeWidth="2"
          pathLength="1"
        />
        <circle
          cx={day * 50}
          cy={y(day)}
          r="4"
          fill="white"
          stroke="#89b6ff"
          strokeWidth="2"
        />
      </svg>
      <div>
        {days.map((name, i) => (
          <button
            key={name}
            aria-pressed={day === i}
            onMouseEnter={() => select(i)}
            onClick={() => select(i)}
          >
            {name}
          </button>
        ))}
      </div>
    </div>
  );
}

export function DashboardPreview() {
  const [view, change] = useState(0);
  const [collapsed, collapse] = useState(false);
  const [done, update] = useState([false, false, false, true]);
  const [query, search] = useState("");
  const [installed, install] = useState(["Canvas"]);
  const go = (index: number, term = "") => {
    change(index);
    search(term);
  };
  const matches = (text: string) =>
    text.toLowerCase().includes(query.trim().toLowerCase());
  const rows = tasks.map(
    ([title, project, date], i) =>
      matches(title + " " + project) && (
        <button
          className="vp-task"
          key={title}
          aria-pressed={done[i]}
          onClick={() => update(done.map((v, n) => (n === i ? !v : v)))}
        >
          {done[i] ? <CheckCircle2 size={16} /> : <Circle size={16} />}
          <span>{title}</span>
          <small>{date}</small>
        </button>
      ),
  );
  const completed = done.filter(Boolean).length;
  return (
    <section
      className="vp-preview"
      aria-label="Interactive dashboard with sample data"
    >
      <div className="vp-chrome">
        <button
          aria-label="Toggle demo sidebar"
          aria-expanded={!collapsed}
          onClick={() => collapse(!collapsed)}
        >
          <PanelLeft size={16} />
        </button>
        <b>
          <span className="vp-mark" aria-hidden />
          void
        </b>
        <button aria-pressed={view === 4} onClick={() => go(4)}>
          <Store size={15} /> Market
        </button>
        <span>Studio workspace</span>
        <label>
          <Search size={15} />
          <input
            aria-label="Search demo tasks"
            placeholder="Search tasks…"
            value={query}
            onChange={(e) => go(1, e.target.value)}
          />
        </label>
        <small>Demo</small>
        <i>J</i>
      </div>
      <div className="vp-body">
        <div className="vp-sidebar" data-collapsed={collapsed}>
          {views.map(({ name, short, icon: Icon }, i) => (
            <div key={name}>
              {i % 2 === 0 && (
                <strong>
                  {i ? "Workspace" : "Personal"}
                  <ChevronDown size={13} />
                </strong>
              )}
              <button aria-pressed={view === i} onClick={() => go(i)}>
                <Icon size={15} />
                <span>{name}</span>
                <em>{short}</em>
              </button>
            </div>
          ))}
          <strong>My Apps</strong>
          {installed.map((app) => (
            <button className="vp-installed" key={app} onClick={() => go(4)}>
              ORBIT {app}
            </button>
          ))}
        </div>
        <div className="vp-screen">
          <div className="sample-tabs" role="group" aria-label="Demo views">
            {views.map(({short, icon: Icon}, i) => <button type="button" key={short} aria-pressed={view === i} onClick={() => go(i)}><Icon size={14} aria-hidden/>{short}</button>)}
          </div>
          <div className="vp-screen-title">
            <h2>{views[view]?.name ?? "Market"}</h2>
            {view < 2 && (
              <span>
                {completed} of 4 complete <progress max={4} value={completed} />
              </span>
            )}
          </div>
          <div key={view} className="vp-switch">
            {view < 2 && (
              <div className={view === 0 ? "vp-widgets" : ""}>
                <div className="vp-task-list">
                  <strong>
                    <ListChecks size={16} /> My tasks
                  </strong>
                  {rows.some(Boolean) ? rows : <p>No matching tasks.</p>}
                </div>
                {view === 0 && <ActivityChart completed={completed} />}
              </div>
            )}
            {view === 2 &&
              notes.map(([project]) => (
                <button key={project} onClick={() => go(1, project)}>
                  <Folder size={16} />
                  {project}
                  <small>
                    {tasks.filter((t) => t[1] === project).length} tasks
                  </small>
                  <ArrowUpRight size={15} />
                </button>
              ))}
            {view === 3 &&
              notes.map(([project, title, body]) => (
                <details key={project}>
                  <summary>
                    {title} · {project}
                  </summary>
                  <p>{body}</p>
                </details>
              ))}
            {view === 4 && (
              <>
                <p>Try adding an app to the demo workspace.</p>
                {apps.map((app) => (
                  <button
                    key={app}
                    onClick={() =>
                      install(
                        installed.includes(app)
                          ? installed.filter((a) => a !== app)
                          : [...installed, app],
                      )
                    }
                  >
                    ORBIT {app}
                    <small>
                      {installed.includes(app) ? "Remove" : "Install"}
                    </small>
                  </button>
                ))}
              </>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
