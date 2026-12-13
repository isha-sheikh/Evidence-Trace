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
            <h2 className="text-sm font-semibold text-[#171717] dark:text-white flex items-center gap-2">
              {theme === "light" ? <Sun className="h-4 w-4 text-[#7A5E2E]" /> : <Moon className="h-4 w-4 text-[#9CB6D0]" />}
              Interface Theme Preference
            </h2>
            <p className="text-xs text-[#404040] dark:text-[#C6D0DB] mt-1">
              Switch between Blue-White Architectural Workspace (Daylight) and Midnight Navy Contrast. Saved automatically to your account profile across refreshes and future logins.
            </p>
          </div>
          <Badge variant={theme === "light" ? "cyan" : "amber"}>
            Active: {theme === "light" ? "Blue-White Daylight" : "Midnight Navy"}
          </Badge>
        </div>
        <div className="flex flex-col sm:flex-row flex-wrap gap-3">
          <button
            type="button"
            onClick={() => {
              void setTheme("light");
              setSuccess("Switched to Blue-White Architectural Workspace and saved preference.");
            }}
            className={`inline-flex w-full sm:w-auto justify-center cursor-pointer items-center gap-2 rounded-lg border px-4 py-2.5 sm:py-2 text-xs font-semibold transition ${
              theme === "light"
                ? "border-[#172C4B] bg-[#172C4B] text-white"
                : "border-[#C6D0DB] bg-white text-[#171717] hover:border-[#172C4B] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#EAF0F6]"
            }`}
          >
            <Sun className="h-4 w-4 text-[#B99A63]" /> Architectural Blue &amp; White (Default)
          </button>
          <button
            type="button"
            onClick={() => {
              void setTheme("dark");
              setSuccess("Switched to Midnight Navy Contrast and saved preference.");
            }}
            className={`inline-flex w-full sm:w-auto justify-center cursor-pointer items-center gap-2 rounded-lg border px-4 py-2.5 sm:py-2 text-xs font-semibold transition ${
              theme === "dark"
                ? "border-[#B99A63] bg-[#172C4B] text-white"
                : "border-[#C6D0DB] bg-[#F6F8FB] text-[#171717] hover:border-[#172C4B] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#EAF0F6]"
            }`}
          >
            <Moon className="h-4 w-4" /> Midnight Navy Contrast
          </button>
        </div>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <h2 className="text-sm font-semibold text-[#171717] dark:text-white mb-4 flex items-center gap-2">
            <UserCog className="h-4 w-4 text-[#171717] dark:text-[#B99A63]" /> Analyst Profile
          </h2>
          <form onSubmit={handleProfileSave} className="space-y-3.5">
            <div>
              <label className="block text-xs font-semibold text-[#171717] dark:text-[#EAF0F6] mb-1">Full Name</label>
              <input
                type="text"
                required
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                className="et-input w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-sm text-[#171717]"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-[#171717] dark:text-[#EAF0F6] mb-1">Organization</label>
              <input
                type="text"
                required
                value={organization}
                onChange={(e) => setOrganization(e.target.value)}
                className="et-input w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-sm text-[#171717]"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-[#171717] dark:text-[#EAF0F6] mb-1">Badge Number</label>
              <input
                type="text"
                value={badgeNumber}
                onChange={(e) => setBadgeNumber(e.target.value)}
                className="et-input w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-sm text-[#171717]"
              />
            </div>
            <label className="flex items-center gap-2 text-xs text-[#333333] dark:text-[#C6D0DB] pt-1">
              <input
                type="checkbox"
                checked={analyticsOptIn}
                onChange={(e) => setAnalyticsOptIn(e.target.checked)}
                className="rounded border-[#C6D0DB]"
              />
              Enable anonymous UI usage analytics (security audit logs always remain active)
            </label>
            <button
              type="submit"
              className="inline-flex w-full sm:w-auto justify-center cursor-pointer items-center gap-1.5 rounded-lg bg-[#172C4B] px-4 py-2.5 sm:py-2 text-xs font-semibold text-white hover:bg-[#243E60] dark:bg-white dark:text-[#14243D]"
            >
              <Save className="h-3.5 w-3.5" /> Save Profile
            </button>
          </form>
        </Card>

        <Card>
          <h2 className="text-sm font-semibold text-[#171717] dark:text-white mb-4 flex items-center gap-2">
            <KeyRound className="h-4 w-4 text-[#7A5E2E] dark:text-[#B99A63]" /> Rotate Password
          </h2>
          <form onSubmit={handlePasswordChange} className="space-y-3.5">
            <div>
              <label className="block text-xs font-semibold text-[#171717] dark:text-[#EAF0F6] mb-1">Current Password</label>
              <input
                type="password"
                required
                value={currentPassword}
                onChange={(e) => setCurrentPassword(e.target.value)}
                className="et-input w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-sm text-[#171717]"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-[#171717] dark:text-[#EAF0F6] mb-1">New Password (10+ chars, Aa1!)</label>
              <input
                type="password"
                required
                minLength={10}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                className="et-input w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-sm text-[#171717]"
              />
            </div>
            <button
              type="submit"
              className="w-full sm:w-auto cursor-pointer rounded-lg border border-[#172C4B] bg-[#EAF0F6] px-4 py-2.5 sm:py-2 text-xs font-semibold text-[#171717] hover:bg-[#C6D0DB]/50 dark:border-[#9CB6D0]/30 dark:bg-[#243E60] dark:text-white"
            >
              Change Password
            </button>
          </form>
        </Card>
      </div>

      <Card className="border-rose-300 dark:border-rose-500/35">
        <h2 className="text-sm font-semibold text-rose-700 dark:text-rose-300 mb-2 flex items-center gap-2">
          <Trash2 className="h-4 w-4" /> Delete Account (With Evidence-Retention Safeguards)
        </h2>
        <p className="text-xs text-[#404040] dark:text-[#C6D0DB] mb-4">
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
            className="et-input rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs text-[#171717] placeholder-[#666666]"
          />
          <input
            type="text"
            required
            value={deletePhrase}
            onChange={(e) => setDeletePhrase(e.target.value)}
            placeholder='Type "DELETE MY ACCOUNT"'
            className="et-input rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 font-mono text-xs text-[#171717] placeholder-[#666666]"
          />
          <button
            type="submit"
            className="cursor-pointer rounded-lg bg-rose-700 px-4 py-2 text-xs font-semibold text-white hover:bg-rose-800"
          >
            Permanently Delete Account
          </button>
        </form>
      </Card>
    </AppShell>
  );
}
