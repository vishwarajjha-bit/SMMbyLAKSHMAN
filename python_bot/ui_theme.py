"""Premium Quoted HTML formatting & Telegram Bot API 9.4 Colored Buttons with 3D Custom Emojis."""

from html import escape
from typing import Any


def tg_emoji(emojis: dict[str, tuple[str, str]], key: str) -> str:
    """Render a Telegram Premium <tg-emoji> tag with safe fallback."""
    emoji_id, fallback = emojis.get(key, ("", "✨"))
    if emoji_id and emoji_id.isdigit():
        return f'<tg-emoji emoji-id="{emoji_id}">{fallback}</tg-emoji>'
    return fallback


def quote(body: str, expandable: bool = False) -> str:
    """Wrap any reply content in Telegram's native Premium Blockquote style."""
    tag = "<blockquote expandable>" if expandable else "<blockquote>"
    return f"{tag}{body}</blockquote>"


def premium_card(
    emojis: dict[str, tuple[str, str]],
    icon_key: str,
    title: str,
    lines: list[str],
    footer: str | None = None,
    expandable: bool = False,
) -> str:
    """Build a consistent premium quoted card for every bot message."""
    header = f"{tg_emoji(emojis, icon_key)} <b>{escape(title)}</b>"
    body = "\n".join(lines)
    quoted_body = quote(body, expandable=expandable)
    if footer:
        return f"{header}\n\n{quoted_body}\n\n{quote(footer)}"
    return f"{header}\n\n{quoted_body}"


def btn(
    text: str,
    callback_data: str | None = None,
    url: str | None = None,
    style: str | None = None,
    emojis: dict[str, tuple[str, str]] | None = None,
    icon_key: str | None = None,
) -> dict[str, Any]:
    """
    Build a Telegram Bot API 9.4 InlineKeyboardButton payload.

    Supported style colors:
      - "primary" -> Blue
      - "success" -> Green
      - "danger"  -> Red
      - None      -> Default Telegram theme surface

    Supported icon_custom_emoji_id:
      - Renders a 3D animated Telegram Premium custom emoji right inside the button!
    """
    payload: dict[str, Any] = {"text": text}
    if callback_data is not None:
        payload["callback_data"] = callback_data
    elif url is not None:
        payload["url"] = url

    if style in ("primary", "success", "danger"):
        payload["style"] = style

    if emojis and icon_key and icon_key in emojis:
        emoji_id, fallback = emojis[icon_key]
        if emoji_id and emoji_id.isdigit():
            payload["icon_custom_emoji_id"] = emoji_id
        else:
            payload["text"] = f"{fallback} {text}"

    return payload


def markup(rows: list[list[dict[str, Any]]]) -> dict[str, Any]:
    """Wrap rows of button dicts into a Telegram inline_keyboard reply_markup."""
    return {"inline_keyboard": rows}
