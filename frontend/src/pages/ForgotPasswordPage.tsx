import React, { useCallback, useState } from "react";
import { Link } from "react-router-dom";
import { KeyRound, Mail, RefreshCw, Terminal } from "lucide-react";
import { api, ApiError } from "../lib/api";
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
    <div className="min-h-screen bg-[#050a14] forensic-grid-bg flex items-center justify-center p-4">
      <div className="forensic-card w-full max-w-md rounded-2xl p-7 space-y-5">
        <div className="text-center space-y-2">
          <KeyRound className="mx-auto h-8 w-8 text-cyan-400" />
          <h1 className="text-xl font-bold text-white">Reset Password</h1>
          <p className="text-xs text-slate-400">Enter your account email to receive a single-use reset link.</p>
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
            className="w-full rounded-lg border border-slate-700 bg-slate-950/80 px-3.5 py-2.5 text-sm text-white focus:border-cyan-400 focus:outline-none"
          />
          <button
            type="submit"
            disabled={submitting}
            className="flex w-full cursor-pointer items-center justify-center gap-2 rounded-lg bg-cyan-500 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
          >
            <Mail className="h-4 w-4" />
            {submitting ? "Sending..." : "Send Reset Instructions"}
          </button>
        </form>

        {devOutbox !== null && devOutbox.length > 0 && (
          <div className="rounded-xl border border-amber-500/35 bg-amber-950/25 p-3.5 space-y-2">
            <div className="flex items-center justify-between text-xs font-semibold text-amber-300">
              <span className="flex items-center gap-1.5">
                <Terminal className="h-3.5 w-3.5" /> Local Dev Outbox Reset Token
              </span>
              <button
                type="button"
                onClick={() => void loadDevOutbox(email)}
                className="inline-flex cursor-pointer items-center gap-1 text-[11px] text-amber-200 hover:underline"
              >
                <RefreshCw className="h-3 w-3" /> Refresh
              </button>
            </div>
            {devOutbox.slice(0, 1).map((item) => (
              <div key={item.id} className="rounded border border-slate-800 bg-slate-950/80 p-2 text-[11px] space-y-1.5">
                <div className="text-slate-300 truncate">{item.to}</div>
                {item.token && (
                  <div className="flex items-center justify-between gap-2">
                    <code className="truncate font-mono text-cyan-300">{item.token}</code>
                    <Link
                      to={`/reset-password?token=${encodeURIComponent(item.token)}`}
                      className="shrink-0 rounded bg-cyan-500/20 border border-cyan-400/40 px-2 py-1 text-[11px] font-medium text-cyan-200 hover:bg-cyan-500/30"
                    >
                      Open Reset Form
                    </Link>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}

        <div className="text-center text-xs text-slate-400 flex justify-between">
          <Link to="/login" className="text-cyan-400 hover:underline">Back to Sign In</Link>
          <Link to="/reset-password" className="text-teal-400 hover:underline">Have a reset token?</Link>
        </div>
      </div>
    </div>
  );
}
