import React, { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { AlertTriangle, CheckCircle2, Database, Download, FileText, FlaskConical, ShieldCheck, UploadCloud } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { Badge, Card, EmptyState, ErrorAlert, HashPill, LoadingState, ModeBadge, SuccessAlert } from "../components/ui/Primitives";
import { api, ApiError, isRequestAborted } from "../lib/api";
import { trackEvent } from "../lib/analytics";
import { appendTimezoneParams, formatBytes, formatDateTime } from "../lib/format";
import type { EvidenceItem, SecurityAuditLog, TamperSimulationResult, VerificationResult } from "../types";

export function IntegrityVerifyPage() {
  const [params] = useSearchParams();
  const [evidenceList, setEvidenceList] = useState<EvidenceItem[]>(() => api.peek<EvidenceItem[]>("/evidence") ?? []);
  const [history, setHistory] = useState<VerificationResult[]>(() => api.peek<VerificationResult[]>("/verify/history") ?? []);
  const [simLogs, setSimLogs] = useState<SecurityAuditLog[]>(
    () => api.peek<SecurityAuditLog[]>("/audit/security?event_type=TAMPER_SIMULATION") ?? []
  );
  const [evidenceId, setEvidenceId] = useState(
    () => params.get("evidenceId") || api.peek<EvidenceItem[]>("/evidence")?.[0]?.id || ""
  );
  const [notes, setNotes] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [latest, setLatest] = useState<VerificationResult | null>(null);
  const [simResult, setSimResult] = useState<TamperSimulationResult | null>(null);
  const [simMode, setSimMode] = useState<"append_marker" | "flip_byte">("append_marker");
  const [simNotes, setSimNotes] = useState("");
  const [loading, setLoading] = useState<boolean>(
    () => !api.peek<EvidenceItem[]>("/evidence") || !api.peek<VerificationResult[]>("/verify/history")
  );
  const [verifying, setVerifying] = useState(false);
  const [verifyingVault, setVerifyingVault] = useState(false);
  const [simulating, setSimulating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadData = useCallback(async (force = false, signal?: AbortSignal) => {
    if (force || !api.peek<EvidenceItem[]>("/evidence") || !api.peek<VerificationResult[]>("/verify/history")) {
      setLoading(true);
    }
    setError(null);
    try {
      const [items, hist, sims] = await Promise.all([
        api.get<EvidenceItem[]>("/evidence", { force, signal }),
        api.get<VerificationResult[]>("/verify/history", { force, signal }),
        api.get<SecurityAuditLog[]>("/audit/security?event_type=TAMPER_SIMULATION", { force, signal }).catch(() => []),
      ]);
      setEvidenceList(items);
      setHistory(hist);
      setSimLogs(sims);
      setEvidenceId((prev) => (prev || items[0]?.id || ""));
    } catch (err) {
      if (isRequestAborted(err)) return;
      setError(err instanceof ApiError ? err.detail : "Failed to load verification workspace.");
    } finally {
      if (!signal?.aborted) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadData(false, controller.signal);
    return () => controller.abort();
  }, [loadData]);

  const handleVerify = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    if (!evidenceId || !file) {
      setError("Select target evidence and upload a file to compare its SHA-256 hash.");
      return;
    }
    setVerifying(true);
    try {
      const fd = new FormData();
      fd.append("notes", notes.trim());
      fd.append("file", file);
      const res = await api.post<VerificationResult>(`/verify/${evidenceId}`, fd);
      setLatest(res);
      setHistory((prev) => [res, ...prev]);
      trackEvent("integrity_verified", "/verify", { result: res.result });
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Integrity verification failed.");
    } finally {
      setVerifying(false);
    }
  };

  const handleVerifyVault = async () => {
    if (!evidenceId) return;
    setError(null);
    setSuccess(null);
    setVerifyingVault(true);
    try {
      const fd = new FormData();
      fd.append("notes", notes.trim() || "Stored encrypted vault audit");
      const res = await api.post<VerificationResult>(`/verify/${evidenceId}/vault`, fd);
      setLatest(res);
      setHistory((prev) => [res, ...prev]);
      setSuccess(`Stored encrypted vault audit completed for ${res.evidence_code || evidenceId}: ${res.verdict_label}.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Vault integrity audit failed.");
    } finally {
      setVerifyingVault(false);
    }
  };

  const handleSimulateTamper = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!evidenceId) return;
    setError(null);
    setSuccess(null);
    setSimulating(true);
    try {
      const res = await api.post<TamperSimulationResult>(`/verify/${evidenceId}/simulate-tamper`, {
        mutation_mode: simMode,
        notes: simNotes.trim(),
      });
      setSimResult(res);
      setSuccess(
        `Controlled simulation ${res.simulation_id} completed. Isolated copy divergence detected while registered evidence ${res.evidence_code} remained unchanged.`
      );
      const sims = await api.get<SecurityAuditLog[]>("/audit/security?event_type=TAMPER_SIMULATION").catch(() => []);
      setSimLogs(sims);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Controlled tamper simulation failed.");
    } finally {
      setSimulating(false);
    }
  };

  const handleDownloadVerificationPdf = async (verificationId: string) => {
    setError(null);
    try {
      const qs = appendTimezoneParams(new URLSearchParams({ fmt: "pdf" }));
      const { blob, filename } = await api.downloadBlob(`/verify/${verificationId}/report?${qs.toString()}`);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to export verification PDF.");
    }
  };

  const selectedTarget = evidenceList.find((ev) => ev.id === evidenceId) || null;

  return (
    <AppShell
      title="Integrity Verification"
      subtitle="Recalculate SHA-256 of uploaded or stored artifacts, compare against immutable baselines, and run isolated tamper simulations"
    >
      <ErrorAlert message={error} onRetry={() => void loadData(true)} />
      <SuccessAlert message={success} />

      {loading && evidenceList.length === 0 && history.length === 0 ? (
        <LoadingState />
      ) : (
        <div className="space-y-6">
          <Card glow>
            <h2 className="text-sm font-semibold text-[#171717] dark:text-white mb-4 flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-[#171717] dark:text-[#B99A63]" />
              Independent SHA-256 Hash Comparison
            </h2>
            {evidenceList.length === 0 ? (
              <EmptyState
                title="No Registered Evidence to Verify"
                description="Register evidence in a case before running integrity verification."
              />
            ) : (
              <form onSubmit={handleVerify} className="space-y-4">
                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="min-w-0">
                    <label className="block text-xs font-semibold text-[#171717] dark:text-[#EAF0F6] mb-1.5">Registered Evidence Target</label>
                    <select
                      required
                      value={evidenceId}
                      onChange={(e) => setEvidenceId(e.target.value)}
                      className="et-input w-full min-w-0 rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2.5 text-xs text-[#171717]"
                    >
                      {evidenceList.map((ev) => (
                        <option key={ev.id} value={ev.id}>
                          {ev.evidence_code} — {ev.title} ({ev.sha256_hash.slice(0, 10)}…)
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="min-w-0">
                    <label className="block text-xs font-semibold text-[#171717] dark:text-[#EAF0F6] mb-1.5">Verification Notes (optional)</label>
                    <input
                      type="text"
                      value={notes}
                      onChange={(e) => setNotes(e.target.value)}
                      placeholder="e.g., Pre-trial exhibit verification"
                      className="et-input w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs text-[#171717] placeholder-[#666666]"
                    />
                  </div>
                </div>

                <label className="et-surface flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed border-[#9CB6D0] bg-[#EAF0F6]/50 p-6 text-center hover:border-[#172C4B]">
                  <UploadCloud className="mb-2 h-7 w-7 text-[#171717] dark:text-[#B99A63]" />
                  <span className="text-sm font-medium text-[#171717] dark:text-white">
                    {file ? `${file.name} (${(file.size / 1024).toFixed(1)} KB)` : "Select suspect or retrieved file for SHA-256 comparison"}
                  </span>
                  <input type="file" className="hidden" onChange={(e) => setFile(e.target.files?.[0] || null)} />
                </label>

                {selectedTarget && (
                  <div className="et-surface flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3.5 py-2.5 text-xs">
                    <div className="flex flex-wrap items-center gap-3">
                      <span className="text-[#404040] dark:text-[#9CB6D0]">Registered Baseline:</span>
                      <HashPill hash={selectedTarget.sha256_hash} />
                      <span className="text-[#202020] dark:text-[#C6D0DB] break-all">
                        {selectedTarget.original_filename} ({formatBytes(selectedTarget.file_size_bytes)})
                      </span>
                    </div>
                    <Link to={`/evidence/${selectedTarget.id}`} className="font-semibold text-[#171717] dark:text-[#9CB6D0] hover:underline">
                      Inspect Artifact →
                    </Link>
                  </div>
                )}

                <div className="flex flex-wrap justify-end gap-2.5">
                  <button
                    type="button"
                    onClick={() => void handleVerifyVault()}
                    disabled={verifyingVault || verifying}
                    className="inline-flex w-full sm:w-auto justify-center cursor-pointer items-center gap-1.5 rounded-lg border border-[#9CB6D0] bg-[#EAF0F6] px-4 py-2.5 text-xs font-semibold text-[#171717] hover:border-[#172C4B] disabled:opacity-50 dark:border-[#9CB6D0]/30 dark:bg-[#243E60] dark:text-white"
                  >
                    <Database className="h-3.5 w-3.5" />
                    {verifyingVault ? "Decrypting & Auditing Vault..." : "Verify Stored Vault File"}
                  </button>
                  <button
                    type="submit"
                    disabled={verifying || verifyingVault}
                    className="w-full sm:w-auto cursor-pointer rounded-lg bg-[#172C4B] px-5 py-2.5 text-xs font-semibold text-white hover:bg-[#243E60] disabled:opacity-50 dark:bg-white dark:text-[#14243D]"
                  >
                    {verifying ? "Computing SHA-256..." : "Compute Hash & Compare"}
                  </button>
                </div>
              </form>
            )}
          </Card>

          {latest && (
            <Card
              className={`border-2 ${
                latest.result === "VERIFIED_MATCH"
                  ? "border-emerald-400 bg-emerald-50 dark:border-emerald-500/50 dark:bg-emerald-950/30"
                  : "border-rose-400 bg-rose-50 dark:border-rose-500/60 dark:bg-rose-950/30"
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-3">
                  {latest.result === "VERIFIED_MATCH" ? (
                    <CheckCircle2 className="h-8 w-8 text-emerald-700 dark:text-emerald-400" />
                  ) : (
                    <AlertTriangle className="h-8 w-8 text-rose-700 dark:text-rose-400" />
                  )}
                  <div>
                    <div className="text-lg font-bold text-[#171717] dark:text-white">{latest.verdict_label}</div>
                    <div className="text-xs text-[#333333] dark:text-[#C6D0DB]">
                      {latest.evidence_code} • {latest.uploaded_filename}
                    </div>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={() => void handleDownloadVerificationPdf(latest.id)}
                    className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-[#172C4B] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#243E60]"
                  >
                    <FileText className="h-3.5 w-3.5" /> Verification PDF
                  </button>
                  <ModeBadge mode={latest.blockchain_mode} />
                </div>
              </div>
              {latest.result !== "VERIFIED_MATCH" && (
                <p className="mt-3 rounded-lg border border-rose-300 bg-white/80 dark:border-rose-500/30 dark:bg-[#14243D]/70 px-3 py-2 text-xs text-rose-900 dark:text-rose-200">
                  A mismatch means the compared file differs from the registered SHA-256 baseline (for example due to
                  transfer corruption, re-saving/conversion, comparing a different file, or unrecorded changes). It does not
                  automatically establish malicious intent.
                </p>
              )}
              <div className="mt-4 grid gap-3 sm:grid-cols-2 text-xs">
                <div>
                  <span className="text-[#404040] dark:text-[#C6D0DB] block mb-1">Computed SHA-256 (Compared Artifact)</span>
                  <HashPill hash={latest.computed_sha256} />
                </div>
                <div>
                  <span className="text-[#404040] dark:text-[#C6D0DB] block mb-1">Registered SHA-256 (Baseline)</span>
                  <HashPill hash={latest.registered_sha256} />
                </div>
              </div>
            </Card>
          )}

          {evidenceList.length > 0 && (
            <Card className="border border-[#B99A63]/55 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="text-sm font-semibold text-[#171717] dark:text-white flex items-center gap-2">
                    <FlaskConical className="h-4 w-4 text-[#7A5E2E] dark:text-[#B99A63]" />
                    Controlled Tamper Detection Simulation (Isolated Copy Demo)
                  </h2>
                  <p className="text-xs text-[#404040] dark:text-[#C6D0DB] mt-1">
                    Reads an isolated in-memory copy of the selected artifact, mutates only the copy, and confirms the
                    stored evidence object and registered baseline hash remain untouched.
                  </p>
                </div>
                <Badge variant="amber">SIMULATION ONLY — ORIGINAL PROTECTED</Badge>
              </div>

              <form onSubmit={handleSimulateTamper} className="grid gap-3 sm:grid-cols-3 items-end text-xs">
                <div>
                  <label className="block font-semibold text-[#171717] dark:text-[#EAF0F6] mb-1">Controlled Copy Mutation</label>
                  <select
                    value={simMode}
                    onChange={(e) => setSimMode(e.target.value as "append_marker" | "flip_byte")}
                    className="et-input w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-[#171717]"
                  >
                    <option value="append_marker">Append Simulation Marker Bytes</option>
                    <option value="flip_byte">Flip 1 Bit (Byte 0 XOR 0x01)</option>
                  </select>
                </div>
                <div>
                  <label className="block font-semibold text-[#171717] dark:text-[#EAF0F6] mb-1">Drill Notes (optional)</label>
                  <input
                    type="text"
                    value={simNotes}
                    onChange={(e) => setSimNotes(e.target.value)}
                    placeholder="e.g., Demonstrating avalanche effect for training"
                    className="et-input w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-[#171717] placeholder-[#666666]"
                  />
                </div>
                <button
                  type="submit"
                  disabled={simulating || !evidenceId}
                  className="cursor-pointer rounded-lg border border-[#B99A63] bg-[#B99A63]/20 px-4 py-2 font-semibold text-[#171717] hover:bg-[#B99A63]/30 disabled:opacity-50 dark:text-[#E8D5B0]"
                >
                  {simulating ? "Running Isolated Simulation..." : "Run Controlled Tamper Simulation"}
                </button>
              </form>

              {simResult && (
                <div className="rounded-xl border border-[#B99A63]/60 bg-[#B99A63]/10 p-4 space-y-3 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="font-semibold text-[#171717] dark:text-[#EAF0F6]">{simResult.label}</div>
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant="emerald">
                        {simResult.original_unchanged ? "ORIGINAL CONFIRMED UNCHANGED" : "CHECK ORIGINAL"}
                      </Badge>
                      <Badge variant="red">
                        {simResult.mismatch_detected ? "SIMULATED COPY MISMATCH DETECTED" : "NO DIVERGENCE"}
                      </Badge>
                    </div>
                  </div>
                  <div className="grid gap-3 sm:grid-cols-3">
                    <div>
                      <span className="text-[#404040] dark:text-[#C6D0DB] block mb-1">Registered Original Baseline</span>
                      <HashPill hash={simResult.registered_sha256} />
                    </div>
                    <div>
                      <span className="text-[#404040] dark:text-[#C6D0DB] block mb-1">Isolated Modified Copy Hash</span>
                      <HashPill hash={simResult.simulated_modified_sha256} />
                    </div>
                    <div>
                      <span className="text-[#404040] dark:text-[#C6D0DB] block mb-1">Post-Simulation Original Check</span>
                      <HashPill hash={simResult.post_check_original_sha256} />
                    </div>
                  </div>
                  <div className="text-[#404040] dark:text-[#C6D0DB] flex flex-wrap gap-3 sm:gap-4">
                    <span className="break-all">Simulation ID: <span className="font-mono font-semibold text-[#202020] dark:text-white">{simResult.simulation_id}</span></span>
                    <span className="break-all">Ledger TX: <span className="font-mono font-semibold text-[#202020] dark:text-[#B99A63]">{simResult.blockchain_tx_id || "—"}</span></span>
                    <span>Security Notification: {simResult.notification_created ? "Recorded" : "Skipped"}</span>
                  </div>
                </div>
              )}

              {simLogs.length > 0 && (
                <div className="text-xs border-t border-[#EAF0F6] dark:border-[#9CB6D0]/20 pt-3 space-y-1.5">
                  <div className="font-semibold text-[#171717] dark:text-white">Recent Simulation Events ({simLogs.length})</div>
                  {simLogs.slice(0, 5).map((s) => (
                    <div key={s.id} className="flex flex-wrap items-center justify-between gap-2 text-[#404040] dark:text-[#C6D0DB]">
                      <span>
                        <Badge variant="amber">SIMULATION</Badge>{" "}
                        <span className="font-medium text-[#202020] dark:text-white">{String(s.details_json.evidence_code || s.entity_id || "")}</span> •{" "}
                        {String(s.details_json.simulation_id || "")} ({String(s.details_json.mutation_mode || "")})
                      </span>
                      <span className="font-mono text-[#404040] dark:text-[#CBD5E1]">{formatDateTime(s.created_at)}</span>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          )}

          <Card className="p-0 overflow-hidden">
            <div className="border-b border-[#C6D0DB] dark:border-[#9CB6D0]/20 px-4 sm:px-5 py-3.5 text-sm font-semibold text-[#171717] dark:text-white">
              Verification History
            </div>
            {history.length === 0 ? (
              <div className="p-8 text-center text-xs text-[#404040] dark:text-[#C6D0DB]">No verification runs recorded yet.</div>
            ) : (
              <>
                <div className="md:hidden divide-y divide-[#EAF0F6] dark:divide-[#9CB6D0]/15">
                  {history.map((h) => (
                    <div key={`m-ver-${h.id}`} className="p-4 space-y-2 text-xs">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <Link to={`/evidence/${h.evidence_id}`} className="font-mono font-semibold text-[#202020] dark:text-[#9CB6D0] hover:underline">
                          {h.evidence_code || h.evidence_id}
                        </Link>
                        <Badge variant={h.result === "VERIFIED_MATCH" ? "emerald" : "red"}>
                          {h.verdict_label}
                        </Badge>
                      </div>
                      <div className="flex flex-wrap gap-2">
                        <HashPill hash={h.computed_sha256} label="Computed:" />
                        <HashPill hash={h.registered_sha256} label="Baseline:" />
                      </div>
                      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#404040] dark:text-[#CBD5E1]">
                        <span>By: <span className="font-medium text-[#171717] dark:text-white">{h.verified_by_name || h.verified_by_id}</span></span>
                        <span>{formatDateTime(h.created_at)}</span>
                      </div>
                      <button
                        type="button"
                        onClick={() => void handleDownloadVerificationPdf(h.id)}
                        className="inline-flex w-full justify-center cursor-pointer items-center gap-1.5 rounded border border-[#C6D0DB] bg-white px-3 py-1.5 text-xs font-medium text-[#171717] hover:border-[#172C4B] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#EAF0F6]"
                      >
                        <Download className="h-3.5 w-3.5" /> Download Verification PDF
                      </button>
                    </div>
                  ))}
                </div>
                <div className="hidden md:block overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="et-table-head border-b border-[#C6D0DB] bg-[#EAF0F6] text-[#171717] uppercase">
                      <tr>
                        <th className="px-4 py-3">Timestamp</th>
                        <th className="px-4 py-3">Evidence</th>
                        <th className="px-4 py-3">Verdict</th>
                        <th className="px-4 py-3">Computed Hash</th>
                        <th className="px-4 py-3">Registered Hash</th>
                        <th className="px-4 py-3">Verifier</th>
                        <th className="px-4 py-3">Report</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#EAF0F6] dark:divide-[#9CB6D0]/15">
                      {history.map((h) => (
                        <tr key={h.id} className="hover:bg-[#F6F8FB] dark:hover:bg-white/5">
                          <td className="px-4 py-3 text-[#404040] dark:text-[#CBD5E1] whitespace-nowrap">{formatDateTime(h.created_at)}</td>
                          <td className="px-4 py-3 font-mono">
                            <Link to={`/evidence/${h.evidence_id}`} className="font-semibold text-[#202020] dark:text-[#9CB6D0] hover:underline">
                              {h.evidence_code || h.evidence_id}
                            </Link>
                          </td>
                          <td className="px-4 py-3">
                            <Badge variant={h.result === "VERIFIED_MATCH" ? "emerald" : "red"}>
                              {h.verdict_label}
                            </Badge>
                          </td>
                          <td className="px-4 py-3 font-mono text-[#171717] dark:text-white">{h.computed_sha256.slice(0, 14)}…</td>
                          <td className="px-4 py-3 font-mono text-[#171717] dark:text-[#C6D0DB]">{h.registered_sha256.slice(0, 14)}…</td>
                          <td className="px-4 py-3 text-[#262626] dark:text-white">{h.verified_by_name || h.verified_by_id}</td>
                          <td className="px-4 py-3">
                            <button
                              type="button"
                              onClick={() => void handleDownloadVerificationPdf(h.id)}
                              className="inline-flex cursor-pointer items-center gap-1 rounded border border-[#C6D0DB] bg-white px-2 py-1 text-[#171717] hover:border-[#172C4B] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#EAF0F6]"
                            >
                              <Download className="h-3 w-3" /> PDF
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </Card>
        </div>
      )}
    </AppShell>
  );
}
