import { Link } from "react-router-dom";
import { ShieldEllipsis } from "lucide-react";

export function PrivacyPage() {
  return (
    <div className="min-h-screen bg-[#050a14] text-slate-200 px-4 sm:px-8 py-12">
      <div className="mx-auto max-w-3xl forensic-card rounded-2xl p-8 space-y-6">
        <div className="flex items-center justify-between border-b border-slate-800 pb-4">
          <Link to="/" className="inline-flex items-center gap-2 font-bold text-white">
            <ShieldEllipsis className="h-5 w-5 text-cyan-400" /> EvidenceTrace
          </Link>
          <Link to="/dashboard" className="text-xs text-cyan-400 hover:underline">Back to App</Link>
        </div>
        <h1 className="text-2xl font-bold text-white">Privacy Policy</h1>
        <p className="text-sm text-slate-300 leading-relaxed">
          EvidenceTrace processes investigator identity metadata, cryptographic SHA-256 hashes, custody transfer records,
          and access audit trails strictly for digital forensic provenance and legal accountability.
        </p>
        <section className="space-y-2 text-sm text-slate-400">
          <h2 className="text-base font-semibold text-cyan-300">1. Off-Chain Storage &amp; Encryption</h2>
          <p>
            Uploaded digital evidence files are never written to public blockchains. Files are encrypted at rest with
            AES-256-GCM and stored in access-controlled MinIO object storage. Only SHA-256 hashes, lineage links, and
            audit metadata are recorded on the Hyperledger Fabric ledger.
          </p>
        </section>
        <section className="space-y-2 text-sm text-slate-400">
          <h2 className="text-base font-semibold text-cyan-300">2. Account Deletion &amp; Forensic Retention</h2>
          <p>
            Users may deactivate and delete their account via Profile &amp; Settings once all active custody items are
            transferred. Personal credentials and identifiers are anonymized while immutable forensic audit and provenance
            records remain preserved in compliance with evidentiary retention standards.
          </p>
        </section>
        <section className="space-y-2 text-sm text-slate-400">
          <h2 className="text-base font-semibold text-cyan-300">3. Telemetry Opt-Out</h2>
          <p>
            Optional usage analytics can be disabled at any time in Profile &amp; Settings. Security and access audit logs
            (VIEW, DOWNLOAD, DERIVE, TRANSFER, EXPORT) remain mandatory for forensic chain integrity.
          </p>
        </section>
      </div>
    </div>
  );
}
