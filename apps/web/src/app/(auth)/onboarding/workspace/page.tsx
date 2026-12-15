"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ApiClient } from "@/lib/api";
import { Layers } from "lucide-react";

function toSlug(value: string): string {
  return value
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

export default function OnboardingWorkspacePage() {
  const router = useRouter();
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [slugEdited, setSlugEdited] = useState(false);
  const [description, setDescription] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleNameChange = (val: string) => {
    setName(val);
    if (!slugEdited) {
      setSlug(toSlug(val));
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);

    try {
      const res = await ApiClient.request<{ id: string; slug: string }>("/workspaces", {
        method: "POST",
        body: JSON.stringify({
          name,
          slug: slug || toSlug(name),
          description: description || undefined,
          default_timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC",
        }),
      });

      if (res.success && res.data) {
        router.push("/dashboard");
      } else {
        setError(res.error?.message || "Failed to create workspace");
      }
    } catch (err: any) {
      setError(err.message || "Failed to communicate with API server");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-canvas flex flex-col justify-center items-center px-4">
      <div className="w-full max-w-md">
        <div className="flex flex-col items-center mb-8 text-center">
          <div className="w-10 h-10 rounded-[8px] border border-border-strong bg-surface-primary flex items-center justify-center mb-3 shadow-specular-top">
            <Layers className="w-5 h-5 text-text-primary" />
          </div>
          <h1 className="text-xl font-medium tracking-tight text-text-primary">
            Create your first workspace
          </h1>
          <p className="text-xs text-text-muted mt-1">
            Workspaces organize your projects, hackathons, and collaborators
          </p>
        </div>

        <div className="p-6 rounded-[12px] border border-border-primary bg-surface-primary shadow-elevation-modal">
          {error && (
            <div className="mb-4 p-2.5 rounded-[6px] bg-semantic-danger/10 border border-semantic-danger/30 text-xs text-semantic-danger">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label htmlFor="account-workspace" className="text-xs font-medium text-text-secondary block mb-1.5">
                Workspace name
              </label>
              <Input id="account-workspace" name="workspace" autoComplete="organization"
                type="text"
                required
                minLength={2}
                value={name}
                onChange={(e) => handleNameChange(e.target.value)}
                placeholder="e.g. Engineering, Startup Lab, Hackathons"
              />
            </div>

            <div>
              <label htmlFor="account-slug" className="text-xs font-medium text-text-secondary block mb-1.5">
                Workspace URL slug
              </label>
              <div className="flex items-center">
                <span className="h-8 px-2.5 flex items-center rounded-l-[6px] border border-r-0 border-border-primary bg-surface-secondary text-xs font-mono text-text-muted">
                  void.app/w/
                </span>
                <Input id="account-slug" name="slug" autoComplete="off" spellCheck={false}
                  type="text"
                  required
                  minLength={2}
                  className="rounded-l-none font-mono"
                  value={slug}
                  onChange={(e) => {
                    setSlugEdited(true);
                    setSlug(toSlug(e.target.value));
                  }}
                  placeholder="engineering"
                />
              </div>
            </div>

            <div>
              <label htmlFor="account-description" className="text-xs font-medium text-text-secondary block mb-1.5">
                Description <span className="text-text-muted font-normal">(optional)</span>
              </label>
              <Input id="account-description" name="description" autoComplete="off"
                type="text"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Primary engineering and hackathon workspace"
              />
            </div>

            <Button type="submit" disabled={loading} className="w-full mt-2">
              {loading ? "Creating workspace..." : "Create workspace & continue"}
            </Button>
          </form>
        </div>
      </div>
    </div>
  );
}
