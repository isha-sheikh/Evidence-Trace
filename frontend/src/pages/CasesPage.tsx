import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Database, Edit3, FolderPlus, Trash2, UserMinus, UserPlus, Users } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { Badge, Card, EmptyState, ErrorAlert, LoadingState, SuccessAlert } from "../components/ui/Primitives";
import { useAuth } from "../context/AuthContext";
import { api, ApiError } from "../lib/api";
import { formatDateTime } from "../lib/format";
import type { DirectoryUser, ForensicCase } from "../types";

interface CaseMemberItem {
  user_id: string;
  full_name: string;
  email: string;
  role: string;
  case_role: string;
  assigned_at: string;
}

export function CasesPage() {
  const { user } = useAuth();
  const [cases, setCases] = useState<ForensicCase[]>([]);
  const [directory, setDirectory] = useState<DirectoryUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [form, setForm] = useState({
    case_number: `CASE-${new Date().getFullYear()}-${Math.floor(100 + Math.random() * 900)}`,
    title: "",
    description: "",
    priority: "MEDIUM",
  });
  const [creating, setCreating] = useState(false);

  const [assignCaseId, setAssignCaseId] = useState<string | null>(null);
  const [assignUserId, setAssignUserId] = useState("");
  const [assignRole, setAssignRole] = useState<"Investigator" | "Co-Investigator" | "Verifier">("Investigator");
  const [expandedMembersCaseId, setExpandedMembersCaseId] = useState<string | null>(null);
  const [membersByCase, setMembersByCase] = useState<Record<string, CaseMemberItem[]>>({});
  const [editingCaseId, setEditingCaseId] = useState<string | null>(null);
  const [editForm, setEditForm] = useState({ title: "", description: "", priority: "MEDIUM" });

  const loadData = async () => {
    setLoading(true);
    try {
      const [caseList, dirList] = await Promise.all([
        api.get<ForensicCase[]>("/cases"),
        api.get<DirectoryUser[]>("/users/directory"),
      ]);
      setCases(caseList);
      setDirectory(dirList);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load cases.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadData();
  }, []);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccess(null);
    setCreating(true);
    try {
      const created = await api.post<ForensicCase>("/cases", form);
      setCases((prev) => [created, ...prev]);
      setSuccess(`Case ${created.case_number} created.`);
      setForm({
        case_number: `CASE-${new Date().getFullYear()}-${Math.floor(100 + Math.random() * 900)}`,
        title: "",
        description: "",
        priority: "MEDIUM",
      });
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not create case.");
    } finally {
      setCreating(false);
    }
  };

  const handleStatusChange = async (caseId: string, status: string) => {
    setError(null);
    try {
      const updated = await api.patch<ForensicCase>(`/cases/${caseId}`, { status });
      setCases((prev) => prev.map((c) => (c.id === caseId ? updated : c)));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to update case status.");
    }
  };

  const handleDelete = async (caseId: string) => {
    setError(null);
    try {
      await api.del(`/cases/${caseId}`);
      setCases((prev) => prev.filter((c) => c.id !== caseId));
      setSuccess("Empty case deleted.");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to delete case.");
    }
  };

  const loadMembers = async (caseId: string) => {
    try {
      const members = await api.get<CaseMemberItem[]>(`/cases/${caseId}/members`);
      setMembersByCase((prev) => ({ ...prev, [caseId]: members }));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load case members.");
    }
  };

  const toggleMembers = (caseId: string) => {
    if (expandedMembersCaseId === caseId) {
      setExpandedMembersCaseId(null);
      return;
    }
    setExpandedMembersCaseId(caseId);
    void loadMembers(caseId);
  };

  const handleAssignMember = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!assignCaseId || !assignUserId) return;
    setError(null);
    try {
      await api.post(`/cases/${assignCaseId}/members`, { user_id: assignUserId, case_role: assignRole });
      setSuccess("Member assigned to case.");
      if (expandedMembersCaseId === assignCaseId) {
        await loadMembers(assignCaseId);
      }
      setAssignCaseId(null);
      setAssignUserId("");
      setAssignRole("Investigator");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to assign member.");
    }
  };

  const handleRemoveMember = async (caseId: string, userId: string) => {
    setError(null);
    try {
      await api.del(`/cases/${caseId}/members/${userId}`);
      setSuccess("Member removed from case.");
      await loadMembers(caseId);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to remove member.");
    }
  };

  const startEdit = (c: ForensicCase) => {
    setEditingCaseId(c.id);
    setEditForm({ title: c.title, description: c.description || "", priority: c.priority });
  };

  const handleSaveEdit = async (e: React.FormEvent, caseId: string) => {
    e.preventDefault();
    setError(null);
    try {
      const updated = await api.patch<ForensicCase>(`/cases/${caseId}`, {
        title: editForm.title.trim(),
        description: editForm.description.trim(),
        priority: editForm.priority,
      });
      setCases((prev) => prev.map((c) => (c.id === caseId ? updated : c)));
      setEditingCaseId(null);
      setSuccess(`Updated case ${updated.case_number}.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to update case.");
    }
  };

  const canWrite = user?.role === "Administrator" || user?.role === "Investigator";

  return (
    <AppShell title="Cases Management" subtitle="Organize forensic investigations, assigned investigators, and registered evidence">
      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      {canWrite && (
        <Card>
          <h2 className="text-sm font-semibold text-white mb-4 flex items-center gap-2">
            <FolderPlus className="h-4 w-4 text-cyan-400" />
            Create New Forensic Case
          </h2>
          <form onSubmit={handleCreate} className="grid gap-3 sm:grid-cols-4">
            <input
              type="text"
              required
              pattern="^[A-Za-z0-9_-]+$"
              value={form.case_number}
              onChange={(e) => setForm({ ...form, case_number: e.target.value })}
              placeholder="CASE-2026-001"
              className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 font-mono text-xs text-white focus:border-cyan-400 focus:outline-none"
            />
            <input
              type="text"
              required
              minLength={3}
              value={form.title}
              onChange={(e) => setForm({ ...form, title: e.target.value })}
              placeholder="Investigation title"
              className="sm:col-span-2 rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-sm text-white focus:border-cyan-400 focus:outline-none"
            />
            <select
              value={form.priority}
              onChange={(e) => setForm({ ...form, priority: e.target.value })}
              className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-sm text-white focus:border-cyan-400 focus:outline-none"
            >
              <option value="LOW">LOW Priority</option>
              <option value="MEDIUM">MEDIUM Priority</option>
              <option value="HIGH">HIGH Priority</option>
              <option value="CRITICAL">CRITICAL Priority</option>
            </select>
            <input
              type="text"
              value={form.description}
              onChange={(e) => setForm({ ...form, description: e.target.value })}
              placeholder="Case scope / incident summary (optional)"
              className="sm:col-span-3 rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-sm text-white focus:border-cyan-400 focus:outline-none"
            />
            <button
              type="submit"
              disabled={creating}
              className="cursor-pointer rounded-lg bg-cyan-500 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
            >
              {creating ? "Creating..." : "Create Case"}
            </button>
          </form>
        </Card>
      )}

      {assignCaseId && (
        <Card glow>
          <form onSubmit={handleAssignMember} className="flex flex-wrap items-center gap-3">
            <span className="text-xs font-medium text-cyan-300">Assign Investigator to Case:</span>
            <select
              required
              value={assignUserId}
              onChange={(e) => setAssignUserId(e.target.value)}
              className="flex-1 min-w-[200px] rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
            >
              <option value="">Select verified user...</option>
              {directory.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.full_name} ({d.role} • {d.email})
                </option>
              ))}
            </select>
            <select
              value={assignRole}
              onChange={(e) => setAssignRole(e.target.value as "Investigator" | "Co-Investigator" | "Verifier")}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
            >
              <option value="Investigator">Investigator</option>
              <option value="Co-Investigator">Co-Investigator</option>
              <option value="Verifier">Verifier</option>
            </select>
            <button type="submit" className="cursor-pointer rounded-lg bg-cyan-500 px-3 py-2 text-xs font-semibold text-slate-950">
              Assign
            </button>
            <button
              type="button"
              onClick={() => setAssignCaseId(null)}
              className="cursor-pointer rounded-lg border border-slate-700 px-3 py-2 text-xs text-slate-300"
            >
              Cancel
            </button>
          </form>
        </Card>
      )}

      {loading ? (
        <LoadingState />
      ) : cases.length === 0 ? (
        <EmptyState
          title="No Cases Found"
          description="Create a forensic case above or ask a case owner to assign you to an investigation."
        />
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {cases.map((c) => (
            <Card key={c.id} className="space-y-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="font-mono text-xs text-cyan-400">{c.case_number}</div>
                  <h3 className="text-base font-semibold text-white">{c.title}</h3>
                </div>
                <div className="flex items-center gap-2">
                  <Badge variant={c.priority === "CRITICAL" ? "red" : c.priority === "HIGH" ? "amber" : "cyan"}>
                    {c.priority}
                  </Badge>
                  <Badge variant={c.status === "CLOSED" ? "slate" : "teal"}>{c.status}</Badge>
                </div>
              </div>
              {c.description && <p className="text-xs text-slate-400">{c.description}</p>}
              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-800 pt-3 text-xs text-slate-400">
                <div>
                  Owner: <span className="text-slate-200">{c.owner_name || "Investigator"}</span> •{" "}
                  <span className="text-cyan-300">{c.evidence_count} evidence item(s)</span>
                </div>
                <div>{formatDateTime(c.created_at)}</div>
              </div>
              <div className="flex flex-wrap items-center gap-2 pt-1">
                <Link
                  to={`/evidence?caseId=${c.id}`}
                  className="inline-flex items-center gap-1 rounded-md border border-teal-500/30 bg-teal-500/10 px-2.5 py-1 text-xs font-medium text-teal-200 hover:bg-teal-500/20"
                >
                  <Database className="h-3 w-3" /> Case Evidence
                </Link>
                <button
                  type="button"
                  onClick={() => toggleMembers(c.id)}
                  className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-slate-700 px-2.5 py-1 text-xs text-slate-300 hover:border-cyan-400"
                >
                  <Users className="h-3 w-3" /> {expandedMembersCaseId === c.id ? "Hide Members" : "Members"}
                </button>
                {canWrite && (
                  <>
                    <Link
                      to={`/evidence/register?caseId=${c.id}`}
                      className="rounded-md border border-cyan-500/30 bg-cyan-500/10 px-2.5 py-1 text-xs font-medium text-cyan-200 hover:bg-cyan-500/20"
                    >
                      + Register Evidence
                    </Link>
                    <select
                      value={c.status}
                      onChange={(e) => void handleStatusChange(c.id, e.target.value)}
                      className="rounded-md border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-200"
                    >
                      <option value="OPEN">OPEN</option>
                      <option value="IN_PROGRESS">IN_PROGRESS</option>
                      <option value="UNDER_REVIEW">UNDER_REVIEW</option>
                      <option value="CLOSED">CLOSED</option>
                    </select>
                    <button
                      type="button"
                      onClick={() => startEdit(c)}
                      className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-slate-700 px-2.5 py-1 text-xs text-slate-300 hover:border-cyan-400"
                    >
                      <Edit3 className="h-3 w-3" /> Edit
                    </button>
                    <button
                      type="button"
                      onClick={() => setAssignCaseId(c.id)}
                      className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-slate-700 px-2.5 py-1 text-xs text-slate-300 hover:border-cyan-400"
                    >
                      <UserPlus className="h-3 w-3" /> Assign
                    </button>
                    {c.evidence_count === 0 && (
                      <button
                        type="button"
                        onClick={() => void handleDelete(c.id)}
                        className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-rose-500/30 px-2.5 py-1 text-xs text-rose-300 hover:bg-rose-500/10"
                      >
                        <Trash2 className="h-3 w-3" /> Delete
                      </button>
                    )}
                  </>
                )}
              </div>

              {editingCaseId === c.id && (
                <form onSubmit={(e) => void handleSaveEdit(e, c.id)} className="mt-2 space-y-2 rounded-lg border border-cyan-500/25 bg-slate-950/70 p-3">
                  <div className="grid gap-2 sm:grid-cols-3">
                    <input
                      type="text"
                      required
                      minLength={3}
                      value={editForm.title}
                      onChange={(e) => setEditForm({ ...editForm, title: e.target.value })}
                      className="sm:col-span-2 rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
                    />
                    <select
                      value={editForm.priority}
                      onChange={(e) => setEditForm({ ...editForm, priority: e.target.value })}
                      className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
                    >
                      <option value="LOW">LOW</option>
                      <option value="MEDIUM">MEDIUM</option>
                      <option value="HIGH">HIGH</option>
                      <option value="CRITICAL">CRITICAL</option>
                    </select>
                  </div>
                  <input
                    type="text"
                    value={editForm.description}
                    onChange={(e) => setEditForm({ ...editForm, description: e.target.value })}
                    placeholder="Case description"
                    className="w-full rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
                  />
                  <div className="flex justify-end gap-2">
                    <button
                      type="button"
                      onClick={() => setEditingCaseId(null)}
                      className="cursor-pointer rounded border border-slate-700 px-2.5 py-1 text-xs text-slate-300"
                    >
                      Cancel
                    </button>
                    <button
                      type="submit"
                      className="cursor-pointer rounded bg-cyan-500 px-3 py-1 text-xs font-semibold text-slate-950"
                    >
                      Save Case
                    </button>
                  </div>
                </form>
              )}

              {expandedMembersCaseId === c.id && (
                <div className="mt-2 rounded-lg border border-slate-800 bg-slate-950/60 p-3 space-y-2">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    Assigned Case Personnel
                  </div>
                  {(membersByCase[c.id] || []).length === 0 ? (
                    <div className="text-xs text-slate-500">No members listed.</div>
                  ) : (
                    <div className="space-y-1.5">
                      {(membersByCase[c.id] || []).map((m) => (
                        <div key={m.user_id} className="flex items-center justify-between text-xs">
                          <div className="text-slate-200">
                            {m.full_name} <span className="text-slate-400">({m.email})</span>
                          </div>
                          <div className="flex items-center gap-2">
                            <Badge variant="cyan">{m.case_role}</Badge>
                            {canWrite && m.user_id !== c.owner_id && (user?.role === "Administrator" || c.owner_id === user?.id) && (
                              <button
                                type="button"
                                onClick={() => void handleRemoveMember(c.id, m.user_id)}
                                className="cursor-pointer text-rose-400 hover:text-rose-300"
                                title="Remove member"
                              >
                                <UserMinus className="h-3.5 w-3.5" />
                              </button>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </Card>
          ))}
        </div>
      )}
    </AppShell>
  );
}
