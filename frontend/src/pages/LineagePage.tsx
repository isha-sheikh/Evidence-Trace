import React, { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { GitBranch, Search } from "lucide-react";
import { AppShell } from "../components/layout/AppShell";
import { LineageGraphCanvas } from "../components/lineage/LineageGraphCanvas";
import { Badge, Card, EmptyState, ErrorAlert, HashPill, LoadingState, SuccessAlert } from "../components/ui/Primitives";
import { useAuth } from "../context/AuthContext";
import { api, ApiError } from "../lib/api";
import { formatDateTime } from "../lib/format";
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

  // Quick derivative form right on Lineage page
  const [parentForDeriv, setParentForDeriv] = useState("");
  const [derivTitle, setDerivTitle] = useState("");
  const [derivOp, setDerivOp] = useState("");
  const [derivPurpose, setDerivPurpose] = useState("");
  const [derivType, setDerivType] = useState("document");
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
        setSelectedNode(g.nodes[0] || null);
        setParentForDeriv(g.nodes[0]?.id || selectedRootId);
      })
      .catch((err) => setError(err instanceof ApiError ? err.detail : "Failed to load lineage graph."));
  }, [selectedRootId]);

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
      fd.append("operation", derivOp.trim());
      fd.append("purpose", derivPurpose.trim());
      fd.append("file", derivFile);
      const child = await api.post<EvidenceItem>(`/evidence/${parentForDeriv}/derivatives`, fd);
      setSuccess(`Derivative ${child.evidence_code} registered (Gen ${child.generation}).`);
      setDerivTitle("");
      setDerivOp("");
      setDerivPurpose("");
      setDerivFile(null);
      const updated = await api.get<LineageGraph>(`/evidence/${selectedRootId}/lineage`);
      setGraph(updated);
      setSelectedNode(child);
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

  const canWrite = user?.role === "Administrator" || user?.role === "Investigator";

  return (
    <AppShell
      title="Evidence Lineage & Provenance Graph"
      subtitle="Multi-generation Parent Hash → Child Hash transformation graph"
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
              <LineageGraphCanvas
                nodes={graph.nodes}
                edges={graph.edges}
                selectedId={selectedNode?.id || null}
                onSelectNode={(n) => {
                  setSelectedNode(n);
                  setParentForDeriv(n.id);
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
                    <Link to={`/evidence/${selectedNode.id}`} className="text-xs text-cyan-400 hover:underline">
                      Open Full Artifact Details →
                    </Link>
                  </div>
                  <div className="flex flex-wrap gap-4 text-xs text-slate-300">
                    <HashPill hash={selectedNode.sha256_hash} label="SHA-256:" />
                    <div>Operation: <span className="text-cyan-300">{selectedNode.derivation_operation || "Original Acquisition"}</span></div>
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
                  <h2 className="text-sm font-semibold text-white mb-4 flex items-center gap-2">
                    <GitBranch className="h-4 w-4 text-cyan-400" />
                    Register New Derivative Artifact
                  </h2>
                  <form onSubmit={handleDerive} className="grid gap-3 sm:grid-cols-3">
                    <select
                      value={parentForDeriv}
                      onChange={(e) => setParentForDeriv(e.target.value)}
                      className="rounded-lg border border-slate-700 bg-slate-950/80 px-3 py-2 text-xs text-white"
                    >
                      {graph.nodes.map((n) => (
                        <option key={n.id} value={n.id}>
                          Parent: {n.evidence_code} (G{n.generation})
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
                      <option value="log">Log</option>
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
                        {submitting ? "Linking..." : "Record Derivative & Update Graph"}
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
