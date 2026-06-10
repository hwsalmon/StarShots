"""
Magnified isocenter view — clean graphic overlay, no background image.
Auto-zooms so the radius-of-excursion circle fills ~50 % of the window.
"""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg

from PyQt6.QtWidgets import QDialog, QVBoxLayout, QLabel, QPushButton
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap

from analysis.starshot import StarshotResult

MIN_ZOOM_HALF_PX = 4      # never show less than ±4 image pixels (prevents single-pixel view)
MAX_ZOOM_HALF_MM = 20.0   # never show more than ±20 mm

# Denominations tried in descending order for the dynamic scale bar.
# Largest denomination that fits comfortably inside the half-view is used.
_SCALE_DENOMS_MM = [10.0, 5.0, 2.0, 1.0, 0.5, 0.2, 0.1, 0.05, 0.02, 0.01]


class IsocentreZoomDialog(QDialog):
    """
    Non-modal dialog showing the isocenter region at sub-mm resolution.
    No background image: spoke lines, MEC circle, and intersection dots on black.
    Zoom is auto-scaled so the radius-of-excursion circle fills ~50 % of view.
    """

    def __init__(self, gray: np.ndarray, result: StarshotResult,
                 parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Isocenter Zoom View")
        self.setWindowFlags(
            Qt.WindowType.Window |
            Qt.WindowType.WindowCloseButtonHint |
            Qt.WindowType.WindowMinMaxButtonsHint
        )
        self.resize(520, 580)

        self._gray   = gray
        self._result = result

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        root.addWidget(self._build_metrics_bar(result))

        self._gw   = pg.GraphicsLayoutWidget()
        self._gw.setBackground("#000000")
        self._plot = self._gw.addPlot(row=0, col=0)
        self._plot.hideAxis("left")
        self._plot.hideAxis("bottom")
        self._plot.setAspectLocked(True)
        self._plot.getViewBox().invertY(True)
        self._plot.setMenuEnabled(False)
        root.addWidget(self._gw, 1)

        btn = QPushButton("Close")
        btn.setFixedHeight(28)
        btn.clicked.connect(self.close)
        root.addWidget(btn)

        self._draw()

    # ── Metrics header ────────────────────────────────────────────────────────

    def _build_metrics_bar(self, result: StarshotResult) -> QLabel:
        passed = result.passed
        color  = "#00c853" if passed else "#ff1744"
        bg     = "#0d2b0d" if passed else "#2b0d0d"
        label  = "PASS ✓" if passed else "FAIL ✗"
        lbl = QLabel(
            f"<span style='font-size:18px; font-weight:bold; color:{color};'>"
            f"{label}</span>"
            f"&nbsp;&nbsp;&nbsp;"
            f"<span style='font-size:13px; color:#ddd;'>"
            f"Diameter of excursion: "
            f"<b style='color:{color};'>{result.radius_mm * 2:.3f} mm</b>"
            f"&nbsp;&nbsp;|&nbsp;&nbsp;"
            f"r = {result.radius_mm:.3f} mm"
            f"&nbsp;&nbsp;|&nbsp;&nbsp;Tolerance ≤ 1.0 mm radius</span>"
        )
        lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl.setStyleSheet(
            f"background:{bg}; border:1px solid {color}; "
            f"border-radius:4px; padding:8px;"
        )
        return lbl

    # ── Draw ──────────────────────────────────────────────────────────────────

    def _draw(self) -> None:
        result    = self._result
        dpi       = result.dpi
        mm_per_px = 25.4 / dpi
        r_px      = result.radius_px
        icx, icy  = result.isocenter_px
        h, w      = self._gray.shape[:2]

        # Disable auto-range BEFORE adding items — otherwise the long spoke
        # lines (which extend to the image diagonal) would force pyqtgraph to
        # zoom out to show their full extent.
        self._plot.getViewBox().disableAutoRange()

        # ── Dynamic zoom: circle diameter fills exactly 50 % of the view ──
        # zoom_half = 2 * r_px  →  circle occupies 50 % of each axis.
        max_half = MAX_ZOOM_HALF_MM / mm_per_px
        zoom_half_px = float(np.clip(2.0 * r_px, MIN_ZOOM_HALF_PX, max_half))
        zoom_half_mm = zoom_half_px * mm_per_px

        x0 = icx - zoom_half_px
        x1 = icx + zoom_half_px
        y0 = icy - zoom_half_px
        y1 = icy + zoom_half_px

        # ── Spoke lines ───────────────────────────────────────────────────
        half_diag = float(np.hypot(h, w))
        for line in result.lines:
            p1, p2 = line.endpoints_for_display(half_diag)
            self._plot.plot(
                [p1[0], p2[0]], [p1[1], p2[1]],
                pen=pg.mkPen("#00bfff", width=1.5),
            )

        # ── Radius-of-excursion circle ────────────────────────────────────
        theta = np.linspace(0, 2 * np.pi, 500)
        col   = "#00e676" if result.passed else "#ff5252"
        self._plot.plot(
            icx + r_px * np.cos(theta),
            icy + r_px * np.sin(theta),
            pen=pg.mkPen(col, width=2.5),
        )

        # ── Pairwise intersection dots ────────────────────────────────────
        if result.intersection_points:
            xs = [float(p[0]) for p in result.intersection_points]
            ys = [float(p[1]) for p in result.intersection_points]
            self._plot.plot(
                xs, ys,
                symbol="o", symbolSize=5,
                symbolPen=pg.mkPen("white", width=1),
                symbolBrush=pg.mkBrush("white"),
                pen=None,
            )

        # ── Isocenter dot ─────────────────────────────────────────────────
        self._plot.plot(
            [icx], [icy],
            symbol="o", symbolSize=8,
            symbolPen=pg.mkPen("#ff9800", width=2),
            symbolBrush=pg.mkBrush("#ff9800"),
            pen=None,
        )

        # ── Full diameter line + radius label ─────────────────────────────
        # Draw the full diameter (edge → center → edge) so radius vs diameter
        # is visually unambiguous.  The radius arm is half this line.
        self._plot.plot(
            [icx - r_px, icx + r_px], [icy, icy],
            pen=pg.mkPen("#ff9800", width=1.5, style=Qt.PenStyle.DashLine),
        )
        # Tick marks at each end of the diameter
        tick_h = zoom_half_px * 0.04
        for sign in (-1, 1):
            self._plot.plot(
                [icx + sign * r_px, icx + sign * r_px],
                [icy - tick_h, icy + tick_h],
                pen=pg.mkPen("#ff9800", width=1.5),
            )
        r_text = pg.TextItem(
            f"d = {result.radius_mm * 2:.3f} mm", color="#ff9800", anchor=(0, 1),
        )
        r_text.setPos(icx + r_px * 0.08, icy - zoom_half_px * 0.04)
        self._plot.addItem(r_text)

        # ── Dynamic scale bar ─────────────────────────────────────────────
        # Choose the largest denomination that fits in ≤ 45 % of the half-view.
        px_per_mm = dpi / 25.4
        bar_mm = _SCALE_DENOMS_MM[-1]   # fallback to smallest
        for d in _SCALE_DENOMS_MM:
            if d * px_per_mm <= zoom_half_px * 0.50:
                bar_mm = d
                break
        bar_px = bar_mm * px_per_mm
        if bar_mm >= 1.0:
            bar_label = f"{bar_mm:.0f} mm"
        elif bar_mm >= 0.1:
            bar_label = f"{bar_mm:.1f} mm"
        else:
            bar_label = f"{bar_mm * 1000:.0f} μm"

        bar_x0 = x0 + zoom_half_px * 0.06
        bar_y  = y1 - zoom_half_px * 0.10
        self._plot.plot(
            [bar_x0, bar_x0 + bar_px], [bar_y, bar_y],
            pen=pg.mkPen("white", width=3),
        )
        scale_lbl = pg.TextItem(bar_label, color="white", anchor=(0, 1))
        scale_lbl.setPos(bar_x0, bar_y)
        self._plot.addItem(scale_lbl)

        # ── Fix view exactly — no padding ─────────────────────────────────
        self._plot.getViewBox().setRange(
            xRange=(x0, x1), yRange=(y0, y1), padding=0,
        )

    # ── Image capture for PDF ─────────────────────────────────────────────────

    def grab_image(self) -> bytes:
        """Return PNG bytes of the pyqtgraph view (for PDF export)."""
        import tempfile, os
        pixmap: QPixmap = self._gw.grab()
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            tmp = f.name
        pixmap.save(tmp, "PNG")
        with open(tmp, "rb") as f:
            data = f.read()
        os.unlink(tmp)
        return data
