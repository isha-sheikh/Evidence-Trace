import React, { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { AlertTriangle, FileOutput, GitBranch, RefreshCw, Search } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { LineageGraphCanvas } from "../components/lineage/LineageGraphCanvas";
import { Badge, Card, EmptyState, ErrorAlert, HashPill, LoadingState, SuccessAlert } from "../components/ui/Primitives";
import { useAuth } from "../context/AuthContext";
import { api, ApiError } from "../lib/api";
import { formatDateTime } from "../lib/format";
import { canDeriveEvidence } from "../lib/roles";
import type { EvidenceItem, LineageGraph } from "../types";

export function LineagePage() {
  const { id } = useParams<{ id?: string }>();
  const { user } = useAuth();
  const [evidenceList, setEvidenceList] = useState<EvidenceItem[]>([]);
  const [selectedRootId, setSelectedRootId] = useState<string>(id || "");
  const [graph, setGraph] = useState<LineageGraph | null>(null);
  const [selectedNode, setSelectedNode] = useState<EvidenceItem | null>(null);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  // Quick derivative / revision form right on Lineage page
  const [formMode, setFormMode] = useState<"derive" | "revise">("derive");
  const [parentForDeriv, setParentForDeriv] = useState("");
  const [derivTitle, setDerivTitle] = useState("");
  const [derivOp, setDerivOp] = useState("");
  const [derivPurpose, setDerivPurpose] = useState("");
  const [derivType, setDerivType] = useState("document");
  const [derivToolName, setDerivToolName] = useState("Forensic Workbench");
  const [derivToolVersion, setDerivToolVersion] = useState("1.0");
  const [derivNotes, setDerivNotes] = useState("");
  const [derivFile, setDerivFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const loadList = async () => {
    setLoading(true);
    try {
      const items = await api.get<EvidenceItem[]>("/evidence");
      setEvidenceList(items);
      if (!selectedRootId && items.length > 0) {
        setSelectedRootId(items[0].id);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load evidence.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadList();
  }, []);

  useEffect(() => {
    if (id) {
      setSelectedRootId(id);
    }
  }, [id]);

  useEffect(() => {
    if (!selectedRootId) return;
    api
      .get<LineageGraph>(`/evidence/${selectedRootId}/lineage`)
      .then((g) => {
        setGraph(g);
        const focusNode = g.nodes.find((n) => n.id === selectedRootId) || g.nodes[0] || null;
        setSelectedNode(focusNode);
        setParentForDeriv(focusNode?.id || selectedRootId);
        if (focusNode && focusNode.generation === 0) {
          setFormMode("derive");
        }
      })
      .catch((err) => setError(err instanceof ApiError ? err.detail : "Failed to load lineage graph."));
  }, [selectedRootId]);

  const handleExportProvenance = async (fmt: "pdf" | "json") => {
    const target = selectedNode || graph?.nodes[0];
    if (!target) return;
    setError(null);
    try {
      if (fmt === "pdf") {
        const { blob, filename } = await api.downloadBlob(`/evidence/${target.id}/export?fmt=pdf`);
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = filename;
        a.click();
        URL.revokeObjectURL(url);
      } else {
        const bundle = await api.get<Record<string, unknown>>(`/evidence/${target.id}/export?fmt=json`);
        const blob = new Blob([JSON.stringify(bundle, null, 2)], { type: "application/json" });
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `${target.evidence_code}-provenance-bundle.json`;
        a.click();
        URL.revokeObjectURL(url);
      }
      setSuccess(`Provenance ${fmt.toUpperCase()} exported for ${target.evidence_code} and recorded in audit log.`);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Provenance export failed.");
    }
  };

  const handleDerive = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!parentForDeriv || !derivFile) return;
    setError(null);
    setSuccess(null);
    setSubmitting(true);
    try {
      const fd = new FormData();
      fd.append("title", derivTitle.trim());
      fd.append("evidence_type", derivType);
      fd.append(
        "operation",
        derivOp.trim() || (formMode === "revise" ? "Derivative Artifact Revision" : "Forensic Derivation")
      );
      fd.append("purpose", derivPurpose.trim());
      fd.append("tool_name", derivToolName.trim() || "Forensic Workbench");
      fd.append("tool_version", derivToolVersion.trim() || "1.0");
      if (derivNotes.trim()) fd.append("notes", derivNotes.trim());
      fd.append("file", derivFile);
      const endpoint = formMode === "revise" ? `/evidence/${parentForDeriv}/revise` : `/evidence/${parentForDeriv}/derivatives`;
      const child = await api.post<EvidenceItem>(endpoint, fd);
      setSuccess(
        formMode === "revise"
          ? `Revised derivative ${child.evidence_code} (Gen ${child.generation}) created; previous version preserved.`
          : `Derivative ${child.evidence_code} registered (Gen ${child.generation}).`
      );
      setDerivTitle("");
      setDerivOp("");
      setDerivPurpose("");
      setDerivNotes("");
      setDerivFile(null);
      const [updated, allItems] = await Promise.all([
        api.get<LineageGraph>(`/evidence/${selectedRootId}/lineage`),
        api.get<EvidenceItem[]>("/evidence"),
      ]);
      setGraph(updated);
      setEvidenceList(allItems);
      setSelectedNode(child);
      setParentForDeriv(child.id);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to register derivative.");
    } finally {
      setSubmitting(false);
    }
  };

  const filtered = evidenceList.filter(
    (e) =>
      e.evidence_code.toLowerCase().includes(search.toLowerCase()) ||
      e.title.toLowerCase().includes(search.toLowerCase())
  );

  const canWrite = canDeriveEvidence(user?.role);
  const selectedParentNode = graph?.nodes.find((n) => n.id === parentForDeriv) || null;

  return (
    <AppShell
      title="Evidence Lineage & Provenance Graph"
      subtitle="Multi-generation Parent Hash → Child Hash transformation graph & derivative versioning"
      actions={
        (selectedNode || graph?.nodes[0]) && (
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => void handleExportProvenance("pdf")}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-cyan-500 px-3 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400"
            >
              <FileOutput className="h-3.5 w-3.5" /> Export Provenance (PDF)
            </button>
            <button
              type="button"
              onClick={() => void handleExportProvenance("json")}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-teal-500/40 bg-teal-500/15 px-3 py-2 text-xs font-medium text-teal-200 hover:bg-teal-500/25"
            >
              JSON Bundle
            </button>
          </div>
        )
      }
    >
      <ErrorAlert message={error} />
      <SuccessAlert message={success} />

      {loading ? (
        <LoadingState />
      ) : evidenceList.length === 0 ? (
        <EmptyState
          title="No Evidence Artifacts Available"
          description="Register original evidence first to visualize and expand its derivative provenance graph."
          action={
            canWrite && (
              <Link to="/evidence/register" className="rounded-lg bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950">
                Register Evidence
              </Link>
            )
          }
        />
      ) : (
        <div className="space-y-6">
          <Card className="flex flex-wrap items-center gap-3">
            <div className="relative flex-1 min-w-[220px]">
              <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Filter artifacts by code or title..."
                className="w-full rounded-lg border border-slate-700 bg-slate-950/80 pl-9 pr-3 py-2 text-xs text-white"
              />
            </div>
            <select
              value={selectedRootId}
              onChange={(e) => setSelectedRootId(e.target.value)}
              className="flex-1 min-w-[260px] rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white"
            >
              {filtered.map((ev) => (
                <option key={ev.id} value={ev.id}>
                  {ev.evidence_code} (G{ev.generation}) — {ev.title}
                </option>
              ))}
            </select>
          </Card>

          {graph && (
            <>
              {graph.warnings && graph.warnings.length > 0 && (
                <div className="flex items-start gap-2.5 rounded-xl border border-amber-500/40 bg-amber-950/30 px-4 py-3 text-xs text-amber-200">
                  <AlertTriangle className="h-4 w-4 text-amber-400 shrink-0 mt-0.5" />
                  <div className="space-y-1">
                    <div className="font-semibold">Lineage Integrity Notice</div>
                    {graph.warnings.map((w, idx) => (
                      <div key={idx}>{w}</div>
                    ))}
                  </div>
                </div>
              )}

              <LineageGraphCanvas
                nodes={graph.nodes}
                edges={graph.edges}
                selectedId={selectedNode?.id || null}
                missingParentIds={graph.missing_parent_ids || []}
                onSelectNode={(n) => {
                  setSelectedNode(n);
                  setParentForDeriv(n.id);
                  if (n.generation === 0) setFormMode("derive");
                }}
              />

              {selectedNode && (
                <Card glow className="space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Badge variant={selectedNode.generation === 0 ? "teal" : "cyan"}>
                        {selectedNode.evidence_code} • Generation {selectedNode.generation}
                      </Badge>
                      <span className="text-sm font-semibold text-white">{selectedNode.title}</span>
                    </div>
                    <div className="flex flex-wrap items-center gap-3">
                      {canWrite && selectedNode.generation > 0 && (
                        <button
                          type="button"
                          onClick={() => {
                            setFormMode("revise");
                            setParentForDeriv(selectedNode.id);
                            setDerivTitle(`${selectedNode.title} (Revised)`);
                            setDerivType(selectedNode.evidence_type);
                            setDerivOp("Derivative Artifact Revision");
                            setDerivPurpose(selectedNode.purpose);
                          }}
                          className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-cyan-500/40 bg-cyan-500/15 px-2.5 py-1 text-xs font-medium text-cyan-200 hover:bg-cyan-500/25"
                        >
                          <RefreshCw className="h-3 w-3" /> Revise This Version
                        </button>
                      )}
                      <Link to={`/evidence/${selectedNode.id}`} className="text-xs text-cyan-400 hover:underline">
                        Open Full Artifact Details →
                      </Link>
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-4 text-xs text-slate-300">
                    <HashPill hash={selectedNode.sha256_hash} label="SHA-256:" />
                    <div>Operation: <span className="text-cyan-300">{selectedNode.derivation_operation || "Original Acquisition"}</span></div>
                    <div>Analyst: <span className="text-slate-200">{selectedNode.registered_by_name || selectedNode.registered_by_id}</span></div>
                    <div>Ledger TX: <span className="font-mono text-cyan-300">{selectedNode.blockchain_tx_id || "—"}</span></div>
                    <div>Created: {formatDateTime(selectedNode.created_at)}</div>
                  </div>
                </Card>
              )}

              {graph.edges.length > 0 && (
                <Card className="overflow-x-auto p-0">
                  <div className="border-b border-slate-800 px-5 py-3 text-sm font-semibold text-white">
                    Provenance Transformation Edges (Parent Hash + Child Hash + Operation + Analyst + Timestamp)
                  </div>
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-slate-800 bg-slate-950/70 text-slate-400 uppercase">
                      <tr>
                        <th className="px-4 py-2.5">Operation</th>
                        <th className="px-4 py-2.5">Tool &amp; Version</th>
                        <th className="px-4 py-2.5">Parent Hash</th>
                        <th className="px-4 py-2.5">Child Hash</th>
                        <th className="px-4 py-2.5">Analyst</th>
                        <th className="px-4 py-2.5">Blockchain TX</th>
                        <th className="px-4 py-2.5">Timestamp</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/70">
                      {graph.edges.map((edge) => (
                        <tr key={edge.id} className="hover:bg-slate-900/40">
                          <td className="px-4 py-2.5">
                            <Badge variant="teal">{edge.operation}</Badge>
                          </td>
                          <td className="px-4 py-2.5 font-mono text-slate-300">
                            {edge.tool_name} v{edge.tool_version}
                          </td>
                          <td className="px-4 py-2.5"><HashPill hash={edge.parent_hash} /></td>
                          <td className="px-4 py-2.5"><HashPill hash={edge.child_hash} /></td>
                          <td className="px-4 py-2.5 text-slate-200">{edge.performed_by_name || edge.performed_by_id}</td>
                          <td className="px-4 py-2.5 font-mono text-cyan-300">{edge.blockchain_tx_id || "—"}</td>
                          <td className="px-4 py-2.5 text-slate-400 whitespace-nowrap">{formatDateTime(edge.created_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </Card>
              )}

              {canWrite && (
                <Card>
                  <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
                    <h2 className="text-sm font-semibold text-white flex items-center gap-2">
                      <GitBranch className="h-4 w-4 text-cyan-400" />
                      {formMode === "revise" ? "Create Revised Derivative Version (Previous Version Preserved)" : "Register New Derivative Artifact"}
                    </h2>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        onClick={() => setFormMode("derive")}
                        className={`cursor-pointer rounded-md border px-2.5 py-1 text-xs ${
                          formMode === "derive"
                            ? "border-cyan-400 bg-cyan-500/20 text-cyan-200"
                            : "border-slate-700 text-slate-400 hover:text-white"
                        }`}
                      >
                        New Derivative
                      </button>
                      <button
                        type="button"
                        disabled={!selectedParentNode || selectedParentNode.generation === 0}
                        onClick={() => setFormMode("revise")}
                        className={`cursor-pointer rounded-md border px-2.5 py-1 text-xs disabled:opacity-40 ${
                          formMode === "revise"
                            ? "border-teal-400 bg-teal-500/20 text-teal-200"
                            : "border-slate-700 text-slate-400 hover:text-white"
                        }`}
                        title="Select a derivative (Gen 1+) to create a revised version"
                      >
                        Revise Existing Derivative
                      </button>
                    </div>
                  </div>
                  <form onSubmit={handleDerive} className="grid gap-3 sm:grid-cols-3">
                    <select
                      value={parentForDeriv}
                      onChange={(e) => {
                        const val = e.target.value;
                        setParentForDeriv(val);
                        const node = graph.nodes.find((n) => n.id === val);
                        if (node && node.generation === 0) setFormMode("derive");
                      }}
                      className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white"
                    >
                      {graph.nodes.map((n) => (
                        <option key={n.id} value={n.id}>
                          Parent: {n.evidence_code} (G{n.generation}) — {n.title}
                        </option>
                      ))}
                    </select>
                    <input
                      type="text"
                      required
                      value={derivTitle}
                      onChange={(e) => setDerivTitle(e.target.value)}
                      placeholder="Derivative title"
                      className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white"
                    />
                    <input
                      type="text"
                      required
                      value={derivOp}
                      onChange={(e) => setDerivOp(e.target.value)}
                      placeholder="Operation (e.g. Report Generation)"
                      className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white"
                    />
                    <select
                      value={derivType}
                      onChange={(e) => setDerivType(e.target.value)}
                      className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white"
                    >
                      <option value="document">Document</option>
                      <option value="image">Image</option>
                      <option value="video">Video</option>
                      <option value="email">Email</option>
                      <option value="log">Log</option>
                      <option value="mobile_extraction">Mobile Extraction</option>
                      <option value="chat_record">Chat Record</option>
                      <option value="other">Other</option>
                    </select>
                    <input
                      type="text"
                      required
                      value={derivPurpose}
                      onChange={(e) => setDerivPurpose(e.target.value)}
                      placeholder="Purpose of derivative"
                      className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white"
                    />
                    <input
                      type="text"
                      value={derivToolName}
                      onChange={(e) => setDerivToolName(e.target.value)}
                      placeholder="Tool name (e.g. Autopsy, Volatility)"
                      className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white"
                    />
                    <input
                      type="text"
                      value={derivToolVersion}
                      onChange={(e) => setDerivToolVersion(e.target.value)}
                      placeholder="Tool version (e.g. 4.21.0)"
                      className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white"
                    />
                    <input
                      type="text"
                      value={derivNotes}
                      onChange={(e) => setDerivNotes(e.target.value)}
                      placeholder="Revision / transformation notes (optional)"
                      className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white"
                    />
                    <input
                      type="file"
                      required
                      onChange={(e) => setDerivFile(e.target.files?.[0] || null)}
                      className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-1.5 text-xs text-slate-300"
                    />
                    <div className="sm:col-span-3 flex justify-end">
                      <button
                        type="submit"
                        disabled={submitting}
                        className="cursor-pointer rounded-lg bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
                      >
                        {submitting
                          ? "Linking..."
                          : formMode === "revise"
                            ? "Save Revised Version (Preserve Previous)"
                            : "Record Derivative & Update Graph"}
                      </button>
                    </div>
                  </form>
                </Card>
              )}
            </>
          )}
        </div>
      )}
    </AppShell>
  );
}
