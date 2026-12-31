"""Report language: texts plus number, money and date formats (English, German).

Self-contained on purpose: strftime's month names depend on the process
locale, which on Home Assistant OS is "C" (English) whatever HA's language is.
"""

from __future__ import annotations

from datetime import date, datetime

from .fmt import currency_symbol
from .models import is_full_month, is_full_year

SUPPORTED = ("en", "de")

STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "default_title": "Energy Report",
        "generated": "Generated {datetime}",
        "footer": "Home Energy Report · generated from Home Assistant energy dashboard data",
        "detail_footer": "Home Energy Report · {name} · page {page} of {pages}",
        "category.grid": "Grid",
        "category.solar": "Solar",
        "category.water": "Water",
        "category.gas": "Gas",
        "detail.grid": "Electricity",
        "detail.gas": "Gas",
        "detail.water": "Water",
        "self_consumed": "{pct}% self-consumed",
        "weekly_average": "avg {value} {unit}/wk",
        "monthly_average": "avg {value} {unit}/mo",
        "self_sufficiency": "Self-sufficiency",
        "exported_to_grid": "{value} kWh exported to grid",
        "solar_split": "{direct} kWh direct + {battery} kWh to battery, {exported} kWh exported",
        "grid_import": "Grid import",
        "usage": "Usage",
        "cost": "Cost",
        "solar": "Solar",
        "average_price": "avg {price}/{unit}",
        "per_day": "Per day",
        "cost_per_day": "{cost} per day",
        "highest_day": "Highest day",
        "per_month": "Per month",
        "cost_per_month": "{cost} per month",
        "highest_month": "Highest month",
        "plus_solar": "+ {value} {unit} solar",
        "chart_title": "Usage and cost per day",
        "chart_title_solar": "Grid import, solar and cost per day",
        "chart_aria": "Usage and cost per day",
        "chart_title_month": "Usage and cost per month",
        "chart_title_solar_month": "Grid import, solar and cost per month",
        "chart_aria_month": "Usage and cost per month",
        "no_data": "no data",
        "tooltip_solar": "solar",
        "devices_title": "Top {count} devices",
        "devices_title_all": "Devices",
        "devices_share": "Share of household consumption ({total})",
        "devices_aria": "Electricity consumption per device",
        "other_device": "1 more device: {value}",
        "other_devices": "{count} more devices: {value}",
        "untracked": "Not measured by any device: {value}",
        "device_rest": "{name} (other)",
        "gas_kwh_approx": "≈ {value} kWh at {factor} kWh/m³",
        "kwh_approx": "≈ {value} kWh",
        "price_per_kwh_approx": "≈ {price}/kWh",
        "per_living_area": "Per m² living area",
        "per_m2": "{value} {unit}/m²",
        # Notifications
        "notify_title": "Energy report: {period}",
        "notify_ready": "The report is ready.",
        "notify_open": "Open report",
        "notify_failed_title": "Energy report failed",
        "notify_failed": "The report for {period} couldn't be generated. See the Home Assistant log for details.",
        "notify_failed_error": "The report for {period} couldn't be generated: {error}",
        "notify_generated_title": "Energy report generated",
        "notify_generated": "The report for {period} is ready.",
        "sidebar_title": "Energy Reports",
        "notify_regenerated_title": "Energy reports regenerated",
        "notify_regenerated": "All {count} reports were generated again.",
        "notify_regenerated_failed": "{count} reports were generated again, {failed} failed: {ids}. See the Home Assistant log for details.",
        "notify_regenerated_none": "There are no reports to generate again.",
    },
    "de": {
        "default_title": "Energiebericht",
        "generated": "Erstellt am {datetime}",
        "footer": "Energiebericht · erstellt aus den Daten des Home-Assistant-Energie-Dashboards",
        "detail_footer": "Energiebericht · {name} · Seite {page} von {pages}",
        "category.grid": "Netz",
        "category.solar": "Solar",
        "category.water": "Wasser",
        "category.gas": "Gas",
        "detail.grid": "Strom",
        "detail.gas": "Gas",
        "detail.water": "Wasser",
        "self_consumed": "{pct} % Eigenverbrauch",
        "weekly_average": "Ø {value} {unit}/Wo.",
        "monthly_average": "Ø {value} {unit}/Mon.",
        "self_sufficiency": "Autarkie",
        "exported_to_grid": "{value} kWh ins Netz eingespeist",
        "solar_split": "{direct} kWh direkt + {battery} kWh in die Batterie, {exported} kWh eingespeist",
        "grid_import": "Netzbezug",
        "usage": "Verbrauch",
        "cost": "Kosten",
        "solar": "Solar",
        "average_price": "Ø {price}/{unit}",
        "per_day": "Pro Tag",
        "cost_per_day": "{cost} pro Tag",
        "highest_day": "Höchster Tag",
        "per_month": "Pro Monat",
        "cost_per_month": "{cost} pro Monat",
        "highest_month": "Höchster Monat",
        "plus_solar": "+ {value} {unit} Solar",
        "chart_title": "Verbrauch und Kosten pro Tag",
        "chart_title_solar": "Netzbezug, Solar und Kosten pro Tag",
        "chart_aria": "Verbrauch und Kosten pro Tag",
        "chart_title_month": "Verbrauch und Kosten pro Monat",
        "chart_title_solar_month": "Netzbezug, Solar und Kosten pro Monat",
        "chart_aria_month": "Verbrauch und Kosten pro Monat",
        "no_data": "keine Daten",
        "tooltip_solar": "Solar",
        "devices_title": "Top {count} Geräte",
        "devices_title_all": "Geräte",
        "devices_share": "Anteil am Hausverbrauch ({total})",
        "devices_aria": "Stromverbrauch pro Gerät",
        "other_device": "1 weiteres Gerät: {value}",
        "other_devices": "{count} weitere Geräte: {value}",
        "untracked": "Von keinem Gerät erfasst: {value}",
        "device_rest": "{name} (Rest)",
        "gas_kwh_approx": "≈ {value} kWh bei {factor} kWh/m³",
        "kwh_approx": "≈ {value} kWh",
        "price_per_kwh_approx": "≈ {price}/kWh",
        "per_living_area": "Pro m² Wohnfläche",
        "per_m2": "{value} {unit}/m²",
        "notify_title": "Energiebericht: {period}",
        "notify_ready": "Der Bericht ist fertig.",
        "notify_open": "Bericht öffnen",
        "notify_failed_title": "Energiebericht fehlgeschlagen",
        "notify_failed": "Der Bericht für {period} konnte nicht erstellt werden. Details stehen im Home-Assistant-Protokoll.",
        "notify_failed_error": "Der Bericht für {period} konnte nicht erstellt werden: {error}",
        "notify_generated_title": "Energiebericht erstellt",
        "notify_generated": "Der Bericht für {period} ist fertig.",
        "sidebar_title": "Energieberichte",
        "notify_regenerated_title": "Energieberichte neu erstellt",
        "notify_regenerated": "Alle {count} Berichte wurden neu erstellt.",
        "notify_regenerated_failed": "{count} Berichte wurden neu erstellt, {failed} fehlgeschlagen: {ids}. Details stehen im Home-Assistant-Protokoll.",
        "notify_regenerated_none": "Es gibt keine Berichte zum Neuerstellen.",
    },
}

