"""Button that generates last month's report on demand."""

from __future__ import annotations

import logging

from homeassistant.components import persistent_notification
from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .generator import EnergyReportConfigEntry, async_generate_report
from .statistics import previous_month

_LOGGER = logging.getLogger(__name__)

# One notification for button presses, replaced on each press.
NOTIFICATION_ID = f"{DOMAIN}_button"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EnergyReportConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([GenerateReportButton(entry)])


class GenerateReportButton(ButtonEntity):
    _attr_has_entity_name = True
    _attr_translation_key = "generate_last_month"

    def __init__(self, entry: EnergyReportConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_generate_last_month"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="Energy Report",
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_press(self) -> None:
        """Generate last month's report and report the outcome as a notification
        (pressing a button in the UI gives no other feedback)."""
        start, end = previous_month(dt_util.now().date())
        try:
            generated = await async_generate_report(self.hass, self._entry, start, end, trigger="button")
        except Exception as err:
            _LOGGER.exception("Generating the energy report failed")
            persistent_notification.async_create(
                self.hass,
                f"The report for {start:%B %Y} couldn't be generated: {err}",
                "Energy report failed",
                NOTIFICATION_ID,
            )
            raise HomeAssistantError(f"Generating the energy report failed: {err}") from err
        persistent_notification.async_create(
            self.hass,
            f"The report for {generated.period_label} is ready.\n\n[Open report]({generated.url})",
            "Energy report generated",
            NOTIFICATION_ID,
        )
