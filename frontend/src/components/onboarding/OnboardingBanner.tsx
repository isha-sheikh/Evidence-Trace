import { useState } from "react";
import { Link } from "react-router-dom";
import { CheckCircle2, Compass, X } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { api, ApiError } from "../../lib/api";

export function OnboardingBanner() {
  const { user, refreshUser } = useAuth();
  const [saving, setSaving] = useState(false);
  const [dismissedLocally, setDismissedLocally] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!user || user.onboarding_completed || dismissedLocally) return null;

  const completeOnboarding = async () => {
    setSaving(true);
    setError(null);
    try {
      await api.patch("/auth/me", { onboarding_completed: true });
      setDismissedLocally(true);
      await refreshUser();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not save onboarding state.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      role="region"
      aria-label="First-time investigator onboarding"
      className="rounded-xl border border-cyan-400/35 bg-gradient-to-r from-cyan-950/60 via-slate-900/80 to-teal-950/50 p-4 sm:p-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-2">
          <div className="flex items-center gap-2 text-cyan-300 font-semibold text-sm">
            <Compass className="h-4 w-4" />
            First-Time Forensic Investigator Onboarding
          </div>
          <p className="text-xs sm:text-sm text-slate-300 max-w-3xl">
            Welcome to EvidenceTrace, <span className="font-semibold text-white">{user.full_name}</span>. Follow these 4 steps to establish cryptographic provenance:
          </p>
          {error && <p className="text-xs text-rose-300">{error}</p>}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2 pt-1 text-xs">
            <Link to="/cases" className="rounded-lg border border-cyan-500/20 bg-slate-950/60 px-3 py-2 text-slate-200 hover:border-cyan-400/50">
              1. Create or open a Case
            </Link>
            <Link to="/evidence/register" className="rounded-lg border border-cyan-500/20 bg-slate-950/60 px-3 py-2 text-slate-200 hover:border-cyan-400/50">
              2. Register Original Evidence (SHA-256)
            </Link>
            <Link to="/lineage" className="rounded-lg border border-cyan-500/20 bg-slate-950/60 px-3 py-2 text-slate-200 hover:border-cyan-400/50">
              3. Link Derivative Artifacts
            </Link>
            <Link to="/verify" className="rounded-lg border border-cyan-500/20 bg-slate-950/60 px-3 py-2 text-slate-200 hover:border-cyan-400/50">
              4. Verify Integrity &amp; Custody
            </Link>
          </div>
        </div>
        <button
          type="button"
          disabled={saving}
          onClick={() => void completeOnboarding()}
          aria-label="Dismiss onboarding checklist"
          className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-cyan-400/40 bg-cyan-500/15 px-3 py-1.5 text-xs font-medium text-cyan-200 hover:bg-cyan-500/25 disabled:opacity-50"
        >
          <CheckCircle2 className="h-3.5 w-3.5" />
          {saving ? "Saving..." : "Mark Complete"}
          <X className="h-3.5 w-3.5 ml-1" />
        </button>
      </div>
    </div>
  );
}
