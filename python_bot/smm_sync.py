"""Read-Only SMMVault service catalog fetcher and dynamic margin calculator.

IMPORTANT: This module strictly fetches the services list (action=services).
It intentionally contains ZERO order placement / execution calls so all orders
are fulfilled manually by the admin after receiving customer UPI payments.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx

import config


def calculate_selling_rate(provider_rate: float, margin_percent: float, currency_multiplier: float = 1.0) -> float:
    """Apply currency multiplier and admin profit margin % to SMMVault base rate (per 1,000)."""
    base_inr = max(0.0, provider_rate) * max(0.01, currency_multiplier)
    return round(base_inr * (1.0 + max(0.0, margin_percent) / 100.0), 2)


def calculate_order_pricing(
    provider_rate: float,
    margin_percent: float,
    quantity: int,
    currency_multiplier: float = 1.0,
) -> tuple[float, float, float]:
    """Return (provider_cost_inr, customer_charged_inr, admin_profit_inr)."""
    base_rate_inr = round(max(0.0, provider_rate) * max(0.01, currency_multiplier), 2)
    selling_rate_inr = calculate_selling_rate(provider_rate, margin_percent, currency_multiplier)
    provider_cost = round((base_rate_inr * quantity) / 1000.0, 2)
    charged_amount = round((selling_rate_inr * quantity) / 1000.0, 2)
    profit = round(charged_amount - provider_cost, 2)
    return provider_cost, charged_amount, profit


async def fetch_smmvault_services() -> list[dict[str, Any]]:
    """
    Fetch services READ-ONLY from smmvault.in.
    1. Uses POST https://smmvault.in/api/v2 (action=services) when SMMVAULT_API_KEY is configured.
    2. Falls back to local services_backup.json if present.
    """
    if config.SMMVAULT_API_KEY and config.SMMVAULT_API_KEY != "YOUR_SMMVAULT_READONLY_API_KEY":
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                config.SMMVAULT_API_URL,
                data={
                    "key": config.SMMVAULT_API_KEY,
                    "action": "services",
                },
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

    raise RuntimeError(
        "SMMVAULT_API_KEY is not configured in .env (and no services_backup.json found). "
        "Add your read-only SMMVault API key in .env to sync live services."
    )
