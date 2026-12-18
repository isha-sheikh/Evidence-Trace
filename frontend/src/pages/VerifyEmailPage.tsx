import React, { useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { ArrowRight, MailCheck, RefreshCw, Terminal } from "lucide-react";
import { api, ApiError, warmBackend } from "../lib/api";
import { Badge, ErrorAlert, SuccessAlert } from "../components/ui/Primitives";

interface DevOutboxItem {
  id: string;
  to: string;
  subject: string;
  sent_at: string;
  token_type: string;
  token_status?: "active" | "used" | "expired" | "verified" | "unknown";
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
  const [verified, setVerified] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(navState?.notice || null);
  const [devOutbox, setDevOutbox] = useState<DevOutboxItem[] | null>(null);

  // Prevent React 18 StrictMode double-invocation from consuming the single-use token twice
  const lastAutoVerifiedTokenRef = useRef<string | null>(null);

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

  const verifyToken = useCallback(
    async (tok: string) => {
      const cleaned = tok.trim();
      if (cleaned.length < 16) {
        setError("Please enter a valid verification token (at least 16 characters).");
        return;
      }
      setError(null);
      setSuccess(null);
      setSubmitting(true);
      try {
        const res = await api.post<{ message: string }>("/auth/verify-email", { token: cleaned });
        setVerified(true);
        setSuccess(res.message);
        await loadDevOutbox(resendEmail);
      } catch (err) {
        if (err instanceof ApiError) {
          setError(err.detail);
          if (err.detail.toLowerCase().includes("already verified")) {
            setVerified(true);
          }
        } else {
          setError("Unable to reach the backend verification service. Confirm the API server is running.");
        }
      } finally {
        setSubmitting(false);
      }
    },
    [loadDevOutbox, resendEmail]
  );

  useEffect(() => {
    void warmBackend();
  }, []);

  useEffect(() => {
    const initial = params.get("token");
    if (initial) {
      if (lastAutoVerifiedTokenRef.current !== initial) {
        lastAutoVerifiedTokenRef.current = initial;
        setToken(initial);
        void verifyToken(initial);
      }
    } else {
      void loadDevOutbox(params.get("email") || "");
    }
  }, [params, loadDevOutbox, verifyToken]);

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
      setToken("");
      await loadDevOutbox(resendEmail);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.detail
          : "Unable to resend verification email. Confirm the backend server is running."
      );
    } finally {
      setResending(false);
    }
  };

  const loginUrl = resendEmail.trim()
    ? `/login?email=${encodeURIComponent(resendEmail.trim())}`
    : "/login";

  return (
    <div className="min-h-screen et-auth-backdrop flex items-center justify-center p-4">
      <div className="w-full max-w-md rounded-2xl border border-[#C6D0DB] bg-white/95 p-5 sm:p-7 space-y-5 shadow-[0_24px_60px_rgba(20,36,61,0.28)] backdrop-blur-md">
        <div className="text-center space-y-2">
          <MailCheck className="mx-auto h-8 w-8 text-[#172C4B]" />
          <h1 className="text-xl font-bold text-[#171717]">Verify Email Address</h1>
          <p className="text-xs text-[#404040]">Confirm your email to activate EvidenceTrace access.</p>
        </div>

        <ErrorAlert message={error} />
        <SuccessAlert message={success} />

        {verified && (
          <Link
            to={loginUrl}
            className="flex w-full items-center justify-center gap-2 rounded-lg bg-emerald-700 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-emerald-800"
          >
            Proceed to Sign In <ArrowRight className="h-4 w-4" />
          </Link>
        )}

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
            className="w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 font-mono text-xs text-[#171717] placeholder-[#666666] focus:border-[#172C4B] focus:bg-white focus:outline-none"
          />
          <button
            type="submit"
            disabled={submitting}
            className="w-full cursor-pointer rounded-lg bg-[#172C4B] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#243E60] disabled:opacity-50"
          >
            {submitting ? "Verifying..." : "Verify Token"}
          </button>
        </form>

        <form onSubmit={handleResend} className="border-t border-[#EAF0F6] pt-4 space-y-2.5">
          <div className="text-xs text-[#333333]">Need a fresh verification link?</div>
          <div className="flex flex-col sm:flex-row gap-2">
            <input
              type="email"
              required
              value={resendEmail}
              onChange={(e) => setResendEmail(e.target.value)}
              placeholder="your@email.org"
              className="w-full sm:flex-1 min-w-0 rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs text-[#171717] placeholder-[#666666] focus:border-[#172C4B] focus:bg-white focus:outline-none"
            />
            <button
              type="submit"
              disabled={resending}
              className="cursor-pointer rounded-lg border border-[#172C4B]/40 bg-[#EAF0F6] px-3 py-2 text-xs font-semibold text-[#171717] hover:bg-[#C6D0DB]/50 disabled:opacity-50 shrink-0"
            >
              {resending ? "Sending..." : "Resend"}
            </button>
          </div>
        </form>

        {devOutbox !== null && (
          <div className="rounded-xl border border-[#B99A63]/55 bg-[#F6F8FB] p-3.5 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-semibold text-[#171717]">
              <span className="flex items-center gap-1.5">
                <Terminal className="h-3.5 w-3.5 text-[#7A5E2E]" />
                Local Dev Outbox (SMTP Not Configured)
              </span>
              <button
                type="button"
                onClick={() => void loadDevOutbox(resendEmail)}
                className="inline-flex cursor-pointer items-center gap-1 text-[11px] text-[#333333] hover:underline"
              >
                <RefreshCw className="h-3 w-3" /> Refresh
              </button>
            </div>
            <p className="text-[11px] text-[#404040] leading-relaxed">
              Backend is running with <code className="font-mono text-[#171717]">EMAIL_MODE=outbox</code>, so emails are saved locally
              instead of sent over Gmail SMTP. Click <strong>Verify Now</strong> on your latest active token below.
            </p>
            {devOutbox.length === 0 ? (
              <div className="text-[11px] text-[#404040]">No outbox verification emails found for this address yet.</div>
            ) : (
              <div className="space-y-2">
                {devOutbox.slice(0, 3).map((item) => {
                  const status = item.token_status || "unknown";
                  const canVerify = status === "active" || status === "unknown";
                  return (
                    <div key={item.id} className="rounded-lg border border-[#C6D0DB] bg-white p-2.5 text-[11px] space-y-1.5">
                      <div className="flex items-center justify-between gap-2 text-[#171717]">
                        <span className="truncate font-medium">{item.to}</span>
                        <Badge
                          variant={
                            status === "active"
                              ? "cyan"
                              : status === "verified"
                              ? "emerald"
                              : status === "expired"
                              ? "red"
                              : "slate"
                          }
                        >
                          {status === "active"
                            ? "Active"
                            : status === "verified"
                            ? "Verified"
                            : status === "used"
                            ? "Superseded"
                            : status === "expired"
                            ? "Expired"
                            : "Outbox"}
                        </Badge>
                      </div>
                      {item.token && (
                        <div className="flex items-center gap-2 min-w-0">
                          <code className="flex-1 min-w-0 truncate font-mono text-[#202020]">{item.token}</code>
                          {canVerify ? (
                            <button
                              type="button"
                              disabled={submitting}
                              onClick={() => {
                                if (item.token) {
                                  setToken(item.token);
                                  void verifyToken(item.token);
                                }
                              }}
                              className="shrink-0 cursor-pointer rounded bg-[#172C4B] px-2.5 py-1 text-[11px] font-medium text-white hover:bg-[#243E60] disabled:opacity-50"
                            >
                              Verify Now
                            </button>
                          ) : (
                            <span className="shrink-0 text-[10px] text-[#404040]">
                              {status === "verified" ? "Account active" : "Inactive"}
                            </span>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}

        <div className="text-center text-xs">
          <Link to={loginUrl} className="text-[#171717] font-semibold hover:underline">Proceed to Sign In</Link>
        </div>
      </div>
    </div>
  );
}
