import React, { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { Lock, ShieldEllipsis } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { ApiError, SESSION_EXPIRED_NOTICE_KEY } from "../lib/api";
import { trackEvent } from "../lib/analytics";
import { ErrorAlert } from "../components/ui/Primitives";

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [params] = useSearchParams();
  const fromPath = (location.state as { from?: string } | null)?.from;
  const safeRedirect = fromPath && fromPath.startsWith("/") && !fromPath.startsWith("//") ? fromPath : "/dashboard";
  const [email, setEmail] = useState(params.get("email") || "");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sessionNotice, setSessionNotice] = useState<string | null>(null);
  const [needsVerify, setNeedsVerify] = useState(false);

  useEffect(() => {
    const notice = sessionStorage.getItem(SESSION_EXPIRED_NOTICE_KEY);
    if (notice) {
      setSessionNotice(notice);
      sessionStorage.removeItem(SESSION_EXPIRED_NOTICE_KEY);
    }
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNeedsVerify(false);
    if (!email.trim() || !password) {
      setError("Please enter both email and password.");
      return;
    }
    setSubmitting(true);
    try {
      await login(email.trim(), password);
      trackEvent("user_login", "/login");
      navigate(safeRedirect, { replace: true });
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.detail);
        if (err.status === 403 && err.detail.toLowerCase().includes("verified")) {
          setNeedsVerify(true);
        }
      } else {
        setError("Unable to sign in. Confirm the backend API server is running.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#050a14] forensic-grid-bg flex items-center justify-center p-4">
      <div className="forensic-card forensic-card-glow w-full max-w-md rounded-2xl p-7 space-y-6">
        <div className="text-center space-y-2">
          <Link to="/" className="inline-flex items-center gap-2 text-white font-bold text-lg">
            <ShieldEllipsis className="h-6 w-6 text-cyan-400" />
            EVIDENCE<span className="text-cyan-400">TRACE</span>
          </Link>
          <h1 className="text-xl font-bold text-white">Investigator Sign In</h1>
          <p className="text-xs text-slate-400">JWT-authenticated access with RBAC and PostgreSQL RLS</p>
        </div>

        {sessionNotice && !error && (
          <div className="rounded-lg border border-amber-500/35 bg-amber-950/30 px-3.5 py-2.5 text-xs text-amber-200">
            {sessionNotice}
          </div>
        )}
        <ErrorAlert message={error} />
        {needsVerify && (
          <div className="rounded-lg border border-cyan-500/35 bg-cyan-950/30 px-3.5 py-2.5 text-xs text-cyan-200 flex items-center justify-between gap-2">
            <span>Complete email verification before signing in.</span>
            <Link
              to={`/verify-email?email=${encodeURIComponent(email.trim())}`}
              className="shrink-0 font-semibold text-cyan-300 hover:underline"
            >
              Verify Email →
            </Link>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label htmlFor="login-email" className="block text-xs font-medium text-slate-300 mb-1.5">
              Work Email
            </label>
            <input
              id="login-email"
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="investigator@lab.org"
              className="w-full rounded-lg border border-slate-700 bg-slate-950/80 px-3.5 py-2.5 text-sm text-white placeholder-slate-500 focus:border-cyan-400 focus:outline-none"
            />
          </div>
          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label htmlFor="login-password" className="block text-xs font-medium text-slate-300">
                Password
              </label>
              <Link to="/forgot-password" className="text-xs text-cyan-400 hover:underline">
                Forgot password?
              </Link>
            </div>
            <input
              id="login-password"
              type="password"
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter your password"
              className="w-full rounded-lg border border-slate-700 bg-slate-950/80 px-3.5 py-2.5 text-sm text-white placeholder-slate-500 focus:border-cyan-400 focus:outline-none"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="flex w-full cursor-pointer items-center justify-center gap-2 rounded-lg bg-cyan-500 px-4 py-2.5 text-sm font-semibold text-slate-950 transition hover:bg-cyan-400 disabled:opacity-50"
          >
            <Lock className="h-4 w-4" />
            {submitting ? "Authenticating..." : "Sign In"}
          </button>
        </form>

        <div className="border-t border-slate-800 pt-4 text-center text-xs text-slate-400 space-y-2">
          <div>
            Need an investigator account?{" "}
            <Link to="/register" className="text-cyan-400 font-medium hover:underline">
              Register here
            </Link>
          </div>
          <div>
            Have a verification token?{" "}
            <Link to="/verify-email" className="text-teal-400 hover:underline">
              Verify Email
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
