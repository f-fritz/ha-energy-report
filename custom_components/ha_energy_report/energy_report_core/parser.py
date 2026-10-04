"""Parse a Home Assistant energy dashboard CSV export into DailyData.

The export is wide: one row per entity, one column per hourly timestamp
(UTC, ISO 8601). In practice values only show up once per calendar day
(the HA energy dashboard exports daily statistics), so each value is
assigned to its local calendar date and summed per row `type`.

Only used by the standalone CLI. The HA integration reads the recorder's
statistics directly (see ../statistics.py).
"""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .models import DailyData

LOCAL_TZ = ZoneInfo("Europe/Berlin")

META_COLUMNS = ["entity_id", "type", "unit"]


def load_readings(csv_path: str | Path, local_tz: ZoneInfo = LOCAL_TZ) -> DailyData:
    """Load the wide HA export and return {type: {local date: value}}.

    Several entities of the same type (e.g. two solar inverters) are summed.
    Rows with a blank `entity_id` are HA's pre-computed `calculated_*`
    energy-flow rows; they're keyed by their `type` like everything else.
    """
    data: DailyData = {}
    with open(csv_path, newline="") as f:
        reader = csv.DictReader(f)
        missing = [c for c in META_COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"CSV is missing expected column(s): {missing}")

        timestamp_columns = [c for c in reader.fieldnames or [] if c not in META_COLUMNS]
        column_dates = {
            c: datetime.fromisoformat(c).astimezone(local_tz).date() for c in timestamp_columns
        }

        for row in reader:
            series = data.setdefault(row["type"], {})
            for column, day in column_dates.items():
                raw = row[column]
                if not raw:
                    continue
                try:
                    value = float(raw)
                except ValueError:
                    continue
                series[day] = series.get(day, 0.0) + value
    return data


def load_source_totals(csv_path: str | Path) -> dict[str, list[tuple[str, float]]]:
    """Per-entity totals per type, {type: [(entity name, total), ...]}, for the
    cards' per-meter list (e.g. the two solar inverters in the sample)."""
    totals: dict[str, list[tuple[str, float]]] = {}
    with open(csv_path, newline="") as f:
        for row in csv.DictReader(f):
            if not row["entity_id"]:
                continue
            values = (row[c] for c in row if c not in META_COLUMNS)
            total = 0.0
            for raw in values:
                try:
                    total += float(raw) if raw else 0.0
                except ValueError:
                    continue
            totals.setdefault(row["type"], []).append((row["entity_id"].removeprefix("sensor.").replace("_", " "), total))
    return totals
