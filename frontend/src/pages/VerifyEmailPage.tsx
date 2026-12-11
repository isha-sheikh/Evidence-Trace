import React, { useCallback, useEffect, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { MailCheck, RefreshCw, Terminal } from "lucide-react";
import { api, ApiError } from "../lib/api";
import { ErrorAlert, SuccessAlert } from "../components/ui/Primitives";

interface DevOutboxItem {
  id: string;
  to: string;
  subject: string;
  sent_at: string;
  token_type: string;
  verification_url?: string;
  token?: string;
}

export function VerifyEmailPage() {
  const [params] = useSearchParams();
  const location = useLocation();
  const navState = (location.state as { notice?: string; deliveryMode?: string } | null) || null;

  const [token, setToken] = useState(params.get("token") || "");
  const [resendEmail, setResendEmail] = useState(params.get("email") || "");
  const [submitting, setSubmitting] = useState(false);
  const [resending, setResending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(navState?.notice || null);
  const [devOutbox, setDevOutbox] = useState<DevOutboxItem[] | null>(null);

  const loadDevOutbox = useCallback(async (emailFilter: string) => {
    try {
      const q = emailFilter.trim() ? `?email=${encodeURIComponent(emailFilter.trim())}` : "";
      const res = await api.get<{ email_mode: string; items: DevOutboxItem[] }>(`/auth/dev-outbox${q}`);
      setDevOutbox(res.items.filter((item) => item.token_type === "email_verify"));
    } catch {
      // Disabled in production, test, or SMTP mode (returns 404)
      setDevOutbox(null);
    }
  }, []);

  const verifyToken = async (tok: string) => {
    setError(null);
    setSuccess(null);
    setSubmitting(true);
    try {
      const res = await api.post<{ message: string }>("/auth/verify-email", { token: tok.trim() });
      setSuccess(res.message);
      await loadDevOutbox(resendEmail);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Email verification failed.");
    } finally {
      setSubmitting(false);
    }
  };

  useEffect(() => {
    const initial = params.get("token");
    if (initial) {
      void verifyToken(initial);
    } else {
      void loadDevOutbox(params.get("email") || "");
    }
  }, [params, loadDevOutbox]);

  const handleResend = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    setResending(true);
    try {
      const res = await api.post<{ message: string; delivery_mode?: string }>("/auth/resend-verification", {
        email: resendEmail.trim(),
      });
      setSuccess(res.message);
      await loadDevOutbox(resendEmail);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to resend verification email.");
    } finally {
      setResending(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#050a14] forensic-grid-bg flex items-center justify-center p-4">
      <div className="forensic-card w-full max-w-md rounded-2xl p-7 space-y-5">
        <div className="text-center space-y-2">
          <MailCheck className="mx-auto h-8 w-8 text-teal-400" />
          <h1 className="text-xl font-bold text-white">Verify Email Address</h1>
          <p className="text-xs text-slate-400">Confirm your email to activate EvidenceTrace access.</p>
        </div>

        <ErrorAlert message={error} />
        <SuccessAlert message={success} />

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void verifyToken(token);
          }}
          className="space-y-3"
        >
          <input
            type="text"
            required
            value={token}
            onChange={(e) => setToken(e.target.value)}
            placeholder="Paste verification token"
            className="w-full rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 font-mono text-xs text-white focus:border-cyan-400 focus:outline-none"
          />
          <button
            type="submit"
            disabled={submitting}
            className="w-full cursor-pointer rounded-lg bg-cyan-500 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
          >
            {submitting ? "Verifying..." : "Verify Token"}
          </button>
        </form>

        <form onSubmit={handleResend} className="border-t border-slate-800 pt-4 space-y-2.5">
          <div className="text-xs text-slate-400">Need a fresh verification link?</div>
          <div className="flex gap-2">
            <input
              type="email"
              required
              value={resendEmail}
              onChange={(e) => setResendEmail(e.target.value)}
              placeholder="your@email.org"
              className="flex-1 rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white focus:border-cyan-400 focus:outline-none"
            />
            <button
              type="submit"
              disabled={resending}
              className="cursor-pointer rounded-lg border border-cyan-500/40 px-3 py-2 text-xs font-medium text-cyan-300 hover:bg-cyan-500/10 disabled:opacity-50"
            >
              {resending ? "Sending..." : "Resend"}
            </button>
          </div>
        </form>

        {devOutbox !== null && (
          <div className="rounded-xl border border-amber-500/35 bg-amber-950/25 p-3.5 space-y-2.5">
            <div className="flex items-center justify-between text-xs font-semibold text-amber-300">
              <span className="flex items-center gap-1.5">
                <Terminal className="h-3.5 w-3.5" />
                Local Dev Outbox (SMTP Not Configured)
              </span>
              <button
                type="button"
                onClick={() => void loadDevOutbox(resendEmail)}
                className="inline-flex cursor-pointer items-center gap-1 text-[11px] text-amber-200 hover:underline"
              >
                <RefreshCw className="h-3 w-3" /> Refresh
              </button>
            </div>
            <p className="text-[11px] text-amber-100/80 leading-relaxed">
              Backend is running with <code className="font-mono">EMAIL_MODE=outbox</code>, so no email is sent to
              Gmail. Configure <code className="font-mono">EMAIL_MODE=smtp</code> and Gmail App Password variables in{" "}
              <code className="font-mono">.env</code> for real delivery.
            </p>
            {devOutbox.length === 0 ? (
              <div className="text-[11px] text-slate-400">No outbox verification emails found for this address yet.</div>
            ) : (
              <div className="space-y-2">
                {devOutbox.slice(0, 2).map((item) => (
                  <div key={item.id} className="rounded-lg border border-slate-800 bg-slate-950/80 p-2.5 text-[11px] space-y-1.5">
                    <div className="flex items-center justify-between text-slate-300">
                      <span className="truncate font-medium">{item.to}</span>
                      <span className="text-slate-500">{new Date(item.sent_at).toLocaleTimeString()}</span>
                    </div>
                    {item.token && (
                      <div className="flex items-center gap-2">
                        <code className="flex-1 truncate font-mono text-cyan-300">{item.token}</code>
                        <button
                          type="button"
                          onClick={() => {
                            if (item.token) {
                              setToken(item.token);
                              void verifyToken(item.token);
                            }
                          }}
                          className="shrink-0 cursor-pointer rounded bg-cyan-500/20 border border-cyan-400/40 px-2 py-1 text-[11px] font-medium text-cyan-200 hover:bg-cyan-500/30"
                        >
                          Verify Now
                        </button>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        <div className="text-center text-xs">
          <Link to="/login" className="text-cyan-400 hover:underline">Proceed to Sign In</Link>
        </div>
      </div>
    </div>
  );
}
