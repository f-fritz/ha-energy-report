"""Static SVG charts for the detail pages.

Plain SVG, no JavaScript: it has to render in WeasyPrint, in print, and in the
panel's sandboxed frame (which can't run scripts). Per-day tooltips use SVG
<title> elements, which browsers show on hover without scripts.
"""

from __future__ import annotations

import math

from markupsafe import Markup, escape

from .i18n import Translator
from .models import DailyPoint, DeviceTotal

WIDTH, HEIGHT = 760, 270
MARGIN_LEFT, MARGIN_RIGHT, MARGIN_TOP, MARGIN_BOTTOM = 52, 58, 28, 26
TICKS = 4  # intervals on both y axes, so the two share one set of gridlines
MIN_TICK_GAP = 12  # px between axis labels (10px text), so they never overlap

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


def _integer_step(maximum: float) -> int:
    """A whole-number 1/2/5 x 10^k step giving at most ~TICKS steps up to `maximum`."""
    step = max(1.0, _nice_step(maximum))
    if step != int(step):  # 2.5, 25, ... -> 5, 50, ...
        step *= 2
    return int(step)


def _tick_label(value: float, decimals: int, tr: Translator) -> str:
    if value >= 10_000:
        return f"{tr.number(value / 1000, 0)}K"
    return tr.number(value, decimals)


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
    stacked: list[float | None] | None = None,
    stacked_color: str = "#eda100",
    stacked_label: str = "",
    cost_tick_step: int | None = None,
    monthly: bool = False,
    tr: Translator | None = None,
) -> Markup:
    """Columns for usage per day (left axis), line + dots for cost per day (right axis).

    `stacked` (one value per day, same unit, e.g. solar production on top of
    grid import) adds a segment on top of each usage column. The cost belongs
    to the usage segment only, so the stack doesn't affect the cost scale.

    `cost_tick_step` forces the cost axis tick spacing (e.g. 1 for a tick per
    whole currency unit), unless the labels would then be closer than
    MIN_TICK_GAP pixels; otherwise a round step is picked automatically.

    With `monthly`, each of `days` is a month (dated its first day).
    """
    tr = tr or Translator()
    n = len(days)
    if not n:
        return Markup("")
    plot_w = WIDTH - MARGIN_LEFT - MARGIN_RIGHT
    plot_h = HEIGHT - MARGIN_TOP - MARGIN_BOTTOM
    baseline = MARGIN_TOP + plot_h
    slot = plot_w / n
    if stacked is not None and len(stacked) != n:
        raise ValueError("stacked needs one value per day")
    bar_w = max(1.0, min(36.0 if monthly else 24.0, slot * 0.62, slot - 2))
    radius = 1.0 if bar_w < 3 else min(4.0, bar_w / 2)
    stack_gap = 2.0  # surface gap between stacked segments

    usage_values = [p.usage or 0.0 for p in days]
    stacked_values = [v or 0.0 for v in stacked] if stacked is not None else [0.0] * n
    cost_values = [p.cost for p in days if p.cost is not None]
    has_cost = bool(cost_values)

    # The cost axis is the usage axis times the period's average price (two
    # independently scaled axes would put the line wherever the tick
    # rounding happens to land). Only if no average price exists (no usage
    # with cost), cost gets its own round scale.
    costed_usage = sum(p.usage or 0.0 for p in days if p.cost is not None)
    avg_price = sum(cost_values) / costed_usage if has_cost and costed_usage > 0 else None
    top = max(u + s for u, s in zip(usage_values, stacked_values))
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

    parts: list[str] = [
        f'<svg class="daily-chart" viewBox="0 0 {WIDTH} {HEIGHT}" width="{WIDTH}" height="{HEIGHT}" xmlns="http://www.w3.org/2000/svg" '
        f'role="img" aria-label="{escape(tr('chart_aria_month' if monthly else 'chart_aria'))}" font-family="system-ui, -apple-system, Segoe UI, sans-serif">'
    ]

    # Gridlines and both axes' tick labels.
    u_dec = _step_decimals(u_step)
    for i in range(TICKS + 1):
        y = baseline - i / TICKS * plot_h
        parts.append(
            f'<line x1="{MARGIN_LEFT}" x2="{WIDTH - MARGIN_RIGHT}" y1="{y:.2f}" y2="{y:.2f}" '
            f'stroke="{GRID_COLOR}" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{MARGIN_LEFT - 8}" y="{y + 3:.2f}" text-anchor="end" font-size="10" fill="{AXIS_TEXT}">'
            f"{escape(_tick_label(i * u_step, u_dec, tr))}</text>"
        )
    # Cost ticks at whole currency units. The cost scale follows the average
    # price, so they generally sit between the gridlines: each gets a short
    # tick mark at the plot edge.
    if has_cost:
        step = _integer_step(c_max)
        if cost_tick_step and plot_h * cost_tick_step / c_max >= MIN_TICK_GAP:
            step = cost_tick_step
        right = WIDTH - MARGIN_RIGHT
        for k in range(0, int(c_max) + 1, step):
            y = y_cost(k)
            parts.append(f'<line x1="{right}" x2="{right + 4}" y1="{y:.2f}" y2="{y:.2f}" stroke="{AXIS_TEXT}" stroke-width="1"/>')
            parts.append(
                f'<text x="{right + 8}" y="{y + 3:.2f}" font-size="10" fill="{AXIS_TEXT}">'
                f"{escape(tr.money(k, currency, 0))}</text>"
            )
    # Axis titles above the tick columns.
    parts.append(
        f'<text x="{MARGIN_LEFT - 8}" y="{MARGIN_TOP - 12}" text-anchor="end" font-size="10" '
        f'font-weight="600" fill="#52514e">{escape(unit)}</text>'
    )
    if has_cost:
        parts.append(
            f'<text x="{WIDTH - MARGIN_RIGHT + 8}" y="{MARGIN_TOP - 12}" font-size="10" '
            f'font-weight="600" fill="#52514e">{escape(tr.currency_symbol(currency))}</text>'
        )

    # X labels: every month, or every day for a month, thinned out for longer custom ranges.
    label_every = max(1, math.ceil(n / (16 if monthly else 31)))
    for i, p in enumerate(days):
        if i % label_every:
            continue
        if monthly:
            label = tr.month_short(p.day)
        else:
            label = tr.short_date(p.day) if (p.day.day == 1 and i) else str(p.day.day)
        weekend = not monthly and p.day.weekday() >= 5
        parts.append(
            f'<text x="{x_center(i):.2f}" y="{baseline + 15}" text-anchor="middle" font-size="9" '
            f'fill="{"#b5b3ad" if weekend else AXIS_TEXT}">{escape(label)}</text>'
        )

    # Usage columns, with the stacked segment on top. Only the topmost
    # segment gets the rounded end; a surface gap separates the two.
    for i, p in enumerate(days):
        x = x_center(i) - bar_w / 2
        usage = max(p.usage or 0.0, 0.0)
        extra = max(stacked_values[i], 0.0)
        usage_top = y_usage(usage)
        if usage > 0:
            parts.append(
                f'<path d="{_bar_path(x, usage_top, bar_w, baseline - usage_top, 0 if extra > 0 else radius)}" '
                f'fill="{color}"/>'
            )
        if extra > 0:
            seg_bottom = usage_top - (stack_gap if usage > 0 else 0)
            seg_top = y_usage(usage + extra)
            if seg_bottom - seg_top > 0.5:
                parts.append(
                    f'<path d="{_bar_path(x, seg_top, bar_w, seg_bottom - seg_top, radius)}" fill="{stacked_color}"/>'
                )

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
            segment.append(f"{x_center(i):.2f},{y_cost(p.cost):.2f}")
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
                        f'<circle cx="{x_center(i):.2f}" cy="{y_cost(p.cost):.2f}" r="4" fill="{COST_COLOR}" '
                        f'stroke="{SURFACE}" stroke-width="2"/>'
                    )

    # Hover targets: one full-height column per day.
    for i, p in enumerate(days):
        tip = (tr.month_year(p.day) if monthly else tr.weekday_date(p.day)) + ": "
        tip += f"{tr.number(p.usage, decimals)} {unit}" if p.usage is not None else tr("no_data")
        if p.cost is not None:
            tip += f" · {tr.money(p.cost, currency)}"
        if stacked is not None and stacked[i] is not None:
            tip += f" · {stacked_label or '+'} {tr.number(stacked[i], decimals)} {unit}"
        parts.append(
            f'<rect class="daily-chart-hit" x="{MARGIN_LEFT + slot * i:.2f}" y="{MARGIN_TOP}" '
            f'width="{slot:.2f}" height="{plot_h}" fill="transparent"><title>{escape(tip)}</title></rect>'
        )

    parts.append("</svg>")
    return Markup("".join(parts))


