"""Tests for regenerating and deleting reports."""

from __future__ import annotations

from pathlib import Path

import pytest
import voluptuous as vol

from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from pytest_homeassistant_custom_component.common import async_capture_events

from custom_components.ha_energy_report.const import DOMAIN, EVENT_REPORT_GENERATED


@pytest.fixture(autouse=True)
def no_pdf(monkeypatch):
    """Keep the tests independent of whether WeasyPrint's libraries are installed."""
    monkeypatch.setattr(
        "custom_components.ha_energy_report.generator.pdf_support_error", lambda: "disabled in tests"
    )


async def _call(hass: HomeAssistant, service: str, data: dict | None = None) -> dict:
    return await hass.services.async_call(DOMAIN, service, data or {}, blocking=True, return_response=True)


def _reports(hass: HomeAssistant) -> dict[str, str]:
    """{file name: content} of the report folder."""
    return {p.name: p.read_text() for p in Path(hass.config.path("energy_reports")).glob("energy_report_*")}


async def _three_reports(hass: HomeAssistant) -> None:
    await _call(hass, "generate", {"start_date": "2026-09-01", "end_date": "2026-09-30"})
    await _call(hass, "generate", {"start_date": "2026-09-07", "end_date": "2026-09-13"})
    # Generated after the longer one: the two month-so-far reports coexist.
    await _call(hass, "generate", {"start_date": "2026-09-01", "end_date": "2026-09-20"})


async def test_regenerate_all(hass: HomeAssistant, setup_integration):
    await _three_reports(hass)
    directory = Path(hass.config.path("energy_reports"))
    for path in directory.glob("energy_report_*.html"):
        path.write_text("an old report")
    # An outdated PDF from when PDF output still worked gets removed.
    (directory / "energy_report_2026-09.pdf").write_text("old pdf")
    events = async_capture_events(hass, EVENT_REPORT_GENERATED)

    response = await _call(hass, "regenerate_all")

    assert response == {
        "regenerated": ["2026-09-01_2026-09-20", "2026-09", "2026-09-07_2026-09-13"],
        "failed": {},
    }
    files = _reports(hass)
    # Same set of reports (no month-so-far clean-up), each rebuilt for its own period.
    assert set(files) == {
        "energy_report_2026-09.html",
        "energy_report_2026-09-07_2026-09-13.html",
        "energy_report_2026-09-01_2026-09-20.html",
    }
    assert "an old report" not in "".join(files.values())
    assert "September 7 – September 13, 2026" in files["energy_report_2026-09-07_2026-09-13.html"]
    assert [e.data["trigger"] for e in events] == ["regenerate"] * 3
    assert not persistent_notification._async_get_or_create_notifications(hass)


async def test_regenerate_all_carries_on_after_a_failure(hass: HomeAssistant, setup_integration, monkeypatch):
    await _three_reports(hass)
    from custom_components.ha_energy_report import generator

    load = generator.async_load_energy_data

    async def failing_for_one(hass, start, end):
        if start.day == 7:
            raise HomeAssistantError("statistics unavailable")
        return await load(hass, start, end)

    monkeypatch.setattr(generator, "async_load_energy_data", failing_for_one)
    response = await _call(hass, "regenerate_all")
    assert response["regenerated"] == ["2026-09-01_2026-09-20", "2026-09"]
    assert response["failed"] == {"2026-09-07_2026-09-13": "statistics unavailable"}


async def test_regenerate_all_button(hass: HomeAssistant, setup_integration):
    await _three_reports(hass)
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.energy_report_regenerate_all_reports"}, blocking=True
    )
    (notification,) = persistent_notification._async_get_or_create_notifications(hass).values()
    assert notification["title"] == "Energy reports regenerated"
    assert notification["message"] == "All 3 reports were generated again."


async def test_delete_one_and_all(hass: HomeAssistant, setup_integration):
    await _three_reports(hass)
    assert await _call(hass, "delete", {"report_id": "2026-09-07_2026-09-13"}) == {
        "deleted": ["2026-09-07_2026-09-13"]
    }
    assert set(_reports(hass)) == {"energy_report_2026-09.html", "energy_report_2026-09-01_2026-09-20.html"}

    assert await _call(hass, "delete", {"all": True}) == {"deleted": ["2026-09-01_2026-09-20", "2026-09"]}
    assert _reports(hass) == {}
    assert await _call(hass, "delete", {"all": True}) == {"deleted": []}


@pytest.mark.parametrize(
    ("data", "error", "key"),
    [
        ({}, ServiceValidationError, "delete_what"),
        ({"all": False}, ServiceValidationError, "delete_what"),
        ({"report_id": "2026-08"}, ServiceValidationError, "report_not_found"),
        ({"report_id": "../secrets"}, vol.Invalid, None),
        ({"report_id": "2026-09", "all": True}, vol.Invalid, None),
    ],
)
async def test_delete_validation(hass: HomeAssistant, setup_integration, data, error, key):
    await _three_reports(hass)
    with pytest.raises(error) as err:
        await _call(hass, "delete", data)
    if key:
        assert err.value.translation_key == key
    assert len(_reports(hass)) == 3  # nothing deleted