MONTHS = {
    "en": ["January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December"],
    "de": ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
           "September", "Oktober", "November", "Dezember"],
}
MONTHS_SHORT = {
    "en": ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    "de": ["Jan.", "Feb.", "März", "Apr.", "Mai", "Juni", "Juli", "Aug.", "Sept.", "Okt.", "Nov.", "Dez."],
}
WEEKDAYS_SHORT = {
    "en": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    "de": ["Mo.", "Di.", "Mi.", "Do.", "Fr.", "Sa.", "So."],
}


def normalize_language(language: str | None) -> str:
    """"de", "de-DE", "de_AT" -> "de"; anything unsupported -> "en"."""
    base = (language or "en").replace("_", "-").split("-")[0].lower()
    return base if base in SUPPORTED else "en"


class Translator:
    def __init__(self, language: str | None = "en") -> None:
        self.language = normalize_language(language)
        self._strings = STRINGS[self.language]

    def __call__(self, key: str, **values: object) -> str:
        text = self._strings.get(key) or STRINGS["en"][key]
        return text.format(**values) if values else text

    # ---------- numbers ----------

    def number(self, value: float, decimals: int = 1) -> str:
        text = f"{value:,.{decimals}f}"
        if self.language == "de":  # 1,234.5 -> 1.234,5
            text = text.replace(",", "\0").replace(".", ",").replace("\0", ".")
        return text

    def money(self, value: float, currency: str, decimals: int = 2) -> str:
        amount = self.number(value, decimals)
        if self.language == "de":
            return f"{amount} {currency_symbol(currency).strip()}"
        return f"{currency_symbol(currency)}{amount}"

    def currency_symbol(self, currency: str) -> str:
        return currency_symbol(currency).strip()

    # ---------- dates ----------

    def month(self, d: date) -> str:
        return MONTHS[self.language][d.month - 1]

    def month_year(self, d: date) -> str:
        """"September 2026" / "September 2026"."""
        return f"{self.month(d)} {d.year}"

    def month_short(self, d: date) -> str:
        """"Sep" / "Sept."."""
        return MONTHS_SHORT[self.language][d.month - 1]

    def short_date(self, d: date) -> str:
        """"Jan 17" / "17. Jan."."""
        short = self.month_short(d)
        return f"{d.day}. {short}" if self.language == "de" else f"{short} {d.day}"

    def weekday_date(self, d: date) -> str:
        """"Sat, Jan 17" / "Sa., 17. Jan."."""
        return f"{WEEKDAYS_SHORT[self.language][d.weekday()]}, {self.short_date(d)}"

    def date_range(self, start: date, end: date) -> str:
        """"January 1 – January 31, 2026" / "1. Januar – 31. Januar 2026"."""
        if self.language == "de":
            first = f"{start.day}. {self.month(start)}" + ("" if start.year == end.year else f" {start.year}")
            return f"{first} – {end.day}. {self.month(end)} {end.year}"
        first = f"{self.month(start)} {start.day}" + ("" if start.year == end.year else f", {start.year}")
        return f"{first} – {self.month(end)} {end.day}, {end.year}"

    def date_time(self, dt: datetime) -> str:
        """"2026-11-28 21:56" / "28.11.2026, 21:56"."""
        if self.language == "de":
            return f"{dt:%d.%m.%Y}, {dt:%H:%M}"
        return f"{dt:%Y-%m-%d %H:%M}"

    def period_label(self, start: date, end: date) -> str:
        """Notification label: the calendar year or month, else ISO dates."""
        if is_full_year(start, end):
            return str(start.year)
        return self.month_year(start) if is_full_month(start, end) else f"{start.isoformat()} – {end.isoformat()}"
