"""Authenticated HTTP API the sidebar panel reads reports through.

Requests need a valid Home Assistant access token (the panel sends it via
`hass.fetchWithAuth`). There's no public URL for report files.
"""

from __future__ import annotations

import re
from calendar import monthrange
from datetime import datetime
from pathlib import Path
from typing import Any

from aiohttp import web

from homeassistant.components.http import KEY_HASS, KEY_HASS_USER, HomeAssistantView
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import Unauthorized
from homeassistant.util import dt as dt_util

from .const import API_URL, CONF_ADMIN_ONLY, DOMAIN, FILE_PREFIX, REPORT_ID_RE
from .generator import output_dir

FILE_RE = re.compile(rf"{FILE_PREFIX}(?P<id>{REPORT_ID_RE})\.(?P<ext>html|pdf)")
CONTENT_TYPES = {"html": "text/html; charset=utf-8", "pdf": "application/pdf"}

DATA_VIEWS_REGISTERED = f"{DOMAIN}_views_registered"


def async_register_views(hass: HomeAssistant) -> None:
    # Views can't be unregistered; they answer 404 while no entry is loaded.
    if hass.data.get(DATA_VIEWS_REGISTERED):
        return
    hass.http.register_view(ReportListView())
    hass.http.register_view(ReportFileView())
    hass.data[DATA_VIEWS_REGISTERED] = True


def _check_access(hass: HomeAssistant, request: web.Request) -> None:
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise web.HTTPNotFound
    if entries[0].options.get(CONF_ADMIN_ONLY) and not request[KEY_HASS_USER].is_admin:
        raise Unauthorized


def _period(rid: str) -> tuple[str, str]:
    if "_" in rid:
        start, end = rid.split("_")
        return start, end
    start = datetime.strptime(rid, "%Y-%m").date()
    return start.isoformat(), start.replace(day=monthrange(start.year, start.month)[1]).isoformat()


def _list_reports(directory: Path) -> list[dict[str, Any]]:
    reports: dict[str, dict[str, Any]] = {}
    if not directory.is_dir():
        return []
    for path in directory.iterdir():
        if not (match := FILE_RE.fullmatch(path.name)):
            continue
        rid = match["id"]
        start, end = _period(rid)
        report = reports.setdefault(
            rid, {"id": rid, "period_start": start, "period_end": end, "html": False, "pdf": False}
        )
        report[match["ext"]] = True
        if match["ext"] == "html":
            mtime = datetime.fromtimestamp(path.stat().st_mtime, dt_util.get_default_time_zone())
            report["generated_at"] = mtime.isoformat()
    return sorted(
        (r for r in reports.values() if r["html"]),
        key=lambda r: (r["period_start"], r["period_end"]),
        reverse=True,
    )


class ReportListView(HomeAssistantView):
    url = API_URL
    name = "api:ha_energy_report:reports"

    async def get(self, request: web.Request) -> web.Response:
        hass = request.app[KEY_HASS]
        _check_access(hass, request)
        response = self.json(await hass.async_add_executor_job(_list_reports, output_dir(hass)))
        response.headers["Cache-Control"] = "no-store"
        return response


class ReportFileView(HomeAssistantView):
    url = API_URL + "/{filename}"
    name = "api:ha_energy_report:report_file"

    async def get(self, request: web.Request, filename: str) -> web.StreamResponse:
        hass = request.app[KEY_HASS]
        _check_access(hass, request)
        # Strict whitelist of names this integration writes; no path segments.
        if not (match := FILE_RE.fullmatch(f"{FILE_PREFIX}{filename}")):
            raise web.HTTPNotFound
        path = output_dir(hass) / f"{FILE_PREFIX}{filename}"
        if not await hass.async_add_executor_job(path.is_file):
            raise web.HTTPNotFound
        return web.FileResponse(
            path,
            headers={
                "Content-Type": CONTENT_TYPES[match["ext"]],
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )
