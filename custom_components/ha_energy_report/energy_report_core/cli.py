"""Standalone entry point: render a report from an energy dashboard CSV export.

Handy for iterating on the template with sample data without Home Assistant.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from .aggregate import build_report
from .flows import add_calculated_flows
from .parser import load_readings, load_source_totals
from .render import render_html, render_pdf


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a home energy PDF report from a Home Assistant CSV export.")
    parser.add_argument("csv", nargs="?", default="sample_data/energy.csv", help="Path to the HA energy dashboard CSV export")
    parser.add_argument("-o", "--output", default="output/report.pdf", help="Output PDF path")
    parser.add_argument("--title", default="Energy Report", help="Report title")
    parser.add_argument("--html-only", action="store_true", help="Write HTML instead of PDF (fast preview, no WeasyPrint needed)")
    args = parser.parse_args()

    daily = load_readings(args.csv)
    if not any(key.startswith("calculated_") for key in daily):
        daily = add_calculated_flows(daily)
    report = build_report(daily, title=args.title, source_totals=load_source_totals(args.csv))

    if args.html_only:
        out = Path(args.output).with_suffix(".html")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(render_html(report))
        print(f"Wrote {out}")
    else:
        out = render_pdf(report, args.output)
        print(f"Wrote {out}")


if __name__ == "__main__":
    main()
