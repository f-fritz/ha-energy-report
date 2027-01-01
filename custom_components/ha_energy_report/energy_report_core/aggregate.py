"""Turn tidy daily readings into the CategorySummary cards for the overview page."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import groupby

from .i18n import normalize_language
from .models import (
    CategorySummary,
    DailyData,
    DailyPoint,
    DeviceReading,
    DeviceTotal,
    ReportData,
    SourceTotal,
    WeekBucket,
    is_full_month,
    is_monthly,
)

CURRENCY = "EUR"

# Approximate energy content of natural gas as billed: calorific value
# (Brennwert, ~11.0-11.5 kWh/m³ for H-gas) times the volume correction factor
# (Zustandszahl, ~0.93-0.97). Gas bills state both; the product varies by
# supplier and region, so the report labels converted figures as approximate.
DEFAULT_GAS_KWH_PER_M3 = 10.5

DAYS_PER_MONTH = 365.25 / 12


@dataclass(frozen=True)
class CategoryConfig:
    key: str
    label: str
    consumption_type: str
    cost_type: str | None
    unit: str
    unit_factor: float = 1.0  # multiply raw values by this to get `unit`
    decimals: int = 1
    # Price-per-unit reference is quoted per `price_unit` (defaults to `unit`),
    # converting from `unit` via `price_unit_divisor` (e.g. water is displayed
    # in L but priced per m³ — a €/L figure would round away to nothing).
    price_unit: str = ""
    price_unit_divisor: float = 1.0


CATEGORY_CONFIGS: list[CategoryConfig] = [
    CategoryConfig("grid", "Grid", "grid_consumption", "grid_consumption_cost", "kWh"),
    CategoryConfig("solar", "Solar", "solar_production", None, "kWh"),
    CategoryConfig(
        "water", "Water", "water_consumption", "water_consumption_cost", "L",
        decimals=0, price_unit="m³", price_unit_divisor=1000.0,
    ),
    CategoryConfig("gas", "Gas", "gas_consumption", "gas_consumption_cost", "m³"),
]

# Categories with a detail page (daily usage + cost), in page order.
DETAIL_PAGE_KEYS = ("grid", "gas", "water")


def _daily_points(
    usage: dict[date, float], cost: dict[date, float] | None, period_start: date, period_end: date
) -> list[DailyPoint]:
    points = []
    day = period_start
    while day <= period_end:
        points.append(DailyPoint(day, usage.get(day), cost.get(day) if cost is not None else None))
        day += timedelta(days=1)
    return points


def _week_buckets(series: dict[date, float], period_start: date, period_end: date) -> list[WeekBucket]:
    buckets: list[WeekBucket] = []
    for _week, group in groupby(sorted(series), key=lambda d: d.isocalendar()[:2]):
        days = list(group)
        start, end = days[0], days[-1]
        # A week is "partial" (clipped by the report period) if it doesn't
        # span the full Mon-Sun and that's because the period boundary cut it off.
        monday = start - timedelta(days=start.weekday())
        sunday = monday + timedelta(days=6)
        is_partial = monday < period_start or sunday > period_end
        label = f"{start.strftime('%b %-d')}–{end.strftime('%-d')}" if start.month == end.month else f"{start.strftime('%b %-d')}–{end.strftime('%b %-d')}"
        buckets.append(
            WeekBucket(label=label, total=sum(series[d] for d in days), is_partial=is_partial, start=start, end=end)
        )
    return buckets


def _monthly_points(days: list[DailyPoint]) -> list[DailyPoint]:
    """Daily points summed per month; None where a month has no data at all."""

    def total(values: list[float | None]) -> float | None:
        known = [v for v in values if v is not None]
        return sum(known) if known else None

    points = []
    for _month, group in groupby(days, key=lambda p: (p.day.year, p.day.month)):
        month = list(group)
        points.append(
            DailyPoint(
                month[0].day.replace(day=1),
                total([p.usage for p in month]),
                total([p.cost for p in month]),
                usage_with_cost=sum(p.costed_usage for p in month),
            )
        )
    return points


def _month_buckets(days: list[DailyPoint]) -> list[WeekBucket]:
    """One bar per month of the period, months without data included."""
    buckets = []
    for _month, group in groupby(days, key=lambda p: (p.day.year, p.day.month)):
        month = list(group)
        start, end = month[0].day, month[-1].day
        buckets.append(
            WeekBucket(
                label=f"{start:%b}",
                total=sum(p.usage or 0.0 for p in month),
                is_partial=not is_full_month(start, end),
                start=start,
                end=end,
            )
        )
    return buckets


def _monthly_average(values: list[float | None]) -> float | None:
    """Average per month of average length, over the days that have data."""
    known = [v for v in values if v is not None]
    return sum(known) / len(known) * DAYS_PER_MONTH if known else None


def _total(daily: DailyData, type_name: str) -> float:
    return sum(daily.get(type_name, {}).values())


def build_categories(
    daily: DailyData,
    period_start: date,
    period_end: date,
    *,
    currency: str = CURRENCY,
    unit_overrides: dict[str, str] | None = None,
    source_totals: dict[str, list[tuple[str, float]]] | None = None,
    gas_kwh_per_m3: float | None = None,
    living_area: float | None = None,
) -> list[CategorySummary]:
    """`unit_overrides` maps a category key to the unit its data is actually in
    (e.g. {"gas": "kWh"} for an energy-metered gas source). `source_totals`
    maps a consumption type to its individual meters' (name, total).
    `gas_kwh_per_m3` converts gas metered in m³ to approximate kWh;
    `living_area` (m²) adds the gas usage per m²."""
    num_days = (period_end - period_start).days + 1
    summaries: list[CategorySummary] = []

    for cfg in CATEGORY_CONFIGS:
        unit = (unit_overrides or {}).get(cfg.key, cfg.unit)
        series = {d: v * cfg.unit_factor for d, v in daily.get(cfg.consumption_type, {}).items()}
        total_consumption = sum(series.values())

        total_cost = None
        cost_series = None
        if cfg.cost_type and cfg.cost_type in daily:
            cost_series = daily[cfg.cost_type]
            total_cost = sum(cost_series.values())

        days = _daily_points(series, cost_series, period_start, period_end)
        monthly = is_monthly(period_start, period_end)
        weeks = _month_buckets(days) if monthly else _week_buckets(series, period_start, period_end)
        weekly_average = total_consumption / (num_days / 7) if num_days else 0.0

        # Only usage that has a cost: cost tracking may have started later.
        costed_usage = sum(p.costed_usage for p in days)
        price_per_unit = None
        if total_cost is not None and costed_usage:
            divisor = cfg.price_unit_divisor if unit == cfg.unit else 1.0
            consumption_in_price_unit = costed_usage / divisor
            if consumption_in_price_unit:
                price_per_unit = total_cost / consumption_in_price_unit

        extra: dict[str, float] = {}
        if cfg.key == "solar":
            self_consumed = _total(daily, "calculated_consumed_solar")
            to_grid = _total(daily, "calculated_solar_to_grid")
            to_battery = _total(daily, "calculated_solar_to_battery")
            if total_consumption:
                extra["self_consumed"] = self_consumed
                extra["to_grid"] = to_grid
                extra["to_battery"] = to_battery
                extra["self_consumption_pct"] = 100.0 * (self_consumed + to_battery) / total_consumption

            # Self-sufficiency / autarky: share of *total household* consumption
            # (not just solar production) that didn't have to come from the grid.
            grid_consumed = _total(daily, "calculated_consumed_grid")
            household_total = _total(daily, "calculated_total_consumption")
            if household_total:
                extra["self_sufficiency_pct"] = 100.0 * (1 - grid_consumed / household_total)
        elif cfg.key == "grid":
            exported = _total(daily, "grid_return")
            extra["exported"] = exported
        elif cfg.key == "gas" and total_consumption:
            extra |= _gas_extra(unit, total_consumption, price_per_unit, gas_kwh_per_m3, living_area)

        summaries.append(
            CategorySummary(
                key=cfg.key,
                label=cfg.label,
                unit=unit,
                total_consumption=total_consumption,
                total_cost=total_cost,
                currency=currency,
                decimals=cfg.decimals,
                price_per_unit=price_per_unit,
                price_unit=cfg.price_unit if unit == cfg.unit and cfg.price_unit else unit,
                weekly_average=weekly_average,
                monthly_average=_monthly_average([p.usage for p in days]) or 0.0,
                monthly_cost_average=_monthly_average([p.cost for p in days]),
                weeks=weeks,
                extra=extra,
                sources=[
                    SourceTotal(name, total * cfg.unit_factor)
                    for name, total in (source_totals or {}).get(cfg.consumption_type, [])
                ],
                days=days,
                months=_monthly_points(days) if monthly else [],
            )
        )

    return summaries


def _gas_extra(
    unit: str,
    total: float,
    price_per_unit: float | None,
    kwh_per_m3: float | None,
    living_area: float | None,
) -> dict[str, float]:
    """Approximate kWh (`kwh_approx`, with the `kwh_factor` used) and price per
    kWh for gas metered in m³, and usage per m² of living area (`per_m2`, in
    kWh when known, else in the gas unit)."""
    extra: dict[str, float] = {}
    kwh = total if unit == "kWh" else None
    if unit == "m³" and kwh_per_m3 and kwh_per_m3 > 0:
        kwh = total * kwh_per_m3
        extra["kwh_approx"] = kwh
        extra["kwh_factor"] = kwh_per_m3
        if price_per_unit is not None:
            extra["price_per_kwh"] = price_per_unit / kwh_per_m3
    if living_area and living_area > 0:
        extra["per_m2"] = (kwh if kwh is not None else total) / living_area
    return extra


def own_consumption(readings: list[DeviceReading]) -> list[DeviceTotal]:
    """Each device's own consumption, largest first, zeros left out.

    A device whose meter also measures other devices (e.g. a room meter above
    plugs) keeps only what its sub-devices don't measure. A sub-device whose
    parent isn't configured counts as a top-level device.
    """
    ids = {r.id for r in readings}
    children: dict[str, float] = {}
    for r in readings:
        if r.parent in ids and r.parent != r.id:
            children[r.parent] = children.get(r.parent, 0.0) + max(r.total, 0.0)
    rows = [
        DeviceTotal(r.name, max(0.0, r.total - children.get(r.id, 0.0)), is_rest=r.id in children)
        for r in readings
    ]
    return sorted((row for row in rows if row.total > 0), key=lambda row: row.total, reverse=True)


def build_report(
    daily: DailyData,
    title: str,
    period_start: date | None = None,
    period_end: date | None = None,
    *,
    currency: str = CURRENCY,
    unit_overrides: dict[str, str] | None = None,
    source_totals: dict[str, list[tuple[str, float]]] | None = None,
    generated_at: datetime | None = None,
    language: str = "en",
    device_totals: list[DeviceReading] | None = None,
    gas_kwh_per_m3: float | None = DEFAULT_GAS_KWH_PER_M3,
    living_area: float | None = None,
) -> ReportData:
    """Build the report for `period_start`..`period_end` (inclusive).

    Without an explicit period, it spans the days present in `daily`.
    """
    all_days = [d for series in daily.values() for d in series]
    if not all_days and (period_start is None or period_end is None):
        raise ValueError("No data to report on")
    period_start = period_start or min(all_days)
    period_end = period_end or max(all_days)
    in_period = {
        key: {d: v for d, v in series.items() if period_start <= d <= period_end}
        for key, series in daily.items()
    }
    categories = build_categories(
        in_period,
        period_start,
        period_end,
        currency=currency,
        unit_overrides=unit_overrides,
        source_totals=source_totals,
        gas_kwh_per_m3=gas_kwh_per_m3,
        living_area=living_area,
    )
    by_key = {c.key: c for c in categories}
    return ReportData(
        title=title,
        period_start=period_start,
        period_end=period_end,
        generated_at=generated_at or datetime.now(),
        categories=categories,
        # Only categories that are actually metered, e.g. no gas page without gas.
        detail_pages=[
            by_key[key] for key in DETAIL_PAGE_KEYS
            if key in by_key and any(p.usage is not None for p in by_key[key].days)
        ],
        language=normalize_language(language),
        devices=own_consumption(device_totals or []),
        household_consumption=(
            sum(in_period["calculated_total_consumption"].values())
            if in_period.get("calculated_total_consumption")
            else None
        ),
        living_area=living_area if living_area and living_area > 0 else None,
    )
