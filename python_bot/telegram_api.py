"""Async Telegram Bot API 9.4 client with Colored Buttons, 3D Emoji Fallback, Multipart Photo/PDF/JSON Upload & Download."""

from __future__ import annotations

import json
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
        self.token = token
        self.base_url = f"https://api.telegram.org/bot{token}"
        self.file_base_url = f"https://api.telegram.org/file/bot{token}"
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(40.0, connect=10.0))
        self._bot_username_cache: str = ""

    async def close(self) -> None:
        await self.client.aclose()

    async def request(self, method: str, payload: dict[str, Any]) -> Any:
        clean_payload = {k: v for k, v in payload.items() if v is not None}
        response = await self.client.post(f"{self.base_url}/{method}", json=clean_payload)
        data = response.json()
        if data.get("ok"):
            return data.get("result", {})

        description = str(data.get("description", "Unknown Telegram API error"))
        if any(h in description.lower() for h in ("custom_emoji", "emoji", "document_invalid", "button_icon")):
            # Stage 1: If reply_markup has button icons, strip button icons FIRST while preserving <tg-emoji> in text!
            if "reply_markup" in clean_payload:
                stage1 = dict(clean_payload)
                stage1["reply_markup"] = _strip_custom_emojis_from_markup(stage1["reply_markup"])
                r1 = await self.client.post(f"{self.base_url}/{method}", json=stage1)
                d1 = r1.json()
                if d1.get("ok"):
                    return d1.get("result", {})
                description = str(d1.get("description", description))
            # Stage 2: Full strip fallback (strips both <tg-emoji> and button icons)
            fallback_payload = dict(clean_payload)
            if "text" in fallback_payload:
                fallback_payload["text"] = _strip_tg_emoji_tags(fallback_payload["text"])
            if "caption" in fallback_payload:
                fallback_payload["caption"] = _strip_tg_emoji_tags(fallback_payload["caption"])
            if "reply_markup" in fallback_payload:
                fallback_payload["reply_markup"] = _strip_custom_emojis_from_markup(fallback_payload["reply_markup"])
            retry = await self.client.post(f"{self.base_url}/{method}", json=fallback_payload)
            retry_data = retry.json()
            if retry_data.get("ok"):
                return retry_data.get("result", {})
            description = str(retry_data.get("description", description))

        if "message is not modified" in description.lower():
            return {}
        raise RuntimeError(f"Telegram API {method} failed: {description}")

    async def _request_multipart(
        self,
        method: str,
        form_data: dict[str, Any],
        file_field: str,
        filename: str,
        file_bytes: bytes,
        mime_type: str,
    ) -> Any:
        def _build_fields(strip_markup: bool, strip_text: bool) -> dict[str, str]:
            out: dict[str, str] = {}
            for k, v in form_data.items():
                if v is None:
                    continue
                if k == "reply_markup":
                    rm = _strip_custom_emojis_from_markup(v) if strip_markup else v
                    out[k] = json.dumps(rm)
                elif k == "caption" and strip_text:
                    out[k] = _strip_tg_emoji_tags(str(v)) or ""
                else:
                    out[k] = str(v)
            return out

        resp = await self.client.post(
            f"{self.base_url}/{method}",
            data=_build_fields(False, False),
            files={file_field: (filename, file_bytes, mime_type)},
        )
        data = resp.json()
        if data.get("ok"):
            return data.get("result", {})

        desc = str(data.get("description", "Multipart upload error"))
        if any(h in desc.lower() for h in ("custom_emoji", "emoji", "document_invalid", "button_icon")):
            if form_data.get("reply_markup") is not None:
                r1 = await self.client.post(
                    f"{self.base_url}/{method}",
                    data=_build_fields(True, False),
                    files={file_field: (filename, file_bytes, mime_type)},
                )
                d1 = r1.json()
                if d1.get("ok"):
                    return d1.get("result", {})
                desc = str(d1.get("description", desc))
            retry = await self.client.post(
                f"{self.base_url}/{method}",
                data=_build_fields(True, True),
                files={file_field: (filename, file_bytes, mime_type)},
            )
            rdata = retry.json()
            if rdata.get("ok"):
                return rdata.get("result", {})
            desc = str(rdata.get("description", desc))
        raise RuntimeError(f"Telegram API {method} failed: {desc}")

    async def get_me(self) -> dict[str, Any]:
        res = await self.request("getMe", {})
        if isinstance(res, dict) and res.get("username"):
            self._bot_username_cache = str(res["username"])
        return res if isinstance(res, dict) else {}

    async def get_bot_username(self) -> str:
        if not self._bot_username_cache:
            await self.get_me()
        return self._bot_username_cache

    async def get_updates(self, offset: int = 0, timeout: int = 25) -> list[dict[str, Any]]:
        result = await self.request(
            "getUpdates",
            {
                "offset": offset,
                "timeout": timeout,
                "allowed_updates": ["message", "callback_query", "chat_join_request", "chat_member"],
            },
        )
        return result if isinstance(result, list) else []

    async def get_chat(self, chat_id: int | str) -> dict[str, Any]:
        res = await self.request("getChat", {"chat_id": chat_id})
        return res if isinstance(res, dict) else {}

    async def get_chat_member(self, chat_id: int | str, user_id: int) -> dict[str, Any]:
        res = await self.request("getChatMember", {"chat_id": chat_id, "user_id": user_id})
        return res if isinstance(res, dict) else {}

    async def export_chat_invite_link(self, chat_id: int | str) -> str:
        res = await self.request("exportChatInviteLink", {"chat_id": chat_id})
        return str(res) if res else ""

    async def get_user_profile_photo_id(self, user_id: int) -> str | None:
        try:
            res = await self.request("getUserProfilePhotos", {"user_id": user_id, "limit": 1})
            photos = res.get("photos", []) if isinstance(res, dict) else []
            if photos and photos[0]:
                return str(photos[0][-1]["file_id"])
        except Exception:
            pass
        return None

    async def download_file_bytes(self, file_id: str) -> bytes:
        info = await self.request("getFile", {"file_id": file_id})
        file_path = info.get("file_path") if isinstance(info, dict) else None
        if not file_path:
            raise RuntimeError("Could not resolve Telegram file_path.")
        resp = await self.client.get(f"{self.file_base_url}/{file_path}")
        resp.raise_for_status()
        return resp.content

    async def send_message(
        self,
        chat_id: int | str,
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
        chat_id: int | str,
        message_id: int,
        text: str,
        reply_markup: dict[str, Any] | None = None,
        parse_mode: str = "HTML",
        disable_web_page_preview: bool = True,
    ) -> dict[str, Any]:
        try:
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
        except RuntimeError as exc:
            if "there is no text in the message to edit" in str(exc).lower() or "message to edit not found" in str(exc).lower():
                await self.delete_message(chat_id, message_id)
                return await self.send_message(
                    chat_id,
                    text,
                    reply_markup=reply_markup,
                    parse_mode=parse_mode,
                    disable_web_page_preview=disable_web_page_preview,
                )
            raise

    async def send_photo(
        self,
        chat_id: int | str,
        photo: str,
        caption: str,
        reply_markup: dict[str, Any] | None = None,
        parse_mode: str = "HTML",
    ) -> dict[str, Any]:
        return await self.request(
            "sendPhoto",
            {"chat_id": chat_id, "photo": photo, "caption": caption, "parse_mode": parse_mode, "reply_markup": reply_markup},
        )

    async def send_photo_bytes(
        self,
        chat_id: int | str,
        photo_bytes: bytes,
        filename: str,
        caption: str,
        reply_markup: dict[str, Any] | None = None,
        parse_mode: str = "HTML",
    ) -> dict[str, Any]:
        return await self._request_multipart(
            "sendPhoto",
            {"chat_id": chat_id, "caption": caption, "parse_mode": parse_mode, "reply_markup": reply_markup},
            "photo",
            filename,
            photo_bytes,
            "image/png",
        )

    async def send_document_bytes(
        self,
        chat_id: int | str,
        doc_bytes: bytes,
        filename: str,
        caption: str = "",
        reply_markup: dict[str, Any] | None = None,
        parse_mode: str = "HTML",
        mime_type: str = "application/octet-stream",
    ) -> dict[str, Any]:
        return await self._request_multipart(
            "sendDocument",
            {"chat_id": chat_id, "caption": caption or None, "parse_mode": parse_mode if caption else None, "reply_markup": reply_markup},
            "document",
            filename,
            doc_bytes,
            mime_type,
        )

    async def send_sticker(self, chat_id: int | str, sticker: str) -> dict[str, Any]:
        return await self.request("sendSticker", {"chat_id": chat_id, "sticker": sticker})

    async def delete_message(self, chat_id: int | str, message_id: int) -> None:
        try:
            await self.request("deleteMessage", {"chat_id": chat_id, "message_id": message_id})
        except Exception:
            pass

    async def answer_callback(self, callback_query_id: str, text: str | None = None, show_alert: bool = False) -> None:
        try:
            await self.request(
                "answerCallbackQuery",
                {"callback_query_id": callback_query_id, "text": text, "show_alert": show_alert},
            )
        except Exception:
            pass
