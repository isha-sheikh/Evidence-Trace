import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Bell, CheckCheck, CheckCircle2, ClipboardCheck, XCircle } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { Badge, Card, EmptyState, ErrorAlert, LoadingState, SuccessAlert } from "../components/ui/Primitives";
import { useAuth } from "../context/AuthContext";
import { api, ApiError } from "../lib/api";
import { formatDateTime } from "../lib/format";
import { canReviewApprovals, isAdmin } from "../lib/roles";
import type { AppNotification, ApprovalRequest } from "../types";

export function NotificationsApprovalsPage() {
  const { user } = useAuth();
  const [notifications, setNotifications] = useState<AppNotification[]>([]);
  const [approvals, setApprovals] = useState<ApprovalRequest[]>([]);
  const [reviewNotes, setReviewNotes] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [notifs, apps] = await Promise.all([
        api.get<AppNotification[]>("/notifications"),
        api.get<ApprovalRequest[]>("/approvals"),
      ]);
      setNotifications(notifs);
      setApprovals(apps);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load notifications and approvals.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const markRead = async (id: string) => {
    try {
      await api.post(`/notifications/${id}/read`);
      setNotifications((prev) => prev.map((n) => (n.id === id ? { ...n, is_read: true } : n)));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to mark notification read.");
    }
  };

  const markAllRead = async () => {
    try {
      await api.post("/notifications/read-all");
      setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })));
      setSuccess("All notifications marked as read.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to update notifications.");
    }
  };

  const decideApproval = async (id: string, decision: "APPROVED" | "REJECTED") => {
    setError(null);
    setSuccess(null);
    try {
      await api.post(`/approvals/${id}/decision`, {
        decision,
        review_note: (reviewNotes[id] || "").trim(),
      });
      setSuccess(`Approval request ${decision.toLowerCase()}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Approval decision failed.");
    }
  };

  const canReview = canReviewApprovals(user?.role);
  const unreadCount = notifications.filter((n) => !n.is_read).length;

  return (
    <AppShell
      title="Notifications & Approval Workflows"
      subtitle="Real-time forensic alerts, custody notices, legal-hold release approvals, and case closure sign-offs"
      actions={
        unreadCount > 0 && (
          <button
            type="button"
            onClick={() => void markAllRead()}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-3 py-2 text-xs font-medium text-cyan-200 hover:bg-cyan-500/25"
          >
            <CheckCheck className="h-3.5 w-3.5" /> Mark All Read ({unreadCount})
          </button>
        )
      }
    >
      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      {loading ? (
        <LoadingState />
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card className="space-y-4">
            <h2 className="text-sm font-semibold text-white flex items-center gap-2">
              <Bell className="h-4 w-4 text-cyan-400" />
              Notifications ({notifications.length})
            </h2>
            {notifications.length === 0 ? (
              <EmptyState
                title="No Notifications"
                description="Custody transfers, case assignments, and approval updates will appear here automatically."
              />
            ) : (
              <div className="space-y-2.5">
                {notifications.map((n) => (
                  <div
                    key={n.id}
                    className={`rounded-lg border p-3 text-xs space-y-1.5 ${
                      n.is_read ? "border-slate-800 bg-slate-950/50" : "border-cyan-500/35 bg-cyan-950/20"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <Badge variant={n.is_read ? "slate" : "cyan"}>{n.category}</Badge>
                        <span className="font-semibold text-white">{n.title}</span>
                      </div>
                      <span className="text-slate-500 whitespace-nowrap">{formatDateTime(n.created_at)}</span>
                    </div>
                    <p className="text-slate-300">{n.message}</p>
                    <div className="flex items-center justify-between pt-1">
                      {n.link_path ? (
                        <Link to={n.link_path} className="text-cyan-400 hover:underline">
                          Open Workspace →
                        </Link>
                      ) : (
                        <span />
                      )}
                      {!n.is_read && (
                        <button
                          type="button"
                          onClick={() => void markRead(n.id)}
                          className="cursor-pointer text-[11px] text-teal-300 hover:underline"
                        >
                          Mark Read
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Card>

          <Card className="space-y-4">
            <h2 className="text-sm font-semibold text-white flex items-center gap-2">
              <ClipboardCheck className="h-4 w-4 text-teal-400" />
              Approval Workflows ({approvals.length})
            </h2>
            {approvals.length === 0 ? (
              <EmptyState
                title="No Approval Requests"
                description="Requests for legal-hold release, archival, disposition, or case closure appear here."
              />
            ) : (
              <div className="space-y-3">
                {approvals.map((a) => {
                  const canAct =
                    a.status === "PENDING" &&
                    canReview &&
                    (isAdmin(user?.role) ||
                      (a.request_type !== "LEGAL_HOLD_RELEASE" && a.request_type !== "EVIDENCE_DISPOSITION"));
                  return (
                    <div key={a.id} className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 text-xs space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <Badge variant="teal">{a.request_type}</Badge>
                          <span className="font-mono text-slate-300">
                            {a.entity_type}:{a.entity_id.slice(0, 8)}
                          </span>
                        </div>
                        <Badge variant={a.status === "APPROVED" ? "emerald" : a.status === "REJECTED" ? "red" : "amber"}>
                          {a.status}
                        </Badge>
                      </div>
                      <div className="text-slate-300">
                        Requested by <span className="text-white">{a.requested_by_name || a.requested_by_id}</span> •{" "}
                        {formatDateTime(a.created_at)}
                      </div>
                      <div className="text-slate-400">Reason: {a.reason}</div>
                      {a.reviewed_at && (
                        <div className="text-slate-400">
                          Reviewed by {a.reviewed_by_name || a.reviewed_by_id} at {formatDateTime(a.reviewed_at)}
                          {a.review_note ? ` — "${a.review_note}"` : ""}
                        </div>
                      )}
                      {canAct && (
                        <div className="flex flex-wrap items-center gap-2 pt-1">
                          <input
                            type="text"
                            value={reviewNotes[a.id] || ""}
                            onChange={(e) => setReviewNotes((prev) => ({ ...prev, [a.id]: e.target.value }))}
                            placeholder="Review note (optional)"
                            className="flex-1 min-w-[140px] rounded border border-slate-700 bg-slate-900 px-2.5 py-1 text-xs text-white"
                          />
                          <button
                            type="button"
                            onClick={() => void decideApproval(a.id, "APPROVED")}
                            className="inline-flex cursor-pointer items-center gap-1 rounded bg-emerald-500/20 border border-emerald-500/40 px-2.5 py-1 text-xs text-emerald-200 hover:bg-emerald-500/30"
                          >
                            <CheckCircle2 className="h-3.5 w-3.5" /> Approve
                          </button>
                          <button
                            type="button"
                            onClick={() => void decideApproval(a.id, "REJECTED")}
                            className="inline-flex cursor-pointer items-center gap-1 rounded bg-rose-500/20 border border-rose-500/40 px-2.5 py-1 text-xs text-rose-200 hover:bg-rose-500/30"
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
      )}
    </AppShell>
  );
}
