"use client";

import React, { useState, useEffect, Suspense } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ApiClient } from "@/lib/api";
import { ShieldCheck } from "lucide-react";

function PrivateActivationForm() {
  const searchParams = useSearchParams();
  const router = useRouter();

  const userIdParam = searchParams.get("id") || "";
  const tokenParam = searchParams.get("token") || "";

  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!userIdParam || !tokenParam) {
      setError("Missing invitation credentials in URL");
      return;
    }

    setLoading(true);
    setError(null);

    try {
      const res = await ApiClient.request<{ access_token: string; refresh_token: string }>(
        `/auth/private/activate?user_id=${encodeURIComponent(userIdParam)}`,
        {
          method: "POST",
          body: JSON.stringify({
            invitation_secret: tokenParam,
            password,
            display_name: displayName || undefined,
          }),
        }
      );

      if (res.success && res.data) {
        ApiClient.setTokens(res.data.access_token, res.data.refresh_token);
        router.push("/dashboard");
      } else {
        setError(res.error?.message || "Failed to activate private credential");
      }
    } catch (err: any) {
      setError(err.message || "Failed to communicate with API server");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="w-full max-w-sm">
      <div className="flex flex-col items-center mb-8">
        <div className="w-10 h-10 rounded-full border border-border-strong bg-surface-primary flex items-center justify-center mb-3 shadow-specular-top">
          <ShieldCheck className="w-5 h-5 text-semantic-accent" />
        </div>
        <h1 className="text-xl font-medium tracking-tight text-text-primary">
          Private Workspace Invitation
        </h1>
        <p className="text-xs text-text-muted mt-1 text-center">
          You have been provisioned a secure, isolated member identity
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
            <label htmlFor="account-name" className="text-xs font-medium text-text-secondary block mb-1.5">
              Confirm or update display name
            </label>
            <Input id="account-name" name="name" autoComplete="name"
              type="text"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              placeholder="e.g. Alex (Teammate)"
            />
          </div>

          <div>
            <label htmlFor="account-new-password" className="text-xs font-medium text-text-secondary block mb-1.5">
              Set your private password
            </label>
            <Input id="account-new-password" name="new-password" autoComplete="new-password"
              type="password"
              required
              minLength={8}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Min. 8 characters"
            />
          </div>

          <Button
            type="submit"
            disabled={loading}
            className="w-full mt-2"
          >
            {loading ? "Activating..." : "Accept invitation & enter"}
          </Button>
        </form>
      </div>
    </div>
  );
}

export default function PrivateJoinPage() {
  return (
    <div className="min-h-screen bg-canvas flex flex-col justify-center items-center px-4">
      <Suspense fallback={<div className="text-xs text-text-muted font-mono">Loading invitation portal...</div>}>
        <PrivateActivationForm />
      </Suspense>
    </div>
  );
}
