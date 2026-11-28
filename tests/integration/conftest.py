"""Fixtures for the Home Assistant integration tests.

Run these with pytest-homeassistant-custom-component installed (see README).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from homeassistant.components.energy.data import async_get_manager
from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import async_import_statistics
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.ha_energy_report.const import (
    CONF_ADMIN_ONLY,
    CONF_NOTIFY_SERVICES,
    CONF_SCHEDULE_TIME,
    CONF_TITLE,
    DOMAIN,
)

# statistic_id -> (unit, unit_class, daily change)
STATISTICS = {
    "sensor.grid_import": ("kWh", "energy", 10.0),
    "sensor.grid_import_cost": ("EUR", None, 3.0),
    "sensor.grid_export": ("kWh", "energy", 2.0),
    "sensor.solar": ("kWh", "energy", 8.0),
    "sensor.battery_in": ("kWh", "energy", 1.0),
    "sensor.battery_out": ("kWh", "energy", 1.0),
    "sensor.gas": ("m³", "volume", 1.5),
    "sensor.gas_cost": ("EUR", None, 1.2),
    # Three water meters, stored in m³; the report shows L (100 L/day together).
    "sensor.water_house": ("m³", "volume", 0.05),
    "sensor.water_garden": ("m³", "volume", 0.03),
    "sensor.water_basement": ("m³", "volume", 0.02),
    # Individual devices; the coffee machine is measured inside the kitchen sockets.
    "sensor.kitchen_sockets": ("kWh", "energy", 1.0),
    "sensor.fridge": ("kWh", "energy", 0.5),
    "sensor.coffee_machine": ("kWh", "energy", 0.2),
}

def _water(statistic_id: str, name: str | None) -> dict:
    source = {
        "type": "water",
        "stat_energy_from": statistic_id,
        "stat_cost": None,
        "entity_energy_price": None,
        "number_energy_price": None,
    }
    return source | ({"name": name} if name else {})


# Unified grid format (HA 2026.3+). The legacy format is covered in test_statistics.py.
ENERGY_PREFS = {
    "energy_sources": [
        {
            "type": "grid",
            "stat_energy_from": "sensor.grid_import",
            "stat_energy_to": "sensor.grid_export",
            "stat_cost": None,  # computed by the energy integration
            "entity_energy_price": None,
            "number_energy_price": 0.3,
            "stat_compensation": None,
            "entity_energy_price_export": None,
            "number_energy_price_export": None,
            "cost_adjustment_day": 0,
        },
        {"type": "solar", "stat_energy_from": "sensor.solar", "config_entry_solar_forecast": None},
        {"type": "battery", "stat_energy_from": "sensor.battery_out", "stat_energy_to": "sensor.battery_in"},
        {
            "type": "gas",
            "stat_energy_from": "sensor.gas",
            "stat_cost": "sensor.gas_cost",
            "entity_energy_price": None,
            "number_energy_price": None,
        },
        _water("sensor.water_house", "House"),
        _water("sensor.water_garden", "Garden"),
        _water("sensor.water_basement", None),  # no name: falls back to the statistic ID
    ],
    "device_consumption": [
        {"stat_consumption": "sensor.kitchen_sockets", "name": "Kitchen"},
        {"stat_consumption": "sensor.fridge"},  # no name: falls back to the statistic ID
        {"stat_consumption": "sensor.coffee_machine", "name": "Coffee", "included_in_stat": "sensor.kitchen_sockets"},
    ],
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(recorder_mock, enable_custom_integrations):
    """recorder_mock must come before anything that creates `hass`."""
    return


async def _import_daily_statistics(hass: HomeAssistant, first: date, last: date) -> None:
    """One hourly row at local noon per day, so each day's change is the given value."""
    for statistic_id, (unit, unit_class, change) in STATISTICS.items():
        rows = []
        day, total = first - timedelta(days=1), 0.0
        while day <= last:
            noon = dt_util.as_utc(datetime.combine(day, datetime.min.time(), dt_util.get_default_time_zone()) + timedelta(hours=12))
            rows.append({"start": noon, "state": total, "sum": total})
            day, total = day + timedelta(days=1), total + change
        async_import_statistics(
            hass,
            {
                "has_sum": True,
                "mean_type": StatisticMeanType.NONE,
                "name": None,
                "source": "recorder",
                "statistic_id": statistic_id,
                "unit_class": unit_class,
                "unit_of_measurement": unit,
            },
            rows,
        )
    await async_wait_recording_done(hass)


@pytest.fixture
async def energy_setup(recorder_mock, hass: HomeAssistant):
    await hass.config.async_set_time_zone("Europe/Berlin")
    hass.config.currency = "EUR"
    assert await async_setup_component(hass, "energy", {})
    assert await async_setup_component(hass, "notify", {})
    await (await async_get_manager(hass)).async_update(ENERGY_PREFS)
    # What the energy integration's cost sensor would register for grid import.
    hass.data["energy"]["cost_sensors"]["sensor.grid_import"] = "sensor.grid_import_cost"
    await _import_daily_statistics(hass, date(2026, 9, 1), date(2026, 9, 30))
    return hass


@pytest.fixture
async def setup_integration(energy_setup, hass: HomeAssistant, tmp_path):
    hass.config.config_dir = str(tmp_path)
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={
            CONF_TITLE: "Our Home",
            CONF_SCHEDULE_TIME: "07:00:00",
            CONF_NOTIFY_SERVICES: ["persistent_notification"],
            CONF_ADMIN_ONLY: False,
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
