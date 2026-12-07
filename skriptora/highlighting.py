"""Syntaxhervorhebung für Markdown und mathematisches LaTeX."""

import re

from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat, QTextDocument


def _format(color: str, *, bold: bool = False, italic: bool = False) -> QTextCharFormat:
    result = QTextCharFormat()
    result.setForeground(QColor(color))
    if bold:
        result.setFontWeight(QFont.Weight.Bold)
    if italic:
        result.setFontItalic(True)
    return result


class MarkdownHighlighter(QSyntaxHighlighter):
    def __init__(self, document: QTextDocument) -> None:
        super().__init__(document)
        self.heading = _format("#c9adff", bold=True)
        self.marker = _format("#b6a2d8")
        self.bold = _format("#e6d9fc", bold=True)
        self.italic = _format("#d4c6e8", italic=True)
        self.link = _format("#82c7df")
        self.code = _format("#a4c99c")
        self.math = _format("#e8bf87")
        self.command = _format("#f1a7be", bold=True)
        self.rules = (
            (re.compile(r"^ {0,3}#{1,6}(?:\s+|$).*"), self.heading),
            (re.compile(r"^ {0,3}(?:>\s*|[-+*]\s+|\d+[.)]\s+)"), self.marker),
            (re.compile(r"\*\*[^*\n]+\*\*|__[^_\n]+__"), self.bold),
            (re.compile(r"(?<!\*)\*[^*\n]+\*(?!\*)|(?<!_)_[^_\n]+_(?!_)"), self.italic),
            (re.compile(r"!?\[[^\]\n]*\]\([^)\n]*\)"), self.link),
        )
        self.inline_code = re.compile(r"(`+)(?!`)(.+?)(?<!`)\1(?!`)")
        self.inline_math = re.compile(r"(?<![\\$])\$(?!\$)(?:\\.|[^$\\\n])+\$(?!\$)")
        self.block_math = re.compile(r"(?<!\\)\$\$")
        self.tex_command = re.compile(r"\\[a-zA-Z]+")
        self.fence = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")

    def _apply(self, text: str, start: int, end: int, style: QTextCharFormat) -> None:
        # Qt positions use UTF-16 code units rather than Python's Unicode indices.
        first = len(text[:start].encode("utf-16-le")) // 2
        length = len(text[start:end].encode("utf-16-le")) // 2
        self.setFormat(first, length, style)

    def highlightBlock(self, text: str) -> None:
        state = max(0, self.previousBlockState())
        fence = self.fence.match(text)
        if state >= 6:
            self._apply(text, 0, len(text), self.code)
            if fence and (fence.group(1)[0] == ("~" if state % 2 else "`")
                          and len(fence.group(1)) >= state // 2 and not fence.group(2).strip()):
                state = 0
            self.setCurrentBlockState(state)
            return
        if state == 0 and fence:
            marker = fence.group(1)
            self._apply(text, 0, len(text), self.code)
            self.setCurrentBlockState(len(marker) * 2 + (marker[0] == "~"))
            return

        for pattern, style in self.rules:
            for match in pattern.finditer(text):
                self._apply(text, match.start(), match.end(), style)

        code_matches = list(self.inline_code.finditer(text))
        math_ranges = []
        start = 0 if state == 1 else None
        for match in self.block_math.finditer(text):
            if any(code.start() <= match.start() < code.end() for code in code_matches):
                continue
            if start is None:
                start = match.start()
            else:
                math_ranges.append((start, match.end()))
                start = None
        if start is not None:
            math_ranges.append((start, len(text)))
        self.setCurrentBlockState(1 if start is not None else 0)
        math_ranges.extend((match.start(), match.end()) for match in self.inline_math.finditer(text))
        for first, last in math_ranges:
            self._apply(text, first, last, self.math)
            for command in self.tex_command.finditer(text, first, last):
                self._apply(text, command.start(), command.end(), self.command)
        for match in code_matches:
            self._apply(text, match.start(), match.end(), self.code)
