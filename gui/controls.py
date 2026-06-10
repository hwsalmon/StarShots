"""
Sidebar controls panel — metadata inputs, W/L sliders, mode selection, action buttons.
Emits Qt signals consumed by MainWindow; contains no analysis or PDF logic.
"""

from __future__ import annotations

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFormLayout,
    QGroupBox, QLabel, QComboBox,
    QPushButton, QSlider, QRadioButton, QButtonGroup,
    QSizePolicy, QSpacerItem,
)
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont

from config import settings

STARSHOT_TYPES = [
    "Collimator Y-Jaw",
    "Collimator MLC",
    "Couch Y-Jaw",
    "Couch MLC",
    "Gantry Y-Jaw",
    "Gantry MLC",
]

_BUTTON_STYLE = """
QPushButton {
    padding: 6px 10px;
    border-radius: 4px;
    font-size: 12px;
}
QPushButton:disabled { color: #888; background: #ddd; border: 1px solid #ccc; }
"""

_PRIMARY = _BUTTON_STYLE + """
QPushButton { background: #1a3a5c; color: white; border: none; }
QPushButton:hover { background: #22507a; }
QPushButton:pressed { background: #122840; }
"""

_DANGER = _BUTTON_STYLE + """
QPushButton { background: #c0392b; color: white; border: none; }
QPushButton:hover { background: #d44637; }
QPushButton:pressed { background: #962d22; }
"""

_SUCCESS = _BUTTON_STYLE + """
QPushButton { background: #1a7f37; color: white; border: none; }
QPushButton:hover { background: #229944; }
QPushButton:pressed { background: #135e28; }
"""

_SECONDARY = _BUTTON_STYLE + """
QPushButton { background: #f0f0f0; color: #222; border: 1px solid #bbb; }
QPushButton:hover { background: #e0e0e0; }
QPushButton:pressed { background: #ccc; }
"""

_SETTINGS_BTN = """
QPushButton {
    padding: 3px 8px; border-radius: 3px; font-size: 11px;
    background: transparent; color: #1a3a5c; border: 1px solid #1a3a5c;
}
QPushButton:hover   { background: #e8eef5; }
QPushButton:pressed { background: #d0dcea; }
"""


