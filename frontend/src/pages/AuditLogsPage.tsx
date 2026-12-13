import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Download, FileJson, FileText, Printer, ShieldAlert } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { Badge, Card, EmptyState, ErrorAlert, LoadingState, ModeBadge } from "../components/ui/Primitives";
import { api, ApiError } from "../lib/api";
import { formatDateTime } from "../lib/format";
import type { AccessAuditLog, EvidenceItem, ForensicCase, SecurityAuditLog } from "../types";

const ACTIONS = ["", "VIEW", "DOWNLOAD", "DERIVE", "TRANSFER", "EXPORT"] as const;
const OUTCOMES = ["", "SUCCESS", "FAILURE", "DENIED"] as const;

export function AuditLogsPage() {
  const [tab, setTab] = useState<"access" | "security">("access");
  const [logs, setLogs] = useState<AccessAuditLog[]>([]);
  const [securityLogs, setSecurityLogs] = useState<SecurityAuditLog[]>([]);
  const [evidenceList, setEvidenceList] = useState<EvidenceItem[]>([]);
  const [caseList, setCaseList] = useState<ForensicCase[]>([]);
  const [actionFilter, setActionFilter] = useState<string>("");
  const [evidenceFilter, setEvidenceFilter] = useState<string>("");
  const [caseFilter, setCaseFilter] = useState<string>("");
  const [outcomeFilter, setOutcomeFilter] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .get<EvidenceItem[]>("/evidence")
      .then(setEvidenceList)
      .catch(() => {
        // non-blocking
      });
    api
      .get<ForensicCase[]>("/cases")
      .then(setCaseList)
      .catch(() => {
        // non-blocking
      });
  }, []);

  const loadLogs = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      if (tab === "access") {
        const qs = new URLSearchParams();
        if (actionFilter) qs.set("action", actionFilter);
        if (evidenceFilter) qs.set("evidence_id", evidenceFilter);
        const q = qs.toString() ? `?${qs.toString()}` : "";
        const rows = await api.get<AccessAuditLog[]>(`/audit${q}`);
        setLogs(rows);
      } else {
        const qs = new URLSearchParams();
        if (outcomeFilter) qs.set("outcome", outcomeFilter);
        const q = qs.toString() ? `?${qs.toString()}` : "";
        const rows = await api.get<SecurityAuditLog[]>(`/audit/security${q}`);
        setSecurityLogs(rows);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load audit logs.");
    } finally {
      setLoading(false);
    }
  }, [tab, actionFilter, evidenceFilter, outcomeFilter]);

  useEffect(() => {
    void loadLogs();
  }, [loadLogs]);

  const handleExport = async (fmt: "csv" | "json") => {
    setError(null);
    try {
      const qs = new URLSearchParams({ fmt });
      let endpoint = "/audit/export";
      if (tab === "access") {
        if (actionFilter) qs.set("action", actionFilter);
        if (evidenceFilter) qs.set("evidence_id", evidenceFilter);
      } else {
        endpoint = "/audit/security/export";
        if (outcomeFilter) qs.set("outcome", outcomeFilter);
      }
      const { blob, filename } = await api.downloadBlob(`${endpoint}?${qs.toString()}`);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
      if (tab === "access" && evidenceFilter) {
        void loadLogs();
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : `${fmt.toUpperCase()} export failed.`);
    }
  };

  const handleAuditCertificate = async (previewInTab: boolean) => {
    setError(null);
    try {
      const qs = new URLSearchParams();
      if (caseFilter) qs.set("case_id", caseFilter);
      if (evidenceFilter) qs.set("evidence_id", evidenceFilter);
      if (actionFilter) qs.set("action", actionFilter);
      if (outcomeFilter) qs.set("outcome", outcomeFilter);
      const q = qs.toString() ? `?${qs.toString()}` : "";
      const { blob, filename } = await api.downloadBlob(`/audit/certificate${q}`);
      const url = URL.createObjectURL(blob);
      if (previewInTab) {
        const opened = window.open(url, "_blank", "noopener,noreferrer");
        if (!opened) {
          const a = document.createElement("a");
          a.href = url;
          a.download = filename;
          a.click();
        }
        setTimeout(() => URL.revokeObjectURL(url), 60_000);
      } else {
        const a = document.createElement("a");
        a.href = url;
        a.download = filename;
        a.click();
        URL.revokeObjectURL(url);
      }
      void loadLogs();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "PDF Audit Certificate generation failed.");
    }
  };

  return (
    <AppShell
      title="Access & Security Audit Console"
      subtitle="Immutable evidence access events (VIEW, DOWNLOAD, DERIVE, TRANSFER, EXPORT) and case/auth security audit logs"
      actions={
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => void handleAuditCertificate(false)}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-cyan-500 px-3 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400"
          >
            <FileText className="h-3.5 w-3.5" /> Audit Certificate (PDF)
          </button>
          <button
            type="button"
            onClick={() => void handleAuditCertificate(true)}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-3 py-2 text-xs font-medium text-cyan-200 hover:bg-cyan-500/25"
          >
            <Printer className="h-3.5 w-3.5" /> Open / Print PDF
          </button>
          <button
            type="button"
            onClick={() => void handleExport("csv")}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-3 py-2 text-xs font-medium text-cyan-200 hover:bg-cyan-500/25"
          >
            <Download className="h-3.5 w-3.5" /> Export CSV
          </button>
          <button
            type="button"
            onClick={() => void handleExport("json")}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-teal-500/40 bg-teal-500/15 px-3 py-2 text-xs font-medium text-teal-200 hover:bg-teal-500/25"
          >
            <FileJson className="h-3.5 w-3.5" /> Export JSON
          </button>
        </div>
      }
    >
      <ErrorAlert message={error} />

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => setTab("access")}
            className={`cursor-pointer rounded-lg border px-3.5 py-2 text-xs font-semibold ${
              tab === "access"
                ? "border-cyan-400 bg-cyan-500/20 text-cyan-200"
                : "border-slate-700 bg-slate-900/60 text-slate-400 hover:text-white"
            }`}
          >
            Evidence Access Logs
          </button>
          <button
            type="button"
            onClick={() => setTab("security")}
            className={`inline-flex cursor-pointer items-center gap-1.5 rounded-lg border px-3.5 py-2 text-xs font-semibold ${
              tab === "security"
                ? "border-teal-400 bg-teal-500/20 text-teal-200"
                : "border-slate-700 bg-slate-900/60 text-slate-400 hover:text-white"
            }`}
          >
            <ShieldAlert className="h-3.5 w-3.5" /> Case &amp; Security Audit Logs
          </button>
        </div>
      </div>

      {tab === "access" ? (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-2">
            {ACTIONS.map((act) => (
              <button
                key={act || "ALL"}
                type="button"
                onClick={() => setActionFilter(act)}
                className={`cursor-pointer rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                  actionFilter === act
                    ? "border-cyan-400 bg-cyan-500/20 text-cyan-200"
                    : "border-slate-700 bg-slate-900/60 text-slate-400 hover:text-white"
                }`}
              >
                {act || "ALL ACTIONS"}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap gap-2">
            <select
              value={caseFilter}
              onChange={(e) => setCaseFilter(e.target.value)}
              aria-label="Filter PDF Certificate by Case"
              className="min-w-[200px] rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-1.5 text-xs text-white focus:border-cyan-400 focus:outline-none"
            >
              <option value="">All Cases (PDF Scope)</option>
              {caseList.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.case_number} — {c.title}
                </option>
              ))}
            </select>
            <select
              value={evidenceFilter}
              onChange={(e) => setEvidenceFilter(e.target.value)}
              className="min-w-[240px] rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-1.5 text-xs text-white focus:border-cyan-400 focus:outline-none"
            >
              <option value="">All Evidence Artifacts</option>
              {evidenceList.map((ev) => (
                <option key={ev.id} value={ev.id}>
                  {ev.evidence_code} — {ev.title}
                </option>
              ))}
            </select>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap gap-2">
          {OUTCOMES.map((out) => (
            <button
              key={out || "ALL_OUTCOMES"}
              type="button"
              onClick={() => setOutcomeFilter(out)}
              className={`cursor-pointer rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                outcomeFilter === out
                  ? "border-teal-400 bg-teal-500/20 text-teal-200"
                  : "border-slate-700 bg-slate-900/60 text-slate-400 hover:text-white"
              }`}
            >
              {out || "ALL OUTCOMES"}
            </button>
          ))}
        </div>
      )}

      {loading ? (
        <LoadingState />
      ) : tab === "access" ? (
        logs.length === 0 ? (
          <EmptyState
            title="No Matching Access Audit Events"
            description="Access events appear automatically whenever evidence is viewed, downloaded, derived, transferred, or exported."
          />
        ) : (
          <Card className="overflow-x-auto p-0">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 bg-slate-950/70 text-slate-400 uppercase">
                <tr>
                  <th className="px-4 py-3">Timestamp</th>
                  <th className="px-4 py-3">Action</th>
                  <th className="px-4 py-3">Evidence</th>
                  <th className="px-4 py-3">Analyst</th>
                  <th className="px-4 py-3">Source IP</th>
                  <th className="px-4 py-3">Blockchain TX</th>
                  <th className="px-4 py-3">Mode</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {logs.map((row) => (
                  <tr key={row.id} className="hover:bg-slate-900/40">
                    <td className="px-4 py-3 text-slate-300 whitespace-nowrap">{formatDateTime(row.created_at)}</td>
                    <td className="px-4 py-3">
                      <Badge variant={row.action === "DERIVE" ? "teal" : row.action === "TRANSFER" ? "amber" : "cyan"}>
                        {row.action}
                      </Badge>
                    </td>
                    <td className="px-4 py-3 font-mono">
                      <Link to={`/evidence/${row.evidence_id}`} className="text-cyan-300 hover:underline">
                        {row.evidence_code || row.evidence_id.slice(0, 8)}
                      </Link>
                    </td>
                    <td className="px-4 py-3 text-slate-200">{row.user_name || row.user_email}</td>
                    <td className="px-4 py-3 font-mono text-slate-400">{row.ip_address || "—"}</td>
                    <td className="px-4 py-3 font-mono text-slate-400">{row.blockchain_tx_id || "—"}</td>
                    <td className="px-4 py-3"><ModeBadge mode={row.blockchain_mode} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        )
      ) : securityLogs.length === 0 ? (
        <EmptyState
          title="No Security Audit Events"
          description="Authorized case, custody, verification, authentication, and administrative audit events appear here."
        />
      ) : (
        <Card className="overflow-x-auto p-0">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-800 bg-slate-950/70 text-slate-400 uppercase">
              <tr>
                <th className="px-4 py-3">Timestamp</th>
                <th className="px-4 py-3">Event Type</th>
                <th className="px-4 py-3">Outcome</th>
                <th className="px-4 py-3">Actor</th>
                <th className="px-4 py-3">Entity</th>
                <th className="px-4 py-3">IP Address</th>
                <th className="px-4 py-3">TX</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {securityLogs.map((s) => (
                <tr key={s.id} className="hover:bg-slate-900/40">
                  <td className="px-4 py-3 text-slate-300 whitespace-nowrap">{formatDateTime(s.created_at)}</td>
                  <td className="px-4 py-3 font-mono text-cyan-300">{s.event_type}</td>
                  <td className="px-4 py-3">
                    <Badge variant={s.outcome === "SUCCESS" ? "emerald" : "red"}>{s.outcome}</Badge>
                  </td>
                  <td className="px-4 py-3 text-slate-200">{s.actor_email}</td>
                  <td className="px-4 py-3 font-mono text-slate-400">
                    {s.entity_type}
                    {s.entity_id ? `:${s.entity_id.slice(0, 8)}` : ""}
                  </td>
                  <td className="px-4 py-3 font-mono text-slate-400">{s.ip_address || "—"}</td>
                  <td className="px-4 py-3 font-mono text-slate-400">{s.blockchain_tx_id || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </AppShell>
  );
}
