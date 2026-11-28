"""Static SVG charts for the detail pages.

Plain SVG, no JavaScript: it has to render in WeasyPrint, in print, and in the
panel's sandboxed frame (which can't run scripts). Per-day tooltips use SVG
<title> elements, which browsers show on hover without scripts.
"""

from __future__ import annotations

import math

from markupsafe import Markup, escape

from .fmt import currency_symbol, fmt_money, fmt_number
from .models import DailyPoint

WIDTH, HEIGHT = 760, 270
MARGIN_LEFT, MARGIN_RIGHT, MARGIN_TOP, MARGIN_BOTTOM = 52, 58, 28, 26
TICKS = 4  # intervals on both y axes, so the two share one set of gridlines

GRID_COLOR = "#e6e5e0"
AXIS_TEXT = "#898781"
COST_COLOR = "#3b3a37"
SURFACE = "#ffffff"


def _nice_step(maximum: float) -> float:
    """Smallest 1/2/2.5/5 x 10^k step so that TICKS steps cover `maximum`."""
    if maximum <= 0:
        return 1.0
    raw = maximum / TICKS
    magnitude = 10 ** math.floor(math.log10(raw))
    for factor in (1, 2, 2.5, 5, 10):
        if factor * magnitude >= raw:
            return factor * magnitude
    return 10 * magnitude


def _step_decimals(step: float) -> int:
    """Decimals needed to print multiples of `step` exactly (0.25 -> 2, 2.5 -> 1)."""
    for decimals in range(4):
        scaled = step * 10**decimals
        if abs(scaled - round(scaled)) < 1e-9:
            return decimals
    return 3


def _tick_label(value: float, decimals: int) -> str:
    if value >= 10_000:
        return f"{value / 1000:,.0f}K"
    return fmt_number(value, decimals)


def _bar_path(x: float, y: float, width: float, height: float, radius: float) -> str:
    """A column with rounded top corners, square at the baseline."""
    r = min(radius, width / 2, height)
    bottom = y + height
    return (
        f"M{x:.2f},{bottom:.2f}V{y + r:.2f}Q{x:.2f},{y:.2f} {x + r:.2f},{y:.2f}"
        f"H{x + width - r:.2f}Q{x + width:.2f},{y:.2f} {x + width:.2f},{y + r:.2f}V{bottom:.2f}Z"
    )


