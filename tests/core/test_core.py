"""Tests for the HA-independent report core, using the sample export."""

from datetime import date
from pathlib import Path

import pytest

from energy_report_core.aggregate import build_report
from energy_report_core.flows import add_calculated_flows, split_flows
from energy_report_core.parser import load_readings
from energy_report_core.render import render_html

SAMPLE = Path(__file__).parents[2] / "sample_data" / "energy.csv"


@pytest.fixture(scope="module")
def sample():
    if not SAMPLE.exists():  # real household data, gitignored
        pytest.skip(f"{SAMPLE} not present")
    return load_readings(SAMPLE)


def test_flows_match_frontend_calculated_rows(sample):
    """The Python port reproduces the export's `calculated_*` rows day by day."""
    raw = {k: v for k, v in sample.items() if not k.startswith("calculated_")}
    computed = add_calculated_flows(raw)
    calculated = [k for k in sample if k.startswith("calculated_")]
    assert len(calculated) == 8
    for key in calculated:
        for day, value in sample[key].items():
            assert computed[key][day] == pytest.approx(value, abs=1e-9), (key, day)


def test_split_flows_grid_charges_battery():
    flows = split_flows(from_grid=5, to_grid=0, solar=0, to_battery=3, from_battery=0)
    assert flows["calculated_grid_to_battery"] == 3
    assert flows["calculated_consumed_grid"] == 2
    assert flows["calculated_total_consumption"] == 2


def test_report_from_sample(sample):
    report = build_report(sample, "Test")
    assert (report.period_start, report.period_end) == (date(2026, 7, 1), date(2026, 7, 31))
    cards = {c.key: c for c in report.categories}
    assert cards["grid"].total_consumption == pytest.approx(118.661, abs=0.001)
    assert cards["solar"].total_cost is None
    assert cards["water"].unit == "L"
    assert cards["water"].price_unit == "m³"
    assert len(cards["grid"].weeks) == 5
    assert cards["grid"].weeks[0].is_partial and cards["grid"].weeks[-1].is_partial


def test_explicit_period_filters_days(sample):
    report = build_report(sample, "Test", date(2026, 7, 6), date(2026, 7, 12))
    grid = next(c for c in report.categories if c.key == "grid")
    assert grid.total_consumption == pytest.approx(sum(sample["grid_consumption"][date(2026, 7, d)] for d in range(6, 13)))
    assert [w.is_partial for w in grid.weeks] == [False]


def test_unit_override_and_currency(sample):
    report = build_report(sample, "Test", currency="USD", unit_overrides={"gas": "kWh"})
    gas = next(c for c in report.categories if c.key == "gas")
    assert (gas.unit, gas.price_unit, gas.currency) == ("kWh", "kWh", "USD")


def test_html_is_self_contained(sample):
    html = render_html(build_report(sample, "My Report"))
    assert "<style>" in html and "styles.css" not in html
    assert "My Report" in html and "€" in html
