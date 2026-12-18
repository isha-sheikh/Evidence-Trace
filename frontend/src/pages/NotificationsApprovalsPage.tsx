import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRightLeft, Bell, CheckCheck, CheckCircle2, ClipboardCheck, FolderKanban, PlusCircle, XCircle } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { Badge, Card, EmptyState, ErrorAlert, LoadingState, SuccessAlert } from "../components/ui/Primitives";
import { useAuth } from "../context/AuthContext";
import { api, ApiError, isRequestAborted, notifyNotificationsUpdated } from "../lib/api";
import { formatDateTime } from "../lib/format";
import { canCreateApprovalRequest, canReviewApprovals, isAdmin } from "../lib/roles";
import type { AppNotification, ApprovalRequest, CaseAssignment, CustodyEvent, EvidenceItem, ForensicCase } from "../types";

export function NotificationsApprovalsPage() {
  const { user } = useAuth();
  const [notifications, setNotifications] = useState<AppNotification[]>(() => api.peek<AppNotification[]>("/notifications") ?? []);
  const [approvals, setApprovals] = useState<ApprovalRequest[]>(() => api.peek<ApprovalRequest[]>("/approvals") ?? []);
  const [assignments, setAssignments] = useState<CaseAssignment[]>(() => api.peek<CaseAssignment[]>("/cases/assignments/pending") ?? []);
  const [pendingCustody, setPendingCustody] = useState<CustodyEvent[]>(() => {
    const cust = api.peek<CustodyEvent[]>("/custody?status=PENDING");
    return cust ? cust.filter((c) => c.receiver_id === user?.id || isAdmin(user?.role)) : [];
  });
  const [casesList, setCasesList] = useState<ForensicCase[]>(() => api.peek<ForensicCase[]>("/cases") ?? []);
  const [evidenceList, setEvidenceList] = useState<EvidenceItem[]>(() => api.peek<EvidenceItem[]>("/evidence") ?? []);

  const [reviewNotes, setReviewNotes] = useState<Record<string, string>>({});
  const [assignmentNotes, setAssignmentNotes] = useState<Record<string, string>>({});
  const [custodyNotes, setCustodyNotes] = useState<Record<string, string>>({});

  // Request Approval Form
  const [showRequestForm, setShowRequestForm] = useState(false);
  const [reqType, setReqType] = useState<ApprovalRequest["request_type"]>("CASE_CLOSURE");
  const [reqEntityType, setReqEntityType] = useState<"case" | "evidence">("case");
  const [reqEntityId, setReqEntityId] = useState("");
  const [reqReason, setReqReason] = useState("");
  const [submittingReq, setSubmittingReq] = useState(false);

  const [loading, setLoading] = useState<boolean>(() => !api.peek<AppNotification[]>("/notifications"));
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadAll = useCallback(async (force = false, signal?: AbortSignal) => {
    if (force || !api.peek<AppNotification[]>("/notifications")) {
      setLoading(true);
    }
    setError(null);
    try {
      const [notifs, apps, assigns, cust, cases, evs] = await Promise.all([
        api.get<AppNotification[]>("/notifications", { force, signal }),
        api.get<ApprovalRequest[]>("/approvals", { force, signal }),
        api.get<CaseAssignment[]>("/cases/assignments/pending", { force, signal }),
        api.get<CustodyEvent[]>("/custody?status=PENDING", { force, signal }),
        api.get<ForensicCase[]>("/cases", { force, signal }).catch(() => []),
        api.get<EvidenceItem[]>("/evidence", { force, signal }).catch(() => []),
      ]);
      setNotifications(notifs);
      setApprovals(apps);
      setAssignments(assigns);
      setPendingCustody(
        cust.filter((c) => c.receiver_id === user?.id || isAdmin(user?.role))
      );
      setCasesList(cases);
      setEvidenceList(evs);
      notifyNotificationsUpdated();
    } catch (err) {
      if (isRequestAborted(err)) return;
      setError(err instanceof ApiError ? err.detail : "Failed to load notifications and workflows.");
    } finally {
      if (!signal?.aborted) {
        setLoading(false);
      }
    }
  }, [user?.id, user?.role]);

  useEffect(() => {
    const controller = new AbortController();
    void loadAll(false, controller.signal);
    return () => controller.abort();
  }, [loadAll]);

  const markRead = async (id: string) => {
    try {
      await api.post(`/notifications/${id}/read`);
      setNotifications((prev) => prev.map((n) => (n.id === id ? { ...n, is_read: true } : n)));
      notifyNotificationsUpdated();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to mark notification read.");
    }
  };

  const markAllRead = async () => {
    try {
      await api.post("/notifications/read-all");
      setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })));
      notifyNotificationsUpdated();
      setSuccess("All notifications marked as read.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to update notifications.");
    }
  };

  const handleSubmitApprovalRequest = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    if (!reqEntityId || reqReason.trim().length < 5) {
      setError("Select a target case/evidence item and provide a justification (at least 5 characters).");
      return;
    }
    setSubmittingReq(true);
    try {
      await api.post("/approvals", {
        request_type: reqType,
        entity_type: reqEntityType,
        entity_id: reqEntityId,
        reason: reqReason.trim(),
      });
      setSuccess(`Approval request (${reqType}) submitted to authorized reviewers.`);
      setReqReason("");
      setShowRequestForm(false);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to submit approval request.");
    } finally {
      setSubmittingReq(false);
    }
  };

  const decideApproval = async (id: string, decision: "ACCEPTED" | "REJECTED") => {
    setError(null);
    setSuccess(null);
    const note = (reviewNotes[id] || "").trim();
    if (decision === "REJECTED" && note.length < 3) {
      setError("Provide a rejection reason note (at least 3 characters) when rejecting an approval request.");
      return;
    }
    try {
      await api.post(`/approvals/${id}/decision`, {
        decision,
        review_note: note,
      });
      setSuccess(`Approval request ${decision.toLowerCase()}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Approval decision failed.");
    }
  };

  const decideAssignment = async (caseId: string, decision: "ACCEPTED" | "REJECTED") => {
    setError(null);
    setSuccess(null);
    const note = (assignmentNotes[caseId] || "").trim();
    if (decision === "REJECTED" && note.length < 3) {
      setError("Provide a reason note (at least 3 characters) when declining a case assignment.");
      return;
    }
    try {
      await api.post(`/cases/${caseId}/members/respond`, { decision, note });
      setSuccess(`Case assignment ${decision.toLowerCase()}. Assigner has been notified.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to submit case assignment decision.");
    }
  };

  const decideCustody = async (eventId: string, decision: "ACKNOWLEDGED" | "REJECTED") => {
    setError(null);
    setSuccess(null);
    const note = (custodyNotes[eventId] || "").trim();
    if (decision === "REJECTED" && note.length < 3) {
      setError("Provide a rejection reason note (at least 3 characters) when rejecting a custody transfer.");
      return;
    }
    try {
      await api.post(`/custody/${eventId}/acknowledge`, {
        decision,
        acknowledgement_note: note || "Received and verified in custody",
      });
      setSuccess(`Custody transfer ${decision.toLowerCase()}. Sender notified.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to acknowledge custody transfer.");
    }
  };

  const canReview = canReviewApprovals(user?.role);
  const canRequest = canCreateApprovalRequest(user?.role);
  const unreadCount = notifications.filter((n) => !n.is_read).length;

  return (
    <AppShell
      title="Notifications & Approval Workflows"
      subtitle="Persistent workflow alerts, case assignment acknowledgements, custody decisions, and governance approvals"
      actions={
        <div className="flex flex-wrap gap-2">
          {canRequest && (
            <button
              type="button"
              onClick={() => setShowRequestForm((s) => !s)}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-[#172C4B] px-3 py-2 text-xs font-semibold text-white hover:bg-[#243E60] dark:bg-white dark:text-[#14243D]"
            >
              <PlusCircle className="h-3.5 w-3.5 text-[#B99A63] dark:text-[#172C4B]" />
              {showRequestForm ? "Hide Request Form" : "Request Approval"}
            </button>
          )}
          {unreadCount > 0 && (
            <button
              type="button"
              onClick={() => void markAllRead()}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-[#9CB6D0] bg-[#EAF0F6] px-3 py-2 text-xs font-medium text-[#172C4B] hover:border-[#172C4B] dark:border-[#9CB6D0]/30 dark:bg-[#243E60] dark:text-white"
            >
              <CheckCheck className="h-3.5 w-3.5" /> Mark All Read ({unreadCount})
            </button>
          )}
        </div>
      }
    >
      <ErrorAlert message={error} onRetry={() => void loadAll(true)} />
      <SuccessAlert message={success} />

      {showRequestForm && canRequest && (
        <Card glow>
          <h2 className="text-sm font-semibold text-[#171717] dark:text-white mb-3 flex items-center gap-2">
            <ClipboardCheck className="h-4 w-4 text-[#171717] dark:text-[#B99A63]" />
            Submit Governance Approval Request
          </h2>
          <form onSubmit={handleSubmitApprovalRequest} className="grid gap-3 sm:grid-cols-3 text-xs">
            <select
              value={reqType}
              onChange={(e) => {
                const nextType = e.target.value as ApprovalRequest["request_type"];
                setReqType(nextType);
                setReqEntityType(nextType === "CASE_CLOSURE" ? "case" : "evidence");
                setReqEntityId("");
              }}
              className="et-input rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-[#171717]"
            >
              <option value="CASE_CLOSURE">Case Closure Approval</option>
              <option value="EVIDENCE_ARCHIVE">Evidence Archive Approval</option>
              <option value="LEGAL_HOLD_RELEASE">Legal Hold Release (Admin Only)</option>
              <option value="EVIDENCE_DISPOSITION">Evidence Disposition (Admin Only)</option>
            </select>
            <select
              required
              value={reqEntityId}
              onChange={(e) => setReqEntityId(e.target.value)}
              className="et-input rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-[#171717] sm:col-span-2"
            >
              <option value="">
                {reqEntityType === "case" ? "Select target case..." : "Select target evidence..."}
              </option>
              {reqEntityType === "case"
                ? casesList.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.case_number} — {c.title} ({c.status})
                    </option>
                  ))
                : evidenceList.map((ev) => (
                    <option key={ev.id} value={ev.id}>
                      {ev.evidence_code} — {ev.title} ({ev.disposition_status})
                    </option>
                  ))}
            </select>
            <input
              type="text"
              required
              minLength={5}
              value={reqReason}
              onChange={(e) => setReqReason(e.target.value)}
              placeholder="Formal justification / authorization reason..."
              className="et-input sm:col-span-2 rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] px-3 py-2 text-[#171717] placeholder-[#666666]"
            />
            <button
              type="submit"
              disabled={submittingReq}
              className="w-full sm:w-auto cursor-pointer rounded-lg bg-[#172C4B] px-4 py-2 font-semibold text-white hover:bg-[#243E60] disabled:opacity-50"
            >
              {submittingReq ? "Submitting..." : "Submit Approval Request"}
            </button>
          </form>
        </Card>
      )}

      {loading && notifications.length === 0 && approvals.length === 0 ? (
        <LoadingState />
      ) : (
        <div className="space-y-6">
          {(assignments.length > 0 || pendingCustody.length > 0) && (
            <div className="grid gap-6 lg:grid-cols-2">
              <Card className="space-y-3">
                <h2 className="text-sm font-semibold text-[#171717] dark:text-white flex items-center gap-2">
                  <FolderKanban className="h-4 w-4 text-[#171717] dark:text-[#9CB6D0]" />
                  Case Assignment Acknowledgements ({assignments.length})
                </h2>
                {assignments.length === 0 ? (
                  <p className="text-xs text-[#404040] dark:text-[#C6D0DB]">No case assignments assigned to you.</p>
                ) : (
                  <div className="space-y-2.5">
                    {assignments.map((a) => (
                      <div key={a.case_id} className="et-surface rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] p-3 text-xs space-y-2">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div>
                            <span className="font-mono font-semibold text-[#202020] dark:text-[#9CB6D0]">{a.case_number}</span>{" "}
                            <span className="font-semibold text-[#171717] dark:text-white">{a.case_title}</span>
                          </div>
                          <Badge
                            variant={
                              a.assignment_status === "ACCEPTED"
                                ? "emerald"
                                : a.assignment_status === "REJECTED"
                                  ? "red"
                                  : "amber"
                            }
                          >
                            {a.assignment_status}
                          </Badge>
                        </div>
                        <div className="text-[#404040] dark:text-[#C6D0DB]">
                          Role: <span className="font-medium text-[#171717] dark:text-white">{a.case_role}</span> • Assigned by{" "}
                          <span className="font-medium text-[#171717] dark:text-white">{a.assigned_by_name || "Lead Investigator"}</span> •{" "}
                          {formatDateTime(a.assigned_at)}
                        </div>
                        {a.assignment_status === "PENDING" ? (
                          <div className="flex flex-wrap items-center gap-2 pt-1">
                            <input
                              type="text"
                              value={assignmentNotes[a.case_id] || ""}
                              onChange={(e) =>
                                setAssignmentNotes((prev) => ({ ...prev, [a.case_id]: e.target.value }))
                              }
                              placeholder="Note / rejection reason"
                              className="et-input w-full sm:flex-1 min-w-0 sm:min-w-[140px] rounded border border-[#C6D0DB] bg-white px-2.5 py-1.5 sm:py-1 text-xs text-[#171717] placeholder-[#666666]"
                            />
                            <button
                              type="button"
                              onClick={() => void decideAssignment(a.case_id, "ACCEPTED")}
                              className="inline-flex cursor-pointer items-center gap-1 rounded bg-emerald-50 border border-emerald-300 px-2.5 py-1 text-emerald-900 hover:bg-emerald-100 dark:bg-emerald-950/40 dark:border-emerald-500/40 dark:text-emerald-200"
                            >
                              <CheckCircle2 className="h-3.5 w-3.5" /> Accept
                            </button>
                            <button
                              type="button"
                              onClick={() => void decideAssignment(a.case_id, "REJECTED")}
                              className="inline-flex cursor-pointer items-center gap-1 rounded bg-rose-50 border border-rose-300 px-2.5 py-1 text-rose-900 hover:bg-rose-100 dark:bg-rose-950/40 dark:border-rose-500/40 dark:text-rose-200"
                            >
                              <XCircle className="h-3.5 w-3.5" /> Reject
                            </button>
                          </div>
                        ) : (
                          a.response_note && <div className="text-[#404040] dark:text-[#C6D0DB]">Note: {a.response_note}</div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </Card>

              <Card className="space-y-3">
                <h2 className="text-sm font-semibold text-[#171717] dark:text-white flex items-center gap-2">
                  <ArrowRightLeft className="h-4 w-4 text-[#7A5E2E] dark:text-[#B99A63]" />
                  Pending Custody Transfer Acknowledgements ({pendingCustody.length})
                </h2>
                {pendingCustody.length === 0 ? (
                  <p className="text-xs text-[#404040] dark:text-[#C6D0DB]">No incoming custody transfers awaiting your acknowledgement.</p>
                ) : (
                  <div className="space-y-2.5">
                    {pendingCustody.map((c) => (
                      <div key={c.id} className="et-surface rounded-lg border border-[#B99A63]/55 bg-[#F6F8FB] p-3 text-xs space-y-2">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div>
                            <span className="font-mono font-semibold text-[#202020] dark:text-[#9CB6D0]">{c.evidence_code || c.evidence_id}</span>{" "}
                            <span className="font-semibold text-[#171717] dark:text-white">{c.evidence_title}</span>
                          </div>
                          <Badge variant="amber">{c.status}</Badge>
                        </div>
                        <div className="text-[#404040] dark:text-[#C6D0DB]">
                          From: <span className="font-medium text-[#171717] dark:text-white">{c.sender_name || c.sender_id}</span> → Location:{" "}
                          <span className="font-medium text-[#404040] dark:text-[#CBD5E1]">{c.location}</span>
                        </div>
                        <div className="text-[#333333] dark:text-[#C6D0DB]">Purpose: {c.purpose}</div>
                        <div className="flex flex-wrap items-center gap-2 pt-1">
                          <input
                            type="text"
                            value={custodyNotes[c.id] || ""}
                            onChange={(e) => setCustodyNotes((prev) => ({ ...prev, [c.id]: e.target.value }))}
                            placeholder="Verification note / rejection reason"
                            className="et-input w-full sm:flex-1 min-w-0 sm:min-w-[140px] rounded border border-[#C6D0DB] bg-white px-2.5 py-1.5 sm:py-1 text-xs text-[#171717] placeholder-[#666666]"
                          />
                          <button
                            type="button"
                            onClick={() => void decideCustody(c.id, "ACKNOWLEDGED")}
                            className="inline-flex cursor-pointer items-center gap-1 rounded bg-emerald-50 border border-emerald-300 px-2.5 py-1 text-emerald-900 hover:bg-emerald-100 dark:bg-emerald-950/40 dark:border-emerald-500/40 dark:text-emerald-200"
                          >
                            <CheckCircle2 className="h-3.5 w-3.5" /> Accept
                          </button>
                          <button
                            type="button"
                            onClick={() => void decideCustody(c.id, "REJECTED")}
                            className="inline-flex cursor-pointer items-center gap-1 rounded bg-rose-50 border border-rose-300 px-2.5 py-1 text-rose-900 hover:bg-rose-100 dark:bg-rose-950/40 dark:border-rose-500/40 dark:text-rose-200"
                          >
                            <XCircle className="h-3.5 w-3.5" /> Reject
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </Card>
            </div>
          )}

          <div className="grid gap-6 lg:grid-cols-2">
            <Card className="space-y-4">
              <h2 className="text-sm font-semibold text-[#171717] dark:text-white flex items-center gap-2">
                <Bell className="h-4 w-4 text-[#171717] dark:text-[#B99A63]" />
                Notifications ({notifications.length}) — Read state is independent from Accept/Reject actions
              </h2>
              {notifications.length === 0 ? (
                <EmptyState
                  title="No Notifications"
                  description="Custody transfers, case assignments, security alerts, and approval updates appear here automatically."
                />
              ) : (
                <div className="space-y-2.5 max-h-[540px] overflow-y-auto">
                  {notifications.map((n) => (
                    <div
                      key={n.id}
                      className={`rounded-lg border p-3 text-xs space-y-1.5 ${
                        n.is_read
                          ? "et-surface border-[#C6D0DB] bg-[#F6F8FB]"
                          : "border-[#172C4B] bg-[#EAF0F6] dark:border-[#B99A63] dark:bg-[#243E60]/80"
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2 min-w-0">
                          <Badge variant={n.category === "SECURITY" ? "red" : n.is_read ? "slate" : "cyan"}>
                            {n.category}
                          </Badge>
                          <span className="font-semibold text-[#171717] dark:text-white break-words">{n.title}</span>
                        </div>
                        <span className="text-[#404040] dark:text-[#CBD5E1] whitespace-nowrap">{formatDateTime(n.created_at)}</span>
                      </div>
                      <p className="text-[#333333] dark:text-[#EAF0F6] break-words">{n.message}</p>
                      <div className="flex items-center justify-between pt-1">
                        {n.link_path ? (
                          <Link to={n.link_path} className="font-semibold text-[#171717] dark:text-[#9CB6D0] hover:underline">
                            Open Workspace →
                          </Link>
                        ) : (
                          <span />
                        )}
                        {!n.is_read && (
                          <button
                            type="button"
                            onClick={() => void markRead(n.id)}
                            className="cursor-pointer text-[11px] font-semibold text-[#171717] dark:text-[#B99A63] hover:underline"
                          >
                            Mark Read (Dismiss Only)
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </Card>

            <Card className="space-y-4">
              <h2 className="text-sm font-semibold text-[#171717] dark:text-white flex items-center gap-2">
                <ClipboardCheck className="h-4 w-4 text-[#171717] dark:text-[#9CB6D0]" />
                Approval Workflows &amp; Decision History ({approvals.length})
              </h2>
              {approvals.length === 0 ? (
                <EmptyState
                  title="No Approval Requests"
                  description="Requests for legal-hold release, archival, disposition, or case closure appear here."
                />
              ) : (
                <div className="space-y-3 max-h-[540px] overflow-y-auto">
                  {approvals.map((a) => {
                    const isSelf = a.requested_by_id === user?.id;
                    const canAct =
                      a.status === "PENDING" &&
                      canReview &&
                      !isSelf &&
                      (isAdmin(user?.role) ||
                        (a.request_type !== "LEGAL_HOLD_RELEASE" && a.request_type !== "EVIDENCE_DISPOSITION"));
                    return (
                      <div key={a.id} className="et-surface rounded-lg border border-[#C6D0DB] bg-[#F6F8FB] p-3 text-xs space-y-2">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <Badge variant="teal">{a.request_type}</Badge>
                            <span className="font-mono font-medium text-[#202020] dark:text-white">
                              {a.entity_label || `${a.entity_type}:${a.entity_id.slice(0, 8)}`}
                            </span>
                          </div>
                          <Badge
                            variant={
                              a.status === "ACCEPTED" || a.status === "APPROVED"
                                ? "emerald"
                                : a.status === "REJECTED"
                                  ? "red"
                                  : "amber"
                            }
                          >
                            {a.status === "APPROVED" ? "ACCEPTED" : a.status}
                          </Badge>
                        </div>
                        <div className="text-[#404040] dark:text-[#C6D0DB]">
                          Requested by <span className="font-medium text-[#171717] dark:text-white">{a.requested_by_name || a.requested_by_id}</span> •{" "}
                          {formatDateTime(a.created_at)}
                        </div>
                        <div className="text-[#333333] dark:text-[#C6D0DB]">Reason: {a.reason}</div>
                        {a.reviewed_at && (
                          <div className="et-surface-subtle text-[#171717] dark:text-[#EAF0F6] rounded border border-[#C6D0DB] bg-white px-2.5 py-1.5">
                            Decision by <span className="font-semibold">{a.reviewed_by_name || a.reviewed_by_id}</span> at{" "}
                            {formatDateTime(a.reviewed_at)}
                            {a.review_note ? ` — "${a.review_note}"` : ""}
                          </div>
                        )}
                        {a.status === "PENDING" && isSelf && canReview && (
                          <div className="text-[11px] text-[#5C4318] dark:text-[#B99A63]">
                            Segregation of duties: another authorized reviewer must decide your request.
                          </div>
                        )}
                        {canAct && (
                          <div className="flex flex-wrap items-center gap-2 pt-1">
                            <input
                              type="text"
                              value={reviewNotes[a.id] || ""}
                              onChange={(e) => setReviewNotes((prev) => ({ ...prev, [a.id]: e.target.value }))}
                              placeholder="Review note / rejection reason"
                              className="et-input w-full sm:flex-1 min-w-0 sm:min-w-[140px] rounded border border-[#C6D0DB] bg-white px-2.5 py-1.5 sm:py-1 text-xs text-[#171717] placeholder-[#666666]"
                            />
                            <button
                              type="button"
                              onClick={() => void decideApproval(a.id, "ACCEPTED")}
                              className="inline-flex cursor-pointer items-center gap-1 rounded bg-emerald-50 border border-emerald-300 px-2.5 py-1 text-xs text-emerald-900 hover:bg-emerald-100 dark:bg-emerald-950/40 dark:border-emerald-500/40 dark:text-emerald-200"
                            >
                              <CheckCircle2 className="h-3.5 w-3.5" /> Accept
                            </button>
                            <button
                              type="button"
                              onClick={() => void decideApproval(a.id, "REJECTED")}
                              className="inline-flex cursor-pointer items-center gap-1 rounded bg-rose-50 border border-rose-300 px-2.5 py-1 text-xs text-rose-900 hover:bg-rose-100 dark:bg-rose-950/40 dark:border-rose-500/40 dark:text-rose-200"
                            >
                              <XCircle className="h-3.5 w-3.5" /> Reject
                            </button>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </Card>
          </div>
        </div>
      )}
    </AppShell>
  );
}
