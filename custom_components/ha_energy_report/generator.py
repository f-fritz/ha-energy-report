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
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.util import dt as dt_util

from .const import (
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
from .energy_report_core.aggregate import build_report
from .energy_report_core.i18n import Translator
from .energy_report_core.models import ReportData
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
        return Translator(self.report.language).period_label(start, end, _is_full_month(start, end))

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


def _is_full_month(start: date, end: date) -> bool:
    return start.day == 1 and end == start.replace(day=monthrange(start.year, start.month)[1])


def report_id(start: date, end: date) -> str:
    """`2026-09` for a calendar month, else `2026-09-01_2026-09-15` (see REPORT_ID_RE)."""
    if _is_full_month(start, end):
        return f"{start:%Y-%m}"
    return f"{start.isoformat()}_{end.isoformat()}"


def output_dir(hass: HomeAssistant) -> Path:
    return Path(hass.config.path(OUTPUT_DIR))


def panel_url(rid: str) -> str:
    return f"/{PANEL_URL_PATH}?report={rid}"


async def async_generate_report(
    hass: HomeAssistant, entry: EnergyReportConfigEntry, period_start: date, period_end: date, trigger: str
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
        )
        rid = report_id(period_start, period_end)
        directory = output_dir(hass)
        html_path = directory / f"{FILE_PREFIX}{rid}.html"
        pdf_path = directory / f"{FILE_PREFIX}{rid}.pdf" if runtime.pdf_error is None else None
        if not await hass.async_add_executor_job(_render_and_write, report, html_path, pdf_path):
            pdf_path = None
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
    Other custom ranges are left alone.
    """
    if period_start.day != 1:
        return []
    new_id = report_id(period_start, period_end)
    prefix = f"{period_start:%Y-%m}-01_"
    obsolete = []
    for rid in existing:
        if rid == new_id or not rid.startswith(prefix) or not re.fullmatch(REPORT_ID_RE, rid):
            continue
        old_end = date.fromisoformat(rid.split("_")[1])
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
