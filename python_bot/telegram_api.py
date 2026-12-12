"""Async Telegram Bot API 9.4 client with native support for Colored Buttons, 3D Custom Emoji Icons & Graceful Fallback."""

from __future__ import annotations

import logging
import re
from typing import Any

import httpx

logger = logging.getLogger(__name__)

TG_EMOJI_RE = re.compile(r'<tg-emoji emoji-id="[^"]+">(.*?)</tg-emoji>')


def _strip_custom_emojis_from_markup(reply_markup: dict[str, Any] | None) -> dict[str, Any] | None:
    if not reply_markup or "inline_keyboard" not in reply_markup:
        return reply_markup
    cleaned_rows: list[list[dict[str, Any]]] = []
    for row in reply_markup["inline_keyboard"]:
        cleaned_row: list[dict[str, Any]] = []
        for button in row:
            copy_btn = dict(button)
            copy_btn.pop("icon_custom_emoji_id", None)
            cleaned_row.append(copy_btn)
        cleaned_rows.append(cleaned_row)
    return {"inline_keyboard": cleaned_rows}


def _strip_tg_emoji_tags(text: str | None) -> str | None:
    if not text:
        return text
    return TG_EMOJI_RE.sub(r"\1", text)


class TelegramAPI:
    def __init__(self, token: str) -> None:
        self.base_url = f"https://api.telegram.org/bot{token}"
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(35.0, connect=10.0))

    async def close(self) -> None:
        await self.client.aclose()

    async def request(self, method: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Send a raw JSON request to Telegram Bot API 9.4 with automatic custom-emoji fallback."""
        clean_payload = {k: v for k, v in payload.items() if v is not None}
        response = await self.client.post(f"{self.base_url}/{method}", json=clean_payload)
        data = response.json()

        if data.get("ok"):
            return data.get("result", {})

        description = str(data.get("description", "Unknown Telegram API error"))

        # Graceful fallback if bot owner doesn't yet have Premium or an emoji ID is invalid
        if any(
            hint in description.lower()
            for hint in ("custom_emoji", "emoji", "document_invalid", "button_icon")
        ):
            logger.warning("Custom emoji rejected by Telegram (%s); retrying with fallback emojis.", description)
            fallback_payload = dict(clean_payload)
            if "text" in fallback_payload:
                fallback_payload["text"] = _strip_tg_emoji_tags(fallback_payload["text"])
            if "caption" in fallback_payload:
                fallback_payload["caption"] = _strip_tg_emoji_tags(fallback_payload["caption"])
            if "reply_markup" in fallback_payload:
                fallback_payload["reply_markup"] = _strip_custom_emojis_from_markup(
                    fallback_payload["reply_markup"]
                )
            retry = await self.client.post(f"{self.base_url}/{method}", json=fallback_payload)
            retry_data = retry.json()
            if retry_data.get("ok"):
                return retry_data.get("result", {})
            description = str(retry_data.get("description", description))

        if "message is not modified" in description.lower():
            return {}

        raise RuntimeError(f"Telegram API {method} failed: {description}")

    async def get_updates(self, offset: int = 0, timeout: int = 25) -> list[dict[str, Any]]:
        result = await self.request(
            "getUpdates",
            {"offset": offset, "timeout": timeout, "allowed_updates": ["message", "callback_query"]},
        )
        return result if isinstance(result, list) else []

    async def send_message(
        self,
        chat_id: int,
        text: str,
        reply_markup: dict[str, Any] | None = None,
        parse_mode: str = "HTML",
        disable_web_page_preview: bool = True,
    ) -> dict[str, Any]:
        return await self.request(
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": text,
                "parse_mode": parse_mode,
                "reply_markup": reply_markup,
                "disable_web_page_preview": disable_web_page_preview,
            },
        )

    async def edit_message_text(
        self,
        chat_id: int,
        message_id: int,
        text: str,
        reply_markup: dict[str, Any] | None = None,
        parse_mode: str = "HTML",
        disable_web_page_preview: bool = True,
    ) -> dict[str, Any]:
        return await self.request(
            "editMessageText",
            {
                "chat_id": chat_id,
                "message_id": message_id,
                "text": text,
                "parse_mode": parse_mode,
                "reply_markup": reply_markup,
                "disable_web_page_preview": disable_web_page_preview,
            },
        )

    async def send_photo(
        self,
        chat_id: int,
        photo: str,
        caption: str,
        reply_markup: dict[str, Any] | None = None,
        parse_mode: str = "HTML",
    ) -> dict[str, Any]:
        return await self.request(
            "sendPhoto",
            {
                "chat_id": chat_id,
                "photo": photo,
                "caption": caption,
                "parse_mode": parse_mode,
                "reply_markup": reply_markup,
            },
        )

    async def edit_message_caption(
        self,
        chat_id: int,
        message_id: int,
        caption: str,
        reply_markup: dict[str, Any] | None = None,
        parse_mode: str = "HTML",
    ) -> dict[str, Any]:
        return await self.request(
            "editMessageCaption",
            {
                "chat_id": chat_id,
                "message_id": message_id,
                "caption": caption,
                "parse_mode": parse_mode,
                "reply_markup": reply_markup,
            },
        )

    async def delete_message(self, chat_id: int, message_id: int) -> None:
        try:
            await self.request("deleteMessage", {"chat_id": chat_id, "message_id": message_id})
        except Exception:
            pass

    async def answer_callback(
        self,
        callback_query_id: str,
        text: str | None = None,
        show_alert: bool = False,
    ) -> None:
        try:
            await self.request(
                "answerCallbackQuery",
                {
                    "callback_query_id": callback_query_id,
                    "text": text,
                    "show_alert": show_alert,
                },
            )
        except Exception:
            pass
