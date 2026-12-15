"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ApiClient, API_BASE_URL } from "@/lib/api";

function GoogleIcon() {
  return (
    <svg className="w-4 h-4" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="currentColor"
        d="M21.35 11.1h-9.17v2.73h6.51c-.33 3.81-3.5 5.44-6.5 5.44C8.36 19.27 5 16.25 5 12c0-4.1 3.2-7.27 7.2-7.27 3.09 0 4.9 1.97 4.9 1.97L19 4.72S16.56 2 12.1 2C6.42 2 2.03 6.8 2.03 12c0 5.05 4.13 10 10.22 10 5.35 0 9.25-3.67 9.25-9.09 0-1.15-.15-1.81-.15-1.81Z"
      />
    </svg>
  );
}

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [needsVerification, setNeedsVerification] = useState(false);
  const [resentNotice, setResentNotice] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    setNeedsVerification(false);
    setResentNotice(null);

    try {
      const res = await ApiClient.request<{
        access_token: string;
        refresh_token: string;
        has_workspace: boolean;
      }>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });

      if (res.success && res.data) {
        ApiClient.setTokens(res.data.access_token, res.data.refresh_token);
        const pendingRedirect = ApiClient.getPostAuthRedirect();
        if (pendingRedirect) {
          ApiClient.clearPostAuthRedirect();
          router.push(pendingRedirect);
        } else {
          router.push(res.data.has_workspace ? "/dashboard" : "/onboarding/workspace");
        }
      } else {
        const msg = res.error?.message || "Invalid credentials";
        if (msg.includes("EMAIL_NOT_VERIFIED")) {
          setNeedsVerification(true);
          setError("Please verify your email address before signing in.");
        } else {
          setError(msg);
        }
      }
    } catch (err: any) {
      setError(err.message || "Failed to communicate with API server");
    } finally {
      setLoading(false);
    }
  };

  const handleResend = async () => {
    await ApiClient.request("/auth/resend-verification", {
      method: "POST",
      body: JSON.stringify({ email }),
    });
    setResentNotice("Verification link sent. Please check your inbox.");
  };

  return (
    <div className="min-h-screen bg-canvas flex flex-col justify-center items-center px-4">
      <div className="w-full max-w-sm">
        {/* Brand */}
        <div className="flex flex-col items-center mb-8">
          <Link href="/" className="flex items-center gap-2 mb-2">
            <div className="w-5 h-5 rounded-[3px] border border-border-strong bg-text-primary flex items-center justify-center">
              <div className="w-2 h-2 bg-canvas rounded-[1px]" />
            </div>
            <span className="font-bold text-lg tracking-tight text-text-primary">
              void
            </span>
          </Link>
          <h1 className="text-xl font-medium tracking-tight text-text-primary">
            Welcome back
          </h1>
          <p className="text-xs text-text-muted mt-1">
            Sign in to your VOID workspace.
          </p>
        </div>

        {/* Card */}
        <div className="p-6 rounded-[12px] border border-border-primary bg-surface-primary shadow-elevation-modal">
          {error && (
            <div className="mb-4 p-2.5 rounded-[6px] bg-semantic-danger/10 border border-semantic-danger/30 text-xs text-semantic-danger space-y-2">
              <div>{error}</div>
              {needsVerification && email && (
                <button
                  type="button"
                  onClick={handleResend}
                  className="underline text-text-primary hover:opacity-80"
                >
                  Resend verification email
                </button>
              )}
            </div>
          )}

          {resentNotice && (
            <div className="mb-4 p-2.5 rounded-[6px] bg-semantic-success/10 border border-semantic-success/30 text-xs text-semantic-success">
              {resentNotice}
            </div>
          )}

          <a
            href={`${API_BASE_URL}/auth/google/login`}
            className="w-full h-9 px-3.5 rounded-[6px] bg-surface-secondary border border-border-primary hover:bg-surface-hover hover:border-border-strong text-[13px] font-medium text-text-primary flex items-center justify-center gap-2 transition-colors shadow-specular-top"
          >
            <GoogleIcon />
            <span>Continue with Google</span>
          </a>

          <div className="relative my-5">
            <div className="absolute inset-0 flex items-center">
              <span className="w-full border-t border-border-subtle" />
            </div>
            <div className="relative flex justify-center text-[11px] uppercase tracking-wider">
              <span className="bg-surface-primary px-2 text-text-muted">or</span>
            </div>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label htmlFor="account-email" className="text-xs font-medium text-text-secondary block mb-1.5">
                Email address
              </label>
              <Input id="account-email" name="email" autoComplete="email" spellCheck={false}
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="developer@example.com"
              />
            </div>

            <div>
              <div className="flex justify-between items-center mb-1.5">
                <label htmlFor="account-current-password" className="text-xs font-medium text-text-secondary">
                  Password
                </label>
              </div>
              <Input id="account-current-password" name="current-password" autoComplete="current-password"
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••••••"
              />
            </div>

            <Button type="submit" disabled={loading} className="w-full mt-2">
              {loading ? "Authenticating..." : "Sign in"}
            </Button>
          </form>
        </div>

        <p className="text-center text-xs text-text-muted mt-6">
          Don&apos;t have an account?{" "}
          <Link href="/register" className="text-text-primary hover:underline">
            Register here
          </Link>
        </p>
      </div>
    </div>
  );
}
