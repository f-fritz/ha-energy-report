"""Render ReportData to HTML (Jinja2) and PDF (WeasyPrint, optional)."""

from __future__ import annotations

import json
import os
import sys
from functools import lru_cache
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from markupsafe import Markup

from .charts import daily_usage_cost_chart, device_bar_chart
from .i18n import Translator
from .models import CategorySummary, ReportData

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
# The integration's manifest: its version is printed on the report.
MANIFEST = Path(__file__).resolve().parent.parent / "manifest.json"


@lru_cache(maxsize=1)
def report_version() -> str:
    try:
        return json.loads(MANIFEST.read_text())["version"]
    except (OSError, ValueError, KeyError):
        return "unknown"

# Darker chart text and lines for the PDF. Browsers get these from the print
# rules in styles.css, which WeasyPrint doesn't apply inside an SVG.
PRINT_CHART_COLORS = {
    'fill="#898781"': 'fill="#2b2b2b"',
    'fill="#52514e"': 'fill="#2b2b2b"',
    'fill="#b5b3ad"': 'fill="#5c5c5c"',
    'stroke="#e6e5e0"': 'stroke="#b0b0b0"',
    'stroke="#898781"': 'stroke="#5c5c5c"',
}
# Category accents, kept in sync with styles.css.
CATEGORY_COLORS = {"grid": "#2a78d6", "solar": "#eda100", "water": "#1baf7a", "gas": "#e34948"}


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


def solar_companion(cat: CategorySummary, report: ReportData) -> CategorySummary | None:
    """The solar category to stack on grid import, if there is any production."""
    if cat.key != "grid":
        return None
    solar = next((c for c in report.categories if c.key == "solar"), None)
    if solar and solar.unit == cat.unit and any(p.usage for p in solar.days):
        return solar
    return None


def _daily_chart(cat: CategorySummary, report: ReportData) -> Markup:
    solar = solar_companion(cat, report)
    tr = Translator(report.language)
    return daily_usage_cost_chart(
        cat.months if report.monthly else cat.days, unit=cat.unit, decimals=cat.decimals, currency=cat.currency,
        color=CATEGORY_COLORS.get(cat.key, "#52514e"),
        stacked=[p.usage for p in (solar.months if report.monthly else solar.days)] if solar else None,
        stacked_color=CATEGORY_COLORS["solar"],
        stacked_label=tr("tooltip_solar"),
        cost_tick_step=1 if cat.key == "grid" else None,  # a tick per whole euro
        monthly=report.monthly,
        tr=tr,
    )


TOP_DEVICES = 10


def _device_chart(report: ReportData) -> Markup:
    return device_bar_chart(
        report.devices[:TOP_DEVICES],
        household=report.household_consumption,
        unit="kWh",
        decimals=1,
        color=CATEGORY_COLORS["grid"],
        tr=Translator(report.language),
    )


def render_html(report: ReportData) -> str:
    """Render a self-contained HTML page (stylesheet and icons inlined)."""
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        autoescape=select_autoescape(["html", "j2"]),
    )
    tr = Translator(report.language)
    env.filters["number"] = tr.number
    env.filters["money"] = tr.money
    env.globals["tr"] = tr
    env.globals["daily_chart"] = _daily_chart
    env.globals["device_chart"] = _device_chart
    env.globals["TOP_DEVICES"] = TOP_DEVICES
    env.globals["solar_companion"] = solar_companion
    env.globals["version"] = report_version()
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

    for screen, paper in PRINT_CHART_COLORS.items():
        html = html.replace(screen, paper)
    return HTML(string=html, base_url=str(TEMPLATES_DIR)).write_pdf()


def render_pdf(report: ReportData, output_path: str | Path) -> Path:
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(render_pdf_bytes(render_html(report)))
    return output_path
