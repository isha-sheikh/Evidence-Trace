import { Link } from "react-router-dom";
import { ShieldEllipsis } from "lucide-react";

export function TermsPage() {
  return (
    <div className="min-h-screen bg-[#050a14] text-slate-200 px-4 sm:px-8 py-12">
      <div className="mx-auto max-w-3xl forensic-card rounded-2xl p-8 space-y-6">
        <div className="flex items-center justify-between border-b border-slate-800 pb-4">
          <Link to="/" className="inline-flex items-center gap-2 font-bold text-white">
            <ShieldEllipsis className="h-5 w-5 text-cyan-400" /> EvidenceTrace
          </Link>
          <Link to="/dashboard" className="text-xs text-cyan-400 hover:underline">Back to App</Link>
        </div>
        <h1 className="text-2xl font-bold text-white">Terms and Conditions</h1>
        <section className="space-y-2 text-sm text-slate-400">
          <h2 className="text-base font-semibold text-cyan-300">1. Authorized Forensic Use</h2>
          <p>
            Access to EvidenceTrace is restricted to authorized Investigators, Verifiers, and Administrators operating
            within approved forensic cases. Unauthorized access attempts, privilege escalation, or tampering are logged.
          </p>
        </section>
        <section className="space-y-2 text-sm text-slate-400">
          <h2 className="text-base font-semibold text-cyan-300">2. Immutability of Provenance &amp; Audit Records</h2>
          <p>
            Registered evidence hashes, derivative lineage links, custody transfers, verification outcomes, and access
            audit entries are append-only forensic records and cannot be silently edited or deleted.
          </p>
        </section>
        <section className="space-y-2 text-sm text-slate-400">
          <h2 className="text-base font-semibold text-cyan-300">3. Integrity Verification Responsibility</h2>
          <p>
            Automated SHA-256 verification outputs VERIFIED / MATCH or MISMATCH / POSSIBLE MODIFICATION based strictly
            on cryptographic digest comparison against the registered artifact hash.
          </p>
        </section>
      </div>
    </div>
  );
}
