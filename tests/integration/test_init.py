"""Tests for the Energy Report integration."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import pytest

from homeassistant.components import persistent_notification
from homeassistant.components.energy.data import async_get_manager
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_capture_events, async_fire_time_changed

from custom_components.ha_energy_report.const import (
    CONF_ADMIN_ONLY,
    CONF_GAS_KWH_PER_M3,
    CONF_LIVING_AREA_ENTITY,
    DOMAIN,
    EVENT_REPORT_GENERATED,
)

from .conftest import _import_daily_statistics

PANELS = "frontend_panels"  # homeassistant.components.frontend.DATA_PANELS


@pytest.fixture(autouse=True)
def no_pdf(monkeypatch):
    """Keep the tests independent of whether WeasyPrint's libraries are installed."""
    monkeypatch.setattr(
        "custom_components.ha_energy_report.generator.pdf_support_error", lambda: "disabled in tests"
    )


async def test_generate_action_defaults_to_previous_month(hass: HomeAssistant, setup_integration, freezer):
    freezer.move_to(datetime(2026, 10, 4, 12, tzinfo=dt_util.get_default_time_zone()))
    events = async_capture_events(hass, EVENT_REPORT_GENERATED)

    response = await hass.services.async_call(DOMAIN, "generate", {}, blocking=True, return_response=True)

    assert response["period_start"] == "2026-09-01"
    assert response["period_end"] == "2026-09-30"
    assert response["pdf_path"] is None
    assert response["report_id"] == "2026-09"
    assert response["url"] == "/ha-energy-report?report=2026-09"
    html = Path(response["html_path"]).read_text()
    assert "Our Home" in html
    assert "300.0" in html  # grid: 30 days x 10 kWh
    assert "€90.00" in html  # grid cost via the energy integration's cost sensor
    assert "(€0.80/m³)" in html  # gas cost statistic
    # Water has no cost configured, so no cost line rather than €0.00.
    assert "€0.00" not in html
    assert "3,000" in html  # water: 3 meters, 30 days x 0.1 m³ together, shown in L
    # Each water meter is listed with its own total.
    assert '<span class="card-source-name">House</span><span>1,500 L</span>' in html
    assert '<span class="card-source-name">Garden</span><span>900 L</span>' in html
    assert '<span class="card-source-name">sensor.water_basement</span><span>600 L</span>' in html
    # A single grid meter isn't listed separately.
    assert html.count('class="card-sources"') == 1
    # Detail pages: electricity (with solar stacked on grid import), gas, water.
    electricity, gas, water = html.split('class="page page--detail')[1:]
    assert html.count('<svg class="daily-chart"') == 3
    assert "Solar (kWh)" in electricity and 'fill="#eda100"/>' in electricity
    assert "Cost (EUR)" in electricity and "Cost (EUR)" in gas
    assert "<polyline" not in water and "Cost (" not in water  # no water cost configured
    # Devices on the electricity page: household 480 kWh (grid 300 + solar 240 +
    # battery 30 - export 60 - battery charging 30), largest device first.
    devices = electricity.split('class="card chart-card devices-card"')[1].split("</section>")[0]
    assert "<h2>Devices</h2>" in devices and "Share of household consumption (480.0 kWh)" in devices
    # The coffee machine is inside the kitchen meter: the kitchen row is what
    # the coffee machine doesn't account for (30 - 6).
    assert devices.index(">Kitchen (other)<") < devices.index(">sensor.fridge<") < devices.index(">Coffee<")
    assert "24.0 kWh · 5%" in devices and "15.0 kWh · 3%" in devices and "6.0 kWh · 1%" in devices
    # Untracked: 480 - kitchen 30 (incl. coffee) - fridge 15.
    assert "Not measured by any device: 435.0 kWh" in devices
    assert len(events) == 1 and events[0].data["trigger"] == "action"
    # Manual runs only notify when asked to.
    assert not persistent_notification._async_get_or_create_notifications(hass)


