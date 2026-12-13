import type { Metadata } from "next";
import "katex/dist/katex.min.css";
import "./globals.css";

export const metadata: Metadata = {
  metadataBase: new URL("https://void-eua6-ten.vercel.app"),
  title: { default: "VOID — The programmable workspace", template: "%s | VOID" },
  description: "Plan projects, keep research, install reviewed applications, and connect authorized AI agents.",
  openGraph: { siteName: "VOID", type: "website", locale: "en_US" },
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en" className="dark">
      <body className="bg-canvas text-text-primary selection:bg-surface-elevated selection:text-text-primary">
        {children}
      </body>
    </html>
  );
}
