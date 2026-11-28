"""Read daily energy dashboard data from the recorder's long-term statistics."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.components.energy.const import DOMAIN as ENERGY_DOMAIN
from homeassistant.components.energy.data import async_get_manager
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import get_metadata, statistics_during_period
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .energy_report_core.flows import add_calculated_flows
from .energy_report_core.models import DailyData

# Units the report cards expect (see energy_report_core/aggregate.py).
ENERGY_UNITS = {"energy": "kWh", "volume": "m³"}
WATER_UNITS = {"volume": "L"}

# Types whose individual meters are listed on the report cards.
BREAKDOWN_TYPES = ("grid_consumption", "solar_production", "water_consumption", "gas_consumption")


@dataclass(frozen=True)
class Source:
    statistic_id: str
    name: str | None = None  # custom name from the energy dashboard config


@dataclass
class EnergyData:
    daily: DailyData
    unit_overrides: dict[str, str] = field(default_factory=dict)
    # Per-meter totals for the period: {type: [(display name, total), ...]}
    source_totals: dict[str, list[tuple[str, float]]] = field(default_factory=dict)
    # Individual devices (energy dashboard order): (display name, kWh, top level).
    # Not top level: measured inside another device (`included_in_stat`).
    device_totals: list[tuple[str, float, bool]] = field(default_factory=list)


def energy_sources(prefs: dict[str, Any], cost_sensors: dict[str, str]) -> dict[str, list[Source]]:
    """Map report type name -> statistics from the energy dashboard config.

    Every source counts, e.g. three water meters are three `water_consumption`
    sources. Handles both grid formats: the unified one (HA 2026.3+: one grid
    source per connection with `stat_energy_from`/`stat_energy_to`) and the
    legacy one (a single grid source with `flow_from`/`flow_to` lists).
    """
    types: dict[str, list[Source]] = {}

    def add(type_name: str, statistic_id: str | None, name: str | None = None) -> None:
        if statistic_id:
            types.setdefault(type_name, []).append(Source(statistic_id, name))

    def add_cost(type_name: str, source: dict[str, Any]) -> None:
        # Costs are either a statistic the user picked, or computed by the
        # energy integration into a `sensor.<name>_cost` entity, keyed by the
        # import statistic.
        energy_stat = source.get("stat_energy_from")
        add(type_name, source.get("stat_cost") or (energy_stat and cost_sensors.get(energy_stat)))

    for source in prefs.get("energy_sources", []):
        name = source.get("name")
        match source["type"]:
            case "grid" if "flow_from" in source or "flow_to" in source:
                for flow in source.get("flow_from", []):
                    add("grid_consumption", flow.get("stat_energy_from"))
                    add_cost("grid_consumption_cost", flow)
                for flow in source.get("flow_to", []):
                    add("grid_return", flow.get("stat_energy_to"))
            case "grid":
                add("grid_consumption", source.get("stat_energy_from"), name)
                add_cost("grid_consumption_cost", source)
                add("grid_return", source.get("stat_energy_to"), name)
            case "solar":
                add("solar_production", source.get("stat_energy_from"), name)
            case "battery":
                add("battery_out", source.get("stat_energy_from"), name)
                add("battery_in", source.get("stat_energy_to"), name)
            case "gas" | "water" as kind:
                add(f"{kind}_consumption", source.get("stat_energy_from"), name)
                add_cost(f"{kind}_consumption_cost", source)
    return types


async def _daily_changes(
    hass: HomeAssistant, statistic_ids: set[str], start: datetime, end: datetime, units: dict[str, str]
) -> dict[str, dict[date, float]]:
    if not statistic_ids:
        return {}
    rows = await get_instance(hass).async_add_executor_job(
        statistics_during_period, hass, start, end, statistic_ids, "day", units, {"change"}
    )
    return {
        statistic_id: {
            dt_util.as_local(dt_util.utc_from_timestamp(row["start"])).date(): row.get("change") or 0.0
            for row in stat_rows
        }
        for statistic_id, stat_rows in rows.items()
    }


def _display_name(hass: HomeAssistant, source: Source, metadata: dict[str, tuple[int, Any]]) -> str:
    if source.name:
        return source.name
    if (state := hass.states.get(source.statistic_id)) and state.name:
        return state.name
    if (meta := metadata.get(source.statistic_id)) and meta[1].get("name"):
        return meta[1]["name"]
    return source.statistic_id


async def async_load_energy_data(hass: HomeAssistant, period_start: date, period_end: date) -> EnergyData:
    """Return the energy dashboard's daily data for the period (inclusive), with
    `calculated_*` flows added, plus unit overrides and per-meter totals."""
    prefs = (await async_get_manager(hass)).data
    if not prefs or not prefs.get("energy_sources"):
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="no_energy_sources")

    cost_sensors: dict[str, str] = hass.data.get(ENERGY_DOMAIN, {}).get("cost_sensors", {})
    sources = energy_sources(prefs, cost_sensors)
    if not sources:
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="no_energy_sensors")

    start = dt_util.start_of_local_day(period_start)
    end = dt_util.start_of_local_day(period_end + timedelta(days=1))

    devices = [d for d in prefs.get("device_consumption", []) if d.get("stat_consumption")]
    device_ids = {d["stat_consumption"] for d in devices}
    water_ids = {s.statistic_id for s in sources.get("water_consumption", [])}
    all_ids = {s.statistic_id for group in sources.values() for s in group} | device_ids
    changes = await _daily_changes(hass, all_ids - water_ids, start, end, ENERGY_UNITS)
    changes |= await _daily_changes(hass, water_ids, start, end, WATER_UNITS)
    metadata = await get_instance(hass).async_add_executor_job(
        lambda: get_metadata(hass, statistic_ids=all_ids)
    )

    data: DailyData = {}
    for type_name, group in sources.items():
        series: dict[date, float] = {}
        for source in group:
            for day, value in changes.get(source.statistic_id, {}).items():
                series[day] = series.get(day, 0.0) + value
        # No statistics at all for the period (e.g. a cost sensor that only
        # started recording later) means "unknown", not zero: leave it out.
        if series:
            data[type_name] = series

    source_totals = {
        type_name: [
            (_display_name(hass, s, metadata), sum(changes.get(s.statistic_id, {}).values()))
            for s in sources[type_name]
        ]
        for type_name in BREAKDOWN_TYPES
        if type_name in sources
    }

    unit_overrides: dict[str, str] = {}
    gas_ids = {s.statistic_id for s in sources.get("gas_consumption", [])}
    if any(metadata[i][1].get("unit_class") == "energy" for i in gas_ids if i in metadata):
        unit_overrides["gas"] = ENERGY_UNITS["energy"]

    device_totals = [
        (
            _display_name(hass, Source(d["stat_consumption"], d.get("name")), metadata),
            sum(changes.get(d["stat_consumption"], {}).values()),
            not d.get("included_in_stat"),
        )
        for d in devices
    ]

    return EnergyData(add_calculated_flows(data), unit_overrides, source_totals, device_totals)


def previous_month(today: date) -> tuple[date, date]:
    last_day = today.replace(day=1) - timedelta(days=1)
    return last_day.replace(day=1), last_day
