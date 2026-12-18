import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { KeyRound, Mail, RefreshCw, Terminal } from "lucide-react";
import { api, ApiError, warmBackend } from "../lib/api";
import { ErrorAlert, SuccessAlert } from "../components/ui/Primitives";

interface DevOutboxResetItem {
  id: string;
  to: string;
  sent_at: string;
  token_type: string;
  token_status?: string;
  token?: string;
}

export function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [devOutbox, setDevOutbox] = useState<DevOutboxResetItem[] | null>(null);

  useEffect(() => {
    void warmBackend();
  }, []);

  const loadDevOutbox = useCallback(async (emailFilter: string) => {
    try {
      const q = emailFilter.trim() ? `?email=${encodeURIComponent(emailFilter.trim())}` : "";
      const res = await api.get<{ email_mode: string; items: DevOutboxResetItem[] }>(`/auth/dev-outbox${q}`);
      setDevOutbox(
        res.items.filter(
          (item) => item.token_type === "password_reset" && item.token_status !== "used" && item.token_status !== "expired"
        )
      );
    } catch {
      setDevOutbox(null);
    }
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    setSubmitting(true);
    try {
      const res = await api.post<{ message: string }>("/auth/forgot-password", { email: email.trim() });
      setSuccess(res.message);
      await loadDevOutbox(email);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Request failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen et-auth-backdrop flex items-center justify-center p-4">
      <div className="w-full max-w-md rounded-2xl border border-[#C6D0DB] bg-white/95 p-5 sm:p-7 space-y-5 shadow-[0_24px_60px_rgba(20,36,61,0.28)] backdrop-blur-md">
        <div className="text-center space-y-2">
          <KeyRound className="mx-auto h-8 w-8 text-[#172C4B]" />
          <h1 className="text-xl font-bold text-[#171717]">Reset Password</h1>
          <p className="text-xs text-[#404040]">Enter your account email to receive a single-use reset link.</p>
        </div>
        <ErrorAlert message={error} />
        <SuccessAlert message={success} />
        <form onSubmit={handleSubmit} className="space-y-4">
          <input
            type="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="investigator@lab.org"
            className="w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3.5 py-2.5 text-sm text-[#171717] placeholder-[#666666] focus:border-[#172C4B] focus:bg-white focus:outline-none"
          />
          <button
            type="submit"
            disabled={submitting}
            className="flex w-full cursor-pointer items-center justify-center gap-2 rounded-lg bg-[#172C4B] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#243E60] disabled:opacity-50"
          >
            <Mail className="h-4 w-4 text-[#B99A63]" />
            {submitting ? "Sending..." : "Send Reset Instructions"}
          </button>
        </form>

        {devOutbox !== null && devOutbox.length > 0 && (
          <div className="rounded-xl border border-[#B99A63]/55 bg-[#F6F8FB] p-3.5 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-semibold text-[#171717]">
              <span className="flex items-center gap-1.5">
                <Terminal className="h-3.5 w-3.5 text-[#7A5E2E]" /> Local Dev Outbox Reset Token
              </span>
              <button
                type="button"
                onClick={() => void loadDevOutbox(email)}
                className="inline-flex cursor-pointer items-center gap-1 text-[11px] text-[#333333] hover:underline"
              >
                <RefreshCw className="h-3 w-3" /> Refresh
              </button>
            </div>
            {devOutbox.slice(0, 1).map((item) => (
              <div key={item.id} className="rounded border border-[#C6D0DB] bg-white p-2 text-[11px] space-y-1.5">
                <div className="text-[#171717] truncate">{item.to}</div>
                {item.token && (
                  <div className="flex items-center justify-between gap-2 min-w-0">
                    <code className="flex-1 min-w-0 truncate font-mono text-[#202020]">{item.token}</code>
                    <Link
                      to={`/reset-password?token=${encodeURIComponent(item.token)}`}
                      className="shrink-0 rounded bg-[#172C4B] px-2.5 py-1 text-[11px] font-medium text-white hover:bg-[#243E60]"
                    >
                      Open Reset Form
                    </Link>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}

        <div className="text-center text-xs text-[#404040] flex flex-wrap justify-between gap-2">
          <Link to="/login" className="text-[#171717] font-semibold hover:underline">Back to Sign In</Link>
          <Link to="/reset-password" className="text-[#333333] hover:underline">Have a reset token?</Link>
        </div>
      </div>
    </div>
  );
}
