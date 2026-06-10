"""
MainWindow — orchestrates ControlsPanel ↔ ImageCanvas ↔ analysis thread ↔ PDF export.
"""

from __future__ import annotations

from datetime import datetime

from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout,
    QFileDialog, QMessageBox, QStatusBar, QProgressBar,
    QLabel, QMenuBar,
)
from PyQt6.QtCore import Qt, QThread, QObject, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QIcon, QAction

from gui.controls        import ControlsPanel
from gui.canvas          import ImageCanvas
from gui.zoom_dialog     import IsocentreZoomDialog
from gui.settings_dialog import SettingsDialog
from analysis.starshot   import analyze, StarshotResult
from reporting.pdf_report import generate_pdf


# ── Analysis worker (runs in a separate thread) ──────────────────────────────

class _AnalysisWorker(QObject):
    finished = pyqtSignal(object)   # StarshotResult
    error    = pyqtSignal(str)

    def __init__(self, image, center, spokes, dpi: float) -> None:
        super().__init__()
        self._image  = image
        self._center = center
        self._spokes = spokes
        self._dpi    = dpi

    @pyqtSlot()
    def run(self) -> None:
        try:
            result = analyze(self._image, self._center, self._spokes, self._dpi)
            self.finished.emit(result)
        except Exception as exc:
            import traceback
            traceback.print_exc()
            self.error.emit(str(exc))


# ── Main window ──────────────────────────────────────────────────────────────

