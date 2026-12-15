"use client";

import React, { useState } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ApiClient, API_BASE_URL } from "@/lib/api";
import { MailCheck } from "lucide-react";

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

export default function RegisterPage() {
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [resending, setResending] = useState(false);
  const [resentMessage, setResentMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [verificationSent, setVerificationSent] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (password !== confirmPassword) {
      setError("Passwords do not match");
      return;
    }

    setLoading(true);
    try {
      const regRes = await ApiClient.request<{
        user_id: string;
        email: string;
        message: string;
        requires_verification: boolean;
      }>("/auth/register", {
        method: "POST",
        body: JSON.stringify({
          display_name: displayName,
          email,
          password,
          confirm_password: confirmPassword,
        }),
      });

      if (!regRes.success) {
        setError(regRes.error?.message || "Registration failed");
        setLoading(false);
        return;
      }

      setVerificationSent(true);
    } catch (err: any) {
      setError(err.message || "Failed to communicate with API server");
    } finally {
      setLoading(false);
    }
  };

  const handleResend = async () => {
    setResending(true);
    setResentMessage(null);
    try {
      await ApiClient.request("/auth/resend-verification", {
        method: "POST",
        body: JSON.stringify({ email }),
      });
      setResentMessage("Verification email resent. Check your inbox.");
    } finally {
      setResending(false);
    }
  };

  if (verificationSent) {
    return (
      <div className="min-h-screen bg-canvas flex flex-col justify-center items-center px-4">
        <div className="w-full max-w-sm p-6 rounded-[12px] border border-border-primary bg-surface-primary shadow-elevation-modal text-center">
          <div className="w-10 h-10 rounded-full border border-border-strong bg-surface-secondary flex items-center justify-center mx-auto mb-4">
            <MailCheck className="w-5 h-5 text-text-primary" />
          </div>
          <h1 className="text-lg font-medium tracking-tight text-text-primary mb-2">
            Check your email
          </h1>
          <p className="text-xs text-text-secondary leading-relaxed mb-5">
            We sent a verification link to{" "}
            <span className="text-text-primary font-mono">{email}</span>.
            Verify your email address to continue.
          </p>

          {resentMessage && (
            <div className="mb-4 p-2 rounded-[6px] bg-semantic-success/10 border border-semantic-success/30 text-xs text-semantic-success">
              {resentMessage}
            </div>
          )}

          <div className="space-y-2.5">
            <Button
              type="button"
              variant="secondary"
              className="w-full"
              disabled={resending}
              onClick={handleResend}
            >
              {resending ? "Sending..." : "Resend verification email"}
            </Button>
            <Link href="/login" className="block text-xs text-text-muted hover:text-text-primary pt-1">
              Back to sign in
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-canvas flex flex-col justify-center items-center px-4">
      <div className="w-full max-w-sm">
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
            Create your account
          </h1>
          <p className="text-xs text-text-muted mt-1">
            Verify your email to set up your first workspace
          </p>
        </div>

        <div className="p-6 rounded-[12px] border border-border-primary bg-surface-primary shadow-elevation-modal">
          {error && (
            <div className="mb-4 p-2.5 rounded-[6px] bg-semantic-danger/10 border border-semantic-danger/30 text-xs text-semantic-danger">
              {error}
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
              <label htmlFor="account-name" className="text-xs font-medium text-text-secondary block mb-1.5">
                Display name
              </label>
              <Input id="account-name" name="name" autoComplete="name"
                type="text"
                required
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                placeholder="Alex Morgan"
              />
            </div>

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
              <label htmlFor="account-new-password" className="text-xs font-medium text-text-secondary block mb-1.5">
                Password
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

            <div>
              <label htmlFor="account-confirm-password" className="text-xs font-medium text-text-secondary block mb-1.5">
                Confirm password
              </label>
              <Input id="account-confirm-password" name="confirm-password" autoComplete="new-password"
                type="password"
                required
                minLength={8}
                error={confirmPassword.length > 0 && password !== confirmPassword}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                placeholder="Re-enter password"
              />
            </div>

            <Button type="submit" disabled={loading} className="w-full mt-2">
              {loading ? "Creating account..." : "Get started"}
            </Button>
          </form>
        </div>

        <p className="text-center text-xs text-text-muted mt-6">
          Already have an account?{" "}
          <Link href="/login" className="text-text-primary hover:underline">
            Sign in
          </Link>
        </p>
      </div>
    </div>
  );
}
