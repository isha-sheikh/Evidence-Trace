import { Link } from "react-router-dom";
import { ShieldEllipsis } from "lucide-react";

export function TermsPage() {
  return (
    <div className="min-h-screen et-auth-backdrop px-4 sm:px-8 py-8 sm:py-12">
      <div className="mx-auto max-w-3xl rounded-2xl border border-[#C6D0DB] bg-white/95 p-5 sm:p-8 space-y-6 shadow-[0_24px_60px_rgba(20,36,61,0.22)]">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAF0F6] pb-4">
          <Link to="/" className="inline-flex items-center gap-2 font-bold text-[#171717]">
            <ShieldEllipsis className="h-5 w-5 text-[#172C4B]" /> EvidenceTrace
          </Link>
          <Link to="/dashboard" className="text-xs font-semibold text-[#171717] hover:underline">Back to App</Link>
        </div>
        <h1 className="text-2xl font-bold text-[#171717]">Terms and Conditions</h1>
        <section className="space-y-2 text-sm text-[#333333]">
          <h2 className="text-base font-semibold text-[#171717]">1. Authorized Forensic Use</h2>
          <p>
            Access to EvidenceTrace is restricted to authorized Investigators, Verifiers, and Administrators operating
            within approved forensic cases. Unauthorized access attempts, privilege escalation, or tampering are logged.
          </p>
        </section>
        <section className="space-y-2 text-sm text-[#333333]">
          <h2 className="text-base font-semibold text-[#171717]">2. Immutability of Provenance &amp; Audit Records</h2>
          <p>
            Registered evidence hashes, derivative lineage links, custody transfers, verification outcomes, and access
            audit entries are append-only forensic records and cannot be silently edited or deleted.
          </p>
        </section>
        <section className="space-y-2 text-sm text-[#333333]">
          <h2 className="text-base font-semibold text-[#171717]">3. Integrity Verification Responsibility</h2>
          <p>
            Automated SHA-256 verification outputs VERIFIED / MATCH or MISMATCH / POSSIBLE MODIFICATION based strictly
            on cryptographic digest comparison against the registered artifact hash.
          </p>
        </section>
      </div>
    </div>
  );
}
