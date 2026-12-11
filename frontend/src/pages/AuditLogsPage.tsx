import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Download, FileJson } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { Badge, Card, EmptyState, ErrorAlert, LoadingState, ModeBadge } from "../components/ui/Primitives";
import { api, ApiError } from "../lib/api";
import { formatDateTime } from "../lib/format";
import type { AccessAuditLog, EvidenceItem } from "../types";

const ACTIONS = ["", "VIEW", "DOWNLOAD", "DERIVE", "TRANSFER", "EXPORT"] as const;

export function AuditLogsPage() {
  const [logs, setLogs] = useState<AccessAuditLog[]>([]);
  const [evidenceList, setEvidenceList] = useState<EvidenceItem[]>([]);
  const [actionFilter, setActionFilter] = useState<string>("");
  const [evidenceFilter, setEvidenceFilter] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .get<EvidenceItem[]>("/evidence")
      .then(setEvidenceList)
      .catch(() => {
        // non-blocking
      });
  }, []);

  const loadLogs = async (action: string, evidenceId: string) => {
    setLoading(true);
    setError(null);
    try {
      const qs = new URLSearchParams();
      if (action) qs.set("action", action);
      if (evidenceId) qs.set("evidence_id", evidenceId);
      const q = qs.toString() ? `?${qs.toString()}` : "";
      const rows = await api.get<AccessAuditLog[]>(`/audit${q}`);
      setLogs(rows);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load audit logs.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadLogs(actionFilter, evidenceFilter);
  }, [actionFilter, evidenceFilter]);

  const handleExport = async (fmt: "csv" | "json") => {
    setError(null);
    try {
      const qs = new URLSearchParams({ fmt });
      if (actionFilter) qs.set("action", actionFilter);
      if (evidenceFilter) qs.set("evidence_id", evidenceFilter);
      const { blob, filename } = await api.downloadBlob(`/audit/export?${qs.toString()}`);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
      if (evidenceFilter) {
        void loadLogs(actionFilter, evidenceFilter);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : `${fmt.toUpperCase()} export failed.`);
    }
  };

  return (
    <AppShell
      title="Access Audit Logs"
      subtitle="Immutable, separately tracked VIEW, DOWNLOAD, DERIVE, TRANSFER, and EXPORT forensic actions"
      actions={
        <div className="flex flex-wrap gap-2">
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

      {loading ? (
        <LoadingState />
      ) : logs.length === 0 ? (
        <EmptyState
          title="No Matching Audit Events"
          description="Access events appear here automatically whenever evidence is viewed, downloaded, derived, transferred, or exported."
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
      )}
    </AppShell>
  );
}
