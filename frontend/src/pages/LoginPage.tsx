import React, { useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { Lock, ShieldEllipsis } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { ApiError, SESSION_EXPIRED_NOTICE_KEY, warmBackend } from "../lib/api";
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
  const [backendWaking, setBackendWaking] = useState(false);

  useEffect(() => {
    const notice = sessionStorage.getItem(SESSION_EXPIRED_NOTICE_KEY);
    if (notice) {
      setSessionNotice(notice);
      sessionStorage.removeItem(SESSION_EXPIRED_NOTICE_KEY);
    }
    let active = true;
    const slowTimer = setTimeout(() => {
      if (active) setBackendWaking(true);
    }, 1500);
    void warmBackend().then(() => {
      clearTimeout(slowTimer);
      if (active) setBackendWaking(false);
    });
    return () => {
      active = false;
      clearTimeout(slowTimer);
    };
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;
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
    <div className="min-h-screen et-auth-backdrop flex items-center justify-center p-4">
      <div className="w-full max-w-md rounded-2xl border border-[#C6D0DB] bg-white/95 p-5 sm:p-7 space-y-5 sm:space-y-6 shadow-[0_24px_60px_rgba(20,36,61,0.28)] backdrop-blur-md">
        <div className="text-center space-y-2">
          <Link to="/" className="inline-flex items-center gap-2 text-[#171717] font-bold text-lg">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#172C4B] border border-[#B99A63]/60">
              <ShieldEllipsis className="h-5 w-5 text-white" />
            </span>
            EVIDENCE<span className="text-[#333333]">TRACE</span>
          </Link>
          <h1 className="text-xl font-bold text-[#171717]">Investigator Sign In</h1>
          <p className="text-xs text-[#404040]">JWT-authenticated access with RBAC and PostgreSQL RLS</p>
        </div>

        {sessionNotice && !error && (
          <div className="rounded-lg border border-[#B99A63]/50 bg-[#B99A63]/10 px-3.5 py-2.5 text-xs text-[#171717]">
            {sessionNotice}
          </div>
        )}
        {backendWaking && !error && (
          <div className="rounded-lg border border-[#9CB6D0] bg-[#EAF0F6] px-3.5 py-2.5 text-xs text-[#171717]">
            Connecting to the forensic API server (free-tier cold start can take 20–50 seconds)...
          </div>
        )}
        <ErrorAlert message={error} />
        {needsVerify && (
          <div className="rounded-lg border border-[#9CB6D0] bg-[#EAF0F6] px-3.5 py-2.5 text-xs text-[#171717] flex flex-wrap items-center justify-between gap-2">
            <span>Complete email verification before signing in.</span>
            <Link
              to={`/verify-email?email=${encodeURIComponent(email.trim())}`}
              className="shrink-0 font-semibold text-[#171717] underline"
            >
              Verify Email →
            </Link>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label htmlFor="login-email" className="block text-xs font-semibold text-[#171717] mb-1.5">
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
              className="w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3.5 py-2.5 text-sm text-[#171717] placeholder-[#666666] focus:border-[#172C4B] focus:bg-white focus:outline-none"
            />
          </div>
          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label htmlFor="login-password" className="block text-xs font-semibold text-[#171717]">
                Password
              </label>
              <Link to="/forgot-password" className="text-xs font-medium text-[#333333] hover:text-[#171717] hover:underline">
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
              className="w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3.5 py-2.5 text-sm text-[#171717] placeholder-[#666666] focus:border-[#172C4B] focus:bg-white focus:outline-none"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="flex w-full cursor-pointer items-center justify-center gap-2 rounded-lg bg-[#172C4B] px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-[#243E60] disabled:opacity-50"
          >
            <Lock className="h-4 w-4 text-[#B99A63]" />
            {submitting ? "Authenticating..." : "Sign In"}
          </button>
        </form>

        <div className="border-t border-[#EAF0F6] pt-4 text-center text-xs text-[#404040] space-y-2">
          <div>
            Need an investigator account?{" "}
            <Link to="/register" className="text-[#171717] font-semibold hover:underline">
              Register here
            </Link>
          </div>
          <div>
            Have a verification token?{" "}
            <Link to="/verify-email" className="text-[#333333] font-medium hover:underline">
              Verify Email
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}
