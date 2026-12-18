import React, { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ShieldEllipsis, UserPlus } from "lucide-react";
import { api, ApiError, warmBackend } from "../lib/api";
import { ErrorAlert, SuccessAlert } from "../components/ui/Primitives";

export function RegisterPage() {
  const navigate = useNavigate();
  const [form, setForm] = useState({
    full_name: "",
    email: "",
    organization: "Digital Forensics Unit",
    badge_number: "",
    password: "",
    confirm_password: "",
  });
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  useEffect(() => {
    void warmBackend();
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submitting) return;
    setError(null);
    setSuccess(null);

    if (form.password !== form.confirm_password) {
      setError("Passwords do not match.");
      return;
    }
    if (form.password.length < 10) {
      setError("Password must be at least 10 characters including upper, lower, digit, and special character.");
      return;
    }

    setSubmitting(true);
    try {
      const res = await api.post<{ message: string; delivery_mode?: string }>("/auth/register", {
        email: form.email.trim(),
        full_name: form.full_name.trim(),
        organization: form.organization.trim(),
        badge_number: form.badge_number.trim() || null,
        password: form.password,
      });
      setSuccess(res.message);
      const q = new URLSearchParams({ email: form.email.trim() });
      if (res.delivery_mode) q.set("mode", res.delivery_mode);
      navigate(`/verify-email?${q.toString()}`, {
        state: { notice: res.message, deliveryMode: res.delivery_mode },
      });
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Registration failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen et-auth-backdrop flex items-center justify-center p-4">
      <div className="w-full max-w-lg rounded-2xl border border-[#C6D0DB] bg-white/95 p-5 sm:p-7 space-y-5 shadow-[0_24px_60px_rgba(20,36,61,0.28)] backdrop-blur-md">
        <div className="text-center space-y-1.5">
          <Link to="/" className="inline-flex items-center gap-2 text-[#171717] font-bold text-lg">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#172C4B] border border-[#B99A63]/60">
              <ShieldEllipsis className="h-5 w-5 text-white" />
            </span>
            EVIDENCE<span className="text-[#333333]">TRACE</span>
          </Link>
          <h1 className="text-xl font-bold text-[#171717]">Create Forensic Account</h1>
          <p className="text-xs text-[#404040]">
            New accounts start as Forensic Investigator and require email verification before sign-in.
          </p>
        </div>

        <ErrorAlert message={error} />
        <SuccessAlert message={success} />

        <form onSubmit={handleSubmit} className="space-y-3.5">
          <div className="grid gap-3.5 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-semibold text-[#171717] mb-1">Full Name</label>
              <input
                type="text"
                required
                minLength={2}
                value={form.full_name}
                onChange={(e) => setForm({ ...form, full_name: e.target.value })}
                className="w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-sm text-[#171717] placeholder-[#666666] focus:border-[#172C4B] focus:bg-white focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-[#171717] mb-1">Badge / Analyst ID</label>
              <input
                type="text"
                value={form.badge_number}
                onChange={(e) => setForm({ ...form, badge_number: e.target.value })}
                placeholder="Optional (e.g. INV-402)"
                className="w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-sm text-[#171717] placeholder-[#666666] focus:border-[#172C4B] focus:bg-white focus:outline-none"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-[#171717] mb-1">Email Address</label>
            <input
              type="email"
              required
              value={form.email}
              onChange={(e) => setForm({ ...form, email: e.target.value })}
              className="w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-sm text-[#171717] placeholder-[#666666] focus:border-[#172C4B] focus:bg-white focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-[#171717] mb-1">Organization / Lab</label>
            <input
              type="text"
              required
              minLength={2}
              value={form.organization}
              onChange={(e) => setForm({ ...form, organization: e.target.value })}
              className="w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-sm text-[#171717] placeholder-[#666666] focus:border-[#172C4B] focus:bg-white focus:outline-none"
            />
          </div>

          <div className="grid gap-3.5 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-semibold text-[#171717] mb-1">Password</label>
              <input
                type="password"
                required
                minLength={10}
                value={form.password}
                onChange={(e) => setForm({ ...form, password: e.target.value })}
                placeholder="10+ chars, Aa1!"
                className="w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-sm text-[#171717] placeholder-[#666666] focus:border-[#172C4B] focus:bg-white focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-[#171717] mb-1">Confirm Password</label>
              <input
                type="password"
                required
                minLength={10}
                value={form.confirm_password}
                onChange={(e) => setForm({ ...form, confirm_password: e.target.value })}
                className="w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-sm text-[#171717] placeholder-[#666666] focus:border-[#172C4B] focus:bg-white focus:outline-none"
              />
            </div>
          </div>

          <p className="text-[11px] text-[#404040]">
            By registering, you agree to our{" "}
            <Link to="/terms" className="text-[#171717] font-medium hover:underline">Terms &amp; Conditions</Link> and{" "}
            <Link to="/privacy" className="text-[#171717] font-medium hover:underline">Privacy Policy</Link>.
          </p>

          <button
            type="submit"
            disabled={submitting}
            className="flex w-full cursor-pointer items-center justify-center gap-2 rounded-lg bg-[#172C4B] px-4 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-[#243E60] disabled:opacity-50"
          >
            <UserPlus className="h-4 w-4 text-[#B99A63]" />
            {submitting ? "Creating Account..." : "Register Account"}
          </button>
        </form>

        <div className="border-t border-[#EAF0F6] pt-3 text-center text-xs text-[#404040]">
          Already verified?{" "}
          <Link to="/login" className="text-[#171717] font-semibold hover:underline">Sign In</Link>
        </div>
      </div>
    </div>
  );
}
