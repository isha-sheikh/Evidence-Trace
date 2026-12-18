import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Download, FileJson, FileText, Printer, ShieldAlert } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { Badge, Card, EmptyState, ErrorAlert, LoadingState, ModeBadge } from "../components/ui/Primitives";
import { api, ApiError, isRequestAborted } from "../lib/api";
import { appendTimezoneParams, formatDateTime } from "../lib/format";
import type { AccessAuditLog, EvidenceItem, ForensicCase, SecurityAuditLog } from "../types";

const ACTIONS = ["", "VIEW", "DOWNLOAD", "DERIVE", "TRANSFER", "EXPORT"] as const;
const OUTCOMES = ["", "SUCCESS", "FAILURE", "DENIED"] as const;

export function AuditLogsPage() {
  const [tab, setTab] = useState<"access" | "security">("access");
  const [logs, setLogs] = useState<AccessAuditLog[]>(() => api.peek<AccessAuditLog[]>("/audit") ?? []);
  const [securityLogs, setSecurityLogs] = useState<SecurityAuditLog[]>(
    () => api.peek<SecurityAuditLog[]>("/audit/security") ?? []
  );
  const [evidenceList, setEvidenceList] = useState<EvidenceItem[]>(() => api.peek<EvidenceItem[]>("/evidence") ?? []);
  const [caseList, setCaseList] = useState<ForensicCase[]>(() => api.peek<ForensicCase[]>("/cases") ?? []);
  const [actionFilter, setActionFilter] = useState<string>("");
  const [evidenceFilter, setEvidenceFilter] = useState<string>("");
  const [caseFilter, setCaseFilter] = useState<string>("");
  const [outcomeFilter, setOutcomeFilter] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(() => !api.peek<AccessAuditLog[]>("/audit"));
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    api
      .get<EvidenceItem[]>("/evidence", { signal: controller.signal })
      .then(setEvidenceList)
      .catch(() => {
        // non-blocking
      });
    api
      .get<ForensicCase[]>("/cases", { signal: controller.signal })
      .then(setCaseList)
      .catch(() => {
        // non-blocking
      });
    return () => controller.abort();
  }, []);

  const loadLogs = useCallback(async (force = false, signal?: AbortSignal) => {
    const targetPath = (() => {
      if (tab === "access") {
        const qs = new URLSearchParams();
        if (actionFilter) qs.set("action", actionFilter);
        if (evidenceFilter) qs.set("evidence_id", evidenceFilter);
        const q = qs.toString() ? `?${qs.toString()}` : "";
        return `/audit${q}`;
      }
      const qs = new URLSearchParams();
      if (outcomeFilter) qs.set("outcome", outcomeFilter);
      const q = qs.toString() ? `?${qs.toString()}` : "";
      return `/audit/security${q}`;
    })();
    if (force || (tab === "access" ? !api.peek<AccessAuditLog[]>(targetPath) : !api.peek<SecurityAuditLog[]>(targetPath))) {
      setLoading(true);
    }
    setError(null);
    try {
      if (tab === "access") {
        const rows = await api.get<AccessAuditLog[]>(targetPath, { force, signal });
        setLogs(rows);
      } else {
        const rows = await api.get<SecurityAuditLog[]>(targetPath, { force, signal });
        setSecurityLogs(rows);
      }
    } catch (err) {
      if (isRequestAborted(err)) return;
      setError(err instanceof ApiError ? err.detail : "Failed to load audit logs.");
    } finally {
      if (!signal?.aborted) {
        setLoading(false);
      }
    }
  }, [tab, actionFilter, evidenceFilter, outcomeFilter]);

  useEffect(() => {
    const controller = new AbortController();
    void loadLogs(false, controller.signal);
    return () => controller.abort();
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
      appendTimezoneParams(qs);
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
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-[#172C4B] px-3 py-2 text-xs font-semibold text-white hover:bg-[#243E60] dark:bg-white dark:text-[#14243D]"
          >
            <FileText className="h-3.5 w-3.5 text-[#B99A63] dark:text-[#172C4B]" /> Audit Certificate (PDF)
          </button>
          <button
            type="button"
            onClick={() => void handleAuditCertificate(true)}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs font-medium text-[#171717] hover:border-[#172C4B] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#EAF0F6]"
          >
            <Printer className="h-3.5 w-3.5" /> Open / Print PDF
          </button>
          <button
            type="button"
            onClick={() => void handleExport("csv")}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#C6D0DB] bg-white px-3 py-2 text-xs font-medium text-[#171717] hover:border-[#172C4B] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#EAF0F6]"
          >
            <Download className="h-3.5 w-3.5" /> Export CSV
          </button>
          <button
            type="button"
            onClick={() => void handleExport("json")}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#9CB6D0] bg-[#EAF0F6] px-3 py-2 text-xs font-medium text-[#171717] hover:border-[#172C4B] dark:border-[#9CB6D0]/30 dark:bg-[#243E60] dark:text-white"
          >
            <FileJson className="h-3.5 w-3.5" /> Export JSON
          </button>
        </div>
      }
    >
      <ErrorAlert message={error} onRetry={() => void loadLogs(true)} />

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => setTab("access")}
            className={`cursor-pointer rounded-lg border px-3.5 py-2 text-xs font-semibold ${
              tab === "access"
                ? "border-[#172C4B] bg-[#172C4B] text-white"
                : "border-[#C6D0DB] bg-white text-[#333333] hover:text-[#171717] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#C6D0DB]"
            }`}
          >
            Evidence Access Logs
          </button>
          <button
            type="button"
            onClick={() => setTab("security")}
            className={`inline-flex cursor-pointer items-center gap-1.5 rounded-lg border px-3.5 py-2 text-xs font-semibold ${
              tab === "security"
                ? "border-[#B99A63] bg-[#172C4B] text-white"
                : "border-[#C6D0DB] bg-white text-[#333333] hover:text-[#171717] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#C6D0DB]"
            }`}
          >
            <ShieldAlert className="h-3.5 w-3.5 text-[#B99A63]" /> Case &amp; Security Audit Logs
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
                    ? "border-[#172C4B] bg-[#172C4B] text-white"
                    : "border-[#C6D0DB] bg-white text-[#333333] hover:border-[#172C4B] hover:text-[#171717] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#C6D0DB]"
                }`}
              >
                {act || "ALL ACTIONS"}
              </button>
            ))}
          </div>

          <div className="flex w-full lg:w-auto flex-col sm:flex-row flex-wrap gap-2">
            <select
              value={caseFilter}
              onChange={(e) => setCaseFilter(e.target.value)}
              aria-label="Filter PDF Certificate by Case"
              className="et-input w-full sm:w-auto sm:min-w-[200px] min-w-0 rounded-lg border border-[#C6D0DB] bg-white px-3 py-1.5 text-xs text-[#171717] focus:border-[#172C4B] focus:outline-none"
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
              className="et-input w-full sm:w-auto sm:min-w-[240px] min-w-0 rounded-lg border border-[#C6D0DB] bg-white px-3 py-1.5 text-xs text-[#171717] focus:border-[#172C4B] focus:outline-none"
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
                  ? "border-[#B99A63] bg-[#172C4B] text-white"
                  : "border-[#C6D0DB] bg-white text-[#333333] hover:border-[#172C4B] hover:text-[#171717] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#C6D0DB]"
              }`}
            >
              {out || "ALL OUTCOMES"}
            </button>
          ))}
        </div>
      )}

      {loading && (tab === "access" ? logs.length === 0 : securityLogs.length === 0) ? (
        <LoadingState />
      ) : tab === "access" ? (
        logs.length === 0 ? (
          <EmptyState
            title="No Matching Access Audit Events"
            description="Access events appear automatically whenever evidence is viewed, downloaded, derived, transferred, or exported."
          />
        ) : (
          <Card className="p-0 overflow-hidden">
            <div className="md:hidden divide-y divide-[#EAF0F6] dark:divide-[#9CB6D0]/15">
              {logs.map((row) => (
                <div key={`m-acc-${row.id}`} className="p-4 space-y-2 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Badge variant={row.action === "DERIVE" ? "teal" : row.action === "TRANSFER" ? "amber" : "cyan"}>
                        {row.action}
                      </Badge>
                      <Link to={`/evidence/${row.evidence_id}`} className="font-mono font-semibold text-[#202020] dark:text-[#9CB6D0] hover:underline">
                        {row.evidence_code || row.evidence_id.slice(0, 8)}
                      </Link>
                    </div>
                    <ModeBadge mode={row.blockchain_mode} />
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-1 text-[#404040] dark:text-[#C6D0DB]">
                    <div className="break-words">Analyst: <span className="font-medium text-[#171717] dark:text-white">{row.user_name || row.user_email}</span></div>
                    <div className="font-mono text-[#262626] dark:text-[#CBD5E1]">IP: {row.ip_address || "—"}</div>
                  </div>
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#404040] dark:text-[#CBD5E1]">
                    <span className="font-mono text-[#202020] dark:text-[#B99A63] break-all">TX: {row.blockchain_tx_id || "—"}</span>
                    <span>{formatDateTime(row.created_at)}</span>
                  </div>
                </div>
              ))}
            </div>
            <div className="hidden md:block overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="et-table-head border-b border-[#C6D0DB] bg-[#EAF0F6] text-[#171717] uppercase">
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
                <tbody className="divide-y divide-[#EAF0F6] dark:divide-[#9CB6D0]/15">
                  {logs.map((row) => (
                    <tr key={row.id} className="hover:bg-[#F6F8FB] dark:hover:bg-white/5">
                      <td className="px-4 py-3 text-[#404040] dark:text-[#CBD5E1] whitespace-nowrap">{formatDateTime(row.created_at)}</td>
                      <td className="px-4 py-3">
                        <Badge variant={row.action === "DERIVE" ? "teal" : row.action === "TRANSFER" ? "amber" : "cyan"}>
                          {row.action}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 font-mono">
                        <Link to={`/evidence/${row.evidence_id}`} className="font-semibold text-[#202020] dark:text-[#9CB6D0] hover:underline">
                          {row.evidence_code || row.evidence_id.slice(0, 8)}
                        </Link>
                      </td>
                      <td className="px-4 py-3 text-[#262626] dark:text-white">{row.user_name || row.user_email}</td>
                      <td className="px-4 py-3 font-mono text-[#262626] dark:text-[#CBD5E1]">{row.ip_address || "—"}</td>
                      <td className="px-4 py-3 font-mono text-[#202020] dark:text-[#B99A63]">{row.blockchain_tx_id || "—"}</td>
                      <td className="px-4 py-3"><ModeBadge mode={row.blockchain_mode} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        )
      ) : securityLogs.length === 0 ? (
        <EmptyState
          title="No Security Audit Events"
          description="Authorized case, custody, verification, authentication, and administrative audit events appear here."
        />
      ) : (
        <Card className="p-0 overflow-hidden">
          <div className="md:hidden divide-y divide-[#EAF0F6] dark:divide-[#9CB6D0]/15">
            {securityLogs.map((s) => (
              <div key={`m-sec-${s.id}`} className="p-4 space-y-2 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-mono font-semibold text-[#171717] dark:text-[#9CB6D0] break-all">{s.event_type}</span>
                  <Badge variant={s.outcome === "SUCCESS" ? "emerald" : "red"}>{s.outcome}</Badge>
                </div>
                <div className="text-[#262626] dark:text-white break-all">{s.actor_email}</div>
                <div className="flex flex-wrap gap-x-4 gap-y-1 font-mono text-[11px] text-[#404040] dark:text-[#C6D0DB]">
                  <span>
                    Entity: {s.entity_type}
                    {s.entity_id ? `:${s.entity_id.slice(0, 8)}` : ""}
                  </span>
                  <span>IP: {s.ip_address || "—"}</span>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#404040] dark:text-[#CBD5E1]">
                  <span className="font-mono text-[#202020] dark:text-[#B99A63] break-all">TX: {s.blockchain_tx_id || "—"}</span>
                  <span>{formatDateTime(s.created_at)}</span>
                </div>
              </div>
            ))}
          </div>
          <div className="hidden md:block overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="et-table-head border-b border-[#C6D0DB] bg-[#EAF0F6] text-[#171717] uppercase">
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
              <tbody className="divide-y divide-[#EAF0F6] dark:divide-[#9CB6D0]/15">
                {securityLogs.map((s) => (
                  <tr key={s.id} className="hover:bg-[#F6F8FB] dark:hover:bg-white/5">
                    <td className="px-4 py-3 text-[#404040] dark:text-[#CBD5E1] whitespace-nowrap">{formatDateTime(s.created_at)}</td>
                    <td className="px-4 py-3 font-mono font-semibold text-[#171717] dark:text-[#9CB6D0]">{s.event_type}</td>
                    <td className="px-4 py-3">
                      <Badge variant={s.outcome === "SUCCESS" ? "emerald" : "red"}>{s.outcome}</Badge>
                    </td>
                    <td className="px-4 py-3 text-[#262626] dark:text-white">{s.actor_email}</td>
                    <td className="px-4 py-3 font-mono text-[#262626] dark:text-[#CBD5E1]">
                      {s.entity_type}
                      {s.entity_id ? `:${s.entity_id.slice(0, 8)}` : ""}
                    </td>
                    <td className="px-4 py-3 font-mono text-[#262626] dark:text-[#CBD5E1]">{s.ip_address || "—"}</td>
                    <td className="px-4 py-3 font-mono text-[#202020] dark:text-[#B99A63]">{s.blockchain_tx_id || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </AppShell>
  );
}
