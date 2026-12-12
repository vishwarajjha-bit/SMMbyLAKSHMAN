"""FamGateway Zero-Fee Automated UPI Payment integration using official PyPI SDK (famgateway)."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable, Awaitable

from famgateway import FamGateway, FamGatewayError

import config

logger = logging.getLogger(__name__)


class FamPaymentClient:
    def __init__(self, api_key: str = config.FAMGATEWAY_API_KEY) -> None:
        self.api_key = api_key
        self._client = FamGateway(api_key=api_key) if api_key else None

    def _require_client(self) -> FamGateway:
        if not self._client or self.api_key == "fam_YOUR_FAMGATEWAY_API_KEY":
            raise RuntimeError("FAMGATEWAY_API_KEY is not configured in .env.")
        return self._client

    async def create_upi_order(self, amount: float, customer_name: str) -> dict[str, Any]:
        """Create a dynamic UPI QR & checkout session via FamGateway (runs off-loop)."""
        client = self._require_client()

        def _create() -> dict[str, Any]:
            order = client.create_order(amount=round(amount, 2), customer_name=customer_name)
            return {
                "order_id": order.order_id,
                "qr_url": order.qr_url,
                "checkout_url": order.checkout_url,
                "upi_intent": order.upi_intent,
                "amount": round(amount, 2),
            }

        try:
            return await asyncio.to_thread(_create)
        except FamGatewayError as exc:
            raise RuntimeError(f"FamGateway Error: {exc}") from exc

    async def poll_until_settled(
        self,
        order_id: str,
        on_paid: Callable[[str, str, float], Awaitable[None]],
        on_expired: Callable[[], Awaitable[None]],
        timeout_seconds: int = 600,
        interval_seconds: int = 3,
    ) -> None:
        """
        Poll public-safe FamGateway checkout-status every 3 seconds without blocking the bot.
        Automatically triggers on_paid(utr, sender_name, amount) or on_expired().
        """
        client = self._require_client()
        elapsed = 0

        while elapsed < timeout_seconds:
            await asyncio.sleep(interval_seconds)
            elapsed += interval_seconds
            try:
                status = await asyncio.to_thread(client.get_status, order_id)
                if getattr(status, "is_paid", False):
                    utr = str(getattr(status, "utr", "") or "")
                    sender = str(getattr(status, "sender_name", "") or "UPI User")
                    paid_amount = float(getattr(status, "amount", 0) or 0)
                    await on_paid(utr, sender, paid_amount)
                    return
                if getattr(status, "is_expired", False):
                    await on_expired()
                    return
            except Exception as exc:
                logger.debug("Polling order %s transient error: %s", order_id, exc)

        await on_expired()
