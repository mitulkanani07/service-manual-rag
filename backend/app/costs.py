"""Prices of the Gemini models, and the cost of one call."""

from datetime import date
from decimal import Decimal

from app.gemini import Usage

# US dollars per 1 million tokens on the paid tier: (first day, input, output).
# Checked on 26 December 2026. The newest row that has started counts.
PRICES: dict[str, list[tuple[date, Decimal, Decimal]]] = {
    "gemini-3.8-flash": [
        (date.min, Decimal("0.75"), Decimal("3.75")),
        (date(2027, 1, 1), Decimal("1.50"), Decimal("7.50")),
    ],
    "gemini-3.5-flash-lite": [(date.min, Decimal("0.30"), Decimal("2.50"))],
    "gemini-embedding-2": [(date.min, Decimal("0.20"), Decimal("0"))],
}


def cost_usd(usage: Usage, day: date | None = None) -> Decimal:
    """Price of one call. An unknown model gives an error, not a cost of zero."""
    day = day or date.today()
    if usage.model not in PRICES:
        raise ValueError(f"No price for model {usage.model}. Add it to app/costs.py")
    _, price_in, price_out = max(row for row in PRICES[usage.model] if row[0] <= day)
    return (usage.input_tokens * price_in + usage.output_tokens * price_out) / 1_000_000
