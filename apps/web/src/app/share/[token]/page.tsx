"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Lock } from "lucide-react";
import { WaveformLoader } from "@/components/ui/waveform-loader";
import { Button } from "@/components/ui/button";
import {
  HackathonBriefData,
  HackathonBriefView,
  ProjectBriefData,
  ProjectBriefView,
} from "@/components/brief/brief-views";
import { DocPage, GoogleDocsEditor } from "@/components/research/google-docs-editor";
import { ApiClient } from "@/lib/api";

interface ResearchShareData {
  resource_type: "research";
  id: string;
  name: string;
  title: string;
  summary?: string | null;
  pages: DocPage[];
  project_name?: string | null;
  competition_name?: string | null;
}

type SharedPayload =
  | ({ resource_type: "project" } & ProjectBriefData)
  | ({ resource_type: "competition" } & HackathonBriefData)
  | ResearchShareData;

export default function SharedBriefPage() {
  const params = useParams<{ token: string }>();
  const token = params.token;

  const [loading, setLoading] = useState(true);
  const [data, setData] = useState<SharedPayload | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [requiresAuth, setRequiresAuth] = useState(false);

  useEffect(() => {
    if (!token) return;
    let active = true;
    (async () => {
      setLoading(true);
      setErrorMsg(null);
      setRequiresAuth(false);
      try {
        const res = await ApiClient.request<SharedPayload>(`/share/public/${token}`);
        if (!active) return;
        if (res.success && res.data) {
          setData(res.data);
        } else {
          const msg = res.error?.message || "Shared brief not found.";
          setErrorMsg(msg);
          if (res.error?.code === "401" || msg.toLowerCase().includes("sign in")) {
            setRequiresAuth(true);
          }
        }
      } catch {
        if (active) {
          setErrorMsg("Unable to reach the backend API. Make sure the API server is running and updated.");
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [token]);

  return (
    <div className="shared-reader min-h-screen bg-canvas text-text-primary font-sans">
      <header className="sticky top-0 h-12 border-b border-border-subtle bg-surface-primary/95 backdrop-blur-md px-4 sm:px-6 flex items-center justify-between z-40">
        <Link
          href="/"
          className="flex items-center gap-2 font-bold text-sm tracking-tight text-text-primary hover:opacity-80 transition-opacity"
        >
          <div className="w-4 h-4 rounded-[2px] bg-text-primary flex items-center justify-center">
            <div className="w-1.5 h-1.5 bg-canvas rounded-[0.5px]" />
          </div>
          <span>void</span>
          <span className="text-[11px] font-mono font-normal text-text-muted ml-1">
            / shared brief
          </span>
        </Link>
        <Link
          href="/dashboard"
          className="text-xs font-mono text-text-secondary hover:text-text-primary transition-colors"
        >
          Open App →
        </Link>
      </header>

      <main
        className={
          data?.resource_type === "research"
            ? "w-full max-w-[1200px] mx-auto px-2 py-3 sm:px-6 sm:py-6"
            : "max-w-5xl mx-auto px-3 py-4 sm:p-8"
        }
      >
        {loading ? (
          <div className="py-20 flex justify-center">
            <WaveformLoader label="Loading shared brief..." />
          </div>
        ) : errorMsg || !data ? (
          <div className="max-w-md mx-auto mt-12 p-6 rounded-[12px] border border-border-primary bg-surface-primary text-center space-y-4">
            <Lock className="w-6 h-6 text-text-muted mx-auto" />
            <div className="space-y-1">
              <h1 className="text-sm font-medium text-text-primary">
                {requiresAuth ? "Sign in to view this brief" : "Unable to open shared brief"}
              </h1>
              <p className="text-xs text-text-muted">{errorMsg}</p>
            </div>
            {requiresAuth && (
              <Link href="/login" className="inline-block">
                <Button size="sm">Sign in</Button>
              </Link>
            )}
          </div>
        ) : data.resource_type === "research" ? (
          <div className="space-y-4">
            <div className="px-4 py-4 sm:px-6 sm:py-5 rounded-[12px] border border-border-primary bg-surface-primary shadow-specular-top">
              <div className="text-[10px] font-mono uppercase tracking-wider text-text-muted mb-1">
                Research Paper
              </div>
              <h1 className="text-xl sm:text-2xl font-medium tracking-tight text-text-primary">
                {data.name}
              </h1>
              {(data.project_name || data.competition_name) && (
                <div className="flex flex-wrap gap-2 mt-2 text-[11px] font-mono text-text-muted">
                  {data.project_name && (
                    <span className="px-2 py-0.5 rounded border border-border-subtle bg-surface-secondary">
                      Project: {data.project_name}
                    </span>
                  )}
                  {data.competition_name && (
                    <span className="px-2 py-0.5 rounded border border-border-subtle bg-surface-secondary">
                      Hackathon: {data.competition_name}
                    </span>
                  )}
                </div>
              )}
              {data.summary && (
                <p className="text-xs text-text-secondary leading-relaxed mt-2">{data.summary}</p>
              )}
            </div>

            <GoogleDocsEditor pages={data.pages || []} editable={false} fullWidth />
          </div>
        ) : (
          <div className="p-4 sm:p-6 rounded-[14px] border border-border-primary bg-surface-primary shadow-specular-top space-y-6">
            <div className="pb-4 border-b border-border-subtle">
              <div className="text-[10px] font-mono uppercase tracking-wider text-text-muted mb-1">
                {data.resource_type === "project" ? "Project Brief" : "Hackathon Brief"}
              </div>
              <h1 className="text-2xl font-medium tracking-tight text-text-primary">
                {data.name}
              </h1>
              {data.resource_type === "competition" && data.organizer && (
                <p className="text-xs font-mono text-text-muted mt-1">
                  Organized by {data.organizer}
                </p>
              )}
            </div>

            {data.resource_type === "project" ? (
              <ProjectBriefView project={data} />
            ) : (
              <HackathonBriefView comp={data} />
            )}
          </div>
        )}
      </main>
    </div>
  );
}