async def test_month_so_far_reports_are_replaced(hass: HomeAssistant, setup_integration):
    """A newer month-so-far run, then the complete month, replaces earlier
    month-so-far reports of that month; other ranges stay."""
    directory = Path(hass.config.path("energy_reports"))

    async def generate(start: str, end: str) -> None:
        await hass.services.async_call(
            DOMAIN, "generate", {"start_date": start, "end_date": end}, blocking=True, return_response=True
        )

    def reports() -> set[str]:
        return {p.name for p in directory.glob("energy_report_*.html")}

    await generate("2026-09-07", "2026-09-13")  # custom range: never replaced
    await generate("2026-09-01", "2026-09-10")
    await generate("2026-09-01", "2026-09-20")
    assert reports() == {"energy_report_2026-09-07_2026-09-13.html", "energy_report_2026-09-01_2026-09-20.html"}

    # An earlier end date doesn't remove a report that reaches further.
    await generate("2026-09-01", "2026-09-05")
    assert "energy_report_2026-09-01_2026-09-20.html" in reports()

    await generate("2026-09-01", "2026-09-30")
    assert reports() == {"energy_report_2026-09-07_2026-09-13.html", "energy_report_2026-09.html"}


def test_superseded_ids_only_touch_the_same_month():
    from datetime import date

    from custom_components.ha_energy_report.generator import superseded_ids

    existing = ["2026-09", "2026-09-01_2026-09-10", "2026-10-01_2026-10-03", "2026-09-07_2026-09-13", "2026-09-01_bogus"]
    assert superseded_ids(existing, date(2026, 9, 1), date(2026, 9, 30)) == ["2026-09-01_2026-09-10"]
    assert superseded_ids(existing, date(2026, 9, 2), date(2026, 9, 30)) == []


def test_superseded_ids_year():
    from datetime import date

    from custom_components.ha_energy_report.generator import report_id, report_period, superseded_ids

    existing = [
        "2025", "2026-01", "2026-01-01_2026-01-20", "2026-01-01_2026-03-31", "2026-01-01_2026-05-10",
        "2026-01-01_2026-11-28", "2025-01-01_2025-05-10",
    ]
    assert superseded_ids(existing, date(2026, 1, 1), date(2026, 6, 1)) == ["2026-01-01_2026-05-10"]
    assert superseded_ids(existing, date(2026, 1, 1), date(2026, 12, 31)) == [
        "2026-01-01_2026-05-10", "2026-01-01_2026-11-28",
    ]
    assert superseded_ids(existing, date(2026, 1, 1), date(2026, 1, 31)) == ["2026-01-01_2026-01-20"]
    assert report_id(*report_period("2026")) == "2026"


async def test_yearly_report(hass: HomeAssistant, setup_integration, hass_client):
    response = await hass.services.async_call(
        DOMAIN, "generate", {"start_date": "2026-01-01", "end_date": "2026-12-31"},
        blocking=True, return_response=True,
    )
    assert response["report_id"] == "2026"
    assert Path(response["html_path"]).name == "energy_report_2026.html"
    assert "Highest month" in Path(response["html_path"]).read_text()
    client = await hass_client()
    (listed,) = await (await client.get("/api/ha_energy_report/reports")).json()
    assert (listed["id"], listed["period_start"], listed["period_end"]) == ("2026", "2026-01-01", "2026-12-31")
    assert (await client.get("/api/ha_energy_report/reports/2026.html")).status == 200
    result = await hass.services.async_call(DOMAIN, "regenerate_all", {}, blocking=True, return_response=True)
    assert result == {"regenerated": ["2026"], "failed": {}}
    assert await hass.services.async_call(
        DOMAIN, "delete", {"report_id": "2026"}, blocking=True, return_response=True
    ) == {"deleted": ["2026"]}


