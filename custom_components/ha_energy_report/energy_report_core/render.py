"""Render ReportData to HTML (Jinja2) and PDF (WeasyPrint, optional)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .models import ReportData

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"

CURRENCY_SYMBOLS = {"EUR": "€", "USD": "$", "GBP": "£", "CHF": "CHF ", "JPY": "¥"}


def _fix_macos_homebrew_library_path() -> None:
    """WeasyPrint's cffi bindings don't find Homebrew's Pango/GObject libs on
    macOS unless they're on the dynamic linker's fallback path (Homebrew's
    /opt/homebrew/lib isn't searched by default). Only relevant standalone.
    """
    if sys.platform != "darwin" or os.environ.get("DYLD_FALLBACK_LIBRARY_PATH"):
        return
    for candidate in ("/opt/homebrew/lib", "/usr/local/lib"):
        if Path(candidate).is_dir():
            os.environ["DYLD_FALLBACK_LIBRARY_PATH"] = candidate
            break


def _fmt_number(value: float, decimals: int = 1) -> str:
    return f"{value:,.{decimals}f}"


def _fmt_money(value: float, currency: str) -> str:
    return f"{CURRENCY_SYMBOLS.get(currency, currency + ' ')}{value:,.2f}"


def render_html(report: ReportData) -> str:
    """Render a self-contained HTML page (stylesheet and icons inlined)."""
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html", "j2"]),
    )
    env.filters["number"] = _fmt_number
    env.filters["money"] = _fmt_money
    template = env.get_template("report.html.j2")
    return template.render(report=report)


def pdf_support_error() -> str | None:
    """Return why PDF rendering is unavailable, or None if WeasyPrint works.

    WeasyPrint needs Pango/fontconfig system libraries, which e.g. the Home
    Assistant OS/Container image doesn't ship. Importing it then raises OSError.
    """
    _fix_macos_homebrew_library_path()
    try:
        import weasyprint  # noqa: F401
    except ImportError:
        return "WeasyPrint is not installed"
    except OSError as err:
        return f"WeasyPrint can't load its system libraries ({err})"
    return None


def render_pdf_bytes(html: str) -> bytes:
    """Render HTML from render_html() to PDF. Raises if pdf_support_error() isn't None."""
    _fix_macos_homebrew_library_path()
    from weasyprint import HTML  # imported lazily: heavy + optional

    return HTML(string=html, base_url=str(TEMPLATES_DIR)).write_pdf()


def render_pdf(report: ReportData, output_path: str | Path) -> Path:
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(render_pdf_bytes(render_html(report)))
    return output_path
