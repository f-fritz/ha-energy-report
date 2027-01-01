"""Tests for the HA-independent report core, using the sample export."""

import re
from datetime import date, timedelta
from pathlib import Path

import pytest

from energy_report_core.aggregate import build_categories, build_report
from energy_report_core.flows import add_calculated_flows, split_flows
from energy_report_core.parser import load_readings
from energy_report_core import render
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


def test_average_price_ignores_usage_from_before_cost_tracking():
    """Cost tracking that starts mid-March at a flat price: the average is that
    price, and later months' dots sit on their columns."""
    days = [date(2026, 2, 1) + timedelta(days=i) for i in range(333)]  # Feb 1 - Dec 30
    usage = {d: 5.0 + d.month for d in days}
    daily = {
        "gas_consumption": usage,
        "gas_consumption_cost": {d: u * 1.3 for d, u in usage.items() if d >= date(2026, 3, 25)},
    }
    gas = next(
        c for c in build_categories(daily, date(2026, 1, 1), date(2026, 12, 31), gas_kwh_per_m3=10.0) if c.key == "gas"
    )
    assert gas.price_per_unit == pytest.approx(1.3)
    assert gas.extra["price_per_kwh"] == pytest.approx(0.13)

    svg = str(daily_usage_cost_chart(gas.months, unit="m³", decimals=1, currency="EUR", color="#000", monthly=True))
    tops = [float(y) for y in re.findall(r'<path d="M[\d.]+,[\d.]+V[\d.]+Q[\d.]+,([\d.]+)', svg)]  # Feb-Dec
    dots = [float(y) for y in re.findall(r'<circle cx="[\d.]+" cy="([\d.]+)"', svg)]  # Mar-Dec
    assert dots[1:] == pytest.approx(tops[2:], abs=0.1)
    assert dots[0] > tops[1] + 5  # March: only a week of it has a cost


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


# ---------- German ----------

from datetime import datetime  # noqa: E402

from energy_report_core.i18n import STRINGS, Translator, normalize_language  # noqa: E402


def test_languages_have_the_same_texts():
    assert STRINGS["de"].keys() == STRINGS["en"].keys()


@pytest.mark.parametrize(("raw", "lang"), [("de", "de"), ("de-DE", "de"), ("de_AT", "de"), ("fr", "en"), (None, "en")])
def test_normalize_language(raw, lang):
    assert normalize_language(raw) == lang


def test_german_formats():
    de, en = Translator("de"), Translator("en")
    assert (de.number(1234.5), en.number(1234.5)) == ("1.234,5", "1,234.5")
    assert (de.money(89.2, "EUR"), en.money(89.2, "EUR")) == ("89,20 €", "€89.20")
    jan1, jan31 = date(2026, 1, 1), date(2026, 1, 31)
    assert de.date_range(jan1, jan31) == "1. Januar – 31. Januar 2026"
    assert en.date_range(jan1, jan31) == "January 1 – January 31, 2026"
    assert de.date_range(date(2025, 12, 15), date(2026, 1, 14)) == "15. Dezember 2025 – 14. Januar 2026"
    assert de.weekday_date(date(2026, 1, 17)) == "Sa., 17. Jan."
    assert de.date_time(datetime(2026, 11, 28, 7, 5)) == "28.11.2026, 07:05"
    assert de.period_label(date(2026, 3, 1), date(2026, 3, 31)) == "März 2026"


def test_german_report_has_no_english_left():
    report = build_report(demo_daily_data(*JAN), "Energiebericht", *JAN, language="de")
    html = render_html(report)
    assert '<html lang="de">' in html
    for text in ("Strom", "Netzbezug", "Kosten pro Tag", "Höchster Tag", "Seite 2 von 4", "Ø", "1. Januar – 31. Januar 2026", "Sa., "):
        assert text in html, text
    visible = re.sub(r"<style>.*?</style>|<[^>]+>", " ", html, flags=re.S)
    english = ("Generated", "Electricity", "Usage", "Cost", "Highest", "per day", "page ", "exported", "self-consumed", "avg ", "no data")
    assert not [w for w in english if w in visible]
    assert re.search(r"\d+,\d{2} €", html) and "€" + "0" not in visible  # "89,20 €", never "€89.20"


# ---------- devices ----------

from energy_report_core.demo import demo_device_totals  # noqa: E402
from energy_report_core.models import DeviceReading  # noqa: E402


def _devices_section(html: str) -> str:
    return html.split('class="card chart-card devices-card"')[1].split("</section>")[0]


