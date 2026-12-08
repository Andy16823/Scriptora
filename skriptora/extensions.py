"""Extension API and loading of trusted local Python extensions."""

from dataclasses import dataclass
import importlib.util
from pathlib import Path
import sys
from typing import Callable, Literal, TYPE_CHECKING
from uuid import uuid4

from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QMenu, QPlainTextEdit, QToolButton

if TYPE_CHECKING:
    from .window import MainWindow


@dataclass(frozen=True)
class EditorChange:
    editor: QPlainTextEdit
    page: Path
    cursor_position: int
    selection_start: int
    selection_end: int


EventName = Literal[
    "notebook_created", "notebook_opened", "page_created", "page_opened",
    "page_saved", "page_exported", "notebook_exported",
]
EVENT_NAMES = frozenset({
    "notebook_created", "notebook_opened", "page_created", "page_opened",
    "page_saved", "page_exported", "notebook_exported",
})


@dataclass(frozen=True)
class ExtensionEvent:
    name: EventName
    notebook: Path
    page: Path | None = None
    destination: Path | None = None


def extension_directory() -> Path:
    if getattr(sys, "frozen", False):
        executable = Path(sys.executable).resolve()
        if sys.platform == "darwin" and executable.parent.name == "MacOS" and executable.parent.parent.name == "Contents":
            return executable.parent.parent.parent.parent / "extensions"
        return executable.parent / "extensions"
    return Path(__file__).resolve().parent.parent / "extensions"


def _remove_extension_modules(name: str) -> None:
    for module_name in tuple(sys.modules):
        if module_name == name or module_name.startswith(name + "."):
            del sys.modules[module_name]


class ExtensionAPI:
    """Access to the editor and supported UI contributions for one extension."""

    def __init__(self, window: "MainWindow", name: str) -> None:
        self.window = window
        self.name = name
        self.editor = window.editor
        self._actions: list[QAction] = []
        self._menus: list[QMenu] = []
        self._subscriptions: list[Callable[[], None]] = []
        self._page_actions: list[QAction] = []
        self._event_subscriptions: list[tuple[EventName, Callable[[ExtensionEvent], None]]] = []

    def menus(self) -> tuple[QMenu, ...]:
        return tuple(menu for action in self.window.menuBar().actions() if (menu := action.menu()) is not None)

    def add_menu(self, title: str) -> QMenu:
        menu = self.window.menuBar().addMenu(title)
        self._menus.append(menu)
        return menu

    def _invoke(self, callback: Callable, *args: object) -> None:
        try:
            callback(*args)
        except Exception as error:
            self.window._error(f"Extension {self.name} failed", error)

    def add_menu_action(
        self, menu: QMenu, title: str, callback: Callable[[], None], *, page_required: bool = False,
    ) -> QAction:
        action = menu.addAction(title)
        action.triggered.connect(lambda _checked=False: self._invoke(callback))
        self._actions.append(action)
        if page_required:
            self._page_actions.append(action)
            action.setEnabled(self.window.current_page is not None)
        return action

    def _toolbar_action(self, title: str, icon: str | Path, page_required: bool) -> QAction:
        path = Path(icon)
        if not path.is_file():
            raise FileNotFoundError(f"Extension icon not found: {path}")
        action = QAction(QIcon(str(path)), title, self.window)
        action.setToolTip(title)
        self.window.toolbar.addAction(action)
        self._actions.append(action)
        if page_required:
            self._page_actions.append(action)
            action.setEnabled(self.window.current_page is not None)
        return action

    def add_toolbar_action(
        self, title: str, icon: str | Path, callback: Callable[[], None], *, page_required: bool = False,
    ) -> QAction:
        action = self._toolbar_action(title, icon, page_required)
        action.triggered.connect(lambda _checked=False: self._invoke(callback))
        return action

    def add_toolbar_menu(self, title: str, icon: str | Path, *, page_required: bool = False) -> QMenu:
        action = self._toolbar_action(title, icon, page_required)
        menu = QMenu(title, self.window)
        action.setMenu(menu)
        button = self.window.toolbar.widgetForAction(action)
        if isinstance(button, QToolButton):
            button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._menus.append(menu)
        return menu

    def on_editor_change(self, callback: Callable[[EditorChange], None]) -> Callable[[], None]:
        def changed() -> None:
            page = self.window.current_page
            if page is not None:
                cursor = self.editor.textCursor()
                self._invoke(callback, EditorChange(
                    self.editor, page, cursor.position(), cursor.selectionStart(), cursor.selectionEnd(),
                ))

        self.editor.textChanged.connect(changed)
        self._subscriptions.append(changed)

        def unsubscribe() -> None:
            if changed in self._subscriptions:
                self.editor.textChanged.disconnect(changed)
                self._subscriptions.remove(changed)

        return unsubscribe

    def set_page_enabled(self, enabled: bool) -> None:
        for action in self._page_actions:
            action.setEnabled(enabled)

    def on_event(
        self, name: EventName, callback: Callable[[ExtensionEvent], None],
    ) -> Callable[[], None]:
        if name not in EVENT_NAMES:
            raise ValueError(f"Unknown extension event: {name}")
        subscription = (name, callback)
        self._event_subscriptions.append(subscription)

        def unsubscribe() -> None:
            if subscription in self._event_subscriptions:
                self._event_subscriptions.remove(subscription)

        return unsubscribe

    def emit(self, event: ExtensionEvent) -> None:
        for name, callback in tuple(self._event_subscriptions):
            if name == event.name:
                self._invoke(callback, event)

    def dispose(self) -> None:
        for subscription in self._subscriptions:
            self.editor.textChanged.disconnect(subscription)
        self._subscriptions.clear()
        for action in self._actions:
            for widget in action.associatedObjects():
                widget.removeAction(action)
            action.deleteLater()
        for menu in self._menus:
            self.window.menuBar().removeAction(menu.menuAction())
            menu.deleteLater()
        self._actions.clear()
        self._menus.clear()
        self._page_actions.clear()
        self._event_subscriptions.clear()


