"""Generate report files and send notifications about them."""

from __future__ import annotations

import asyncio
import logging
import re
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.util import dt as dt_util

from .const import (
    CONF_GAS_KWH_PER_M3,
    CONF_LIVING_AREA_ENTITY,
    CONF_NOTIFY_SERVICES,
    CONF_TITLE,
    DEFAULT_TITLE,
    EVENT_REPORT_GENERATED,
    FILE_PREFIX,
    OUTPUT_DIR,
    DOMAIN,
    PANEL_URL_PATH,
    REPORT_ID_RE,
)
from .energy_report_core.aggregate import DEFAULT_GAS_KWH_PER_M3, build_report
from .energy_report_core.i18n import Translator
from .energy_report_core.models import ReportData, is_full_month, is_monthly, period_id
from .energy_report_core.render import pdf_support_error, render_html, render_pdf_bytes
from .statistics import async_load_energy_data

_LOGGER = logging.getLogger(__name__)


@dataclass
class EnergyReportRuntimeData:
    pdf_error: str | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


type EnergyReportConfigEntry = ConfigEntry[EnergyReportRuntimeData]


@dataclass
class GeneratedReport:
    report: ReportData
    report_id: str
    html_path: Path
    pdf_path: Path | None

    @property
    def url(self) -> str:
        """The report in the sidebar panel (requires logging in to Home Assistant)."""
        return panel_url(self.report_id)

    @property
    def period_label(self) -> str:
        start, end = self.report.period_start, self.report.period_end
        return Translator(self.report.language).period_label(start, end)

    def as_dict(self) -> dict[str, Any]:
        return {
            "period_start": self.report.period_start.isoformat(),
            "period_end": self.report.period_end.isoformat(),
            "report_id": self.report_id,
            "url": self.url,
            # Local paths, e.g. for attaching the PDF in your own automation.
            "html_path": str(self.html_path),
            "pdf_path": str(self.pdf_path) if self.pdf_path else None,
        }


def translator(hass: HomeAssistant) -> Translator:
    """Reports and notifications follow Home Assistant's system language."""
    return Translator(hass.config.language)


def report_title(hass: HomeAssistant, entry: EnergyReportConfigEntry) -> str:
    """The configured title; the untouched default is shown in the report's language."""
    title = entry.options.get(CONF_TITLE, DEFAULT_TITLE)
    return translator(hass)("default_title") if title == DEFAULT_TITLE else title


# Area units a living area sensor may report, in m².
AREA_UNITS_IN_M2 = {"m²": 1.0, "m2": 1.0, "ft²": 0.09290304, "ft2": 0.09290304}


def living_area(hass: HomeAssistant, entry: EnergyReportConfigEntry) -> float | None:
    """The living area in m² from the configured entity's current state, or
    None if none is configured or its state isn't a usable area."""
    entity_id = entry.options.get(CONF_LIVING_AREA_ENTITY)
    if not entity_id:
        return None
    state = hass.states.get(entity_id)
    if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
        _LOGGER.warning("Living area entity %s has no state, leaving out usage per m²", entity_id)
        return None
    unit = state.attributes.get("unit_of_measurement")
    factor = AREA_UNITS_IN_M2.get(unit, 1.0) if unit else 1.0
    if unit and unit not in AREA_UNITS_IN_M2:
        _LOGGER.warning("Living area entity %s is in %s, not m²; reading it as m²", entity_id, unit)
    try:
        area = float(state.state) * factor
    except ValueError:
        _LOGGER.warning("Living area entity %s isn't a number (%s), leaving out usage per m²", entity_id, state.state)
        return None
    return area if area > 0 else None


def report_id(start: date, end: date) -> str:
    """`2026` for a calendar year, `2026-09` for a month, else `2026-09-01_2026-09-15` (see REPORT_ID_RE)."""
    return period_id(start, end)


def output_dir(hass: HomeAssistant) -> Path:
    return Path(hass.config.path(OUTPUT_DIR))


def panel_url(rid: str) -> str:
    return f"/{PANEL_URL_PATH}?report={rid}"


# energy_report_<id>.<html|pdf>, see REPORT_ID_RE.
FILE_RE = re.compile(rf"{FILE_PREFIX}(?P<id>{REPORT_ID_RE})\.(?P<ext>html|pdf)")


def report_period(rid: str) -> tuple[date, date]:
    """`2026` -> that year; `2026-09` -> Sep 1-30; `2026-09-01_2026-09-15` -> those two dates."""
    if "_" in rid:
        start, end = rid.split("_")
        return date.fromisoformat(start), date.fromisoformat(end)
    if "-" not in rid:
        return date(int(rid), 1, 1), date(int(rid), 12, 31)
    year, month = (int(part) for part in rid.split("-"))
    return date(year, month, 1), date(year, month, monthrange(year, month)[1])


