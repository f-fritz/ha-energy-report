"""Tests for the Energy Report config and options flows."""

from __future__ import annotations

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.setup import async_setup_component

from custom_components.ha_energy_report.const import (
    CONF_ADMIN_ONLY,
    CONF_GAS_KWH_PER_M3,
    CONF_LIVING_AREA_ENTITY,
    CONF_NOTIFY_SERVICES,
    CONF_SCHEDULE_TIME,
    CONF_TITLE,
    DOMAIN,
)


async def test_user_flow_creates_entry_with_token(hass: HomeAssistant, energy_setup):
    assert await async_setup_component(hass, "persistent_notification", {})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_TITLE: "Home",
            CONF_SCHEDULE_TIME: "06:30:00",
            CONF_NOTIFY_SERVICES: ["notify.persistent_notification"],
            CONF_ADMIN_ONLY: True,
            CONF_LIVING_AREA_ENTITY: "sensor.living_area",
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {}
    assert result["options"] == {
        CONF_TITLE: "Home",
        CONF_SCHEDULE_TIME: "06:30:00",
        CONF_NOTIFY_SERVICES: ["persistent_notification"],
        CONF_ADMIN_ONLY: True,
        CONF_GAS_KWH_PER_M3: 10.5,
        CONF_LIVING_AREA_ENTITY: "sensor.living_area",
    }


async def test_options_flow(hass: HomeAssistant, setup_integration):
    result = await hass.config_entries.options.async_init(setup_integration.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {CONF_TITLE: "New", CONF_SCHEDULE_TIME: "08:00:00", CONF_NOTIFY_SERVICES: [], CONF_ADMIN_ONLY: False},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert setup_integration.options[CONF_SCHEDULE_TIME] == "08:00:00"
    assert setup_integration.options[CONF_GAS_KWH_PER_M3] == 10.5  # the default
    assert CONF_LIVING_AREA_ENTITY not in setup_integration.options  # optional
