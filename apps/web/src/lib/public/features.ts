export const featureGroups = [
  {
    title: "Workspaces",
    guide: "workspace",
    features: [
      [
        "Today & Command",
        "See the day’s work and add a sticky note to your board.",
      ],
      [
        "Dashboard tabs",
        "Keep multiple projects, apps and searches open. Reopen a recently closed tab from history.",
      ],
      [
        "Workspace search",
        "Find a project, task or piece of research without leaving the dashboard.",
      ],
      [
        "Calendar & deadlines",
        "See events and due dates together and plan around upcoming submissions.",
      ],
      [
        "Notifications",
        "Review updates, mark them as read and manage browser notifications.",
      ],
      [
        "Workspace switching",
        "Move between teams with separate membership, app installations and tabs.",
      ],
    ],
  },
  {
    title: "Projects",
    guide: "planning",
    features: [
      [
        "Projects & briefs",
        "Keep the project plan, links, collaborators and supporting material together.",
      ],
      [
        "Tasks & issues",
        "Assign owners, set priorities and track dependencies between tasks.",
      ],
      [
        "Research",
        "Write multi-page notes with rich text, code, tables and equations.",
      ],
      [
        "Hackathons & events",
        "Track competitions, rounds, team projects and submission dates.",
      ],
      ["Discover", "Browse opportunities and follow up on promising events."],
      [
        "Shared documents",
        "Give readers a link to a project brief, research document or hackathon brief.",
      ],
    ],
  },
  {
    title: "Collaboration",
    guide: "workspace",
    features: [
      ["Team chat", "Discuss work and manage online and last-seen visibility."],
      [
        "Member invitations",
        "Invite a teammate or issue a private identity scoped to a single workspace.",
      ],
      [
        "Access controls",
        "Grant viewing, editing or maintenance rights to individual resources.",
      ],
      [
        "Profiles & settings",
        "Manage personal details, workspace preferences and developer access.",
      ],
    ],
  },
  {
    title: "Lattice",
    guide: "lattice",
    features: [
      [
        "Relationship graph",
        "Pan, zoom or go fullscreen. Inspect a resource and follow links in either direction.",
      ],
      [
        "Visual connections",
        "Drag between compatible resources and review pending edits before saving.",
      ],
      [
        "Path tracing",
        "Find neighbors and trace paths across pages of results.",
      ],
      [
        "List view",
        "Use the keyboard to explore relationships without dragging.",
      ],
      ["Saved views", "Return to your own layout, filters and viewport."],
      [
        "App records",
        "Connect eligible app records to workspace resources while the app keeps its data.",
      ],
    ],
  },
  {
    title: "Intelligence",
    guide: "intelligence",
    features: [
      [
        "Void Agent",
        "Ask about your project and include relevant Lattice relationships.",
      ],
      [
        "Knowledge & citations",
        "Follow a response back to the application record that informed it.",
      ],
      [
        "MCP connections",
        "Authorize external clients to work with selected tools and workspace resources.",
      ],
      [
        "AI usage & quotas",
        "Check consumption and remaining limits before starting a new task.",
      ],
    ],
  },
  {
    title: "Applications",
    guide: "marketplace",
    features: [
      [
        "Market",
        "Search reviewed releases and inspect publishers and permissions before you install.",
      ],
      [
        "My Apps",
        "Launch installed modules as workspace pages or use them inside projects.",
      ],
      [
        "Updates & rollback",
        "Check changes to permissions and return to an eligible earlier version.",
      ],
      [
        "Disable & uninstall",
        "Stop an app from running or remove its installation from the workspace.",
      ],
    ],
  },
  {
    title: "Developers",
    guide: "vdk",
    features: [
      [
        "Public SDK",
        "Scaffold React or vanilla TypeScript apps and use the storage, context and UI APIs.",
      ],
      [
        "Local testing",
        "Preview changes with hot reload and test against an in-memory host.",
      ],
      [
        "Live sessions",
        "Try a private build with isolated records inside VOID before submitting it.",
      ],
      [
        "Sandbox & storage",
        "Ship a verified browser bundle with declared schemas and installation-scoped data.",
      ],
      [
        "Developer portal",
        "Register a publisher, link a GitHub repository and follow builds and reviews.",
      ],
      [
        "Release review",
        "Submit a pinned commit or upload a package. VOID Control reviews the exact artifact.",
      ],
      [
        "Extension tools",
        "Declare tools for discovery and invocation under workspace consent and usage limits.",
      ],
      [
        "Knowledge providers",
        "Choose which collections can contribute records to authorized AI retrieval.",
      ],
    ],
  },
] as const;
