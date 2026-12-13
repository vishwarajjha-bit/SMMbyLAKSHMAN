"""Premium Quoted HTML cards, progress bars, numpads & Telegram Bot API 9.4 Colored Buttons with 3D Custom Emojis everywhere."""

from __future__ import annotations

from html import escape
import re
from typing import Any

import config

_ACTIVE_EMOJIS: dict[str, tuple[str, str]] = dict(config.DEFAULT_EMOJIS)

_INLINE_EMOJI_MAP: dict[str, str] = {
    "💎": "diamond",
    "⭐": "star",
    "★": "star",
    "🔥": "fire",
    "🎁": "gift",
    "🎉": "welcome",
    "✨": "welcome",
    "💰": "coin",
    "🪙": "coin",
    "✅": "check",
    "❌": "cross",
    "⚡": "rocket",
    "🚀": "rocket",
    "👑": "crown",
    "🏆": "trophy",
    "🛡": "shield",
    "⏳": "clock",
    "⚙": "bolt",
    "⚠": "alert",
    "🔔": "bell",
    "🔗": "link",
    "📊": "chart",
    "💳": "wallet",
    "👤": "user",
    "💬": "support",
    "📘": "guide",
    "💾": "backup",
    "📲": "qr",
    "🚫": "ban",
}

