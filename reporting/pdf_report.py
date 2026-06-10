"""
PDF report generation — no Qt imports.

Public API:
    generate_pdf(filepath, *, machine_name, operator_name, department_name,
                 starshot_type, radius_mm, passed, annotated_image_bytes,
                 zoom_image_bytes, analysis_date) -> None
"""

from __future__ import annotations

from io import BytesIO
from datetime import datetime
from typing import Optional

from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.lib.colors import HexColor, black, white
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.lib.utils import ImageReader

# ── Colour palette ──────────────────────────────────────────────────────────
_HEADER_BG    = HexColor("#1a3a5c")
_PASS_COLOR   = HexColor("#1a7f37")
_FAIL_COLOR   = HexColor("#c0392b")
_PANEL_BG     = HexColor("#f4f6f9")
_DESC_BG      = HexColor("#eef2f7")
_SIG_BG       = HexColor("#f9f0e6")
_BORDER       = HexColor("#c8cdd5")
_SIG_BORDER   = HexColor("#c8a882")
_LABEL_COLOR  = HexColor("#4a5568")
_VALUE_COLOR  = HexColor("#1a202c")
_FOOT_COLOR   = HexColor("#9aa3af")
_SIG_ACCENT   = HexColor("#7b5a2e")

TOLERANCE_MM: float = 1.0
PAGE_W, PAGE_H = letter
MARGIN = 0.55 * inch

# ── Per-type test descriptions ───────────────────────────────────────────────
_STARSHOT_INFO: dict[str, tuple[str, str]] = {
    "Collimator Y-Jaw": (
        "Evaluates coincidence of the radiation isocenter with the collimator mechanical "
        "rotation axis. Beams are delivered at multiple collimator angles using a Y-jaw defined "
        "field to produce the starshot pattern on radiographic film.",
        "TG-142 Table II (Monthly) — Coincidence of radiation and mechanical isocenter: "
        "≤ 1.0 mm radius (collimator rotation).",
    ),
    "Collimator MLC": (
        "Evaluates coincidence of the radiation isocenter with the collimator mechanical rotation "
        "axis using MLC-defined fields, providing a clinically representative assessment of "
        "collimator isocentricity.",
        "TG-142 Table II (Monthly) — Coincidence of radiation and mechanical isocenter: "
        "≤ 1.0 mm radius (collimator rotation, MLC field).",
    ),
    "Couch Y-Jaw": (
        "Evaluates coincidence of the radiation isocenter with the treatment couch rotation axis. "
        "Beams are delivered at multiple couch kick angles using a Y-jaw defined field to produce "
        "the starshot pattern on radiographic film.",
        "TG-142 Table II (Monthly) — Coincidence of radiation and mechanical isocenter: "
        "≤ 1.0 mm radius (couch rotation).",
    ),
    "Couch MLC": (
        "Evaluates coincidence of the radiation isocenter with the treatment couch rotation axis "
        "using MLC-defined fields, providing a clinically representative assessment of couch "
        "isocentricity during rotational motion.",
        "TG-142 Table II (Monthly) — Coincidence of radiation and mechanical isocenter: "
        "≤ 1.0 mm radius (couch rotation, MLC field).",
    ),
    "Gantry Y-Jaw": (
        "Evaluates coincidence of the radiation isocenter with the gantry mechanical rotation "
        "axis. Beams are delivered at multiple gantry angles using a Y-jaw defined field to "
        "produce the characteristic starshot pattern on radiographic film.",
        "TG-142 Table II (Monthly) — Coincidence of radiation and mechanical isocenter: "
        "≤ 1.0 mm radius (gantry rotation).",
    ),
    "Gantry MLC": (
        "Evaluates coincidence of the radiation isocenter with the gantry mechanical rotation "
        "axis using MLC-defined fields, providing a clinically representative assessment of "
        "gantry isocentricity during arc delivery.",
        "TG-142 Table II (Monthly) — Coincidence of radiation and mechanical isocenter: "
        "≤ 1.0 mm radius (gantry rotation, MLC field).",
    ),
}

