import React, { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { FilePlus2, Lock, UploadCloud, X } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { Badge, Card, ErrorAlert, LoadingState, SuccessAlert } from "../components/ui/Primitives";
import { api, ApiError, isRequestAborted } from "../lib/api";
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
  const [cases, setCases] = useState<ForensicCase[]>(() => api.peek<ForensicCase[]>("/cases") ?? []);
  const [loadingCases, setLoadingCases] = useState<boolean>(() => !api.peek<ForensicCase[]>("/cases"));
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
    const controller = new AbortController();
    api
      .get<ForensicCase[]>("/cases", { signal: controller.signal })
      .then((list) => {
        const openCases = list.filter((c) => c.status !== "CLOSED");
        setCases(list);
        setCaseId((prev) => {
          if (prev) return prev;
          if (openCases.length > 0) return openCases[0].id;
          return list[0]?.id || "";
        });
      })
      .catch((err) => {
        if (isRequestAborted(err)) return;
        setError(err instanceof ApiError ? err.detail : "Failed to load cases.");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingCases(false);
      });
    return () => controller.abort();
  }, []);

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
            <div className="text-xs font-semibold text-[#171717] dark:text-[#EAF0F6]">Registered Evidence Summary</div>
            <div className="space-y-1.5 text-xs">
              {createdItems.map((item) => (
                <div
                  key={item.id}
                  className="et-surface flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2"
                >
                  <div className="space-y-0.5 min-w-0 flex-1">
                    <div className="font-mono text-[#202020] dark:text-[#9CB6D0] break-all">
                      {item.evidence_code} • <span className="font-semibold text-[#202020] dark:text-white">{item.original_filename}</span>
                    </div>
                    <div className="font-mono text-[11px] text-[#171717] dark:text-[#C6D0DB] break-all">SHA-256: {item.sha256_hash}</div>
                  </div>
                  <button
                    type="button"
                    onClick={() => navigate(`/evidence/${item.id}`)}
                    className="cursor-pointer rounded bg-[#172C4B] px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-[#243E60] dark:bg-white dark:text-[#14243D]"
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
        <Card className="border-rose-300 bg-rose-50 dark:border-rose-500/40 dark:bg-rose-950/40 space-y-2">
          <div className="text-xs font-semibold text-rose-900 dark:text-rose-200">Rejected Files (Preserved Safe State)</div>
          {failedItems.map((f, idx) => (
            <div key={`${f.filename}-${idx}`} className="text-xs text-rose-800 dark:text-rose-200">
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
            <div className="space-y-3 text-sm text-[#333333] dark:text-[#C6D0DB]">
              <p>You do not have any open cases yet. Create a forensic case before registering evidence.</p>
              <Link to="/cases" className="inline-block rounded-lg bg-[#172C4B] px-4 py-2 text-xs font-semibold text-white">
                Go to Cases Management
              </Link>
            </div>
          ) : (
            <form onSubmit={handleSubmit} className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <label className="block text-xs font-semibold text-[#171717] dark:text-[#EAF0F6] mb-1.5">Target Case</label>
                  <select
                    required
                    value={caseId}
                    onChange={(e) => setCaseId(e.target.value)}
                    className="et-input w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2.5 text-sm text-[#171717] focus:border-[#172C4B] focus:bg-white focus:outline-none"
                  >
                    {cases.map((c) => (
                      <option key={c.id} value={c.id} disabled={c.status === "CLOSED"}>
                        {c.case_number} — {c.title} {c.status === "CLOSED" ? "(CLOSED)" : ""}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-semibold text-[#171717] dark:text-[#EAF0F6] mb-1.5">Evidence Type</label>
                  <select
                    value={evidenceType}
                    onChange={(e) => setEvidenceType(e.target.value)}
                    className="et-input w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2.5 text-sm text-[#171717] focus:border-[#172C4B] focus:bg-white focus:outline-none"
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
                  <label className="block text-xs font-semibold text-[#171717] dark:text-[#EAF0F6] mb-1.5">
                    {files.length > 1 ? "Title Prefix (optional for batch)" : "Evidence Title"}
                  </label>
                  <input
                    type="text"
                    required={files.length <= 1}
                    minLength={files.length <= 1 ? 2 : undefined}
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    placeholder={files.length > 1 ? "e.g., Exhibit Batch A (combined with filenames)" : "e.g., Suspect Financial Ledger"}
                    className="et-input w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3.5 py-2.5 text-sm text-[#171717] placeholder-[#666666] focus:border-[#172C4B] focus:bg-white focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-[#171717] dark:text-[#EAF0F6] mb-1.5">Physical / Storage Location</label>
                  <input
                    type="text"
                    required
                    minLength={2}
                    value={storageLocation}
                    onChange={(e) => setStorageLocation(e.target.value)}
                    placeholder="e.g., Digital Vault / Locker B-04"
                    className="et-input w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3.5 py-2.5 text-sm text-[#171717] placeholder-[#666666] focus:border-[#172C4B] focus:bg-white focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold text-[#171717] dark:text-[#EAF0F6] mb-1.5">Acquisition Purpose</label>
                <input
                  type="text"
                  required
                  minLength={2}
                  value={purpose}
                  onChange={(e) => setPurpose(e.target.value)}
                  placeholder="e.g., Preservation of signed warrant documents & seized spreadsheets"
                  className="et-input w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3.5 py-2.5 text-sm text-[#171717] placeholder-[#666666] focus:border-[#172C4B] focus:bg-white focus:outline-none"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-[#171717] dark:text-[#EAF0F6] mb-1.5">Forensic Description (optional)</label>
                <textarea
                  rows={3}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  className="et-input w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3.5 py-2 text-sm text-[#171717] placeholder-[#666666] focus:border-[#172C4B] focus:bg-white focus:outline-none"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-[#171717] dark:text-[#EAF0F6] mb-1.5">
                  Evidence Artifact File(s) (Max 50 MB per file, up to 20 files per batch)
                </label>
                <label className="et-surface flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed border-[#9CB6D0] bg-[#EAF0F6]/50 p-6 text-center hover:border-[#172C4B]">
                  <UploadCloud className="mb-2 h-8 w-8 text-[#172C4B] dark:text-[#B99A63]" />
                  <span className="text-sm font-medium text-[#171717] dark:text-white">
                    {files.length === 0
                      ? "Click to select one or multiple forensic artifacts"
                      : `${files.length} file(s) staged (${(files.reduce((acc, f) => acc + f.size, 0) / 1024).toFixed(1)} KB total)`}
                  </span>
                  <span className="mt-1 text-xs text-[#404040] dark:text-[#CBD5E1]">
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
                        className="et-surface inline-flex max-w-full min-w-0 items-center gap-2 rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-2.5 py-1 text-xs text-[#171717]"
                      >
                        <Badge variant="cyan">
                          <span className="truncate max-w-[150px] sm:max-w-[240px]">{f.name}</span>
                        </Badge>
                        <span className="shrink-0 text-[#404040] dark:text-[#CBD5E1]">{(f.size / 1024).toFixed(1)} KB</span>
                        <button
                          type="button"
                          onClick={() => removeFile(idx)}
                          className="cursor-pointer text-[#333333] hover:text-rose-700 dark:text-[#9CB6D0]"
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
                <div className="flex items-center gap-1.5 text-xs text-[#404040] dark:text-[#CBD5E1]">
                  <Lock className="h-3.5 w-3.5 text-[#7A5E2E] dark:text-[#B99A63]" />
                  Content-validated, AES-256-GCM encrypted &amp; SHA-256 anchored per file
                </div>
                <button
                  type="submit"
                  disabled={submitting}
                  className="inline-flex w-full sm:w-auto justify-center cursor-pointer items-center gap-2 rounded-lg bg-[#172C4B] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[#243E60] disabled:opacity-50 dark:bg-white dark:text-[#14243D]"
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
