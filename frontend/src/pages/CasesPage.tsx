import React, { useState, useEffect } from "react";
import { Link } from "react-router-dom";
import {
  Clock,
  Database,
  Download,
  Edit3,
  FileText,
  FolderPlus,
  Lock,
  MessageSquarePlus,
  Trash2,
  Upload,
  UserMinus,
  UserPlus,
  Users,
} from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { Badge, Card, EmptyState, ErrorAlert, LoadingState, SuccessAlert } from "../components/ui/Primitives";
import { useAuth } from "../context/AuthContext";
import { api, ApiError, notifyNotificationsUpdated } from "../lib/api";
import { formatBytes, formatDateTime } from "../lib/format";
import { canCloseCase, canCreateCase, canDeleteEmptyCase, canEditCase, isAdmin } from "../lib/roles";
import type { CaseDocument, CaseNote, CaseTimelineEvent, DirectoryUser, ForensicCase } from "../types";

interface CaseMemberItem {
  user_id: string;
  full_name: string;
  email: string;
  role: string;
  case_role: string;
  assignment_status?: "PENDING" | "ACCEPTED" | "REJECTED";
  assigned_at: string;
}

type CaseWorkspaceTab = "notes" | "documents" | "timeline";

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
    incident_type: "Digital Forensics",
    incident_location: "",
    incident_date: "",
  });
  const [creating, setCreating] = useState(false);

  const [assignCaseId, setAssignCaseId] = useState<string | null>(null);
  const [assignUserId, setAssignUserId] = useState("");
  const [assignRole, setAssignRole] = useState<
    "Police Officer" | "Forensic Investigator" | "Co-Investigator" | "Supervisor" | "Verifier"
  >("Forensic Investigator");
  const [expandedMembersCaseId, setExpandedMembersCaseId] = useState<string | null>(null);
  const [membersByCase, setMembersByCase] = useState<Record<string, CaseMemberItem[]>>({});

  const [editingCaseId, setEditingCaseId] = useState<string | null>(null);
  const [editForm, setEditForm] = useState({
    title: "",
    description: "",
    priority: "MEDIUM",
    incident_type: "Digital Forensics",
    incident_location: "",
    incident_date: "",
  });

  // Case Closure Modal State
  const [closingCase, setClosingCase] = useState<ForensicCase | null>(null);
  const [closureReason, setClosureReason] = useState("");
  const [closingSubmitting, setClosingSubmitting] = useState(false);

  // Case Workspace Drawer (Notes, Authorization Docs, Timeline, Forensic Reports)
  const [workspaceCaseId, setWorkspaceCaseId] = useState<string | null>(null);
  const [workspaceTab, setWorkspaceTab] = useState<CaseWorkspaceTab>("notes");
  const [notesByCase, setNotesByCase] = useState<Record<string, CaseNote[]>>({});
  const [docsByCase, setDocsByCase] = useState<Record<string, CaseDocument[]>>({});
  const [timelineByCase, setTimelineByCase] = useState<Record<string, CaseTimelineEvent[]>>({});
  const [noteType, setNoteType] = useState<"INVESTIGATION" | "HYPOTHESIS" | "REVIEW">("INVESTIGATION");
  const [noteContent, setNoteContent] = useState("");
  const [docTitle, setDocTitle] = useState("");
  const [docType, setDocType] = useState("AUTHORIZATION");
  const [docFile, setDocFile] = useState<File | null>(null);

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
      const payload = {
        case_number: form.case_number.trim(),
        title: form.title.trim(),
        description: form.description.trim(),
        priority: form.priority,
        incident_type: form.incident_type.trim() || "Digital Forensics",
        incident_location: form.incident_location.trim(),
        incident_date: form.incident_date ? new Date(form.incident_date).toISOString() : null,
      };
      const created = await api.post<ForensicCase>("/cases", payload);
      setCases((prev) => [created, ...prev]);
      setSuccess(`Case ${created.case_number} created.`);
      setForm({
        case_number: `CASE-${new Date().getFullYear()}-${Math.floor(100 + Math.random() * 900)}`,
        title: "",
        description: "",
        priority: "MEDIUM",
        incident_type: "Digital Forensics",
        incident_location: "",
        incident_date: "",
      });
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Could not create case.");
    } finally {
      setCreating(false);
    }
  };

  const handleStatusChange = async (c: ForensicCase, nextStatus: string) => {
    setError(null);
    setSuccess(null);
    if (nextStatus === "CLOSED") {
      setClosingCase(c);
      setClosureReason("");
      return;
    }
    try {
      const updated = await api.patch<ForensicCase>(`/cases/${c.id}`, { status: nextStatus });
      setCases((prev) => prev.map((row) => (row.id === c.id ? updated : row)));
      setSuccess(`Case ${updated.case_number} status updated to ${updated.status}.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to update case status.");
    }
  };

  const handleConfirmClose = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!closingCase) return;
    setError(null);
    setSuccess(null);
    if (closureReason.trim().length < 5) {
      setError("Closure reason must be at least 5 characters.");
      return;
    }
    setClosingSubmitting(true);
    try {
      const updated = await api.post<ForensicCase>(`/cases/${closingCase.id}/close`, {
        closed_reason: closureReason.trim(),
      });
      setCases((prev) => prev.map((c) => (c.id === closingCase.id ? updated : c)));
      setSuccess(`Case ${updated.case_number} closed with recorded justification.`);
      setClosingCase(null);
      setClosureReason("");
      if (workspaceCaseId === updated.id) {
        void loadWorkspace(updated.id);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to close case.");
    } finally {
      setClosingSubmitting(false);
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

  const loadWorkspace = async (caseId: string) => {
    try {
      const [notes, docs, timeline] = await Promise.all([
        api.get<CaseNote[]>(`/cases/${caseId}/notes`),
        api.get<CaseDocument[]>(`/cases/${caseId}/documents`),
        api.get<CaseTimelineEvent[]>(`/cases/${caseId}/timeline`),
      ]);
      setNotesByCase((prev) => ({ ...prev, [caseId]: notes }));
      setDocsByCase((prev) => ({ ...prev, [caseId]: docs }));
      setTimelineByCase((prev) => ({ ...prev, [caseId]: timeline }));
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load case workspace.");
    }
  };

  const toggleWorkspace = (caseId: string) => {
    if (workspaceCaseId === caseId) {
      setWorkspaceCaseId(null);
      return;
    }
    setWorkspaceCaseId(caseId);
    setWorkspaceTab("notes");
    void loadWorkspace(caseId);
  };

  const handleAddNote = async (e: React.FormEvent, caseId: string) => {
    e.preventDefault();
    setError(null);
    try {
      await api.post<CaseNote>(`/cases/${caseId}/notes`, {
        note_type: noteType,
        content: noteContent.trim(),
      });
      setNoteContent("");
      setSuccess("Case investigation note recorded.");
      await loadWorkspace(caseId);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to add case note.");
    }
  };

  const handleUploadDoc = async (e: React.FormEvent, caseId: string) => {
    e.preventDefault();
    if (!docFile) {
      setError("Select an authorization document file first.");
      return;
    }
    setError(null);
    try {
      const fd = new FormData();
      fd.append("title", docTitle.trim());
      fd.append("doc_type", docType);
      fd.append("file", docFile);
      await api.post<CaseDocument>(`/cases/${caseId}/documents`, fd);
      setDocTitle("");
      setDocFile(null);
      setSuccess("Authorization document encrypted & stored.");
      await loadWorkspace(caseId);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to upload authorization document.");
    }
  };

  const handleDownloadDoc = async (caseId: string, doc: CaseDocument) => {
    setError(null);
    try {
      const { blob, filename } = await api.downloadBlob(`/cases/${caseId}/documents/${doc.id}/download`);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to download case document.");
    }
  };

  const handleExportReport = async (c: ForensicCase, fmt: "json" | "html" | "pdf") => {
    setError(null);
    try {
      if (fmt === "html" || fmt === "pdf") {
        const { blob, filename } = await api.downloadBlob(`/cases/${c.id}/report?fmt=${fmt}`);
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = filename;
        a.click();
        URL.revokeObjectURL(url);
      } else {
        const report = await api.get<Record<string, unknown>>(`/cases/${c.id}/report?fmt=json`);
        const blob = new Blob([JSON.stringify(report, null, 2)], { type: "application/json" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `${c.case_number}-forensic-report.json`;
        a.click();
        URL.revokeObjectURL(url);
      }
      setSuccess(`Generated ${fmt.toUpperCase()} forensic case report for ${c.case_number}.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Case report export failed.");
    }
  };

  const handleAssignMember = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!assignCaseId || !assignUserId) return;
    setError(null);
    try {
      const resp = await api.post<{ message?: string }>(`/cases/${assignCaseId}/members`, {
        user_id: assignUserId,
        case_role: assignRole,
      });
      setSuccess(resp.message || "Member assigned to case.");
      notifyNotificationsUpdated();
      if (expandedMembersCaseId === assignCaseId) {
        await loadMembers(assignCaseId);
      }
      setAssignCaseId(null);
      setAssignUserId("");
      setAssignRole("Forensic Investigator");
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
    setEditForm({
      title: c.title,
      description: c.description || "",
      priority: c.priority,
      incident_type: c.incident_type || "Digital Forensics",
      incident_location: c.incident_location || "",
      incident_date: c.incident_date ? c.incident_date.slice(0, 10) : "",
    });
  };

  const handleSaveEdit = async (e: React.FormEvent, caseId: string) => {
    e.preventDefault();
    setError(null);
    try {
      const updated = await api.patch<ForensicCase>(`/cases/${caseId}`, {
        title: editForm.title.trim(),
        description: editForm.description.trim(),
        priority: editForm.priority,
        incident_type: editForm.incident_type.trim() || "Digital Forensics",
        incident_location: editForm.incident_location.trim(),
        incident_date: editForm.incident_date ? new Date(editForm.incident_date).toISOString() : null,
      });
      setCases((prev) => prev.map((c) => (c.id === caseId ? updated : c)));
      setEditingCaseId(null);
      setSuccess(`Updated case ${updated.case_number}.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to update case.");
    }
  };

  const allowCreate = canCreateCase(user?.role);
  const allowEdit = canEditCase(user?.role);
  const allowClose = canCloseCase(user?.role);
  const allowDelete = canDeleteEmptyCase(user?.role);

  return (
    <AppShell title="Cases Management" subtitle="Organize forensic investigations, incident records, notes, authorization documents, and closure workflows">
      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      {allowCreate && (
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
              className="sm:col-span-2 rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white focus:border-cyan-400 focus:outline-none"
            />
            <select
              value={form.priority}
              onChange={(e) => setForm({ ...form, priority: e.target.value })}
              className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white focus:border-cyan-400 focus:outline-none"
            >
              <option value="LOW">Priority: LOW</option>
              <option value="MEDIUM">Priority: MEDIUM</option>
              <option value="HIGH">Priority: HIGH</option>
              <option value="CRITICAL">Priority: CRITICAL</option>
            </select>
            <input
              type="text"
              required
              minLength={2}
              value={form.incident_type}
              onChange={(e) => setForm({ ...form, incident_type: e.target.value })}
              placeholder="Incident Type (e.g. Ransomware / Fraud)"
              className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white focus:border-cyan-400 focus:outline-none"
            />
            <input
              type="text"
              value={form.incident_location}
              onChange={(e) => setForm({ ...form, incident_location: e.target.value })}
              placeholder="Incident Location (optional)"
              className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white focus:border-cyan-400 focus:outline-none"
            />
            <input
              type="date"
              value={form.incident_date}
              onChange={(e) => setForm({ ...form, incident_date: e.target.value })}
              className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white focus:border-cyan-400 focus:outline-none"
              aria-label="Incident date"
            />
            <input
              type="text"
              value={form.description}
              onChange={(e) => setForm({ ...form, description: e.target.value })}
              placeholder="Brief incident scope & investigation description"
              className="sm:col-span-3 rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white focus:border-cyan-400 focus:outline-none"
            />
            <button
              type="submit"
              disabled={creating}
              className="cursor-pointer rounded-lg bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
            >
              {creating ? "Creating..." : "Create Case"}
            </button>
          </form>
        </Card>
      )}

      {closingCase && (
        <Card className="border-amber-500/40 bg-amber-950/15 space-y-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-amber-200">
            <Lock className="h-4 w-4" />
            Close Case: {closingCase.case_number} — {closingCase.title}
          </div>
          <p className="text-xs text-slate-300">
            Provide a mandatory forensic closure justification (at least 5 characters). All pending custody transfers
            inside this case must be resolved prior to closure.
          </p>
          <form onSubmit={handleConfirmClose} className="space-y-3">
            <textarea
              required
              minLength={5}
              rows={2}
              value={closureReason}
              onChange={(e) => setClosureReason(e.target.value)}
              placeholder="Enter final case closure justification and disposition summary..."
              className="w-full rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white focus:border-amber-400 focus:outline-none"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => {
                  setClosingCase(null);
                  setClosureReason("");
                }}
                className="cursor-pointer rounded-lg border border-slate-700 px-3 py-1.5 text-xs text-slate-300"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={closingSubmitting}
                className="cursor-pointer rounded-lg bg-amber-500 px-4 py-1.5 text-xs font-semibold text-slate-950 hover:bg-amber-400 disabled:opacity-50"
              >
                {closingSubmitting ? "Closing Case..." : "Confirm & Close Case"}
              </button>
            </div>
          </form>
        </Card>
      )}

      {assignCaseId && (
        <Card glow>
          <h3 className="text-sm font-semibold text-white mb-3">Assign Personnel to Case</h3>
          <form onSubmit={handleAssignMember} className="flex flex-wrap gap-3">
            <select
              required
              value={assignUserId}
              onChange={(e) => setAssignUserId(e.target.value)}
              className="flex-1 min-w-[220px] rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
            >
              <option value="">Select verified account...</option>
              {directory.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.full_name} ({d.role} • {d.email})
                </option>
              ))}
            </select>
            <select
              value={assignRole}
              onChange={(e) =>
                setAssignRole(
                  e.target.value as
                    | "Police Officer"
                    | "Forensic Investigator"
                    | "Co-Investigator"
                    | "Supervisor"
                    | "Verifier"
                )
              }
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-white"
            >
              <option value="Forensic Investigator">Forensic Investigator</option>
              <option value="Police Officer">Police Officer</option>
              <option value="Co-Investigator">Co-Investigator</option>
              <option value="Supervisor">Supervisor</option>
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

              <div className="text-xs text-slate-400 space-y-1">
                <div>
                  Incident: <span className="text-slate-200">{c.incident_type || "Digital Forensics"}</span>
                  {c.incident_location ? ` • Location: ${c.incident_location}` : ""}
                  {c.incident_date ? ` • Date: ${c.incident_date.slice(0, 10)}` : ""}
                </div>
                {c.description && <p>{c.description}</p>}
                {c.status === "CLOSED" && c.closed_reason && (
                  <div className="rounded border border-slate-700/80 bg-slate-950/60 px-2.5 py-1.5 text-[11px] text-slate-300">
                    <span className="font-semibold text-amber-300">Closure Reason:</span> {c.closed_reason}
                    {c.closed_at ? ` (${formatDateTime(c.closed_at)})` : ""}
                  </div>
                )}
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-800 pt-3 text-xs text-slate-400">
                <div>
                  Owner: <span className="text-slate-200">{c.owner_name || "Lead Investigator"}</span> •{" "}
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
                  onClick={() => toggleWorkspace(c.id)}
                  className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-cyan-500/30 bg-cyan-500/10 px-2.5 py-1 text-xs font-medium text-cyan-200 hover:bg-cyan-500/20"
                >
                  <FileText className="h-3 w-3" />
                  {workspaceCaseId === c.id ? "Hide Workspace" : "Notes / Docs / Timeline"}
                </button>
                <button
                  type="button"
                  onClick={() => toggleMembers(c.id)}
                  className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-slate-700 px-2.5 py-1 text-xs text-slate-300 hover:border-cyan-400"
                >
                  <Users className="h-3 w-3" /> {expandedMembersCaseId === c.id ? "Hide Members" : "Members"}
                </button>
                <button
                  type="button"
                  onClick={() => void handleExportReport(c, "pdf")}
                  className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-cyan-500/40 bg-cyan-500/10 px-2.5 py-1 text-xs font-medium text-cyan-200 hover:bg-cyan-500/20"
                >
                  <Download className="h-3 w-3" /> PDF Certificate
                </button>
                <button
                  type="button"
                  onClick={() => void handleExportReport(c, "html")}
                  className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-slate-700 px-2.5 py-1 text-xs text-slate-300 hover:border-cyan-400"
                >
                  <Download className="h-3 w-3" /> HTML Report
                </button>
                <button
                  type="button"
                  onClick={() => void handleExportReport(c, "json")}
                  className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-slate-700 px-2.5 py-1 text-xs text-slate-300 hover:border-cyan-400"
                >
                  JSON
                </button>

                {allowEdit && (
                  <>
                    {allowCreate && c.status !== "CLOSED" && (
                      <Link
                        to={`/evidence/register?caseId=${c.id}`}
                        className="rounded-md border border-cyan-500/30 bg-cyan-500/10 px-2.5 py-1 text-xs font-medium text-cyan-200 hover:bg-cyan-500/20"
                      >
                        + Register Evidence
                      </Link>
                    )}
                    <select
                      value={c.status}
                      onChange={(e) => void handleStatusChange(c, e.target.value)}
                      className="rounded-md border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-200"
                    >
                      <option value="OPEN">OPEN</option>
                      <option value="IN_PROGRESS">IN_PROGRESS</option>
                      <option value="UNDER_REVIEW">UNDER_REVIEW</option>
                      {allowClose && <option value="CLOSED">CLOSED</option>}
                    </select>
                    <button
                      type="button"
                      onClick={() => startEdit(c)}
                      className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-slate-700 px-2.5 py-1 text-xs text-slate-300 hover:border-cyan-400"
                    >
                      <Edit3 className="h-3 w-3" /> Edit
                    </button>
                    {(isAdmin(user?.role) || c.owner_id === user?.id) && (
                      <button
                        type="button"
                        onClick={() => setAssignCaseId(c.id)}
                        className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-slate-700 px-2.5 py-1 text-xs text-slate-300 hover:border-cyan-400"
                      >
                        <UserPlus className="h-3 w-3" /> Assign
                      </button>
                    )}
                    {allowDelete && c.evidence_count === 0 && (isAdmin(user?.role) || c.owner_id === user?.id) && (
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
                  <div className="grid gap-2 sm:grid-cols-3">
                    <input
                      type="text"
                      required
                      value={editForm.incident_type}
                      onChange={(e) => setEditForm({ ...editForm, incident_type: e.target.value })}
                      placeholder="Incident type"
                      className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
                    />
                    <input
                      type="text"
                      value={editForm.incident_location}
                      onChange={(e) => setEditForm({ ...editForm, incident_location: e.target.value })}
                      placeholder="Incident location"
                      className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
                    />
                    <input
                      type="date"
                      value={editForm.incident_date}
                      onChange={(e) => setEditForm({ ...editForm, incident_date: e.target.value })}
                      className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
                    />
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
                            {m.assignment_status && (
                              <Badge
                                variant={
                                  m.assignment_status === "ACCEPTED"
                                    ? "emerald"
                                    : m.assignment_status === "REJECTED"
                                      ? "red"
                                      : "amber"
                                }
                              >
                                {m.assignment_status}
                              </Badge>
                            )}
                            {allowEdit && m.user_id !== c.owner_id && (isAdmin(user?.role) || c.owner_id === user?.id) && (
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

              {workspaceCaseId === c.id && (
                <div className="mt-2 rounded-lg border border-cyan-500/25 bg-slate-950/80 p-3 space-y-3">
                  <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-2 text-xs">
                    <button
                      type="button"
                      onClick={() => setWorkspaceTab("notes")}
                      className={`cursor-pointer rounded px-2.5 py-1 font-medium ${
                        workspaceTab === "notes" ? "bg-cyan-500/20 text-cyan-200" : "text-slate-400 hover:text-white"
                      }`}
                    >
                      Notes ({(notesByCase[c.id] || []).length})
                    </button>
                    <button
                      type="button"
                      onClick={() => setWorkspaceTab("documents")}
                      className={`cursor-pointer rounded px-2.5 py-1 font-medium ${
                        workspaceTab === "documents" ? "bg-cyan-500/20 text-cyan-200" : "text-slate-400 hover:text-white"
                      }`}
                    >
                      Authorization Docs ({(docsByCase[c.id] || []).length})
                    </button>
                    <button
                      type="button"
                      onClick={() => setWorkspaceTab("timeline")}
                      className={`cursor-pointer rounded px-2.5 py-1 font-medium ${
                        workspaceTab === "timeline" ? "bg-cyan-500/20 text-cyan-200" : "text-slate-400 hover:text-white"
                      }`}
                    >
                      Timeline ({(timelineByCase[c.id] || []).length})
                    </button>
                  </div>

                  {workspaceTab === "notes" && (
                    <div className="space-y-3">
                      {allowEdit && (
                        <form onSubmit={(e) => void handleAddNote(e, c.id)} className="flex flex-wrap gap-2">
                          <select
                            value={noteType}
                            onChange={(e) => setNoteType(e.target.value as "INVESTIGATION" | "HYPOTHESIS" | "REVIEW")}
                            className="rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-xs text-white"
                          >
                            <option value="INVESTIGATION">INVESTIGATION</option>
                            <option value="HYPOTHESIS">HYPOTHESIS</option>
                            <option value="REVIEW">REVIEW</option>
                          </select>
                          <input
                            type="text"
                            required
                            minLength={2}
                            value={noteContent}
                            onChange={(e) => setNoteContent(e.target.value)}
                            placeholder="Record investigation note or finding..."
                            className="flex-1 min-w-[200px] rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
                          />
                          <button
                            type="submit"
                            className="inline-flex cursor-pointer items-center gap-1 rounded bg-cyan-500 px-3 py-1.5 text-xs font-semibold text-slate-950"
                          >
                            <MessageSquarePlus className="h-3.5 w-3.5" /> Add Note
                          </button>
                        </form>
                      )}
                      <div className="space-y-2 max-h-56 overflow-y-auto text-xs">
                        {(notesByCase[c.id] || []).length === 0 ? (
                          <div className="text-slate-500">No case notes yet.</div>
                        ) : (
                          (notesByCase[c.id] || []).map((n) => (
                            <div key={n.id} className="rounded border border-slate-800 bg-slate-900/60 p-2 space-y-1">
                              <div className="flex items-center justify-between text-[11px] text-slate-400">
                                <span className="font-semibold text-cyan-300">
                                  {n.note_type} • {n.author_name || "Analyst"}
                                </span>
                                <span>{formatDateTime(n.created_at)}</span>
                              </div>
                              <div className="text-slate-200">{n.content}</div>
                            </div>
                          ))
                        )}
                      </div>
                    </div>
                  )}

                  {workspaceTab === "documents" && (
                    <div className="space-y-3">
                      {allowEdit && (
                        <form onSubmit={(e) => void handleUploadDoc(e, c.id)} className="grid gap-2 sm:grid-cols-4">
                          <input
                            type="text"
                            required
                            minLength={2}
                            value={docTitle}
                            onChange={(e) => setDocTitle(e.target.value)}
                            placeholder="Document title (e.g. Search Warrant #42)"
                            className="sm:col-span-2 rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
                          />
                          <select
                            value={docType}
                            onChange={(e) => setDocType(e.target.value)}
                            className="rounded border border-slate-700 bg-slate-900 px-2 py-1.5 text-xs text-white"
                          >
                            <option value="AUTHORIZATION">AUTHORIZATION</option>
                            <option value="WARRANT">WARRANT</option>
                            <option value="SUBPOENA">SUBPOENA</option>
                            <option value="CONSENT">CONSENT</option>
                            <option value="OTHER">OTHER</option>
                          </select>
                          <input
                            type="file"
                            required
                            onChange={(e) => setDocFile(e.target.files?.[0] || null)}
                            className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[11px] text-slate-300"
                          />
                          <div className="sm:col-span-4 flex justify-end">
                            <button
                              type="submit"
                              className="inline-flex cursor-pointer items-center gap-1 rounded bg-teal-500 px-3 py-1.5 text-xs font-semibold text-slate-950"
                            >
                              <Upload className="h-3.5 w-3.5" /> Upload Encrypted Document
                            </button>
                          </div>
                        </form>
                      )}
                      <div className="space-y-2 max-h-56 overflow-y-auto text-xs">
                        {(docsByCase[c.id] || []).length === 0 ? (
                          <div className="text-slate-500">No authorization documents uploaded.</div>
                        ) : (
                          (docsByCase[c.id] || []).map((d) => (
                            <div key={d.id} className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-800 bg-slate-900/60 p-2">
                              <div>
                                <div className="font-medium text-white">
                                  [{d.doc_type}] {d.title}
                                </div>
                                <div className="text-[11px] text-slate-400">
                                  {d.original_filename} ({formatBytes(d.file_size_bytes)}) • SHA-256: {d.sha256_hash.slice(0, 14)}…
                                </div>
                              </div>
                              <button
                                type="button"
                                onClick={() => void handleDownloadDoc(c.id, d)}
                                className="inline-flex cursor-pointer items-center gap-1 rounded border border-cyan-500/35 px-2.5 py-1 text-[11px] text-cyan-200 hover:bg-cyan-500/15"
                              >
                                <Download className="h-3 w-3" /> Download
                              </button>
                            </div>
                          ))
                        )}
                      </div>
                    </div>
                  )}

                  {workspaceTab === "timeline" && (
                    <div className="space-y-2 max-h-64 overflow-y-auto text-xs">
                      {(timelineByCase[c.id] || []).length === 0 ? (
                        <div className="text-slate-500">No timeline events found.</div>
                      ) : (
                        (timelineByCase[c.id] || []).map((ev, idx) => (
                          <div key={idx} className="rounded border border-slate-800 bg-slate-900/60 p-2 space-y-0.5">
                            <div className="flex items-center justify-between text-[11px] text-slate-400">
                              <span className="inline-flex items-center gap-1 font-semibold text-teal-300">
                                <Clock className="h-3 w-3" /> [{ev.category}] {ev.title}
                              </span>
                              <span>{formatDateTime(ev.timestamp)}</span>
                            </div>
                            <div className="text-slate-300">{ev.detail}</div>
                          </div>
                        ))
                      )}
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
