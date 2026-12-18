import { useCallback, useEffect, useState } from "react";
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
import { api, ApiError, isRequestAborted } from "../lib/api";
import { canRegisterEvidence } from "../lib/roles";
import { formatDateTime } from "../lib/format";
import type { DashboardSummary } from "../types";

export function DashboardPage() {
  const { user } = useAuth();
  const [data, setData] = useState<DashboardSummary | null>(() => api.peek<DashboardSummary>("/dashboard/summary") ?? null);
  const [loading, setLoading] = useState<boolean>(() => !api.peek<DashboardSummary>("/dashboard/summary"));
  const [error, setError] = useState<string | null>(null);

  const loadSummary = useCallback((force = false, signal?: AbortSignal) => {
    const cached = !force ? api.peek<DashboardSummary>("/dashboard/summary") : undefined;
    if (!cached) {
      setLoading(true);
    }
    setError(null);
    api
      .get<DashboardSummary>("/dashboard/summary", { force, signal })
      .then((fresh) => {
        setData(fresh);
      })
      .catch((err) => {
        if (isRequestAborted(err)) return;
        setError(err instanceof ApiError ? err.detail : "Failed to load dashboard summary.");
      })
      .finally(() => {
        if (!signal?.aborted) {
          setLoading(false);
        }
      });
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    loadSummary(false, controller.signal);
    return () => controller.abort();
  }, [loadSummary]);

  const kpis = data
    ? [
        {
          label: "Active Cases",
          value: data.metrics.active_cases,
          sub: `${data.metrics.closed_cases} closed / ${data.metrics.total_cases} total`,
          icon: FolderKanban,
          color: "text-[#171717] dark:text-[#9CB6D0]",
        },
        {
          label: "Total Evidence",
          value: data.metrics.total_evidence,
          sub: `${data.metrics.original_evidence} orig / ${data.metrics.derivative_evidence} deriv • ${data.metrics.legal_hold_count} hold`,
          icon: FilePlus2,
          color: "text-[#172C4B] dark:text-[#EAF0F6]",
        },
        {
          label: "Pending Transfers",
          value: data.metrics.pending_transfers,
          sub: `${data.metrics.lineage_links} lineage • ${data.metrics.pending_approvals} approvals`,
          icon: History,
          color: "text-[#7A5E2E] dark:text-[#B99A63]",
        },
        {
          label: "Integrity Checks",
          value: data.metrics.verified_match + data.metrics.verified_mismatch,
          sub: `${data.metrics.verified_match} match / ${data.metrics.verified_mismatch} mismatch`,
          icon: ShieldCheck,
          color: "text-emerald-700 dark:text-emerald-300",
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
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs font-medium text-[#171717] hover:border-[#243E60] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#EAF0F6]"
            >
              <Bell className="h-3.5 w-3.5 text-[#B99A63]" />
              {data.metrics.unread_notifications} Alerts
            </Link>
          )}
          {user && canRegisterEvidence(user.role) && (
            <Link
              to="/evidence/register"
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#172C4B] px-3.5 py-2 text-xs font-semibold text-white hover:bg-[#243E60] dark:bg-white dark:text-[#14243D]"
            >
              <FilePlus2 className="h-4 w-4 text-[#B99A63] dark:text-[#172C4B]" />
              Register Evidence
            </Link>
          )}
        </>
      }
    >
      <OnboardingBanner />
      <ErrorAlert message={error} onRetry={() => loadSummary(true)} />
      {loading && !data && <LoadingState />}

      {data && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {kpis.map((kpi) => {
              const Icon = kpi.icon;
              return (
                <Card key={kpi.label} glow>
                  <div className="flex items-start justify-between">
                    <div>
                      <div className="text-xs font-semibold uppercase tracking-wider text-[#333333] dark:text-[#C6D0DB]">{kpi.label}</div>
                      <div className="mt-2 text-3xl font-bold text-[#171717] dark:text-white">{kpi.value}</div>
                      <div className="mt-1 text-xs text-[#404040] dark:text-[#CBD5E1]">{kpi.sub}</div>
                    </div>
                    <div className="rounded-lg border border-[#C6D0DB] bg-[#EAF0F6] p-2.5 dark:border-[#9CB6D0]/25 dark:bg-[#14243D]">
                      <Icon className={`h-5 w-5 ${kpi.color}`} />
                    </div>
                  </div>
                </Card>
              );
            })}
          </div>

          <Card className="flex flex-wrap items-center justify-between gap-3 sm:gap-4 text-xs">
            <div className="flex flex-wrap items-center gap-2 min-w-0">
              <HardDrive className="h-4 w-4 shrink-0 text-[#171717] dark:text-[#9CB6D0]" />
              <span className="text-[#404040] dark:text-[#C6D0DB] break-all">
                Off-Chain Vault:{" "}
                <strong className="uppercase text-[#171717] dark:text-white">{data.storage.backend}</strong> ({data.storage.endpoint})
              </span>
              <Badge variant={data.storage.healthy ? "emerald" : "red"}>
                {data.storage.healthy ? "Storage Healthy" : "Storage Degraded"}
              </Badge>
            </div>
            <div className="flex flex-wrap items-center gap-2 min-w-0">
              <Blocks className="h-4 w-4 shrink-0 text-[#7A5E2E] dark:text-[#B99A63]" />
              <span className="text-[#404040] dark:text-[#C6D0DB] break-words">
                Channel <code className="font-mono font-semibold text-[#171717] dark:text-[#EAF0F6]">{data.blockchain.channel}</code> •{" "}
                {data.metrics.total_blockchain_tx} TXs
              </span>
              <Link to="/settings" className="font-semibold text-[#171717] dark:text-[#9CB6D0] hover:underline whitespace-nowrap">
                System Health →
              </Link>
            </div>
          </Card>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <div className="mb-4 flex items-center justify-between">
                <h2 className="text-sm font-semibold text-[#171717] dark:text-white flex items-center gap-2">
                  <Activity className="h-4 w-4 text-[#171717] dark:text-[#9CB6D0]" />
                  Granular Access Audit Breakdown
                </h2>
                <Link to="/audit" className="text-xs font-medium text-[#171717] dark:text-[#9CB6D0] hover:underline flex items-center gap-1">
                  Full Log <ArrowRight className="h-3 w-3" />
                </Link>
              </div>
              <div className="space-y-3">
                {data.charts.audit_breakdown.map((row) => (
                  <div key={row.action} className="space-y-1">
                    <div className="flex justify-between text-xs">
                      <span className="font-mono font-medium text-[#171717] dark:text-[#EAF0F6]">{row.action}</span>
                      <span className="font-mono font-semibold text-[#333333] dark:text-[#B99A63]">{row.count}</span>
                    </div>
                    <div className="h-2 rounded-full bg-[#EAF0F6] dark:bg-[#14243D] overflow-hidden">
                      <div
                        className="h-full rounded-full bg-gradient-to-r from-[#172C4B] to-[#243E60] dark:from-[#9CB6D0] dark:to-[#B99A63] transition-all"
                        style={{ width: `${Math.round((row.count / maxAudit) * 100)}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </Card>

            <Card>
              <div className="mb-4 flex items-center justify-between">
                <h2 className="text-sm font-semibold text-[#171717] dark:text-white flex items-center gap-2">
                  <GitBranch className="h-4 w-4 text-[#7A5E2E] dark:text-[#B99A63]" />
                  Registered Evidence by Type
                </h2>
                <Link to="/lineage" className="text-xs font-medium text-[#171717] dark:text-[#9CB6D0] hover:underline flex items-center gap-1">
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
                        <span className="capitalize font-medium text-[#171717] dark:text-[#EAF0F6]">{row.type.replace("_", " ")}</span>
                        <span className="font-mono font-semibold text-[#333333] dark:text-[#9CB6D0]">{row.count}</span>
                      </div>
                      <div className="h-2 rounded-full bg-[#EAF0F6] dark:bg-[#14243D] overflow-hidden">
                        <div
                          className="h-full rounded-full bg-gradient-to-r from-[#243E60] to-[#9CB6D0] transition-all"
                          style={{ width: `${Math.round((row.count / maxType) * 100)}%` }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          </div>

          <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-3">
            <Card>
              <div className="mb-4 flex items-center justify-between">
                <h2 className="text-sm font-semibold text-[#171717] dark:text-white">Recent Access &amp; Audit Events</h2>
                <Link to="/blockchain" className="text-xs font-medium text-[#171717] dark:text-[#9CB6D0] hover:underline flex items-center gap-1">
                  <Blocks className="h-3.5 w-3.5" /> Ledger
                </Link>
              </div>
              {data.recent_activity.length === 0 ? (
                <p className="text-xs text-[#404040] dark:text-[#C6D0DB] py-6 text-center">No audit events recorded yet.</p>
              ) : (
                <div className="divide-y divide-[#EAF0F6] dark:divide-[#9CB6D0]/15">
                  {data.recent_activity.map((ev) => (
                    <div key={ev.id} className="flex items-center justify-between gap-3 py-2.5 text-xs">
                      <div className="flex items-center gap-2 min-w-0">
                        <Badge variant={ev.action === "DERIVE" ? "teal" : ev.action === "TRANSFER" ? "amber" : "cyan"}>
                          {ev.action}
                        </Badge>
                        <Link to={`/evidence/${ev.evidence_id}`} className="font-mono font-semibold text-[#202020] dark:text-[#EAF0F6] hover:underline truncate">
                          {ev.evidence_code || ev.evidence_id.slice(0, 8)}
                        </Link>
                      </div>
                      <span className="shrink-0 text-[#404040] dark:text-[#CBD5E1]">{formatDateTime(ev.created_at)}</span>
                    </div>
                  ))}
                </div>
              )}
            </Card>

            <Card>
              <div className="mb-4 flex items-center justify-between">
                <h2 className="text-sm font-semibold text-[#171717] dark:text-white">Recent Integrity Verifications</h2>
                <Link to="/verify" className="text-xs font-medium text-[#171717] dark:text-[#9CB6D0] hover:underline">Run Check</Link>
              </div>
              {data.recent_verifications.length === 0 ? (
                <p className="text-xs text-[#404040] dark:text-[#C6D0DB] py-6 text-center">No integrity verifications performed yet.</p>
              ) : (
                <div className="divide-y divide-[#EAF0F6] dark:divide-[#9CB6D0]/15">
                  {data.recent_verifications.map((v) => (
                    <div key={v.id} className="flex items-center justify-between gap-3 py-2.5 text-xs">
                      <div className="flex items-center gap-2 min-w-0">
                        <Badge variant={v.result === "VERIFIED_MATCH" ? "emerald" : "red"}>
                          {v.result === "VERIFIED_MATCH" ? "VERIFIED" : "MISMATCH"}
                        </Badge>
                        <Link to={`/evidence/${v.evidence_id}`} className="font-mono font-semibold text-[#202020] dark:text-[#EAF0F6] hover:underline">
                          {v.evidence_code || v.evidence_id.slice(0, 8)}
                        </Link>
                      </div>
                      <span className="font-mono text-[#171717] dark:text-[#C6D0DB]">{v.computed_sha256.slice(0, 10)}…</span>
                    </div>
                  ))}
                </div>
              )}
            </Card>

            <Card>
              <div className="mb-4 flex items-center justify-between">
                <h2 className="text-sm font-semibold text-[#171717] dark:text-white flex items-center gap-1.5">
                  <ShieldAlert className="h-4 w-4 text-[#7A5E2E] dark:text-[#B99A63]" /> Security Alerts
                </h2>
                <Link to="/audit" className="text-xs font-medium text-[#171717] dark:text-[#9CB6D0] hover:underline">Audit Trail</Link>
              </div>
              {data.security_alerts.length === 0 ? (
                <p className="text-xs text-[#404040] dark:text-[#C6D0DB] py-6 text-center">No failed logins or denied access alerts.</p>
              ) : (
                <div className="divide-y divide-[#EAF0F6] dark:divide-[#9CB6D0]/15">
                  {data.security_alerts.map((s) => (
                    <div key={s.id} className="py-2 text-xs space-y-0.5">
                      <div className="flex flex-wrap items-center justify-between gap-1">
                        <Badge variant={s.outcome === "DENIED" ? "amber" : "red"}>{s.event_type}</Badge>
                        <span className="text-[#404040] dark:text-[#CBD5E1]">{formatDateTime(s.created_at)}</span>
                      </div>
                      <div className="text-[#262626] dark:text-[#EAF0F6] break-all">{s.actor_email}</div>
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
