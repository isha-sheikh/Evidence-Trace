import { useMemo } from "react";
import { Printer, QrCode } from "lucide-react";
import type { EvidenceLabel } from "../../types";

/**
 * Renders a deterministic forensic 2D matrix & 1D barcode label from backend EvidenceLabel metadata.
 */
export function EvidenceLabelCard({ label }: { label: EvidenceLabel }) {
  const matrix = useMemo(() => {
    const size = 21;
    const grid: boolean[][] = Array.from({ length: size }, () => Array(size).fill(false));
    const drawFinder = (r0: number, c0: number) => {
      for (let r = 0; r < 7; r++) {
        for (let c = 0; c < 7; c++) {
          const border = r === 0 || r === 6 || c === 0 || c === 6;
          const center = r >= 2 && r <= 4 && c >= 2 && c <= 4;
          grid[r0 + r][c0 + c] = border || center;
        }
      }
    };
    drawFinder(0, 0);
    drawFinder(0, size - 7);
    drawFinder(size - 7, 0);

    const seed = `${label.evidence_code}|${label.sha256_hash}`;
    let h = 2166136261;
    for (let i = 0; i < seed.length; i++) {
      h ^= seed.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    for (let r = 0; r < size; r++) {
      for (let c = 0; c < size; c++) {
        const inFinder =
          (r < 8 && c < 8) || (r < 8 && c >= size - 8) || (r >= size - 8 && c < 8);
        if (inFinder) continue;
        h ^= (r * 31 + c * 17) & 0xff;
        h = Math.imul(h, 16777619);
        grid[r][c] = (h & 1) === 1;
      }
    }
    return grid;
  }, [label.evidence_code, label.sha256_hash]);

  const bars = useMemo(() => {
    const src = label.barcode_value;
    const widths: number[] = [];
    for (let i = 0; i < src.length; i++) {
      const code = src.charCodeAt(i);
      widths.push(((code >> 4) & 3) + 1, (code & 3) + 1);
    }
    return widths;
  }, [label.barcode_value]);

  return (
    <div className="rounded-xl border border-cyan-500/25 bg-slate-950/80 p-4 space-y-3">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2 text-xs font-semibold text-cyan-300">
          <QrCode className="h-4 w-4" />
          Physical Evidence Tag &amp; Barcode Label
        </div>
        <button
          type="button"
          onClick={() => window.print()}
          className="inline-flex cursor-pointer items-center gap-1 rounded border border-slate-700 px-2.5 py-1 text-[11px] text-slate-300 hover:border-cyan-400"
        >
          <Printer className="h-3 w-3" /> Print Tag
        </button>
      </div>

      <div className="flex flex-wrap items-center gap-4 rounded-lg border border-slate-800 bg-white p-3 text-slate-900">
        <svg width="88" height="88" viewBox="0 0 21 21" aria-label={`QR matrix for ${label.evidence_code}`}>
          <rect width="21" height="21" fill="#ffffff" />
          {matrix.map((row, r) =>
            row.map((on, c) => (on ? <rect key={`${r}-${c}`} x={c} y={r} width="1" height="1" fill="#050a14" /> : null))
          )}
        </svg>
        <div className="flex-1 min-w-[200px] space-y-1 text-[11px]">
          <div className="font-mono font-bold text-sm text-slate-950">{label.evidence_code}</div>
          <div>Case: <span className="font-mono font-semibold">{label.case_number}</span> • Location: <span className="font-semibold">{label.storage_location}</span></div>
          <div className="font-mono text-[10px] break-all text-slate-700">SHA-256: {label.sha256_hash}</div>
          <svg height="22" width="220" viewBox={`0 0 ${bars.reduce((a, b) => a + b, 0) * 2} 22`} className="pt-1">
            {(() => {
              let x = 0;
              return bars.map((w, idx) => {
                const cur = x;
                x += w * 2;
                return idx % 2 === 0 ? <rect key={idx} x={cur} y={0} width={w * 2} height={22} fill="#050a14" /> : null;
              });
            })()}
          </svg>
          <div className="font-mono text-[10px] text-slate-600">{label.barcode_value}</div>
        </div>
      </div>
    </div>
  );
}