async def test_generate_action_custom_period(hass: HomeAssistant, setup_integration):
    response = await hass.services.async_call(
        DOMAIN,
        "generate",
        {"start_date": "2026-09-07", "end_date": "2026-09-13", "notify": True},
        blocking=True,
        return_response=True,
    )
    assert Path(response["html_path"]).name == "energy_report_2026-09-07_2026-09-13.html"
    assert "70.0" in Path(response["html_path"]).read_text()  # grid: 7 x 10 kWh
    notifications = persistent_notification._async_get_or_create_notifications(hass)
    (notification,) = notifications.values()
    assert notification["title"] == "Energy report: 2026-09-07 – 2026-09-13"


@pytest.mark.parametrize(
    ("state", "unit", "per_m2"),
    [
        ("100", "m²", "1.1 kWh/m²"),  # 7 days x 1.5 m³ x 10 kWh/m³ / 100 m²
        ("1076.39", "ft²", "1.1 kWh/m²"),  # the same 100 m² in ft²
        ("unavailable", "m²", None),
        ("lots", None, None),
    ],
)
async def test_gas_in_kwh_and_per_living_area(hass: HomeAssistant, setup_integration, state, unit, per_m2):
    hass.states.async_set("sensor.living_area", state, {"unit_of_measurement": unit} if unit else {})
    hass.config_entries.async_update_entry(
        setup_integration,
        options={**setup_integration.options, CONF_GAS_KWH_PER_M3: 10, CONF_LIVING_AREA_ENTITY: "sensor.living_area"},
    )
    await hass.async_block_till_done()
    html = Path((await _generate(hass, "2026-09-07", "2026-09-13"))["html_path"]).read_text()
    assert "≈ 105 kWh at 10.00 kWh/m³" in html
    if per_m2:
        assert per_m2 in html
    else:
        assert "m² living area" not in html


async def test_generate_action_rejects_reversed_period(hass: HomeAssistant, setup_integration):
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN, "generate", {"start_date": "2026-09-13", "end_date": "2026-09-07"}, blocking=True
        )


async def test_monthly_schedule_generates_and_notifies(hass: HomeAssistant, setup_integration, freezer):
    tz = dt_util.get_default_time_zone()
    events = async_capture_events(hass, EVENT_REPORT_GENERATED)
    # Re-arm the daily timer from a point in time before the runs below.
    freezer.move_to(datetime(2026, 9, 30, 6, 0, 0, tzinfo=tz))
    await hass.config_entries.async_reload(setup_integration.entry_id)
    await hass.async_block_till_done()

    # Not the 1st: nothing happens.
    freezer.move_to(datetime(2026, 9, 30, 7, 0, 0, tzinfo=tz))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert not events

    freezer.move_to(datetime(2026, 10, 1, 7, 0, 0, tzinfo=tz))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)

    assert len(events) == 1
    assert events[0].data["trigger"] == "schedule"
    assert events[0].data["period_start"] == "2026-09-01"
    assert Path(hass.config.path("energy_reports", "energy_report_2026-09.html")).exists()

    (notification,) = persistent_notification._async_get_or_create_notifications(hass).values()
    assert notification["title"] == "Energy report: September 2026"
    assert "Grid 300.0 kWh (90.00 EUR)" in notification["message"]
    assert "[Open report](/ha-energy-report?report=2026-09)" in notification["message"]


