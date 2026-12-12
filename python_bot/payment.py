"""FamGateway Zero-Fee Automated UPI Payment client with local QR rendering & live progress polling."""

from __future__ import annotations

import asyncio
import io
import logging
from typing import Any, Awaitable, Callable

import qrcode
from famgateway import FamGateway, FamGatewayError

import config

logger = logging.getLogger(__name__)


def render_upi_qr_png(upi_intent: str) -> bytes:
    """Render a crisp high-contrast PNG QR directly from FamGateway's upi_intent string."""
    qr = qrcode.QRCode(box_size=10, border=4)
    qr.add_data(upi_intent)
    qr.make(fit=True)
    bio = io.BytesIO()
    qr.make_image(fill_color="black", back_color="white").save(bio, format="PNG")
    return bio.getvalue()


class FamPaymentClient:
    def __init__(self, api_key: str = config.FAMGATEWAY_API_KEY) -> None:
        self.api_key = api_key
        self._client = FamGateway(api_key=api_key) if api_key else None

    def _require_client(self) -> FamGateway:
        if not self._client or self.api_key == "fam_YOUR_FAMGATEWAY_API_KEY":
            raise RuntimeError("FAMGATEWAY_API_KEY is not configured in .env.")
        return self._client

    async def create_upi_order(self, amount: float, customer_name: str) -> dict[str, Any]:
        client = self._require_client()

        def _create() -> dict[str, Any]:
            order = client.create_order(amount=round(amount, 2), customer_name=customer_name)
            qr_bytes = render_upi_qr_png(order.upi_intent)
            return {
                "order_id": order.order_id,
                "qr_url": order.qr_url,
                "qr_bytes": qr_bytes,
                "checkout_url": order.checkout_url,
                "upi_intent": order.upi_intent,
                "amount": round(amount, 2),
            }

        last_exc: Exception | None = None
        for attempt in range(2):
            try:
                return await asyncio.to_thread(_create)
            except (FamGatewayError, Exception) as exc:
                last_exc = exc
                if attempt == 0:
                    await asyncio.sleep(1.5)
        raise RuntimeError(f"FamGateway Error: {last_exc}")

    async def poll_with_progress(
        self,
        order_id: str,
        is_still_pending: Callable[[], bool],
        on_progress: Callable[[int, int, str, str], Awaitable[None]],
        on_paid: Callable[[str, str, float], Awaitable[None]],
        on_expired: Callable[[], Awaitable[None]],
        timeout_seconds: int = 600,
        interval_seconds: int = 3,
    ) -> None:
        """Poll FamGateway every 3s while driving a live animated scanning progress bar."""
        client = self._require_client()
        stages = [
            "Scanning UPI Gateway...",
            "Checking Bank Settlement...",
            "Verifying Transaction UTR...",
            "Listening for Instant Confirmation...",
        ]
        elapsed = 0
        tick = 0

        while elapsed < timeout_seconds:
            await asyncio.sleep(interval_seconds)
            elapsed += interval_seconds
            tick += 1

            if not is_still_pending():
                return

            if tick % 2 == 0:
                pos = (tick // 2) % 10 + 1
                anim_bar = "▰" * pos + "▱" * (10 - pos)
                stage_txt = stages[(tick // 2) % len(stages)]
                rem_s = max(0, timeout_seconds - elapsed)
                try:
                    await on_progress(rem_s, pos, anim_bar, stage_txt)
                except Exception:
                    pass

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
