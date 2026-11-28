"""Data model for a parsed and aggregated energy report."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

# Daily readings per report type (e.g. "grid_consumption", "water_consumption_cost"),
# each entity of the same type already summed: {type: {local date: value}}.
type DailyData = dict[str, dict[date, float]]


@dataclass
class WeekBucket:
    """One calendar week's total within the report period."""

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
    """One day of a category's detail page. None means "no data for that day"."""

    day: date
    usage: float | None
    cost: float | None = None


@dataclass
class DeviceTotal:
    """One individual device from the energy dashboard, e.g. the dishwasher."""

    name: str
    total: float  # kWh in the period
    top_level: bool = True  # False: measured inside another device (included_in_stat)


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
    weeks: list[WeekBucket] = field(default_factory=list)
    extra: dict[str, float] = field(default_factory=dict)
    # Individual meters, in energy dashboard order (empty for CSV input without names).
    sources: list[SourceTotal] = field(default_factory=list)
    # Every day of the period, for the detail page's chart.
    days: list[DailyPoint] = field(default_factory=list)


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

    @property
    def untracked_consumption(self) -> float | None:
        """Household consumption not covered by any (top-level) device."""
        if not self.devices or not self.household_consumption:
            return None
        return max(0.0, self.household_consumption - sum(d.total for d in self.devices if d.top_level))