_INLINE_TOKEN_RE = re.compile(
    r'(<tg-emoji[^>]*>.*?</tg-emoji>|<code>.*?</code>|<[^>]+>)|([💎⭐★🔥🎁🎉✨💰🪙✅❌⚡🚀👑🏆🛡⏳⚙⚠🔔🔗📊💳👤💬📘💾📲🚫\ufe0f]+)',
    re.DOTALL,
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_LEAD_BTN_EMOJI_RE = re.compile(r"^(?:[⭐★💎🔥✅❌⬜⚙⏳🎁⚡👑🛡💰🪙🚀📊💳👤💬📘💾📲🚫🔔🔗✨🏆➕➖\ufe0f]+\s*)+")


def set_active_emojis(emojis: dict[str, tuple[str, str]]) -> None:
    global _ACTIVE_EMOJIS
    if emojis:
        _ACTIVE_EMOJIS = dict(emojis)


def get_active_emojis() -> dict[str, tuple[str, str]]:
    return _ACTIVE_EMOJIS


def esc_html(text: Any) -> str:
    return escape("" if text is None else str(text))


def tg_emoji(emojis: dict[str, tuple[str, str]] | None, key: str) -> str:
    src = emojis or _ACTIVE_EMOJIS
    emoji_id, fallback = src.get(key, src.get("welcome", ("", "✨")))
    if emoji_id and emoji_id.isdigit():
        return f'<tg-emoji emoji-id="{emoji_id}">{fallback}</tg-emoji>'
    return fallback


def upgrade_inline_emojis(emojis: dict[str, tuple[str, str]] | None, html_text: str) -> str:
    """Safely upgrade flat Unicode emojis inside HTML text into 3D <tg-emoji> tags without touching tags or <code>."""
    if not html_text:
        return html_text
    src = emojis or _ACTIVE_EMOJIS

    def _sub(match: re.Match[str]) -> str:
        if match.group(1) is not None:
            return match.group(1)
        token = match.group(2) or ""
        out: list[str] = []
        for ch in token:
            if ch == "\ufe0f":
                continue
            slot = _INLINE_EMOJI_MAP.get(ch)
            if slot:
                out.append(tg_emoji(src, slot))
            else:
                out.append(ch)
        return "".join(out)

    return _INLINE_TOKEN_RE.sub(_sub, html_text)


def _infer_line_icon(line: str) -> str:
    plain = _HTML_TAG_RE.sub("", line).strip().lower()
    if not plain:
        return "arrow"
    if any(k in plain for k in ("diamond", "💎")):
        return "diamond"
    if any(k in plain for k in ("wallet", "balance", "coin", "credit", "paid", "payable", "deposit", "amount", "inr", "₹", "deducted", "transfer", "fee", "rate", "cost", "profit", "revenue")):
        return "coin"
    if any(k in plain for k in ("flash", "sale", "offer", "hot", "discount", "off", "best", "event", "mega")):
        return "fire"
    if any(k in plain for k in ("gift", "promo", "bonus", "reward", "welcome", "check-in", "streak", "free")):
        return "gift"
    if any(k in plain for k in ("vip", "tier", "rank", "leader", "top", "trophy", "crown")):
        return "trophy"
    if any(k in plain for k in ("order", "package", "service", "qty", "quantity", "bulk", "category", "catalog", "svc")):
        return "cart"
    if any(k in plain for k in ("link", "target", "url", "http", "invite", "share")):
        return "link"
    if any(k in plain for k in ("user", "name", "customer", "actor", "receiver", "sender", "from", "member", "account", "profile")):
        return "user"
    if any(k in plain for k in ("status", "active", "verified", "completed", "done", "enabled", "delivered", "success", "credited", "refill")):
        return "check"
    if any(k in plain for k in ("time", "wait", "window", "pending", "processing", "left", "date", "ist", "schedule", "expire")):
        return "clock"
    if any(k in plain for k in ("admin", "owner", "power", "security", "force", "fsub", "channel", "shield")):
        return "shield"
    if any(k in plain for k in ("backup", "memory", "json", "export", "revive", "restore")):
        return "backup"
    if any(k in plain for k in ("qr", "upi", "utr", "scan", "gpay", "phonepe", "invoice", "receipt", "pdf")):
        return "qr"
    if any(k in plain for k in ("error", "fail", "ban", "restrict", "danger", "wipe", "cancel", "refund", "disabled", "off", "insufficient", "short")):
        return "alert"
    if any(k in plain for k in ("support", "ticket", "desk", "reply", "contact")):
        return "support"
    if any(k in plain for k in ("stat", "report", "margin", "total", "count", "summary", "progress", "▰", "▱")):
        return "chart"
    if any(k in plain for k in ("guide", "step", "tip", "note", "help", "commit", "update", "repo")):
        return "guide"
    return "arrow"


def _decorate_line(emojis: dict[str, tuple[str, str]], line: str) -> str:
    stripped = line.strip()
    if not stripped:
        return ""
    if stripped.startswith("<tg-emoji"):
        return upgrade_inline_emojis(emojis, line)
    if stripped.startswith("• "):
        body = stripped[2:].lstrip()
        body_clean = _LEAD_BTN_EMOJI_RE.sub("", body) if body and not body.startswith("<") else body
        icon = _infer_line_icon(body)
        return f"{tg_emoji(emojis, icon)} {upgrade_inline_emojis(emojis, body_clean or body)}"
    if stripped.startswith("- "):
        body = stripped[2:].lstrip()
        icon = _infer_line_icon(body)
        return f"{tg_emoji(emojis, icon)} {upgrade_inline_emojis(emojis, body)}"
    upgraded = upgrade_inline_emojis(emojis, line)
    if upgraded.lstrip().startswith("<tg-emoji"):
        return upgraded
    icon = _infer_line_icon(stripped)
    return f"{tg_emoji(emojis, icon)} {upgraded}"


def quote(
    body: str,
    expandable: bool = False,
    emojis: dict[str, tuple[str, str]] | None = None,
    icon_key: str | None = "bolt",
) -> str:
    src = emojis or _ACTIVE_EMOJIS
    content = upgrade_inline_emojis(src, body)
    if icon_key and not content.lstrip().startswith("<tg-emoji"):
        content = f"{tg_emoji(src, icon_key)} {content}"
    tag = "<blockquote expandable>" if expandable else "<blockquote>"
    return f"{tag}{content}</blockquote>"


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
    emojis: dict[str, tuple[str, str]] | None,
    icon_key: str,
    title: str,
    lines: list[str],
    footer: str | None = None,
    expandable: bool = False,
) -> str:
    src = emojis or _ACTIVE_EMOJIS
    clean_title = _LEAD_BTN_EMOJI_RE.sub("", title).strip() or title
    header = f"{tg_emoji(src, icon_key)} <b>{upgrade_inline_emojis(src, esc_html(clean_title))}</b> {tg_emoji(src, 'welcome')}"
    decorated_lines = [_decorate_line(src, ln) for ln in lines]
    body = "\n".join(decorated_lines)
    quoted_body = f"{'<blockquote expandable>' if expandable else '<blockquote>'}{header}\n━━━━━━━━━━━━━━━━━━\n{body}</blockquote>"
    if footer:
        foot_body = upgrade_inline_emojis(src, footer)
        if not foot_body.lstrip().startswith("<tg-emoji"):
            foot_body = f"{tg_emoji(src, 'guide')} {foot_body}"
        return f"{quoted_body}\n<blockquote>{foot_body}</blockquote>"
    return quoted_body


