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
    <div className="rounded-xl border border-[#C6D0DB] bg-[#F6F8FB] dark:border-[#9CB6D0]/25 dark:bg-[#1D3453]/80 p-3.5 sm:p-4 space-y-3 min-w-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs font-semibold text-[#171717] dark:text-[#EAF0F6]">
          <QrCode className="h-4 w-4 text-[#333333] dark:text-[#B99A63]" />
          Physical Evidence Tag &amp; Barcode Label
        </div>
        <button
          type="button"
          onClick={() => window.print()}
          className="inline-flex cursor-pointer items-center gap-1 rounded border border-[#C6D0DB] bg-white px-2.5 py-1 text-[11px] font-medium text-[#171717] hover:border-[#172C4B] dark:border-[#9CB6D0]/30 dark:bg-[#14243D] dark:text-[#EAF0F6]"
        >
          <Printer className="h-3 w-3" /> Print Tag
        </button>
      </div>

      <div className="flex flex-col sm:flex-row sm:flex-wrap items-start sm:items-center gap-4 rounded-lg border border-[#C6D0DB] bg-white p-3 text-[#171717]">
        <svg width="88" height="88" viewBox="0 0 21 21" className="shrink-0" aria-label={`QR matrix for ${label.evidence_code}`}>
          <rect width="21" height="21" fill="#ffffff" />
          {matrix.map((row, r) =>
            row.map((on, c) => (on ? <rect key={`${r}-${c}`} x={c} y={r} width="1" height="1" fill="#050a14" /> : null))
          )}
        </svg>
        <div className="w-full sm:flex-1 min-w-0 sm:min-w-[200px] space-y-1 text-[11px]">
          <div className="font-mono font-bold text-sm text-[#202020] break-all">{label.evidence_code}</div>
          <div className="break-words text-[#333333]">Case: <span className="font-mono font-semibold text-[#171717]">{label.case_number}</span> • Location: <span className="font-semibold text-[#404040]">{label.storage_location}</span></div>
          <div className="font-mono text-[10px] break-all text-[#171717]">SHA-256: {label.sha256_hash}</div>
          <svg height="22" viewBox={`0 0 ${bars.reduce((a, b) => a + b, 0) * 2} 22`} className="pt-1 w-full max-w-[220px] h-[22px]">
            {(() => {
              let x = 0;
              return bars.map((w, idx) => {
                const cur = x;
                x += w * 2;
                return idx % 2 === 0 ? <rect key={idx} x={cur} y={0} width={w * 2} height={22} fill="#050a14" /> : null;
              });
            })()}
          </svg>
          <div className="font-mono text-[10px] break-all text-[#404040]">{label.barcode_value}</div>
        </div>
      </div>
    </div>
  );
}
