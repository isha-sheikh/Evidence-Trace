import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Maximize2, RotateCcw, ZoomIn, ZoomOut } from "lucide-react";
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
  const isNavy = theme === "dark";
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const pinchStartDistRef = useRef<number | null>(null);
  const pinchStartZoomRef = useRef<number>(1);
  const userAdjustedZoomRef = useRef(false);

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

  const fitToContainer = useCallback(() => {
    const el = scrollRef.current;
    if (!el) return;
    const availWidth = Math.max(240, el.clientWidth - 32);
    const nextZoom = Math.min(1, Math.max(0.45, +(availWidth / layout.width).toFixed(2)));
    setZoom(nextZoom);
  }, [layout.width]);

  useEffect(() => {
    const el = scrollRef.current;
    if (!el || userAdjustedZoomRef.current) return;
    if (el.clientWidth < layout.width) {
      fitToContainer();
    }
  }, [fitToContainer, layout.width]);

  const handleTouchStart = (e: React.TouchEvent<HTMLDivElement>) => {
    if (e.touches.length === 2) {
      const dx = e.touches[0].clientX - e.touches[1].clientX;
      const dy = e.touches[0].clientY - e.touches[1].clientY;
      pinchStartDistRef.current = Math.hypot(dx, dy);
      pinchStartZoomRef.current = zoom;
    }
  };

  const handleTouchMove = (e: React.TouchEvent<HTMLDivElement>) => {
    if (e.touches.length === 2 && pinchStartDistRef.current) {
      const dx = e.touches[0].clientX - e.touches[1].clientX;
      const dy = e.touches[0].clientY - e.touches[1].clientY;
      const dist = Math.hypot(dx, dy);
      const ratio = dist / pinchStartDistRef.current;
      userAdjustedZoomRef.current = true;
      setZoom(Math.min(1.8, Math.max(0.45, +(pinchStartZoomRef.current * ratio).toFixed(2))));
    }
  };

  const handleTouchEnd = (e: React.TouchEvent<HTMLDivElement>) => {
    if (e.touches.length < 2) {
      pinchStartDistRef.current = null;
    }
  };

  return (
    <div className="rounded-xl border border-[#C6D0DB] bg-[#F6F8FB] dark:border-[#9CB6D0]/25 dark:bg-[#14243D] overflow-hidden shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#C6D0DB] px-3 sm:px-4 py-2.5 bg-[#EAF0F6]/80 dark:border-[#9CB6D0]/20 dark:bg-[#172C4B]">
        <div className="min-w-0">
          <div className="text-xs font-semibold text-[#171717] dark:text-white">
            Interactive Provenance DAG ({nodes.length} artifact{nodes.length === 1 ? "" : "s"}, {edges.length} edge{edges.length === 1 ? "" : "s"})
          </div>
          <div className="text-[10px] text-[#404040] dark:text-[#C6D0DB] sm:hidden">
            Swipe to pan • Pinch to zoom • Tap artifact or chip below
          </div>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => {
              userAdjustedZoomRef.current = true;
              setZoom((z) => Math.max(0.45, +(z - 0.15).toFixed(2)));
            }}
            className="cursor-pointer rounded border border-[#C6D0DB] bg-white p-2 sm:p-1.5 text-[#171717] hover:border-[#172C4B] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#EAF0F6]"
            title="Zoom out"
            aria-label="Zoom out graph"
          >
            <ZoomOut className="h-3.5 w-3.5" />
          </button>
          <span className="w-11 text-center font-mono text-xs text-[#333333] dark:text-[#C6D0DB]">
            {Math.round(zoom * 100)}%
          </span>
          <button
            type="button"
            onClick={() => {
              userAdjustedZoomRef.current = true;
              setZoom((z) => Math.min(1.8, +(z + 0.15).toFixed(2)));
            }}
            className="cursor-pointer rounded border border-[#C6D0DB] bg-white p-2 sm:p-1.5 text-[#171717] hover:border-[#172C4B] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#EAF0F6]"
            title="Zoom in"
            aria-label="Zoom in graph"
          >
            <ZoomIn className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => {
              userAdjustedZoomRef.current = true;
              fitToContainer();
            }}
            className="cursor-pointer rounded border border-[#C6D0DB] bg-white p-2 sm:p-1.5 text-[#171717] hover:border-[#172C4B] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#EAF0F6]"
            title="Fit graph to screen width"
            aria-label="Fit graph to width"
          >
            <Maximize2 className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => {
              userAdjustedZoomRef.current = true;
              setZoom(1);
            }}
            className="cursor-pointer rounded border border-[#C6D0DB] bg-white p-2 sm:p-1.5 text-[#171717] hover:border-[#172C4B] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#EAF0F6]"
            title="Reset zoom to 100%"
            aria-label="Reset zoom"
          >
            <RotateCcw className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      <div
        ref={scrollRef}
        onTouchStart={handleTouchStart}
        onTouchMove={handleTouchMove}
        onTouchEnd={handleTouchEnd}
        className="overflow-auto overscroll-contain touch-pan-x touch-pan-y p-3 sm:p-4 max-h-[460px] sm:max-h-[540px]"
      >
        <svg
          width={layout.width * zoom}
          height={layout.height * zoom}
          viewBox={`0 0 ${layout.width} ${layout.height}`}
          className="block"
        >
          <defs>
            <marker id="arrow-navy" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
              <path d="M0,0 L8,4 L0,8 Z" fill={isNavy ? "#9CB6D0" : "#172C4B"} />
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
                <path
                  d={pathD}
                  fill="none"
                  stroke={isNavy ? "#9CB6D0" : "#243E60"}
                  strokeWidth={2}
                  markerEnd="url(#arrow-navy)"
                />
                <rect
                  x={mx - 58}
                  y={(y1 + y2) / 2 - 12}
                  width={116}
                  height={20}
                  rx={6}
                  fill={isNavy ? "#172C4B" : "#FFFFFF"}
                  stroke={isNavy ? "#9CB6D0" : "#C6D0DB"}
                />
                <text
                  x={mx}
                  y={(y1 + y2) / 2 + 2}
                  textAnchor="middle"
                  fill={isNavy ? "#EAF0F6" : "#171717"}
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
                  fill={
                    isSelected
                      ? isNavy
                        ? "#243E60"
                        : "#EAF0F6"
                      : isNavy
                        ? "#172C4B"
                        : "#FFFFFF"
                  }
                  stroke={
                    hasMissingParent
                      ? "#B99A63"
                      : isSelected
                        ? "#B99A63"
                        : isRoot
                          ? isNavy
                            ? "#9CB6D0"
                            : "#172C4B"
                          : isNavy
                            ? "#243E60"
                            : "#C6D0DB"
                  }
                  strokeDasharray={hasMissingParent ? "5 3" : undefined}
                  strokeWidth={isSelected || hasMissingParent || isRoot ? 2 : 1.25}
                />
                <text
                  x={12}
                  y={22}
                  fill={hasMissingParent ? (isNavy ? "#B99A63" : "#7A5E2E") : isNavy ? "#9CB6D0" : "#202020"}
                  fontSize="11"
                  fontWeight="600"
                  fontFamily="Fira Code, monospace"
                >
                  {node.evidence_code} • G{node.generation}
                  {hasMissingParent ? " • ORPHAN" : ""}
                </text>
                <text x={12} y={42} fill={isNavy ? "#FFFFFF" : "#171717"} fontSize="12" fontWeight="600">
                  {node.title.length > 26 ? `${node.title.slice(0, 25)}…` : node.title}
                </text>
                <text x={12} y={62} fill={isNavy ? "#CBD5E1" : "#404040"} fontSize="10">
                  {isRoot ? "Original Evidence" : `Op: ${node.derivation_operation || "Derivative"}`}
                </text>
                <text
                  x={12}
                  y={84}
                  fill={isNavy ? "#E9D7B5" : "#171717"}
                  fontSize="10"
                  fontFamily="Fira Code, monospace"
                >
                  SHA: {truncateHash(node.sha256_hash, 8, 8)}
                </text>
              </g>
            );
          })}
        </svg>
      </div>

      {nodes.length > 0 && (
        <div className="sm:hidden border-t border-[#C6D0DB] bg-[#EAF0F6]/80 dark:border-[#9CB6D0]/20 dark:bg-[#172C4B] px-3 py-2.5 space-y-1.5">
          <div className="text-[10px] font-semibold uppercase tracking-wider text-[#333333] dark:text-[#C6D0DB]">
            Quick Artifact Tap Selector
          </div>
          <div className="flex flex-wrap gap-1.5">
            {nodes.map((node) => {
              const active = selectedId === node.id;
              return (
                <button
                  key={`chip-${node.id}`}
                  type="button"
                  onClick={() => onSelectNode(node)}
                  className={`cursor-pointer rounded-md border px-2.5 py-1.5 font-mono text-[11px] transition ${
                    active
                      ? "border-[#B99A63] bg-[#172C4B] text-white font-semibold"
                      : "border-[#C6D0DB] bg-white text-[#202020] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#EAF0F6]"
                  }`}
                >
                  {node.evidence_code} • G{node.generation}
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
