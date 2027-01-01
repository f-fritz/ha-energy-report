"""Constants for the Energy Report integration."""

from __future__ import annotations

DOMAIN = "ha_energy_report"

# Config entry options
CONF_TITLE = "title"
CONF_SCHEDULE_TIME = "schedule_time"
CONF_NOTIFY_SERVICES = "notify_services"
CONF_ADMIN_ONLY = "admin_only"
CONF_GAS_KWH_PER_M3 = "gas_kwh_per_m3"
CONF_LIVING_AREA_ENTITY = "living_area_entity"

DEFAULT_TITLE = "Energy Report"
# Long-term statistics for the month's last hour are compiled a few minutes
# past midnight, so any time after ~00:15 sees complete data.
DEFAULT_SCHEDULE_TIME = "07:00:00"

# Reports are written to <config>/energy_reports/energy_report_<id>.{html,pdf}
# and only reachable through the authenticated API below, which the sidebar
# panel uses. Report IDs: "2026-09" (calendar month) or "2026-09-01_2026-09-15".
OUTPUT_DIR = "energy_reports"
FILE_PREFIX = "energy_report_"
REPORT_ID_RE = r"\d{4}(?:-\d{2}(?:-\d{2}_\d{4}-\d{2}-\d{2})?)?"

API_URL = "/api/ha_energy_report/reports"
API_MONTHS_URL = "/api/ha_energy_report/months"
PANEL_URL_PATH = "ha-energy-report"
PANEL_ELEMENT = "ha-energy-report-panel"
PANEL_JS_URL = "/ha_energy_report_static/panel.js"

SERVICE_GENERATE = "generate"
SERVICE_REGENERATE_ALL = "regenerate_all"
SERVICE_DELETE = "delete"
ATTR_REPORT_ID = "report_id"
ATTR_ALL = "all"
ATTR_START_DATE = "start_date"
ATTR_END_DATE = "end_date"
ATTR_NOTIFY = "notify"

EVENT_REPORT_GENERATED = f"{DOMAIN}_generated"
