"""Tests for the HA-independent report core, using the sample export."""

import re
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


# ---------- detail pages (synthetic demo data, always available) ----------

from energy_report_core.charts import _nice_step, _step_decimals, daily_usage_cost_chart  # noqa: E402
from energy_report_core.demo import demo_daily_data  # noqa: E402

JAN = (date(2026, 1, 1), date(2026, 1, 31))


@pytest.fixture(scope="module")
def demo_report():
    return build_report(demo_daily_data(*JAN), "Demo", *JAN)


def test_detail_pages_cover_every_day(demo_report):
    assert [c.key for c in demo_report.detail_pages] == ["grid", "gas", "water"]
    for cat in demo_report.detail_pages:
        assert [p.day for p in cat.days] == [date(2026, 1, d) for d in range(1, 32)]
        assert sum(p.usage for p in cat.days) == pytest.approx(cat.total_consumption)
        assert sum(p.cost for p in cat.days) == pytest.approx(cat.total_cost)


def test_detail_page_only_for_metered_categories():
    daily = {k: v for k, v in demo_daily_data(*JAN).items() if not k.startswith("gas")}
    report = build_report(daily, "Demo", *JAN)
    assert [c.key for c in report.detail_pages] == ["grid", "water"]


def test_missing_days_stay_gaps():
    daily = demo_daily_data(*JAN)
    del daily["water_consumption"][date(2026, 1, 5)]
    del daily["water_consumption_cost"][date(2026, 1, 5)]
    water = next(c for c in build_report(daily, "Demo", *JAN).detail_pages if c.key == "water")
    assert (water.days[4].usage, water.days[4].cost) == (None, None)
    svg = daily_usage_cost_chart(water.days, unit="L", decimals=0, currency="EUR", color="#000")
    assert "Mon, Jan 5: no data" in svg


def test_chart_without_cost_has_no_cost_axis(demo_report):
    grid = demo_report.detail_pages[0]
    days = [type(p)(p.day, p.usage, None) for p in grid.days]
    svg = daily_usage_cost_chart(days, unit="kWh", decimals=1, currency="EUR", color="#000")
    assert "<polyline" not in svg and "€" not in svg
    assert svg.count("<path") == 31


def test_cost_axis_tracks_average_price(demo_report):
    """At a flat price (gas) every cost dot sits exactly on its column's top."""
    gas = next(c for c in demo_report.detail_pages if c.key == "gas")
    svg = str(daily_usage_cost_chart(gas.days, unit="m³", decimals=1, currency="EUR", color="#000"))

    tops = [float(y) for y in re.findall(r'<path d="M[\d.]+,[\d.]+V[\d.]+Q[\d.]+,([\d.]+)', svg)]
    dots = [float(y) for y in re.findall(r'<circle cx="[\d.]+" cy="([\d.]+)"', svg)]
    assert dots == pytest.approx(tops, abs=0.1)


@pytest.mark.parametrize(
    ("maximum", "step", "decimals"),
    [(16.3, 5, 0), (9.4, 2.5, 1), (316, 100, 0), (0.9, 0.25, 2), (0, 1, 0)],
)
def test_nice_axis_steps(maximum, step, decimals):
    assert _nice_step(maximum) == pytest.approx(step)
    assert _step_decimals(_nice_step(maximum)) == decimals


def test_demo_report_renders_four_pages(demo_report):
    html = render_html(demo_report)
    assert html.count('class="page page--detail') == 3
    assert html.count("<svg class=\"daily-chart\"") == 3
    assert "page 4 of 4" in html


def test_electricity_chart_stacks_solar_on_grid(demo_report):
    html = render_html(demo_report)
    electricity, gas = html.split('class="page page--detail')[1:3]
    assert "Solar (kWh)" in electricity and "kWh solar" in electricity
    solar_days = sum(1 for p in demo_report.categories[1].days if p.usage)
    # Segments thinner than half a pixel are skipped.
    assert solar_days - 2 <= electricity.count('fill="#eda100"/>') <= solar_days
    assert "#eda100" not in gas