def test_devices_sorted_with_top_ten_and_rest(demo_report):
    report = build_report(demo_daily_data(*JAN), "Demo", *JAN, device_totals=demo_device_totals(*JAN))
    totals = [d.total for d in report.devices]
    assert totals == sorted(totals, reverse=True) and len(totals) == 13
    section = _devices_section(render_html(report))
    assert "Top 10 devices" in section
    assert section.count("<path") == 10
    assert re.search(r"3 more devices: [\d.]+ kWh", section)
    assert "Share of household consumption" in section


def test_devices_ranked_by_own_consumption():
    """A room meter keeps what its plugs don't measure; rows add up without overlap."""
    devices = [
        DeviceReading("sensor.room", "Living room", 50.0),
        DeviceReading("sensor.tv", "TV", 20.0, "sensor.room"),
        DeviceReading("sensor.lamp", "Lamp", 10.0, "sensor.room"),
        DeviceReading("sensor.fridge", "Fridge", 30.0),
        DeviceReading("sensor.orphan", "Orphan plug", 5.0, "sensor.not_configured"),
        DeviceReading("sensor.idle", "Idle", 0.0),
    ]
    report = build_report(demo_daily_data(*JAN), "Demo", *JAN, device_totals=devices)
    assert [(d.name, d.total, d.is_rest) for d in report.devices] == [
        ("Fridge", 30.0, False),
        ("Living room", 20.0, True),  # 50 - TV 20 - lamp 10
        ("TV", 20.0, False),
        ("Lamp", 10.0, False),
        ("Orphan plug", 5.0, False),  # parent not configured: counts on its own
    ]
    # Measured: room 50 + fridge 30 + orphan 5.
    assert report.untracked_consumption == pytest.approx(report.household_consumption - 85.0)
    section = _devices_section(render_html(report))
    assert "<h2>Devices</h2>" in section and "more device" not in section
    assert ">Living room (other)<" in section and "Not measured by any device" in section


def test_plugs_measuring_more_than_their_room():
    devices = [DeviceReading("r", "Room", 10.0), DeviceReading("p", "Plug", 12.0, "r")]
    report = build_report(demo_daily_data(*JAN), "Demo", *JAN, device_totals=devices)
    assert [(d.name, d.total) for d in report.devices] == [("Plug", 12.0)]  # room's rest clamped to 0


def test_long_room_name_keeps_the_suffix():
    devices = [DeviceReading("r", "A very long name for the ground floor living room", 10.0), DeviceReading("p", "Plug", 4.0, "r")]
    svg = render_html(build_report(demo_daily_data(*JAN), "Demo", *JAN, device_totals=devices))
    assert re.search(r">A very long name[^<]*… \(other\)<", svg)


def test_one_more_device_is_singular():
    devices = [DeviceReading(f"d{i}", f"Device {i}", 100.0 - i) for i in range(11)]
    section = _devices_section(render_html(build_report(demo_daily_data(*JAN), "Demo", *JAN, device_totals=devices)))
    assert "1 more device: 90.0 kWh" in section


def test_no_devices_section_without_devices(demo_report):
    assert 'class="card chart-card devices-card"' not in render_html(demo_report)


def test_devices_in_german():
    report = build_report(demo_daily_data(*JAN), "Demo", *JAN, language="de", device_totals=demo_device_totals(*JAN))
    section = _devices_section(render_html(report))
    assert "Top 10 Geräte" in section and "3 weitere Geräte" in section and "Anteil am Hausverbrauch" in section
    assert re.search(r"\d+,\d kWh · \d+ %", section)


# ---------- gas in kWh, usage per m² ----------


def _gas(report):
    return next(c for c in report.categories if c.key == "gas")


def test_gas_in_m3_is_converted_to_approximate_kwh(demo_report):
    gas = _gas(demo_report)
    assert gas.unit == "m³"
    assert gas.extra["kwh_factor"] == 10.5
    assert gas.extra["kwh_approx"] == pytest.approx(gas.total_consumption * 10.5)
    assert gas.extra["price_per_kwh"] == pytest.approx(gas.total_cost / gas.extra["kwh_approx"])
    assert "per_m2" not in gas.extra  # no living area given
    html = render_html(demo_report)
    assert "kWh at 10.50 kWh/m³" in html and "/kWh" in html and "m² living area" not in html


def test_gas_conversion_can_be_turned_off():
    gas = _gas(build_report(demo_daily_data(*JAN), "Demo", *JAN, gas_kwh_per_m3=0))
    assert "kwh_approx" not in gas.extra and "price_per_kwh" not in gas.extra


def test_gas_per_m2_of_living_area():
    report = build_report(demo_daily_data(*JAN), "Demo", *JAN, gas_kwh_per_m3=10, living_area=125)
    gas = _gas(report)
    assert report.living_area == 125
    assert gas.extra["per_m2"] == pytest.approx(gas.total_consumption * 10 / 125)
    html = render_html(report)
    assert "Per m² living area" in html and f"{gas.extra['per_m2']:.1f} kWh/m²" in html


