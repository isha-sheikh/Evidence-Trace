import { useMemo, useState } from "react";
import { ZoomIn, ZoomOut, RotateCcw } from "lucide-react";
import { useTheme } from "../../context/ThemeContext";
import type { EvidenceItem, LineageEdge } from "../../types";
import { truncateHash } from "../../lib/format";

interface Props {
  nodes: EvidenceItem[];
  edges: LineageEdge[];
  selectedId: string | null;
  missingParentIds?: string[];
  onSelectNode: (node: EvidenceItem) => void;
}

export function LineageGraphCanvas({ nodes, edges, selectedId, missingParentIds = [], onSelectNode }: Props) {
  const [zoom, setZoom] = useState(1);
  const { theme } = useTheme();
  const isLight = theme === "light";

  const layout = useMemo(() => {
    const byGen = new Map<number, EvidenceItem[]>();
    let maxGen = 0;
    for (const n of nodes) {
      maxGen = Math.max(maxGen, n.generation);
      const list = byGen.get(n.generation) || [];
      list.push(n);
      byGen.set(n.generation, list);
    }

    const nodeWidth = 230;
    const nodeHeight = 104;
    const colGap = 110;
    const rowGap = 40;
    const padX = 36;
    const padY = 36;

    let maxRows = 1;
    for (const list of byGen.values()) {
      maxRows = Math.max(maxRows, list.length);
    }

    const positions = new Map<string, { x: number; y: number }>();
    for (let g = 0; g <= maxGen; g++) {
      const col = byGen.get(g) || [];
      const colHeight = col.length * nodeHeight + Math.max(0, col.length - 1) * rowGap;
      const totalMaxHeight = maxRows * nodeHeight + Math.max(0, maxRows - 1) * rowGap;
      const startY = padY + (totalMaxHeight - colHeight) / 2;
      col.forEach((n, idx) => {
        positions.set(n.id, {
          x: padX + g * (nodeWidth + colGap),
          y: startY + idx * (nodeHeight + rowGap),
        });
      });
    }

    const width = Math.max(700, padX * 2 + (maxGen + 1) * nodeWidth + maxGen * colGap);
    const height = Math.max(320, padY * 2 + maxRows * nodeHeight + Math.max(0, maxRows - 1) * rowGap);

    return { positions, width, height, nodeWidth, nodeHeight };
  }, [nodes]);

  return (
    <div className="rounded-xl border border-cyan-500/20 bg-[#040811] overflow-hidden">
      <div className="flex items-center justify-between border-b border-slate-800 px-4 py-2.5 bg-slate-950/70">
        <span className="text-xs font-medium text-slate-300">
          Interactive Provenance DAG ({nodes.length} artifact{nodes.length === 1 ? "" : "s"}, {edges.length} transformation edge{edges.length === 1 ? "" : "s"})
        </span>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(0.6, +(z - 0.15).toFixed(2)))}
            className="cursor-pointer rounded border border-slate-700 p-1.5 text-slate-300 hover:border-cyan-400/50 hover:text-cyan-300"
            title="Zoom out"
          >
            <ZoomOut className="h-3.5 w-3.5" />
          </button>
          <span className="w-12 text-center font-mono text-xs text-slate-400">{Math.round(zoom * 100)}%</span>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(1.6, +(z + 0.15).toFixed(2)))}
            className="cursor-pointer rounded border border-slate-700 p-1.5 text-slate-300 hover:border-cyan-400/50 hover:text-cyan-300"
            title="Zoom in"
          >
            <ZoomIn className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setZoom(1)}
            className="cursor-pointer rounded border border-slate-700 p-1.5 text-slate-300 hover:border-cyan-400/50 hover:text-cyan-300"
            title="Reset zoom"
          >
            <RotateCcw className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      <div className="overflow-auto p-4 max-h-[540px]">
        <svg
          width={layout.width * zoom}
          height={layout.height * zoom}
          viewBox={`0 0 ${layout.width} ${layout.height}`}
          className="block"
        >
          <defs>
            <marker id="arrow-cyan" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
              <path d="M0,0 L8,4 L0,8 Z" fill="#22d3ee" />
            </marker>
          </defs>

          {edges.map((edge) => {
            const p = layout.positions.get(edge.parent_evidence_id);
            const c = layout.positions.get(edge.child_evidence_id);
            if (!p || !c) return null;
            const x1 = p.x + layout.nodeWidth;
            const y1 = p.y + layout.nodeHeight / 2;
            const x2 = c.x - 4;
            const y2 = c.y + layout.nodeHeight / 2;
            const mx = (x1 + x2) / 2;
            const pathD = `M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`;
            return (
              <g key={edge.id}>
                <path d={pathD} fill="none" stroke="#0891b2" strokeWidth={2} markerEnd="url(#arrow-cyan)" />
                <rect
                  x={mx - 58}
                  y={(y1 + y2) / 2 - 12}
                  width={116}
                  height={20}
                  rx={6}
                  fill={isLight ? "#ffffff" : "#0b1526"}
                  stroke={isLight ? "#0e7490" : "#164e63"}
                />
                <text
                  x={mx}
                  y={(y1 + y2) / 2 + 2}
                  textAnchor="middle"
                  fill={isLight ? "#0e7490" : "#67e8f9"}
                  fontSize="10"
                  fontFamily="Fira Code, monospace"
                >
                  {edge.operation.slice(0, 16)}
                </text>
              </g>
            );
          })}

          {nodes.map((node) => {
            const pos = layout.positions.get(node.id);
            if (!pos) return null;
            const isSelected = selectedId === node.id;
            const isRoot = node.generation === 0;
            const hasMissingParent = Boolean(
              node.parent_evidence_id &&
                (missingParentIds.includes(node.parent_evidence_id) ||
                  !layout.positions.has(node.parent_evidence_id))
            );
            return (
              <g
                key={node.id}
                transform={`translate(${pos.x}, ${pos.y})`}
                onClick={() => onSelectNode(node)}
                style={{ cursor: "pointer" }}
              >
                <rect
                  width={layout.nodeWidth}
                  height={layout.nodeHeight}
                  rx={10}
                  fill={isSelected ? (isLight ? "#e0f2fe" : "#0f253d") : isLight ? "#ffffff" : "#0b1424"}
                  stroke={hasMissingParent ? "#f59e0b" : isSelected ? "#0891b2" : isRoot ? "#0d9488" : isLight ? "#cbd5e1" : "#1e3a5f"}
                  strokeDasharray={hasMissingParent ? "5 3" : undefined}
                  strokeWidth={isSelected || hasMissingParent ? 2 : 1.25}
                />
                <text x={12} y={22} fill={hasMissingParent ? "#d97706" : isRoot ? (isLight ? "#0f766e" : "#5eead4") : isLight ? "#0369a1" : "#38bdf8"} fontSize="11" fontWeight="600" fontFamily="Fira Code, monospace">
                  {node.evidence_code} • G{node.generation}{hasMissingParent ? " • ORPHAN" : ""}
                </text>
                <text x={12} y={42} fill={isLight ? "#0f172a" : "#f1f5f9"} fontSize="12" fontWeight="600">
                  {node.title.length > 26 ? `${node.title.slice(0, 25)}…` : node.title}
                </text>
                <text x={12} y={62} fill={isLight ? "#475569" : "#94a3b8"} fontSize="10">
                  {isRoot ? "Original Evidence" : `Op: ${node.derivation_operation || "Derivative"}`}
                </text>
                <text x={12} y={84} fill={isLight ? "#0e7490" : "#67e8f9"} fontSize="10" fontFamily="Fira Code, monospace">
                  SHA: {truncateHash(node.sha256_hash, 8, 8)}
                </text>
              </g>
            );
          })}
        </svg>
      </div>
    </div>
  );
}
