"""Startpunkt der Desktop-Anwendung."""

import sys

from PySide6.QtWidgets import QApplication, QMessageBox

from .window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Skriptora")
    try:
        window = MainWindow()
    except OSError as error:
        QMessageBox.critical(None, "Startup failed", str(error))
        return 1
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