def existing_report_ids(directory: Path) -> list[str]:
    """Ids of the reports in the output folder (those with an HTML file), oldest first."""
    if not directory.is_dir():
        return []
    ids = {m["id"] for path in directory.iterdir() if (m := FILE_RE.fullmatch(path.name)) and m["ext"] == "html"}
    return sorted(ids, key=report_period)


@dataclass
class RegenerateResult:
    regenerated: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)  # report id -> error

    def as_dict(self) -> dict[str, Any]:
        return {"regenerated": self.regenerated, "failed": self.failed}


async def async_regenerate_all(hass: HomeAssistant, entry: EnergyReportConfigEntry) -> RegenerateResult:
    """Generate every existing report again for its own period, e.g. after an
    update that changes the reports. No notifications; one report failing
    doesn't stop the others."""
    result = RegenerateResult()
    for rid in await hass.async_add_executor_job(existing_report_ids, output_dir(hass)):
        start, end = report_period(rid)
        try:
            # Keep the set of reports as it is: no month-so-far clean-up here.
            await async_generate_report(hass, entry, start, end, trigger="regenerate", remove_superseded=False)
        except Exception as err:  # noqa: BLE001 - reported per report, the rest carries on
            _LOGGER.exception("Regenerating energy report %s failed", rid)
            result.failed[rid] = str(err)
        else:
            result.regenerated.append(rid)
    return result


async def async_delete_reports(hass: HomeAssistant, report_ids: list[str] | None) -> list[str]:
    """Delete the given reports (HTML and PDF), or all of them for None.
    Returns the ids deleted; unknown ids raise before anything is deleted."""
    directory = output_dir(hass)
    existing = await hass.async_add_executor_job(existing_report_ids, directory)
    if report_ids is None:
        report_ids = existing
    elif unknown := [rid for rid in report_ids if rid not in existing]:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="report_not_found",
            translation_placeholders={"report_id": ", ".join(unknown)},
        )

    def delete() -> None:
        for rid in report_ids:
            for ext in ("html", "pdf"):
                (directory / f"{FILE_PREFIX}{rid}.{ext}").unlink(missing_ok=True)

    await hass.async_add_executor_job(delete)
    _LOGGER.info("Deleted energy reports: %s", ", ".join(report_ids) or "none")
    return list(report_ids)


async def async_generate_report(
    hass: HomeAssistant,
    entry: EnergyReportConfigEntry,
    period_start: date,
    period_end: date,
    trigger: str,
    *,
    remove_superseded: bool = True,
) -> GeneratedReport:
    """Build the report for the period and write it to the output folder."""
    if period_start > period_end:
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="start_after_end")

    runtime = entry.runtime_data
    async with runtime.lock:
        energy = await async_load_energy_data(hass, period_start, period_end)
        report = build_report(
            energy.daily,
            report_title(hass, entry),
            period_start,
            period_end,
            currency=hass.config.currency,
            unit_overrides=energy.unit_overrides,
            source_totals=energy.source_totals,
            generated_at=dt_util.now(),
            language=hass.config.language,
            device_totals=energy.device_totals,
            gas_kwh_per_m3=entry.options.get(CONF_GAS_KWH_PER_M3, DEFAULT_GAS_KWH_PER_M3),
            living_area=living_area(hass, entry),
        )
        rid = report_id(period_start, period_end)
        directory = output_dir(hass)
        html_path = directory / f"{FILE_PREFIX}{rid}.html"
        pdf_path = directory / f"{FILE_PREFIX}{rid}.pdf" if runtime.pdf_error is None else None
        if not await hass.async_add_executor_job(_render_and_write, report, html_path, pdf_path):
            pdf_path = None
            # No PDF this time: don't leave an outdated one from an earlier run.
            stale_pdf = directory / f"{FILE_PREFIX}{rid}.pdf"
            await hass.async_add_executor_job(lambda: stale_pdf.unlink(missing_ok=True))
        if remove_superseded:
            await hass.async_add_executor_job(_remove_superseded, directory, period_start, period_end)

    generated = GeneratedReport(report=report, report_id=rid, html_path=html_path, pdf_path=pdf_path)
    hass.bus.async_fire(EVENT_REPORT_GENERATED, {**generated.as_dict(), "trigger": trigger})
    _LOGGER.info("Generated energy report for %s: %s", generated.period_label, html_path)
    return generated


