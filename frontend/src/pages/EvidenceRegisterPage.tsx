import React, { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { FilePlus2, Lock, UploadCloud, X } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { Badge, Card, ErrorAlert, LoadingState, SuccessAlert } from "../components/ui/Primitives";
import { api, ApiError } from "../lib/api";
import { trackEvent } from "../lib/analytics";
import type { EvidenceItem, ForensicCase } from "../types";

const ACCEPTED_FILE_EXTENSIONS =
  ".png,.jpg,.jpeg,.webp,.bmp,.tiff,.tif,.gif,.mp4,.mov,.avi,.mkv,.webm,.pdf,.doc,.docx,.txt,.csv,.xls,.xlsx,.json,.xml,.log,.eml,.msg,.mbox,.zip,.tar,.gz,.dd,.e01,.pcap,.pcapng";

interface BatchUploadResponse {
  total_submitted: number;
  registered_count: number;
  failed_count: number;
  registered: EvidenceItem[];
  failed: { filename: string; detail: string }[];
}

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
  const [storageLocation, setStorageLocation] = useState("Digital Vault");
  const [files, setFiles] = useState<File[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [createdItems, setCreatedItems] = useState<EvidenceItem[]>([]);
  const [failedItems, setFailedItems] = useState<{ filename: string; detail: string }[]>([]);

  useEffect(() => {
    api
      .get<ForensicCase[]>("/cases")
      .then((list) => {
        const openCases = list.filter((c) => c.status !== "CLOSED");
        setCases(list);
        if (!caseId && openCases.length > 0) setCaseId(openCases[0].id);
        else if (!caseId && list.length > 0) setCaseId(list[0].id);
      })
      .catch((err) => setError(err instanceof ApiError ? err.detail : "Failed to load cases."))
      .finally(() => setLoadingCases(false));
  }, [caseId]);

  const handleFileChange = (selected: FileList | null) => {
    if (!selected || selected.length === 0) return;
    setFiles(Array.from(selected));
  };

  const removeFile = (idx: number) => {
    setFiles((prev) => prev.filter((_, i) => i !== idx));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setCreatedItems([]);
    setFailedItems([]);
    if (files.length === 0) {
      setError("Please select at least one evidence file to upload.");
      return;
    }
    if (!caseId) {
      setError("Please select or create a case first.");
      return;
    }
    if (files.length === 1 && title.trim().length < 2) {
      setError("Evidence title must be at least 2 characters.");
      return;
    }
    setSubmitting(true);
    try {
      if (files.length === 1) {
        const fd = new FormData();
        fd.append("case_id", caseId);
        fd.append("title", title.trim());
        fd.append("evidence_type", evidenceType);
        fd.append("purpose", purpose.trim());
        fd.append("description", description.trim());
        fd.append("storage_location", storageLocation.trim() || "Digital Vault");
        fd.append("file", files[0]);
        const item = await api.post<EvidenceItem>("/evidence", fd);
        setCreatedItems([item]);
        trackEvent("evidence_registered", "/evidence/register", { evidence_type: evidenceType, count: 1 });
      } else {
        const fd = new FormData();
        fd.append("case_id", caseId);
        fd.append("evidence_type", evidenceType);
        fd.append("purpose", purpose.trim());
        fd.append("description", description.trim());
        fd.append("storage_location", storageLocation.trim() || "Digital Vault");
        fd.append("title_prefix", title.trim());
        for (const f of files) {
          fd.append("files", f);
        }
        const batch = await api.post<BatchUploadResponse>("/evidence/batch", fd);
        setCreatedItems(batch.registered || []);
        setFailedItems(batch.failed || []);
        if (batch.failed_count > 0 && batch.registered_count > 0) {
          setError(`${batch.failed_count} file(s) failed validation while ${batch.registered_count} succeeded.`);
        }
        trackEvent("evidence_registered", "/evidence/register", {
          evidence_type: evidenceType,
          count: batch.registered_count,
        });
      }
      setFiles([]);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Evidence registration failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AppShell
      title="Evidence Registration"
      subtitle="Upload single or multiple digital artifacts (Images, PDF, DOC/DOCX, TXT, CSV, XLS/XLSX, Logs, Forensic Dumps), compute SHA-256, and encrypt with AES-256-GCM"
    >
      <ErrorAlert message={error} />
      {createdItems.length > 0 && (
        <div className="space-y-2">
          <SuccessAlert
            message={
              createdItems.length === 1
                ? `Registered ${createdItems[0].evidence_code} • SHA-256: ${createdItems[0].sha256_hash} • TX: ${createdItems[0].blockchain_tx_id}`
                : `Registered ${createdItems.length} independent evidence records under selected case.`
            }
          />
          <Card className="space-y-2">
            <div className="text-xs font-semibold text-cyan-300">Registered Evidence Summary</div>
            <div className="space-y-1.5 text-xs">
              {createdItems.map((item) => (
                <div
                  key={item.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950/60 px-3 py-2"
                >
                  <div className="space-y-0.5">
                    <div className="font-mono text-cyan-300">
                      {item.evidence_code} • <span className="text-white">{item.original_filename}</span>
                    </div>
                    <div className="font-mono text-[11px] text-slate-400 break-all">SHA-256: {item.sha256_hash}</div>
                  </div>
                  <button
                    type="button"
                    onClick={() => navigate(`/evidence/${item.id}`)}
                    className="cursor-pointer rounded border border-cyan-500/40 px-2.5 py-1 text-[11px] font-semibold text-cyan-200 hover:bg-cyan-500/15"
                  >
                    Inspect →
                  </button>
                </div>
              ))}
            </div>
          </Card>
        </div>
      )}

      {failedItems.length > 0 && (
        <Card className="border-rose-500/40 space-y-2">
          <div className="text-xs font-semibold text-rose-300">Rejected Files (Preserved Safe State)</div>
          {failedItems.map((f, idx) => (
            <div key={`${f.filename}-${idx}`} className="text-xs text-rose-200">
              <span className="font-mono">{f.filename}</span>: {f.detail}
            </div>
          ))}
        </Card>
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
                      <option key={c.id} value={c.id} disabled={c.status === "CLOSED"}>
                        {c.case_number} — {c.title} {c.status === "CLOSED" ? "(CLOSED)" : ""}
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
                    <option value="document">Document (PDF, DOC/DOCX, TXT, CSV, XLS/XLSX)</option>
                    <option value="image">Image (PNG, JPG, WEBP, BMP, TIFF, GIF)</option>
                    <option value="video">Video</option>
                    <option value="email">Email</option>
                    <option value="log">System Log</option>
                    <option value="mobile_extraction">Mobile Device Extraction</option>
                    <option value="chat_record">Chat Record</option>
                    <option value="other">Other Digital Artifact</option>
                  </select>
                </div>
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1.5">
                    {files.length > 1 ? "Title Prefix (optional for batch)" : "Evidence Title"}
                  </label>
                  <input
                    type="text"
                    required={files.length <= 1}
                    minLength={files.length <= 1 ? 2 : undefined}
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    placeholder={files.length > 1 ? "e.g., Exhibit Batch A (combined with filenames)" : "e.g., Suspect Financial Ledger"}
                    className="w-full rounded-lg border border-slate-700 bg-slate-950/80 px-3.5 py-2.5 text-sm text-white focus:border-cyan-400 focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium text-slate-300 mb-1.5">Physical / Storage Location</label>
                  <input
                    type="text"
                    required
                    minLength={2}
                    value={storageLocation}
                    onChange={(e) => setStorageLocation(e.target.value)}
                    placeholder="e.g., Digital Vault / Locker B-04"
                    className="w-full rounded-lg border border-slate-700 bg-slate-950/80 px-3.5 py-2.5 text-sm text-white focus:border-cyan-400 focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium text-slate-300 mb-1.5">Acquisition Purpose</label>
                <input
                  type="text"
                  required
                  minLength={2}
                  value={purpose}
                  onChange={(e) => setPurpose(e.target.value)}
                  placeholder="e.g., Preservation of signed warrant documents & seized spreadsheets"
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
                <label className="block text-xs font-medium text-slate-300 mb-1.5">
                  Evidence Artifact File(s) (Max 50 MB per file, up to 20 files per batch)
                </label>
                <label className="flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed border-cyan-500/35 bg-slate-950/60 p-6 text-center hover:border-cyan-400">
                  <UploadCloud className="mb-2 h-8 w-8 text-cyan-400" />
                  <span className="text-sm font-medium text-slate-200">
                    {files.length === 0
                      ? "Click to select one or multiple forensic artifacts"
                      : `${files.length} file(s) staged (${(files.reduce((acc, f) => acc + f.size, 0) / 1024).toFixed(1)} KB total)`}
                  </span>
                  <span className="mt-1 text-xs text-slate-400">
                    Supported: PDF, DOC, DOCX, TXT, CSV, XLS, XLSX, PNG, JPG, WEBP, MP4, JSON, LOG, EML, ZIP, PCAP, E01, DD
                  </span>
                  <input
                    type="file"
                    multiple
                    accept={ACCEPTED_FILE_EXTENSIONS}
                    className="hidden"
                    onChange={(e) => handleFileChange(e.target.files)}
                  />
                </label>

                {files.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-2">
                    {files.map((f, idx) => (
                      <div
                        key={`${f.name}-${idx}`}
                        className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-900/80 px-2.5 py-1 text-xs text-slate-200"
                      >
                        <Badge variant="cyan">{f.name}</Badge>
                        <span className="text-slate-400">{(f.size / 1024).toFixed(1)} KB</span>
                        <button
                          type="button"
                          onClick={() => removeFile(idx)}
                          className="cursor-pointer text-slate-400 hover:text-rose-300"
                          aria-label={`Remove ${f.name}`}
                        >
                          <X className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
                <div className="flex items-center gap-1.5 text-xs text-slate-400">
                  <Lock className="h-3.5 w-3.5 text-teal-400" />
                  Content-validated, AES-256-GCM encrypted &amp; SHA-256 anchored per file
                </div>
                <button
                  type="submit"
                  disabled={submitting}
                  className="inline-flex cursor-pointer items-center gap-2 rounded-lg bg-cyan-500 px-5 py-2.5 text-sm font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
                >
                  <FilePlus2 className="h-4 w-4" />
                  {submitting
                    ? "Validating, Hashing & Encrypting..."
                    : files.length > 1
                      ? `Register ${files.length} Evidence Files`
                      : "Register Evidence"}
                </button>
              </div>
            </form>
          )}
        </Card>
      )}
    </AppShell>
  );
}
