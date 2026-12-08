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
Invalid formulas are reported in the preview. Raw HTML in Markdown is deliberately
disabled. External changes to an already open page are not automatically reloaded
and could be overwritten the next time it is saved.

## Structure and extension

- [storage.py](skriptora/storage.py): File access and file operations.
- [highlighting.py](skriptora/highlighting.py): Editor syntax highlighting.
- [rendering.py](skriptora/rendering.py): Markdown and LaTeX rendering and CSS.
- [preview_sync.js](skriptora/preview_sync.js): Preview position synchronization.
- [window.py](skriptora/window.py): Qt interface, preview, and PDF export.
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
