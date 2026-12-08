import json
import tempfile
import unittest
from itertools import chain
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from PySide6.QtCore import QEvent, QEventLoop, QPoint, QPointF, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QDesktopServices, QIcon, QImage, QKeySequence, QPainter, QPdfWriter, QTextCursor
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox, QToolBar

from skriptora.storage import NoteStore
from skriptora.window import MainWindow


class DesktopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.settings_dir = tempfile.TemporaryDirectory()
        cls.settings = QSettings(
            str(Path(cls.settings_dir.name) / "settings.ini"), QSettings.Format.IniFormat
        )
        cls.settings_patch = patch("skriptora.window.QSettings", return_value=cls.settings)
        cls.settings_patch.start()

    @classmethod
    def tearDownClass(cls):
        cls.settings_patch.stop()
        cls.settings.sync()
        cls.settings_dir.cleanup()

    def setUp(self):
        self.settings.clear()

    def wait_for(self, signal, action):
        loop = QEventLoop()
        timer = QTimer()
        timer.setSingleShot(True)
        timer.timeout.connect(loop.quit)
        values = []

        def finish(*args):
            values.extend(args)
            loop.quit()

        signal.connect(finish)
        timer.start(15000)
        action()
        loop.exec()
        signal.disconnect(finish)
        self.assertTrue(timer.isActive(), "Zeitlimit beim Laden oder PDF-Export ueberschritten")
        timer.stop()
        return values

    def wait_for_math(self, view):
        loop = QEventLoop()
        poll = QTimer()
        poll.setInterval(50)
        timeout = QTimer()
        timeout.setSingleShot(True)
        timeout.timeout.connect(loop.quit)
        result = []

        def check():
            def receive(state):
                if state and state != "pending":
                    result.append(state)
                    loop.quit()
            view.page().runJavaScript("window.skriptoraMathState || 'pending'", receive)

        poll.timeout.connect(check)
        poll.start()
        timeout.start(15000)
        loop.exec()
        poll.stop()
        self.assertEqual(result, ["ready"], result)

    def wait_for_export(self, window):
        loop = QEventLoop()
        poll = QTimer()
        poll.setInterval(50)
        poll.timeout.connect(lambda: loop.quit() if window.print_view is None else None)
        timeout = QTimer()
        timeout.setSingleShot(True)
        timeout.timeout.connect(loop.quit)
        poll.start()
        timeout.start(15000)
        loop.exec()
        poll.stop()
        self.assertTrue(timeout.isActive(), "PDF-Export dauerte zu lange")

    def create_pdf(self, path):
        writer = QPdfWriter(str(path))
        painter = QPainter(writer)
        painter.drawText(100, 100, "Erste PDF-Seite")
        writer.newPage()
        painter.drawText(100, 100, "Zweite PDF-Seite")
        painter.end()
        del painter, writer

    def javascript(self, view, script):
        loop = QEventLoop()
        result = []
        view.page().runJavaScript(script, lambda value: (result.append(value), loop.quit()))
        QTimer.singleShot(10000, loop.quit)
        loop.exec()
        self.assertTrue(result, "JavaScript-Antwort fehlt")
        return result[0]

    def test_notebook_export_saves_editor_and_respects_cancellation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = NoteStore(root)
            notebook = store.create_notebook("Buch")
            page = store.create_page(notebook, "Seite")
            window = MainWindow()
            self.assertFalse(window.export_notebook_action.isEnabled())
            self.assertTrue(window.open_notebook_path(notebook))
            self.assertTrue(window.export_notebook_action.isEnabled())
            window._select_path(page)
            window.editor.setPlainText("Unsaved text")
            with patch.object(QFileDialog, "getSaveFileName", return_value=("", "")):
                window.export_notebook_action.trigger()
            self.assertTrue(window.dirty)
            self.assertFalse((root / "Backup.zip").exists())
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(root / "Backup"), "")):
                window.export_notebook_action.trigger()
            with ZipFile(root / "Backup.zip") as archive:
                self.assertEqual(archive.read("Seite.md").decode("utf-8"), "Unsaved text")
                self.assertFalse(archive.getinfo("Seite.md").flag_bits & 1)
            self.assertFalse(window.dirty)
            window.close()

    def test_notebook_export_overwrite_and_save_failures_are_safe(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            notebook = NoteStore(root).create_notebook("Buch")
            page = NoteStore(root).create_page(notebook, "Seite")
            destination = root / "Backup.zip"
            destination.write_bytes(b"original")
            window = MainWindow()
            self.assertTrue(window.open_notebook_path(notebook))
            window._select_path(page)
            window.editor.setPlainText("Unsaved text")
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(root / "Backup"), "")), \
                 patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No), \
                 patch.object(window.store, "export_notebook") as export:
                window.export_notebook()
                export.assert_not_called()
            self.assertEqual(destination.read_bytes(), b"original")
            self.assertTrue(window.dirty)
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(destination), "")), \
                 patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes), \
                 patch.object(window.store, "save_page", side_effect=OSError("save failed")), \
                 patch.object(window.store, "export_notebook") as export, \
                 patch.object(QMessageBox, "critical") as error:
                window.export_notebook()
                export.assert_not_called()
                error.assert_called_once()
            self.assertEqual(destination.read_bytes(), b"original")
            self.assertTrue(window.dirty)
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(destination), "")), \
                 patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes), \
                 patch.object(window.store, "export_notebook", side_effect=OSError("export failed")), \
                 patch.object(QMessageBox, "critical") as error:
                window.export_notebook()
                error.assert_called_once()
            self.assertEqual(destination.read_bytes(), b"original")
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(destination), "")), \
                 patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
                window.export_notebook()
            with ZipFile(destination) as archive:
                self.assertEqual(archive.read("Seite.md").decode("utf-8"), "Unsaved text")
            window.close()

    def test_markdown_and_latex_highlighting_handles_unicode_and_fences(self):
        window = MainWindow()
        window.editor.setPlainText("# Titel\n😀 $\\frac{1}{2}$\n```python\n$x$\n```\n$$\n\\alpha\n$$\nText")
        window.highlighter.rehighlight()
        document = window.editor.document()

        def color_at(line, position):
            block = document.findBlockByNumber(line)
            for item in block.layout().formats():
                if item.start <= position < item.start + item.length:
                    return item.format.foreground().color().name()
            return None

        self.assertEqual(color_at(0, 0), window.highlighter.heading.foreground().color().name())
        self.assertEqual(color_at(1, 5), window.highlighter.command.foreground().color().name())
        self.assertEqual(color_at(3, 1), window.highlighter.code.foreground().color().name())
        self.assertEqual(color_at(6, 0), window.highlighter.command.foreground().color().name())
        self.assertIsNone(color_at(8, 0))
        window.close()

    def test_note_file_operations_keep_unsaved_content(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = NoteStore(root)
            notebook = store.create_notebook("Buch")
            page = store.create_page(notebook, "Alt")
            window = MainWindow()
            self.assertTrue(window.open_notebook_path(notebook))
            window._select_path(page)
            window.editor.setPlainText("Aktueller Inhalt")
            with patch.object(QInputDialog, "getText", return_value=("Neu", True)):
                window.rename_document(page)
            renamed = notebook / "Neu.md"
            self.assertEqual(window.current_page, renamed)
            self.assertEqual(renamed.read_text(encoding="utf-8"), "Aktueller Inhalt")
            window.editor.setPlainText("Neu bearbeitet")
            window.duplicate_document(renamed)
            self.assertEqual((notebook / "Neu Copy.md").read_text(encoding="utf-8"), "Neu bearbeitet")
            with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No), \
                 patch.object(window.store, "trash_document") as trash:
                window.delete_document(renamed)
                trash.assert_not_called()
            window.editor.setPlainText("Noch ungespeichert")
            with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes), \
                 patch.object(window.store, "save_page", side_effect=OSError("Fehler")), \
                 patch.object(window.store, "trash_document") as trash, \
                 patch.object(QMessageBox, "critical") as error:
                window.delete_document(renamed)
                trash.assert_not_called()
                error.assert_called_once()
            self.assertTrue(window.dirty)
            self.assertEqual(window.editor.toPlainText(), "Noch ungespeichert")
            with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes), \
                 patch.object(window.store, "trash_document", side_effect=lambda path: path.unlink()):
                window.delete_document(renamed)
            self.assertFalse(renamed.exists())
            self.assertIsNone(window.current_page)
            self.assertEqual(window.editor.toPlainText(), "")
            window.close()

    def test_active_pdf_rename_and_trash_release_file_and_restore_on_error(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            notebook = NoteStore(root).create_notebook("Buch")
            pdf = notebook / "Alt.pdf"
            other = notebook / "Belegt.pdf"
            self.create_pdf(pdf)
            self.create_pdf(other)
            window = MainWindow()
            self.assertTrue(window.open_notebook_path(notebook))
            window._select_path(pdf)
            window.duplicate_document(pdf)
            self.assertEqual((notebook / "Alt Copy.pdf").read_bytes(), pdf.read_bytes())
            self.assertEqual(window.current_pdf, pdf)
            with patch.object(QInputDialog, "getText", return_value=("Belegt", True)), \
                 patch.object(QMessageBox, "critical") as error:
                window.rename_document(pdf)
                error.assert_called_once()
            self.assertEqual(window.current_pdf, pdf)
            self.assertEqual(window.pdf_document.pageCount(), 2)
            with patch.object(QInputDialog, "getText", return_value=("Neu", True)):
                window.rename_document(pdf)
            renamed = notebook / "Neu.pdf"
            self.assertFalse(pdf.exists())
            self.assertEqual(window.current_pdf, renamed)
            self.assertEqual(window.pdf_document.pageCount(), 2)
            with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes), \
                 patch.object(window.store, "trash_document", side_effect=OSError("Fehler")), \
                 patch.object(QMessageBox, "critical") as error:
                window.delete_document(renamed)
                error.assert_called_once()
            self.assertEqual(window.current_pdf, renamed)
            self.assertEqual(window.pdf_document.pageCount(), 2)
            with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes), \
                 patch.object(window.store, "trash_document", side_effect=lambda path: path.unlink()):
                window.delete_document(renamed)
            self.assertFalse(renamed.exists())
            self.assertIsNone(window.current_pdf)
            self.assertEqual(window.document_stack.currentIndex(), 0)
            window.close()

    def test_context_menu_operates_on_clicked_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            notebook = NoteStore(root).create_notebook("Buch")
            first = NoteStore(root).create_page(notebook, "A")
            second = NoteStore(root).create_page(notebook, "B")
            window = MainWindow()
            self.assertTrue(window.open_notebook_path(notebook))
            window._select_path(first)
            item = window.tree.topLevelItem(1)

            class Menu:
                def __init__(self, parent):
                    self.parent = parent
                    self.actions = []

                def addAction(self, text):
                    action = QAction(text, self.parent)
                    self.actions.append(action)
                    return action

                def exec(self, _position):
                    next(action for action in self.actions if action.text() == "Duplicate").trigger()

            with patch("skriptora.window.QMenu", Menu), patch.object(window.tree, "itemAt", return_value=item):
                window._show_file_menu(QPoint())
            self.assertTrue((notebook / "B Copy.md").exists())
            self.assertEqual(window.current_page, first)
            self.assertEqual((notebook / "B Copy.md").read_bytes(), second.read_bytes())
            window.close()

    def test_preview_can_be_hidden_and_restored(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = NoteStore(root)
            notebook = store.create_notebook("Notebook")
            page = store.create_page(notebook, "Note")
            window = MainWindow()
            window.show()
            self.assertTrue(window.open_notebook_path(notebook))
            window._select_path(page)
            self.assertTrue(window.preview_action.isChecked())
            self.assertFalse(window.preview_pane.isHidden())
            view_menu = next(action.menu() for action in window.menuBar().actions() if action.text() == "View")
            self.assertIn(window.preview_action, view_menu.actions())
            self.assertEqual(window.preview_action.shortcut(), QKeySequence("Ctrl+Shift+P"))

            window.preview_action.trigger()
            self.assertFalse(window.preview_action.isChecked())
            self.assertTrue(window.preview_pane.isHidden())
            window.editor.setPlainText("# Updated while hidden")
            window.preview_timer.stop()
            self.assertEqual(self.wait_for(window.preview.loadFinished, window.update_preview), [True])

            window.preview_action.trigger()
            self.assertTrue(window.preview_action.isChecked())
            self.assertFalse(window.preview_pane.isHidden())
            self.assertIn("Updated while hidden", self.javascript(window.preview, "document.body.textContent"))
            window.close()

    def test_preview_follows_editor_after_render_and_math(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            notebook = NoteStore(root).create_notebook("Buch")
            page = NoteStore(root).create_page(notebook, "Lang")
            window = MainWindow()
            window.resize(1100, 650)
            window.show()
            self.assertTrue(window.open_notebook_path(notebook))
            window._select_path(page)
            sections = [f"## Abschnitt {i}\n\nText zu Abschnitt {i}." for i in range(120)]
            sections.insert(20, "$$\n\\begin{pmatrix} 1 & 2 \\\\ 3 & 4 \\end{pmatrix}\n$$")
            text = "\n\n".join(sections)
            window.editor.setPlainText(text)
            window.preview_timer.stop()
            self.assertEqual(self.wait_for(window.preview.loadFinished, window.update_preview), [True])
            self.wait_for_math(window.preview)
            bar = window.editor.verticalScrollBar()
            self.assertGreater(bar.maximum(), 0)
            bar.setValue(int(bar.maximum() * 0.65))
            line = window.editor.firstVisibleBlock().blockNumber()
            self.assertGreater(line, 100)

            def preview_position():
                return json.loads(self.javascript(window.preview, f"""JSON.stringify((() => {{
                    const anchors = [...document.querySelectorAll('.source-anchor')];
                    const anchor = anchors.filter(a => Number(a.dataset.line) <= {line}).pop();
                    return {{scroll: window.scrollY, anchor: anchor.getBoundingClientRect().top}};
                }})())"""))

            before = preview_position()
            self.assertGreater(before["scroll"], 500)
            self.assertLess(abs(before["anchor"]), 150)
            cursor = QTextCursor(window.editor.document().findBlockByNumber(line + 1))
            window.editor.setTextCursor(cursor)
            window.editor.insertPlainText("Ergänzung ")
            window.preview_timer.stop()
            self.assertEqual(self.wait_for(window.preview.loadFinished, window.update_preview), [True])
            self.wait_for_math(window.preview)
            after = preview_position()
            self.assertGreater(after["scroll"], 500)
            self.assertLess(abs(after["anchor"]), 150)
            window.close()

    def test_window_icon_matches_website_logo(self):
        window = MainWindow()
        icon = window.windowIcon().pixmap(QSize(64, 64))
        website_logo = Path(__file__).resolve().parent.parent / "docs" / "favicon.svg"
        expected = QIcon(str(website_logo)).pixmap(QSize(64, 64))
        self.assertFalse(icon.isNull())
        self.assertEqual(icon.toImage(), expected.toImage())
        window.close()

    def test_icon_toolbar_keeps_actions_and_tooltips(self):
        window = MainWindow()
        toolbar = window.findChild(QToolBar, "mainToolbar")
        self.assertIsNotNone(toolbar)
        actions = (
            window.new_notebook_action, window.open_notebook_action, window.new_page_action,
            window.save_action, window.image_action, window.pdf_action,
        )
        for action in actions:
            with self.subTest(action=action.text()):
                self.assertFalse(action.icon().pixmap(QSize(18, 18), QIcon.Mode.Normal).isNull())
                button = toolbar.widgetForAction(action)
                self.assertTrue(button.toolTip())
                self.assertEqual(button.defaultAction(), action)
        self.assertEqual(window.open_notebook_action.shortcut(), QKeySequence("Ctrl+O"))
        self.assertFalse(window.new_page_action.isEnabled())
        with patch.object(QFileDialog, "getExistingDirectory", return_value="") as dialog:
            toolbar.widgetForAction(window.open_notebook_action).click()
            dialog.assert_called_once()
        window.close()

    def test_note_preview_image_and_pdf(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = NoteStore(root)
            notebook = store.create_notebook("Analysis")
            page = store.create_page(notebook, "Integral")
            window = MainWindow()
            self.assertTrue(window.open_notebook_path(notebook))
            window.tree.setCurrentItem(window.tree.topLevelItem(0))
            image = root / "bild mit leerzeichen.png"
            picture = QImage(10, 10, QImage.Format.Format_RGB32)
            picture.fill(0xFFAA0000)
            self.assertTrue(picture.save(str(image)))
            window.editor.setPlainText("# Integration\n\n$\\frac{1}{2}$\n\n")
            with patch.object(QFileDialog, "getOpenFileName", return_value=(str(image), "")):
                window.insert_image()
            self.assertIn("bild%20mit%20leerzeichen.png", window.editor.toPlainText())
            self.assertTrue(window.save_current())
            self.assertEqual(page.read_text(encoding="utf-8"), window.editor.toPlainText())
            window.preview_timer.stop()
            loaded = self.wait_for(window.preview.loadFinished, window.update_preview)
            self.assertEqual(loaded, [True])
            self.wait_for_math(window.preview)
            loop = QEventLoop()
            result = []
            window.preview.page().runJavaScript(
                "JSON.stringify([document.body.innerHTML, document.querySelector('img')?.naturalWidth, document.querySelectorAll('mjx-container svg').length])",
                lambda value: (result.append(value), loop.quit()),
            )
            QTimer.singleShot(10000, loop.quit)
            loop.exec()
            preview = json.loads(result[0])
            self.assertEqual(preview[1:], [10, 1])
            pdf = root / "export.pdf"
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(pdf), "")), \
                 patch.object(QMessageBox, "critical") as error:
                window.export_pdf()
                self.wait_for_export(window)
                error.assert_not_called()
            self.assertTrue(pdf.exists())
            document = QPdfDocument()
            self.assertEqual(document.load(str(pdf)), QPdfDocument.Error.None_)
            self.assertGreater(document.pageCount(), 0)
            pdf_text = document.getAllText(0).text()
            self.assertIn("Integration", pdf_text)
            rendered = document.render(0, QSize(800, 1100))
            self.assertTrue(any(
                (color.red() > 150 and color.green() < 60 and color.blue() < 60)
                for y in range(0, rendered.height(), 2)
                for x in range(0, rendered.width(), 2)
                for color in [rendered.pixelColor(x, y)]
            ), "Das eingefügte Bild fehlt im PDF")
            document.close()
            del document
            archive_path = root / "notebook.zip"
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(archive_path), "")):
                window.export_notebook()
            restored = root / "restored"
            with ZipFile(archive_path) as archive:
                self.assertEqual(archive.read("assets/bild mit leerzeichen.png"), image.read_bytes())
                self.assertIn("assets/bild%20mit%20leerzeichen.png", archive.read("Integral.md").decode("utf-8"))
                archive.extractall(restored)
            self.assertTrue(window.open_notebook_path(restored))
            window._select_path(restored / "Integral.md")
            window.preview_timer.stop()
            self.assertEqual(self.wait_for(window.preview.loadFinished, window.update_preview), [True])
            self.wait_for_math(window.preview)
            self.assertEqual(self.javascript(window.preview, "document.querySelector('img').naturalWidth"), 10)
            window.close()

    def test_multiline_matrix_in_preview_and_pdf(self):
        source = r"""# Determinant mit Variable

$$
\begin{pmatrix}
0 & -1 & b & | & 0 & -1\\
b & 1 & 1 & | & b & 1 \\
1 & 1 & 1 & | & 1 & 1
\end{pmatrix} \\  \\
= 0+(-1) + b^2 - b - 0 -(-b) \\
= -1 + b^2 - b + b \\
=-1 + b^2 + b - b \\
=-1+b^2 \\
= b² -1
$$"""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = NoteStore(root)
            notebook = store.create_notebook("Mathematik")
            store.create_page(notebook, "Determinante")
            window = MainWindow()
            self.assertTrue(window.open_notebook_path(notebook))
            window.tree.setCurrentItem(window.tree.topLevelItem(0))
            window.editor.setPlainText(source)
            window.preview_timer.stop()
            self.assertEqual(self.wait_for(window.preview.loadFinished, window.update_preview), [True])
            self.wait_for_math(window.preview)
            loop = QEventLoop()
            result = []
            window.preview.page().runJavaScript(
                """JSON.stringify({
                    errors: Array.from(document.querySelectorAll('.math-error')).map(e => e.textContent),
                    rows: Array.from(document.querySelectorAll('g[data-mml-node="mtr"]'))
                        .map(row => ({y: row.getBoundingClientRect().y, height: row.getBoundingClientRect().height})),
                    tables: document.querySelectorAll('g[data-mml-node="mtable"]').length,
                    svg: document.querySelectorAll('mjx-container > svg').length
                })""",
                lambda value: (result.append(value), loop.quit()),
            )
            QTimer.singleShot(10000, loop.quit)
            loop.exec()
            preview = json.loads(result[0])
            self.assertEqual(preview["errors"], [])
            self.assertEqual(preview["tables"], 2)
            self.assertEqual(preview["svg"], 1)
            rows = preview["rows"]
            self.assertEqual(len(rows), 10)
            outer_rows = [rows[0], *rows[4:]]
            self.assertTrue(all(outer_rows[i]["y"] < outer_rows[i + 1]["y"] for i in range(6)))
            pdf = root / "matrix.pdf"
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(pdf), "")), \
                 patch.object(QMessageBox, "critical") as error:
                window.export_pdf()
                self.wait_for_export(window)
                error.assert_not_called()
            document = QPdfDocument()
            self.assertEqual(document.load(str(pdf)), QPdfDocument.Error.None_)
            text = document.getAllText(0).text()
            rendered = document.render(0, QSize(800, 1100))
            document.close()
            del document
            self.assertIn("Determinant mit Variable", text)
            ink_rows = []
            for y in range(80, 450):
                ink = sum(
                    1 for x in range(100, 700)
                    for color in [rendered.pixelColor(x, y)]
                    if color.alpha() > 80 and color.value() < 150
                )
                if ink >= 3:
                    ink_rows.append(y)
            bands = sum(1 for index, y in enumerate(ink_rows) if index == 0 or y > ink_rows[index - 1] + 1)
            self.assertGreaterEqual(bands, 6, "Matrix und Rechenschritte fehlen im PDF")
            margin_pixels = chain(
                ((x, y) for y in range(0, 68, 2) for x in range(0, 800, 2)),
                ((x, y) for y in range(1032, 1100, 2) for x in range(0, 800, 2)),
                ((x, y) for x in range(0, 70, 2) for y in range(68, 1032, 2)),
                ((x, y) for x in range(730, 800, 2) for y in range(68, 1032, 2)),
            )
            self.assertFalse(any(
                color.alpha() > 80 and color.value() < 150
                for x, y in margin_pixels
                for color in [rendered.pixelColor(x, y)]
            ), "Die Formel oder Überschrift ragt in den Seitenrand")
            window.close()

    def test_pdf_waits_for_math_and_reports_load_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = NoteStore(root)
            notebook = store.create_notebook("Buch")
            store.create_page(notebook, "Seite")
            window = MainWindow()
            self.assertTrue(window.open_notebook_path(notebook))
            window.tree.setCurrentItem(window.tree.topLevelItem(0))
            pdf = root / "export.pdf"
            delayed = """<html><body><script>
                window.skriptoraMathState = 'pending';
                setTimeout(() => {
                    document.body.insertAdjacentHTML('beforeend', '<p>Formel fertig</p>');
                    window.skriptoraMathState = 'ready';
                }, 400);
                </script></body></html>"""
            with patch.object(window.renderer, "render", return_value=delayed), \
                 patch.object(QFileDialog, "getSaveFileName", return_value=(str(pdf), "")), \
                 patch.object(QMessageBox, "critical") as error:
                window.export_pdf()
                self.wait_for_export(window)
                error.assert_not_called()
            document = QPdfDocument()
            self.assertEqual(document.load(str(pdf)), QPdfDocument.Error.None_)
            text = document.getAllText(0).text()
            document.close()
            del document
            self.assertIn("Formel fertig", text)
            missing = root / "missing.pdf"
            with patch.object(window.renderer, "render", return_value="<html><body>Kein Renderer</body></html>"), \
                 patch.object(QFileDialog, "getSaveFileName", return_value=(str(missing), "")), \
                 patch.object(QMessageBox, "critical") as error:
                window.export_pdf()
                self.wait_for_export(window)
                error.assert_called_once()
            self.assertFalse(missing.exists())
            window.close()

    def test_pdf_import_view_switch_and_external_open(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = NoteStore(root)
            notebook = store.create_notebook("Buch")
            page = store.create_page(notebook, "Notiz")
            existing = notebook / "Vorhanden.pdf"
            source = root / "Skript.pdf"
            self.create_pdf(existing)
            self.create_pdf(source)
            window = MainWindow()
            self.assertTrue(window.open_notebook_path(notebook))
            self.assertEqual(window.tree.topLevelItemCount(), 2)
            window._select_path(page)
            window.editor.setPlainText("Nicht verlieren")
            window._select_path(existing)
            self.assertEqual(page.read_text(encoding="utf-8"), "Nicht verlieren")
            self.assertEqual(window.current_pdf, existing)
            self.assertIsNone(window.current_page)
            self.assertEqual(window.document_stack.currentIndex(), 1)
            self.assertEqual(window.pdf_document.pageCount(), 2)
            self.assertFalse(window.save_action.isEnabled())
            self.assertTrue(window.open_pdf_action.isEnabled())
            window.pdf_view.pageNavigator().jump(1, QPointF())
            self.assertEqual(window.pdf_view.pageNavigator().currentPage(), 1)
            with patch.object(QDesktopServices, "openUrl", return_value=True) as open_url:
                window.open_pdf_external()
                self.assertEqual(Path(open_url.call_args.args[0].toLocalFile()), existing)
            with patch.object(QFileDialog, "getOpenFileName", return_value=(str(source), "")):
                window.import_pdf()
            imported = notebook / "Skript.pdf"
            self.assertEqual(imported.read_bytes(), source.read_bytes())
            self.assertEqual(window.current_pdf, imported)
            self.assertEqual(window.pdf_document.pageCount(), 2)
            with patch.object(QFileDialog, "getOpenFileName", return_value=(str(source), "")):
                window.import_pdf()
            self.assertEqual(window.current_pdf, notebook / "Skript (1).pdf")
            self.assertEqual(imported.read_bytes(), source.read_bytes())
            window._select_path(page)
            self.assertEqual(window.editor.toPlainText(), "Nicht verlieren")
            self.assertIsNone(window.current_pdf)
            self.assertFalse(window.open_pdf_action.isEnabled())
            window.close()
            self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_pdf_failure_keeps_note_and_refresh_finds_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = NoteStore(root)
            notebook = store.create_notebook("Buch")
            page = store.create_page(notebook, "Notiz")
            window = MainWindow()
            self.assertTrue(window.open_notebook_path(notebook))
            window._select_path(page)
            window.editor.setPlainText("Inhalt")
            broken = notebook / "kaputt.pdf"
            broken.write_bytes(b"not a pdf")
            window.refresh_documents()
            with patch.object(window.store, "save_page", side_effect=PermissionError("Keine Berechtigung")), \
                 patch.object(QMessageBox, "critical") as error, \
                 patch.object(QFileDialog, "getOpenFileName") as dialog:
                window._select_path(broken)
                window.import_pdf()
                self.assertEqual(error.call_count, 2)
                dialog.assert_not_called()
            self.assertEqual(window.current_page, page)
            self.assertTrue(window.dirty)
            with patch.object(QMessageBox, "critical") as error:
                window._select_path(broken)
                error.assert_called_once()
            self.assertEqual(window.current_page, page)
            self.assertEqual(window.editor.toPlainText(), "Inhalt")
            self.assertEqual(Path(window.tree.currentItem().data(0, Qt.ItemDataRole.UserRole)), page)
            with patch.object(QDesktopServices, "openUrl", return_value=False), \
                 patch.object(QMessageBox, "critical") as error:
                window._open_pdf_path(broken)
                error.assert_called_once()
            window.close()
            self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_pdf_export_has_margins_on_every_page(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = NoteStore(root)
            notebook = store.create_notebook("Buch")
            page = store.create_page(notebook, "Mehrseitig")
            window = MainWindow()
            self.assertTrue(window.open_notebook_path(notebook))
            window._select_path(page)
            window.editor.setPlainText("\n\n".join(f"Zeile {i}: " + "Text " * 12 for i in range(120)))
            pdf = notebook / "Export.pdf"
            with patch.object(QFileDialog, "getSaveFileName", return_value=(str(pdf), "")), \
                 patch.object(QMessageBox, "critical") as error:
                window.export_pdf()
                self.wait_for_export(window)
                error.assert_not_called()
            document = QPdfDocument()
            self.assertEqual(document.load(str(pdf)), QPdfDocument.Error.None_)
            page_count = document.pageCount()
            boundaries = []
            for index in range(page_count):
                size = document.pagePointSize(index)
                rects = [polygon.boundingRect() for polygon in document.getAllText(index).bounds()]
                self.assertTrue(rects)
                boundaries.append((size, rects))
            document.close()
            del document
            self.assertGreaterEqual(page_count, 3)
            minimum = 20 * 72 / 25.4 - 2
            for size, rects in boundaries:
                for rect in rects:
                    self.assertGreaterEqual(rect.left(), minimum)
                    self.assertGreaterEqual(rect.top(), minimum)
                    self.assertLessEqual(rect.right(), size.width() - minimum)
                    self.assertLessEqual(rect.bottom(), size.height() - minimum)
            window._select_path(pdf)
            self.assertEqual(window.current_pdf, pdf)
            window.close()
            self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_failed_save_keeps_current_editor_when_switching(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = NoteStore(root)
            notebook = store.create_notebook("Buch")
            first = store.create_page(notebook, "A")
            store.create_page(notebook, "B")
            window = MainWindow()
            self.assertTrue(window.open_notebook_path(notebook))
            window.tree.setCurrentItem(window.tree.topLevelItem(0))
            window.editor.setPlainText("Nicht gespeicherter Inhalt")
            with patch.object(window.store, "save_page", side_effect=PermissionError("Keine Berechtigung")), \
                 patch.object(QMessageBox, "critical") as error:
                window.tree.setCurrentItem(window.tree.topLevelItem(1))
                error.assert_called_once()
            self.assertEqual(window.current_page, first)
            self.assertEqual(window.editor.toPlainText(), "Nicht gespeicherter Inhalt")
            self.assertTrue(window.dirty)
            self.assertTrue(window.save_current())
            window.close()

    def test_math_errors_and_aligned_environment(self):
        with tempfile.TemporaryDirectory() as directory:
            store = NoteStore(Path(directory))
            notebook = store.create_notebook("Mathematik")
            store.create_page(notebook, "Formeln")
            window = MainWindow()
            self.assertTrue(window.open_notebook_path(notebook))
            window.tree.setCurrentItem(window.tree.topLevelItem(0))
            window.editor.setPlainText(
                "$x_1_2$\n\n$$\n\\begin{aligned} x &= 1 \\\\ y &= 2 \\end{aligned}\n$$"
            )
            window.preview_timer.stop()
            self.assertEqual(self.wait_for(window.preview.loadFinished, window.update_preview), [True])
            self.wait_for_math(window.preview)
            loop = QEventLoop()
            result = []
            window.preview.page().runJavaScript(
                """JSON.stringify({
                    errors: Array.from(document.querySelectorAll('.math-error')).map(e => e.textContent),
                    rows: document.querySelectorAll('g[data-mml-node="mtr"]').length,
                    formulae: document.querySelectorAll('mjx-container > svg').length
                })""",
                lambda value: (result.append(value), loop.quit()),
            )
            QTimer.singleShot(10000, loop.quit)
            loop.exec()
            preview = json.loads(result[0])
            self.assertEqual(len(preview["errors"]), 1, preview)
            self.assertIn("LaTeX error", preview["errors"][0])
            self.assertEqual(preview["rows"], 2)
            self.assertEqual(preview["formulae"], 1)
            window.close()

    def test_create_open_and_remember_notebooks_in_different_locations(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first_parent = root / "eins"
            second_parent = root / "zwei"
            first_parent.mkdir()
            second_parent.mkdir()
            existing = second_parent / "Altes Buch"
            existing.mkdir()
            (existing / "Seite.md").write_text("# Alte Notiz", encoding="utf-8")
            window = MainWindow()
            with patch.object(QFileDialog, "getExistingDirectory", return_value=str(first_parent)), \
                 patch.object(QInputDialog, "getText", return_value=("Neues Buch", True)):
                window.create_notebook()
            created = first_parent / "Neues Buch"
            self.assertEqual(window.notebook, created)
            self.assertTrue(created.is_dir())
            with patch.object(QFileDialog, "getExistingDirectory", return_value=str(first_parent)), \
                 patch.object(QInputDialog, "getText", return_value=("Neues Buch", True)), \
                 patch.object(QMessageBox, "critical") as error:
                window.create_notebook()
                error.assert_called_once()
            self.assertEqual(window.notebook, created)
            with patch.object(QInputDialog, "getText", return_value=("Neue Seite", True)):
                window.create_page()
            window.editor.setPlainText("# Neuer Inhalt")
            with patch.object(QFileDialog, "getExistingDirectory", return_value=str(existing)):
                window.open_notebook()
            self.assertEqual((created / "Neue Seite.md").read_text(encoding="utf-8"), "# Neuer Inhalt")
            self.assertEqual(window.notebook, existing)
            self.assertEqual(window.tree.topLevelItemCount(), 1)
            window.tree.setCurrentItem(window.tree.topLevelItem(0))
            self.assertEqual(window.editor.toPlainText(), "# Alte Notiz")
            window.close()
            reopened = MainWindow()
            self.assertEqual(reopened.notebook, existing)
            self.assertEqual(reopened.tree.topLevelItemCount(), 1)
            reopened.close()

    def test_missing_last_notebook_is_not_recreated(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "fehlt"
            self.settings.setValue("last_notebook", str(missing))
            with patch.object(QMessageBox, "critical") as error:
                window = MainWindow()
                error.assert_called_once()
            self.assertIsNone(window.notebook)
            self.assertFalse(missing.exists())
            window.close()

    def test_cancel_and_failed_save_do_not_switch_or_create(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = NoteStore(root)
            notebook = store.create_notebook("Buch")
            store.create_page(notebook, "Seite")
            window = MainWindow()
            self.assertTrue(window.open_notebook_path(notebook))
            window.tree.setCurrentItem(window.tree.topLevelItem(0))
            window.editor.setPlainText("Noch ungespeichert")
            with patch.object(window.store, "save_page", side_effect=PermissionError("Kein Zugriff")), \
                 patch.object(QMessageBox, "critical"), \
                 patch.object(QFileDialog, "getExistingDirectory") as dialog:
                window.create_notebook()
                window.open_notebook()
                dialog.assert_not_called()
            self.assertEqual(window.notebook, notebook)
            self.assertEqual(window.editor.toPlainText(), "Noch ungespeichert")
            self.assertTrue(window.save_current())
            with patch.object(QFileDialog, "getExistingDirectory", return_value=""):
                window.create_notebook()
                window.open_notebook()
            self.assertEqual(window.notebook, notebook)
            with patch.object(QMessageBox, "critical") as error:
                self.assertFalse(window.open_notebook_path(root / "nicht vorhanden"))
                error.assert_called_once()
            self.assertEqual(window.notebook, notebook)
            window.close()


if __name__ == "__main__":
    unittest.main()