class ExtensionManager:
    def __init__(self, window: "MainWindow") -> None:
        self.window = window
        self._extensions: list[ExtensionAPI] = []
        self._loaded_paths: set[Path] = set()

    def activate(self, name: str, activate: Callable[[ExtensionAPI], None]) -> bool:
        api = ExtensionAPI(self.window, name)
        try:
            activate(api)
        except Exception as error:
            api.dispose()
            self.window._error(f"Could not load extension {name}", error)
            return False
        self._extensions.append(api)
        return True

    def load_local(self, *, missing_ok: bool = True) -> tuple[int, int]:
        directory = extension_directory()
        if not directory.exists():
            if not missing_ok:
                self.window._error("Could not read extensions directory", FileNotFoundError(str(directory)))
                return 0, 1
            return 0, 0
        try:
            paths = sorted(path for path in directory.iterdir() if path.is_dir() and not path.name.startswith("."))
        except OSError as error:
            self.window._error("Could not read extensions directory", error)
            return 0, 1
        loaded = 0
        failed = 0
        for path in paths:
            try:
                path = path.resolve()
            except OSError as error:
                self.window._error(f"Could not load extension {path.name}", error)
                failed += 1
                continue
            if path in self._loaded_paths:
                continue
            self._loaded_paths.add(path)
            name = f"_skriptora_extension_{uuid4().hex}"
            try:
                entrypoint = path / "__init__.py"
                if not entrypoint.is_file():
                    raise FileNotFoundError(f"Extension entry point not found: {entrypoint}")
                spec = importlib.util.spec_from_file_location(
                    name, entrypoint, submodule_search_locations=[str(path)]
                )
                if spec is None or spec.loader is None:
                    raise ImportError(f"Cannot load {path}")
                module = importlib.util.module_from_spec(spec)
                sys.modules[name] = module
                spec.loader.exec_module(module)
                activate = module.activate
                if not callable(activate):
                    raise TypeError("activate must be callable")
            except Exception as error:
                _remove_extension_modules(name)
                self._loaded_paths.remove(path)
                self.window._error(f"Could not load extension {path.name}", error)
                failed += 1
                continue
            if self.activate(path.name, activate):
                self.window.destroyed.connect(lambda _object=None, name=name: _remove_extension_modules(name))
                loaded += 1
            else:
                _remove_extension_modules(name)
                self._loaded_paths.remove(path)
                failed += 1
        return loaded, failed

    def set_page_enabled(self, enabled: bool) -> None:
        for extension in self._extensions:
            extension.set_page_enabled(enabled)

    def emit(self, event: ExtensionEvent) -> None:
        for extension in tuple(self._extensions):
            extension.emit(event)
