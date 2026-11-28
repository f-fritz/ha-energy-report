"""Number formatting shared by the template filters and the SVG charts."""

from __future__ import annotations

CURRENCY_SYMBOLS = {"EUR": "€", "USD": "$", "GBP": "£", "CHF": "CHF ", "JPY": "¥"}


def currency_symbol(currency: str) -> str:
    return CURRENCY_SYMBOLS.get(currency, currency + " ")


def fmt_number(value: float, decimals: int = 1) -> str:
    return f"{value:,.{decimals}f}"


def fmt_money(value: float, currency: str, decimals: int = 2) -> str:
    return f"{currency_symbol(currency)}{value:,.{decimals}f}"