def daily_usage_cost_chart(
    days: list[DailyPoint],
    *,
    unit: str,
    decimals: int,
    currency: str,
    color: str,
    companion: list[float | None] | None = None,
    companion_color: str = "#eda100",
    companion_label: str = "",
) -> Markup:
    """Columns for usage per day (left axis), line + dots for cost per day (right axis).

    `companion` (one value per day, same unit, e.g. solar production next to
    grid import) adds a second column to the right of each usage column. The
    cost dots stay on the usage column, the one that is billed.
    """
    n = len(days)
    if not n:
        return Markup("")
    plot_w = WIDTH - MARGIN_LEFT - MARGIN_RIGHT
    plot_h = HEIGHT - MARGIN_TOP - MARGIN_BOTTOM
    baseline = MARGIN_TOP + plot_h
    slot = plot_w / n
    if companion is not None and len(companion) != n:
        raise ValueError("companion needs one value per day")
    pair_gap = 2.0  # surface gap between a day's two columns
    if companion is not None:
        bar_w = max(1.0, min(24.0, (slot * 0.74 - pair_gap) / 2))
        offset = (bar_w + pair_gap) / 2  # each column's center from the slot center
    else:
        bar_w = max(1.0, min(24.0, slot * 0.62, slot - 2))
        offset = 0.0
    radius = 1.0 if bar_w < 3 else min(4.0, bar_w / 2)

    usage_values = [p.usage or 0.0 for p in days]
    companion_values = [v or 0.0 for v in companion or []]
    cost_values = [p.cost for p in days if p.cost is not None]
    has_cost = bool(cost_values)

    # The cost axis is the usage axis times the period's average price, so a
    # day's cost dot sits on top of its column when it was billed at the
    # average price, above it when pricier, below when cheaper. (Two
    # independently scaled axes would put the line wherever the tick
    # rounding happens to land.) Only if no average price exists (no usage
    # with cost), cost gets its own round scale.
    costed_usage = sum(p.usage or 0.0 for p in days if p.cost is not None)
    avg_price = sum(cost_values) / costed_usage if has_cost and costed_usage > 0 else None
    top = max(usage_values + companion_values)
    if avg_price:
        top = max(top, max(cost_values) / avg_price)  # pricey days must fit too
    u_step = _nice_step(top)
    u_max = u_step * TICKS
    if avg_price:
        c_step = u_step * avg_price
    else:
        c_step = _nice_step(max(cost_values)) if has_cost else 1.0
    c_max = c_step * TICKS

    def y_usage(v: float) -> float:
        return baseline - v / u_max * plot_h

    def y_cost(v: float) -> float:
        return baseline - max(v, 0.0) / c_max * plot_h

    def x_center(i: int) -> float:
        return MARGIN_LEFT + slot * (i + 0.5)

    def x_usage(i: int) -> float:
        return x_center(i) - offset

    parts: list[str] = [
        f'<svg class="daily-chart" viewBox="0 0 {WIDTH} {HEIGHT}" width="{WIDTH}" height="{HEIGHT}" xmlns="http://www.w3.org/2000/svg" '
        f'role="img" aria-label="Usage and cost per day" font-family="system-ui, -apple-system, Segoe UI, sans-serif">'
    ]

    # Gridlines and both axes' tick labels.
    u_dec = _step_decimals(u_step)
    c_dec = 2 if avg_price or c_step < 10 else 0
    for i in range(TICKS + 1):
        y = baseline - i / TICKS * plot_h
        parts.append(
            f'<line x1="{MARGIN_LEFT}" x2="{WIDTH - MARGIN_RIGHT}" y1="{y:.2f}" y2="{y:.2f}" '
            f'stroke="{GRID_COLOR}" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{MARGIN_LEFT - 8}" y="{y + 3:.2f}" text-anchor="end" font-size="10" fill="{AXIS_TEXT}">'
            f"{escape(_tick_label(i * u_step, u_dec))}</text>"
        )
        if has_cost:
            parts.append(
                f'<text x="{WIDTH - MARGIN_RIGHT + 8}" y="{y + 3:.2f}" font-size="10" fill="{AXIS_TEXT}">'
                f"{escape(fmt_money(i * c_step, currency, c_dec))}</text>"
            )
    # Axis titles above the tick columns.
    parts.append(
        f'<text x="{MARGIN_LEFT - 8}" y="{MARGIN_TOP - 12}" text-anchor="end" font-size="10" '
        f'font-weight="600" fill="#52514e">{escape(unit)}</text>'
    )
    if has_cost:
        parts.append(
            f'<text x="{WIDTH - MARGIN_RIGHT + 8}" y="{MARGIN_TOP - 12}" font-size="10" '
            f'font-weight="600" fill="#52514e">{escape(currency_symbol(currency).strip())}</text>'
        )

    # X labels: every day for a month, thinned out for longer custom ranges.
    label_every = max(1, math.ceil(n / 31))
    for i, p in enumerate(days):
        if i % label_every:
            continue
        label = p.day.strftime("%b %-d") if (p.day.day == 1 and i) else p.day.strftime("%-d")
        weekend = p.day.weekday() >= 5
        parts.append(
            f'<text x="{x_center(i):.2f}" y="{baseline + 15}" text-anchor="middle" font-size="9" '
            f'fill="{"#b5b3ad" if weekend else AXIS_TEXT}">{escape(label)}</text>'
        )

    # Usage columns (and companion columns to their right).
    def column(x: float, value: float | None, fill: str) -> None:
        if not value or value <= 0:
            return
        top = y_usage(value)
        parts.append(f'<path d="{_bar_path(x - bar_w / 2, top, bar_w, baseline - top, radius)}" fill="{fill}"/>')

    for i, p in enumerate(days):
        column(x_usage(i), p.usage, color)
        if companion is not None:
            column(x_center(i) + offset, companion[i], companion_color)

    # Cost line, broken where a day has no cost data, with ringed dots.
    if has_cost:
        segment: list[str] = []
        segments: list[list[str]] = []
        for i, p in enumerate(days):
            if p.cost is None:
                if segment:
                    segments.append(segment)
                segment = []
                continue
            segment.append(f"{x_usage(i):.2f},{y_cost(p.cost):.2f}")
        if segment:
            segments.append(segment)
        for seg in segments:
            if len(seg) > 1:
                parts.append(
                    f'<polyline points="{" ".join(seg)}" fill="none" stroke="{COST_COLOR}" stroke-width="2" '
                    f'stroke-linejoin="round" stroke-linecap="round"/>'
                )
        if n <= 62:
            for i, p in enumerate(days):
                if p.cost is not None:
                    parts.append(
                        f'<circle cx="{x_usage(i):.2f}" cy="{y_cost(p.cost):.2f}" r="4" fill="{COST_COLOR}" '
                        f'stroke="{SURFACE}" stroke-width="2"/>'
                    )

    # Hover targets: one full-height column per day.
    for i, p in enumerate(days):
        tip = p.day.strftime("%a, %b %-d") + ": "
        tip += f"{fmt_number(p.usage, decimals)} {unit}" if p.usage is not None else "no data"
        if p.cost is not None:
            tip += f" · {fmt_money(p.cost, currency)}"
        if companion is not None and companion[i] is not None:
            tip += f" · {companion_label or 'also'} {fmt_number(companion[i], decimals)} {unit}"
        parts.append(
            f'<rect class="daily-chart-hit" x="{MARGIN_LEFT + slot * i:.2f}" y="{MARGIN_TOP}" '
            f'width="{slot:.2f}" height="{plot_h}" fill="transparent"><title>{escape(tip)}</title></rect>'
        )

    parts.append("</svg>")
    return Markup("".join(parts))
