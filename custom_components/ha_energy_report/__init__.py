"""Energy Report: monthly energy dashboard report (HTML, plus PDF where possible)."""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

import voluptuous as vol

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import Platform
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util

from .api import async_register_views
from .const import (
    ATTR_ALL,
    ATTR_END_DATE,
    ATTR_NOTIFY,
    ATTR_REPORT_ID,
    ATTR_START_DATE,
    CONF_ADMIN_ONLY,
    CONF_SCHEDULE_TIME,
    DEFAULT_SCHEDULE_TIME,
    DOMAIN,
    PANEL_ELEMENT,
    PANEL_JS_URL,
    PANEL_URL_PATH,
    REPORT_ID_RE,
    SERVICE_DELETE,
    SERVICE_GENERATE,
    SERVICE_REGENERATE_ALL,
)
from .generator import (
    EnergyReportConfigEntry,
    EnergyReportRuntimeData,
    async_check_pdf_support,
    async_delete_reports,
    async_generate_report,
    async_regenerate_all,
    async_notify,
    async_notify_generated,
    output_dir,
    translator,
)
from .statistics import previous_month

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.BUTTON]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

GENERATE_SCHEMA = vol.Schema(
    {
        vol.Inclusive(ATTR_START_DATE, "period"): cv.date,
        vol.Inclusive(ATTR_END_DATE, "period"): cv.date,
        vol.Optional(ATTR_NOTIFY, default=False): cv.boolean,
    }
)

DELETE_SCHEMA = vol.Schema(
    {
        vol.Exclusive(ATTR_REPORT_ID, "which"): vol.All(cv.string, vol.Match(rf"^{REPORT_ID_RE}$")),
        vol.Exclusive(ATTR_ALL, "which"): cv.boolean,
    }
)

DATA_PANEL_JS_REGISTERED = f"{DOMAIN}_panel_js_registered"


def _loaded_entry(hass: HomeAssistant) -> EnergyReportConfigEntry:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_set_up")
    return entries[0]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async def handle_generate(call: ServiceCall) -> ServiceResponse:
        entry = _loaded_entry(hass)

        if ATTR_START_DATE in call.data:
            start, end = call.data[ATTR_START_DATE], call.data[ATTR_END_DATE]
        else:
            start, end = previous_month(dt_util.now().date())
        if start > end:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="start_after_end")

        generated = await async_generate_report(hass, entry, start, end, trigger="action")
        if call.data[ATTR_NOTIFY]:
            await async_notify_generated(hass, entry, generated)
        return generated.as_dict() if call.return_response else None

    async def handle_regenerate_all(call: ServiceCall) -> ServiceResponse:
        result = await async_regenerate_all(hass, _loaded_entry(hass))
        return result.as_dict() if call.return_response else None

    async def handle_delete(call: ServiceCall) -> ServiceResponse:
        _loaded_entry(hass)
        if call.data.get(ATTR_ALL):
            report_ids = None
        elif ATTR_REPORT_ID in call.data:
            report_ids = [call.data[ATTR_REPORT_ID]]
        else:  # nothing chosen, or all: false
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="delete_what")
        deleted = await async_delete_reports(hass, report_ids)
        return {"deleted": deleted} if call.return_response else None

    hass.services.async_register(
        DOMAIN,
        SERVICE_GENERATE,
        handle_generate,
        schema=GENERATE_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_REGENERATE_ALL,
        handle_regenerate_all,
        schema=vol.Schema({}),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_DELETE,
        handle_delete,
        schema=DELETE_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: EnergyReportConfigEntry) -> bool:
    entry.runtime_data = EnergyReportRuntimeData(pdf_error=await async_check_pdf_support(hass))
    directory = output_dir(hass)
    await hass.async_add_executor_job(lambda: directory.mkdir(exist_ok=True))

    async_register_views(hass)
    await _async_register_panel(hass, entry)
    entry.async_on_unload(lambda: frontend.async_remove_panel(hass, PANEL_URL_PATH, warn_if_unknown=False))

    schedule = dt_util.parse_time(entry.options.get(CONF_SCHEDULE_TIME, DEFAULT_SCHEDULE_TIME))
    if schedule is None:
        raise HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key="invalid_schedule_time",
            translation_placeholders={"time": str(entry.options[CONF_SCHEDULE_TIME])},
        )

    @callback
    def _scheduled(_now: datetime) -> None:
        today = dt_util.now().date()
        if today.day == 1:
            entry.async_create_background_task(
                hass, _async_monthly_report(hass, entry), f"{DOMAIN} monthly report"
            )

    entry.async_on_unload(
        async_track_time_change(
            hass, _scheduled, hour=schedule.hour, minute=schedule.minute, second=schedule.second
        )
    )
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_monthly_report(hass: HomeAssistant, entry: EnergyReportConfigEntry) -> None:
    start, end = previous_month(dt_util.now().date())
    try:
        generated = await async_generate_report(hass, entry, start, end, trigger="schedule")
    except Exception:
        _LOGGER.exception("Generating the monthly energy report failed")
        # Details stay in the log rather than going to (possibly external) notify targets.
        tr = translator(hass)
        await async_notify(
            hass, entry, tr("notify_failed_title"), tr("notify_failed", period=tr.month_year(start))
        )
        return
    await async_notify_generated(hass, entry, generated)


async def _async_register_panel(hass: HomeAssistant, entry: EnergyReportConfigEntry) -> None:
    # The panel's JavaScript has no data in it, so it's served like any frontend file.
    # Static routes can't be removed again, hence only once per run.
    if not hass.data.get(DATA_PANEL_JS_REGISTERED):
        await hass.http.async_register_static_paths(
            [StaticPathConfig(PANEL_JS_URL, str(Path(__file__).parent / "frontend" / "panel.js"), cache_headers=False)]
        )
        hass.data[DATA_PANEL_JS_REGISTERED] = True
    version = (await async_get_integration(hass, DOMAIN)).version
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL_PATH,
        webcomponent_name=PANEL_ELEMENT,
        sidebar_title=translator(hass)("sidebar_title"),
        sidebar_icon="mdi:file-chart",
        module_url=f"{PANEL_JS_URL}?v={version}",
        require_admin=entry.options.get(CONF_ADMIN_ONLY, False),
    )


async def _async_options_updated(hass: HomeAssistant, entry: EnergyReportConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: EnergyReportConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
