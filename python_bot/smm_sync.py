"""Read-Only SMMVault service catalog fetcher and dynamic margin + VIP discount + Coins calculator.

IMPORTANT: Strictly READ-ONLY (action=services ONLY). Zero automated order execution exists.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx

import config


def calculate_selling_rate(
    provider_rate: float,
    margin_percent: float,
    currency_multiplier: float = 1.0,
    discount_percent: float = 0.0,
) -> float:
    base_inr = max(0.0, provider_rate) * max(0.01, currency_multiplier)
    gross = base_inr * (1.0 + max(0.0, margin_percent) / 100.0)
    disc = min(50.0, max(0.0, float(discount_percent)))
    return round(gross * (1.0 - disc / 100.0), 2)


def calculate_selling_rate_coins(
    provider_rate: float,
    margin_percent: float,
    currency_multiplier: float = 1.0,
    discount_percent: float = 0.0,
    coins_per_inr: float = config.DEFAULT_COINS_PER_INR,
) -> tuple[float, float]:
    rate_inr = calculate_selling_rate(provider_rate, margin_percent, currency_multiplier, discount_percent)
    rate_coins = round(rate_inr * max(0.01, float(coins_per_inr)), 2)
    return rate_inr, rate_coins


def calculate_order_pricing(
    provider_rate: float,
    margin_percent: float,
    quantity: int,
    currency_multiplier: float = 1.0,
    discount_percent: float = 0.0,
) -> tuple[float, float, float]:
    base_rate_inr = round(max(0.0, provider_rate) * max(0.01, currency_multiplier), 2)
    selling_rate_inr = calculate_selling_rate(provider_rate, margin_percent, currency_multiplier, discount_percent)
    provider_cost = round((base_rate_inr * quantity) / 1000.0, 2)
    charged_amount = round((selling_rate_inr * quantity) / 1000.0, 2)
    profit = round(charged_amount - provider_cost, 2)
    return provider_cost, charged_amount, profit


def calculate_order_pricing_coins(
    provider_rate: float,
    margin_percent: float,
    quantity: int,
    currency_multiplier: float = 1.0,
    discount_percent: float = 0.0,
    coins_per_inr: float = config.DEFAULT_COINS_PER_INR,
) -> tuple[float, float, float, float]:
    """Return (provider_cost_inr, charged_inr, charged_coins, net_profit_inr) at the live credit rate & margin."""
    provider_cost, charged_inr, profit = calculate_order_pricing(
        provider_rate, margin_percent, quantity, currency_multiplier, discount_percent
    )
    _, selling_rate_coins = calculate_selling_rate_coins(
        provider_rate, margin_percent, currency_multiplier, discount_percent, coins_per_inr
    )
    charged_coins = round((selling_rate_coins * quantity) / 1000.0, 2)
    return provider_cost, charged_inr, charged_coins, profit


async def fetch_smmvault_services() -> list[dict[str, Any]]:
    if config.SMMVAULT_API_KEY and config.SMMVAULT_API_KEY != "YOUR_SMMVAULT_READONLY_API_KEY":
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                config.SMMVAULT_API_URL,
                data={"key": config.SMMVAULT_API_KEY, "action": "services"},
            )
            response.raise_for_status()
            payload = response.json()
            if isinstance(payload, list):
                return payload
            if isinstance(payload, dict) and payload.get("error"):
                raise RuntimeError(f"SMMVault API Error: {payload['error']}")
            raise RuntimeError("Unexpected response format from SMMVault services endpoint.")

    backup_file = Path("services_backup.json")
    if backup_file.exists():
        data = json.loads(backup_file.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data

    raise RuntimeError("SMMVAULT_API_KEY is not configured in .env (and no services_backup.json found).")
