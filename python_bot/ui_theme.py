"""Premium Quoted HTML cards, progress bars, numpads & Telegram Bot API 9.4 Colored Buttons with 3D Custom Emojis."""

from __future__ import annotations

from html import escape
from typing import Any


def esc_html(text: Any) -> str:
    return escape("" if text is None else str(text))


def tg_emoji(emojis: dict[str, tuple[str, str]], key: str) -> str:
    emoji_id, fallback = emojis.get(key, ("", "✨"))
    if emoji_id and emoji_id.isdigit():
        return f'<tg-emoji emoji-id="{emoji_id}">{fallback}</tg-emoji>'
    return fallback


def quote(body: str, expandable: bool = False) -> str:
    tag = "<blockquote expandable>" if expandable else "<blockquote>"
    return f"{tag}{body}</blockquote>"


def make_progress_bar(current: int, total: int, length: int = 10) -> tuple[str, int]:
    tot = max(1, total)
    ratio = min(1.0, max(0.0, current / tot))
    filled = int(round(ratio * length))
    if current > 0 and filled == 0:
        filled = 1
    if current < tot and filled == length:
        filled = length - 1
    bar = "▰" * filled + "▱" * (length - filled)
    pct = min(100, int((current / tot) * 100))
    return bar, pct


def premium_card(
    emojis: dict[str, tuple[str, str]],
    icon_key: str,
    title: str,
    lines: list[str],
    footer: str | None = None,
    expandable: bool = False,
) -> str:
    header = f"{tg_emoji(emojis, icon_key)} <b>{esc_html(title)}</b>"
    body = "\n".join(lines)
    quoted_body = quote(f"{header}\n━━━━━━━━━━━━━━━━━━\n{body}", expandable=expandable)
    if footer:
        return f"{quoted_body}\n{quote(footer)}"
    return quoted_body


def btn(
    text: str,
    callback_data: str | None = None,
    url: str | None = None,
    style: str | None = None,
    emojis: dict[str, tuple[str, str]] | None = None,
    icon_key: str | None = None,
) -> dict[str, Any]:
    """Build Telegram Bot API 9.4 InlineKeyboardButton with colored style & 3D icon_custom_emoji_id."""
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
    return {"inline_keyboard": rows}


def build_numpad(
    prefix: str,
    emojis: dict[str, tuple[str, str]],
    back_cb: str = "menu:home",
    back_label: str = "Back",
) -> dict[str, Any]:
    rows = [
        [btn(str(n), callback_data=f"{prefix}:{n}", style="primary") for n in (1, 2, 3)],
        [btn(str(n), callback_data=f"{prefix}:{n}", style="primary") for n in (4, 5, 6)],
        [btn(str(n), callback_data=f"{prefix}:{n}", style="primary") for n in (7, 8, 9)],
        [
            btn("Clear", callback_data=f"{prefix}:clear", style="danger", emojis=emojis, icon_key="cross"),
            btn("0", callback_data=f"{prefix}:0", style="primary"),
            btn("Submit", callback_data=f"{prefix}:submit", style="success", emojis=emojis, icon_key="check"),
        ],
        [
            btn(back_label, callback_data=back_cb, style="primary", emojis=emojis, icon_key="bolt"),
            btn("Home", callback_data="menu:home", style="danger", emojis=emojis, icon_key="crown"),
        ],
    ]
    return markup(rows)
