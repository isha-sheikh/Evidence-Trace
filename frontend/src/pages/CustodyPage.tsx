import React, { useCallback, useEffect, useState } from "react";
import { ArrowRightLeft, CheckCircle2, XCircle } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { Badge, Card, EmptyState, ErrorAlert, LoadingState, ModeBadge, SuccessAlert } from "../components/ui/Primitives";
import { useAuth } from "../context/AuthContext";
import { api, ApiError, isRequestAborted, notifyNotificationsUpdated } from "../lib/api";
import { formatDateTime } from "../lib/format";
import { canTransferCustody, isAdmin } from "../lib/roles";
import type { CustodyEvent, DirectoryUser, EvidenceItem } from "../types";

export function CustodyPage() {
  const { user } = useAuth();
  const [events, setEvents] = useState<CustodyEvent[]>(() => api.peek<CustodyEvent[]>("/custody") ?? []);
  const [evidenceList, setEvidenceList] = useState<EvidenceItem[]>(() => api.peek<EvidenceItem[]>("/evidence") ?? []);
  const [directory, setDirectory] = useState<DirectoryUser[]>(() => api.peek<DirectoryUser[]>("/users/directory") ?? []);
  const [loading, setLoading] = useState<boolean>(() => !api.peek<CustodyEvent[]>("/custody"));
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [evidenceId, setEvidenceId] = useState("");
  const [receiverId, setReceiverId] = useState("");
  const [location, setLocation] = useState("");
  const [purpose, setPurpose] = useState("");
  const [ackNotes, setAckNotes] = useState<Record<string, string>>({});
  const [submitting, setSubmitting] = useState(false);

  const loadAll = useCallback(async (force = false, signal?: AbortSignal) => {
    if (force || !api.peek<CustodyEvent[]>("/custody")) {
      setLoading(true);
    }
    setError(null);
    try {
      const [evEvents, evItems, dir] = await Promise.all([
        api.get<CustodyEvent[]>("/custody", { force, signal }),
        api.get<EvidenceItem[]>("/evidence", { force, signal }),
        api.get<DirectoryUser[]>("/users/directory", { ttlMs: 60_000, force, signal }),
      ]);
      setEvents(evEvents);
      setEvidenceList(evItems);
      setDirectory(dir);
    } catch (err) {
      if (isRequestAborted(err)) return;
      setError(err instanceof ApiError ? err.detail : "Failed to load custody history.");
    } finally {
      if (!signal?.aborted) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadAll(false, controller.signal);
    return () => controller.abort();
  }, [loadAll]);

  const handleTransfer = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    setSubmitting(true);
    try {
      await api.post("/custody/transfer", {
        evidence_id: evidenceId,
        receiver_id: receiverId,
        location: location.trim(),
        purpose: purpose.trim(),
      });
      setSuccess("Custody transfer initiated and recorded on ledger. Awaiting receiver acknowledgement.");
      setLocation("");
      setPurpose("");
      notifyNotificationsUpdated();
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Custody transfer failed.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleAcknowledge = async (eventId: string, decision: "ACKNOWLEDGED" | "REJECTED") => {
    setError(null);
    setSuccess(null);
    const note = (ackNotes[eventId] || "").trim();
    if (decision === "REJECTED" && note.length < 3) {
      setError("Please enter a rejection reason note (at least 3 characters) before rejecting.");
      return;
    }
    try {
      await api.post(`/custody/${eventId}/acknowledge`, {
        decision,
        acknowledgement_note:
          note || "Received and verified in custody",
      });
      setSuccess(`Transfer ${decision.toLowerCase()}.`);
      notifyNotificationsUpdated();
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Acknowledgement failed.");
    }
  };

  const canTransfer = canTransferCustody(user?.role);
  const myHeldEvidence = evidenceList.filter(
    (e) =>
      (isAdmin(user?.role) || e.current_custodian_id === user?.id) &&
      e.custody_status !== "PENDING_TRANSFER" &&
      e.disposition_status !== "ARCHIVED" &&
      e.disposition_status !== "DISPOSED"
  );
  const selectedEvidence = evidenceList.find((e) => e.id === evidenceId);
  const excludedCustodianId = selectedEvidence?.current_custodian_id || user?.id;

  return (
    <AppShell
      title="Chain of Custody"
      subtitle="Chronological tamper-evident transfer records with mandatory receiver acknowledgement"
    >
      <ErrorAlert message={error} onRetry={() => void loadAll(true)} />
      <SuccessAlert message={success} />

      {canTransfer && (
        <Card>
          <h2 className="text-sm font-semibold text-[#171717] dark:text-white mb-4 flex items-center gap-2">
            <ArrowRightLeft className="h-4 w-4 text-[#171717] dark:text-[#B99A63]" />
            Initiate Evidence Custody Transfer
          </h2>
          <form onSubmit={handleTransfer} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <select
              required
              value={evidenceId}
              onChange={(e) => setEvidenceId(e.target.value)}
              className="et-input rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs text-[#171717]"
            >
              <option value="">Select evidence in your custody...</option>
              {myHeldEvidence.map((ev) => (
                <option key={ev.id} value={ev.id}>
                  {ev.evidence_code} — {ev.title}
                </option>
              ))}
            </select>
            <select
              required
              value={receiverId}
              onChange={(e) => setReceiverId(e.target.value)}
              className="et-input rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs text-[#171717]"
            >
              <option value="">Select receiving analyst...</option>
              {directory
                .filter((d) => d.id !== excludedCustodianId)
                .map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.full_name} ({d.role})
                  </option>
                ))}
            </select>
            <input
              type="text"
              required
              value={location}
              onChange={(e) => setLocation(e.target.value)}
              placeholder="Lab / Vault Location"
              className="et-input rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs text-[#171717] placeholder-[#666666]"
            />
            <input
              type="text"
              required
              value={purpose}
              onChange={(e) => setPurpose(e.target.value)}
              placeholder="Transfer purpose"
              className="et-input rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-xs text-[#171717] placeholder-[#666666]"
            />
            <div className="sm:col-span-2 lg:col-span-4 flex justify-end">
              <button
                type="submit"
                disabled={submitting}
                className="w-full sm:w-auto cursor-pointer rounded-lg bg-[#172C4B] px-4 py-2 text-xs font-semibold text-white hover:bg-[#243E60] disabled:opacity-50 dark:bg-white dark:text-[#14243D]"
              >
                {submitting ? "Recording Transfer..." : "Initiate Custody Transfer"}
              </button>
            </div>
          </form>
        </Card>
      )}

      {loading && events.length === 0 ? (
        <LoadingState />
      ) : events.length === 0 ? (
        <EmptyState
          title="No Custody Transfers Recorded"
          description="Evidence transfers and receiver acknowledgements will appear here chronologically."
        />
      ) : (
        <div className="space-y-3">
          {events.map((ev) => {
            const canAck = ev.status === "PENDING" && (ev.receiver_id === user?.id || isAdmin(user?.role));
            return (
              <Card key={ev.id} className="space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs font-semibold text-[#202020] dark:text-[#9CB6D0]">{ev.evidence_code || ev.evidence_id}</span>
                    <span className="text-sm font-semibold text-[#171717] dark:text-white">{ev.evidence_title}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge variant={ev.status === "ACKNOWLEDGED" ? "emerald" : ev.status === "REJECTED" ? "red" : "amber"}>
                      {ev.status}
                    </Badge>
                    <ModeBadge mode={ev.blockchain_mode} />
                  </div>
                </div>
                <div className="grid gap-2 grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 text-xs text-[#404040] dark:text-[#C6D0DB]">
                  <div>Sender: <span className="font-medium text-[#171717] dark:text-white">{ev.sender_name || ev.sender_id}</span></div>
                  <div>Receiver: <span className="font-medium text-[#171717] dark:text-white">{ev.receiver_name || ev.receiver_id}</span></div>
                  <div className="break-words">Location: <span className="font-medium text-[#404040] dark:text-[#CBD5E1]">{ev.location}</span></div>
                  <div className="text-[#404040] dark:text-[#CBD5E1]">Timestamp: {formatDateTime(ev.created_at)}</div>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-[#404040] dark:text-[#9CB6D0] border-t border-[#EAF0F6] dark:border-[#9CB6D0]/20 pt-2">
                  <div className="space-y-0.5 min-w-0 flex-1">
                    <div className="break-words">Purpose: <span className="text-[#333333] dark:text-white">{ev.purpose}</span></div>
                    {ev.blockchain_tx_id && (
                      <div className="font-mono text-[11px] text-[#202020] dark:text-[#B99A63] break-all">TX: {ev.blockchain_tx_id}</div>
                    )}
                    {ev.acknowledged_at && (
                      <div className="text-[11px] text-[#404040] dark:text-[#CBD5E1] break-words">
                        {ev.status === "ACKNOWLEDGED" ? "Acknowledged" : "Rejected"} at {formatDateTime(ev.acknowledged_at)}
                        {ev.acknowledgement_note ? ` — "${ev.acknowledgement_note}"` : ""}
                      </div>
                    )}
                  </div>
                  {canAck && (
                    <div className="flex w-full sm:w-auto flex-wrap items-center gap-2">
                      <input
                        type="text"
                        value={ackNotes[ev.id] || ""}
                        onChange={(e) => setAckNotes((prev) => ({ ...prev, [ev.id]: e.target.value }))}
                        placeholder="Receipt / vault note (optional)"
                        className="et-input w-full sm:w-auto flex-1 min-w-0 rounded-md border border-[#C6D0DB] bg-[#F6F8FB] px-2.5 py-1.5 sm:py-1 text-xs text-[#171717] placeholder-[#666666]"
                      />
                      <button
                        type="button"
                        onClick={() => void handleAcknowledge(ev.id, "ACKNOWLEDGED")}
                        className="inline-flex cursor-pointer items-center gap-1 rounded-md bg-emerald-50 border border-emerald-300 px-2.5 py-1 text-xs font-semibold text-emerald-800 hover:bg-emerald-100 dark:bg-emerald-950/40 dark:border-emerald-500/40 dark:text-emerald-200"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" /> Acknowledge Receipt
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleAcknowledge(ev.id, "REJECTED")}
                        className="inline-flex cursor-pointer items-center gap-1 rounded-md bg-rose-50 border border-rose-300 px-2.5 py-1 text-xs font-semibold text-rose-800 hover:bg-rose-100 dark:bg-rose-950/40 dark:border-rose-500/40 dark:text-rose-200"
                      >
                        <XCircle className="h-3.5 w-3.5" /> Reject
                      </button>
                    </div>
                  )}
                </div>
              </Card>
            );
          })}
        </div>
      )}
    </AppShell>
  );
}
