import { useCallback, useEffect, useState } from "react";
import { Blocks, CheckCircle2, ChevronDown, ChevronUp, ShieldAlert } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { Badge, Card, EmptyState, ErrorAlert, HashPill, LoadingState, ModeBadge } from "../components/ui/Primitives";
import { api, ApiError, isRequestAborted } from "../lib/api";
import { formatDateTime } from "../lib/format";
import type { BlockchainStatus, BlockchainTransaction } from "../types";

const EVENT_TYPES = [
  "",
  "EVIDENCE_REGISTERED",
  "DERIVATIVE_LINKED",
  "CUSTODY_INITIATED",
  "CUSTODY_ACKNOWLEDGED",
  "CUSTODY_REJECTED",
  "ACCESS_AUDIT",
  "INTEGRITY_VERIFIED",
  "TAMPER_SIMULATION",
  "CASE_CLOSED",
  "EVIDENCE_HOLD_UPDATED",
  "EVIDENCE_DISPOSITION",
];

interface FabricHealth {
  configured_mode: string;
  gateway_reachable: boolean;
  detail?: string;
  error?: string;
}

export function BlockchainPage() {
  const [status, setStatus] = useState<BlockchainStatus | null>(() => api.peek<BlockchainStatus>("/blockchain/status") ?? null);
  const [fabricHealth, setFabricHealth] = useState<FabricHealth | null>(
    () => api.peek<FabricHealth>("/blockchain/fabric/health") ?? null
  );
  const [txs, setTxs] = useState<BlockchainTransaction[]>(
    () => api.peek<BlockchainTransaction[]>("/blockchain/transactions") ?? []
  );
  const [eventFilter, setEventFilter] = useState("");
  const [modeFilter, setModeFilter] = useState("");
  const [expandedTxId, setExpandedTxId] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(() => !api.peek<BlockchainTransaction[]>("/blockchain/transactions"));
  const [error, setError] = useState<string | null>(null);

  const loadLedger = useCallback(async (evType: string, mode: string, force = false, signal?: AbortSignal) => {
    const qs = new URLSearchParams();
    if (evType) qs.set("event_type", evType);
    if (mode) qs.set("mode", mode);
    const q = qs.toString() ? `?${qs.toString()}` : "";
    const txPath = `/blockchain/transactions${q}`;
    if (force || !api.peek<BlockchainTransaction[]>(txPath)) {
      setLoading(true);
    }
    setError(null);
    try {
      const [st, list, fHealth] = await Promise.all([
        api.get<BlockchainStatus>("/blockchain/status", { force, signal }),
        api.get<BlockchainTransaction[]>(txPath, { force, signal }),
        api.get<FabricHealth>("/blockchain/fabric/health", { ttlMs: 60_000, force, signal }).catch(() => null),
      ]);
      setStatus(st);
      setTxs(list);
      setFabricHealth(fHealth);
    } catch (err) {
      if (isRequestAborted(err)) return;
      setError(err instanceof ApiError ? err.detail : "Failed to load blockchain ledger.");
    } finally {
      if (!signal?.aborted) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadLedger(eventFilter, modeFilter, false, controller.signal);
    return () => controller.abort();
  }, [eventFilter, modeFilter, loadLedger]);

  return (
    <AppShell
      title="Blockchain Transaction History"
      subtitle="Hyperledger Fabric chaincode audit ledger and cryptographic chain integrity verification"
      actions={status && <ModeBadge mode={status.configured_mode} />}
    >
      <ErrorAlert message={error} onRetry={() => void loadLedger(eventFilter, modeFilter, true)} />

      {status && (
        <Card glow className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <Blocks className="h-5 w-5 text-[#171717] dark:text-[#9CB6D0]" />
              <span className="text-sm font-semibold text-[#171717] dark:text-white">
                Channel: <span className="font-mono text-[#202020] dark:text-[#9CB6D0]">{status.channel_name}</span> • Chaincode:{" "}
                <span className="font-mono text-[#202020] dark:text-[#B99A63]">{status.chaincode_name}</span>
              </span>
            </div>
            {status.chain_intact ? (
              <Badge variant="emerald">
                <CheckCircle2 className="h-3.5 w-3.5" /> Ledger Hash Chain Intact
              </Badge>
            ) : (
              <Badge variant="red">
                <ShieldAlert className="h-3.5 w-3.5" /> Tampering Detected in Blocks: {status.broken_blocks.join(", ")}
              </Badge>
            )}
          </div>
          <div className="grid gap-2.5 sm:gap-3 grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 text-xs text-[#404040] dark:text-[#C6D0DB]">
            <div>Configured Mode: <span className="font-mono font-semibold text-[#171717] dark:text-white uppercase">{status.configured_mode}</span></div>
            <div>MSP Identity: <span className="font-mono font-semibold text-[#202020] dark:text-[#EAF0F6]">{status.msp_id}</span></div>
            <div>Live Fabric TXs: <span className="font-mono font-semibold text-emerald-700 dark:text-emerald-300">{status.fabric_transactions}</span></div>
            <div>Dev Simulation TXs: <span className="font-mono font-semibold text-[#7A5E2E] dark:text-[#B99A63]">{status.simulation_transactions}</span></div>
          </div>
          {fabricHealth && (
            <div className="text-xs text-[#404040] dark:text-[#C6D0DB] flex flex-wrap items-center gap-2">
              <span className="font-medium text-[#333333] dark:text-white">Fabric Gateway Probe:</span>
              <Badge variant={fabricHealth.gateway_reachable ? "emerald" : "slate"}>
                {fabricHealth.gateway_reachable ? "Reachable" : "Not Connected"}
              </Badge>
              <span>{fabricHealth.detail || fabricHealth.error || "Ready"}</span>
            </div>
          )}
          {!status.is_live_fabric && (
            <p className="text-xs text-[#171717] bg-[#B99A63]/12 border border-[#B99A63]/45 rounded-lg px-3 py-2 dark:text-[#EAF0F6] dark:bg-[#B99A63]/15">
              Running in <strong>Development Simulation Mode</strong> (HMAC-SHA256 chained ledger). Set{" "}
              <code className="font-mono">FABRIC_MODE=fabric</code> and launch the Fabric Gateway bridge to anchor
              transactions directly onto Hyperledger Fabric peers.
            </p>
          )}
        </Card>
      )}

      <div className="flex flex-wrap items-center gap-3">
        <select
          value={eventFilter}
          onChange={(e) => setEventFilter(e.target.value)}
          className="et-input w-full sm:w-auto min-w-0 rounded-lg border border-[#C6D0DB] bg-white px-3 py-2 text-xs text-[#171717] focus:border-[#172C4B] focus:outline-none"
        >
          {EVENT_TYPES.map((t) => (
            <option key={t || "ALL"} value={t}>
              {t || "All Event Types"}
            </option>
          ))}
        </select>
        <select
          value={modeFilter}
          onChange={(e) => setModeFilter(e.target.value)}
          className="et-input w-full sm:w-auto min-w-0 rounded-lg border border-[#C6D0DB] bg-white px-3 py-2 text-xs text-[#171717] focus:border-[#172C4B] focus:outline-none"
        >
          <option value="">All Ledger Modes</option>
          <option value="fabric">Hyperledger Fabric (Live)</option>
          <option value="simulation">Dev Simulation</option>
        </select>
      </div>

      {loading && txs.length === 0 ? (
        <LoadingState />
      ) : txs.length === 0 ? (
        <EmptyState
          title="No Ledger Transactions Found"
          description="Evidence registrations, derivatives, custody transfers, audits, and verifications will appear here."
        />
      ) : (
        <div className="space-y-3">
          {txs.map((tx) => {
            const expanded = expandedTxId === tx.id;
            return (
              <Card key={tx.id} className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2 min-w-0">
                    <Badge variant="cyan">Block #{tx.block_number}</Badge>
                    <span className="font-mono text-xs font-semibold text-[#202020] dark:text-white break-all">{tx.tx_id}</span>
                    <Badge variant="teal">{tx.event_type}</Badge>
                  </div>
                  <div className="flex items-center gap-2">
                    <ModeBadge mode={tx.mode} />
                    <button
                      type="button"
                      onClick={() => setExpandedTxId(expanded ? null : tx.id)}
                      className="inline-flex cursor-pointer items-center gap-1 rounded border border-[#C6D0DB] bg-[#F6F8FB] px-2 py-1 text-[11px] font-medium text-[#171717] hover:border-[#172C4B] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#EAF0F6]"
                    >
                      {expanded ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
                      {expanded ? "Hide Payload" : "Inspect"}
                    </button>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-4 text-xs text-[#404040] dark:text-[#C6D0DB]">
                  <HashPill hash={tx.payload_hash} label="Payload:" />
                  <HashPill hash={tx.previous_tx_hash} label="Prev:" />
                  <div>Actor: <span className="font-medium text-[#171717] dark:text-white">{tx.actor_name || tx.actor_id}</span></div>
                  <div className="text-[#404040] dark:text-[#CBD5E1]">{formatDateTime(tx.created_at)}</div>
                </div>
                {expanded && (
                  <div className="et-surface mt-2 rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] p-3 space-y-2 text-[11px]">
                    <div className="font-mono text-[#333333] dark:text-[#9CB6D0] break-all">
                      <span className="font-semibold text-[#171717] dark:text-[#B99A63]">HMAC/Chain Signature:</span> {tx.signature}
                    </div>
                    <pre className="overflow-x-auto font-mono text-[#171717] dark:text-[#EAF0F6]">
                      {JSON.stringify(tx.payload_json, null, 2)}
                    </pre>
                  </div>
                )}
              </Card>
            );
          })}
        </div>
      )}
    </AppShell>
  );
}
