import stat
import tempfile
from types import SimpleNamespace
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from skriptora.rendering import NoteRenderer, _split_math_steps
from skriptora.storage import NoteStore, validate_name


class StorageTests(unittest.TestCase):
    def test_export_notebook_includes_all_content_and_excludes_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = NoteStore(root)
            notebook = store.create_notebook("Buch")
            (notebook / "Notiz.md").write_text("# Inhalt", encoding="utf-8")
            (notebook / ".hidden").write_bytes(b"hidden")
            (notebook / "Übung.txt").write_text("Grüße", encoding="utf-8")
            (notebook / "Skript.pdf").write_bytes(b"pdf")
            (notebook / "assets").mkdir()
            (notebook / "assets" / "bild.png").write_bytes(b"image")
            (notebook / "empty").mkdir()
            destination = notebook / "Backup.zip"
            destination.write_bytes(b"old archive")
            store.export_notebook(notebook, destination, overwrite=True)
            with ZipFile(destination) as archive:
                self.assertEqual(set(archive.namelist()), {
                    "Notiz.md", ".hidden", "Übung.txt", "Skript.pdf", "assets/", "assets/bild.png", "empty/",
                })
                self.assertEqual(archive.read("Notiz.md").decode("utf-8"), "# Inhalt")
                self.assertEqual(archive.read("assets/bild.png"), b"image")
                self.assertEqual(archive.read("Skript.pdf"), b"pdf")
                self.assertEqual(archive.read("Übung.txt").decode("utf-8"), "Grüße")
            self.assertEqual({path.name for path in notebook.iterdir()}, {
                "Notiz.md", ".hidden", "Übung.txt", "Skript.pdf", "assets", "empty", "Backup.zip",
            })

    def test_export_failure_preserves_existing_destination_and_cleans_up(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = NoteStore(root)
            notebook = store.create_notebook("Buch")
            (notebook / "Note.md").write_text("Inhalt", encoding="utf-8")
            destination = root / "Backup.zip"
            destination.write_bytes(b"original")
            with patch.object(ZipFile, "write", side_effect=OSError("read failure")):
                with self.assertRaisesRegex(OSError, "read failure"):
                    store.export_notebook(notebook, destination)
            self.assertEqual(destination.read_bytes(), b"original")
            self.assertEqual({path.name for path in root.iterdir()}, {"Buch", "Backup.zip"})

    def test_export_rejects_links_without_replacing_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = NoteStore(root)
            notebook = store.create_notebook("Buch")
            destination = root / "Backup.zip"
            destination.write_bytes(b"original")
            for mode, tag in ((stat.S_IFLNK, 0), (stat.S_IFDIR, 0xA0000003)):
                entry = SimpleNamespace(
                    path=str(notebook / "link"),
                    stat=lambda follow_symlinks: SimpleNamespace(st_mode=mode, st_reparse_tag=tag),
                )
                with self.subTest(mode=mode, tag=tag), patch("skriptora.storage.os.scandir") as scan:
                    scan.return_value.__enter__.return_value = [entry]
                    with self.assertRaisesRegex(OSError, "Links cannot be exported"):
                        store.export_notebook(notebook, destination, overwrite=True)
            self.assertEqual(destination.read_bytes(), b"original")

    def test_export_does_not_replace_unconfirmed_existing_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = NoteStore(root)
            notebook = store.create_notebook("Buch")
            (notebook / "Note.md").write_text("Note", encoding="utf-8")
            destination = root / "Backup.zip"
            destination.write_bytes(b"original")
            with self.assertRaises(OSError):
                store.export_notebook(notebook, destination)
            self.assertEqual(destination.read_bytes(), b"original")

    def test_create_save_and_reopen(self):
        with tempfile.TemporaryDirectory() as directory:
            store = NoteStore(Path(directory))
            notebook = store.create_notebook("Analysis")
            page = store.create_page(notebook, "Integrale")
            store.save_page(page, "# Integral\n\n$\\int_0^1 x dx$\n")
            self.assertEqual(store.read_page(page), "# Integral\n\n$\\int_0^1 x dx$\n")
            self.assertEqual(store.notebooks(), [notebook])
            self.assertEqual(store.pages(notebook), [page])
            with self.assertRaises(FileExistsError):
                store.create_page(notebook, "Integrale")

    def test_invalid_names_and_duplicate_images(self):
        for name in ("", "..", "a/b", "CON", "name."):
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate_name(name)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = NoteStore(root / "notes")
            notebook = store.create_notebook("Buch")
            image = root / "bild.png"
            image.write_bytes(b"first")
            first = store.add_image(notebook, image)
            image.write_bytes(b"second")
            second = store.add_image(notebook, image)
            self.assertNotEqual(first, second)
            self.assertEqual(first.read_bytes(), b"first")
            self.assertEqual(second.read_bytes(), b"second")

    def test_import_pdf_and_list_documents_without_overwriting(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = NoteStore(root)
            notebook = store.create_notebook("Buch")
            page = store.create_page(notebook, "Notiz")
            source = root / "Skript.PDF"
            source.write_bytes(b"first")
            first = store.import_pdf(notebook, source)
            source.write_bytes(b"second")
            second = store.import_pdf(notebook, source)
            self.assertEqual(first.read_bytes(), b"first")
            self.assertEqual(second.read_bytes(), b"second")
            self.assertEqual(second.name, "Skript (1).PDF")
            self.assertEqual(store.import_pdf(notebook, first), first)
            self.assertEqual(set(store.documents(notebook)), {page, first, second})
            self.assertEqual(store.pages(notebook), [page])
            with self.assertRaises(ValueError):
                store.import_pdf(notebook, root / "bild.png")
            with self.assertRaises(FileNotFoundError):
                store.import_pdf(notebook, root / "fehlt.pdf")
            with patch("skriptora.storage.shutil.copyfileobj", side_effect=OSError("Schreibfehler")):
                with self.assertRaises(OSError):
                    store.import_pdf(notebook, source)
            self.assertFalse((notebook / "Skript (2).PDF").exists())

    def test_rename_and_duplicate_documents_without_overwriting(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = NoteStore(root)
            source = root / "Notiz.md"
            source.write_text("Inhalt", encoding="utf-8")
            duplicate = store.duplicate_document(source)
            second = store.duplicate_document(source)
            self.assertEqual(duplicate.name, "Notiz Copy.md")
            self.assertEqual(second.name, "Notiz Copy (1).md")
            self.assertEqual(second.read_text(encoding="utf-8"), "Inhalt")
            with self.assertRaises(OSError):
                store.rename_document(source, duplicate.name)
            self.assertEqual(source.read_text(encoding="utf-8"), "Inhalt")
            self.assertEqual(duplicate.read_text(encoding="utf-8"), "Inhalt")
            with self.assertRaises(ValueError):
                store.rename_document(source, "../falsch")
            renamed = store.rename_document(source, "notiz.MD")
            self.assertEqual(renamed.name, "notiz.md")
            self.assertEqual(renamed.read_text(encoding="utf-8"), "Inhalt")

    def test_trash_error_is_reported_without_deleting_file(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "Notiz.md"
            source.write_text("Inhalt", encoding="utf-8")
            store = NoteStore(Path(directory))
            with patch("skriptora.storage.QFile") as file:
                file.return_value.moveToTrash.return_value = False
                file.return_value.errorString.return_value = "Papierkorb nicht verfügbar"
                with self.assertRaisesRegex(OSError, "Papierkorb nicht verfügbar"):
                    store.trash_document(source)
            self.assertEqual(source.read_text(encoding="utf-8"), "Inhalt")


class RenderingTests(unittest.TestCase):
    def test_preview_source_anchors_do_not_change_export(self):
        renderer = NoteRenderer()
        source = "# Erste\n\nText\n\n$$\nx^2\n$$\n\n# Letzte"
        preview = renderer.render(source, source_positions=True)
        self.assertIn('data-line="0"', preview)
        self.assertIn('data-line="2"', preview)
        self.assertIn('data-line="4"', preview)
        self.assertIn('data-line="8"', preview)
        self.assertNotIn("source-anchor", renderer.render(source))

    def test_matrix_and_top_level_linebreaks(self):
        source = r"""$$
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
        html = NoteRenderer().render(source)
        self.assertNotIn("LaTeX error", html)
        self.assertIn('data-display="true" data-multiline="true"', html)
        self.assertIn("\\begin{pmatrix}", html)
        self.assertIn("b²", html)

    def test_matrix_internal_linebreaks_are_not_split(self):
        html = NoteRenderer().render("$$\n\\begin{pmatrix}1 & 2 \\\\ 3 & 4\\end{pmatrix}\n$$")
        self.assertIn('data-display="true" data-multiline="false"', html)

    def test_commented_and_grouped_linebreaks_do_not_split_block(self):
        source = "$$\n\\text{a \\\\ b} % \\\\ ignored\n+ 1\n$$"
        self.assertIn('data-multiline="false"', NoteRenderer().render(source))

    def test_math_steps_split_only_at_top_level_empty_rows(self):
        matrix = r"\begin{pmatrix} 1 & 2 \\ 3 & 4 \end{pmatrix}"
        source = matrix + r" \\ \\" + "\n" + r"x = 1 \\ x = 2"
        self.assertEqual(_split_math_steps(source), [matrix, r"x = 1 \\ x = 2"])
        for source in (
            matrix,
            r"\text{a \\ \\ b}",
            "a % \\\\\n+ b",
            r"\left( a \\ \\ b \right)",
            r"\newcommand{\x}{a} \\ \\ \x",
            r"\color{red} a \\ \\ b",
        ):
            with self.subTest(source=source):
                self.assertEqual(_split_math_steps(source), [source])

    def test_markdown_and_inline_and_block_math(self):
        html = NoteRenderer().render("# Titel\n\nInline $x^2$.\n\n$$\n\\frac{1}{2}\n$$\n")
        self.assertIn("<h1>Titel</h1>", html)
        self.assertIn('data-display="false" data-multiline="false">x^2', html)
        self.assertIn('data-display="true" data-multiline="false">\\frac{1}{2}', html)

    def test_raw_html_is_not_executed(self):
        html = NoteRenderer().render('<script>alert("x")</script>')
        self.assertNotIn('<script>alert', html)
        self.assertIn("&lt;script&gt;", html)

    def test_latex_source_is_html_escaped(self):
        html = NoteRenderer().render("$x < y$")
        self.assertIn("x &lt; y", html)


if __name__ == "__main__":
    unittest.main()
