import { useCallback, useEffect, useState } from "react";
import { Blocks, CheckCircle2, ChevronDown, ChevronUp, ShieldAlert } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { Badge, Card, EmptyState, ErrorAlert, HashPill, LoadingState, ModeBadge } from "../components/ui/Primitives";
import { api, ApiError } from "../lib/api";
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
  const [status, setStatus] = useState<BlockchainStatus | null>(null);
  const [fabricHealth, setFabricHealth] = useState<FabricHealth | null>(null);
  const [txs, setTxs] = useState<BlockchainTransaction[]>([]);
  const [eventFilter, setEventFilter] = useState("");
  const [modeFilter, setModeFilter] = useState("");
  const [expandedTxId, setExpandedTxId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadLedger = useCallback(async (evType: string, mode: string) => {
    setLoading(true);
    setError(null);
    try {
      const qs = new URLSearchParams();
      if (evType) qs.set("event_type", evType);
      if (mode) qs.set("mode", mode);
      const q = qs.toString() ? `?${qs.toString()}` : "";
      const [st, list, fHealth] = await Promise.all([
        api.get<BlockchainStatus>("/blockchain/status"),
        api.get<BlockchainTransaction[]>(`/blockchain/transactions${q}`),
        api.get<FabricHealth>("/blockchain/fabric/health").catch(() => null),
      ]);
      setStatus(st);
      setTxs(list);
      setFabricHealth(fHealth);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load blockchain ledger.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadLedger(eventFilter, modeFilter);
  }, [eventFilter, modeFilter, loadLedger]);

  return (
    <AppShell
      title="Blockchain Transaction History"
      subtitle="Hyperledger Fabric chaincode audit ledger and cryptographic chain integrity verification"
      actions={status && <ModeBadge mode={status.configured_mode} />}
    >
      <ErrorAlert message={error} />

      {status && (
        <Card glow className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <Blocks className="h-5 w-5 text-cyan-400" />
              <span className="text-sm font-semibold text-white">
                Channel: <span className="font-mono text-cyan-300">{status.channel_name}</span> • Chaincode:{" "}
                <span className="font-mono text-teal-300">{status.chaincode_name}</span>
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
          <div className="grid gap-3 sm:grid-cols-4 text-xs text-slate-300">
            <div>Configured Mode: <span className="font-mono text-white uppercase">{status.configured_mode}</span></div>
            <div>MSP Identity: <span className="font-mono text-cyan-200">{status.msp_id}</span></div>
            <div>Live Fabric TXs: <span className="font-mono text-emerald-300">{status.fabric_transactions}</span></div>
            <div>Dev Simulation TXs: <span className="font-mono text-amber-300">{status.simulation_transactions}</span></div>
          </div>
          {fabricHealth && (
            <div className="text-xs text-slate-300 flex flex-wrap items-center gap-2">
              <span className="font-medium text-slate-400">Fabric Gateway Probe:</span>
              <Badge variant={fabricHealth.gateway_reachable ? "emerald" : "slate"}>
                {fabricHealth.gateway_reachable ? "Reachable" : "Not Connected"}
              </Badge>
              <span>{fabricHealth.detail || fabricHealth.error || "Ready"}</span>
            </div>
          )}
          {!status.is_live_fabric && (
            <p className="text-xs text-amber-200/90 bg-amber-950/30 border border-amber-500/25 rounded-lg px-3 py-2">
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
          className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white focus:border-cyan-400 focus:outline-none"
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
          className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white focus:border-cyan-400 focus:outline-none"
        >
          <option value="">All Ledger Modes</option>
          <option value="fabric">Hyperledger Fabric (Live)</option>
          <option value="simulation">Dev Simulation</option>
        </select>
      </div>

      {loading ? (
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
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant="cyan">Block #{tx.block_number}</Badge>
                    <span className="font-mono text-xs font-semibold text-white">{tx.tx_id}</span>
                    <Badge variant="teal">{tx.event_type}</Badge>
                  </div>
                  <div className="flex items-center gap-2">
                    <ModeBadge mode={tx.mode} />
                    <button
                      type="button"
                      onClick={() => setExpandedTxId(expanded ? null : tx.id)}
                      className="inline-flex cursor-pointer items-center gap-1 rounded border border-slate-700 px-2 py-1 text-[11px] text-slate-300 hover:border-cyan-400"
                    >
                      {expanded ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
                      {expanded ? "Hide Payload" : "Inspect"}
                    </button>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-4 text-xs text-slate-400">
                  <HashPill hash={tx.payload_hash} label="Payload:" />
                  <HashPill hash={tx.previous_tx_hash} label="Prev:" />
                  <div>Actor: <span className="text-slate-200">{tx.actor_name || tx.actor_id}</span></div>
                  <div>{formatDateTime(tx.created_at)}</div>
                </div>
                {expanded && (
                  <div className="mt-2 rounded-lg border border-slate-800 bg-slate-950/80 p-3 space-y-2 text-[11px]">
                    <div className="font-mono text-slate-400 break-all">
                      <span className="text-cyan-400">HMAC/Chain Signature:</span> {tx.signature}
                    </div>
                    <pre className="overflow-x-auto font-mono text-cyan-200/90">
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