_TG142_CITATION = (
    "Reference: Klein EE, Hanley J, Bayouth J, et al. Task Group 142 report: "
    "Quality assurance of medical accelerators. Med Phys. 2009;36(9):4197–4212."
)


# ── Helpers ──────────────────────────────────────────────────────────────────

def _hline(c, y: float, x1: float = MARGIN, x2: float = PAGE_W - MARGIN,
           color=_BORDER, width: float = 0.4) -> None:
    c.setStrokeColor(color)
    c.setLineWidth(width)
    c.line(x1, y, x2, y)


def _label_value(c, label: str, value: str,
                 x: float, y: float, label_w: float = 110,
                 value_color=_VALUE_COLOR, max_val_w: float = None) -> None:
    c.setFont("Helvetica-Bold", 9)
    c.setFillColor(_LABEL_COLOR)
    c.drawString(x, y, label + ":")
    # Auto-shrink font if value is too wide for its column
    val_size = 9.0
    val_str  = str(value)
    if max_val_w is not None:
        while val_size > 6.0 and c.stringWidth(val_str, "Helvetica", val_size) > max_val_w:
            val_size -= 0.25
    c.setFont("Helvetica", val_size)
    c.setFillColor(value_color)
    c.drawString(x + label_w, y, val_str)


def _draw_wrapped(c, text: str, x: float, y: float,
                  max_w: float, font: str, size: float,
                  line_gap: float) -> float:
    """Draw word-wrapped text; returns the y position after the last line."""
    c.setFont(font, size)
    words = text.split()
    line  = ""
    for word in words:
        candidate = (line + " " + word).strip()
        if c.stringWidth(candidate, font, size) <= max_w:
            line = candidate
        else:
            c.drawString(x, y, line)
            y   -= line_gap
            line = word
    if line:
        c.drawString(x, y, line)
        y -= line_gap
    return y


def _panel_natural_height(img_bytes: bytes, max_w: float, max_h: float) -> float:
    """Return the rendered height (pts) of img_bytes when naturally fit within the panel."""
    caption_h = 0.18 * inch
    avail_h   = max_h - caption_h - 0.06 * inch
    reader = ImageReader(BytesIO(img_bytes))
    iw, ih = reader.getSize()
    if iw <= 0 or ih <= 0:
        return avail_h
    return ih * min(max_w / iw, avail_h / ih)


def _draw_image_panel(c, img_bytes: bytes,
                      x: float, y_top: float,
                      max_w: float, max_h: float,
                      label: str,
                      fixed_height: float = None) -> None:
    """Draw a captioned image panel, centred within the bounding box.
    Pass fixed_height (pts) to force both side-by-side panels to the same height."""
    caption_h = 0.18 * inch
    avail_h   = max_h - caption_h - 0.06 * inch

    reader = ImageReader(BytesIO(img_bytes))
    iw, ih = reader.getSize()
    if iw <= 0 or ih <= 0:
        return

    if fixed_height is not None:
        # Scale to the target height, but never exceed panel width
        scale = min(fixed_height / ih, max_w / iw)
    else:
        scale = min(max_w / iw, avail_h / ih)

    draw_w = iw * scale
    draw_h = ih * scale
    draw_x = x + (max_w - draw_w) / 2
    draw_y = y_top - caption_h - 0.04 * inch - draw_h

    c.setFont("Helvetica-Bold", 8)
    c.setFillColor(_LABEL_COLOR)
    c.drawCentredString(x + max_w / 2, y_top - caption_h + 0.04 * inch, label)

    c.setStrokeColor(_BORDER)
    c.setLineWidth(0.5)
    c.rect(draw_x - 1, draw_y - 1, draw_w + 2, draw_h + 2, fill=0, stroke=1)
    c.drawImage(reader, draw_x, draw_y, draw_w, draw_h)


def _line_count(c, text: str, font: str, size: float, max_w: float) -> int:
    """Count the number of wrapped lines the text will occupy."""
    words, line, n = text.split(), "", 1
    for w in words:
        cand = (line + " " + w).strip()
        if c.stringWidth(cand, font, size) > max_w:
            n += 1
            line = w
        else:
            line = cand
    return n


