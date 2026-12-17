"""Zero-dependency pure-Python PDF 1.4 generator for forensic provenance & audit certificates."""

from __future__ import annotations

import textwrap
from dataclasses import dataclass, field

DISCLAIMER_TEXT = (
    "This report summarizes events recorded by the EvidenceTrace system. "
    "It does not independently establish the authenticity of evidence or prove that no unrecorded changes occurred."
)

PAGE_WIDTH = 612  # US Letter width in points
PAGE_HEIGHT = 792  # US Letter height in points
MARGIN_X = 44
TOP_Y = 748
BOTTOM_Y = 60


def _pdf_safe_text(text: str) -> str:
    """Normalize text to printable WinAnsi ASCII-safe characters and escape PDF literal delimiters."""
    replacements = {
        "\u2192": "->",
        "\u2022": "*",
        "\u2014": "-",
        "\u2013": "-",
        "\u2026": "...",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u00a0": " ",
        "\r": " ",
        "\n": " ",
        "\t": " ",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    cleaned = "".join(ch if 32 <= ord(ch) <= 126 else "?" for ch in text)
    return cleaned.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


@dataclass
class PdfSection:
    heading: str
    kv_rows: list[tuple[str, str]] = field(default_factory=list)
    paragraphs: list[str] = field(default_factory=list)
    items: list[list[str]] = field(default_factory=list)


class ForensicPdfBuilder:
    """Builds multi-page Letter PDF documents using built-in PDF Helvetica & Courier fonts."""

    def __init__(
        self,
        *,
        report_id: str,
        title: str,
        subtitle: str,
        generated_at: str,
        generated_by: str,
        timezone_label: str = "UTC (UTC+00:00)",
    ) -> None:
        self.report_id = report_id
        self.title = title
        self.subtitle = subtitle
        self.generated_at = generated_at
        self.generated_by = generated_by
        self.timezone_label = timezone_label
        self._pages: list[list[str]] = []
        self._cur: list[str] = []
        self._y = TOP_Y
        self._start_new_page(first=True)

    def _start_new_page(self, *, first: bool = False) -> None:
        if self._cur:
            self._pages.append(self._cur)
        self._cur = []
        # Header banner
        banner_h = 62 if first else 34
        banner_y = PAGE_HEIGHT - banner_h
        self._cur.append(f"0.03 0.08 0.16 rg 0 {banner_y} {PAGE_WIDTH} {banner_h} re f")
        self._cur.append(f"0.13 0.83 0.93 RG 1.5 w 0 {banner_y} m {PAGE_WIDTH} {banner_y} l S")
        if first:
            self._cur.append("1 1 1 rg BT /F2 14 Tf 44 766 Td (EVIDENCETRACE // DIGITAL FORENSIC REPORT) Tj ET")
            self._cur.append(
                f"0.40 0.91 0.98 rg BT /F2 10 Tf 44 750 Td ({_pdf_safe_text(self.title)}) Tj ET"
            )
            self._cur.append(
                f"0.78 0.85 0.93 rg BT /F1 8.5 Tf 44 737 Td ({_pdf_safe_text(self.subtitle)}) Tj ET"
            )
            self._y = 712
            # Metadata strip
            self._cur.append("0.94 0.97 0.99 rg 44 652 524 54 re f")
            self._cur.append("0.78 0.86 0.92 RG 0.8 w 44 652 524 54 re S")
            self._cur.append(
                f"0.07 0.12 0.22 rg BT /F2 8.5 Tf 52 693 Td (Report ID: {_pdf_safe_text(self.report_id)}) Tj ET"
            )
            self._cur.append(
                f"0.07 0.12 0.22 rg BT /F1 8.5 Tf 245 693 Td (Generated: {_pdf_safe_text(self.generated_at)}) Tj ET"
            )
            self._cur.append(
                f"0.20 0.28 0.38 rg BT /F1 8.5 Tf 52 677 Td (Prepared By: {_pdf_safe_text(self.generated_by)}) Tj ET"
            )
            self._cur.append(
                f"0.20 0.28 0.38 rg BT /F1 8.5 Tf 52 661 Td (Display Timezone: {_pdf_safe_text(self.timezone_label)} | Stored Records: UTC) Tj ET"
            )
            self._y = 636
        else:
            self._cur.append(
                f"0.40 0.91 0.98 rg BT /F2 9.5 Tf 44 771 Td (EVIDENCETRACE // {_pdf_safe_text(self.title)} [{_pdf_safe_text(self.report_id)}]) Tj ET"
            )
            self._y = 736

    def _ensure_space(self, needed: float) -> None:
        if self._y - needed < BOTTOM_Y:
            self._start_new_page(first=False)

    def _draw_text_line(self, x: float, text: str, *, font: str = "F1", size: float = 9.0, rgb: str = "0.10 0.14 0.20", leading: float = 12.5) -> None:
        self._ensure_space(leading)
        self._cur.append(f"{rgb} rg BT /{font} {size} Tf {x:.1f} {self._y:.1f} Td ({_pdf_safe_text(text)}) Tj ET")
        self._y -= leading

    def add_section(self, section: PdfSection) -> None:
        self._ensure_space(34)
        self._y -= 6
        # Section bar
        self._cur.append(f"0.91 0.96 0.98 rg {MARGIN_X} {self._y - 4:.1f} 524 18 re f")
        self._cur.append(f"0.05 0.56 0.68 rg {MARGIN_X} {self._y - 4:.1f} 3 18 re f")
        self._cur.append(
            f"0.05 0.20 0.32 rg BT /F2 10 Tf {MARGIN_X + 9:.1f} {self._y + 1:.1f} Td ({_pdf_safe_text(section.heading)}) Tj ET"
        )
        self._y -= 18

        for label, value in section.kv_rows:
            wrapped = textwrap.wrap(value or "-", width=76) or ["-"]
            for idx, line in enumerate(wrapped):
                prefix = f"{label}: " if idx == 0 else " " * (len(label) + 2)
                use_mono = any(k in label.upper() for k in ("SHA", "HASH", "TX", "ID", "CODE"))
                if idx == 0:
                    self._ensure_space(13)
                    self._cur.append(
                        f"0.28 0.35 0.44 rg BT /F2 8.5 Tf {MARGIN_X + 4:.1f} {self._y:.1f} Td ({_pdf_safe_text(label + ':')}) Tj ET"
                    )
                    font_name = "F3" if use_mono else "F1"
                    val_x = MARGIN_X + 148
                    if len(wrapped) == 1:
                        self._cur.append(
                            f"0.08 0.12 0.18 rg BT /{font_name} 8.5 Tf {val_x:.1f} {self._y:.1f} Td ({_pdf_safe_text(line)}) Tj ET"
                        )
                        self._y -= 12.5
                    else:
                        self._cur.append(
                            f"0.08 0.12 0.18 rg BT /{font_name} 8.5 Tf {val_x:.1f} {self._y:.1f} Td ({_pdf_safe_text(line)}) Tj ET"
                        )
                        self._y -= 12.0
                else:
                    self._draw_text_line(MARGIN_X + 148, line, font="F3" if use_mono else "F1", size=8.5, leading=12.0)
            _ = prefix  # keeps logical structure clear

        for para in section.paragraphs:
            for line in textwrap.wrap(para, width=96) or [""]:
                self._draw_text_line(MARGIN_X + 4, line, font="F1", size=8.8, leading=12.0)
            self._y -= 3

        for item_lines in section.items:
            est_lines = sum(max(1, len(textwrap.wrap(ln, width=88))) for ln in item_lines)
            self._ensure_space(min(90, 12 + est_lines * 11.5))
            start_y = self._y + 8
            self._y -= 2
            for line_idx, raw_line in enumerate(item_lines):
                use_mono = "SHA-256:" in raw_line or "Hash:" in raw_line or "TX:" in raw_line or "Parent:" in raw_line
                wrapped = textwrap.wrap(raw_line, width=84 if use_mono else 92) or [""]
                for w_idx, wline in enumerate(wrapped):
                    font_name = "F2" if (line_idx == 0 and w_idx == 0) else ("F3" if use_mono else "F1")
                    color = "0.05 0.22 0.34" if (line_idx == 0 and w_idx == 0) else "0.14 0.18 0.24"
                    self._draw_text_line(MARGIN_X + 10, wline, font=font_name, size=8.3, rgb=color, leading=11.2)
            # Subtle separator rule
            self._cur.append(f"0.84 0.88 0.92 RG 0.5 w {MARGIN_X + 4} {self._y + 3:.1f} m {PAGE_WIDTH - MARGIN_X} {self._y + 3:.1f} l S")
            _ = start_y
            self._y -= 5

        if not section.kv_rows and not section.paragraphs and not section.items:
            self._draw_text_line(MARGIN_X + 6, "No records found in scope.", font="F1", size=8.5, rgb="0.40 0.46 0.54")

    def add_disclaimer_box(self, disclaimer: str = DISCLAIMER_TEXT) -> None:
        wrapped = textwrap.wrap(disclaimer, width=92)
        box_h = 26 + len(wrapped) * 12
        self._ensure_space(box_h + 12)
        self._y -= 8
        box_bottom = self._y - box_h
        self._cur.append(f"0.99 0.96 0.90 rg {MARGIN_X} {box_bottom:.1f} 524 {box_h} re f")
        self._cur.append(f"0.85 0.55 0.12 RG 1 w {MARGIN_X} {box_bottom:.1f} 524 {box_h} re S")
        self._cur.append(
            f"0.58 0.32 0.04 rg BT /F2 8.5 Tf {MARGIN_X + 10} {self._y - 14:.1f} Td (FORENSIC EVIDENTIARY DISCLAIMER) Tj ET"
        )
        cur_y = self._y - 28
        for line in wrapped:
            self._cur.append(
                f"0.22 0.18 0.12 rg BT /F1 8.5 Tf {MARGIN_X + 10} {cur_y:.1f} Td ({_pdf_safe_text(line)}) Tj ET"
            )
            cur_y -= 12
        self._y = box_bottom - 10

    def build_bytes(self) -> bytes:
        pages = list(self._pages)
        if self._cur:
            pages.append(self._cur)
        total_pages = len(pages)

        # Finalize footers on every page
        final_streams: list[bytes] = []
        for idx, ops in enumerate(pages, start=1):
            footer = [
                f"0.78 0.83 0.88 RG 0.6 w {MARGIN_X} 42 m {PAGE_WIDTH - MARGIN_X} 42 l S",
                f"0.42 0.48 0.56 rg BT /F1 7.8 Tf {MARGIN_X} 29 Td (EvidenceTrace System-Generated Forensic Record | Report {_pdf_safe_text(self.report_id)}) Tj ET",
                f"0.42 0.48 0.56 rg BT /F1 7.8 Tf 508 29 Td (Page {idx} of {total_pages}) Tj ET",
            ]
            stream_str = "\n".join(ops + footer) + "\n"
            final_streams.append(stream_str.encode("latin-1"))

        # Object numbering:
        # 1: Catalog, 2: Pages, 3: Helvetica (F1), 4: Helvetica-Bold (F2), 5: Courier (F3)
        # Page i -> PageObj = 6 + 2*i, ContentObj = 7 + 2*i
        objects: list[bytes] = []
        page_obj_ids = [6 + 2 * i for i in range(total_pages)]
        kids_ref = " ".join(f"{pid} 0 R" for pid in page_obj_ids)

        objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
        objects.append(f"<< /Type /Pages /Kids [ {kids_ref} ] /Count {total_pages} >>".encode("ascii"))
        objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
        objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
        objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>")

        for i, stream_bytes in enumerate(final_streams):
            page_id = 6 + 2 * i
            content_id = 7 + 2 * i
            _ = page_id
            page_dict = (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_WIDTH} {PAGE_HEIGHT}] "
                f"/Resources << /Font << /F1 3 0 R /F2 4 0 R /F3 5 0 R >> >> "
                f"/Contents {content_id} 0 R >>"
            ).encode("ascii")
            content_obj = (
                f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
                + stream_bytes
                + b"endstream"
            )
            objects.append(page_dict)
            objects.append(content_obj)

        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets: list[int] = [0]
        for obj_num, obj_body in enumerate(objects, start=1):
            offsets.append(len(out))
            out.extend(f"{obj_num} 0 obj\n".encode("ascii"))
            out.extend(obj_body)
            out.extend(b"\nendobj\n")

        xref_offset = len(out)
        out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
        out.extend(b"0000000000 65535 f \n")
        for off in offsets[1:]:
            out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
        out.extend(
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode("ascii")
        )
        return bytes(out)
