import React, { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Archive, Download, Edit3, FileOutput, FileText, GitBranch, Lock, RefreshCw, ShieldCheck, Unlock } from "lucide-react";
import { EvidenceLabelCard } from "../components/evidence/EvidenceLabelCard";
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
import { api, ApiError, isRequestAborted } from "../lib/api";
import { appendTimezoneParams, formatBytes, formatDateTime } from "../lib/format";
import { canDeriveEvidence, canEditEvidenceMeta, canPlaceLegalHold, isAdmin, normalizeRole } from "../lib/roles";
import type { AccessAuditLog, CustodyEvent, EvidenceItem, EvidenceLabel, LineageGraph, VerificationResult } from "../types";

export function EvidenceDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { user } = useAuth();
  const [evidence, setEvidence] = useState<EvidenceItem | null>(null);
  const [labelData, setLabelData] = useState<EvidenceLabel | null>(null);
  const [lineageGraph, setLineageGraph] = useState<LineageGraph | null>(null);
  const [custody, setCustody] = useState<CustodyEvent[]>([]);
  const [audits, setAudits] = useState<AccessAuditLog[]>([]);
  const [verifications, setVerifications] = useState<VerificationResult[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  // Derivative / Revision form
  const [showDerive, setShowDerive] = useState(false);
  const [showRevise, setShowRevise] = useState(false);
  const [derivTitle, setDerivTitle] = useState("");
  const [derivType, setDerivType] = useState("document");
  const [derivOp, setDerivOp] = useState("");
  const [derivPurpose, setDerivPurpose] = useState("");
  const [derivToolName, setDerivToolName] = useState("Forensic Workbench");
  const [derivToolVersion, setDerivToolVersion] = useState("1.0");
  const [derivFile, setDerivFile] = useState<File | null>(null);
  const [deriving, setDeriving] = useState(false);
  const [createdChild, setCreatedChild] = useState<EvidenceItem | null>(null);

  // Metadata edit form
  const [showEdit, setShowEdit] = useState(false);
  const [editTitle, setEditTitle] = useState("");
  const [editPurpose, setEditPurpose] = useState("");
  const [editDescription, setEditDescription] = useState("");
  const [editLocation, setEditLocation] = useState("");
  const [savingMeta, setSavingMeta] = useState(false);

  // Legal hold & disposition forms
  const [holdReason, setHoldReason] = useState("");
  const [retentionDate, setRetentionDate] = useState("");
  const [dispositionStatus, setDispositionStatus] = useState<"ACTIVE" | "ARCHIVED" | "DISPOSED">("ARCHIVED");
  const [dispositionNotes, setDispositionNotes] = useState("");

  const loadAll = useCallback(async (evidenceId: string, force = false, signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      // Load evidence first so the newly generated VIEW access audit appears immediately below
      const ev = await api.get<EvidenceItem>(`/evidence/${evidenceId}`, { force: true, signal });
      const [cust, aud, ver, lbl, lin] = await Promise.all([
        api.get<CustodyEvent[]>(`/custody?evidence_id=${evidenceId}`, { force, signal }),
        api.get<AccessAuditLog[]>(`/audit?evidence_id=${evidenceId}`, { force: true, signal }),
        api.get<VerificationResult[]>(`/verify/history?evidence_id=${evidenceId}`, { force, signal }),
        api.get<EvidenceLabel>(`/evidence/${evidenceId}/label`, { ttlMs: 120_000, force, signal }),
        api.get<LineageGraph>(`/evidence/${evidenceId}/lineage`, { force, signal }).catch(() => null),
      ]);
      setEvidence(ev);
      setCustody(cust);
      setAudits(aud);
      setVerifications(ver);
      setLabelData(lbl);
      setLineageGraph(lin);
      setEditTitle(ev.title);
      setEditPurpose(ev.purpose);
      setEditDescription(ev.description || "");
      setEditLocation(ev.storage_location || "Digital Vault");
    } catch (err) {
      if (isRequestAborted(err)) return;
      setError(err instanceof ApiError ? err.detail : "Failed to load evidence details.");
    } finally {
      if (!signal?.aborted) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    if (!id) return;
    setCreatedChild(null);
    setShowRevise(false);
    setShowDerive(false);
    const controller = new AbortController();
    void loadAll(id, false, controller.signal);
    return () => controller.abort();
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
      setSuccess("Decrypted artifact downloaded without altering registered original; DOWNLOAD audit logged.");
      const aud = await api.get<AccessAuditLog[]>(`/audit?evidence_id=${evidence.id}`);
      setAudits(aud);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Download failed.");
    }
  };

  const handleExport = async (fmt: "pdf" | "json") => {
    if (!evidence) return;
    setError(null);
    try {
      if (fmt === "pdf") {
        const qs = appendTimezoneParams(new URLSearchParams({ fmt: "pdf" }));
        const { blob, filename } = await api.downloadBlob(`/evidence/${evidence.id}/export?${qs.toString()}`);
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = filename;
        a.click();
        URL.revokeObjectURL(url);
      } else {
        const bundle = await api.get<Record<string, unknown>>(`/evidence/${evidence.id}/export?fmt=json`);
        const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: "application/json" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `${evidence.evidence_code}-provenance-bundle.json`;
        a.click();
        URL.revokeObjectURL(url);
      }
      setSuccess(`Provenance ${fmt.toUpperCase()} report exported and EXPORT audit logged.`);
      const aud = await api.get<AccessAuditLog[]>(`/audit?evidence_id=${evidence.id}`);
      setAudits(aud);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Export failed.");
    }
  };

  const handleAuditCertificate = async () => {
    if (!evidence) return;
    setError(null);
    try {
      const qs = appendTimezoneParams(new URLSearchParams({ evidence_id: evidence.id }));
      const { blob, filename } = await api.downloadBlob(`/audit/certificate?${qs.toString()}`);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
      setSuccess(`PDF Forensic Audit Certificate downloaded for ${evidence.evidence_code}.`);
      const aud = await api.get<AccessAuditLog[]>(`/audit?evidence_id=${evidence.id}`);
      setAudits(aud);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to generate PDF audit certificate.");
    }
  };

  const handleCreateDerivative = async (e: React.FormEvent, isRevision = false) => {
    e.preventDefault();
    if (!evidence || !derivFile) return;
    setError(null);
    setSuccess(null);
    setDeriving(true);
    try {
      const fd = new FormData();
      fd.append("title", derivTitle.trim());
      fd.append("evidence_type", derivType);
      fd.append("operation", derivOp.trim() || (isRevision ? "Derivative Artifact Revision" : "Forensic Derivation"));
      fd.append("purpose", derivPurpose.trim());
      fd.append("tool_name", derivToolName.trim() || "Forensic Workbench");
      fd.append("tool_version", derivToolVersion.trim() || "1.0");
      fd.append("file", derivFile);
      const endpoint = isRevision ? `/evidence/${evidence.id}/revise` : `/evidence/${evidence.id}/derivatives`;
      const child = await api.post<EvidenceItem>(endpoint, fd);
      setCreatedChild(child);
      setSuccess(
        isRevision
          ? `Revised derivative ${child.evidence_code} (Gen ${child.generation}) created; previous version preserved.`
          : `Derivative ${child.evidence_code} linked to parent ${evidence.evidence_code}.`
      );
      setShowDerive(false);
      setShowRevise(false);
      setDerivTitle("");
      setDerivOp("");
      setDerivPurpose("");
      setDerivFile(null);
      const [aud, lin] = await Promise.all([
        api.get<AccessAuditLog[]>(`/audit?evidence_id=${evidence.id}`),
        api.get<LineageGraph>(`/evidence/${evidence.id}/lineage`).catch(() => null),
      ]);
      setAudits(aud);
      setLineageGraph(lin);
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
      const payload: Record<string, string> = {
        description: editDescription.trim(),
        storage_location: editLocation.trim() || "Digital Vault",
      };
      if (evidence.generation > 0 || isAdmin(user?.role)) {
        payload.title = editTitle.trim();
        payload.purpose = editPurpose.trim();
      }
      const updated = await api.patch<EvidenceItem>(`/evidence/${evidence.id}`, payload);
      setEvidence(updated);
      setShowEdit(false);
      setSuccess("Evidence metadata updated (SHA-256 baseline and encrypted file remain immutable).");
      const lbl = await api.get<EvidenceLabel>(`/evidence/${evidence.id}/label`);
      setLabelData(lbl);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to update metadata.");
    } finally {
      setSavingMeta(false);
    }
  };

  const handleToggleHold = async (enableHold: boolean) => {
    if (!evidence) return;
    setError(null);
    setSuccess(null);
    try {
      const updated = await api.post<EvidenceItem>(`/evidence/${evidence.id}/hold`, {
        legal_hold: enableHold,
        legal_hold_reason: enableHold ? holdReason.trim() || "Active legal preservation hold" : "",
        retention_until: retentionDate ? new Date(retentionDate).toISOString() : null,
      });
      setEvidence(updated);
      setSuccess(enableHold ? "Legal Hold placed and recorded on ledger." : "Legal Hold released.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Legal hold update failed.");
    }
  };

  const handleUpdateDisposition = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!evidence) return;
    setError(null);
    setSuccess(null);
    try {
      const updated = await api.post<EvidenceItem>(`/evidence/${evidence.id}/disposition`, {
        disposition_status: dispositionStatus,
        disposition_notes: dispositionNotes.trim(),
      });
      setEvidence(updated);
      setDispositionNotes("");
      setSuccess(`Disposition updated to ${updated.disposition_status} and anchored on ledger.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Disposition update failed.");
    }
  };

  const adminUser = isAdmin(user?.role);
  const canDerive = canDeriveEvidence(user?.role);
  const canEditMeta =
    !!evidence &&
    !!user &&
    !evidence.legal_hold &&
    evidence.disposition_status === "ACTIVE" &&
    (adminUser ||
      (canEditEvidenceMeta(user.role) &&
        (evidence.registered_by_id === user.id || evidence.current_custodian_id === user.id)));
  const canManageHold =
    !!evidence &&
    !!user &&
    canPlaceLegalHold(user.role) &&
    (adminUser ||
      normalizeRole(user.role) === "Senior Investigator" ||
      evidence.registered_by_id === user.id ||
      evidence.current_custodian_id === user.id);

  return (
    <AppShell
      title={evidence ? `${evidence.evidence_code} — ${evidence.title}` : "Evidence Details"}
      subtitle="Cryptographic identity, custody state, original evidence protection, legal hold, and derivative creation"
      actions={
        evidence && (
          <>
            <button
              type="button"
              onClick={handleDownload}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-[#172C4B] px-3 py-2 text-xs font-semibold text-white hover:bg-[#243E60] dark:bg-white dark:text-[#14243D]"
            >
              <Download className="h-3.5 w-3.5 text-[#B99A63] dark:text-[#172C4B]" /> Download Decrypted
            </button>
            <button
              type="button"
              onClick={() => void handleExport("pdf")}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs font-medium text-[#171717] hover:border-[#172C4B] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#EAF0F6]"
            >
              <FileOutput className="h-3.5 w-3.5" /> Provenance PDF
            </button>
            <button
              type="button"
              onClick={() => void handleExport("json")}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#C6D0DB] bg-white px-3 py-2 text-xs font-medium text-[#171717] hover:border-[#172C4B] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#EAF0F6]"
            >
              JSON
            </button>
            <button
              type="button"
              onClick={() => void handleAuditCertificate()}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#B99A63]/55 bg-[#B99A63]/15 px-3 py-2 text-xs font-semibold text-[#171717] hover:bg-[#B99A63]/25 dark:text-[#E8D5B0]"
            >
              <FileText className="h-3.5 w-3.5 text-[#7A5E2E] dark:text-[#B99A63]" /> Audit Certificate (PDF)
            </button>
            <Link
              to={`/lineage/${evidence.id}`}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#9CB6D0] bg-[#EAF0F6] px-3 py-2 text-xs font-semibold text-[#171717] hover:bg-[#C6D0DB]/50 dark:border-[#9CB6D0]/40 dark:bg-[#243E60] dark:text-white"
            >
              <GitBranch className="h-3.5 w-3.5" /> View Lineage Graph
            </Link>
          </>
        )
      }
    >
      <ErrorAlert message={error} onRetry={() => { if (id) void loadAll(id, true); }} />
      <SuccessAlert message={success} />

      {createdChild && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-emerald-300 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-900 dark:border-emerald-500/40 dark:bg-emerald-950/40 dark:text-emerald-100">
          <span>
            Created derivative <span className="font-mono font-semibold">{createdChild.evidence_code}</span> (Generation{" "}
            {createdChild.generation})
          </span>
          <Link to={`/evidence/${createdChild.id}`} className="font-semibold text-[#171717] dark:text-[#EAF0F6] hover:underline">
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
                {evidence.legal_hold && <Badge variant="red">LEGAL HOLD</Badge>}
                <Badge variant={evidence.disposition_status === "ACTIVE" ? "emerald" : "slate"}>
                  {evidence.disposition_status}
                </Badge>
                {evidence.parent_evidence_id && (
                  <Link
                    to={`/evidence/${evidence.parent_evidence_id}`}
                    className="rounded-full border border-[#9CB6D0] bg-[#EAF0F6] px-2.5 py-0.5 text-xs font-medium text-[#171717] hover:bg-[#C6D0DB]/50 dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#EAF0F6]"
                  >
                    Parent Artifact →
                  </Link>
                )}
              </div>
              <ModeBadge mode={evidence.blockchain_mode} />
            </div>

            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 text-xs">
              <div>
                <div className="text-[#404040] dark:text-[#CBD5E1]">SHA-256 Digest (Immutable)</div>
                <div className="mt-1"><HashPill hash={evidence.sha256_hash} /></div>
              </div>
              <div>
                <div className="text-[#404040] dark:text-[#CBD5E1]">Case</div>
                <div className="mt-1 font-mono font-semibold text-[#202020] dark:text-white">{evidence.case_number || evidence.case_id}</div>
              </div>
              <div className="min-w-0">
                <div className="text-[#404040] dark:text-[#CBD5E1]">Original Filename &amp; Size</div>
                <div className="mt-1 font-medium text-[#202020] dark:text-white break-all">{evidence.original_filename} ({formatBytes(evidence.file_size_bytes)})</div>
              </div>
              <div className="min-w-0">
                <div className="text-[#404040] dark:text-[#CBD5E1]">Storage Location &amp; Encryption</div>
                <div className="mt-1 font-medium text-[#404040] dark:text-[#C6D0DB] break-words">
                  {evidence.storage_location || "Digital Vault"} • <span className="font-mono text-[#171717] dark:text-white">{evidence.encryption_alg}</span>
                </div>
              </div>
              <div className="min-w-0">
                <div className="text-[#404040] dark:text-[#CBD5E1]">Current Custodian</div>
                <div className="mt-1 font-medium text-[#171717] dark:text-white break-words">{evidence.current_custodian_name || evidence.current_custodian_id}</div>
              </div>
              <div className="min-w-0">
                <div className="text-[#404040] dark:text-[#CBD5E1]">Registered By &amp; Time</div>
                <div className="mt-1 text-[#404040] dark:text-[#EAF0F6] break-words">
                  <span className="text-[#171717] dark:text-white font-medium">{evidence.registered_by_name || evidence.registered_by_id}</span> • {formatDateTime(evidence.created_at)}
                </div>
              </div>
              <div className="min-w-0">
                <div className="text-[#404040] dark:text-[#CBD5E1]">Blockchain TX ID</div>
                <div className="mt-1 font-mono font-medium text-[#202020] dark:text-[#B99A63] break-all">{evidence.blockchain_tx_id || "—"}</div>
              </div>
              {evidence.legal_hold && (
                <div className="sm:col-span-2 min-w-0">
                  <div className="text-rose-800 dark:text-rose-300 font-semibold">Legal Hold Active</div>
                  <div className="mt-1 text-[#171717] dark:text-[#EAF0F6] break-words">
                    {evidence.legal_hold_reason || "Preservation hold enabled"}
                    {evidence.retention_until ? ` • Retain until ${formatDateTime(evidence.retention_until)}` : ""}
                  </div>
                </div>
              )}
              {evidence.derivation_operation && (
                <div className="min-w-0">
                  <div className="text-[#404040] dark:text-[#CBD5E1]">Derivation Operation</div>
                  <div className="mt-1 font-medium text-[#171717] dark:text-[#EAF0F6] break-words">{evidence.derivation_operation}</div>
                </div>
              )}
              <div className="sm:col-span-2 min-w-0">
                <div className="text-[#404040] dark:text-[#CBD5E1]">Purpose</div>
                <div className="mt-1 text-[#171717] dark:text-[#EAF0F6] break-words">{evidence.purpose}</div>
              </div>
              {evidence.description && (
                <div className="sm:col-span-2 lg:col-span-3 min-w-0">
                  <div className="text-[#404040] dark:text-[#CBD5E1]">Forensic Description</div>
                  <div className="mt-1 text-[#333333] dark:text-[#C6D0DB] whitespace-pre-wrap break-words">{evidence.description}</div>
                </div>
              )}
            </div>

            <div className="flex flex-wrap gap-3 border-t border-[#EAF0F6] dark:border-[#9CB6D0]/20 pt-4">
              {canDerive && (
                <button
                  type="button"
                  onClick={() => {
                    setShowRevise(false);
                    setShowDerive((s) => !s);
                  }}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-[#172C4B] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#243E60] dark:bg-white dark:text-[#14243D]"
                >
                  <GitBranch className="h-3.5 w-3.5 text-[#B99A63] dark:text-[#172C4B]" />
                  {showDerive ? "Hide Derivative Form" : "Register Derivative Artifact"}
                </button>
              )}
              {canDerive && evidence.generation > 0 && (
                <button
                  type="button"
                  onClick={() => {
                    setShowDerive(false);
                    setShowRevise((s) => {
                      const next = !s;
                      if (next) {
                        setDerivTitle(`${evidence.title} (Revised)`);
                        setDerivType(evidence.evidence_type);
                        setDerivOp("Derivative Artifact Revision");
                        setDerivPurpose(evidence.purpose);
                      }
                      return next;
                    });
                  }}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#9CB6D0] bg-[#EAF0F6] px-3.5 py-2 text-xs font-semibold text-[#171717] hover:border-[#172C4B] dark:border-[#9CB6D0]/30 dark:bg-[#243E60] dark:text-white"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  {showRevise ? "Hide Revision Form" : "Create Revised Version (Preserve Previous)"}
                </button>
              )}
              {canEditMeta && (
                <button
                  type="button"
                  onClick={() => setShowEdit((s) => !s)}
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#C6D0DB] bg-white px-3.5 py-2 text-xs font-medium text-[#171717] hover:border-[#172C4B] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#EAF0F6]"
                >
                  <Edit3 className="h-3.5 w-3.5" />
                  {showEdit ? "Cancel Edit" : "Edit Notes / Location"}
                </button>
              )}
              <Link
                to={`/verify?evidenceId=${evidence.id}`}
                className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-300 bg-emerald-50 px-3.5 py-2 text-xs font-semibold text-emerald-900 hover:bg-emerald-100 dark:border-emerald-500/35 dark:bg-emerald-950/40 dark:text-emerald-200"
              >
                <ShieldCheck className="h-3.5 w-3.5" /> Verify File Integrity
              </Link>
            </div>
          </Card>

          {labelData && <EvidenceLabelCard label={labelData} />}

          {lineageGraph && (
            <Card className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-[#171717] dark:text-white">
                  Version History &amp; Derivative Lineage ({lineageGraph.nodes.length} Artifact Version{lineageGraph.nodes.length === 1 ? "" : "s"})
                </h2>
                <Link to={`/lineage/${evidence.id}`} className="text-xs font-semibold text-[#171717] dark:text-[#9CB6D0] hover:underline">
                  Inspect Interactive DAG →
                </Link>
              </div>
              {lineageGraph.warnings && lineageGraph.warnings.length > 0 && (
                <div className="rounded-lg border border-[#B99A63]/55 bg-[#B99A63]/10 px-3 py-2 text-xs text-[#171717] dark:text-[#EAF0F6]">
                  {lineageGraph.warnings.join(" | ")}
                </div>
              )}
              <div className="space-y-2 text-xs">
                {lineageGraph.nodes.map((node) => (
                  <div
                    key={node.id}
                    className={`flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2 ${
                      node.id === evidence.id
                        ? "border-[#172C4B] bg-[#EAF0F6] dark:border-[#B99A63] dark:bg-[#243E60]/70"
                        : "border-[#C6D0DB] bg-[#F6F8FB] dark:border-[#9CB6D0]/20 dark:bg-[#14243D]/70"
                    }`}
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant={node.generation === 0 ? "teal" : "cyan"}>
                        {node.evidence_code} • G{node.generation}
                      </Badge>
                      <span className="font-semibold text-[#171717] dark:text-white">{node.title}</span>
                      <span className="text-[#404040] dark:text-[#C6D0DB]">{node.derivation_operation || "Original"}</span>
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="font-mono text-[#171717] dark:text-[#C6D0DB]">{node.sha256_hash.slice(0, 14)}…</span>
                      {node.id !== evidence.id ? (
                        <Link to={`/evidence/${node.id}`} className="font-semibold text-[#171717] dark:text-[#9CB6D0] hover:underline">
                          Open Version →
                        </Link>
                      ) : (
                        <span className="text-[#7A5E2E] dark:text-[#B99A63] font-semibold">Current</span>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </Card>
          )}

          {showEdit && canEditMeta && (
            <Card>
              <h2 className="text-sm font-semibold text-[#171717] dark:text-white mb-2">Update Storage Location &amp; Descriptive Notes</h2>
              {evidence.generation === 0 && !adminUser && (
                <p className="text-xs text-[#5C4318] dark:text-[#B99A63] mb-3">
                  Original evidence protection active: registered title, file bytes, and SHA-256 hash are locked against modification.
                </p>
              )}
              <form onSubmit={handleSaveMetadata} className="space-y-3">
                {(evidence.generation > 0 || adminUser) && (
                  <>
                    <input
                      type="text"
                      required
                      minLength={2}
                      value={editTitle}
                      onChange={(e) => setEditTitle(e.target.value)}
                      className="et-input w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-sm text-[#171717]"
                    />
                    <input
                      type="text"
                      required
                      minLength={2}
                      value={editPurpose}
                      onChange={(e) => setEditPurpose(e.target.value)}
                      className="et-input w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-sm text-[#171717]"
                    />
                  </>
                )}
                <input
                  type="text"
                  required
                  minLength={2}
                  value={editLocation}
                  onChange={(e) => setEditLocation(e.target.value)}
                  placeholder="Storage Location"
                  className="et-input w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-sm text-[#171717] placeholder-[#666666]"
                />
                <textarea
                  rows={3}
                  value={editDescription}
                  onChange={(e) => setEditDescription(e.target.value)}
                  placeholder="Forensic description"
                  className="et-input w-full rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-sm text-[#171717] placeholder-[#666666]"
                />
                <div className="flex justify-end">
                  <button
                    type="submit"
                    disabled={savingMeta}
                    className="cursor-pointer rounded-lg bg-[#172C4B] px-4 py-2 text-xs font-semibold text-white hover:bg-[#243E60] disabled:opacity-50"
                  >
                    {savingMeta ? "Saving..." : "Save Metadata"}
                  </button>
                </div>
              </form>
            </Card>
          )}

          {(showDerive || showRevise) && canDerive && (
            <Card>
              <h2 className="text-sm font-semibold text-[#171717] dark:text-white mb-2">
                {showRevise
                  ? `Create Revised Version of ${evidence.evidence_code} (Previous Version Preserved)`
                  : `Register Derivative Linked to ${evidence.evidence_code}`}
              </h2>
              {showRevise && (
                <p className="text-xs text-[#404040] dark:text-[#C6D0DB] mb-3">
                  Uploading a revised artifact stores a separate encrypted copy with its own SHA-256 hash and preserves{" "}
                  <span className="font-mono font-semibold text-[#202020] dark:text-white">{evidence.evidence_code}</span> unchanged as parent.
                </p>
              )}
              <form onSubmit={(e) => void handleCreateDerivative(e, showRevise)} className="grid gap-3.5 sm:grid-cols-2">
                <input
                  type="text"
                  required
                  value={derivTitle}
                  onChange={(e) => setDerivTitle(e.target.value)}
                  placeholder="Derivative title (e.g. Extracted Images Archive)"
                  className="et-input rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-sm text-[#171717] placeholder-[#666666]"
                />
                <input
                  type="text"
                  required
                  value={derivOp}
                  onChange={(e) => setDerivOp(e.target.value)}
                  placeholder="Operation (e.g. Image Extraction, Log Filtering)"
                  className="et-input rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-sm text-[#171717] placeholder-[#666666]"
                />
                <input
                  type="text"
                  value={derivToolName}
                  onChange={(e) => setDerivToolName(e.target.value)}
                  placeholder="Forensic Tool Name (e.g. Autopsy)"
                  className="et-input rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-sm text-[#171717] placeholder-[#666666]"
                />
                <input
                  type="text"
                  value={derivToolVersion}
                  onChange={(e) => setDerivToolVersion(e.target.value)}
                  placeholder="Tool Version (e.g. 4.21.0)"
                  className="et-input rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-sm text-[#171717] placeholder-[#666666]"
                />
                <select
                  value={derivType}
                  onChange={(e) => setDerivType(e.target.value)}
                  className="et-input rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-sm text-[#171717]"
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
                  className="et-input w-full min-w-0 rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-1.5 text-xs text-[#333333] file:mr-2 file:rounded file:border-0 file:bg-[#172C4B] file:px-2.5 file:py-1 file:text-xs file:text-white"
                />
                <input
                  type="text"
                  required
                  value={derivPurpose}
                  onChange={(e) => setDerivPurpose(e.target.value)}
                  placeholder="Forensic purpose of this derivative"
                  className="et-input sm:col-span-2 rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-sm text-[#171717] placeholder-[#666666]"
                />
                <div className="sm:col-span-2 flex justify-end">
                  <button
                    type="submit"
                    disabled={deriving}
                    className="cursor-pointer rounded-lg bg-[#172C4B] px-4 py-2 text-xs font-semibold text-white hover:bg-[#243E60] disabled:opacity-50"
                  >
                    {deriving
                      ? "Saving..."
                      : showRevise
                        ? "Save Revised Version (Preserve Previous)"
                        : "Link Derivative & Record Lineage"}
                  </button>
                </div>
              </form>
            </Card>
          )}

          {canManageHold && (
            <div className="grid gap-6 lg:grid-cols-2">
              <Card className="space-y-3">
                <h2 className="text-sm font-semibold text-[#171717] dark:text-white flex items-center gap-2">
                  <Lock className="h-4 w-4 text-rose-700 dark:text-rose-300" />
                  Legal Hold &amp; Retention Governance
                </h2>
                <div className="grid gap-2 sm:grid-cols-2">
                  <input
                    type="text"
                    value={holdReason}
                    onChange={(e) => setHoldReason(e.target.value)}
                    placeholder="Legal hold court order / reason"
                    className="et-input rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs text-[#171717] placeholder-[#666666]"
                  />
                  <input
                    type="date"
                    value={retentionDate}
                    onChange={(e) => setRetentionDate(e.target.value)}
                    className="et-input rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs text-[#171717]"
                    aria-label="Retention date"
                  />
                </div>
                <div className="flex flex-wrap gap-2">
                  {!evidence.legal_hold ? (
                    <button
                      type="button"
                      onClick={() => void handleToggleHold(true)}
                      className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-rose-50 border border-rose-300 px-3 py-1.5 text-xs font-semibold text-rose-900 hover:bg-rose-100 dark:bg-rose-950/50 dark:border-rose-500/40 dark:text-rose-200"
                    >
                      <Lock className="h-3.5 w-3.5" /> Place Legal Hold
                    </button>
                  ) : adminUser ? (
                    <button
                      type="button"
                      onClick={() => void handleToggleHold(false)}
                      className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-emerald-50 border border-emerald-300 px-3 py-1.5 text-xs font-semibold text-emerald-900 hover:bg-emerald-100 dark:bg-emerald-950/50 dark:border-emerald-500/40 dark:text-emerald-200"
                    >
                      <Unlock className="h-3.5 w-3.5" /> Release Legal Hold (Admin)
                    </button>
                  ) : (
                    <div className="text-xs text-[#5C4318] dark:text-[#B99A63]">
                      Legal hold active — only an Administrator may release it directly.
                    </div>
                  )}
                </div>
              </Card>

              <Card className="space-y-3">
                <h2 className="text-sm font-semibold text-[#171717] dark:text-white flex items-center gap-2">
                  <Archive className="h-4 w-4 text-[#7A5E2E] dark:text-[#B99A63]" />
                  Evidence Archival &amp; Disposition
                </h2>
                <form onSubmit={handleUpdateDisposition} className="grid gap-2 sm:grid-cols-3">
                  <select
                    value={dispositionStatus}
                    onChange={(e) => setDispositionStatus(e.target.value as "ACTIVE" | "ARCHIVED" | "DISPOSED")}
                    className="et-input rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs text-[#171717]"
                  >
                    <option value="ACTIVE">ACTIVE</option>
                    <option value="ARCHIVED">ARCHIVED</option>
                    {adminUser && <option value="DISPOSED">DISPOSED (Admin)</option>}
                  </select>
                  <input
                    type="text"
                    required
                    minLength={3}
                    value={dispositionNotes}
                    onChange={(e) => setDispositionNotes(e.target.value)}
                    placeholder="Disposition justification note"
                    className="et-input sm:col-span-2 rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs text-[#171717] placeholder-[#666666]"
                  />
                  <div className="sm:col-span-3 flex justify-end">
                    <button
                      type="submit"
                      className="cursor-pointer rounded-lg border border-[#B99A63]/55 bg-[#B99A63]/15 px-3 py-1.5 text-xs font-semibold text-[#171717] hover:bg-[#B99A63]/25 dark:text-[#E8D5B0]"
                    >
                      Update Disposition
                    </button>
                  </div>
                </form>
              </Card>
            </div>
          )}

          <div className="grid gap-6 lg:grid-cols-2">
            <Card className="space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-[#171717] dark:text-white">Custody Transfer History ({custody.length})</h2>
                <Link to="/custody" className="text-xs font-medium text-[#171717] dark:text-[#9CB6D0] hover:underline">Manage Transfers</Link>
              </div>
              {custody.length === 0 ? (
                <p className="text-xs text-[#404040] dark:text-[#C6D0DB]">No custody transfers recorded for this artifact.</p>
              ) : (
                <div className="space-y-2 text-xs">
                  {custody.map((c) => (
                    <div key={c.id} className="et-surface rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] p-2.5 space-y-1">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-[#171717] dark:text-white font-medium break-words">
                          {c.sender_name || c.sender_id} → {c.receiver_name || c.receiver_id}
                        </span>
                        <Badge variant={c.status === "ACKNOWLEDGED" ? "emerald" : c.status === "REJECTED" ? "red" : "amber"}>
                          {c.status}
                        </Badge>
                      </div>
                      <div className="text-[#404040] dark:text-[#C6D0DB] break-words">
                        {c.location} • {c.purpose} • {formatDateTime(c.created_at)}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </Card>

            <Card className="space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-[#171717] dark:text-white">Integrity Verifications ({verifications.length})</h2>
                <Link to={`/verify?evidenceId=${evidence.id}`} className="text-xs font-medium text-[#171717] dark:text-[#9CB6D0] hover:underline">Run Check</Link>
              </div>
              {verifications.length === 0 ? (
                <p className="text-xs text-[#404040] dark:text-[#C6D0DB]">No integrity verification checks executed yet.</p>
              ) : (
                <div className="space-y-2 text-xs">
                  {verifications.map((v) => (
                    <div key={v.id} className="et-surface rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] p-2.5 space-y-1">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <Badge variant={v.result === "VERIFIED_MATCH" ? "emerald" : "red"}>{v.verdict_label}</Badge>
                        <span className="text-[#404040] dark:text-[#CBD5E1]">{formatDateTime(v.created_at)}</span>
                      </div>
                      <div className="font-mono text-[#202020] dark:text-[#C6D0DB] break-all">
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
              <h2 className="text-sm font-semibold text-[#171717] dark:text-white">Artifact Access Audit Trail ({audits.length})</h2>
              <Link to="/audit" className="text-xs font-medium text-[#171717] dark:text-[#9CB6D0] hover:underline">Full Audit Console</Link>
            </div>
            {audits.length === 0 ? (
              <p className="text-xs text-[#404040] dark:text-[#C6D0DB]">No access audit entries recorded.</p>
            ) : (
              <div className="divide-y divide-[#EAF0F6] dark:divide-[#9CB6D0]/15 text-xs">
                {audits.slice(0, 10).map((a) => (
                  <div key={a.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                    <div className="flex flex-wrap items-center gap-2 min-w-0">
                      <Badge variant={a.action === "DERIVE" ? "teal" : a.action === "TRANSFER" ? "amber" : "cyan"}>
                        {a.action}
                      </Badge>
                      <span className="font-medium text-[#171717] dark:text-white break-words">{a.user_name || a.user_email}</span>
                      {a.blockchain_tx_id && <span className="font-mono text-[#202020] dark:text-[#CBD5E1] break-all">{a.blockchain_tx_id}</span>}
                    </div>
                    <span className="text-[#404040] dark:text-[#CBD5E1]">{formatDateTime(a.created_at)}</span>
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