# ── Main entry point ──────────────────────────────────────────────────────────

def generate_pdf(
    filepath: str,
    *,
    machine_name: str,
    operator_name: str,
    department_name: str = "",
    starshot_type: str,
    radius_mm: float,
    passed: bool,
    annotated_image_bytes: bytes,
    zoom_image_bytes: Optional[bytes] = None,
    analysis_date: Optional[str] = None,
) -> None:
    """
    Render a one-page TG-142 starshot report to *filepath*.

    Layout (top to bottom):
        1. Header bar
        2. Info panel  — machine, operator, department, date, type, tolerance
        3. Result box  — PASS / FAIL + radius
        4. Description — test-specific text + TG-142 reference
        5. Images      — full scan overview (left) | isocenter detail (right)
        6. Signature   — electronic approval block
        7. Footer
    """
    if analysis_date is None:
        analysis_date = datetime.now().strftime("%Y-%m-%d")

    now_str      = datetime.now().strftime("%Y-%m-%d  %H:%M")
    result_color = _PASS_COLOR if passed else _FAIL_COLOR
    result_label = "PASS" if passed else "FAIL"

    desc_text, tol_text = _STARSHOT_INFO.get(
        starshot_type,
        (f"Starshot analysis for {starshot_type}.",
         "TG-142 Table II (Monthly) — Isocenter coincidence ≤ 1.0 mm radius."),
    )

    c = rl_canvas.Canvas(filepath, pagesize=letter)
    inner_w = PAGE_W - 2 * MARGIN

    # ── 1. Header ────────────────────────────────────────────────────────────
    hdr_h = 0.75 * inch
    c.setFillColor(_HEADER_BG)
    c.rect(0, PAGE_H - hdr_h, PAGE_W, hdr_h, fill=1, stroke=0)

    # Thin accent line at header bottom
    c.setFillColor(HexColor("#2a5a8c"))
    c.rect(0, PAGE_H - hdr_h, PAGE_W, 0.04 * inch, fill=1, stroke=0)

    c.setFillColor(white)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(MARGIN, PAGE_H - 0.37 * inch,
                 "StarShots  ·  TG-142 Starshot Analysis Report")
    c.setFont("Helvetica", 8)
    c.setFillColor(HexColor("#a8c4d8"))
    c.drawString(MARGIN, PAGE_H - 0.57 * inch,
                 "Medical Physics Quality Assurance  ·  Linear Accelerator")
    c.setFillColor(white)
    c.drawRightString(PAGE_W - MARGIN, PAGE_H - 0.57 * inch,
                      f"Generated: {now_str}")

    # ── 2. Info panel ────────────────────────────────────────────────────────
    panel_top = PAGE_H - hdr_h - 0.12 * inch
    panel_h   = 1.40 * inch
    panel_bot = panel_top - panel_h

    c.setFillColor(_PANEL_BG)
    c.setStrokeColor(_BORDER)
    c.setLineWidth(0.5)
    c.roundRect(MARGIN, panel_bot, inner_w, panel_h, 4, fill=1, stroke=1)

    col1 = MARGIN + 0.18 * inch
    col2 = PAGE_W / 2 + 0.10 * inch
    r1   = panel_top - 0.27 * inch
    r2   = r1 - 0.25 * inch
    r3   = r2 - 0.25 * inch
    r4   = r3 - 0.25 * inch

    # Max width for values in the left column — must not bleed into right column
    _left_val_max = (col2 - 0.15 * inch) - (col1 + 105)

    _label_value(c, "Machine Name",     machine_name,  col1, r1, label_w=105,
                 max_val_w=_left_val_max)
    _label_value(c, "Operator",         operator_name, col1, r2, label_w=105,
                 max_val_w=_left_val_max)
    _label_value(c, "Department",       department_name or "—",
                                                        col1, r3, label_w=105,
                 max_val_w=_left_val_max)
    _label_value(c, "Date of Analysis", analysis_date, col1, r4, label_w=105,
                 max_val_w=_left_val_max)

    _label_value(c, "Starshot Type",    starshot_type, col2, r1, label_w=100)
    _label_value(c, "Tolerance",
                 f"≤ {TOLERANCE_MM:.1f} mm radius  (TG-142 monthly)",
                 col2, r2, label_w=72)

    # Thin divider between left and right columns
    mid_x = PAGE_W / 2 + 0.02 * inch
    _hline(c, panel_top - 0.1 * inch,
           x1=mid_x, x2=mid_x,   # vertical line via degenerate hline not ideal
           color=_BORDER, width=0.0)   # skip — use rect instead
    c.setStrokeColor(_BORDER)
    c.setLineWidth(0.4)
    c.line(mid_x - 0.12 * inch, panel_top - 0.12 * inch,
           mid_x - 0.12 * inch, panel_bot  + 0.12 * inch)

    # ── 3. Result box ────────────────────────────────────────────────────────
    res_top = panel_bot - 0.13 * inch
    res_h   = 0.70 * inch
    res_bot = res_top - res_h

    c.setFillColor(result_color)
    c.roundRect(MARGIN, res_bot, inner_w, res_h, 5, fill=1, stroke=0)
    c.setFillColor(white)
    c.setFont("Helvetica-Bold", 26)
    c.drawCentredString(PAGE_W / 2, res_bot + 0.38 * inch, result_label)
    c.setFont("Helvetica", 10.5)
    c.drawCentredString(
        PAGE_W / 2, res_bot + 0.15 * inch,
        f"Diameter of Excursion:  {radius_mm * 2:.3f} mm  "
        f"(Radius r = {radius_mm:.3f} mm  |  Tolerance ≤ {TOLERANCE_MM:.1f} mm radius)",
    )

    # ── 4. Description panel ─────────────────────────────────────────────────
    desc_pad    = 0.12 * inch
    desc_top    = res_bot - 0.12 * inch
    desc_text_w = inner_w - 2 * desc_pad

    desc_lines = _line_count(c, desc_text,      "Helvetica",         8.5, desc_text_w)
    ref_lines  = _line_count(c, _TG142_CITATION,"Helvetica-Oblique", 7.5, desc_text_w)
    tol_lines  = _line_count(c, tol_text,       "Helvetica-Bold",    8.0, desc_text_w)

    line_h_desc = 0.135 * inch
    line_h_ref  = 0.120 * inch

    desc_h = (desc_pad
              + 0.145 * inch
              + desc_lines  * line_h_desc
              + 0.08  * inch
              + tol_lines   * line_h_ref
              + 0.06  * inch
              + ref_lines   * line_h_ref
              + desc_pad)

    desc_bot = desc_top - desc_h

    c.setFillColor(_DESC_BG)
    c.setStrokeColor(_BORDER)
    c.setLineWidth(0.5)
    c.roundRect(MARGIN, desc_bot, inner_w, desc_h, 4, fill=1, stroke=1)

    tx = MARGIN + desc_pad
    ty = desc_top - desc_pad

    c.setFont("Helvetica-Bold", 9)
    c.setFillColor(_LABEL_COLOR)
    c.drawString(tx, ty, f"Test Description  —  {starshot_type}")
    ty -= 0.145 * inch

    c.setFillColor(_VALUE_COLOR)
    ty = _draw_wrapped(c, desc_text, tx, ty, desc_text_w,
                       "Helvetica", 8.5, line_h_desc)
    ty -= 0.06 * inch

    c.setFillColor(_LABEL_COLOR)
    ty = _draw_wrapped(c, tol_text, tx, ty, desc_text_w,
                       "Helvetica-Bold", 8.0, line_h_ref)
    ty -= 0.04 * inch

    c.setFillColor(_FOOT_COLOR)
    _draw_wrapped(c, _TG142_CITATION, tx, ty, desc_text_w,
                  "Helvetica-Oblique", 7.5, line_h_ref)

    # ── 5. Image area ─────────────────────────────────────────────────────────
    # Reserve space at the bottom for signature block + footer
    sig_h        = 0.72 * inch
    sig_gap_top  = 0.10 * inch
    sig_gap_bot  = 0.08 * inch
    footer_line_y = 0.50 * inch
    img_bot = footer_line_y + sig_gap_bot + sig_h + sig_gap_top

    img_top  = desc_bot - 0.12 * inch
    avail_h  = img_top - img_bot
    gap      = 0.14 * inch

    if zoom_image_bytes:
        panel_w = (inner_w - gap) / 2
        left_x  = MARGIN
        right_x = MARGIN + panel_w + gap

        # Use the same rendered HEIGHT for both panels so they appear equal
        h_l = _panel_natural_height(annotated_image_bytes, panel_w, avail_h)
        h_r = _panel_natural_height(zoom_image_bytes,      panel_w, avail_h)
        target_h = min(h_l, h_r)

        _draw_image_panel(c, annotated_image_bytes,
                          left_x,  img_top, panel_w, avail_h,
                          "Full Scan Overview",
                          fixed_height=target_h)
        _draw_image_panel(c, zoom_image_bytes,
                          right_x, img_top, panel_w, avail_h,
                          "Isocenter Detail  (radius-of-excursion circle)",
                          fixed_height=target_h)
    else:
        _draw_image_panel(c, annotated_image_bytes,
                          MARGIN, img_top, inner_w, avail_h,
                          "Annotated Scan")

    # ── 6. Electronic signature block ─────────────────────────────────────────
    sig_top = img_bot - sig_gap_top
    sig_bot = sig_top - sig_h

    c.setFillColor(_SIG_BG)
    c.setStrokeColor(_SIG_BORDER)
    c.setLineWidth(0.6)
    c.roundRect(MARGIN, sig_bot, inner_w, sig_h, 4, fill=1, stroke=1)

    # Left accent bar
    c.setFillColor(_SIG_ACCENT)
    c.roundRect(MARGIN, sig_bot, 0.06 * inch, sig_h, 2, fill=1, stroke=0)

    sig_tx = MARGIN + 0.14 * inch
    sig_ty = sig_top - 0.14 * inch

    c.setFont("Helvetica-Bold", 8.5)
    c.setFillColor(_SIG_ACCENT)
    c.drawString(sig_tx, sig_ty, "Electronic Signature")
    sig_ty -= 0.02 * inch

    _hline(c, sig_ty,
           x1=MARGIN + 0.14 * inch,
           x2=PAGE_W - MARGIN - 0.06 * inch,
           color=_SIG_BORDER, width=0.4)
    sig_ty -= 0.16 * inch

    c.setFont("Helvetica-Oblique", 8)
    c.setFillColor(_LABEL_COLOR)
    c.drawString(sig_tx, sig_ty,
                 "This report has been electronically reviewed and approved "
                 "by the authorized medical physicist.")
    sig_ty -= 0.18 * inch

    # Reviewer name row
    c.setFont("Helvetica-Bold", 9)
    c.setFillColor(_VALUE_COLOR)
    c.drawString(sig_tx, sig_ty, operator_name)

    # Date right-aligned in same row
    date_text = f"Date:  {analysis_date}"
    c.setFont("Helvetica", 9)
    c.setFillColor(_LABEL_COLOR)
    c.drawRightString(PAGE_W - MARGIN - 0.10 * inch, sig_ty, date_text)
    sig_ty -= 0.17 * inch

    if department_name:
        c.setFont("Helvetica", 8.5)
        c.setFillColor(_LABEL_COLOR)
        c.drawString(sig_tx, sig_ty, f"Department:  {department_name}")

    # ── 7. Footer ─────────────────────────────────────────────────────────────
    _hline(c, footer_line_y)
    c.setFont("Helvetica", 7.5)
    c.setFillColor(_FOOT_COLOR)
    c.drawCentredString(
        PAGE_W / 2, 0.28 * inch,
        "StarShots Application  ·  TG-142 Linear Accelerator Quality Assurance  ·  Page 1 of 1",
    )

    c.save()
