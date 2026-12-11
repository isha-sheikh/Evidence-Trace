import React, { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Download, Edit3, FileOutput, GitBranch, ShieldCheck } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import {
  Badge,
  Card,
  ErrorAlert,
  HashPill,
  LoadingState,
  ModeBadge,
  SuccessAlert,
} from "../components/ui/Primitives";
import { useAuth } from "../context/AuthContext";
import { api, ApiError } from "../lib/api";
import { formatBytes, formatDateTime } from "../lib/format";
import type { AccessAuditLog, CustodyEvent, EvidenceItem, VerificationResult } from "../types";

export function EvidenceDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { user } = useAuth();
  const [evidence, setEvidence] = useState<EvidenceItem | null>(null);
  const [custody, setCustody] = useState<CustodyEvent[]>([]);
  const [audits, setAudits] = useState<AccessAuditLog[]>([]);
  const [verifications, setVerifications] = useState<VerificationResult[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  // Derivative registration form
  const [showDerive, setShowDerive] = useState(false);
  const [derivTitle, setDerivTitle] = useState("");
  const [derivType, setDerivType] = useState("document");
  const [derivOp, setDerivOp] = useState("");
  const [derivPurpose, setDerivPurpose] = useState("");
  const [derivFile, setDerivFile] = useState<File | null>(null);
  const [deriving, setDeriving] = useState(false);
  const [createdChild, setCreatedChild] = useState<EvidenceItem | null>(null);

  // Metadata edit form
  const [showEdit, setShowEdit] = useState(false);
  const [editTitle, setEditTitle] = useState("");
  const [editPurpose, setEditPurpose] = useState("");
  const [editDescription, setEditDescription] = useState("");
  const [savingMeta, setSavingMeta] = useState(false);

  const loadAll = useCallback(async (evidenceId: string) => {
    setLoading(true);
    setError(null);
    try {
      const [ev, cust, aud, ver] = await Promise.all([
        api.get<EvidenceItem>(`/evidence/${evidenceId}`),
        api.get<CustodyEvent[]>(`/custody?evidence_id=${evidenceId}`),
        api.get<AccessAuditLog[]>(`/audit?evidence_id=${evidenceId}`),
        api.get<VerificationResult[]>(`/verify/history?evidence_id=${evidenceId}`),
      ]);
      setEvidence(ev);
      setCustody(cust);
      setAudits(aud);
      setVerifications(ver);
      setEditTitle(ev.title);
      setEditPurpose(ev.purpose);
      setEditDescription(ev.description || "");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load evidence details.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!id) return;
    setCreatedChild(null);
    void loadAll(id);
  }, [id, loadAll]);

  const handleDownload = async () => {
    if (!evidence) return;
    setError(null);
    try {
      const { blob, filename } = await api.downloadBlob(`/evidence/${evidence.id}/download`);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
      setSuccess("Decrypted artifact downloaded and DOWNLOAD audit logged.");
      const aud = await api.get<AccessAuditLog[]>(`/audit?evidence_id=${evidence.id}`);
      setAudits(aud);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Download failed.");
    }
  };

  const handleExport = async () => {
    if (!evidence) return;
    setError(null);
    try {
      const bundle = await api.get<Record<string, unknown>>(`/evidence/${evidence.id}/export`);
      const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${evidence.evidence_code}-provenance-bundle.json`;
      a.click();
      URL.revokeObjectURL(url);
      setSuccess("Provenance bundle exported and EXPORT audit logged.");
      const aud = await api.get<AccessAuditLog[]>(`/audit?evidence_id=${evidence.id}`);
      setAudits(aud);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Export failed.");
    }
  };

  const handleCreateDerivative = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!evidence || !derivFile) return;
    setError(null);
    setSuccess(null);
    setDeriving(true);
    try {
      const fd = new FormData();
      fd.append("title", derivTitle.trim());
      fd.append("evidence_type", derivType);
      fd.append("operation", derivOp.trim());
      fd.append("purpose", derivPurpose.trim());
      fd.append("file", derivFile);
      const child = await api.post<EvidenceItem>(`/evidence/${evidence.id}/derivatives`, fd);
      setCreatedChild(child);
      setSuccess(`Derivative ${child.evidence_code} linked to parent ${evidence.evidence_code}.`);
      setShowDerive(false);
      setDerivTitle("");
      setDerivOp("");
      setDerivPurpose("");
      setDerivFile(null);
      const aud = await api.get<AccessAuditLog[]>(`/audit?evidence_id=${evidence.id}`);
      setAudits(aud);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Derivative registration failed.");
    } finally {
      setDeriving(false);
    }
  };

  const handleSaveMetadata = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!evidence) return;
    setError(null);
    setSuccess(null);
    setSavingMeta(true);
    try {
      const updated = await api.patch<EvidenceItem>(`/evidence/${evidence.id}`, {
        title: editTitle.trim(),
        purpose: editPurpose.trim(),
        description: editDescription.trim(),
      });
      setEvidence(updated);
      setShowEdit(false);
      setSuccess("Evidence descriptive metadata updated (cryptographic SHA-256 and file remain immutable).");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to update metadata.");
    } finally {
      setSavingMeta(false);
    }
  };

  const canDerive = user?.role === "Administrator" || user?.role === "Investigator";
  const canEditMeta =
    !!evidence &&
    !!user &&
    (user.role === "Administrator" ||
      (user.role === "Investigator" &&
        (evidence.registered_by_id === user.id || evidence.current_custodian_id === user.id)));

  return (
    <AppShell
      title={evidence ? `${evidence.evidence_code} — ${evidence.title}` : "Evidence Details"}
      subtitle="Cryptographic identity, custody state, off-chain encryption metadata, and derivative creation"
      actions={
        evidence && (
          <>
            <button
              type="button"
              onClick={handleDownload}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-cyan-500/35 bg-cyan-500/10 px-3 py-2 text-xs font-medium text-cyan-200 hover:bg-cyan-500/20"
            >
              <Download className="h-3.5 w-3.5" /> Download Decrypted
            </button>
            <button
              type="button"
              onClick={handleExport}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-teal-500/35 bg-teal-500/10 px-3 py-2 text-xs font-medium text-teal-200 hover:bg-teal-500/20"
            >
              <FileOutput className="h-3.5 w-3.5" /> Export Provenance
            </button>
            <Link
              to={`/lineage/${evidence.id}`}
              className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 px-3 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400"
            >
              <GitBranch className="h-3.5 w-3.5" /> View Lineage Graph
            </Link>
          </>
        )
      }
    >
      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      {createdChild && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-teal-500/40 bg-teal-950/30 px-4 py-2.5 text-xs text-teal-200">
          <span>
            Created derivative <span className="font-mono font-semibold">{createdChild.evidence_code}</span> (Generation{" "}
            {createdChild.generation})
          </span>
          <Link to={`/evidence/${createdChild.id}`} className="font-semibold text-cyan-300 hover:underline">
            Open Child Artifact →
          </Link>
        </div>
      )}

      {loading && <LoadingState />}

      {evidence && (
        <div className="space-y-6">
          <Card glow className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant={evidence.generation === 0 ? "teal" : "cyan"}>
                  {evidence.generation === 0 ? "ORIGINAL (GEN 0)" : `DERIVATIVE (GEN ${evidence.generation})`}
                </Badge>
                <Badge variant="slate">{evidence.evidence_type}</Badge>
                <Badge variant="amber">{evidence.custody_status}</Badge>
                {evidence.parent_evidence_id && (
                  <Link
                    to={`/evidence/${evidence.parent_evidence_id}`}
                    className="rounded-full border border-cyan-500/30 bg-cyan-500/10 px-2.5 py-0.5 text-xs text-cyan-300 hover:bg-cyan-500/20"
                  >
                    Parent Artifact →
                  </Link>
                )}
              </div>
              <ModeBadge mode={evidence.blockchain_mode} />
            </div>

            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 text-xs">
              <div>
                <div className="text-slate-400">SHA-256 Digest</div>
                <div className="mt-1"><HashPill hash={evidence.sha256_hash} /></div>
              </div>
              <div>
                <div className="text-slate-400">Case</div>
                <div className="mt-1 font-mono text-slate-100">{evidence.case_number || evidence.case_id}</div>
              </div>
              <div>
                <div className="text-slate-400">Original Filename &amp; Size</div>
                <div className="mt-1 text-slate-100">{evidence.original_filename} ({formatBytes(evidence.file_size_bytes)})</div>
              </div>
              <div>
                <div className="text-slate-400">Encryption</div>
                <div className="mt-1 font-mono text-teal-300">{evidence.encryption_alg}</div>
              </div>
              <div>
                <div className="text-slate-400">Current Custodian</div>
                <div className="mt-1 text-slate-100">{evidence.current_custodian_name || evidence.current_custodian_id}</div>
              </div>
              <div>
                <div className="text-slate-400">Registered By &amp; Time</div>
                <div className="mt-1 text-slate-100">
                  {evidence.registered_by_name || evidence.registered_by_id} • {formatDateTime(evidence.created_at)}
                </div>
              </div>
              <div>
                <div className="text-slate-400">Blockchain TX ID</div>
                <div className="mt-1 font-mono text-cyan-300 break-all">{evidence.blockchain_tx_id || "—"}</div>
              </div>
              {evidence.derivation_operation && (
                <div>
                  <div className="text-slate-400">Derivation Operation</div>
                  <div className="mt-1 text-teal-300">{evidence.derivation_operation}</div>
                </div>
              )}
              <div className="sm:col-span-2">
                <div className="text-slate-400">Purpose</div>
                <div className="mt-1 text-slate-200">{evidence.purpose}</div>
              </div>
              {evidence.description && (
                <div className="sm:col-span-3">
                  <div className="text-slate-400">Forensic Description</div>
                  <div className="mt-1 text-slate-300 whitespace-pre-wrap">{evidence.description}</div>
                </div>
              )}
            </div>

            <div className="flex flex-wrap gap-3 border-t border-slate-800 pt-4">
              {canDerive && (
                <button
                  type="button"
                  onClick={() => setShowDerive((s) => !s)}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-cyan-400/40 bg-cyan-500/15 px-3.5 py-2 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/25"
                >
                  <GitBranch className="h-3.5 w-3.5" />
                  {showDerive ? "Hide Derivative Form" : "Register Derivative Artifact"}
                </button>
              )}
              {canEditMeta && (
                <button
                  type="button"
                  onClick={() => setShowEdit((s) => !s)}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-700 px-3.5 py-2 text-xs font-medium text-slate-200 hover:border-cyan-400"
                >
                  <Edit3 className="h-3.5 w-3.5" />
                  {showEdit ? "Cancel Edit" : "Edit Metadata"}
                </button>
              )}
              <Link
                to={`/verify?evidenceId=${evidence.id}`}
                className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/35 bg-emerald-500/10 px-3.5 py-2 text-xs font-medium text-emerald-200 hover:bg-emerald-500/20"
              >
                <ShieldCheck className="h-3.5 w-3.5" /> Verify File Integrity
              </Link>
            </div>
          </Card>

          {showEdit && canEditMeta && (
            <Card>
              <h2 className="text-sm font-semibold text-white mb-4">Update Descriptive Metadata</h2>
              <form onSubmit={handleSaveMetadata} className="space-y-3">
                <input
                  type="text"
                  required
                  minLength={2}
                  value={editTitle}
                  onChange={(e) => setEditTitle(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-sm text-white"
                />
                <input
                  type="text"
                  required
                  minLength={2}
                  value={editPurpose}
                  onChange={(e) => setEditPurpose(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-sm text-white"
                />
                <textarea
                  rows={3}
                  value={editDescription}
                  onChange={(e) => setEditDescription(e.target.value)}
                  placeholder="Forensic description"
                  className="w-full rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-sm text-white"
                />
                <div className="flex justify-end">
                  <button
                    type="submit"
                    disabled={savingMeta}
                    className="cursor-pointer rounded-lg bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 disabled:opacity-50"
                  >
                    {savingMeta ? "Saving..." : "Save Metadata"}
                  </button>
                </div>
              </form>
            </Card>
          )}

          {showDerive && canDerive && (
            <Card>
              <h2 className="text-sm font-semibold text-white mb-4">
                Register Derivative Linked to {evidence.evidence_code}
              </h2>
              <form onSubmit={handleCreateDerivative} className="grid gap-3.5 sm:grid-cols-2">
                <input
                  type="text"
                  required
                  value={derivTitle}
                  onChange={(e) => setDerivTitle(e.target.value)}
                  placeholder="Derivative title (e.g. Extracted Images Archive)"
                  className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-sm text-white"
                />
                <input
                  type="text"
                  required
                  value={derivOp}
                  onChange={(e) => setDerivOp(e.target.value)}
                  placeholder="Operation (e.g. Image Extraction, Log Filtering)"
                  className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-sm text-white"
                />
                <select
                  value={derivType}
                  onChange={(e) => setDerivType(e.target.value)}
                  className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-sm text-white"
                >
                  <option value="image">Image</option>
                  <option value="video">Video</option>
                  <option value="document">Document</option>
                  <option value="email">Email</option>
                  <option value="log">Log</option>
                  <option value="chat_record">Chat Record</option>
                  <option value="other">Other</option>
                </select>
                <input
                  type="file"
                  required
                  onChange={(e) => setDerivFile(e.target.files?.[0] || null)}
                  className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-1.5 text-xs text-slate-300"
                />
                <input
                  type="text"
                  required
                  value={derivPurpose}
                  onChange={(e) => setDerivPurpose(e.target.value)}
                  placeholder="Forensic purpose of this derivative"
                  className="sm:col-span-2 rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-sm text-white"
                />
                <div className="sm:col-span-2 flex justify-end">
                  <button
                    type="submit"
                    disabled={deriving}
                    className="cursor-pointer rounded-lg bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
                  >
                    {deriving ? "Registering Derivative..." : "Link Derivative & Record Lineage"}
                  </button>
                </div>
              </form>
            </Card>
          )}

          <div className="grid gap-6 lg:grid-cols-2">
            <Card className="space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-white">Custody Transfer History ({custody.length})</h2>
                <Link to="/custody" className="text-xs text-cyan-400 hover:underline">Manage Transfers</Link>
              </div>
              {custody.length === 0 ? (
                <p className="text-xs text-slate-400">No custody transfers recorded for this artifact.</p>
              ) : (
                <div className="space-y-2 text-xs">
                  {custody.map((c) => (
                    <div key={c.id} className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5 space-y-1">
                      <div className="flex items-center justify-between">
                        <span className="text-slate-200 font-medium">
                          {c.sender_name || c.sender_id} → {c.receiver_name || c.receiver_id}
                        </span>
                        <Badge variant={c.status === "ACKNOWLEDGED" ? "emerald" : c.status === "REJECTED" ? "red" : "amber"}>
                          {c.status}
                        </Badge>
                      </div>
                      <div className="text-slate-400">
                        {c.location} • {c.purpose} • {formatDateTime(c.created_at)}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </Card>

            <Card className="space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-white">Integrity Verifications ({verifications.length})</h2>
                <Link to={`/verify?evidenceId=${evidence.id}`} className="text-xs text-cyan-400 hover:underline">Run Check</Link>
              </div>
              {verifications.length === 0 ? (
                <p className="text-xs text-slate-400">No integrity verification checks executed yet.</p>
              ) : (
                <div className="space-y-2 text-xs">
                  {verifications.map((v) => (
                    <div key={v.id} className="rounded-lg border border-slate-800 bg-slate-950/60 p-2.5 space-y-1">
                      <div className="flex items-center justify-between">
                        <Badge variant={v.result === "VERIFIED_MATCH" ? "emerald" : "red"}>{v.verdict_label}</Badge>
                        <span className="text-slate-400">{formatDateTime(v.created_at)}</span>
                      </div>
                      <div className="font-mono text-slate-400">
                        {v.uploaded_filename} • {v.computed_sha256.slice(0, 16)}…
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </div>

          <Card className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-white">Artifact Access Audit Trail ({audits.length})</h2>
              <Link to="/audit" className="text-xs text-cyan-400 hover:underline">Full Audit Console</Link>
            </div>
            {audits.length === 0 ? (
              <p className="text-xs text-slate-400">No access audit entries recorded.</p>
            ) : (
              <div className="divide-y divide-slate-800/80 text-xs">
                {audits.slice(0, 10).map((a) => (
                  <div key={a.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                    <div className="flex items-center gap-2">
                      <Badge variant={a.action === "DERIVE" ? "teal" : a.action === "TRANSFER" ? "amber" : "cyan"}>
                        {a.action}
                      </Badge>
                      <span className="text-slate-200">{a.user_name || a.user_email}</span>
                      {a.blockchain_tx_id && <span className="font-mono text-slate-500">{a.blockchain_tx_id}</span>}
                    </div>
                    <span className="text-slate-400">{formatDateTime(a.created_at)}</span>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>
      )}
    </AppShell>
  );
}
