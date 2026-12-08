# Skriptora

A small, local desktop app for study notes with Markdown, mathematical formulas,
images, a preview, PDF export, and notebook backup. Notes are ordinary files on your
computer; no account or cloud service is required.

## License

Skriptora is licensed under the [GNU General Public License, version 3 only](LICENSE).
Bundled third-party components retain their own licenses, linked below.

## Project website

The static website is in [`docs/`](docs/). To publish it with GitHub Pages,
push the directory to GitHub, then select **Settings → Pages → Deploy from a
branch**, choose `main` and the `/docs` folder, and save. Edit
[`docs/config.js`](docs/config.js) to configure the repository, source download,
license, donation, imprint, and privacy URLs. Empty links are shown as unavailable
until configured. Review the imprint and privacy notice for accuracy and legal
requirements before publishing and whenever the site's services change. The download
link currently provides a source ZIP, not an installer.

GitHub Actions builds Windows, Linux, and macOS packages on every push to `main`;
find them under the run's **Artifacts** on the repository's Actions page. Pushing
a version tag such as `v0.1.0` builds the same packages and creates a draft GitHub
Release, which you can review and publish when ready.

## Getting started

You need Python 3.10 or newer with `pip` and the `venv` module. The Python command
must be available as `python` on Windows or `python3` on Linux/macOS.

- **Windows:** Double-click `start.bat` or run `.\start.bat` in PowerShell.
- **Linux/macOS:** Run `sh start.sh` in the project directory.

On the first launch, the script creates a `.venv` virtual environment in the project
directory and installs Skriptora and its dependencies. This requires an internet
connection; Qt is a large dependency, so installation can take a while. After that,
the same command starts the app offline.

If installation fails, resolve the reported error and try again. After changing the
dependencies in `pyproject.toml`, reinstall them with
`.\.venv\Scripts\python.exe -m pip install -e .` on Windows, or
`.venv/bin/python -m pip install -e .` on Linux/macOS. If you move the project to
another operating system, recreate `.venv` for that system.

## Usage

1. Select **File → Create notebook** to choose a location and enter a name. The app
   creates a new folder there. Alternatively, use **File → Open notebook** to open
   an existing notebook folder.
2. Select **+ Page** to create a page and write in the editor. Markdown and LaTeX
   are highlighted. The preview on the right roughly follows the editor position
   while editing and scrolling; you can also scroll the preview independently.
   Use **View → Show preview** (`Ctrl+Shift+P`) to hide or restore it.
   Enable **View → Show PDF page layout** to see actual A4 pages using the
   same layout and margins as PDF export. It updates after a short pause while
   typing; the continuous preview remains available when the option is off.
   The page layout is generated locally and may take longer for large notes;
   scroll it independently of the editor.
3. **Insert image** copies an image to the notebook's `assets` folder and inserts
   a relative Markdown reference at the cursor, so the image remains available
   when the notebook is exported as ZIP and extracted elsewhere.
4. **Export as PDF** exports the current editor contents, including formulas and
   images, to A4 pages with 20 mm margins. `Ctrl+S` saves immediately; otherwise
   the page is saved automatically after a short pause.
5. Use **File → Import PDF** to copy a PDF into the open notebook. PDFs already
   in the notebook folder also appear in the file list. Click one to view it
   read-only in Skriptora; use **File → Open PDF in default application** or
   right-click to open it externally. Select **File → Refresh file list** or press
   `F5` to see files added outside the app. Imported files with existing names
   receive a number.
6. Use the file list's context menu or the **File** menu to rename, duplicate, or
   move notes and PDFs to the trash after confirmation. Duplicating does not
   overwrite existing files. If the trash is unavailable, an error is shown and
   the file is not permanently deleted. References in other notes are not updated
   automatically when a file is renamed or deleted.
7. Use **File → Export notebook as ZIP** to back up the entire notebook, including
   subfolders and empty directories. Unsaved changes are saved first. The ZIP is
   **not encrypted**. If the destination is inside the notebook, the destination
   file itself is excluded. Symbolic links and directory junctions are not
   supported; the export reports an error instead of silently omitting them.

A notebook is a single folder in any location; no additional JSON file is needed.
Its top-level `.md` files appear as pages, and PDFs in the same folder appear in
the file list. One notebook is open at a time; it reopens on the next launch.
Creating notebooks and pages never overwrites an existing name. Existing notebooks
and the saved selection remain available after the rename from Docfx to Skriptora.

Notebooks from earlier versions remain unchanged: open the individual notebook
subfolder, for example `Documents\Studiennotizen\Analysis`, not the parent
collection folder. Images are stored in the `assets` subfolder; back up the
entire notebook folder, including its images, regularly.

Markdown example:

```markdown
# Integral calculus

An inline formula: $f(x) = x^2$.

A displayed formula:

$$
\int_0^1 x^2\,dx = \frac{1}{3}
$$

- First item
- Second item
```

