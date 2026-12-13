import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { KeyRound, Moon, Save, Sun, Trash2, UserCog } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { Badge, Card, ErrorAlert, SuccessAlert } from "../components/ui/Primitives";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";
import { api, ApiError, setStoredToken } from "../lib/api";

export function SettingsPage() {
  const { user, refreshUser } = useAuth();
  const { theme, setTheme } = useTheme();
  const navigate = useNavigate();

  const [fullName, setFullName] = useState(user?.full_name || "");
  const [organization, setOrganization] = useState(user?.organization || "");
  const [badgeNumber, setBadgeNumber] = useState(user?.badge_number || "");
  const [analyticsOptIn, setAnalyticsOptIn] = useState(user?.analytics_opt_in ?? true);

  useEffect(() => {
    if (user) {
      setFullName(user.full_name);
      setOrganization(user.organization);
      setBadgeNumber(user.badge_number || "");
      setAnalyticsOptIn(user.analytics_opt_in);
    }
  }, [user]);

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");

  const [deletePassword, setDeletePassword] = useState("");
  const [deletePhrase, setDeletePhrase] = useState("");

  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const handleProfileSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    try {
      await api.patch("/auth/me", {
        full_name: fullName.trim(),
        organization: organization.trim(),
        badge_number: badgeNumber.trim() || null,
        analytics_opt_in: analyticsOptIn,
      });
      await refreshUser();
      setSuccess("Profile settings updated.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to update profile.");
    }
  };

  const handlePasswordChange = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    try {
      const res = await api.post<{ message: string; access_token?: string }>("/auth/change-password", {
        current_password: currentPassword,
        new_password: newPassword,
      });
      if (res.access_token) {
        setStoredToken(res.access_token);
      }
      setCurrentPassword("");
      setNewPassword("");
      setSuccess(res.message);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Password change failed.");
    }
  };

  const handleDeleteAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    try {
      await api.post("/auth/delete-account", {
        password: deletePassword,
        confirmation_phrase: deletePhrase,
      });
      setStoredToken(null);
      navigate("/");
      window.location.reload();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Account deletion blocked or failed.");
    }
  };

  return (
    <AppShell title="Profile & Settings" subtitle="Manage analyst profile, Dark/Light theme, password rotation, telemetry preferences, and account deletion">
      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      <Card glow className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-white flex items-center gap-2">
              {theme === "dark" ? <Moon className="h-4 w-4 text-cyan-400" /> : <Sun className="h-4 w-4 text-amber-400" />}
              Interface Theme Preference
            </h2>
            <p className="text-xs text-slate-400 mt-1">
              Switch between Forensic Dark Mode and Daylight Light Mode. Saved automatically to your account profile across refreshes and future logins.
            </p>
          </div>
          <Badge variant={theme === "dark" ? "cyan" : "amber"}>
            Active: {theme === "dark" ? "Dark Mode" : "Light Mode"}
          </Badge>
        </div>
        <div className="flex flex-wrap gap-3">
          <button
            type="button"
            onClick={() => {
              void setTheme("dark");
              setSuccess("Switched to Forensic Dark Mode and saved preference.");
            }}
            className={`inline-flex cursor-pointer items-center gap-2 rounded-lg border px-4 py-2 text-xs font-semibold transition ${
              theme === "dark"
                ? "border-cyan-400 bg-cyan-500/20 text-cyan-200"
                : "border-slate-700 bg-slate-950/70 text-slate-300 hover:border-cyan-400"
            }`}
          >
            <Moon className="h-4 w-4" /> Dark Mode (Forensic Navy)
          </button>
          <button
            type="button"
            onClick={() => {
              void setTheme("light");
              setSuccess("Switched to Light Mode and saved preference.");
            }}
            className={`inline-flex cursor-pointer items-center gap-2 rounded-lg border px-4 py-2 text-xs font-semibold transition ${
              theme === "light"
                ? "border-cyan-500 bg-cyan-500/20 text-cyan-200"
                : "border-slate-700 bg-slate-950/70 text-slate-300 hover:border-cyan-400"
            }`}
          >
            <Sun className="h-4 w-4" /> Light Mode (High Contrast)
          </button>
        </div>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <h2 className="text-sm font-semibold text-white mb-4 flex items-center gap-2">
            <UserCog className="h-4 w-4 text-cyan-400" /> Analyst Profile
          </h2>
          <form onSubmit={handleProfileSave} className="space-y-3.5">
            <div>
              <label className="block text-xs text-slate-300 mb-1">Full Name</label>
              <input
                type="text"
                required
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-sm text-white"
              />
            </div>
            <div>
              <label className="block text-xs text-slate-300 mb-1">Organization</label>
              <input
                type="text"
                required
                value={organization}
                onChange={(e) => setOrganization(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-sm text-white"
              />
            </div>
            <div>
              <label className="block text-xs text-slate-300 mb-1">Badge Number</label>
              <input
                type="text"
                value={badgeNumber}
                onChange={(e) => setBadgeNumber(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-sm text-white"
              />
            </div>
            <label className="flex items-center gap-2 text-xs text-slate-300 pt-1">
              <input
                type="checkbox"
                checked={analyticsOptIn}
                onChange={(e) => setAnalyticsOptIn(e.target.checked)}
                className="rounded border-slate-600"
              />
              Enable anonymous UI usage analytics (security audit logs always remain active)
            </label>
            <button
              type="submit"
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400"
            >
              <Save className="h-3.5 w-3.5" /> Save Profile
            </button>
          </form>
        </Card>

        <Card>
          <h2 className="text-sm font-semibold text-white mb-4 flex items-center gap-2">
            <KeyRound className="h-4 w-4 text-teal-400" /> Rotate Password
          </h2>
          <form onSubmit={handlePasswordChange} className="space-y-3.5">
            <div>
              <label className="block text-xs text-slate-300 mb-1">Current Password</label>
              <input
                type="password"
                required
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-sm text-white"
              />
            </div>
            <div>
              <label className="block text-xs text-slate-300 mb-1">New Password (10+ chars, Aa1!)</label>
              <input
                type="password"
                required
                minLength={10}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-sm text-white"
              />
            </div>
            <button
              type="submit"
              className="cursor-pointer rounded-lg border border-teal-400/40 bg-teal-500/15 px-4 py-2 text-xs font-semibold text-teal-200 hover:bg-teal-500/25"
            >
              Change Password
            </button>
          </form>
        </Card>
      </div>

      <Card className="border-rose-500/30">
        <h2 className="text-sm font-semibold text-rose-300 mb-2 flex items-center gap-2">
          <Trash2 className="h-4 w-4" /> Delete Account (With Evidence-Retention Safeguards)
        </h2>
        <p className="text-xs text-slate-400 mb-4">
          Account deletion is blocked if you currently hold active custody of any evidence item or have pending custody
          transfers. Immutable forensic provenance, hashes, and audit logs are retained and anonymized per legal chain
          policy.
        </p>
        <form onSubmit={handleDeleteAccount} className="grid gap-3 sm:grid-cols-3">
          <input
            type="password"
            required
            value={deletePassword}
            onChange={(e) => setDeletePassword(e.target.value)}
            placeholder="Confirm password"
            className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white"
          />
          <input
            type="text"
            required
            value={deletePhrase}
            onChange={(e) => setDeletePhrase(e.target.value)}
            placeholder='Type "DELETE MY ACCOUNT"'
            className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 font-mono text-xs text-white"
          />
          <button
            type="submit"
            className="cursor-pointer rounded-lg bg-rose-600 px-4 py-2 text-xs font-semibold text-white hover:bg-rose-500"
          >
            Permanently Delete Account
          </button>
        </form>
      </Card>
    </AppShell>
  );
}
