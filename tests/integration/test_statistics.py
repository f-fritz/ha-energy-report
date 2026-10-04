"""Tests for reading sources from the energy dashboard config."""

from __future__ import annotations

from custom_components.ha_energy_report.statistics import Source, energy_sources

COST_SENSORS = {"sensor.import_a": "sensor.import_a_cost"}


def test_unified_grid_format_with_several_meters():
    prefs = {
        "energy_sources": [
            {"type": "grid", "stat_energy_from": "sensor.import_a", "stat_energy_to": "sensor.export_a",
             "stat_cost": None, "name": "Main"},
            {"type": "grid", "stat_energy_from": "sensor.import_b", "stat_energy_to": None,
             "stat_cost": "sensor.import_b_cost"},
            # Export-only grid connection, as migrated from the legacy format.
            {"type": "grid", "stat_energy_from": None, "stat_energy_to": "sensor.export_c", "stat_cost": None},
            {"type": "water", "stat_energy_from": "sensor.w1", "stat_cost": None, "name": "House"},
            {"type": "water", "stat_energy_from": "sensor.w2", "stat_cost": "sensor.w2_cost"},
            {"type": "water", "stat_energy_from": "sensor.w3", "stat_cost": None},
        ]
    }
    sources = energy_sources(prefs, COST_SENSORS)
    assert sources["grid_consumption"] == [Source("sensor.import_a", "Main"), Source("sensor.import_b")]
    assert sources["grid_consumption_cost"] == [Source("sensor.import_a_cost"), Source("sensor.import_b_cost")]
    assert sources["grid_return"] == [Source("sensor.export_a", "Main"), Source("sensor.export_c")]
    assert sources["water_consumption"] == [Source("sensor.w1", "House"), Source("sensor.w2"), Source("sensor.w3")]
    assert sources["water_consumption_cost"] == [Source("sensor.w2_cost")]


def test_legacy_grid_format():
    prefs = {
        "energy_sources": [
            {
                "type": "grid",
                "flow_from": [
                    {"stat_energy_from": "sensor.import_a", "stat_cost": None},
                    {"stat_energy_from": "sensor.import_b", "stat_cost": "sensor.import_b_cost"},
                ],
                "flow_to": [{"stat_energy_to": "sensor.export_a"}],
                "cost_adjustment_day": 0,
            }
        ]
    }
    sources = energy_sources(prefs, COST_SENSORS)
    assert sources["grid_consumption"] == [Source("sensor.import_a"), Source("sensor.import_b")]
    assert sources["grid_consumption_cost"] == [Source("sensor.import_a_cost"), Source("sensor.import_b_cost")]
    assert sources["grid_return"] == [Source("sensor.export_a")]