class ControlsPanel(QWidget):
    """Sidebar widget that exposes all user controls via signals."""

    # ── Signals ─────────────────────────────────────────────────────────────
    load_image_requested   = pyqtSignal()
    reset_points_requested = pyqtSignal()
    undo_spoke_requested   = pyqtSignal()
    analyze_requested      = pyqtSignal()
    export_pdf_requested   = pyqtSignal()
    settings_requested     = pyqtSignal()

    window_changed = pyqtSignal(int)   # new window width (pixels)
    level_changed  = pyqtSignal(int)   # new level centre (pixels)
    mode_changed   = pyqtSignal(str)   # 'center' | 'spoke' | 'none'

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedWidth(270)
        self.setObjectName("ControlsPanel")
        self.setStyleSheet("QWidget#ControlsPanel { background: #f8f9fa; }")

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(8)

        # Title row
        title_row = QHBoxLayout()
        title = QLabel("StarShots")
        title.setFont(QFont("Helvetica", 15, QFont.Weight.Bold))
        title.setStyleSheet("color: #1a3a5c; padding-bottom: 2px;")
        title_row.addWidget(title)
        title_row.addStretch()
        btn_settings = QPushButton("⚙ Settings")
        btn_settings.setStyleSheet(_SETTINGS_BTN)
        btn_settings.setFixedHeight(24)
        btn_settings.clicked.connect(self.settings_requested)
        title_row.addWidget(btn_settings)
        root.addLayout(title_row)

        sub = QLabel("TG-142 Starshot Analysis")
        sub.setStyleSheet("color: #666; font-size: 10px;")
        root.addWidget(sub)

        root.addWidget(_hline())

        root.addWidget(self._build_metadata_group())
        root.addWidget(self._build_load_button())
        root.addWidget(self._build_wl_group())
        root.addWidget(self._build_mode_group())
        root.addWidget(self._build_actions_group())

        root.addItem(QSpacerItem(0, 0, QSizePolicy.Policy.Minimum,
                                 QSizePolicy.Policy.Expanding))

        # Result label at the bottom
        self._result_label = QLabel("")
        self._result_label.setWordWrap(True)
        self._result_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._result_label.setStyleSheet(
            "font-size: 13px; font-weight: bold; padding: 6px; "
            "border-radius: 4px; min-height: 36px;"
        )
        root.addWidget(self._result_label)

        self._btn_undo.setEnabled(False)
        self.set_buttons_enabled(has_image=False, has_points=False, has_result=False)

        # Load initial dropdown values from settings
        self.reload_from_settings()

    # ── Group builders ───────────────────────────────────────────────────────

    def _build_load_button(self) -> QPushButton:
        self._btn_load = QPushButton("Load Image…")
        self._btn_load.setStyleSheet(_PRIMARY)
        self._btn_load.setMinimumHeight(32)
        self._btn_load.clicked.connect(self.load_image_requested)
        return self._btn_load

    def _build_metadata_group(self) -> QGroupBox:
        box = QGroupBox("Case Information")
        form = QFormLayout(box)
        form.setSpacing(6)

        self._machine_combo  = QComboBox(); self._machine_combo.setEditable(True)
        self._operator_combo = QComboBox(); self._operator_combo.setEditable(True)
        self._dept_combo     = QComboBox(); self._dept_combo.setEditable(True)
        self._type_combo     = QComboBox()
        self._type_combo.addItems(STARSHOT_TYPES)

        for w in (self._machine_combo, self._operator_combo,
                  self._dept_combo, self._type_combo):
            w.setMinimumHeight(26)

        form.addRow("Machine:",    self._machine_combo)
        form.addRow("Operator:",   self._operator_combo)
        form.addRow("Department:", self._dept_combo)
        form.addRow("Type:",       self._type_combo)
        return box

    def _build_wl_group(self) -> QGroupBox:
        box = QGroupBox("Window / Level")
        vl = QVBoxLayout(box)
        vl.setSpacing(4)

        # Window row
        wrow = QHBoxLayout()
        wrow.addWidget(QLabel("W:"))
        self._window_slider = QSlider(Qt.Orientation.Horizontal)
        self._window_slider.setRange(1, 255)
        self._window_slider.setValue(255)
        self._win_val_label = QLabel("255")
        self._win_val_label.setFixedWidth(38)
        wrow.addWidget(self._window_slider, 1)
        wrow.addWidget(self._win_val_label)
        vl.addLayout(wrow)

        # Level row
        lrow = QHBoxLayout()
        lrow.addWidget(QLabel("L:"))
        self._level_slider = QSlider(Qt.Orientation.Horizontal)
        self._level_slider.setRange(0, 255)
        self._level_slider.setValue(128)
        self._lvl_val_label = QLabel("128")
        self._lvl_val_label.setFixedWidth(38)
        lrow.addWidget(self._level_slider, 1)
        lrow.addWidget(self._lvl_val_label)
        vl.addLayout(lrow)

        hint = QLabel("Tip: right-drag on image also adjusts W/L")
        hint.setStyleSheet("color: #888; font-size: 9px;")
        hint.setWordWrap(True)
        vl.addWidget(hint)

        self._window_slider.valueChanged.connect(self._on_window_changed)
        self._level_slider.valueChanged.connect(self._on_level_changed)
        return box

    def _build_mode_group(self) -> QGroupBox:
        box = QGroupBox("Point Selection Mode")
        vl = QVBoxLayout(box)
        vl.setSpacing(4)

        self._mode_group   = QButtonGroup(self)
        self._radio_none   = QRadioButton("Inactive (pan / zoom)")
        self._radio_center = QRadioButton("Click → Set Centre  (yellow ✕)")
        self._radio_spoke  = QRadioButton("Click → Add Spoke   (green ✕)")
        self._radio_none.setChecked(True)

        for rb in (self._radio_none, self._radio_center, self._radio_spoke):
            self._mode_group.addButton(rb)
            vl.addWidget(rb)

        self._spoke_count_label = QLabel("Spokes placed: 0  (need ≥ 3)")
        self._spoke_count_label.setStyleSheet("color: #666; font-size: 9px;")
        vl.addWidget(self._spoke_count_label)

        self._radio_none.toggled.connect(
            lambda checked: checked and self.mode_changed.emit("none"))
        self._radio_center.toggled.connect(
            lambda checked: checked and self.mode_changed.emit("center"))
        self._radio_spoke.toggled.connect(
            lambda checked: checked and self.mode_changed.emit("spoke"))
        return box

    def _build_actions_group(self) -> QGroupBox:
        box = QGroupBox("Actions")
        vl = QVBoxLayout(box)
        vl.setSpacing(6)

        self._btn_reset   = QPushButton("Reset / Clear Points")
        self._btn_undo    = QPushButton("↩  Undo Last Spoke")
        self._btn_analyze = QPushButton("Analyze")
        self._btn_export  = QPushButton("Export PDF Report")

        self._btn_reset.setStyleSheet(_DANGER)
        self._btn_undo.setStyleSheet(_SECONDARY)
        self._btn_analyze.setStyleSheet(_SUCCESS)
        self._btn_export.setStyleSheet(_SECONDARY)

        for btn in (self._btn_reset, self._btn_undo,
                    self._btn_analyze, self._btn_export):
            btn.setMinimumHeight(30)
            vl.addWidget(btn)

        self._btn_reset.clicked.connect(self.reset_points_requested)
        self._btn_undo.clicked.connect(self.undo_spoke_requested)
        self._btn_analyze.clicked.connect(self.analyze_requested)
        self._btn_export.clicked.connect(self.export_pdf_requested)
        return box

    # ── Internal slots ───────────────────────────────────────────────────────

    def _on_window_changed(self, val: int) -> None:
        self._win_val_label.setText(str(val))
        self.window_changed.emit(val)

    def _on_level_changed(self, val: int) -> None:
        self._lvl_val_label.setText(str(val))
        self.level_changed.emit(val)

    # ── Public API ───────────────────────────────────────────────────────────

    def reload_from_settings(self) -> None:
        """Repopulate dropdowns from persisted settings."""
        data = settings.load()

        def _reload(combo: QComboBox, items: list[str]) -> None:
            current = combo.currentText()
            combo.blockSignals(True)
            combo.clear()
            combo.addItems(items)
            # Restore previous selection if it still exists
            idx = combo.findText(current)
            if idx >= 0:
                combo.setCurrentIndex(idx)
            elif items:
                combo.setCurrentIndex(0)
            combo.blockSignals(False)

        _reload(self._machine_combo,  data.get("machines",    []))
        _reload(self._operator_combo, data.get("operators",   []))
        _reload(self._dept_combo,     data.get("departments", []))

    @property
    def machine_name(self) -> str:
        return self._machine_combo.currentText().strip() or "Unknown"

    @property
    def operator_name(self) -> str:
        return self._operator_combo.currentText().strip() or "Unknown"

    @property
    def department_name(self) -> str:
        return self._dept_combo.currentText().strip() or ""

    @property
    def starshot_type(self) -> str:
        return self._type_combo.currentText()

    def set_wl_range(self, max_val: int) -> None:
        self._window_slider.blockSignals(True)
        self._level_slider.blockSignals(True)
        self._window_slider.setRange(1, max_val)
        self._level_slider.setRange(0, max_val)
        win = max_val
        lvl = max_val // 2
        self._window_slider.setValue(win)
        self._level_slider.setValue(lvl)
        self._win_val_label.setText(str(win))
        self._lvl_val_label.setText(str(lvl))
        self._window_slider.blockSignals(False)
        self._level_slider.blockSignals(False)

    def set_wl_values(self, window: int, level: int) -> None:
        self._window_slider.blockSignals(True)
        self._level_slider.blockSignals(True)
        self._window_slider.setValue(max(1, min(window, self._window_slider.maximum())))
        self._level_slider.setValue(max(0, min(level, self._level_slider.maximum())))
        self._win_val_label.setText(str(self._window_slider.value()))
        self._lvl_val_label.setText(str(self._level_slider.value()))
        self._window_slider.blockSignals(False)
        self._level_slider.blockSignals(False)

    def update_spoke_count(self, n: int) -> None:
        ok = n >= 3
        colour = "#1a7f37" if ok else "#666"
        self._spoke_count_label.setText(
            f"Spokes placed: {n}  ({'ready' if ok else 'need ≥ 3'})"
        )
        self._spoke_count_label.setStyleSheet(f"color: {colour}; font-size: 9px;")
        self._btn_undo.setEnabled(n > 0)

    def set_buttons_enabled(
        self,
        has_image: bool,
        has_points: bool,
        has_result: bool,
    ) -> None:
        self._btn_reset.setEnabled(has_image)
        self._btn_analyze.setEnabled(has_image and has_points)
        self._btn_export.setEnabled(has_result)

    def show_result(self, radius_mm: float, passed: bool) -> None:
        label  = "PASS ✓" if passed else "FAIL ✗"
        colour = "#1a7f37" if passed else "#c0392b"
        bg     = "#e6f4ea" if passed else "#fdecea"
        self._result_label.setText(f"{label}\nRadius: {radius_mm:.3f} mm")
        self._result_label.setStyleSheet(
            f"font-size: 13px; font-weight: bold; padding: 6px; "
            f"border-radius: 4px; min-height: 36px; "
            f"color: {colour}; background: {bg}; border: 1px solid {colour};"
        )

    def clear_result(self) -> None:
        self._result_label.setText("")
        self._result_label.setStyleSheet(
            "font-size: 13px; font-weight: bold; padding: 6px; "
            "border-radius: 4px; min-height: 36px;"
        )

    def set_inactive_mode(self) -> None:
        self._radio_none.setChecked(True)

    @property
    def window_value(self) -> int:
        return self._window_slider.value()

    @property
    def level_value(self) -> int:
        return self._level_slider.value()


def _hline() -> QWidget:
    line = QWidget()
    line.setFixedHeight(1)
    line.setStyleSheet("background: #d0d4da;")
    return line
