import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: ["class"],
  content: {
    relative: true,
    files: ["./src/{pages,components,app}/**/*.{js,ts,jsx,tsx,mdx}"],
  },
  theme: {
    extend: {
      colors: {
        canvas: "#080809",
        surface: {
          primary: "#101011",
          secondary: "#171718",
          elevated: "#1C1C1E",
          hover: "#222224",
        },
        border: {
          subtle: "#1D1D1F",
          primary: "#272729",
          strong: "#38383B",
        },
        text: {
          primary: "#F4F4F5",
          secondary: "#A1A1A5",
          muted: "#71717A",
        },
        semantic: {
          success: "#10B981",
          warning: "#F59E0B",
          danger: "#F43F5E",
          accent: "#6366F1",
        },
      },
      fontFamily: {
        sans: ["var(--font-sans)", "Inter", "-apple-system", "BlinkMacSystemFont", "sans-serif"],
        mono: ["var(--font-mono)", "JetBrains Mono", "monospace"],
      },
      letterSpacing: {
        tightest: "-0.035em",
        tighter: "-0.025em",
        tight: "-0.015em",
      },
      boxShadow: {
        "specular-top": "inset 0 1px 0 0 rgba(255, 255, 255, 0.08)",
        "elevation-modal": "inset 0 1px 0 0 rgba(255, 255, 255, 0.1), 0 24px 64px -12px rgba(0, 0, 0, 0.8)",
      },
      transitionTimingFunction: {
        smooth: "cubic-bezier(0.16, 1, 0.3, 1)",
      },
    },
  },
  plugins: [],
};

export default config;
