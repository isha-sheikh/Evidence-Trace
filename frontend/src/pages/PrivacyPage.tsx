import { Link } from "react-router-dom";
import { ShieldEllipsis } from "lucide-react";

export function PrivacyPage() {
  return (
    <div className="min-h-screen et-auth-backdrop px-4 sm:px-8 py-8 sm:py-12">
      <div className="mx-auto max-w-3xl rounded-2xl border border-[#C6D0DB] bg-white/95 p-5 sm:p-8 space-y-6 shadow-[0_24px_60px_rgba(20,36,61,0.22)]">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#EAF0F6] pb-4">
          <Link to="/" className="inline-flex items-center gap-2 font-bold text-[#171717]">
            <ShieldEllipsis className="h-5 w-5 text-[#172C4B]" /> EvidenceTrace
          </Link>
          <Link to="/dashboard" className="text-xs font-semibold text-[#171717] hover:underline">Back to App</Link>
        </div>
        <h1 className="text-2xl font-bold text-[#171717]">Privacy Policy</h1>
        <p className="text-sm text-[#333333] leading-relaxed">
          EvidenceTrace processes investigator identity metadata, cryptographic SHA-256 hashes, custody transfer records,
          and access audit trails strictly for digital forensic provenance and legal accountability.
        </p>
        <section className="space-y-2 text-sm text-[#333333]">
          <h2 className="text-base font-semibold text-[#171717]">1. Off-Chain Storage &amp; Encryption</h2>
          <p>
            Uploaded digital evidence files are never written to public blockchains. Files are encrypted at rest with
            AES-256-GCM and stored in access-controlled MinIO object storage. Only SHA-256 hashes, lineage links, and
            audit metadata are recorded on the Hyperledger Fabric ledger.
          </p>
        </section>
        <section className="space-y-2 text-sm text-[#333333]">
          <h2 className="text-base font-semibold text-[#171717]">2. Account Deletion &amp; Forensic Retention</h2>
          <p>
            Users may deactivate and delete their account via Profile &amp; Settings once all active custody items are
            transferred. Personal credentials and identifiers are anonymized while immutable forensic audit and provenance
            records remain preserved in compliance with evidentiary retention standards.
          </p>
        </section>
        <section className="space-y-2 text-sm text-[#333333]">
          <h2 className="text-base font-semibold text-[#171717]">3. Telemetry Opt-Out</h2>
          <p>
            Optional usage analytics can be disabled at any time in Profile &amp; Settings. Security and access audit logs
            (VIEW, DOWNLOAD, DERIVE, TRANSFER, EXPORT) remain mandatory for forensic chain integrity.
          </p>
        </section>
      </div>
    </div>
  );
}
