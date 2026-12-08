"""Markdown und mathematisches LaTeX für die Vorschau aufbereiten."""

from html import escape
import json
from pathlib import Path
import re

from markdown_it import MarkdownIt
from markdown_it.token import Token
from mdit_py_plugins.dollarmath import dollarmath_plugin


STYLE = """
body { max-width: 860px; margin: 0 auto; padding: 28px 36px;
       color: #24292f; font: 16px/1.65 "Segoe UI", sans-serif; overflow-wrap: anywhere; }
h1, h2 { border-bottom: 1px solid #e6e8eb; padding-bottom: .25em; }
pre { background: #f3f5f7; padding: 14px; overflow-x: auto; border-radius: 6px; }
code { font-family: Consolas, monospace; background: #f3f5f7; }
pre code { background: none; }
blockquote { border-left: 4px solid #cbd5e1; margin-left: 0; padding-left: 16px; color: #526170; }
table { border-collapse: collapse; } th, td { border: 1px solid #d5d9de; padding: 6px 12px; }
img { max-width: 100%; height: auto; }
.math-error { color: #b42318; white-space: pre-wrap; }
@media print { body { padding: 0; } pre, blockquote, img { break-inside: avoid; } }
"""

DARK_STYLE = """
body { background: #1e1e24; color: #dedce6; }
h1, h2 { border-color: #393641; color: #f1edf5; }
a { color: #b7a3ec; }
pre, code { background: #2a2932; }
blockquote { border-color: #716083; color: #b9b2c2; }
th, td { border-color: #504b59; }
.math-error { color: #ff8e8e; }
"""

_TEX_TOKEN = re.compile(r"\\(?:begin|end)\s*\{([^{}]+)\}|\\\\|\\[a-zA-Z]+|\\[\s\S]|[{}%]")


def _top_level_linebreaks(content: str) -> list[tuple[int, int]]:
    brace_depth = 0
    environment_depth = 0
    comment_end = 0
    breaks = []
    for match in _TEX_TOKEN.finditer(content):
        if match.start() < comment_end:
            continue
        token = match.group()
        if token == "%":
            end = content.find("\n", match.end())
            comment_end = len(content) if end == -1 else end
        elif match.group(1) is not None:
            if token.startswith(r"\begin"):
                environment_depth += 1
            else:
                environment_depth = max(0, environment_depth - 1)
        elif token == "{":
            brace_depth += 1
        elif token == "}":
            brace_depth = max(0, brace_depth - 1)
        elif token == r"\\" and brace_depth == 0 and environment_depth == 0:
            breaks.append((match.start(), match.end()))
    return breaks


def _split_math_steps(content: str) -> list[str]:
    # These commands can carry state or delimiters across otherwise separate rows.
    if re.search(
        r"\\(?:left|right|def|gdef|edef|xdef|newcommand|renewcommand|let|"
        r"tag|label|ref|eqref|require|DeclareMathOperator|global|setcounter|"
        r"color|definecolor|displaystyle|textstyle|scriptstyle|scriptscriptstyle)\b", content,
    ):
        return [content]
    breaks = _top_level_linebreaks(content)
    parts = []
    start = 0
    index = 0
    while index + 1 < len(breaks):
        first, second = breaks[index], breaks[index + 1]
        if not content[first[1]:second[0]].strip():
            part = content[start:first[0]].strip()
            if part:
                parts.append(part)
            start = second[1]
            index += 2
        else:
            index += 1
    tail = content[start:].strip()
    if tail:
        parts.append(tail)
    return parts if len(parts) > 1 else [content]


def _render_math(content: str, options: dict) -> str:
    display = bool(options.get("display_mode"))
    multiline = display and bool(_top_level_linebreaks(content))
    parts = _split_math_steps(content) if display else [content]
    split_attribute = (
        ' data-steps="' + escape(json.dumps([
            {"source": part, "multiline": bool(_top_level_linebreaks(part))} for part in parts
        ], ensure_ascii=False), quote=True) + '"'
        if len(parts) > 1 else ""
    )
    return (
        f'<span class="math-source" data-display="{str(display).lower()}" '
        f'data-multiline="{str(multiline).lower()}"{split_attribute}>{escape(content)}</span>'
    )


class NoteRenderer:
    def __init__(self) -> None:
        directory = Path(__file__).parent
        mathjax = directory / "vendor" / "mathjax" / "tex-svg-full.js"
        loader = directory / "mathjax_loader.js"
        preview_sync = directory / "preview_sync.js"
        for path in (mathjax, loader, preview_sync):
            if not path.is_file():
                raise FileNotFoundError(f"Math rendering file not found: {path}")
        self.mathjax_url = escape(mathjax.resolve().as_uri(), quote=True)
        self.loader_url = escape(loader.resolve().as_uri(), quote=True)
        self.preview_sync_url = escape(preview_sync.resolve().as_uri(), quote=True)
        self.markdown = (
            MarkdownIt("commonmark", {"html": False, "linkify": False})
            .enable("table")
            .use(dollarmath_plugin, renderer=_render_math)
        )

    def render(
        self, text: str, *, dark: bool = False, source_positions: bool = False, paginate_math: bool = False,
    ) -> str:
        if source_positions:
            env: dict = {}
            tokens = self.markdown.parse(text, env)
            annotated = []
            for token in tokens:
                if token.level == 0 and token.map is not None and token.nesting >= 0:
                    anchor = Token("html_block", "", 0)
                    anchor.content = f'<span class="source-anchor" data-line="{token.map[0]}"></span>\n'
                    annotated.append(anchor)
                annotated.append(token)
            content = self.markdown.renderer.render(annotated, self.markdown.options, env)
        else:
            content = self.markdown.render(text)
        sync_script = (
            '<style>.source-anchor { display: block; height: 0; }</style>'
            f'<script src="{self.preview_sync_url}"></script>'
            if source_positions else ""
        )
        return (
            '<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f"<style>{STYLE}{DARK_STYLE if dark else ''}</style>"
            f"<script>window.skriptoraPaginateMath = {str(paginate_math).lower()};</script>"
            '<script>window.MathJax = {startup: {typeset: false}, svg: {fontCache: "local"}};</script>'
            f'<script src="{self.mathjax_url}"></script></head><body>{content}'
            f'<script src="{self.loader_url}" onerror="'
            "window.skriptoraMathState='error: MathJax loader is missing.';"
            "document.querySelectorAll('.math-source').forEach(e=>{e.className='math-error';"
            "e.textContent='Math rendering failed: '+e.textContent;})"
            f'"></script>{sync_script}</body></html>'
        )
