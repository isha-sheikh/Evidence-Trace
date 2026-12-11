import React, { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { AlertTriangle, CheckCircle2, ShieldCheck, UploadCloud } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { Badge, Card, EmptyState, ErrorAlert, HashPill, LoadingState, ModeBadge } from "../components/ui/Primitives";
import { api, ApiError } from "../lib/api";
import { trackEvent } from "../lib/analytics";
import { formatBytes, formatDateTime } from "../lib/format";
import type { EvidenceItem, VerificationResult } from "../types";

export function IntegrityVerifyPage() {
  const [params] = useSearchParams();
  const [evidenceList, setEvidenceList] = useState<EvidenceItem[]>([]);
  const [history, setHistory] = useState<VerificationResult[]>([]);
  const [evidenceId, setEvidenceId] = useState(params.get("evidenceId") || "");
  const [notes, setNotes] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [latest, setLatest] = useState<VerificationResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [verifying, setVerifying] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadData = async () => {
    setLoading(true);
    try {
      const [items, hist] = await Promise.all([
        api.get<EvidenceItem[]>("/evidence"),
        api.get<VerificationResult[]>("/verify/history"),
      ]);
      setEvidenceList(items);
      setHistory(hist);
      if (!evidenceId && items.length > 0) setEvidenceId(items[0].id);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load verification workspace.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadData();
  }, []);

  const handleVerify = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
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

  const selectedTarget = evidenceList.find((ev) => ev.id === evidenceId) || null;

  return (
    <AppShell
      title="Integrity Verification"
      subtitle="Recalculate SHA-256 of an uploaded artifact and compare against its registered cryptographic hash"
    >
      <ErrorAlert message={error} />

      {loading ? (
        <LoadingState />
      ) : (
        <div className="space-y-6">
          <Card glow>
            <h2 className="text-sm font-semibold text-white mb-4 flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-cyan-400" />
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
                  <div>
                    <label className="block text-xs text-slate-300 mb-1.5">Registered Evidence Target</label>
                    <select
                      required
                      value={evidenceId}
                      onChange={(e) => setEvidenceId(e.target.value)}
                      className="w-full rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2.5 text-xs text-white"
                    >
                      {evidenceList.map((ev) => (
                        <option key={ev.id} value={ev.id}>
                          {ev.evidence_code} — {ev.title} ({ev.sha256_hash.slice(0, 10)}…)
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs text-slate-300 mb-1.5">Verification Notes (optional)</label>
                    <input
                      type="text"
                      value={notes}
                      onChange={(e) => setNotes(e.target.value)}
                      placeholder="e.g., Pre-trial exhibit verification"
                      className="w-full rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white"
                    />
                  </div>
                </div>

                <label className="flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed border-cyan-500/35 bg-slate-950/60 p-6 text-center hover:border-cyan-400">
                  <UploadCloud className="mb-2 h-7 w-7 text-cyan-400" />
                  <span className="text-sm font-medium text-slate-200">
                    {file ? `${file.name} (${(file.size / 1024).toFixed(1)} KB)` : "Select suspect or retrieved file for SHA-256 comparison"}
                  </span>
                  <input type="file" className="hidden" onChange={(e) => setFile(e.target.files?.[0] || null)} />
                </label>

                {selectedTarget && (
                  <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800 bg-slate-950/70 px-3.5 py-2.5 text-xs">
                    <div className="flex flex-wrap items-center gap-3">
                      <span className="text-slate-400">Registered Baseline:</span>
                      <HashPill hash={selectedTarget.sha256_hash} />
                      <span className="text-slate-400">
                        {selectedTarget.original_filename} ({formatBytes(selectedTarget.file_size_bytes)})
                      </span>
                    </div>
                    <Link to={`/evidence/${selectedTarget.id}`} className="text-cyan-400 hover:underline">
                      Inspect Artifact →
                    </Link>
                  </div>
                )}

                <div className="flex justify-end">
                  <button
                    type="submit"
                    disabled={verifying}
                    className="cursor-pointer rounded-lg bg-cyan-500 px-5 py-2.5 text-xs font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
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
                  ? "border-emerald-500/50 bg-emerald-950/20"
                  : "border-rose-500/60 bg-rose-950/25"
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-3">
                  {latest.result === "VERIFIED_MATCH" ? (
                    <CheckCircle2 className="h-8 w-8 text-emerald-400" />
                  ) : (
                    <AlertTriangle className="h-8 w-8 text-rose-400" />
                  )}
                  <div>
                    <div className="text-lg font-bold text-white">{latest.verdict_label}</div>
                    <div className="text-xs text-slate-300">
                      {latest.evidence_code} • {latest.uploaded_filename}
                    </div>
                  </div>
                </div>
                <ModeBadge mode={latest.blockchain_mode} />
              </div>
              <div className="mt-4 grid gap-3 sm:grid-cols-2 text-xs">
                <div>
                  <span className="text-slate-400 block mb-1">Computed SHA-256 (Uploaded File)</span>
                  <HashPill hash={latest.computed_sha256} />
                </div>
                <div>
                  <span className="text-slate-400 block mb-1">Registered SHA-256 (Baseline)</span>
                  <HashPill hash={latest.registered_sha256} />
                </div>
              </div>
            </Card>
          )}

          <Card className="overflow-x-auto p-0">
            <div className="border-b border-slate-800 px-5 py-3.5 text-sm font-semibold text-white">
              Verification History
            </div>
            {history.length === 0 ? (
              <div className="p-8 text-center text-xs text-slate-400">No verification runs recorded yet.</div>
            ) : (
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-800 bg-slate-950/70 text-slate-400 uppercase">
                  <tr>
                    <th className="px-4 py-3">Timestamp</th>
                    <th className="px-4 py-3">Evidence</th>
                    <th className="px-4 py-3">Verdict</th>
                    <th className="px-4 py-3">Computed Hash</th>
                    <th className="px-4 py-3">Registered Hash</th>
                    <th className="px-4 py-3">Verifier</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {history.map((h) => (
                    <tr key={h.id}>
                      <td className="px-4 py-3 text-slate-300 whitespace-nowrap">{formatDateTime(h.created_at)}</td>
                      <td className="px-4 py-3 font-mono">
                        <Link to={`/evidence/${h.evidence_id}`} className="text-cyan-300 hover:underline">
                          {h.evidence_code || h.evidence_id}
                        </Link>
                      </td>
                      <td className="px-4 py-3">
                        <Badge variant={h.result === "VERIFIED_MATCH" ? "emerald" : "red"}>
                          {h.verdict_label}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 font-mono text-slate-300">{h.computed_sha256.slice(0, 14)}…</td>
                      <td className="px-4 py-3 font-mono text-slate-400">{h.registered_sha256.slice(0, 14)}…</td>
                      <td className="px-4 py-3 text-slate-200">{h.verified_by_name || h.verified_by_id}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Card>
        </div>
      )}
    </AppShell>
  );
}
