"""
Interactive image canvas built on pyqtgraph.

Architecture:
    GraphicsLayoutWidget  →  PlotItem (with custom ViewBox)  →  ImageItem + overlays

The PlotItem is the correct container for pyqtgraph's layout engine.
Adding a bare ViewBox directly to GraphicsLayoutWidget causes sizing issues.
"""

from __future__ import annotations

import tempfile
import os
import numpy as np
import pyqtgraph as pg
from PIL import Image

from PyQt6.QtWidgets import QWidget, QVBoxLayout, QSizePolicy, QLabel
from PyQt6.QtCore import Qt, pyqtSignal, QPoint
from PyQt6.QtGui import QPixmap, QImage, QPainter, QPen, QColor, QCursor, QPainterPath

from analysis.starshot import StarshotResult

# ── Overlay colours ──────────────────────────────────────────────────────────
_PEN_SPOKE    = pg.mkPen("#00bfff", width=1.5)
_PEN_PASS     = pg.mkPen("#00e676", width=2.5)
_PEN_FAIL     = pg.mkPen("#ff5252", width=2.5)
_PEN_CENTRE   = pg.mkPen("#ffee00", width=2)
_PEN_SPOKE_MK = pg.mkPen("#00e676", width=2)
_COL_ISO      = "#ff9800"

# Magnifier constants
_MAG_HALF_PX  = 50    # half-width of image crop in pixels (larger = less magnification)
_MAG_SIZE     = 200   # displayed size in screen pixels (circular)


class _WLViewBox(pg.ViewBox):
    """
    ViewBox subclass that swaps right-mouse-drag from zoom to Window/Level.

    Standard DICOM convention:
        horizontal drag  →  Window width  (right = wider)
        vertical drag    →  Level centre  (up = brighter)
    """
    wl_changed = pyqtSignal(int, int)   # (window, level)

    _WIN_SENS = 3
    _LVL_SENS = 2

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._wnd: int = 255
        self._lvl: int = 128
        self._drag_start_pos = None
        self._drag_start_wnd = 255
        self._drag_start_lvl = 128

    def mouseDragEvent(self, ev, axis=None):
        if ev.button() == Qt.MouseButton.RightButton:
            ev.accept()
            if ev.isStart():
                self._drag_start_pos = ev.pos()
                self._drag_start_wnd = self._wnd
                self._drag_start_lvl = self._lvl
            elif not ev.isFinish():
                if self._drag_start_pos is not None:
                    dx = ev.pos().x() - self._drag_start_pos.x()
                    dy = ev.pos().y() - self._drag_start_pos.y()
                    self._wnd = max(1, self._drag_start_wnd + int(dx * self._WIN_SENS))
                    self._lvl = max(0, self._drag_start_lvl - int(dy * self._LVL_SENS))
                    self.wl_changed.emit(self._wnd, self._lvl)
        else:
            super().mouseDragEvent(ev, axis)

    def set_wl(self, window: int, level: int) -> None:
        self._wnd = window
        self._lvl = level

    @property
    def wl_window(self) -> int:
        return self._wnd

    @property
    def wl_level(self) -> int:
        return self._lvl


