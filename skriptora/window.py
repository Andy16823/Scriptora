"""Desktop-Oberfläche und Verbindung zwischen Editor, Speicher und Vorschau."""

import os
from pathlib import Path
import time
from typing import Callable
from urllib.parse import quote
from zipfile import LargeZipFile

from PySide6.QtCore import (
    QByteArray, QBuffer, QCoreApplication, QEvent, QIODevice, QMarginsF, QPoint, QSettings, QSize,
    Qt, QTimer, QUrl,
)
from PySide6.QtGui import (
    QAction, QCloseEvent, QColor, QDesktopServices, QIcon, QKeySequence, QPageLayout, QPageSize,
)
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPdfWidgets import QPdfView
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QInputDialog, QLabel, QMainWindow, QMenu, QMessageBox,
    QPlainTextEdit, QPushButton, QSplitter, QStackedWidget, QToolBar, QTreeWidget, QTreeWidgetItem,
    QVBoxLayout, QWidget,
)

from .highlighting import MarkdownHighlighter
from .extensions import ExtensionEvent, ExtensionManager
from .rendering import NoteRenderer
from .storage import NoteStore
from .theme import DARK_THEME


class PreviewPage(QWebEnginePage):
    def acceptNavigationRequest(self, url: QUrl, navigation_type: QWebEnginePage.NavigationType, is_main_frame: bool) -> bool:
        if navigation_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked:
            if url.scheme() in {"http", "https", "mailto"}:
                QDesktopServices.openUrl(url)
            return False
        return super().acceptNavigationRequest(url, navigation_type, is_main_frame)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        # Keep the original settings identity so existing notebooks remain remembered.
        self.settings = QSettings("Studiennotizen", "Studiennotizen")
        self.store: NoteStore | None = None
        self.notebook: Path | None = None
        self.renderer = NoteRenderer()
        self.current_page: Path | None = None
        self.current_pdf: Path | None = None
        self.pdf_document: QPdfDocument | None = None
        self.current_item: QTreeWidgetItem | None = None
        self.dirty = False
        self.print_view: QWebEngineView | None = None
        self.page_preview_view: QWebEngineView | None = None
        self.page_preview_document: QPdfDocument | None = None
        self.page_preview_buffer: QBuffer | None = None
        self.page_preview_source: Path | None = None
        self.page_preview_revision = 0
        self.setWindowTitle("Skriptora")
        icon_path = Path(__file__).parent / "icons" / "skriptora.svg"
        if not icon_path.is_file():
            raise FileNotFoundError(f"Icon not found: {icon_path}")
        self.setWindowIcon(QIcon(str(icon_path)))
        self.resize(1350, 800)
        self.setStyleSheet(DARK_THEME)
        self._build_ui()
        self.save_timer = QTimer(self, singleShot=True, interval=1000)
        self.save_timer.timeout.connect(self.save_current)
        self.preview_timer = QTimer(self, singleShot=True, interval=300)
        self.preview_timer.timeout.connect(self.update_preview)
        self.extensions = ExtensionManager(self)
        self.extensions.load_local()
        self._set_page_enabled(False)
        self._set_notebook_enabled(False)
        self._show_empty_preview()
        self.statusBar().showMessage("Create or open a notebook.")
        last_notebook = self.settings.value("last_notebook", "", type=str)
        if last_notebook:
            self.open_notebook_path(Path(last_notebook))

    def _action(
        self, text: str, callback, shortcut: str | QKeySequence.StandardKey | None = None,
        *, icon: str | None = None,
    ) -> QAction:
        action = QAction(text, self)
        if icon is not None:
            path = Path(__file__).parent / "icons" / f"{icon}.svg"
            if not path.is_file():
                raise FileNotFoundError(f"Icon not found: {path}")
            action.setIcon(QIcon(str(path)))
        action.triggered.connect(callback)
        if shortcut is not None:
            action.setShortcut(QKeySequence(shortcut))
        tooltip = text.removesuffix(" …")
        if not action.shortcut().isEmpty():
            tooltip += f" ({action.shortcut().toString(QKeySequence.SequenceFormat.NativeText)})"
        action.setToolTip(tooltip)
        return action

    def _build_ui(self) -> None:
        self.new_notebook_action = self._action("Create notebook …", self.create_notebook, icon="folder-plus")
        self.open_notebook_action = self._action("Open notebook …", self.open_notebook, "Ctrl+O", icon="folder2-open")
        self.export_notebook_action = self._action("Export notebook as ZIP …", self.export_notebook)
        self.new_page_action = self._action("New page …", self.create_page, "Ctrl+N", icon="file-earmark-plus")
        self.save_action = self._action("Save", self.save_current, QKeySequence.StandardKey.Save, icon="floppy")
        self.image_action = self._action("Insert image …", self.insert_image, icon="image")
        self.pdf_action = self._action("Export as PDF …", self.export_pdf, icon="filetype-pdf")
        self.import_pdf_action = self._action("Import PDF …", self.import_pdf)
        self.open_pdf_action = self._action("Open PDF in default application", self.open_pdf_external)
        self.rename_action = self._action("Rename …", lambda: self.rename_document(self.current_pdf or self.current_page))
        self.duplicate_action = self._action("Duplicate", lambda: self.duplicate_document(self.current_pdf or self.current_page))
        self.delete_action = self._action("Move to trash …", lambda: self.delete_document(self.current_pdf or self.current_page))
        self.refresh_action = self._action("Refresh file list", self.refresh_documents, "F5")
        self.preview_action = QAction("Show preview", self)
        self.preview_action.setCheckable(True)
        self.preview_action.setChecked(True)
        self.preview_action.setShortcut(QKeySequence("Ctrl+Shift+P"))
        self.page_preview_action = QAction("Show PDF page layout", self)
        self.page_preview_action.setCheckable(True)
        self.page_preview_action.toggled.connect(self._toggle_page_preview)
        file_menu = self.menuBar().addMenu("File")
        file_menu.addAction(self.new_notebook_action)
        file_menu.addAction(self.open_notebook_action)
        file_menu.addAction(self.export_notebook_action)
        file_menu.addSeparator()
        file_menu.addAction(self.new_page_action)
        file_menu.addAction(self.save_action)
        file_menu.addSeparator()
        file_menu.addAction(self.import_pdf_action)
        file_menu.addAction(self.open_pdf_action)
        file_menu.addAction(self.pdf_action)
        file_menu.addSeparator()
        file_menu.addAction(self.rename_action)
        file_menu.addAction(self.duplicate_action)
        file_menu.addAction(self.delete_action)
        file_menu.addAction(self.refresh_action)
        file_menu.addSeparator()
        file_menu.addAction(self._action("Quit", self.close))
        insert_menu = self.menuBar().addMenu("Insert")
        insert_menu.addAction(self.image_action)
        view_menu = self.menuBar().addMenu("View")
        view_menu.addAction(self.preview_action)
        view_menu.addAction(self.page_preview_action)
        extensions_menu = self.menuBar().addMenu("Extensions")
        extensions_menu.addAction(self._action("Load new extensions", self.load_extensions))

        toolbar = QToolBar("Tools", self)
        self.toolbar = toolbar
        toolbar.setMovable(False)
        toolbar.setObjectName("mainToolbar")
        toolbar.setIconSize(QSize(18, 18))
        toolbar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.addToolBar(toolbar)
        for action in (self.new_notebook_action, self.open_notebook_action):
            toolbar.addAction(action)
        toolbar.addSeparator()
        for action in (self.new_page_action, self.save_action, self.image_action, self.pdf_action):
            toolbar.addAction(action)

        sidebar = QWidget()
        sidebar.setStyleSheet("background: #24232b;")
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(14, 20, 14, 14)
        side_layout.setSpacing(12)
        section = QLabel("NOTEBOOK")
        section.setObjectName("sectionLabel")
        side_layout.addWidget(section)
        self.notebook_label = QLabel("No notebook open")
        self.notebook_label.setObjectName("notebookLabel")
        self.notebook_label.setWordWrap(True)
        side_layout.addWidget(self.notebook_label)
        page_header = QHBoxLayout()
        pages_label = QLabel("FILES")
        pages_label.setObjectName("sectionLabel")
        page_header.addWidget(pages_label, 1)
        self.page_button = QPushButton("+ Page")
        self.page_button.clicked.connect(self.create_page)
        page_header.addWidget(self.page_button)
        side_layout.addLayout(page_header)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setRootIsDecorated(False)
        self.tree.currentItemChanged.connect(self._select_item)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_file_menu)
        side_layout.addWidget(self.tree, 1)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        self.title = QLabel("No page open")
        self.title.setObjectName("pageTitle")
        self.title.setStyleSheet("padding: 14px 20px; border-bottom: 1px solid #34323e;")
        content_layout.addWidget(self.title)
        columns = QSplitter(Qt.Orientation.Horizontal)
        editor_pane = QWidget()
        editor_layout = QVBoxLayout(editor_pane)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        editor_layout.setSpacing(0)
        editor_label = QLabel("EDITOR  /  MARKDOWN")
        editor_label.setObjectName("paneLabel")
        editor_label.setFixedHeight(36)
        editor_layout.addWidget(editor_label)
        self.editor = QPlainTextEdit()
        self.highlighter = MarkdownHighlighter(self.editor.document())
        self.editor.setPlaceholderText("Select a page on the left or create a new page.")
        self.editor.textChanged.connect(self._text_changed)
        self.editor.verticalScrollBar().valueChanged.connect(self._sync_preview)
        editor_layout.addWidget(self.editor, 1)
        columns.addWidget(editor_pane)
        self.preview_pane = QWidget()
        preview_layout = QVBoxLayout(self.preview_pane)
        preview_layout.setContentsMargins(0, 0, 0, 0)
        preview_layout.setSpacing(0)
        preview_label = QLabel("PREVIEW")
        preview_label.setObjectName("paneLabel")
        preview_label.setFixedHeight(36)
        preview_layout.addWidget(preview_label)
        self.preview = self._new_web_view()
        self.preview.loadFinished.connect(self._preview_loaded)
        self.preview_stack = QStackedWidget()
        self.preview_stack.addWidget(self.preview)
        page_preview_pane = QWidget()
        page_preview_layout = QVBoxLayout(page_preview_pane)
        page_preview_layout.setContentsMargins(0, 0, 0, 0)
        self.page_preview_message = QLabel("Select a page to see the PDF layout.")
        self.page_preview_message.setWordWrap(True)
        page_preview_layout.addWidget(self.page_preview_message)
        self.page_preview_pdf = QPdfView()
        self.page_preview_pdf.setPageMode(QPdfView.PageMode.MultiPage)
        self.page_preview_pdf.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        page_preview_layout.addWidget(self.page_preview_pdf, 1)
        self.preview_stack.addWidget(page_preview_pane)
        preview_layout.addWidget(self.preview_stack, 1)
        columns.addWidget(self.preview_pane)
        self.preview_action.toggled.connect(self.preview_pane.setVisible)
        columns.setSizes([500, 500])
        self.document_stack = QStackedWidget()
        self.document_stack.addWidget(columns)
        pdf_pane = QWidget()
        pdf_layout = QVBoxLayout(pdf_pane)
        pdf_layout.setContentsMargins(0, 0, 0, 0)
        pdf_layout.setSpacing(0)
        pdf_header = QHBoxLayout()
        pdf_label = QLabel("PDF  /  READ-ONLY")
        pdf_label.setObjectName("paneLabel")
        pdf_header.addWidget(pdf_label, 1)
        open_pdf_button = QPushButton("Open in default application")
        open_pdf_button.clicked.connect(self.open_pdf_external)
        pdf_header.addWidget(open_pdf_button)
        pdf_header.setContentsMargins(0, 0, 16, 0)
        pdf_layout.addLayout(pdf_header)
        self.pdf_view = QPdfView()
        self.pdf_view.setPageMode(QPdfView.PageMode.MultiPage)
        self.pdf_view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        pdf_layout.addWidget(self.pdf_view, 1)
        self.document_stack.addWidget(pdf_pane)
        content_layout.addWidget(self.document_stack, 1)
        layout = QSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(sidebar)
        layout.addWidget(content)
        layout.setSizes([260, 1090])
        self.setCentralWidget(layout)

    def load_extensions(self) -> None:
        loaded, failed = self.extensions.load_local(missing_ok=False)
        message = f"Loaded {loaded} new extension(s)."
        if failed:
            message += f" {failed} extension(s) failed to load."
        self.statusBar().showMessage(message, 5000)

    def _new_web_view(self) -> QWebEngineView:
        view = QWebEngineView(self)
        view.setPage(PreviewPage(view))
        view.settings().setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, False)
        return view

    def _set_notebook_enabled(self, enabled: bool) -> None:
        self.page_button.setEnabled(enabled)
        self.new_page_action.setEnabled(enabled)
        self.export_notebook_action.setEnabled(enabled)
        self.import_pdf_action.setEnabled(enabled)
        self.refresh_action.setEnabled(enabled)

    def _set_page_enabled(self, enabled: bool) -> None:
        self.editor.setEnabled(enabled)
        self.save_action.setEnabled(enabled)
        self.image_action.setEnabled(enabled)
        self.pdf_action.setEnabled(enabled and self.print_view is None)
        self.open_pdf_action.setEnabled(self.current_pdf is not None)
        for action in (self.rename_action, self.duplicate_action, self.delete_action):
            action.setEnabled(self.current_page is not None or self.current_pdf is not None)
        self.extensions.set_page_enabled(enabled)

    def _show_empty_preview(self) -> None:
        self._invalidate_page_preview(clear=True)
        self.preview.page().setBackgroundColor(QColor("#1e1e24"))
        self.preview.setHtml(self.renderer.render("Select a page to see the preview.", dark=True))

    def _refresh_tree(self, pages: list[Path], selected_path: Path | None = None) -> None:
        self.tree.blockSignals(True)
        self.tree.clear()
        self.current_item = None
        for page in pages:
            is_pdf = page.suffix.lower() == ".pdf"
            item = QTreeWidgetItem([page.name if is_pdf else page.stem])
            if is_pdf:
                item.setIcon(0, self.pdf_action.icon())
            item.setData(0, Qt.ItemDataRole.UserRole, str(page))
            self.tree.addTopLevelItem(item)
            if page == selected_path:
                self.current_item = item
        if self.current_item is not None:
            self.tree.setCurrentItem(self.current_item)
        self.tree.blockSignals(False)

    def _select_item(self, item: QTreeWidgetItem | None, _previous: QTreeWidgetItem | None) -> None:
        if item is None or self.store is None:
            return
        if not self.save_current():
            self._restore_selection()
            return
        path = Path(item.data(0, Qt.ItemDataRole.UserRole))
        if path.suffix.lower() == ".pdf":
            document = self._load_pdf(path)
            if document is None:
                self._restore_selection()
                return
            self._clear_pdf()
            self.pdf_document = document
            self.pdf_view.setDocument(document)
            self.current_page = None
            self._invalidate_page_preview(clear=True)
            self.current_pdf = path
            self.current_item = item
            self.preview_timer.stop()
            self.title.setText(path.name)
            self.document_stack.setCurrentIndex(1)
            self._set_page_enabled(False)
            self.statusBar().showMessage(f"PDF: {path}  |  {document.pageCount()} page(s)")
            return
        try:
            text = self.store.read_page(path)
        except (OSError, UnicodeError) as error:
            self._error("Could not read page", error)
            self._restore_selection()
            return
        self._clear_pdf()
        self.current_pdf = None
        self.current_page = path
        self.current_item = item
        self.editor.blockSignals(True)
        self.editor.setPlainText(text)
        self.editor.blockSignals(False)
        self.dirty = False
        self.title.setText(path.stem)
        self.document_stack.setCurrentIndex(0)
        self._set_page_enabled(True)
        self.update_preview()
        assert self.notebook is not None
        self.extensions.emit(ExtensionEvent("page_opened", self.notebook, path))

    def _load_pdf(self, path: Path) -> QPdfDocument | None:
        document = QPdfDocument(self)
        error = document.load(str(path))
        if error == QPdfDocument.Error.None_:
            return document
        document.close()
        document.deleteLater()
        details = {
            QPdfDocument.Error.FileNotFound: "The file was not found.",
            QPdfDocument.Error.InvalidFileFormat: "The file is not a readable PDF.",
            QPdfDocument.Error.IncorrectPassword: "The PDF is password-protected. Open it in your default application.",
            QPdfDocument.Error.UnsupportedSecurityScheme: "This PDF encryption is not supported.",
        }
        self._error("Could not open PDF", ValueError(f"{path.name}: {details.get(error, error.name)}"))
        return None

    def _clear_pdf(self) -> None:
        if self.pdf_document is not None:
            document = self.pdf_document
            self.pdf_view.setDocument(None)
            document.close()
            document.deleteLater()
            self.pdf_document = None
            QCoreApplication.sendPostedEvents(document, QEvent.Type.DeferredDelete)

    def _show_file_menu(self, position: QPoint) -> None:
        item = self.tree.itemAt(position)
        if item is None:
            return
        path = Path(item.data(0, Qt.ItemDataRole.UserRole))
        menu = QMenu(self)
        if path.suffix.lower() == ".pdf":
            action = menu.addAction("Open in default application")
            action.triggered.connect(lambda: self._open_pdf_path(path))
            menu.addSeparator()
        menu.addAction("Rename …").triggered.connect(lambda: self.rename_document(path))
        menu.addAction("Duplicate").triggered.connect(lambda: self.duplicate_document(path))
        menu.addAction("Move to trash …").triggered.connect(lambda: self.delete_document(path))
        menu.exec(self.tree.viewport().mapToGlobal(position))

    def _reset_document(self) -> None:
        self.save_timer.stop()
        self.preview_timer.stop()
        self._clear_pdf()
        self.current_page = None
        self.current_pdf = None
        self.current_item = None
        self.tree.blockSignals(True)
        self.tree.setCurrentItem(None)
        self.tree.blockSignals(False)
        self.editor.blockSignals(True)
        self.editor.clear()
        self.editor.blockSignals(False)
        self.dirty = False
        self.title.setText("No page open")
        self.document_stack.setCurrentIndex(0)
        self._set_page_enabled(False)
        self._show_empty_preview()

    def _reopen_pdf(self, path: Path) -> None:
        document = self._load_pdf(path)
        if document is None:
            self._reset_document()
            return
        self.pdf_document = document
        self.pdf_view.setDocument(document)
        self.current_pdf = path
        self.title.setText(path.name)
        self._set_page_enabled(False)

    def rename_document(self, path: Path | None) -> None:
        if path is None or self.store is None:
            return
        name, ok = QInputDialog.getText(self, "Rename", "New name:", text=path.stem)
        if not ok:
            return
        if path == self.current_page and not self.save_current():
            return
        active_pdf = path == self.current_pdf
        if active_pdf:
            self._clear_pdf()
        try:
            target = self.store.rename_document(path, name)
        except (OSError, ValueError) as error:
            self._error("Could not rename file", error)
            if active_pdf:
                self._reopen_pdf(path)
            return
        if path == self.current_page:
            self.current_page = target
            self.title.setText(target.stem)
        elif active_pdf:
            self._reopen_pdf(target)
        self.refresh_documents()
        self.statusBar().showMessage(f"Renamed: {target.name}", 3000)

    def duplicate_document(self, path: Path | None) -> None:
        if path is None or self.store is None:
            return
        if path == self.current_page and not self.save_current():
            return
        try:
            target = self.store.duplicate_document(path)
        except OSError as error:
            self._error("Could not duplicate file", error)
            return
        self.refresh_documents()
        self.statusBar().showMessage(f"Duplicated: {target.name}", 3000)

    def delete_document(self, path: Path | None) -> None:
        if path is None or self.store is None:
            return
        answer = QMessageBox.question(
            self, "Delete file", f"Move '{path.name}' to the trash?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        if path == self.current_page and not self.save_current():
            return
        active_pdf = path == self.current_pdf
        if active_pdf:
            self._clear_pdf()
        try:
            self.store.trash_document(path)
        except OSError as error:
            self._error("Could not move file to the trash", error)
            if active_pdf:
                self._reopen_pdf(path)
            return
        if path == self.current_page or active_pdf:
            self._reset_document()
        self.refresh_documents()
        self.statusBar().showMessage(f"Moved to trash: {path.name}", 3000)

    def _open_pdf_path(self, path: Path) -> None:
        if not path.is_file():
            self._error("Could not open PDF", FileNotFoundError(str(path)))
        elif not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            self._error("Could not open PDF", OSError("No suitable default application found."))

    def open_pdf_external(self) -> None:
        if self.current_pdf is not None:
            self._open_pdf_path(self.current_pdf)

    def _restore_selection(self) -> None:
        self.tree.blockSignals(True)
        self.tree.setCurrentItem(self.current_item)
        self.tree.blockSignals(False)

    def _dialog_directory(self) -> str:
        if self.notebook is not None:
            return str(self.notebook.parent)
        return self.settings.value("root", str(Path.home() / "Documents"), type=str)

    def create_notebook(self) -> None:
        if not self.save_current():
            return
        parent = QFileDialog.getExistingDirectory(self, "Location for the new notebook", self._dialog_directory())
        if not parent:
            return
        name, ok = QInputDialog.getText(self, "New notebook", "Notebook name:")
        if not ok:
            return
        try:
            store = NoteStore(Path(parent))
            notebook = store.create_notebook(name)
        except (OSError, ValueError) as error:
            self._error("Could not create notebook", error)
            return
        self.extensions.emit(ExtensionEvent("notebook_created", notebook))
        self.open_notebook_path(notebook)

    def open_notebook(self) -> None:
        if not self.save_current():
            return
        directory = QFileDialog.getExistingDirectory(self, "Open notebook", self._dialog_directory())
        if directory:
            self.open_notebook_path(Path(directory))

    def export_notebook(self) -> None:
        if self.notebook is None or self.store is None:
            return
        if self.print_view is not None:
            QMessageBox.information(self, "Notebook export", "Please wait until the PDF export is complete.")
            return
        filename, _ = QFileDialog.getSaveFileName(
            self, "Export notebook as ZIP", str(self.notebook.parent / f"{self.notebook.name}.zip"),
            "ZIP files (*.zip)", options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not filename:
            return
        if not filename.lower().endswith(".zip"):
            filename += ".zip"
        destination = Path(filename)
        overwrite = destination.exists() or destination.is_symlink()
        if overwrite:
            answer = QMessageBox.question(
                self, "Replace ZIP file", f"'{destination.name}' already exists. Replace it?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        if not self.save_current():
            return
        try:
            self.store.export_notebook(self.notebook, destination, overwrite=overwrite)
        except (OSError, ValueError, RuntimeError, LargeZipFile) as error:
            self._error("Could not export notebook", error)
            return
        self.statusBar().showMessage(f"Notebook exported: {destination}", 5000)
        self.extensions.emit(ExtensionEvent("notebook_exported", self.notebook, destination=destination))

    def open_notebook_path(self, directory: Path) -> bool:
        if not self.save_current():
            return False
        try:
            directory = directory.expanduser().resolve(strict=True)
            if not directory.is_dir():
                raise NotADirectoryError(f"Not a directory: {directory}")
            store = NoteStore(directory.parent)
            pages = store.documents(directory)
        except OSError as error:
            self._error("Could not open notebook", error)
            return False
        self.save_timer.stop()
        self.preview_timer.stop()
        self.store = store
        self.notebook = directory
        self._clear_pdf()
        self.current_page = None
        self.current_pdf = None
        self.editor.blockSignals(True)
        self.editor.clear()
        self.editor.blockSignals(False)
        self.dirty = False
        self.title.setText("No page open")
        self.notebook_label.setText(directory.name)
        self.notebook_label.setToolTip(str(directory))
        self.setWindowTitle(f"{directory.name} – Skriptora")
        self._set_page_enabled(False)
        self._set_notebook_enabled(True)
        self.document_stack.setCurrentIndex(0)
        self._refresh_tree(pages)
        self._show_empty_preview()
        self.settings.setValue("last_notebook", str(directory))
        self.statusBar().showMessage(f"Notebook: {directory}")
        self.extensions.emit(ExtensionEvent("notebook_opened", directory))
        return True

    def create_page(self) -> None:
        if self.notebook is None or self.store is None or not self.save_current():
            return
        name, ok = QInputDialog.getText(self, "New page", "Name:")
        if not ok:
            return
        try:
            path = self.store.create_page(self.notebook, name)
        except (OSError, ValueError) as error:
            self._error("Could not create page", error)
            return
        self.extensions.emit(ExtensionEvent("page_created", self.notebook, path))
        try:
            pages = self.store.documents(self.notebook)
        except OSError as error:
            self._error("Could not refresh file list", error)
            return
        self._refresh_tree(pages, self.current_pdf or self.current_page)
        self._select_path(path)

    def _select_path(self, path: Path) -> None:
        for index in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(index)
            if item.data(0, Qt.ItemDataRole.UserRole) == str(path):
                self.tree.setCurrentItem(item)
                return

    def refresh_documents(self) -> None:
        if self.notebook is None or self.store is None:
            return
        try:
            documents = self.store.documents(self.notebook)
        except OSError as error:
            self._error("Could not refresh file list", error)
            return
        self._refresh_tree(documents, self.current_pdf or self.current_page)

    def import_pdf(self) -> None:
        if self.notebook is None or self.store is None or not self.save_current():
            return
        filename, _ = QFileDialog.getOpenFileName(self, "Import PDF", str(self.notebook), "PDF files (*.pdf)")
        if not filename:
            return
        try:
            path = self.store.import_pdf(self.notebook, Path(filename))
            documents = self.store.documents(self.notebook)
        except (OSError, ValueError) as error:
            self._error("Could not import PDF", error)
            return
        self._refresh_tree(documents, self.current_pdf or self.current_page)
        self._select_path(path)

    def _text_changed(self) -> None:
        if self.current_page is None:
            return
        self._invalidate_page_preview()
        self.dirty = True
        self.statusBar().showMessage("Unsaved changes")
        self.save_timer.start()
        self.preview_timer.start()

    def save_current(self) -> bool:
        if not self.dirty or self.current_page is None or self.store is None:
            return True
        self.save_timer.stop()
        try:
            self.store.save_page(self.current_page, self.editor.toPlainText())
        except OSError as error:
            self._error("Could not save page", error)
            return False
        self.dirty = False
        self.statusBar().showMessage("Saved", 3000)
        assert self.notebook is not None
        self.extensions.emit(ExtensionEvent("page_saved", self.notebook, self.current_page))
        return not self.dirty

    def _base_url(self) -> QUrl:
        assert self.current_page is not None
        return QUrl.fromLocalFile(str(self.current_page.parent) + os.sep)

    def update_preview(self) -> None:
        if self.current_page is not None:
            if self.page_preview_action.isChecked():
                self._start_page_preview()
                return
            self.preview.setHtml(
                self.renderer.render(self.editor.toPlainText(), dark=True, source_positions=True),
                self._base_url(),
            )

    def _preview_loaded(self, ok: bool) -> None:
        if ok:
            self._sync_preview()

    def _sync_preview(self) -> None:
        if self.current_page is None or self.page_preview_action.isChecked():
            return
        line = self.editor.firstVisibleBlock().blockNumber()
        total = self.editor.document().blockCount()
        self.preview.page().runJavaScript(
            f"if (window.skriptoraScrollToLine) window.skriptoraScrollToLine({line}, {total});"
        )

    def _toggle_page_preview(self, enabled: bool) -> None:
        self._invalidate_page_preview(clear=True)
        self.preview_stack.setCurrentIndex(1 if enabled else 0)
        if self.current_page is not None:
            self.update_preview()

    def _invalidate_page_preview(self, *, clear: bool = False) -> None:
        self.page_preview_revision += 1
        if self.page_preview_view is not None:
            self.page_preview_view.deleteLater()
            self.page_preview_view = None
        if clear:
            self.page_preview_pdf.setDocument(None)
            if self.page_preview_document is not None:
                self.page_preview_document.close()
                self.page_preview_document.deleteLater()
                self.page_preview_document = None
            if self.page_preview_buffer is not None:
                self.page_preview_buffer.close()
                self.page_preview_buffer.deleteLater()
                self.page_preview_buffer = None
            self.page_preview_source = None
            self.page_preview_message.setText("Select a page to see the PDF layout.")
        elif self.page_preview_action.isChecked():
            self.page_preview_message.setText("Updating PDF page layout …")

    def _start_page_preview(self) -> None:
        self._invalidate_page_preview(clear=self.page_preview_source != self.current_page)
        revision = self.page_preview_revision
        view = self._new_web_view()
        self.page_preview_view = view
        self.page_preview_message.setText("Updating PDF page layout …")

        def active() -> bool:
            return self.page_preview_view is view and self.page_preview_revision == revision

        def failed(detail: str) -> None:
            if active():
                view.deleteLater()
                self.page_preview_view = None
                self.page_preview_message.setText(f"Could not create PDF page layout: {detail}")

        def rendered(data: QByteArray) -> None:
            if not active():
                return
            view.deleteLater()
            self.page_preview_view = None
            if data.isEmpty():
                self.page_preview_message.setText("Could not create PDF page layout: empty PDF.")
                return
            buffer = QBuffer(self)
            buffer.setData(data)
            if not buffer.open(QIODevice.OpenModeFlag.ReadOnly):
                buffer.deleteLater()
                self.page_preview_message.setText("Could not open PDF page layout.")
                return
            document = QPdfDocument(self)
            document.load(buffer)
            if document.status() != QPdfDocument.Status.Ready:
                detail = document.error().name
                document.deleteLater()
                buffer.close()
                buffer.deleteLater()
                self.page_preview_message.setText(f"Could not open PDF page layout: {detail}")
                return
            scroll = self.page_preview_pdf.verticalScrollBar().value()
            old_document = self.page_preview_document
            old_buffer = self.page_preview_buffer
            self.page_preview_buffer = buffer
            self.page_preview_document = document
            self.page_preview_source = self.current_page
            self.page_preview_pdf.setDocument(document)
            self.page_preview_pdf.verticalScrollBar().setValue(scroll)
            if old_document is not None:
                old_document.close()
                old_document.deleteLater()
            if old_buffer is not None:
                old_buffer.close()
                old_buffer.deleteLater()
            self.page_preview_message.setText("PDF page layout")

        def loaded(ok: bool) -> None:
            if not active():
                return
            if not ok:
                failed("Could not load the print preview.")
                return
            self._poll_math(
                view, active, lambda: view.page().printToPdf(rendered, self._pdf_layout()),
                failed, time.monotonic() + 30,
            )

        view.loadFinished.connect(loaded)
        view.setHtml(self.renderer.render(self.editor.toPlainText(), paginate_math=True), self._base_url())

    def insert_image(self) -> None:
        if self.current_page is None or self.store is None:
            return
        filename, _ = QFileDialog.getOpenFileName(
            self, "Insert image", "", "Images (*.png *.jpg *.jpeg *.gif *.webp *.svg *.bmp)"
        )
        if not filename:
            return
        try:
            image = self.store.add_image(self.current_page.parent, Path(filename))
        except OSError as error:
            self._error("Could not insert image", error)
            return
        relative = image.relative_to(self.current_page.parent).as_posix()
        alt = image.stem.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")
        self.editor.insertPlainText(f"![{alt}]({quote(relative, safe='/')})")
        self.editor.setFocus()

    def export_pdf(self) -> None:
        if self.current_page is None or self.print_view is not None:
            return
        filename, _ = QFileDialog.getSaveFileName(
            self, "Export as PDF", str(self.current_page.with_suffix(".pdf")), "PDF files (*.pdf)"
        )
        if not filename:
            return
        if not filename.lower().endswith(".pdf"):
            filename += ".pdf"
        page = self.current_page
        assert self.notebook is not None
        notebook = self.notebook
        self.print_view = self._new_web_view()
        self.pdf_action.setEnabled(False)
        self.statusBar().showMessage("Creating PDF ...")
        self.print_view.loadFinished.connect(lambda ok: self._print_loaded(ok, filename))
        self.print_view.page().pdfPrintingFinished.connect(
            lambda filename, success: self._print_finished(filename, success, notebook, page)
        )
        self.print_view.setHtml(self.renderer.render(self.editor.toPlainText(), paginate_math=True), self._base_url())

    def _print_loaded(self, ok: bool, filename: str) -> None:
        if not ok:
            self._finish_export()
            QMessageBox.critical(self, "PDF export", "Could not load the print preview.")
            return
        assert self.print_view is not None
        self._wait_for_math(self.print_view, filename, time.monotonic() + 30)

    def _wait_for_math(self, view: QWebEngineView, filename: str, deadline: float) -> None:
        def failed(detail: str) -> None:
            self._finish_export()
            QMessageBox.critical(self, "PDF export", f"Could not render formulas: {detail}")

        self._poll_math(
            view, lambda: self.print_view is view,
            lambda: view.page().printToPdf(filename, self._pdf_layout()), failed, deadline,
        )

    @staticmethod
    def _pdf_layout() -> QPageLayout:
        return QPageLayout(
            QPageSize(QPageSize.PageSizeId.A4),
            QPageLayout.Orientation.Portrait,
            QMarginsF(20, 20, 20, 20),
            QPageLayout.Unit.Millimeter,
        )

    def _poll_math(
        self, view: QWebEngineView, active: Callable[[], bool], ready: Callable[[], None],
        failed: Callable[[str], None], deadline: float,
    ) -> None:
        if not active():
            return
        def checked(state: str) -> None:
            if not active():
                return
            if state == "ready":
                ready()
            elif state == "pending" and time.monotonic() < deadline:
                QTimer.singleShot(50, lambda: self._poll_math(view, active, ready, failed, deadline))
            else:
                detail = state if state != "pending" else "Timed out."
                failed(detail)

        view.page().runJavaScript(
            "window.skriptoraMathState || 'error: MathJax loader is missing.'", checked
        )

    def _print_finished(self, filename: str, success: bool, notebook: Path, page: Path) -> None:
        self._finish_export()
        if success:
            self.statusBar().showMessage(f"PDF saved: {filename}", 5000)
            if self.notebook is not None and Path(filename).parent.resolve() == self.notebook:
                self.refresh_documents()
            self.extensions.emit(ExtensionEvent("page_exported", notebook, page, Path(filename)))
        else:
            QMessageBox.critical(self, "PDF export", f"Could not save the PDF file:\n{filename}")

    def _finish_export(self) -> None:
        if self.print_view is not None:
            self.print_view.deleteLater()
            self.print_view = None
        self._set_page_enabled(self.current_page is not None)

    def _error(self, title: str, error: Exception) -> None:
        QMessageBox.critical(self, title, str(error))

    def closeEvent(self, event: QCloseEvent) -> None:
        if self.print_view is not None:
            QMessageBox.information(self, "PDF export", "Please wait until the PDF export is complete.")
            event.ignore()
        elif self.save_current():
            self._invalidate_page_preview(clear=True)
            self._clear_pdf()
            event.accept()
        else:
            event.ignore()
