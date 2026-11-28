"""Synthetic demo data: a made-up household for previewing the report.

No real readings anywhere: everything is generated from a fixed seed, so the
CLI and tests can render a full report without a (personal) CSV export.
"""

from __future__ import annotations

import math
import random
from datetime import date, timedelta

from .flows import add_calculated_flows
from .models import DailyData, DeviceReading

# Made-up tariffs, in EUR.
GRID_PRICE = 0.31  # per kWh
GAS_PRICE = 1.18  # per m³
WATER_PRICE = 4.6 / 1000  # per L (4.60 per m³)


def demo_daily_data(period_start: date, period_end: date, seed: int = 7) -> DailyData:
    """Daily series for every report type, `calculated_*` flows included."""
    rng = random.Random(seed)
    data: DailyData = {}

    def put(type_name: str, day: date, value: float) -> None:
        data.setdefault(type_name, {})[day] = round(value, 3)

    day = period_start
    while day <= period_end:
        weekend = day.weekday() >= 5
        # Seasonal factor: 1 in mid-winter, 0 in mid-summer.
        winter = (1 + math.cos(2 * math.pi * (day.timetuple().tm_yday - 15) / 365)) / 2

        solar = max(0.0, rng.gauss(4 + 20 * (1 - winter), 5))
        household = rng.uniform(7, 11) + (2.5 if weekend else 0) + 3 * winter
        self_used = min(solar, household * rng.uniform(0.45, 0.7))
        grid_import = household - self_used
        put("solar_production", day, solar)
        put("grid_return", day, solar - self_used)
        put("grid_consumption", day, grid_import)
        put("grid_consumption_cost", day, grid_import * GRID_PRICE)

        gas = max(0.2, rng.gauss(0.6 + 7 * winter, 0.8)) + (0.4 if weekend else 0)
        put("gas_consumption", day, gas)
        put("gas_consumption_cost", day, gas * GAS_PRICE)

        water = max(40.0, rng.gauss(260 if weekend else 190, 45))
        put("water_consumption", day, water)
        put("water_consumption_cost", day, water * WATER_PRICE)

        day += timedelta(days=1)

    return add_calculated_flows(data)


# Made-up individual devices: (id, name, kWh per day, parent device id).
# "Living room" is a room meter; the TV and lamp plugs are inside it.
DEMO_DEVICES = [
    ("sensor.heat_pump_water_heater", "Heat pump water heater", 1.8, None),
    ("sensor.dishwasher", "Dishwasher", 0.75, None),
    ("sensor.fridge", "Fridge", 0.7, None),
    ("sensor.tumble_dryer", "Tumble dryer", 0.65, None),
    ("sensor.living_room", "Living room", 1.1, None),
    ("sensor.tv", "TV and media", 0.35, "sensor.living_room"),
    ("sensor.lamps", "Living room lamps", 0.15, "sensor.living_room"),
    ("sensor.freezer", "Freezer", 0.55, None),
    ("sensor.washing_machine", "Washing machine", 0.5, None),
    ("sensor.office", "Office PC and monitors", 0.5, None),
    ("sensor.oven", "Oven", 0.4, None),
    ("sensor.coffee_machine", "Coffee machine", 0.25, None),
    ("sensor.router", "Network and router", 0.2, None),
]


def demo_device_totals(period_start: date, period_end: date, seed: int = 11) -> list[DeviceReading]:
    """Period totals per demo device."""
    rng = random.Random(seed)
    days = (period_end - period_start).days + 1
    return [
        DeviceReading(id_, name, round(per_day * days * rng.uniform(0.8, 1.2), 2), parent)
        for id_, name, per_day, parent in DEMO_DEVICES
    ]
