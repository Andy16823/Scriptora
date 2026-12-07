"""Dateisystemzugriff fuer Notizbuecher und Markdown-Seiten."""

import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import uuid
from zipfile import ZIP_DEFLATED, ZipFile

from PySide6.QtCore import QFile


_INVALID_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
# Windows junctions are mount-point reparse points, not always reported as symlinks.
_WINDOWS_MOUNT_POINT = 0xA0000003
_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL"} | {
    f"{prefix}{number}" for prefix in ("COM", "LPT") for number in range(1, 10)
}


def validate_name(name: str) -> str:
    name = name.strip()
    if (
        not name
        or name in {".", ".."}
        or name.endswith(".")
        or _INVALID_NAME.search(name)
        or name.split(".", 1)[0].upper() in _RESERVED_NAMES
    ):
        raise ValueError("Enter a valid name without special characters such as / or :.")
    return name


class NoteStore:
    def __init__(self, root: Path) -> None:
        self.root = root.expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def notebooks(self) -> list[Path]:
        return sorted(
            (path for path in self.root.iterdir() if path.is_dir() and not path.name.startswith(".")),
            key=lambda path: path.name.casefold(),
        )

    def pages(self, notebook: Path) -> list[Path]:
        return sorted(
            (path for path in notebook.iterdir() if path.is_file() and path.suffix.lower() == ".md"),
            key=lambda path: path.stem.casefold(),
        )

    def documents(self, notebook: Path) -> list[Path]:
        return sorted(
            (path for path in notebook.iterdir() if path.is_file() and path.suffix.lower() in {".md", ".pdf"}),
            key=lambda path: path.name.casefold(),
        )

    def create_notebook(self, name: str) -> Path:
        path = self.root / validate_name(name)
        path.mkdir()
        return path

    def create_page(self, notebook: Path, name: str) -> Path:
        path = notebook / (validate_name(name) + ".md")
        with path.open("x", encoding="utf-8", newline="\n") as file:
            file.write(f"# {name.strip()}\n\n")
        return path

    def read_page(self, path: Path) -> str:
        return path.read_text(encoding="utf-8")

    def save_page(self, path: Path, text: str) -> None:
        # Replace only after a complete write; a failed write preserves the original.
        temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        try:
            with temporary.open("x", encoding="utf-8", newline="\n") as file:
                file.write(text)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)

    def export_notebook(self, notebook: Path, destination: Path, *, overwrite: bool = False) -> None:
        notebook = notebook.resolve(strict=True)
        destination = destination.parent.resolve(strict=True) / destination.name
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w+b", prefix=".skriptora-export-", suffix=".tmp",
                dir=destination.parent, delete=False,
            ) as output:
                temporary = Path(output.name)
                with ZipFile(output, "w", compression=ZIP_DEFLATED, strict_timestamps=False) as archive:
                    directories = [notebook]
                    while directories:
                        directory = directories.pop()
                        with os.scandir(directory) as entries:
                            for entry in entries:
                                path = Path(entry.path)
                                if path == destination or path == temporary:
                                    continue
                                info = entry.stat(follow_symlinks=False)
                                if stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0) == _WINDOWS_MOUNT_POINT:
                                    raise OSError(f"Links cannot be exported: {path}")
                                name = path.relative_to(notebook).as_posix()
                                if stat.S_ISDIR(info.st_mode):
                                    archive.write(path, name + "/")
                                    directories.append(path)
                                elif stat.S_ISREG(info.st_mode):
                                    archive.write(path, name)
                                else:
                                    raise OSError(f"Unsupported file type: {path}")
            if overwrite:
                temporary.replace(destination)
            else:
                file = QFile(str(temporary))
                if not file.rename(str(destination)):
                    raise OSError(file.errorString())
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def add_image(self, notebook: Path, source: Path) -> Path:
        assets = notebook / "assets"
        assets.mkdir(exist_ok=True)
        target = assets / source.name
        if target.exists():
            target = assets / f"{source.stem}-{uuid.uuid4().hex[:8]}{source.suffix}"
        shutil.copy2(source, target)
        return target

    def import_pdf(self, notebook: Path, source: Path) -> Path:
        if source.suffix.lower() != ".pdf":
            raise ValueError("Select a PDF file.")
        if source.resolve() == (notebook / source.name).resolve():
            if not source.is_file():
                raise FileNotFoundError(f"PDF file not found: {source}")
            return source
        return self._copy_unique(source, notebook, source.stem)

    def duplicate_document(self, source: Path) -> Path:
        return self._copy_unique(source, source.parent, f"{source.stem} Copy")

    def _copy_unique(self, source: Path, directory: Path, stem: str) -> Path:
        with source.open("rb") as input_file:
            number = 0
            while True:
                name = f"{stem}{source.suffix}" if number == 0 else f"{stem} ({number}){source.suffix}"
                target = directory / name
                try:
                    output_file = target.open("xb")
                except FileExistsError:
                    number += 1
                    continue
                try:
                    with output_file:
                        shutil.copyfileobj(input_file, output_file)
                except OSError:
                    target.unlink(missing_ok=True)
                    raise
                return target

    def rename_document(self, source: Path, name: str) -> Path:
        name = name.strip()
        if name.lower().endswith(source.suffix.lower()):
            name = name[:-len(source.suffix)]
        target = source.with_name(validate_name(name) + source.suffix)
        if source.name == target.name:
            if not source.is_file():
                raise FileNotFoundError(f"File not found: {source}")
            return source
        file = QFile(str(source))
        if not file.rename(str(target)):
            raise OSError(file.errorString())
        return target

    def trash_document(self, source: Path) -> None:
        file = QFile(str(source))
        if not file.moveToTrash():
            raise OSError(file.errorString())
