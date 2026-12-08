"""Toolbar menu for frequently used mathematical LaTeX."""

from pathlib import Path

from skriptora.extensions import ExtensionAPI


def activate(api: ExtensionAPI) -> None:
    icon = Path(__file__).parent / "formula.svg"
    menu = api.add_toolbar_menu("Insert LaTeX formula", icon, page_required=True)
    templates = (
        ("Inline formula", "$  $"),
        ("Display formula", "$$\n\n$$"),
        ("Fraction", r"\frac{a}{b}"),
        ("Square root", r"\sqrt{x}"),
        ("Power", r"x^{2}"),
        ("Subscript", r"x_{i}"),
        ("Sum", r"\sum_{i=1}^{n}"),
        ("Integral", r"\int_{a}^{b}"),
        ("Limit", r"\lim_{x \to 0}"),
        ("Matrix", "\\begin{pmatrix}\na & b \\\\\nc & d\n\\end{pmatrix}"),
    )
    for title, text in templates:
        api.add_menu_action(menu, title, lambda text=text: api.editor.insertPlainText(text))