def test_gas_per_m2_without_conversion_stays_in_m3():
    gas = _gas(build_report(demo_daily_data(*JAN), "Demo", *JAN, gas_kwh_per_m3=0, living_area=100))
    assert gas.extra["per_m2"] == pytest.approx(gas.total_consumption / 100)
    assert "m³/m²" in render_html(build_report(demo_daily_data(*JAN), "Demo", *JAN, gas_kwh_per_m3=0, living_area=100))


def test_gas_metered_in_kwh_is_not_converted():
    report = build_report(demo_daily_data(*JAN), "Demo", *JAN, unit_overrides={"gas": "kWh"}, living_area=100)
    gas = _gas(report)
    assert "kwh_approx" not in gas.extra
    assert gas.extra["per_m2"] == pytest.approx(gas.total_consumption / 100)


def test_gas_kwh_and_per_m2_in_german():
    html = render_html(build_report(demo_daily_data(*JAN), "Demo", *JAN, living_area=120, language="de"))
    assert "kWh bei 10,50 kWh/m³" in html and "Pro m² Wohnfläche" in html


@pytest.mark.parametrize(
    ("end", "expected"), [(date(2026, 1, 31), "2026-01"), (date(2026, 1, 15), "2026-01-01_2026-01-15")]
)
def test_document_title_is_the_period(end, expected):
    """Browsers suggest the document title as the file name when printing."""
    start = date(2026, 1, 1)
    html = render_html(build_report(demo_daily_data(start, end), "Demo", start, end))
    assert f"<title>{expected}</title>" in html
    assert "<h1>Demo</h1>" in html


def test_print_colors_match_the_charts():
    """Every chart color darkened for paper occurs in the charts and has the
    same replacement in the print rules of styles.css and panel.js."""
    html = render_html(build_report(demo_daily_data(*JAN), "Demo", *JAN, device_totals=demo_device_totals(*JAN)))
    body = html[html.index("<body") :]
    package = Path(render.__file__).parent
    css = (package / "templates" / "styles.css").read_text()
    panel = (package.parent / "frontend" / "panel.js").read_text()
    for screen, paper in render.PRINT_CHART_COLORS.items():
        assert screen in body
        prop, color = paper.replace('"', "").split("=")
        for source in (css, panel):
            assert re.search(re.escape(f"[{screen}]") + r"[^{}]*\{ " + f"{prop}: {color}; }}", source), screen


def test_yearly_report_has_one_bar_per_month():
    start, end = date(2025, 1, 1), date(2025, 12, 31)
    daily = demo_daily_data(start, end)
    # Gas was only measured from July on.
    for key in ("gas_consumption", "gas_consumption_cost"):
        daily[key] = {d: v for d, v in daily[key].items() if d.month >= 7}
    report = build_report(daily, "Demo", start, end)
    assert report.period_id == "2025" and report.monthly
    grid = next(c for c in report.categories if c.key == "grid")
    gas = next(c for c in report.categories if c.key == "gas")
    assert len(grid.months) == len(grid.weeks) == 12
    assert sum(p.usage for p in grid.months) == pytest.approx(grid.total_consumption)
    assert sum(p.cost for p in grid.months) == pytest.approx(grid.total_cost)
    assert not any(b.is_partial for b in grid.weeks)
    assert [p.usage is None for p in gas.months] == [True] * 6 + [False] * 6
    assert gas.monthly_average == pytest.approx(gas.total_consumption / 184 * 365.25 / 12)

    html = render_html(report)
    chart = re.search(r'<svg class="daily-chart".*?</svg>', html, re.S).group()
    assert chart.count('class="daily-chart-hit"') == 12
    assert "January 2025: " in chart and ">Dec</text>" in chart
    assert "Highest month" in html and "Highest day" not in html and "/wk" not in html
    german = render_html(build_report(daily, "Demo", start, end, language="de"))
    assert "Kosten pro Monat" in german and "Höchster Monat" in german and "pro Tag" not in german


@pytest.mark.parametrize(
    ("start", "end", "monthly"),
    [
        (date(2026, 1, 1), date(2026, 1, 31), False),
        (date(2026, 1, 1), date(2026, 2, 3), True),  # year so far
        (date(2026, 9, 20), date(2026, 10, 10), False),
        (date(2026, 4, 1), date(2026, 6, 30), True),
    ],
)
def test_which_periods_are_monthly(start, end, monthly):
    report = build_report(demo_daily_data(start, end), "Demo", start, end)
    assert report.monthly is monthly
    assert ("Highest month" in render_html(report)) is monthly
