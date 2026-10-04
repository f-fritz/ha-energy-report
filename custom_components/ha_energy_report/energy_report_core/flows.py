"""Split grid/solar/battery energy into flows (solar → home, solar → grid, ...).

Python port of `computeConsumptionSingle` from the Home Assistant frontend
(src/data/energy.ts). That is the code that produces the `calculated_*` rows in
an energy dashboard CSV export. Applying it per day gives the same numbers the
dashboard shows, so the report doesn't have to depend on an export.
"""

from __future__ import annotations

from .models import DailyData

# Daily input series consumed by the split, keyed by report type name.
FLOW_INPUTS = ("grid_consumption", "grid_return", "solar_production", "battery_in", "battery_out")


def split_flows(
    from_grid: float, to_grid: float, solar: float, to_battery: float, from_battery: float
) -> dict[str, float]:
    to_grid = max(to_grid, 0.0)
    to_battery = max(to_battery, 0.0)
    solar = max(solar, 0.0)
    from_grid = max(from_grid, 0.0)
    from_battery = max(from_battery, 0.0)

    used_total = from_grid + solar + from_battery - to_grid - to_battery
    used_total_remaining = max(used_total, 0.0)

    # Grid import exceeding consumption must have gone into the battery;
    # account for it before filling the battery from solar.
    grid_to_battery = max(0.0, min(to_battery, from_grid - used_total_remaining))
    to_battery -= grid_to_battery
    from_grid -= grid_to_battery

    solar_to_battery = min(solar, to_battery)
    to_battery -= solar_to_battery
    solar -= solar_to_battery

    solar_to_grid = min(solar, to_grid)
    to_grid -= solar_to_grid
    solar -= solar_to_grid

    battery_to_grid = min(from_battery, to_grid)
    from_battery -= battery_to_grid

    grid_to_battery_2 = min(from_grid, to_battery)
    grid_to_battery += grid_to_battery_2
    from_grid -= grid_to_battery_2

    used_solar = min(used_total_remaining, solar)
    used_total_remaining -= used_solar

    used_battery = min(from_battery, used_total_remaining)
    used_total_remaining -= used_battery

    used_grid = min(used_total_remaining, from_grid)

    return {
        "calculated_consumed_solar": used_solar,
        "calculated_consumed_grid": used_grid,
        "calculated_consumed_battery": used_battery,
        "calculated_total_consumption": used_total,
        "calculated_grid_to_battery": grid_to_battery,
        "calculated_battery_to_grid": battery_to_grid,
        "calculated_solar_to_battery": solar_to_battery,
        "calculated_solar_to_grid": solar_to_grid,
    }


def add_calculated_flows(data: DailyData) -> DailyData:
    """Return a copy of `data` with the `calculated_*` daily series added."""
    days = sorted({day for key in FLOW_INPUTS for day in data.get(key, {})})
    result: DailyData = {key: dict(values) for key, values in data.items()}
    for day in days:
        inputs = [data.get(key, {}).get(day, 0.0) for key in FLOW_INPUTS]
        for key, value in split_flows(*inputs).items():
            result.setdefault(key, {})[day] = value
    return result
