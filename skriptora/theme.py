"""Farben und Abstände der Desktop-Oberfläche."""

DARK_THEME = """
QMainWindow, QDialog, QMenuBar, QMenu, QStatusBar {
    background: #1e1e24; color: #dedce6;
}
QWidget { color: #dedce6; font-family: "Segoe UI"; font-size: 13px; }
QMenuBar { padding: 4px 8px; border-bottom: 1px solid #32323d; }
QMenuBar::item { padding: 6px 12px; border-radius: 4px; }
QMenuBar::item:selected, QMenu::item:selected { background: #393545; }
QMenu { border: 1px solid #44404f; padding: 5px; }
QMenu::item { padding: 7px 28px 7px 12px; border-radius: 4px; }
QMenu::item:disabled { color: #777580; }
QToolBar { background: #1e1e24; border: 0; border-bottom: 1px solid #302f38;
           padding: 3px 12px; spacing: 2px; }
QToolBar::separator { background: #3a3842; width: 1px; margin: 7px 6px; }
QToolButton { background: transparent; padding: 6px; border-radius: 5px; }
QToolButton:hover { background: #393641; }
QToolButton:pressed { background: #504367; }
QToolButton:disabled { color: #777580; }
QToolTip { color: #f0edf5; background: #35313d; border: 1px solid #514b5a; padding: 5px; }
QPushButton { background: #373440; border: 1px solid #494551; border-radius: 5px;
              padding: 7px 12px; }
QPushButton:hover { background: #484254; }
QPushButton:disabled { color: #777580; }
QSplitter::handle { background: #32313a; }
QTreeWidget { background: #24232b; border: 0; outline: 0; padding: 4px; }
QTreeWidget::item { height: 33px; padding-left: 9px; border-radius: 5px; }
QTreeWidget::item:hover { background: #34313e; }
QTreeWidget::item:selected { background: #504367; color: #f3edff; }
QPlainTextEdit { background: #1e1e24; color: #dedce6; border: 0; padding: 18px;
                 selection-background-color: #605177; font: 14px "Consolas"; }
QLineEdit { background: #282731; color: #efedf4; border: 1px solid #524a60;
            border-radius: 4px; padding: 6px; selection-background-color: #605177; }
QStatusBar { color: #a7a3b1; border-top: 1px solid #32323d; }
QScrollBar:vertical { background: transparent; width: 10px; }
QScrollBar::handle:vertical { background: #4a4653; border-radius: 5px; min-height: 25px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QLabel#sectionLabel { color: #9c97a8; font-size: 11px; font-weight: 600; }
QLabel#notebookLabel { color: #f0edf5; font-size: 15px; font-weight: 600; }
QLabel#pageTitle { font-size: 14px; font-weight: 600; }
QLabel#paneLabel { color: #aaa5b4; font-size: 11px; font-weight: 600; padding: 7px 16px; }
"""