DEVICE_ROW = 24  # px per device row
DEVICE_LABEL_W = 200  # name column
DEVICE_BAR_MAX = 390  # longest bar; leaves room for the value label after it
DEVICE_NAME_CHARS = 30


def _truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def device_bar_chart(
    devices: list[DeviceTotal],
    *,
    household: float | None,
    unit: str,
    decimals: int,
    color: str,
    tr: Translator | None = None,
) -> Markup:
    """Horizontal bars, largest device first: name, bar, "123.4 kWh · 12%".

    The share is of the household's consumption, when that is known.
    """
    tr = tr or Translator()
    if not devices:
        return Markup("")
    height = DEVICE_ROW * len(devices) + 4
    largest = max(d.total for d in devices) or 1.0
    bar_x = DEVICE_LABEL_W + 10
    parts = [
        f'<svg class="device-chart" viewBox="0 0 {WIDTH} {height}" width="{WIDTH}" height="{height}" '
        f'xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{escape(tr("devices_aria"))}" '
        f'font-family="system-ui, -apple-system, Segoe UI, sans-serif">'
    ]
    for i, device in enumerate(devices):
        y = 2 + i * DEVICE_ROW
        mid = y + DEVICE_ROW / 2
        bar_w = max(2.0, device.total / largest * DEVICE_BAR_MAX)
        name = tr("device_rest", name=device.name) if device.is_rest else device.name
        if device.is_rest:  # shorten the name, never the "(other)" suffix
            room = DEVICE_NAME_CHARS - len(tr("device_rest", name=""))
            label = tr("device_rest", name=_truncate(device.name, room))
        else:
            label = _truncate(device.name, DEVICE_NAME_CHARS)
        value = f"{tr.number(device.total, decimals)} {unit}"
        if household:
            pct = tr.number(100 * device.total / household, 0)
            value += f" · {pct}{' %' if tr.language == 'de' else '%'}"
        r = min(4.0, bar_w / 2)
        top, bottom = mid - 6, mid + 6
        # Square at the baseline (left), rounded data end (right).
        path = (
            f"M{bar_x},{top:.2f}H{bar_x + bar_w - r:.2f}Q{bar_x + bar_w:.2f},{top:.2f} {bar_x + bar_w:.2f},{top + r:.2f}"
            f"V{bottom - r:.2f}Q{bar_x + bar_w:.2f},{bottom:.2f} {bar_x + bar_w - r:.2f},{bottom:.2f}H{bar_x}Z"
        )
        parts.append(
            f"<g><title>{escape(name)}: {escape(value)}</title>"
            f'<rect x="0" y="{y}" width="{WIDTH}" height="{DEVICE_ROW}" fill="transparent" class="daily-chart-hit"/>'
            f'<text x="0" y="{mid + 4:.2f}" font-size="11" fill="#0b0b0b">{escape(label)}</text>'
            f'<path d="{path}" fill="{color}"/>'
            f'<text x="{bar_x + bar_w + 8:.2f}" y="{mid + 3.5:.2f}" font-size="10.5" fill="#52514e">{escape(value)}</text>'
            f"</g>"
        )
    parts.append("</svg>")
    return Markup("".join(parts))
