import React, { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { FilePlus2, Lock, UploadCloud } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { Card, ErrorAlert, LoadingState, SuccessAlert } from "../components/ui/Primitives";
import { api, ApiError } from "../lib/api";
import { trackEvent } from "../lib/analytics";
import type { EvidenceItem, ForensicCase } from "../types";

export function EvidenceRegisterPage() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const [cases, setCases] = useState<ForensicCase[]>([]);
  const [loadingCases, setLoadingCases] = useState(true);
  const [caseId, setCaseId] = useState(params.get("caseId") || "");
  const [title, setTitle] = useState("");
  const [evidenceType, setEvidenceType] = useState("document");
  const [purpose, setPurpose] = useState("");
  const [description, setDescription] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<EvidenceItem | null>(null);

  useEffect(() => {
    api
      .get<ForensicCase[]>("/cases")
      .then((list) => {
        setCases(list);
        if (!caseId && list.length > 0) setCaseId(list[0].id);
      })
      .catch((err) => setError(err instanceof ApiError ? err.detail : "Failed to load cases."))
      .finally(() => setLoadingCases(false));
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!file) {
      setError("Please select an evidence file to upload.");
      return;
    }
    if (!caseId) {
      setError("Please select or create a case first.");
      return;
    }
    setSubmitting(true);
    try {
      const fd = new FormData();
      fd.append("case_id", caseId);
      fd.append("title", title.trim());
      fd.append("evidence_type", evidenceType);
      fd.append("purpose", purpose.trim());
      fd.append("description", description.trim());
      fd.append("file", file);
      const item = await api.post<EvidenceItem>("/evidence", fd);
      setCreated(item);
      trackEvent("evidence_registered", "/evidence/register", { evidence_type: evidenceType });
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Evidence registration failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AppShell
      title="Evidence Registration"
      subtitle="Upload digital evidence, compute SHA-256, encrypt with AES-256-GCM in MinIO, and anchor on ledger"
    >
      <ErrorAlert message={error} />
      {created && (
        <SuccessAlert
          message={`Registered ${created.evidence_code} • SHA-256: ${created.sha256_hash} • TX: ${created.blockchain_tx_id}`}
        />
      )}

      {loadingCases ? (
        <LoadingState message="Loading authorized cases..." />
      ) : (
        <Card className="max-w-3xl">
          {cases.length === 0 ? (
            <div className="space-y-3 text-sm text-slate-300">
              <p>You do not have any open cases yet. Create a forensic case before registering evidence.</p>
              <Link to="/cases" className="inline-block rounded-lg bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950">
                Go to Cases Management
              </Link>
            </div>
          ) : (
            <form onSubmit={handleSubmit} className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1.5">Target Case</label>
                  <select
                    required
                    value={caseId}
                    onChange={(e) => setCaseId(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2.5 text-sm text-white focus:border-cyan-400 focus:outline-none"
                  >
                    {cases.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.case_number} — {c.title}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1.5">Evidence Type</label>
                  <select
                    value={evidenceType}
                    onChange={(e) => setEvidenceType(e.target.value)}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2.5 text-sm text-white focus:border-cyan-400 focus:outline-none"
                  >
                    <option value="image">Image</option>
                    <option value="video">Video</option>
                    <option value="document">Document</option>
                    <option value="email">Email</option>
                    <option value="log">System Log</option>
                    <option value="mobile_extraction">Mobile Device Extraction</option>
                    <option value="chat_record">Chat Record</option>
                    <option value="other">Other Digital Artifact</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-300 mb-1.5">Evidence Title</label>
                <input
                  type="text"
                  required
                  minLength={2}
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="e.g., Suspect Workstation Auth Logs"
                  className="w-full rounded-lg border border-slate-700 bg-slate-950/80 px-3.5 py-2.5 text-sm text-white focus:border-cyan-400 focus:outline-none"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-300 mb-1.5">Acquisition Purpose</label>
                <input
                  type="text"
                  required
                  minLength={2}
                  value={purpose}
                  onChange={(e) => setPurpose(e.target.value)}
                  placeholder="e.g., Preservation of SSH authentication records for incident #2026-01"
                  className="w-full rounded-lg border border-slate-700 bg-slate-950/80 px-3.5 py-2.5 text-sm text-white focus:border-cyan-400 focus:outline-none"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-300 mb-1.5">Forensic Description (optional)</label>
                <textarea
                  rows={3}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950/80 px-3.5 py-2 text-sm text-white focus:border-cyan-400 focus:outline-none"
                />
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-300 mb-1.5">Evidence Artifact File (Max 50 MB)</label>
                <label className="flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed border-cyan-500/35 bg-slate-950/60 p-6 text-center hover:border-cyan-400">
                  <UploadCloud className="mb-2 h-8 w-8 text-cyan-400" />
                  <span className="text-sm font-medium text-slate-200">
                    {file ? `${file.name} (${(file.size / 1024).toFixed(1)} KB)` : "Click to choose forensic artifact"}
                  </span>
                  <span className="mt-1 text-xs text-slate-400">
                    Supported: PNG, JPG, MP4, PDF, TXT, CSV, JSON, LOG, EML, ZIP, PCAP, E01, DD
                  </span>
                  <input
                    type="file"
                    className="hidden"
                    onChange={(e) => setFile(e.target.files?.[0] || null)}
                  />
                </label>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
                <div className="flex items-center gap-1.5 text-xs text-slate-400">
                  <Lock className="h-3.5 w-3.5 text-teal-400" />
                  Encrypted off-chain with AES-256-GCM; SHA-256 anchored to ledger
                </div>
                <div className="flex gap-2">
                  {created && (
                    <button
                      type="button"
                      onClick={() => navigate(`/evidence/${created.id}`)}
                      className="cursor-pointer rounded-lg border border-cyan-400/50 px-4 py-2 text-xs font-semibold text-cyan-200"
                    >
                      Inspect Registered Evidence
                    </button>
                  )}
                  <button
                    type="submit"
                    disabled={submitting}
                    className="inline-flex cursor-pointer items-center gap-2 rounded-lg bg-cyan-500 px-5 py-2.5 text-sm font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
                  >
                    <FilePlus2 className="h-4 w-4" />
                    {submitting ? "Hashing & Encrypting..." : "Register Evidence"}
                  </button>
                </div>
              </div>
            </form>
          )}
        </Card>
      )}
    </AppShell>
  );
}
