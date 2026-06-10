"""
Settings dialog — manage operators, machines, and departments.
Changes are persisted to ~/.config/starshots/settings.json on OK.
"""

from __future__ import annotations

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QTabWidget, QWidget,
    QListWidget, QPushButton, QDialogButtonBox, QLabel,
    QInputDialog, QMessageBox,
)
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont

from config import settings


_TAB_META = {
    "operators":   ("Operators",   "operator name"),
    "machines":    ("Machines",    "machine name"),
    "departments": ("Departments", "department name"),
}

_BTN = """
QPushButton {
    padding: 4px 10px; border-radius: 3px;
    font-size: 11px; background: #f0f0f0;
    color: #222; border: 1px solid #bbb;
}
QPushButton:hover   { background: #e0e0e0; }
QPushButton:pressed { background: #ccc; }
QPushButton:disabled { color: #aaa; background: #e8e8e8; }
"""
_BTN_DANGER = """
QPushButton {
    padding: 4px 10px; border-radius: 3px;
    font-size: 11px; background: #fdecea;
    color: #c0392b; border: 1px solid #e0a09a;
}
QPushButton:hover   { background: #fad4d0; }
QPushButton:pressed { background: #f5bbb5; }
"""


class SettingsDialog(QDialog):
    """
    Tabbed dialog for managing lists of operators, machines, and departments.
    Call get_data() after exec() == Accepted to read the saved state.
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("StarShots — Settings")
        self.setMinimumSize(460, 380)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)

        self._data = settings.load()
        self._lists: dict[str, QListWidget] = {}

        root = QVBoxLayout(self)
        root.setSpacing(10)

        # Header
        lbl = QLabel("Manage the items that appear in the drop-down menus.")
        lbl.setStyleSheet("color: #555; font-size: 11px;")
        root.addWidget(lbl)

        # Tabs
        tabs = QTabWidget()
        for key, (tab_label, _) in _TAB_META.items():
            tabs.addTab(self._build_tab(key), tab_label)
        root.addWidget(tabs)

        # OK / Cancel
        btns = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok |
            QDialogButtonBox.StandardButton.Cancel
        )
        btns.accepted.connect(self._on_accept)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

    # ── Tab builder ──────────────────────────────────────────────────────────

    def _build_tab(self, key: str) -> QWidget:
        _, item_label = _TAB_META[key]

        widget = QWidget()
        hl = QHBoxLayout(widget)
        hl.setContentsMargins(8, 8, 8, 8)
        hl.setSpacing(8)

        lw = QListWidget()
        lw.addItems(self._data.get(key, []))
        lw.setAlternatingRowColors(True)
        self._lists[key] = lw
        hl.addWidget(lw, 1)

        vl = QVBoxLayout()
        vl.setSpacing(4)

        btn_add    = QPushButton("Add")
        btn_edit   = QPushButton("Edit")
        btn_remove = QPushButton("Remove")
        btn_up     = QPushButton("Move ↑")
        btn_down   = QPushButton("Move ↓")

        for btn in (btn_add, btn_edit, btn_up, btn_down):
            btn.setStyleSheet(_BTN)
        btn_remove.setStyleSheet(_BTN_DANGER)

        for btn in (btn_add, btn_edit, btn_remove, btn_up, btn_down):
            btn.setMinimumWidth(80)
            vl.addWidget(btn)
        vl.addStretch()
        hl.addLayout(vl)

        btn_add.clicked.connect(   lambda _, k=key, lbl=item_label: self._add(k, lbl))
        btn_edit.clicked.connect(  lambda _, k=key, lbl=item_label: self._edit(k, lbl))
        btn_remove.clicked.connect(lambda _, k=key: self._remove(k))
        btn_up.clicked.connect(    lambda _, k=key: self._move(k, -1))
        btn_down.clicked.connect(  lambda _, k=key: self._move(k,  1))

        return widget

    # ── List operations ──────────────────────────────────────────────────────

    def _add(self, key: str, label: str) -> None:
        text, ok = QInputDialog.getText(
            self, f"Add {label.title()}", f"Enter {label}:")
        if ok and text.strip():
            self._lists[key].addItem(text.strip())

    def _edit(self, key: str, label: str) -> None:
        lw   = self._lists[key]
        item = lw.currentItem()
        if not item:
            return
        text, ok = QInputDialog.getText(
            self, f"Edit {label.title()}", f"Edit {label}:",
            text=item.text())
        if ok and text.strip():
            item.setText(text.strip())

    def _remove(self, key: str) -> None:
        lw  = self._lists[key]
        row = lw.currentRow()
        if row < 0:
            return
        lw.takeItem(row)

    def _move(self, key: str, delta: int) -> None:
        lw      = self._lists[key]
        row     = lw.currentRow()
        new_row = row + delta
        if 0 <= new_row < lw.count():
            item = lw.takeItem(row)
            lw.insertItem(new_row, item)
            lw.setCurrentRow(new_row)

    # ── Accept ───────────────────────────────────────────────────────────────

    def _on_accept(self) -> None:
        for key, lw in self._lists.items():
            self._data[key] = [lw.item(i).text() for i in range(lw.count())]
        settings.save(self._data)
        self.accept()

    def get_data(self) -> dict:
        return self._data
