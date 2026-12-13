import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  ArrowRight,
  Bell,
  Blocks,
  FilePlus2,
  FolderKanban,
  GitBranch,
  HardDrive,
  History,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { OnboardingBanner } from "../components/onboarding/OnboardingBanner";
import { Badge, Card, EmptyState, ErrorAlert, LoadingState, ModeBadge } from "../components/ui/Primitives";
import { useAuth } from "../context/AuthContext";
import { api, ApiError } from "../lib/api";
import { canRegisterEvidence } from "../lib/roles";
import { formatDateTime } from "../lib/format";
import type { DashboardSummary } from "../types";

export function DashboardPage() {
  const { user } = useAuth();
  const [data, setData] = useState<DashboardSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .get<DashboardSummary>("/dashboard/summary")
      .then(setData)
      .catch((err) => setError(err instanceof ApiError ? err.detail : "Failed to load dashboard summary."))
      .finally(() => setLoading(false));
  }, []);

  const kpis = data
    ? [
        {
          label: "Active Cases",
          value: data.metrics.active_cases,
          sub: `${data.metrics.closed_cases} closed / ${data.metrics.total_cases} total`,
          icon: FolderKanban,
          color: "text-cyan-300",
        },
        {
          label: "Total Evidence",
          value: data.metrics.total_evidence,
          sub: `${data.metrics.original_evidence} orig / ${data.metrics.derivative_evidence} deriv • ${data.metrics.legal_hold_count} hold`,
          icon: FilePlus2,
          color: "text-teal-300",
        },
        {
          label: "Pending Transfers",
          value: data.metrics.pending_transfers,
          sub: `${data.metrics.lineage_links} lineage • ${data.metrics.pending_approvals} approvals`,
          icon: History,
          color: "text-amber-300",
        },
        {
          label: "Integrity Checks",
          value: data.metrics.verified_match + data.metrics.verified_mismatch,
          sub: `${data.metrics.verified_match} match / ${data.metrics.verified_mismatch} mismatch`,
          icon: ShieldCheck,
          color: "text-emerald-300",
        },
      ]
    : [];

  const maxAudit = data ? Math.max(1, ...data.charts.audit_breakdown.map((a) => a.count)) : 1;
  const maxType = data ? Math.max(1, ...data.charts.evidence_by_type.map((t) => t.count)) : 1;

  return (
    <AppShell
      title="Forensic Command Dashboard"
      subtitle="Real-time evidence provenance, custody status, security alerts, storage & ledger telemetry"
      actions={
        <>
          {data && <ModeBadge mode={data.blockchain.mode} />}
          {data && (
            <Link
              to="/notifications"
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900/80 px-3 py-2 text-xs text-slate-200 hover:border-cyan-400"
            >
              <Bell className="h-3.5 w-3.5 text-cyan-400" />
              {data.metrics.unread_notifications} Alerts
            </Link>
          )}
          {user && canRegisterEvidence(user.role) && (
            <Link
              to="/evidence/register"
              className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 px-3.5 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400"
            >
              <FilePlus2 className="h-4 w-4" />
              Register Evidence
            </Link>
          )}
        </>
      }
    >
      <OnboardingBanner />
      <ErrorAlert message={error} />
      {loading && <LoadingState />}

      {data && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {kpis.map((kpi) => {
              const Icon = kpi.icon;
              return (
                <Card key={kpi.label} glow>
                  <div className="flex items-start justify-between">
                    <div>
                      <div className="text-xs font-medium uppercase tracking-wider text-slate-400">{kpi.label}</div>
                      <div className="mt-2 text-3xl font-bold text-white">{kpi.value}</div>
                      <div className="mt-1 text-xs text-slate-400">{kpi.sub}</div>
                    </div>
                    <div className="rounded-lg border border-cyan-500/20 bg-slate-950/70 p-2.5">
                      <Icon className={`h-5 w-5 ${kpi.color}`} />
                    </div>
                  </div>
                </Card>
              );
            })}
          </div>

          <Card className="flex flex-wrap items-center justify-between gap-4 text-xs">
            <div className="flex items-center gap-2.5">
              <HardDrive className="h-4 w-4 text-teal-400" />
              <span className="text-slate-300">
                Off-Chain Vault:{" "}
                <strong className="uppercase text-white">{data.storage.backend}</strong> ({data.storage.endpoint})
              </span>
              <Badge variant={data.storage.healthy ? "emerald" : "red"}>
                {data.storage.healthy ? "Storage Healthy" : "Storage Degraded"}
              </Badge>
            </div>
            <div className="flex items-center gap-2.5">
              <Blocks className="h-4 w-4 text-cyan-400" />
              <span className="text-slate-300">
                Channel <code className="font-mono text-cyan-300">{data.blockchain.channel}</code> •{" "}
                {data.metrics.total_blockchain_tx} TXs
              </span>
              <Link to="/settings" className="text-cyan-400 hover:underline">
                System Health →
              </Link>
            </div>
          </Card>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <div className="mb-4 flex items-center justify-between">
                <h2 className="text-sm font-semibold text-white flex items-center gap-2">
                  <Activity className="h-4 w-4 text-cyan-400" />
                  Granular Access Audit Breakdown
                </h2>
                <Link to="/audit" className="text-xs text-cyan-400 hover:underline flex items-center gap-1">
                  Full Log <ArrowRight className="h-3 w-3" />
                </Link>
              </div>
              <div className="space-y-3">
                {data.charts.audit_breakdown.map((row) => (
                  <div key={row.action} className="space-y-1">
                    <div className="flex justify-between text-xs">
                      <span className="font-mono text-slate-200">{row.action}</span>
                      <span className="font-mono text-cyan-300">{row.count}</span>
                    </div>
                    <div className="h-2 rounded-full bg-slate-900 overflow-hidden">
                      <div
                        className="h-full rounded-full bg-gradient-to-r from-cyan-500 to-teal-400 transition-all"
                        style={{ width: `${Math.round((row.count / maxAudit) * 100)}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </Card>

            <Card>
              <div className="mb-4 flex items-center justify-between">
                <h2 className="text-sm font-semibold text-white flex items-center gap-2">
                  <GitBranch className="h-4 w-4 text-teal-400" />
                  Registered Evidence by Type
                </h2>
                <Link to="/lineage" className="text-xs text-cyan-400 hover:underline flex items-center gap-1">
                  Lineage Graph <ArrowRight className="h-3 w-3" />
                </Link>
              </div>
              {data.charts.evidence_by_type.length === 0 ? (
                <EmptyState
                  title="No Evidence Registered Yet"
                  description="Register original evidence inside a forensic case to populate artifact distribution charts."
                />
              ) : (
                <div className="space-y-3">
                  {data.charts.evidence_by_type.map((row) => (
                    <div key={row.type} className="space-y-1">
                      <div className="flex justify-between text-xs">
                        <span className="capitalize text-slate-200">{row.type.replace("_", " ")}</span>
                        <span className="font-mono text-teal-300">{row.count}</span>
                      </div>
                      <div className="h-2 rounded-full bg-slate-900 overflow-hidden">
                        <div
                          className="h-full rounded-full bg-gradient-to-r from-teal-500 to-cyan-400 transition-all"
                          style={{ width: `${Math.round((row.count / maxType) * 100)}%` }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </div>

          <div className="grid gap-6 lg:grid-cols-3">
            <Card>
              <div className="mb-4 flex items-center justify-between">
                <h2 className="text-sm font-semibold text-white">Recent Access &amp; Audit Events</h2>
                <Link to="/blockchain" className="text-xs text-cyan-400 hover:underline flex items-center gap-1">
                  <Blocks className="h-3.5 w-3.5" /> Ledger
                </Link>
              </div>
              {data.recent_activity.length === 0 ? (
                <p className="text-xs text-slate-400 py-6 text-center">No audit events recorded yet.</p>
              ) : (
                <div className="divide-y divide-slate-800/80">
                  {data.recent_activity.map((ev) => (
                    <div key={ev.id} className="flex items-center justify-between gap-3 py-2.5 text-xs">
                      <div className="flex items-center gap-2 min-w-0">
                        <Badge variant={ev.action === "DERIVE" ? "teal" : ev.action === "TRANSFER" ? "amber" : "cyan"}>
                          {ev.action}
                        </Badge>
                        <Link to={`/evidence/${ev.evidence_id}`} className="font-mono text-cyan-300 hover:underline truncate">
                          {ev.evidence_code || ev.evidence_id.slice(0, 8)}
                        </Link>
                      </div>
                      <span className="shrink-0 text-slate-500">{formatDateTime(ev.created_at)}</span>
                    </div>
                  ))}
                </div>
              )}
            </Card>

            <Card>
              <div className="mb-4 flex items-center justify-between">
                <h2 className="text-sm font-semibold text-white">Recent Integrity Verifications</h2>
                <Link to="/verify" className="text-xs text-cyan-400 hover:underline">Run Check</Link>
              </div>
              {data.recent_verifications.length === 0 ? (
                <p className="text-xs text-slate-400 py-6 text-center">No integrity verifications performed yet.</p>
              ) : (
                <div className="divide-y divide-slate-800/80">
                  {data.recent_verifications.map((v) => (
                    <div key={v.id} className="flex items-center justify-between gap-3 py-2.5 text-xs">
                      <div className="flex items-center gap-2 min-w-0">
                        <Badge variant={v.result === "VERIFIED_MATCH" ? "emerald" : "red"}>
                          {v.result === "VERIFIED_MATCH" ? "VERIFIED" : "MISMATCH"}
                        </Badge>
                        <Link to={`/evidence/${v.evidence_id}`} className="font-mono text-cyan-300 hover:underline">
                          {v.evidence_code || v.evidence_id.slice(0, 8)}
                        </Link>
                      </div>
                      <span className="font-mono text-slate-400">{v.computed_sha256.slice(0, 10)}…</span>
                    </div>
                  ))}
                </div>
              )}
            </Card>

            <Card>
              <div className="mb-4 flex items-center justify-between">
                <h2 className="text-sm font-semibold text-white flex items-center gap-1.5">
                  <ShieldAlert className="h-4 w-4 text-amber-400" /> Security Alerts
                </h2>
                <Link to="/audit" className="text-xs text-cyan-400 hover:underline">Audit Trail</Link>
              </div>
              {data.security_alerts.length === 0 ? (
                <p className="text-xs text-slate-400 py-6 text-center">No failed logins or denied access alerts.</p>
              ) : (
                <div className="divide-y divide-slate-800/80">
                  {data.security_alerts.map((s) => (
                    <div key={s.id} className="py-2 text-xs space-y-0.5">
                      <div className="flex items-center justify-between">
                        <Badge variant={s.outcome === "DENIED" ? "amber" : "red"}>{s.event_type}</Badge>
                        <span className="text-slate-500">{formatDateTime(s.created_at)}</span>
                      </div>
                      <div className="text-slate-300 truncate">{s.actor_email}</div>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </div>
        </>
      )}
    </AppShell>
  );
}
