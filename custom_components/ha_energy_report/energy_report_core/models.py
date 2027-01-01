"""Data model for a parsed and aggregated energy report."""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import NamedTuple

# Daily readings per report type (e.g. "grid_consumption", "water_consumption_cost"),
# each entity of the same type already summed: {type: {local date: value}}.
type DailyData = dict[str, dict[date, float]]


def is_full_month(start: date, end: date) -> bool:
    return start.day == 1 and end == start.replace(day=monthrange(start.year, start.month)[1])


def is_full_year(start: date, end: date) -> bool:
    return (start.month, start.day) == (1, 1) and end == date(start.year, 12, 31)


def is_monthly(start: date, end: date) -> bool:
    """Whether a report shows one bar per month instead of per day: a year, a
    year so far (from February on), or any period longer than two months."""
    if (start.year, start.month) == (end.year, end.month):
        return False
    return (start.month, start.day) == (1, 1) or (end - start).days >= 62


def period_id(start: date, end: date) -> str:
    """`2026` for a calendar year, `2026-09` for a month, else `2026-09-01_2026-09-15`."""
    if is_full_year(start, end):
        return f"{start:%Y}"
    if is_full_month(start, end):
        return f"{start:%Y-%m}"
    return f"{start.isoformat()}_{end.isoformat()}"


@dataclass
class WeekBucket:
    """One calendar week's (or month's, see is_monthly) total within the report period."""

    label: str  # e.g. "Jul 6-12" (English; the template formats start/end per language)
    total: float
    is_partial: bool = False
    start: date | None = None
    end: date | None = None


@dataclass
class SourceTotal:
    """One meter's total within a category, e.g. one of several water meters."""

    name: str
    total: float


@dataclass
class DailyPoint:
    """One day (or month, by its first day) of a category's detail page. None
    means "no data"."""

    day: date
    usage: float | None
    cost: float | None = None
    # For a month: the usage of only its days with a cost, as cost tracking may
    # have started partway through. None for a day (see `costed_usage`).
    usage_with_cost: float | None = None

    @property
    def costed_usage(self) -> float:
        """The usage that `cost` is for."""
        if self.cost is None:
            return 0.0
        return (self.usage if self.usage_with_cost is None else self.usage_with_cost) or 0.0


class DeviceReading(NamedTuple):
    """An individual device's consumption in the period, as configured in the
    energy dashboard: `parent` is the device whose meter also measures it
    (`included_in_stat`), e.g. a room meter above the plugs in that room."""

    id: str
    name: str
    total: float  # kWh
    parent: str | None = None


@dataclass
class DeviceTotal:
    """One row of the device list: what only this device's meter measured.

    For a device with sub-devices that's its total minus theirs (`is_rest`),
    so the rows never overlap and add up to the measured consumption.
    """

    name: str
    total: float  # kWh in the period
    is_rest: bool = False


@dataclass
class CategorySummary:
    """Everything the overview page needs to render one summary card."""

    key: str  # "grid", "solar", "water", "gas"
    label: str
    unit: str
    total_consumption: float
    total_cost: float | None
    currency: str = "EUR"
    decimals: int = 1
    price_per_unit: float | None = None
    price_unit: str = ""
    weekly_average: float = 0.0
    # Per average-length month, counting only days with data.
    monthly_average: float = 0.0
    monthly_cost_average: float | None = None
    # The overview card's bars: weeks, or months in a monthly report.
    weeks: list[WeekBucket] = field(default_factory=list)
    extra: dict[str, float] = field(default_factory=dict)
    # Individual meters, in energy dashboard order (empty for CSV input without names).
    sources: list[SourceTotal] = field(default_factory=list)
    # Every day of the period, for the detail page's chart.
    days: list[DailyPoint] = field(default_factory=list)
    # The same per month, only in a monthly report.
    months: list[DailyPoint] = field(default_factory=list)


@dataclass
class ReportData:
    """Top-level data handed to the Jinja2 template."""

    title: str
    period_start: date
    period_end: date
    generated_at: datetime
    categories: list[CategorySummary]
    # Categories that get their own detail page, in page order.
    detail_pages: list[CategorySummary] = field(default_factory=list)
    language: str = "en"  # "en" or "de", see i18n.py
    # Individual devices with consumption in the period, largest first.
    devices: list[DeviceTotal] = field(default_factory=list)
    # Household electricity consumption (grid + solar + battery - export), kWh.
    household_consumption: float | None = None
    # The home's living area in m², for usage per m² (None: not configured).
    living_area: float | None = None

    @property
    def period_id(self) -> str:
        """The HTML document's title: browsers suggest it as the file name
        when printing to PDF."""
        return period_id(self.period_start, self.period_end)

    @property
    def monthly(self) -> bool:
        return is_monthly(self.period_start, self.period_end)

    @property
    def untracked_consumption(self) -> float | None:
        """Household consumption not covered by any (top-level) device."""
        if not self.devices or not self.household_consumption:
            return None
        return max(0.0, self.household_consumption - sum(d.total for d in self.devices))