def test_cost_dots_on_grid_segment_under_stacked_solar(demo_report):
    """Fixed price: every dot sits on top of the grid segment, below the solar stack."""
    grid = demo_report.detail_pages[0]
    svg = str(daily_usage_cost_chart(
        grid.days, unit="kWh", decimals=1, currency="EUR", color="#000",
        stacked=[5.0] * len(grid.days), stacked_color="#eda100",
    ))
    grid_tops = [float(y) for y in re.findall(r'<path d="M[\d.]+,[\d.]+V[\d.]+Q[\d.]+,([\d.]+)[^"]*" fill="#000"', svg)]
    solar_bottoms = [float(y) for y in re.findall(r'<path d="M[\d.]+,([\d.]+)V[^"]*" fill="#eda100"', svg)]
    dots = [float(y) for y in re.findall(r'<circle cx="[\d.]+" cy="([\d.]+)"', svg)]
    assert dots == pytest.approx(grid_tops, abs=0.1)
    assert [b + 2 for b in solar_bottoms] == pytest.approx(grid_tops, abs=0.02)  # 2px gap, solar on top


def test_cost_dot_follows_actual_cost(demo_report):
    """A pricier day's dot sits above its column, a cheaper day's below."""
    grid = demo_report.detail_pages[0]
    days = list(grid.days)
    days[0] = type(days[0])(days[0].day, days[0].usage, days[0].cost * 1.5)
    days[1] = type(days[1])(days[1].day, days[1].usage, days[1].cost * 0.5)
    svg = str(daily_usage_cost_chart(days, unit="kWh", decimals=1, currency="EUR", color="#000"))
    tops = [float(y) for y in re.findall(r'<path d="M[\d.]+,[\d.]+V[\d.]+Q[\d.]+,([\d.]+)', svg)]
    dots = [float(y) for y in re.findall(r'<circle cx="[\d.]+" cy="([\d.]+)"', svg)]
    assert dots[0] < tops[0] - 5 and dots[1] > tops[1] + 5  # SVG y grows downwards


@pytest.mark.parametrize(("maximum", "step"), [(6.23, 2), (12.49, 5), (1.84, 1), (11.8, 5), (0.3, 1), (230, 100)])
def test_cost_ticks_are_whole_numbers(maximum, step):
    from energy_report_core.charts import _integer_step

    assert _integer_step(maximum) == step


def test_cost_axis_labels_are_integers(demo_report):
    for cat in demo_report.detail_pages:
        svg = str(daily_usage_cost_chart(cat.days, unit=cat.unit, decimals=1, currency="EUR", color="#000"))
        labels = re.findall(r">€([\d,.]+)<", svg)
        assert labels and all(label.replace(",", "").isdigit() for label in labels), labels


def test_electricity_cost_axis_has_a_tick_per_whole_unit(demo_report):
    html = render_html(demo_report)
    electricity, gas = html.split('class="page page--detail')[1:3]
    grid_labels = [int(v) for v in re.findall(r">€(\d+)</text>", electricity)]
    assert grid_labels == list(range(len(grid_labels))) and len(grid_labels) >= 4
    gas_labels = [int(v) for v in re.findall(r">€(\d+)</text>", gas)]
    assert gas_labels[1] - gas_labels[0] > 1  # other pages keep the automatic step


def test_forced_cost_step_falls_back_when_labels_would_collide(demo_report):
    grid = demo_report.detail_pages[0]
    pricey = [type(p)(p.day, p.usage, p.cost * 20) for p in grid.days]  # ~€90/day
    svg = str(daily_usage_cost_chart(pricey, unit="kWh", decimals=1, currency="EUR", color="#000", cost_tick_step=1))
    labels = [int(v) for v in re.findall(r">€(\d+)</text>", svg)]
    assert labels[1] - labels[0] > 1
