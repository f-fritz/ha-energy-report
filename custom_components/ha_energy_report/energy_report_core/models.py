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

    label: str  # e.g. "Jul 6-12"
    total: float
    is_partial: bool = False


@dataclass
class SourceTotal:
    """One meter's total within a category, e.g. one of several water meters."""

    name: str
    total: float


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


@dataclass
class ReportData:
    """Top-level data handed to the Jinja2 template."""

    title: str
    period_start: date
    period_end: date
    generated_at: datetime
    categories: list[CategorySummary]
