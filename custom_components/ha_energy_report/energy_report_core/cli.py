"""Standalone entry point: render a report from an energy dashboard CSV export.

Handy for iterating on the template with sample data without Home Assistant.
"""

from __future__ import annotations

import argparse
from calendar import monthrange
from datetime import date
from pathlib import Path

from .aggregate import DEFAULT_GAS_KWH_PER_M3, build_report
from .demo import demo_daily_data, demo_device_totals
from .i18n import SUPPORTED, Translator
from .flows import add_calculated_flows
from .parser import load_readings, load_source_totals
from .render import render_html, render_pdf


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a home energy PDF report from a Home Assistant CSV export.")
    parser.add_argument("csv", nargs="?", default="sample_data/energy.csv", help="Path to the HA energy dashboard CSV export")
    parser.add_argument("-o", "--output", default="output/report.pdf", help="Output PDF path")
    parser.add_argument("--title", help='Report title (default: "Energy Report", or its translation)')
    parser.add_argument("--language", default="en", choices=SUPPORTED, help="Report language (default: en)")
    parser.add_argument("--html-only", action="store_true", help="Write HTML instead of PDF (fast preview, no WeasyPrint needed)")
    parser.add_argument(
        "--demo", metavar="YYYY[-MM]", nargs="?", const="2026-01",
        help="Use synthetic demo data for that month or year instead of a CSV (default 2026-01)",
    )
    parser.add_argument(
        "--gas-kwh-per-m3", type=float, default=DEFAULT_GAS_KWH_PER_M3,
        help=f"Convert gas in m³ to approximate kWh with this factor, 0 for none (default {DEFAULT_GAS_KWH_PER_M3})",
    )
    parser.add_argument("--living-area", type=float, help="Living area in m², for gas usage per m²")
    args = parser.parse_args()
    home = {"gas_kwh_per_m3": args.gas_kwh_per_m3, "living_area": args.living_area}
    title = args.title or Translator(args.language)("default_title")

    if args.demo is None and not Path(args.csv).exists():
        parser.error(f"{args.csv} not found. Pass a CSV export, or use --demo for synthetic data.")

    if args.demo is not None:
        year, *month = (int(part) for part in args.demo.split("-"))
        first, last = (month[0], month[0]) if month else (1, 12)
        start = date(year, first, 1)
        end = date(year, last, monthrange(year, last)[1])
        report = build_report(
            demo_daily_data(start, end), title=title, period_start=start, period_end=end, language=args.language,
            device_totals=demo_device_totals(start, end), **home,
        )
    else:
        daily = load_readings(args.csv)
        if not any(key.startswith("calculated_") for key in daily):
            daily = add_calculated_flows(daily)
        report = build_report(
            daily, title=title, source_totals=load_source_totals(args.csv), language=args.language, **home
        )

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