def _infer_btn_icon(text: str, callback_data: str | None, style: str | None) -> str:
    t = (text or "").lower()
    cb = (callback_data or "").lower()
    if cb.startswith("adm:pow_tog:"):
        return "check" if "✅" in text else ("plus" if "all" in cb else "minus")
    if any(k in t for k in ("back", "prev", "next", "skip")):
        return "arrow"
    if any(k in t or k in cb for k in ("diamond", "dstore", "💎")):
        return "diamond"
    if any(k in t or k in cb for k in ("fav", "favorite", "⭐", "pin")):
        return "star"
    if any(k in t or k in cb for k in ("flash", "sale", "offer", "hot", "best", "bestseller", "re-order", "reorder", "broadcast", "promo_cast")):
        return "fire"
    if any(k in t or k in cb for k in ("gift", "promo", "redeem", "check-in", "checkin", "bonus", "welcome", "tier")):
        return "gift"
    if any(k in t or k in cb for k in ("upi", "deposit", "₹", "pay ", "coin", "credit", "wallet", "balance", "transfer", "add ")):
        return "coin"
    if any(k in t or k in cb for k in ("bulk", "sync", "refresh", "update", "git", "rocket", "refill", "boost")):
        return "rocket"
    if any(k in t or k in cb for k in ("order", "buy", "service", "package", "catalog", "apps", "cart")):
        return "cart"
    if any(k in t or k in cb for k in ("admin", "owner", "power", "shield", "fsub", "channel", "log")):
        return "admin"
    if any(k in t or k in cb for k in ("backup", "export", "revive", "memory", "json")):
        return "backup"
    if any(k in t or k in cb for k in ("support", "ticket", "reply", "contact")):
        return "support"
    if any(k in t or k in cb for k in ("help", "guide", "lookup", "search", "view", "edit")):
        return "guide"
    if any(k in t or k in cb for k in ("stat", "report", "margin", "chart", "profit", "rate")):
        return "chart"
    if any(k in t or k in cb for k in ("leader", "top", "vip", "main menu", "home", "crown")):
        return "crown"
    if any(k in t or k in cb for k in ("profile", "user", "ref", "invite", "friend")):
        return "user"
    if any(k in t or k in cb for k in ("pending", "process", "clock", "wait", "history")):
        return "clock"
    if any(k in t or k in cb for k in ("cancel", "delete", "del", "remove", "clear", "ban", "stop", "wipe", "off", "disable", "refund", "hide")):
        return "cross"
    if any(k in t or k in cb for k in ("confirm", "approve", "complete", "save", "enable", "verify", "done", "ok", "select all")):
        return "check"
    if any(k in t or k in cb for k in ("back", "prev", "next", "skip", "list", "menu")):
        return "arrow"
    if style == "success":
        return "check"
    if style == "danger":
        return "cross"
    return "star"


def btn(
    text: str,
    callback_data: str | None = None,
    url: str | None = None,
    style: str | None = None,
    emojis: dict[str, tuple[str, str]] | None = None,
    icon_key: str | None = None,
) -> dict[str, Any]:
    """Build Telegram Bot API 9.4 InlineKeyboardButton with colored style & 3D icon_custom_emoji_id."""
    src = emojis or _ACTIVE_EMOJIS
    is_digit = text.strip().isdigit()
    eff_key = icon_key
    if not eff_key and not is_digit and src:
        eff_key = _infer_btn_icon(text, callback_data, style)

    clean_text = text
    emoji_id = ""
    fallback = ""
    if src and eff_key and eff_key in src:
        emoji_id, fallback = src[eff_key]
        if emoji_id and emoji_id.isdigit():
            stripped = _LEAD_BTN_EMOJI_RE.sub("", text).strip()
            if stripped:
                clean_text = stripped

    payload: dict[str, Any] = {"text": clean_text}
    if callback_data is not None:
        payload["callback_data"] = callback_data
    elif url is not None:
        payload["url"] = url

    if style in ("primary", "success", "danger"):
        payload["style"] = style

    if src and eff_key and eff_key in src:
        if emoji_id and emoji_id.isdigit():
            payload["icon_custom_emoji_id"] = emoji_id
        elif fallback and not clean_text.startswith(fallback):
            payload["text"] = f"{fallback} {clean_text}"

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
            btn(back_label, callback_data=back_cb, style="primary", emojis=emojis, icon_key="arrow"),
            btn("Home", callback_data="menu:home", style="danger", emojis=emojis, icon_key="crown"),
        ],
    ]
    return markup(rows)