class ImageCanvas(QWidget):
    """
    Interactive canvas for starshot image display and annotation.

    Coordinate convention:
        ViewBox coords  →  x = column, y = row  (matches pg row-major imageAxisOrder)
        numpy indexing  →  arr[row, col]
    """

    center_set  = pyqtSignal(float, float)
    spoke_added = pyqtSignal(float, float)
    wl_dragged  = pyqtSignal(int, int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        # ── State ─────────────────────────────────────────────────────────
        self._raw_array: np.ndarray | None = None
        self._gray: np.ndarray | None = None
        self._window = 255
        self._level  = 128
        self._mode   = "none"
        self._center: tuple[float, float] | None = None
        self._spokes: list[tuple[float, float]] = []
        self._overlay_items: list = []

        # ── pyqtgraph layout ──────────────────────────────────────────────
        self._gw = pg.GraphicsLayoutWidget()
        self._gw.setBackground("#1e1e1e")

        self._vb = _WLViewBox(lockAspect=True, invertY=True)
        self._plot = self._gw.addPlot(row=0, col=0, viewBox=self._vb)
        self._plot.hideAxis("left")
        self._plot.hideAxis("bottom")
        self._plot.setMenuEnabled(False)

        self._vb.wl_changed.connect(self._on_wl_drag)

        # ── Image item ────────────────────────────────────────────────────
        self._img_item = pg.ImageItem()
        self._plot.addItem(self._img_item)

        # ── Marker scatter items ──────────────────────────────────────────
        self._center_scatter = pg.ScatterPlotItem(
            symbol="+", size=28, pen=_PEN_CENTRE, brush=pg.mkBrush(None))
        self._spoke_scatter = pg.ScatterPlotItem(
            symbol="+", size=20, pen=_PEN_SPOKE_MK, brush=pg.mkBrush(None))
        self._plot.addItem(self._center_scatter)
        self._plot.addItem(self._spoke_scatter)

        # ── Click handler ─────────────────────────────────────────────────
        self._gw.scene().sigMouseClicked.connect(self._on_scene_click)

        # ── Hover handler (for magnifier) ─────────────────────────────────
        self._gw.scene().sigMouseMoved.connect(self._on_scene_hover)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._gw)

        # ── Magnifier overlay (circular) ──────────────────────────────────
        self._magnifier = QLabel(self)
        self._magnifier.setFixedSize(_MAG_SIZE, _MAG_SIZE)
        self._magnifier.setStyleSheet("background: transparent; border: none;")
        self._magnifier.hide()
        self._magnifier.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._magnifier.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    # ── Image loading ────────────────────────────────────────────────────────

    def load_image(self, filepath: str) -> tuple[int, int, int, float]:
        pil_img = Image.open(filepath)
        dpi_info = pil_img.info.get("dpi", (300.0, 300.0))
        try:
            dpi = float(dpi_info[0])
        except (TypeError, IndexError):
            dpi = float(dpi_info)
        if dpi < 10:
            dpi = 300.0

        arr = np.array(pil_img)
        self._raw_array = arr

        self._gray = (arr[..., :3].mean(axis=2) if arr.ndim == 3
                      else arr.astype(float)).astype(np.float32)

        max_val = int(self._gray.max()) or 255
        p2  = int(np.percentile(self._gray, 2))
        p98 = int(np.percentile(self._gray, 98))
        auto_win = max(1, p98 - p2)
        auto_lvl = (p2 + p98) // 2

        self._window = auto_win
        self._level  = auto_lvl
        self._vb.set_wl(auto_win, auto_lvl)

        self._img_item.setImage(self._gray, autoLevels=False)
        self._apply_levels()
        self._vb.autoRange()
        return max_val, auto_win, auto_lvl, dpi

    # ── W/L ─────────────────────────────────────────────────────────────────

    def set_window_level(self, window: int, level: int) -> None:
        self._window = max(1, window)
        self._level  = level
        self._vb.set_wl(self._window, self._level)
        self._apply_levels()

    def _apply_levels(self) -> None:
        if self._gray is None:
            return
        lo = self._level - self._window / 2
        hi = self._level + self._window / 2
        self._img_item.setLevels([lo, hi])

    def _on_wl_drag(self, window: int, level: int) -> None:
        self._window = window
        self._level  = level
        self._apply_levels()
        self.wl_dragged.emit(window, level)

    # ── Point selection ──────────────────────────────────────────────────────

    def set_mode(self, mode: str) -> None:
        self._mode = mode
        cursor = (Qt.CursorShape.CrossCursor
                  if mode in ("center", "spoke")
                  else Qt.CursorShape.ArrowCursor)
        self.setCursor(cursor)
        if mode != "spoke":
            self._magnifier.hide()

    def _on_scene_click(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if self._mode == "none" or self._gray is None:
            return

        scene_pos = event.scenePos()
        if not self._vb.sceneBoundingRect().contains(scene_pos):
            return

        pt = self._vb.mapSceneToView(scene_pos)
        x, y = float(pt.x()), float(pt.y())

        h, w = self._gray.shape[:2]
        if not (0 <= x < w and 0 <= y < h):
            return

        if self._mode == "center":
            self._center = (x, y)
            self._center_scatter.setData([x], [y])
            self.center_set.emit(x, y)

        elif self._mode == "spoke":
            self._spokes.append((x, y))
            self._spoke_scatter.setData(
                [p[0] for p in self._spokes],
                [p[1] for p in self._spokes],
            )
            self.spoke_added.emit(x, y)

    def remove_last_spoke(self) -> None:
        """Remove the most recently placed spoke marker."""
        if self._spokes:
            self._spokes.pop()
            self._spoke_scatter.setData(
                [p[0] for p in self._spokes],
                [p[1] for p in self._spokes],
            )

    def clear_points(self) -> None:
        self._center = None
        self._spokes = []
        self._center_scatter.setData([], [])
        self._spoke_scatter.setData([], [])
        self._clear_overlay()

    # ── Magnifier ────────────────────────────────────────────────────────────

    def _on_scene_hover(self, scene_pos) -> None:
        """Show a magnified crop near the cursor when in spoke placement mode."""
        if self._mode != "spoke" or self._gray is None:
            if self._magnifier.isVisible():
                self._magnifier.hide()
            return

        if not self._vb.sceneBoundingRect().contains(scene_pos):
            self._magnifier.hide()
            return

        pt = self._vb.mapSceneToView(scene_pos)
        cx, cy = float(pt.x()), float(pt.y())

        h, w = self._gray.shape[:2]
        if not (0 <= cx < w and 0 <= cy < h):
            self._magnifier.hide()
            return

        # Crop region in image space
        x0 = max(0, int(cx) - _MAG_HALF_PX)
        x1 = min(w, int(cx) + _MAG_HALF_PX + 1)
        y0 = max(0, int(cy) - _MAG_HALF_PX)
        y1 = min(h, int(cy) + _MAG_HALF_PX + 1)
        crop = self._gray[y0:y1, x0:x1]

        # Apply current W/L
        lo = float(self._level - self._window / 2)
        hi = float(self._level + self._window / 2)
        if hi <= lo:
            hi = lo + 1.0
        display = np.clip(crop, lo, hi)
        display = ((display - lo) / (hi - lo) * 255).astype(np.uint8)

        # Scale raw crop to magnifier size
        ch, cw = display.shape
        qimg = QImage(display.data.tobytes(), cw, ch, cw,
                      QImage.Format.Format_Grayscale8)
        square = QPixmap.fromImage(qimg).scaled(
            _MAG_SIZE, _MAG_SIZE,
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.FastTransformation,
        )

        # Crosshair position
        scale_x = _MAG_SIZE / max(cw, 1)
        scale_y = _MAG_SIZE / max(ch, 1)
        hair_x = int((cx - x0) * scale_x)
        hair_y = int((cy - y0) * scale_y)

        # Build circular pixmap with transparent background
        size  = _MAG_SIZE
        brd   = 3        # border width
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Clip image content to circle
        clip = QPainterPath()
        clip.addEllipse(brd, brd, size - 2*brd, size - 2*brd)
        painter.setClipPath(clip)
        painter.drawPixmap(0, 0, square)

        # Crosshair (clipped to circle)
        painter.setPen(QPen(QColor("#ff4444"), 1))
        painter.drawLine(hair_x, 0, hair_x, size)
        painter.drawLine(0, hair_y, size, hair_y)
        r_dot = 5
        painter.setPen(QPen(QColor("#ff4444"), 1))
        painter.drawEllipse(hair_x - r_dot, hair_y - r_dot, 2*r_dot, 2*r_dot)

        # Circular border (no clip)
        painter.setClipping(False)
        painter.setPen(QPen(QColor("#00bfff"), brd))
        painter.drawEllipse(brd//2, brd//2, size - brd, size - brd)
        painter.end()

        self._magnifier.setPixmap(pixmap)

        # Position magnifier near cursor (top-right offset, clamped to widget)
        global_cursor = QCursor.pos()
        local_cursor  = self.mapFromGlobal(global_cursor)
        offset_x, offset_y = 24, -(_MAG_SIZE + 12)
        mag_x = local_cursor.x() + offset_x
        mag_y = local_cursor.y() + offset_y
        mag_x = max(0, min(self.width()  - _MAG_SIZE, mag_x))
        mag_y = max(0, min(self.height() - _MAG_SIZE, mag_y))

        self._magnifier.move(mag_x, mag_y)
        self._magnifier.show()
        self._magnifier.raise_()

    # ── Analysis overlay ─────────────────────────────────────────────────────

    def draw_result(self, result: StarshotResult) -> None:
        self._clear_overlay()
        if self._gray is None:
            return

        half_diag = float(np.hypot(*self._gray.shape[:2]))

        for line in result.lines:
            p1, p2 = line.endpoints_for_display(half_diag)
            item = pg.PlotDataItem([p1[0], p2[0]], [p1[1], p2[1]], pen=_PEN_SPOKE)
            self._plot.addItem(item)
            self._overlay_items.append(item)

        theta = np.linspace(0, 2 * np.pi, 360)
        cx, cy = result.isocenter_px
        r = result.radius_px
        pen = _PEN_PASS if result.passed else _PEN_FAIL
        circ = pg.PlotDataItem(cx + r * np.cos(theta), cy + r * np.sin(theta), pen=pen)
        self._plot.addItem(circ)
        self._overlay_items.append(circ)

        # Pairwise intersection dots
        if result.intersection_points:
            xs = [float(p[0]) for p in result.intersection_points]
            ys = [float(p[1]) for p in result.intersection_points]
            ipts = pg.ScatterPlotItem(xs, ys, symbol="o", size=5,
                                      pen=pg.mkPen("white", width=1),
                                      brush=pg.mkBrush("white"))
            self._plot.addItem(ipts)
            self._overlay_items.append(ipts)

        dot = pg.ScatterPlotItem([cx], [cy], symbol="o", size=10,
                                  pen=pg.mkPen(_COL_ISO, width=2),
                                  brush=pg.mkBrush(_COL_ISO))
        self._plot.addItem(dot)
        self._overlay_items.append(dot)

    def _clear_overlay(self) -> None:
        for item in self._overlay_items:
            self._plot.removeItem(item)
        self._overlay_items.clear()

    # ── PDF screenshot ───────────────────────────────────────────────────────

    def grab_annotated_image(self) -> bytes:
        pixmap: QPixmap = self._gw.grab()
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            tmp = f.name
        pixmap.save(tmp, "PNG")
        with open(tmp, "rb") as f:
            data = f.read()
        os.unlink(tmp)
        return data

    # ── Accessors ────────────────────────────────────────────────────────────

    @property
    def center_point(self) -> tuple[float, float] | None:
        return self._center

    @property
    def spoke_points(self) -> list[tuple[float, float]]:
        return list(self._spokes)

    @property
    def raw_array(self) -> np.ndarray | None:
        return self._raw_array

    @property
    def gray_array(self) -> np.ndarray | None:
        return self._gray
