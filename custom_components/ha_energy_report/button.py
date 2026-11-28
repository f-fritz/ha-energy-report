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
from .generator import EnergyReportConfigEntry, async_generate_report, async_regenerate_all, translator
from .statistics import previous_month

_LOGGER = logging.getLogger(__name__)

# One notification for button presses, replaced on each press.
NOTIFICATION_ID = f"{DOMAIN}_button"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: EnergyReportConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([GenerateReportButton(entry), RegenerateAllButton(entry)])


class _ReportButton(ButtonEntity):
    _attr_has_entity_name = True

    def __init__(self, entry: EnergyReportConfigEntry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_{self._attr_translation_key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="Energy Report",
            entry_type=DeviceEntryType.SERVICE,
        )


class RegenerateAllButton(_ReportButton):
    """Generate every existing report again, e.g. after an update."""

    _attr_translation_key = "regenerate_all"

    async def async_press(self) -> None:
        tr = translator(self.hass)
        result = await async_regenerate_all(self.hass, self._entry)
        if result.failed:
            message = tr(
                "notify_regenerated_failed",
                count=len(result.regenerated),
                failed=len(result.failed),
                ids=", ".join(result.failed),
            )
        elif result.regenerated:
            message = tr("notify_regenerated", count=len(result.regenerated))
        else:
            message = tr("notify_regenerated_none")
        persistent_notification.async_create(self.hass, message, tr("notify_regenerated_title"), NOTIFICATION_ID)


class GenerateReportButton(_ReportButton):
    _attr_translation_key = "generate_last_month"

    async def async_press(self) -> None:
        """Generate last month's report and report the outcome as a notification
        (pressing a button in the UI gives no other feedback)."""
        start, end = previous_month(dt_util.now().date())
        tr = translator(self.hass)
        try:
            generated = await async_generate_report(self.hass, self._entry, start, end, trigger="button")
        except Exception as err:
            _LOGGER.exception("Generating the energy report failed")
            persistent_notification.async_create(
                self.hass,
                tr("notify_failed_error", period=tr.month_year(start), error=err),
                tr("notify_failed_title"),
                NOTIFICATION_ID,
            )
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="generate_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        persistent_notification.async_create(
            self.hass,
            f"{tr('notify_generated', period=generated.period_label)}\n\n[{tr('notify_open')}]({generated.url})",
            tr("notify_generated_title"),
            NOTIFICATION_ID,
        )