async def test_german(hass: HomeAssistant, setup_integration, freezer):
    """With Home Assistant set to German, the report, the notification, the
    sidebar title and the default report title are German."""
    tz = dt_util.get_default_time_zone()
    hass.config.language = "de"
    hass.config_entries.async_update_entry(setup_integration, options={**setup_integration.options, "title": "Energy Report"})
    await hass.async_block_till_done()  # options update reloads the entry
    assert hass.data[PANELS]["ha-energy-report"].sidebar_title == "Energieberichte"

    freezer.move_to(datetime(2026, 9, 30, 6, 0, 0, tzinfo=tz))
    await hass.config_entries.async_reload(setup_integration.entry_id)
    await hass.async_block_till_done()
    freezer.move_to(datetime(2026, 10, 1, 7, 0, 0, tzinfo=tz))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)

    html = Path(hass.config.path("energy_reports", "energy_report_2026-09.html")).read_text()
    assert '<html lang="de">' in html and "<title>2026-09</title>" in html and "<h1>Energiebericht</h1>" in html
    assert "1. September – 30. September 2026" in html
    assert "Strom" in html and "Netzbezug" in html and "90,00 €" in html
    (notification,) = persistent_notification._async_get_or_create_notifications(hass).values()
    assert notification["title"] == "Energiebericht: September 2026"
    assert "Netz 300,0 kWh (90,00 EUR)" in notification["message"]
    assert "[Bericht öffnen](/ha-energy-report?report=2026-09)" in notification["message"]


async def test_errors_are_translated(hass: HomeAssistant, setup_integration):
    with pytest.raises(HomeAssistantError) as err:
        await _generate(hass, "2026-09-10", "2026-09-01")
    assert err.value.translation_key == "start_after_end"
    assert err.value.translation_domain == DOMAIN


async def _generate(hass: HomeAssistant, start: str, end: str) -> dict:
    return await hass.services.async_call(
        DOMAIN, "generate", {"start_date": start, "end_date": end}, blocking=True, return_response=True
    )


async def test_api_requires_login(hass: HomeAssistant, setup_integration, hass_client_no_auth):
    await _generate(hass, "2026-09-01", "2026-09-30")
    client = await hass_client_no_auth()
    assert (await client.get("/api/ha_energy_report/reports")).status == 401
    assert (await client.get("/api/ha_energy_report/reports/2026-09.html")).status == 401


async def test_api_lists_and_serves_reports(hass: HomeAssistant, setup_integration, hass_client):
    await _generate(hass, "2026-09-01", "2026-09-30")
    await _generate(hass, "2026-09-07", "2026-09-13")
    client = await hass_client()

    response = await client.get("/api/ha_energy_report/reports?t=1")  # the panel's cache-buster
    assert response.headers["Cache-Control"] == "no-store"  # a fresh report is always listed
    listing = await response.json()
    assert [(r["id"], r["period_start"], r["period_end"], r["pdf"]) for r in listing] == [
        ("2026-09-07_2026-09-13", "2026-09-07", "2026-09-13", False),
        ("2026-09", "2026-09-01", "2026-09-30", False),
    ]

    response = await client.get("/api/ha_energy_report/reports/2026-09.html")
    assert response.status == 200
    assert response.headers["Content-Type"].startswith("text/html")
    assert response.headers["Cache-Control"] == "no-store"
    assert "Our Home" in await response.text()


# The fixture's September, plus its starting reading on August 31.
MONTHS_WITH_DATA = ["2026-08", "2026-09"]


async def test_api_lists_months_with_data(hass: HomeAssistant, setup_integration, hass_client):
    client = await hass_client()
    months = await (await client.get("/api/ha_energy_report/months")).json()
    assert months == MONTHS_WITH_DATA

    # A later month with data is listed too, the empty ones in between aren't.
    await _import_daily_statistics(hass, date(2026, 12, 10), date(2026, 12, 12))
    months = await (await client.get("/api/ha_energy_report/months")).json()
    assert months == [*MONTHS_WITH_DATA, "2026-12"]


async def test_api_months_without_energy_dashboard(hass: HomeAssistant, setup_integration, hass_client):
    (await async_get_manager(hass)).data = None
    client = await hass_client()
    response = await client.get("/api/ha_energy_report/months")
    assert response.status == 200 and await response.json() == []


