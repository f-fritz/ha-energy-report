"""Config flow for Energy Report."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TimeSelector,
)

from .const import (
    CONF_ADMIN_ONLY,
    CONF_GAS_KWH_PER_M3,
    CONF_LIVING_AREA_ENTITY,
    CONF_NOTIFY_SERVICES,
    CONF_SCHEDULE_TIME,
    CONF_TITLE,
    DEFAULT_SCHEDULE_TIME,
    DEFAULT_TITLE,
    DOMAIN,
)
from .energy_report_core.aggregate import DEFAULT_GAS_KWH_PER_M3


def _options_schema(hass: HomeAssistant, current: dict[str, Any]) -> vol.Schema:
    # Legacy notify actions (notify.mobile_app_*, notify.persistent_notification, ...);
    # `send_message` is the entity-based action and needs a target, so leave it out.
    notify_services = sorted(s for s in hass.services.async_services_for_domain("notify") if s != "send_message")
    return vol.Schema(
        {
            vol.Required(CONF_TITLE, default=current.get(CONF_TITLE, DEFAULT_TITLE)): TextSelector(),
            vol.Required(
                CONF_SCHEDULE_TIME, default=current.get(CONF_SCHEDULE_TIME, DEFAULT_SCHEDULE_TIME)
            ): TimeSelector(),
            vol.Optional(CONF_NOTIFY_SERVICES, default=current.get(CONF_NOTIFY_SERVICES, [])): SelectSelector(
                SelectSelectorConfig(
                    options=notify_services,
                    multiple=True,
                    custom_value=True,
                    mode=SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Required(CONF_ADMIN_ONLY, default=current.get(CONF_ADMIN_ONLY, False)): BooleanSelector(),
            vol.Required(
                CONF_GAS_KWH_PER_M3, default=current.get(CONF_GAS_KWH_PER_M3, DEFAULT_GAS_KWH_PER_M3)
            ): NumberSelector(
                NumberSelectorConfig(min=0, max=20, step=0.01, unit_of_measurement="kWh/m³", mode=NumberSelectorMode.BOX)
            ),
            # A suggested value rather than a default, so the field can be cleared.
            vol.Optional(
                CONF_LIVING_AREA_ENTITY, description={"suggested_value": current.get(CONF_LIVING_AREA_ENTITY)}
            ): EntitySelector(EntitySelectorConfig(domain=["sensor", "input_number", "number"])),
        }
    )


def _clean(user_input: dict[str, Any]) -> dict[str, Any]:
    # Accept "notify.foo" as well as "foo" for custom values.
    services = [s.removeprefix("notify.") for s in user_input.get(CONF_NOTIFY_SERVICES, [])]
    return {**user_input, CONF_NOTIFY_SERVICES: services}


class EnergyReportConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title=DEFAULT_TITLE, data={}, options=_clean(user_input))
        return self.async_show_form(step_id="user", data_schema=_options_schema(self.hass, {}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> EnergyReportOptionsFlow:
        return EnergyReportOptionsFlow()


class EnergyReportOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=_clean(user_input))
        return self.async_show_form(
            step_id="init", data_schema=_options_schema(self.hass, dict(self.config_entry.options))
        )