Formulas between `$...$` and `$$...$$` are rendered locally with MathJax. In
displayed formulas, `\\` creates a line break; line breaks inside a matrix such
as `pmatrix` remain part of the matrix. Mathematical LaTeX is supported, but
**not a complete LaTeX document**, and not every LaTeX command or package.
For PDF export and page layout preview, top-level empty rows (`\\ \\`) between
calculation steps allow page breaks; matrices remain intact. Some formulas with
shared delimiters, definitions or references remain a single block.
Invalid formulas are reported in the preview. Raw HTML in Markdown is deliberately
disabled. External changes to an already open page are not automatically reloaded
and could be overwritten the next time it is saved.

## Extensions

The included formula extension adds an icon to the toolbar with LaTeX templates. A
template is inserted at the editor cursor and replaces any selected text. Use
the inline or display formula templates to add the Markdown math delimiters.

Skriptora loads trusted local Python extensions from the `extensions` folder
next to the application: next to `Skriptora.exe` on Windows, next to the
`Skriptora` executable on Linux, and next to `Skriptora.app` on macOS. When
running from a source checkout, use its top-level `extensions` folder. Each
immediate subfolder is a separate extension with an `__init__.py` defining
`activate(api)`. Relative imports and extension resources can reside in that
subfolder. Extensions load in folder-name order at startup. Choose
**Extensions → Load new extensions** to load added folders while Skriptora is
running. Already active extensions are not reloaded; restart to pick up their
changes. Failed extensions can be fixed and retried with the same menu action.
Extensions previously installed as individual `.py` files in the user
configuration directory must be moved into separate folders as `__init__.py`
inside the application `extensions` folder.
Extensions execute arbitrary Python with the user's full permissions; install
only code you trust and protect the extension folder from untrusted changes.
They are not sandboxed.

```python
def activate(api):
    insert = next(menu for menu in api.menus() if menu.title() == "Insert")
    api.add_menu_action(insert, "Insert greeting",
                        lambda: api.editor.insertPlainText("Hello"),
                        page_required=True)
    api.on_editor_change(lambda event: print(event.page, event.cursor_position))
```

`api.editor` is the current `QPlainTextEdit`. `api.menus()` returns the
existing top-level Qt menus; `api.add_menu(title)` adds one.
`api.add_menu_action(menu, title, callback, page_required=False)` adds an
action. `api.add_toolbar_action(title, icon, callback, page_required=False)`
adds an icon button, and `api.add_toolbar_menu(title, icon, page_required=False)`
adds a dropdown menu to populate with `add_menu_action`. Icons are file paths,
for example a path relative to the extension's `__file__`. Page-required
actions are enabled only while a Markdown page is open.

`api.on_editor_change(callback)` subscribes to editor text changes and returns
an unsubscribe function. Its event contains `editor`, `page`, `cursor_position`,
`selection_start`, and `selection_end`. Positions use Qt's UTF-16 document
offsets. Programmatic edits also produce events; page loading and clearing do
not. An extension that modifies text from its callback must prevent recursion
itself. Loading and callback errors are shown to the user.

`api.on_event(name, callback)` subscribes to a completed operation and returns
an unsubscribe function. Supported names are `notebook_created`,
`notebook_opened`, `page_created`, `page_opened`, `page_saved`,
`page_exported` (PDF), and `notebook_exported` (ZIP). The callback receives an
event with `name`, `notebook`, `page`, and `destination` paths; `page` and
`destination` are `None` when not applicable. A save event is emitted only
when a modified page is actually written, including autosaves. An export event
is emitted only after a successful export; for PDF it identifies the page
captured when export started. Creation events occur before the new notebook or
page is opened. Cancelled and failed operations do not emit success events.
Callbacks run synchronously on the GUI thread and should not block it. If a
save callback edits the page again, it remains unsaved and navigation is
interrupted until those edits are saved.

## Structure and extension

- [storage.py](skriptora/storage.py): File access and file operations.
- [highlighting.py](skriptora/highlighting.py): Editor syntax highlighting.
- [rendering.py](skriptora/rendering.py): Markdown and LaTeX rendering and CSS.
- [preview_sync.js](skriptora/preview_sync.js): Preview position synchronization.
- [window.py](skriptora/window.py): Qt interface, preview, and PDF export.
- [extensions.py](skriptora/extensions.py): Extension API and folder loader.
- [extensions](extensions/): Separately loaded extensions, including LaTeX.
- [theme.py](skriptora/theme.py): Interface colors and styling.
- [app.py](skriptora/app.py): Application entry point.
- [tests](tests/): Storage, rendering, and desktop workflow tests.

The interface uses PySide6 and Qt WebEngine, Markdown is processed with
`markdown-it-py`, and mathematical LaTeX is rendered with the bundled
[MathJax 3.2.2](https://www.mathjax.org/)
([Apache-2.0 license](skriptora/vendor/mathjax/LICENSE)). Formulas are exported
to PDFs as SVG graphics and are not searchable as text. Storage and rendering can
be extended independently. The bundled icons are from
[Bootstrap Icons](https://icons.getbootstrap.com/) under the
[MIT license](skriptora/icons/LICENSE.txt); their fill color was adapted for the
dark theme.

Run the tests in the virtual environment:

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Desktop tests start Qt and WebEngine and also test a real PDF export.