async def test_api_serves_signed_links(
    hass: HomeAssistant, setup_integration, hass_ws_client, hass_client_no_auth
):
    """The panel prints on iOS by opening a signed link, which carries no token."""
    await _generate(hass, "2026-09-01", "2026-09-30")
    ws = await hass_ws_client()
    await ws.send_json(
        {"id": 1, "type": "auth/sign_path", "path": "/api/ha_energy_report/reports/2026-09.html", "expires": 3600}
    )
    signed = (await ws.receive_json())["result"]["path"]
    client = await hass_client_no_auth()
    response = await client.get(signed)
    assert response.status == 200
    assert "Our Home" in await response.text()
    # The signature is only good for the path it was made for.
    other = signed.replace("2026-09.html", "2026-09.pdf")
    assert (await client.get(other)).status == 401


@pytest.mark.parametrize(
    "filename",
    [
        "2026-08.html",  # not generated
        "2026-09.pdf",  # PDF disabled in tests
        "2026-09.txt",
        "energy_report_2026-09.html",
        "..%2Fenergy_reports%2Fenergy_report_2026-09.html",
        "2026-09.html%00",
    ],
)
async def test_api_rejects_unknown_files(hass: HomeAssistant, setup_integration, hass_client, filename):
    await _generate(hass, "2026-09-01", "2026-09-30")
    client = await hass_client()
    # 400: HA's security filter already rejects some of these before the view.
    assert (await client.get(f"/api/ha_energy_report/reports/{filename}")).status in (400, 404)


async def test_admin_only(
    hass: HomeAssistant, setup_integration, hass_client, hass_read_only_access_token
):
    await _generate(hass, "2026-09-01", "2026-09-30")
    read_only = await hass_client(hass_read_only_access_token)
    admin = await hass_client()
    assert (await read_only.get("/api/ha_energy_report/reports/2026-09.html")).status == 200
    assert hass.data[PANELS]["ha-energy-report"].require_admin is False

    hass.config_entries.async_update_entry(setup_integration, options={**setup_integration.options, CONF_ADMIN_ONLY: True})
    await hass.async_block_till_done()

    assert (await read_only.get("/api/ha_energy_report/reports")).status == 401
    assert (await read_only.get("/api/ha_energy_report/months")).status == 401
    assert (await read_only.get("/api/ha_energy_report/reports/2026-09.html")).status == 401
    assert (await admin.get("/api/ha_energy_report/reports/2026-09.html")).status == 200
    assert hass.data[PANELS]["ha-energy-report"].require_admin is True


async def test_panel_registered_and_api_gone_after_unload(hass: HomeAssistant, setup_integration, hass_client):
    await _generate(hass, "2026-09-01", "2026-09-30")
    assert "ha-energy-report" in hass.data[PANELS]
    client = await hass_client()
    assert (await client.get("/ha_energy_report_static/panel.js")).status == 200

    assert await hass.config_entries.async_unload(setup_integration.entry_id)
    assert "ha-energy-report" not in hass.data[PANELS]
    assert (await client.get("/api/ha_energy_report/reports/2026-09.html")).status == 404


async def test_button_generates_previous_month(hass: HomeAssistant, setup_integration, freezer):
    freezer.move_to(datetime(2026, 10, 4, 12, tzinfo=dt_util.get_default_time_zone()))
    events = async_capture_events(hass, EVENT_REPORT_GENERATED)
    assert {s.entity_id for s in hass.states.async_all("button")} == {
        "button.energy_report_generate_last_month_s_report",
        "button.energy_report_regenerate_all_reports",
    }
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.energy_report_generate_last_month_s_report"}, blocking=True
    )
    await hass.async_block_till_done()
    assert events[0].data["period_start"] == "2026-09-01"
    assert events[0].data["trigger"] == "button"
    # Feedback for whoever pressed it, independent of the notify options.
    notification = persistent_notification._async_get_or_create_notifications(hass)["ha_energy_report_button"]
    assert notification["title"] == "Energy report generated"
    assert "[Open report](/ha-energy-report?report=2026-09)" in notification["message"]


async def test_unload(hass: HomeAssistant, setup_integration):
    assert await hass.config_entries.async_unload(setup_integration.entry_id)
    assert setup_integration.state is ConfigEntryState.NOT_LOADED
