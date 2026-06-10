"""
StarShots — TG-142 Starshot Analysis Application
Entry point.
"""

import sys
from pathlib import Path
import pyqtgraph as pg
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QIcon

# Must be set before any ImageItem is created
pg.setConfigOptions(imageAxisOrder="row-major", antialias=True)

_ICON = Path(__file__).parent / "resources" / "icon.png"


def main() -> None:
    app = QApplication(sys.argv)
    app.setApplicationName("StarShots")
    app.setOrganizationName("Medical Physics QA")
    if _ICON.exists():
        app.setWindowIcon(QIcon(str(_ICON)))

    # Import here so pg config options are applied first
    from gui.main_window import MainWindow

    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