def superseded_ids(existing: list[str], period_start: date, period_end: date) -> list[str]:
    """Report ids made obsolete by a new report for `period_start`..`period_end`.

    A month-so-far report (e.g. `2026-11-01_2026-11-28`) is superseded by any
    later report of the same month that also starts on the 1st and reaches at
    least as far: a newer month-so-far run, or the complete month (`2026-11`).
    Likewise a year-so-far report (e.g. `2026-01-01_2026-11-28`) by a later one
    of that year or the complete year (`2026`), unless it ends with a month:
    that may be e.g. a quarter someone generated on purpose. Other custom
    ranges are left alone.
    """
    if period_start.day != 1:
        return []
    new_id = report_id(period_start, period_end)
    prefix = f"{period_start:%Y-%m}-01_"
    year_so_far = period_start.month == 1 and period_end.year == period_start.year and is_monthly(period_start, period_end)
    obsolete = []
    for rid in existing:
        if rid == new_id or not rid.startswith(prefix) or not re.fullmatch(REPORT_ID_RE, rid):
            continue
        old_end = date.fromisoformat(rid.split("_")[1])
        if year_so_far:
            ends_with_month = is_full_month(old_end.replace(day=1), old_end)
            if period_start.year == old_end.year and 1 < old_end.month and old_end <= period_end and not ends_with_month:
                obsolete.append(rid)
            continue
        if old_end.year == period_start.year and old_end.month == period_start.month and old_end <= period_end:
            obsolete.append(rid)
    return obsolete


def _remove_superseded(directory: Path, period_start: date, period_end: date) -> None:
    existing = {
        path.name.removeprefix(FILE_PREFIX).rsplit(".", 1)[0]: path
        for path in directory.glob(f"{FILE_PREFIX}*.*")
    }
    for rid in superseded_ids(list(existing), period_start, period_end):
        for ext in ("html", "pdf"):
            path = directory / f"{FILE_PREFIX}{rid}.{ext}"
            if path.is_file():
                path.unlink()
                _LOGGER.debug("Removed superseded energy report %s", path.name)


def _render_and_write(report: ReportData, html_path: Path, pdf_path: Path | None) -> bool:
    """Write the HTML report and, if `pdf_path` is given, the PDF. Returns
    whether the PDF was written; a PDF failure doesn't lose the HTML report."""
    html = render_html(report)
    html_path.parent.mkdir(parents=True, exist_ok=True)
    html_path.write_text(html, encoding="utf-8")
    if not pdf_path:
        return False
    try:
        pdf_path.write_bytes(render_pdf_bytes(html))
    except Exception:
        _LOGGER.exception("Rendering the PDF report failed, only the HTML report was written")
        return False
    return True


async def async_check_pdf_support(hass: HomeAssistant) -> str | None:
    error = await hass.async_add_executor_job(pdf_support_error)
    if error:
        _LOGGER.info("Energy reports will be HTML only, no PDF: %s", error)
    return error


def _summary(report: ReportData) -> str:
    tr = Translator(report.language)
    parts = []
    for cat in report.categories:
        if not cat.total_consumption:
            continue
        text = f"{tr('category.' + cat.key)} {tr.number(cat.total_consumption, cat.decimals)} {cat.unit}"
        if cat.total_cost:
            text += f" ({tr.number(cat.total_cost, 2)} {cat.currency})"
        parts.append(text)
    return " · ".join(parts)


def _absolute_url(hass: HomeAssistant, path: str) -> str:
    try:
        return get_url(hass, prefer_external=True) + path
    except NoURLAvailableError:
        return path


async def async_notify(
    hass: HomeAssistant,
    entry: EnergyReportConfigEntry,
    title: str,
    message: str,
    url: str | None = None,
) -> None:
    """Send a message to each notify action configured in the options."""
    for service in entry.options.get(CONF_NOTIFY_SERVICES, []):
        if not hass.services.has_service("notify", service):
            _LOGGER.warning("Notify action notify.%s doesn't exist, skipping", service)
            continue
        data: dict[str, Any] = {"title": title, "message": message}
        if url and service == "persistent_notification":
            data["message"] = f"{message}\n\n[{translator(hass)('notify_open')}]({url})"
        elif url and service.startswith("mobile_app_"):
            # The companion app opens relative URLs against the HA instance:
            # `url` on iOS, `clickAction` on Android.
            data["data"] = {"url": url, "clickAction": url}
        elif url:
            data["message"] = f"{message}\n{_absolute_url(hass, url)}"
        try:
            await hass.services.async_call("notify", service, data, blocking=True)
        except HomeAssistantError as err:
            _LOGGER.error("Sending energy report notification via notify.%s failed: %s", service, err)


async def async_notify_generated(hass: HomeAssistant, entry: EnergyReportConfigEntry, generated: GeneratedReport) -> None:
    tr = Translator(generated.report.language)
    await async_notify(
        hass,
        entry,
        tr("notify_title", period=generated.period_label),
        _summary(generated.report) or tr("notify_ready"),
        generated.url,
    )