class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("StarShots — TG-142 Starshot Analysis")
        self.resize(1280, 820)

        # State
        self._dpi: float = 300.0
        self._result: StarshotResult | None = None
        self._thread: QThread | None = None
        self._zoom_dlg: IsocentreZoomDialog | None = None

        # Central layout
        central = QWidget()
        self.setCentralWidget(central)
        hl = QHBoxLayout(central)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(0)

        self._controls = ControlsPanel()
        self._canvas   = ImageCanvas()

        hl.addWidget(self._controls)

        # Thin separator line
        sep = QWidget()
        sep.setFixedWidth(1)
        sep.setStyleSheet("background: #d0d4da;")
        hl.addWidget(sep)

        hl.addWidget(self._canvas, 1)

        # Status bar
        self._status_bar = QStatusBar()
        self.setStatusBar(self._status_bar)
        self._progress = QProgressBar()
        self._progress.setRange(0, 0)   # indeterminate
        self._progress.setMaximumWidth(160)
        self._progress.setMaximumHeight(16)
        self._progress.hide()
        self._status_bar.addPermanentWidget(self._progress)
        self._status_label = QLabel("Load an image to begin.")
        self._status_bar.addWidget(self._status_label)

        self._build_menu()
        self._connect_signals()

    # ── Menu ─────────────────────────────────────────────────────────────────

    def _build_menu(self) -> None:
        mb = self.menuBar()

        file_menu = mb.addMenu("File")
        act_load = QAction("Load Image…", self)
        act_load.setShortcut("Ctrl+O")
        act_load.triggered.connect(self._on_load_image)
        file_menu.addAction(act_load)

        act_export = QAction("Export PDF Report…", self)
        act_export.setShortcut("Ctrl+E")
        act_export.triggered.connect(self._on_export_pdf)
        file_menu.addAction(act_export)

        file_menu.addSeparator()
        act_quit = QAction("Quit", self)
        act_quit.setShortcut("Ctrl+Q")
        act_quit.triggered.connect(self.close)
        file_menu.addAction(act_quit)

        tools_menu = mb.addMenu("Tools")
        act_settings = QAction("Settings…", self)
        act_settings.setShortcut("Ctrl+,")
        act_settings.triggered.connect(self._on_open_settings)
        tools_menu.addAction(act_settings)

    # ── Signal wiring ────────────────────────────────────────────────────────

    def _connect_signals(self) -> None:
        ctrl = self._controls
        cv   = self._canvas

        # Control → actions
        ctrl.load_image_requested.connect(self._on_load_image)
        ctrl.reset_points_requested.connect(self._on_reset_points)
        ctrl.undo_spoke_requested.connect(self._on_undo_spoke)
        ctrl.analyze_requested.connect(self._on_analyze)
        ctrl.export_pdf_requested.connect(self._on_export_pdf)
        ctrl.settings_requested.connect(self._on_open_settings)

        # W/L from sliders
        ctrl.window_changed.connect(lambda v: cv.set_window_level(v, ctrl.level_value))
        ctrl.level_changed.connect(lambda v: cv.set_window_level(ctrl.window_value, v))

        # W/L from mouse drag on canvas → update slider display
        cv.wl_dragged.connect(ctrl.set_wl_values)

        # Mode radio buttons → canvas
        ctrl.mode_changed.connect(cv.set_mode)

        # Canvas click events → update spoke counter
        cv.spoke_added.connect(self._on_spoke_added)
        cv.center_set.connect(self._on_center_set)

    # ── Action handlers ──────────────────────────────────────────────────────

    def _on_load_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open Starshot Image",
            "",
            "Images (*.tif *.tiff *.jpg *.jpeg *.png);;All files (*)",
        )
        if not path:
            return

        try:
            max_val, auto_win, auto_lvl, dpi = self._canvas.load_image(path)
            self._dpi = dpi
        except Exception as exc:
            QMessageBox.critical(self, "Load Error", str(exc))
            return

        self._result = None
        self._controls.set_wl_range(max_val)
        self._controls.set_wl_values(auto_win, auto_lvl)
        self._controls.update_spoke_count(0)
        self._controls.clear_result()
        self._controls.set_buttons_enabled(has_image=True, has_points=False, has_result=False)

        import os
        filename = os.path.basename(path)
        dpi_note = f"  [DPI: {dpi:.0f}]" if abs(dpi - 300) > 5 else ""
        self._set_status(f"Loaded: {filename}{dpi_note}  —  Select mode and place points.")

    def _on_center_set(self, x: float, y: float) -> None:
        self._update_button_state()
        self._set_status(f"Centre set at ({x:.1f}, {y:.1f}).  Now switch to Spoke mode and click each beam.")

    def _on_spoke_added(self, x: float, y: float) -> None:
        n = len(self._canvas.spoke_points)
        self._controls.update_spoke_count(n)
        self._update_button_state()
        self._set_status(f"Spoke {n} added at ({x:.1f}, {y:.1f}).")

    def _on_undo_spoke(self) -> None:
        self._canvas.remove_last_spoke()
        n = len(self._canvas.spoke_points)
        self._controls.update_spoke_count(n)
        self._update_button_state()
        self._set_status(f"Last spoke removed. {n} spoke{'s' if n != 1 else ''} placed.")

    def _on_reset_points(self) -> None:
        self._canvas.clear_points()
        self._result = None
        self._controls.update_spoke_count(0)
        self._controls.clear_result()
        self._controls.set_inactive_mode()
        self._canvas.set_mode("none")
        self._update_button_state()
        self._set_status("Points cleared.")

    def _on_analyze(self) -> None:
        gray = self._canvas.gray_array
        center = self._canvas.center_point
        spokes = self._canvas.spoke_points

        if gray is None:
            return
        if center is None:
            QMessageBox.warning(self, "Missing Centre",
                                "Please set the starshot centre point first.")
            return
        if len(spokes) < 3:
            QMessageBox.warning(self, "Insufficient Spokes",
                                f"At least 3 spokes are required; only {len(spokes)} placed.")
            return

        # Disable UI during analysis
        self._controls.set_buttons_enabled(False, False, False)
        self._controls.set_inactive_mode()
        self._canvas.set_mode("none")
        self._progress.show()
        self._set_status("Analyzing…")

        # Run in background thread.
        # Both self._worker and self._thread must be kept alive as instance
        # attributes — if worker is only a local variable it gets garbage-
        # collected before the thread finishes and the finished signal is lost.
        self._worker = _AnalysisWorker(gray, center, spokes, self._dpi)
        self._thread = QThread(self)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.finished.connect(self._on_analysis_done)
        self._worker.error.connect(self._on_analysis_error)
        self._worker.finished.connect(self._thread.quit)
        self._worker.error.connect(self._thread.quit)
        self._thread.finished.connect(self._worker.deleteLater)
        self._thread.start()

    @pyqtSlot(object)
    def _on_analysis_done(self, result: StarshotResult) -> None:
        self._result = result
        self._progress.hide()

        self._canvas.draw_result(result)
        self._controls.show_result(result.radius_mm, result.passed)
        self._update_button_state()

        status = (
            f"Analysis complete — Radius: {result.radius_mm:.3f} mm  |  "
            f"{'PASS' if result.passed else 'FAIL'}  |  "
            f"DPI used: {result.dpi:.0f}  |  "
            f"Spokes refined: {len(result.lines)}"
        )
        self._set_status(status)

        # Open the magnified isocenter view automatically
        self._show_zoom_dialog(result)

    @pyqtSlot(str)
    def _on_analysis_error(self, message: str) -> None:
        self._progress.hide()
        self._update_button_state()
        QMessageBox.critical(self, "Analysis Error", message)
        self._set_status(f"Analysis failed: {message}")

    def _on_open_settings(self) -> None:
        dlg = SettingsDialog(self)
        if dlg.exec() == SettingsDialog.DialogCode.Accepted:
            self._controls.reload_from_settings()
            self._set_status("Settings saved.")

    def _on_export_pdf(self) -> None:
        if self._result is None:
            return

        default_name = (
            f"Starshot_{self._controls.machine_name}_"
            f"{self._controls.starshot_type.replace(' ', '_')}_"
            f"{datetime.now().strftime('%Y%m%d')}.pdf"
        )
        path, _ = QFileDialog.getSaveFileName(
            self, "Export PDF Report", default_name,
            "PDF files (*.pdf);;All files (*)",
        )
        if not path:
            return

        try:
            img_bytes  = self._canvas.grab_annotated_image()
            zoom_bytes = (self._zoom_dlg.grab_image()
                          if self._zoom_dlg is not None else None)
            generate_pdf(
                path,
                machine_name=self._controls.machine_name,
                operator_name=self._controls.operator_name,
                department_name=self._controls.department_name,
                starshot_type=self._controls.starshot_type,
                radius_mm=self._result.radius_mm,
                passed=self._result.passed,
                annotated_image_bytes=img_bytes,
                zoom_image_bytes=zoom_bytes,
                analysis_date=datetime.now().strftime("%Y-%m-%d"),
            )
            self._set_status(f"PDF exported: {path}")
            QMessageBox.information(self, "Export Complete",
                                    f"Report saved to:\n{path}")
        except Exception as exc:
            QMessageBox.critical(self, "Export Error", str(exc))
            self._set_status(f"PDF export failed: {exc}")

    # ── Helpers ──────────────────────────────────────────────────────────────

    def _show_zoom_dialog(self, result: StarshotResult) -> None:
        gray = self._canvas.gray_array
        if gray is None:
            return
        # Close any previous zoom window
        if self._zoom_dlg is not None:
            self._zoom_dlg.close()
        self._zoom_dlg = IsocentreZoomDialog(gray, result, parent=self)
        self._zoom_dlg.show()
        self._zoom_dlg.raise_()

    def _update_button_state(self) -> None:
        has_image  = self._canvas.gray_array is not None
        has_points = (
            self._canvas.center_point is not None
            and len(self._canvas.spoke_points) >= 3
        )
        has_result = self._result is not None
        self._controls.set_buttons_enabled(has_image, has_points, has_result)

    def _set_status(self, msg: str) -> None:
        self._status_label.setText(msg)
