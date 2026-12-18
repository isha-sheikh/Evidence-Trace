import React, { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { KeyRound } from "lucide-react";
import { api, ApiError, warmBackend } from "../lib/api";
import { ErrorAlert, SuccessAlert } from "../components/ui/Primitives";

export function ResetPasswordPage() {
  const [params] = useSearchParams();
  const [token, setToken] = useState(params.get("token") || "");
  const [newPassword, setNewPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  useEffect(() => {
    void warmBackend();
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    if (newPassword !== confirm) {
      setError("Passwords do not match.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await api.post<{ message: string }>("/auth/reset-password", {
        token: token.trim(),
        new_password: newPassword,
      });
      setSuccess(res.message);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Password reset failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen et-auth-backdrop flex items-center justify-center p-4">
      <div className="w-full max-w-md rounded-2xl border border-[#C6D0DB] bg-white/95 p-5 sm:p-7 space-y-5 shadow-[0_24px_60px_rgba(20,36,61,0.28)] backdrop-blur-md">
        <div className="text-center space-y-2">
          <KeyRound className="mx-auto h-8 w-8 text-[#172C4B]" />
          <h1 className="text-xl font-bold text-[#171717]">Set New Password</h1>
          <p className="text-xs text-[#404040]">All existing active sessions will be invalidated after reset.</p>
        </div>
        <ErrorAlert message={error} />
        <SuccessAlert message={success} />
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-[#171717] mb-1">Reset Token</label>
            <input
              type="text"
              required
              value={token}
              onChange={(e) => setToken(e.target.value)}
              placeholder="Paste token from email"
              className="w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 font-mono text-xs text-[#171717] placeholder-[#666666] focus:border-[#172C4B] focus:bg-white focus:outline-none"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-[#171717] mb-1">New Password (10+ chars, Aa1!)</label>
            <input
              type="password"
              required
              minLength={10}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              className="w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-sm text-[#171717] focus:border-[#172C4B] focus:bg-white focus:outline-none"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-[#171717] mb-1">Confirm New Password</label>
            <input
              type="password"
              required
              minLength={10}
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
              className="w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-sm text-[#171717] focus:border-[#172C4B] focus:bg-white focus:outline-none"
            />
          </div>
          <button
            type="submit"
            disabled={submitting}
            className="w-full cursor-pointer rounded-lg bg-[#172C4B] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#243E60] disabled:opacity-50"
          >
            {submitting ? "Updating..." : "Update Password"}
          </button>
        </form>
        <div className="text-center text-xs">
          <Link to="/login" className="text-[#171717] font-semibold hover:underline">Return to Sign In</Link>
        </div>
      </div>
    </div>
  );
}
