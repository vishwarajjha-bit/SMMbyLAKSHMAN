import type { BotConfig, GeneratedFile } from '../types/bot';

function pyStr(value: string): string {
  return JSON.stringify(value);
}

export function buildCorePythonFiles(config: BotConfig): GeneratedFile[] {
  const requirements = `httpx>=0.27.0
python-dotenv>=1.0.1
famgateway>=1.0.4
qrcode>=7.4.2
Pillow>=10.0.0
`;

  const envExample = `# ==========================================================
# ${config.botName} — Enterprise SMM Reseller Bot Config
# Copy this file to .env and add your real keys
# ==========================================================

# 1. Telegram Bot Token (from a Telegram Premium account via @BotFather)
BOT_TOKEN="YOUR_TELEGRAM_BOT_TOKEN"

# 2. Super Owner Telegram Numeric User ID (get yours from @userinfobot)
SUPER_OWNER_ID="${config.adminTelegramId || '123456789'}"
OWNER_USERNAME=${pyStr(config.supportUsername.replace(/^@/, ''))}

# 3. SMMVault Read-Only Service Catalog Key (STRICTLY action=services ONLY;
#    this bot NEVER auto-executes orders on SMMVault)
SMMVAULT_API_URL="https://smmvault.in/api/v2"
SMMVAULT_API_KEY="YOUR_SMMVAULT_READONLY_API_KEY"

# 4. FamGateway Zero-Fee Automated UPI Payment Gateway API Key
FAMGATEWAY_API_KEY="fam_YOUR_FAMGATEWAY_API_KEY"

# 5. Bot Branding & Defaults (live-editable inside /admin)
BOT_NAME=${pyStr(config.botName)}
SUPPORT_USERNAME=${pyStr(config.supportUsername.replace(/^@/, ''))}
DEFAULT_MARGIN_PERCENT="${config.marginPercent}"
DEFAULT_CURRENCY_MULTIPLIER="${config.currencyMultiplier}"
DEFAULT_COINS_PER_INR="${config.coinsPerInr}"
DEFAULT_COIN_NAME=${pyStr(config.coinName)}
DEFAULT_REFERRAL_COINS="${config.referralCoins}"
DEFAULT_WAITING_PERIOD=${pyStr(config.waitingPeriodText)}
MIN_DEPOSIT_INR="${config.minDepositInr}"
SECRET_ADMIN_CODE="7872"
`;

  const configPy = `"""Configuration, IST clock helpers, 3D Emoji Registry & Split Admin Powers for ${config.botName}."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from dotenv import load_dotenv

load_dotenv()

IST = timezone(timedelta(hours=5, minutes=30))


def now_ist() -> datetime:
    return datetime.now(IST)


def log_date_ist() -> str:
    return now_ist().strftime("%b %d %H:%M:%S")


def full_date_ist() -> str:
    return now_ist().strftime("%d-%m-%Y %I:%M:%S %p IST")


def today_ist() -> str:
    return now_ist().strftime("%d-%m-%Y")


def fmt_num(val: float) -> int | float:
    try:
        rval = round(float(val), 2)
        return int(rval) if rval == int(rval) else rval
    except Exception:
        return 0


def fmt_coins(val: float, coin_name: str = "Coins") -> str:
    try:
        rval = round(float(val), 2)
        num_str = f"{int(rval):,}" if rval == int(rval) else f"{rval:,.2f}"
        return f"{num_str} {coin_name}"
    except Exception:
        return f"0 {coin_name}"


BOT_TOKEN: str = os.getenv("BOT_TOKEN", "").strip()

_raw_owner = os.getenv("SUPER_OWNER_ID") or os.getenv("ADMIN_IDS", "${config.adminTelegramId || '123456789'}").split(",")[0]
DEFAULT_SUPER_OWNER_ID: int = int(_raw_owner.strip()) if _raw_owner.strip().isdigit() else 123456789

OWNER_USERNAME: str = os.getenv("OWNER_USERNAME", ${pyStr(config.supportUsername.replace(/^@/, ''))}).strip().lstrip("@")
SUPPORT_USERNAME: str = os.getenv("SUPPORT_USERNAME", OWNER_USERNAME).strip().lstrip("@")
BOT_NAME: str = os.getenv("BOT_NAME", ${pyStr(config.botName)}).strip()

# Read-only SMMVault catalog sync settings (NO automated order execution)
SMMVAULT_API_URL: str = os.getenv("SMMVAULT_API_URL", "https://smmvault.in/api/v2").strip()
SMMVAULT_API_KEY: str = os.getenv("SMMVAULT_API_KEY", "").strip()

# FamGateway automated zero-fee UPI payment gateway
FAMGATEWAY_API_KEY: str = os.getenv("FAMGATEWAY_API_KEY", "").strip()

DEFAULT_MARGIN_PERCENT: float = float(os.getenv("DEFAULT_MARGIN_PERCENT", "${config.marginPercent}"))
DEFAULT_CURRENCY_MULTIPLIER: float = float(os.getenv("DEFAULT_CURRENCY_MULTIPLIER", "${config.currencyMultiplier}"))
DEFAULT_COINS_PER_INR: float = float(os.getenv("DEFAULT_COINS_PER_INR", "${config.coinsPerInr}"))
DEFAULT_COIN_NAME: str = os.getenv("DEFAULT_COIN_NAME", ${pyStr(config.coinName)}).strip() or "Coins"
DEFAULT_REFERRAL_COINS: float = float(os.getenv("DEFAULT_REFERRAL_COINS", "${config.referralCoins}"))
DEFAULT_WAITING_PERIOD: str = os.getenv("DEFAULT_WAITING_PERIOD", ${pyStr(config.waitingPeriodText)}).strip()
MIN_DEPOSIT_INR: float = float(os.getenv("MIN_DEPOSIT_INR", "${config.minDepositInr}"))
QUICK_DEPOSIT_AMOUNTS: list[int] = ${JSON.stringify(config.quickDepositAmounts.includes(1000) ? config.quickDepositAmounts : [...config.quickDepositAmounts, 1000])}
SECRET_ADMIN_CODE: str = os.getenv("SECRET_ADMIN_CODE", "7872").strip()

DB_PATH: str = os.getenv("DB_PATH", "smm_bot.db").strip()
BRAND_LOGO_PATH: str = os.path.abspath(os.getenv("BRAND_LOGO_PATH", "brand_logo.png"))

# Granular Split Admin Powers (Super Owner can toggle per-admin)
ALL_ADMIN_POWERS: list[tuple[str, str]] = [
    ("orders",          "Manual Order Queue & Fulfillment"),
    ("catalog",         "Sync SMMVault, Margin & Waiting Time"),
    ("service_control", "Stop / Restart Bot Services"),
    ("wallet",          "Add / Cut Balance & Pending UPI"),
    ("users",           "User Lookup, Ban & Export Users"),
    ("fsub",            "Force-Subscribe Channels & Groups"),
    ("promos",          "Promo / Gift Codes & Broadcast"),
    ("referral",        "Referral Bonus & VIP Target"),
    ("broadcast",       "Targeted Broadcasts"),
    ("emojis",          "Edit 3D Custom Emojis & Intro"),
    ("log_channel",     "Log Channel & Receipt Logo"),
    ("backup_channel",  "Backup Channel, Auto-Backup & Revive"),
]

# Default 3D Animated Telegram Premium Custom Emoji IDs (32 verified slots, live-editable in /admin or /getemoji)
DEFAULT_EMOJIS: dict[str, tuple[str, str]] = {
    "crown":   (${pyStr(config.emojis.crown)}, "👑"),
    "welcome": ("5357315181649076022", "✨"),
    "star":    (${pyStr(config.emojis.star)}, "⭐"),
    "fire":    (${pyStr(config.emojis.fire)}, "🔥"),
    "diamond": ("5472164874886846699", "💎"),
    "coin":    ("5373141891321699086", "🪙"),
    "wallet":  (${pyStr(config.emojis.wallet)}, "💳"),
    "cart":    (${pyStr(config.emojis.cart)}, "🛍️"),
    "bolt":    (${pyStr(config.emojis.bolt)}, "⚡"),
    "rocket":  ("5445284980978621387", "🚀"),
    "check":   (${pyStr(config.emojis.check)}, "✅"),
    "cross":   (${pyStr(config.emojis.cross)}, "❌"),
    "clock":   (${pyStr(config.emojis.clock)}, "⏳"),
    "bell":    ("5458603043203327669", "🔔"),
    "user":    ("5373012449597335010", "👤"),
    "admin":   (${pyStr(config.emojis.admin)}, "🛡️"),
    "shield":  ("5370724846936267183", "🛡️"),
    "chart":   (${pyStr(config.emojis.chart)}, "📊"),
    "support": (${pyStr(config.emojis.support)}, "💬"),
    "gift":    ("5359785904535774578", "🎁"),
    "promo":   ("5359785904535774578", "🎟️"),
    "trophy":  ("5357315181649076022", "🏆"),
    "history": ("5368324170671202286", "📜"),
    "guide":   ("5431449001532594346", "📘"),
    "link":    ("5416117059207572332", "🔗"),
    "arrow":   ("5416117059207572332", "↪️"),
    "plus":    ("5397782960512444700", "➕"),
    "minus":   ("5397916757333648639", "➖"),
    "alert":   ("5447644880824181073", "⚠️"),
    "backup":  ("5472164874886846699", "💾"),
    "qr":      ("5472164874886846699", "📲"),
    "ban":     ("5447644880824181073", "🚫"),
}

# Human-readable UI location for every single emoji slot (shown in Admin -> Edit All Bot Emojis)
EMOJI_LOCATIONS: dict[str, str] = {
    "crown":   "Home Header, Main Menu & Super Owner",
    "welcome": "Card Title Sparkle & Welcome Accents",
    "star":    "Favorites, VIP & Featured Ratings",
    "fire":    "Flash Sales, Best Sellers & Hot Offers",
    "diamond": "Referral Diamonds & Diamond Store",
    "coin":    "Wallet Coins, Rates & Credit Transfers",
    "wallet":  "Deposit UPI, Payments & Balance Cards",
    "cart":    "Order Services, Catalog & Packages",
    "bolt":    "Settings, F-Sub & Quick Controls",
    "rocket":  "Bulk Orders, Auto-Sync & Bot Update",
    "check":   "Completed, Verified & Confirm Buttons",
    "cross":   "Cancel, Delete, Refund & Error Alerts",
    "clock":   "Pending Orders, Waiting & Processing",
    "bell":    "Notifications, Alerts & Reminders",
    "user":    "Profile, Members & Referral Invites",
    "admin":   "Admin Control Room & Staff Panel",
    "shield":  "Security, Anti-Spam & Protection",
    "chart":   "Margins, Profit Reports & Stats",
    "support": "Support Tickets & Live Admin Reply",
    "gift":    "Daily Check-In, Bonuses & Gift Shop",
    "promo":   "Promo Codes, Vouchers & Redeem",
    "trophy":  "Leaderboard, VIP Tiers & Ranks",
    "history": "Order History & Transaction Logs",
    "guide":   "Card Footers, Help & How-To Tips",
    "link":    "Target URLs & Referral Share Links",
    "arrow":   "Back, Prev/Next & Card Line Pointers",
    "plus":    "Add Funds, Create & Enable Actions",
    "minus":   "Deduct Coins, Remove & Disable Actions",
    "alert":   "Warnings, Maintenance & Important Info",
    "backup":  "Memory Backup, Export & Revive DB",
    "qr":      "UPI QR Code & Payment Scan Cards",
    "ban":     "Banned Users & Access Restrictions",
}

# Previous unverified placeholder IDs that auto-upgrade to verified 3D emoji IDs on startup
LEGACY_UNVERIFIED_EMOJI_IDS: set[str] = {
    "5456140674028019486",
    "5372981976804366741",
    "5382194935057372936",
    "5210952531676504517",
    "5438496463044752972",
    "5341715473882955310",
    "5231200819986047254",
    "5373098009640836781",
}
`;

  const uiThemePy = `"""Premium Quoted HTML cards, progress bars, numpads & Telegram Bot API 9.4 Colored Buttons with 3D Custom Emojis everywhere."""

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
    r'(<tg-emoji[^>]*>.*?</tg-emoji>|<code>.*?</code>|<[^>]+>)|([💎⭐★🔥🎁🎉✨💰🪙✅❌⚡🚀👑🏆🛡⏳⚙⚠🔔🔗📊💳👤💬📘💾📲🚫\\ufe0f]+)',
    re.DOTALL,
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_LEAD_BTN_EMOJI_RE = re.compile(r"^(?:[⭐★💎🔥✅❌⬜⚙⏳🎁⚡👑🛡💰🪙🚀📊💳👤💬📘💾📲🚫🔔🔗✨🏆➕➖\\ufe0f]+\\s*)+")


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
            if ch == "\\ufe0f":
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
    body = "\\n".join(decorated_lines)
    quoted_body = f"{'<blockquote expandable>' if expandable else '<blockquote>'}{header}\\n━━━━━━━━━━━━━━━━━━\\n{body}</blockquote>"
    if footer:
        foot_body = upgrade_inline_emojis(src, footer)
        if not foot_body.lstrip().startswith("<tg-emoji"):
            foot_body = f"{tg_emoji(src, 'guide')} {foot_body}"
        return f"{quoted_body}\\n<blockquote>{foot_body}</blockquote>"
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
`;

  const telegramApiPy = `"""Async Telegram Bot API 9.4 client with Colored Buttons, 3D Emoji Fallback, Multipart Photo/PDF/JSON Upload & Download."""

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
    return TG_EMOJI_RE.sub(r"\\1", text)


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
            {"offset": offset, "timeout": timeout, "allowed_updates": ["message", "callback_query"]},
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
`;

  const catalogTreePy = `"""App-First 2-Level Service Classifier: Strict Word-Boundary Platform Matcher -> Sub-Service -> Packages."""

from __future__ import annotations

import re
from typing import Any

# Ordered Social Apps with display label, emoji key, and strict word-boundary regexes
# Note: Never match substring "insta" inside "instant", and never let "reel" steal Facebook/TikTok services!
APP_CATALOG: list[tuple[str, str, str, str]] = [
    ("telegram",  "Telegram",   "rocket",  r"\\btelegram\\b|\\btg\\b"),
    ("instagram", "Instagram",  "fire",    r"\\binstagram\\b|\\binsta\\b|\\big\\b|\\bigtv\\b"),
    ("youtube",   "YouTube",    "star",    r"\\byoutube\\b|\\byt\\b|\\byou\\s*tube\\b"),
    ("facebook",  "Facebook",   "cart",    r"\\bfacebook\\b|\\bfb\\b"),
    ("tiktok",    "TikTok",     "diamond", r"\\btiktok\\b|\\btik\\s*tok\\b"),
    ("whatsapp",  "WhatsApp",   "support", r"\\bwhatsapp\\b|\\bwhats\\s*app\\b|\\bwa\\b"),
    ("twitter",   "Twitter / X","bolt",    r"\\btwitter\\b|\\btweet\\b|\\bx\\.com\\b|\\(x\\)|\\[x\\]|\\bx\\s+(?:followers|likes|views|retweets|comments|reposts)\\b"),
    ("snapchat",  "Snapchat",   "welcome", r"\\bsnapchat\\b|\\bsnap\\b"),
    ("threads",   "Threads",    "link",    r"\\bthreads\\b"),
    ("spotify",   "Spotify",    "trophy",  r"\\bspotify\\b"),
    ("discord",   "Discord",    "shield",  r"\\bdiscord\\b"),
    ("linkedin",  "LinkedIn",   "chart",   r"\\blinkedin\\b"),
    ("other",     "More Apps",  "crown",   r""),
]

_COMPILED_APPS: list[tuple[str, re.Pattern[str]]] = [
    (key, re.compile(pattern, re.IGNORECASE))
    for key, _lbl, _icon, pattern in APP_CATALOG
    if key != "other" and pattern
]
_RE_REEL_FALLBACK = re.compile(r"\\breels?\\b", re.IGNORECASE)
_RE_SHORTS_FALLBACK = re.compile(r"\\bshorts\\b", re.IGNORECASE)

# Sub-service types per App (ordered cleanly so buttons appear in logical order)
SUBSERVICE_RULES: dict[str, list[tuple[str, str, tuple[str, ...]]]] = {
    "telegram": [
        ("members",    "Members & Subscribers", ("member", "subscriber", "channel", "group", "sub")),
        ("views",      "Post Views",            ("view", "impression", "auto view")),
        ("reactions",  "Post Reactions",        ("reaction", "emoji", "like", "premium react")),
        ("story",      "Story Views & Likes",   ("story",)),
        ("bot_start",  "Bot Start & Activity",  ("bot", "start", "referral", "mini app", "tap")),
        ("comments",   "Comments & Poll Votes", ("comment", "vote", "poll")),
        ("shares",     "Shares & Boosts",       ("share", "boost", "forward")),
    ],
    "instagram": [
        ("followers",  "Followers",             ("follower", "follow")),
        ("likes",      "Likes",                 ("like",)),
        ("reel_views", "Reel & Video Views",    ("reel", "view", "igtv", "impression", "reach")),
        ("story",      "Story Views & Poll",    ("story",)),
        ("comments",   "Comments",              ("comment",)),
        ("shares",     "Shares, Saves & Repost",("share", "save", "repost", "channel")),
    ],
    "youtube": [
        ("subscribers","Subscribers",           ("subscriber", "sub")),
        ("views",      "Video & Shorts Views",  ("view", "short", "pmv")),
        ("likes",      "Likes",                 ("like",)),
        ("watchtime",  "Watchtime Hours",       ("watch", "hour", "monetiz")),
        ("live",       "Live Stream Views",     ("live", "concurrent")),
        ("comments",   "Comments & Shares",     ("comment", "share")),
    ],
    "facebook": [
        ("followers",  "Profile & Page Followers", ("follower", "follow")),
        ("page_likes", "Page & Post Likes",     ("like",)),
        ("views",      "Video & Reel Views",    ("view", "watch", "live", "reel")),
        ("reactions",  "Post Reactions",        ("reaction", "emoji")),
        ("groups",     "Group Members",         ("group", "member")),
        ("shares",     "Shares & Comments",     ("share", "comment")),
    ],
    "tiktok": [
        ("views",      "Video Views",           ("view", "monetiz")),
        ("likes",      "Likes",                 ("like",)),
        ("followers",  "Followers",             ("follower", "follow")),
        ("live",       "Live Views & Likes",    ("live",)),
        ("engagement", "Comments, Saves & Share", ("comment", "save", "share")),
    ],
    "whatsapp": [
        ("members",    "Channel Members",       ("member", "follower", "subscriber")),
        ("reactions",  "Post Reactions",        ("reaction", "emoji")),
    ],
    "twitter": [
        ("followers",  "Followers",             ("follower",)),
        ("views",      "Tweet Views & Reach",   ("view", "impression")),
        ("likes",      "Likes & Retweets",      ("like", "retweet", "repost", "comment")),
    ],
    "snapchat": [
        ("followers",  "Followers & Spotlight", ("follower", "sub", "spotlight")),
        ("views",      "Story Views & Likes",   ("view", "story", "like")),
    ],
    "threads": [
        ("followers",  "Followers",             ("follower", "follow")),
        ("engagement", "Likes, Reposts & Views",("like", "repost", "view", "comment")),
    ],
    "spotify": [
        ("plays",      "Plays & Streams",       ("play", "stream", "listener")),
        ("followers",  "Followers & Saves",     ("follower", "save", "playlist")),
    ],
    "discord": [
        ("members",    "Server Members",        ("member", "online", "offline", "boost")),
        ("activity",   "Reactions & Requests",  ("reaction", "friend", "request")),
    ],
    "linkedin": [
        ("followers",  "Followers & Connections", ("follower", "connection")),
        ("engagement", "Likes, Shares & Views", ("like", "share", "view", "comment")),
    ],
}


def _detect_app_strict(text: str) -> str | None:
    if not text:
        return None
    best_key: str | None = None
    best_pos: int = 10**9
    for key, pat in _COMPILED_APPS:
        m = pat.search(text)
        if m and m.start() < best_pos:
            best_pos = m.start()
            best_key = key
    return best_key


def classify_service(category: str, name: str) -> tuple[str, str]:
    """Return (app_key, sub_key) for any SMMVault service without cross-app leaks."""
    cat_str = (category or "").strip()
    name_str = (name or "").strip()
    # Pass 1: Platform in category wins (e.g. 'TikTok Followers | Instant' -> tiktok, 'Facebook Reels' -> facebook)
    app_key = _detect_app_strict(cat_str)
    # Pass 2: Fallback to service name if category had no platform keyword
    if not app_key:
        app_key = _detect_app_strict(name_str)
    # Pass 3: Safe format fallbacks only if no explicit platform matched anywhere
    blob = f"{cat_str} {name_str}".lower()
    if not app_key:
        if _RE_REEL_FALLBACK.search(blob):
            app_key = "instagram"
        elif _RE_SHORTS_FALLBACK.search(blob):
            app_key = "youtube"
        else:
            app_key = "other"

    rules = SUBSERVICE_RULES.get(app_key, [])
    for sub_key, _sub_label, sub_kws in rules:
        if any(kw in blob for kw in sub_kws):
            return app_key, sub_key

    return app_key, "general"


def get_app_meta(app_key: str) -> tuple[str, str]:
    for k, label, icon, _ in APP_CATALOG:
        if k == app_key:
            return label, icon
    return "More Apps", "crown"


def get_subservice_label(app_key: str, sub_key: str) -> str:
    if sub_key == "general":
        return "Other Services"
    for k, label, _ in SUBSERVICE_RULES.get(app_key, []):
        if k == sub_key:
            return label
    return sub_key.replace("_", " ").title()


def ordered_app_keys() -> list[str]:
    return [k for k, _, _, _ in APP_CATALOG]


def ordered_sub_keys(app_key: str) -> list[str]:
    return [k for k, _, _ in SUBSERVICE_RULES.get(app_key, [])] + ["general"]
`;

  const databasePy = `"""SQLite WAL database: Users, Coins + Diamonds, Streaks, Deposit Tiers, Flash Offers, Gift Buy, Transfers, Favorites & Orders."""

from __future__ import annotations

import json
import random
import sqlite3
import string
from datetime import timedelta
from typing import Any

import config
from catalog_tree import classify_service
from ui_theme import set_active_emojis


def generate_random_gift_code(prefix: str = "GIFT", length: int = 8) -> str:
    chars = string.ascii_uppercase + string.digits
    return f"{prefix}{''.join(random.choices(chars, k=length))}"


class Database:
    def __init__(self, path: str = config.DB_PATH) -> None:
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self.conn.execute("PRAGMA synchronous=NORMAL;")
        self._init_schema()

    def _init_schema(self) -> None:
        cur = self.conn.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT DEFAULT '',
                full_name TEXT DEFAULT '',
                balance REAL DEFAULT 0.0,
                total_paid_inr REAL DEFAULT 0.0,
                total_spent REAL DEFAULT 0.0,
                orders_count INTEGER DEFAULT 0,
                referrals INTEGER DEFAULT 0,
                referred_by INTEGER DEFAULT NULL,
                verified INTEGER DEFAULT 0,
                ref_rewarded INTEGER DEFAULT 0,
                banned INTEGER DEFAULT 0,
                seen_intro INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS admins (
                user_id INTEGER PRIMARY KEY,
                powers TEXT DEFAULT '[]',
                added_by INTEGER DEFAULT 0,
                added_at TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS fsub_targets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                target_type TEXT NOT NULL,
                visibility TEXT NOT NULL,
                title TEXT NOT NULL,
                chat_identifier TEXT NOT NULL,
                invite_url TEXT NOT NULL,
                added_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS promo_codes (
                code TEXT PRIMARY KEY,
                amount REAL NOT NULL,
                max_uses INTEGER NOT NULL,
                current_uses INTEGER DEFAULT 0,
                created_by INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS promo_claims (
                code TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                claimed_at TEXT NOT NULL,
                PRIMARY KEY (code, user_id)
            );

            CREATE TABLE IF NOT EXISTS services_cache (
                service_id INTEGER PRIMARY KEY,
                app_key TEXT NOT NULL DEFAULT 'other',
                sub_key TEXT NOT NULL DEFAULT 'general',
                category TEXT NOT NULL,
                name TEXT NOT NULL,
                provider_rate REAL NOT NULL,
                min_qty INTEGER NOT NULL,
                max_qty INTEGER NOT NULL,
                refill INTEGER DEFAULT 0,
                description TEXT DEFAULT '',
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS deposits (
                order_id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                amount REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                utr TEXT DEFAULT '',
                sender_name TEXT DEFAULT '',
                chat_id INTEGER DEFAULT 0,
                qr_msg_id INTEGER DEFAULT 0,
                status_msg_id INTEGER DEFAULT 0,
                created_at TEXT NOT NULL,
                paid_at TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_code TEXT UNIQUE NOT NULL,
                user_id INTEGER NOT NULL,
                service_id INTEGER NOT NULL,
                service_name TEXT NOT NULL,
                category TEXT NOT NULL,
                link TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                provider_cost REAL NOT NULL,
                charged_amount REAL NOT NULL,
                profit REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                waiting_period TEXT NOT NULL,
                admin_note TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS diamond_services (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                service_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                diamond_price REAL NOT NULL,
                active INTEGER DEFAULT 1,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS user_favorites (
                user_id INTEGER NOT NULL,
                service_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (user_id, service_id)
            );
            """
        )

        # Safe column migrations for upgrades from earlier databases
        migrations = [
            "ALTER TABLE users ADD COLUMN total_paid_inr REAL DEFAULT 0.0",
            "ALTER TABLE users ADD COLUMN orders_count INTEGER DEFAULT 0",
            "ALTER TABLE users ADD COLUMN referrals INTEGER DEFAULT 0",
            "ALTER TABLE users ADD COLUMN referred_by INTEGER DEFAULT NULL",
            "ALTER TABLE users ADD COLUMN verified INTEGER DEFAULT 0",
            "ALTER TABLE users ADD COLUMN ref_rewarded INTEGER DEFAULT 0",
            "ALTER TABLE users ADD COLUMN banned INTEGER DEFAULT 0",
            "ALTER TABLE users ADD COLUMN seen_intro INTEGER DEFAULT 0",
            "ALTER TABLE users ADD COLUMN diamonds REAL DEFAULT 0.0",
            "ALTER TABLE users ADD COLUMN last_checkin_date TEXT DEFAULT ''",
            "ALTER TABLE users ADD COLUMN checkin_streak INTEGER DEFAULT 0",
            "ALTER TABLE services_cache ADD COLUMN app_key TEXT NOT NULL DEFAULT 'other'",
            "ALTER TABLE services_cache ADD COLUMN sub_key TEXT NOT NULL DEFAULT 'general'",
            "ALTER TABLE deposits ADD COLUMN chat_id INTEGER DEFAULT 0",
            "ALTER TABLE deposits ADD COLUMN qr_msg_id INTEGER DEFAULT 0",
            "ALTER TABLE deposits ADD COLUMN status_msg_id INTEGER DEFAULT 0",
            "ALTER TABLE deposits ADD COLUMN coins_credited REAL DEFAULT 0.0",
            "ALTER TABLE deposits ADD COLUMN pay_type TEXT DEFAULT 'wallet'",
            "ALTER TABLE deposits ADD COLUMN meta_json TEXT DEFAULT ''",
            "ALTER TABLE deposits ADD COLUMN bonus_coins REAL DEFAULT 0.0",
            "ALTER TABLE orders ADD COLUMN refill_requested_at TEXT DEFAULT ''",
            "ALTER TABLE orders ADD COLUMN refill_eligible INTEGER DEFAULT 0",
            "ALTER TABLE orders ADD COLUMN charged_coins REAL DEFAULT 0.0",
            "ALTER TABLE orders ADD COLUMN payment_currency TEXT DEFAULT 'coins'",
            "ALTER TABLE orders ADD COLUMN charged_diamonds REAL DEFAULT 0.0",
            "ALTER TABLE orders ADD COLUMN log_msg_id INTEGER DEFAULT 0",
        ]
        for sql in migrations:
            try:
                cur.execute(sql)
            except Exception:
                pass

        defaults = {
            "super_owner_id": str(config.DEFAULT_SUPER_OWNER_ID),
            "owner_username": config.OWNER_USERNAME,
            "service_stopped": "0",
            "margin_percent": str(config.DEFAULT_MARGIN_PERCENT),
            "currency_multiplier": str(config.DEFAULT_CURRENCY_MULTIPLIER),
            "coins_per_inr": str(config.DEFAULT_COINS_PER_INR),
            "coin_name": config.DEFAULT_COIN_NAME,
            "fair_revalue_wallets": "1",
            "deposit_packs_json": json.dumps(config.QUICK_DEPOSIT_AMOUNTS),
            "deposit_bonus_tiers_json": json.dumps([{"min_inr": 500, "bonus_pct": 5.0}, {"min_inr": 1000, "bonus_pct": 10.0}]),
            "checkin_enabled": "1",
            "checkin_base_coins": "25.0",
            "checkin_streak_step": "10.0",
            "checkin_max_streak": "7",
            "flash_mode": "off",
            "flash_percent": "0.0",
            "flash_heading": "",
            "transfer_enabled": "1",
            "transfer_fee_pct": "2.0",
            "transfer_min_coins": "100.0",
            "user_gift_buy_enabled": "1",
            "waiting_period": config.DEFAULT_WAITING_PERIOD,
            "welcome_bonus": "0.0",
            "bonus_enabled": "0",
            "referral_enabled": "1",
            "ref_bonus": str(config.DEFAULT_REFERRAL_COINS),
            "ref_diamonds": "1.0",
            "vip_ref_target": "10",
            "vip_ref_discount_pct": "5.0",
            "vip_deposit_target": "1000.0",
            "vip_deposit_discount_pct": "8.0",
            "app_margins_json": "{}",
            "pinned_services_json": "[]",
            "hidden_services_json": "[]",
            "last_daily_report_date": "",
            "last_update_id": "0",
            "pending_update_chat_id": "0",
            "pending_update_msg_id": "0",
            "log_channel_id": "0",
            "log_channel_title": "Not Configured",
            "backup_channel_id": "0",
            "backup_channel_title": "Not Configured",
            "auto_backup_mins": "0",
            "brand_logo_enabled": "1",
            "start_intro_enabled": "1",
            "start_intro_emoji": "",
            "start_intro_sticker_id": "",
            "emojis_json": json.dumps({k: list(v) for k, v in config.DEFAULT_EMOJIS.items()}),
        }
        for key, value in defaults.items():
            cur.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (key, value))

        all_p = json.dumps([p[0] for p in config.ALL_ADMIN_POWERS])
        cur.execute(
            "INSERT OR IGNORE INTO admins (user_id, powers, added_by, added_at) VALUES (?, ?, ?, ?)",
            (config.DEFAULT_SUPER_OWNER_ID, all_p, config.DEFAULT_SUPER_OWNER_ID, config.full_date_ist()),
        )
        self.conn.commit()
        self._migrate_inr_to_coins_if_needed()
        self._upgrade_legacy_emojis_if_needed()
        self.reclassify_cached_services()
        self.get_emojis()

    def _migrate_inr_to_coins_if_needed(self) -> None:
        """One-time safe upgrade: convert legacy INR balances/orders/deposits to Coins without losing value."""
        if self.get_setting("economy_migrated_coins", "") == "1":
            return
        rate = self.get_coins_per_inr()
        cur = self.conn.cursor()
        legacy_users = cur.execute("SELECT COUNT(*) AS c FROM users WHERE balance > 0 OR total_spent > 0").fetchone()["c"]
        legacy_orders = cur.execute("SELECT COUNT(*) AS c FROM orders WHERE COALESCE(charged_coins, 0) = 0 AND charged_amount > 0").fetchone()["c"]
        legacy_deps = cur.execute("SELECT COUNT(*) AS c FROM deposits WHERE COALESCE(coins_credited, 0) = 0 AND amount > 0").fetchone()["c"]

        if legacy_users > 0 or legacy_orders > 0 or legacy_deps > 0:
            cur.execute("UPDATE users SET balance = ROUND(balance * ?, 2), total_spent = ROUND(total_spent * ?, 2)", (rate, rate))
            cur.execute("UPDATE orders SET charged_coins = ROUND(charged_amount * ?, 2) WHERE COALESCE(charged_coins, 0) = 0", (rate,))
            cur.execute("UPDATE deposits SET coins_credited = ROUND(amount * ?, 2) WHERE COALESCE(coins_credited, 0) = 0", (rate,))
            old_ref = self.get_float("ref_bonus", config.DEFAULT_REFERRAL_COINS)
            if 0 < old_ref < 5.0:
                cur.execute(
                    "INSERT INTO settings (key, value) VALUES ('ref_bonus', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (str(round(old_ref * rate, 2)),),
                )
        cur.execute(
            "INSERT INTO settings (key, value) VALUES ('economy_migrated_coins', '1') ON CONFLICT(key) DO UPDATE SET value = '1'"
        )
        self.conn.commit()

    def reclassify_cached_services(self) -> int:
        """Auto-classify any migrated v1 services_cache rows into App -> Sub-Service folders."""
        rows = self.conn.execute("SELECT service_id, category, name, app_key, sub_key FROM services_cache").fetchall()
        updated = 0
        for r in rows:
            app_k, sub_k = classify_service(str(r["category"]), str(r["name"]))
            if app_k != r["app_key"] or sub_k != r["sub_key"]:
                self.conn.execute(
                    "UPDATE services_cache SET app_key = ?, sub_key = ? WHERE service_id = ?",
                    (app_k, sub_k, int(r["service_id"])),
                )
                updated += 1
        if updated:
            self.conn.commit()
        return updated

    # ---------- Settings ----------
    def get_setting(self, key: str, default: str = "") -> str:
        row = self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row else default

    def get_int(self, key: str, default: int = 0) -> int:
        try:
            return int(float(self.get_setting(key, str(default))))
        except Exception:
            return default

    def get_float(self, key: str, default: float = 0.0) -> float:
        try:
            return float(self.get_setting(key, str(default)))
        except Exception:
            return default

    def set_setting(self, key: str, value: Any) -> None:
        self.conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value)),
        )
        self.conn.commit()

    def get_super_owner_id(self) -> int:
        return self.get_int("super_owner_id", config.DEFAULT_SUPER_OWNER_ID)

    def get_owner_username(self) -> str:
        return self.get_setting("owner_username", config.OWNER_USERNAME) or config.OWNER_USERNAME

    def is_service_stopped(self) -> bool:
        return self.get_int("service_stopped", 0) == 1

    def get_margin_percent(self) -> float:
        return max(0.0, self.get_float("margin_percent", config.DEFAULT_MARGIN_PERCENT))

    def get_app_margins(self) -> dict[str, float]:
        try:
            raw = json.loads(self.get_setting("app_margins_json", "{}"))
            return {str(k): max(0.0, float(v)) for k, v in raw.items()} if isinstance(raw, dict) else {}
        except Exception:
            return {}

    def set_app_margin(self, app_key: str, margin: float | None) -> None:
        margins = self.get_app_margins()
        if margin is None:
            margins.pop(app_key, None)
        else:
            margins[app_key] = round(max(0.0, float(margin)), 2)
        self.set_setting("app_margins_json", json.dumps(margins))

    def get_effective_margin(self, app_key: str | None = None) -> float:
        if app_key:
            margins = self.get_app_margins()
            if app_key in margins:
                return margins[app_key]
        return self.get_margin_percent()

    def get_pinned_services(self) -> list[int]:
        try:
            raw = json.loads(self.get_setting("pinned_services_json", "[]"))
            return [int(x) for x in raw] if isinstance(raw, list) else []
        except Exception:
            return []

    def toggle_pinned_service(self, service_id: int) -> bool:
        pinned = self.get_pinned_services()
        if service_id in pinned:
            pinned = [x for x in pinned if x != service_id]
            added = False
        else:
            pinned.append(service_id)
            added = True
        self.set_setting("pinned_services_json", json.dumps(pinned))
        return added

    def get_hidden_services(self) -> set[int]:
        try:
            raw = json.loads(self.get_setting("hidden_services_json", "[]"))
            return {int(x) for x in raw} if isinstance(raw, list) else set()
        except Exception:
            return set()

    def toggle_hidden_service(self, service_id: int) -> bool:
        hidden = self.get_hidden_services()
        if service_id in hidden:
            hidden.remove(service_id)
            is_hidden = False
        else:
            hidden.add(service_id)
            is_hidden = True
        self.set_setting("hidden_services_json", json.dumps(sorted(hidden)))
        return is_hidden

    def get_user_discount_info(self, user: dict[str, Any]) -> dict[str, Any]:
        ref_target = max(1, self.get_int("vip_ref_target", 10))
        ref_disc = max(0.0, self.get_float("vip_ref_discount_pct", 5.0))
        dep_target = max(1.0, self.get_float("vip_deposit_target", 1000.0))
        dep_disc = max(0.0, self.get_float("vip_deposit_discount_pct", 8.0))

        refs = int(user.get("referrals", 0))
        paid = float(user.get("total_paid_inr", 0.0))
        ref_unlocked = refs >= ref_target and ref_disc > 0
        dep_unlocked = paid >= dep_target and dep_disc > 0

        active_disc = 0.0
        tier = "Standard Member"
        if ref_unlocked and ref_disc >= active_disc:
            active_disc = ref_disc
            tier = f"VIP Referrer (-{config.fmt_num(ref_disc)}% OFF)"
        if dep_unlocked and dep_disc > active_disc:
            active_disc = dep_disc
            tier = f"Reseller Pro (-{config.fmt_num(dep_disc)}% OFF)"
        elif ref_unlocked and dep_unlocked:
            tier = f"VIP Reseller (-{config.fmt_num(active_disc)}% OFF)"

        flash = self.get_flash_offer()
        flash_disc = float(flash["percent"]) if flash["active"] and flash["mode"] == "order_discount" else 0.0
        total_disc = round(min(60.0, active_disc + flash_disc), 2)
        if flash_disc > 0:
            f_tag = flash["heading"] or "Flash Sale"
            tier = f"{tier} + {f_tag} (-{config.fmt_num(flash_disc)}%)" if active_disc > 0 else f"{f_tag} (-{config.fmt_num(flash_disc)}% OFF)"

        return {
            "discount_pct": total_disc,
            "base_discount_pct": round(min(50.0, active_disc), 2),
            "flash_discount_pct": round(flash_disc, 2),
            "flash_heading": flash["heading"],
            "tier_label": tier,
            "ref_unlocked": ref_unlocked,
            "deposit_unlocked": dep_unlocked,
            "ref_target": ref_target,
            "ref_disc": ref_disc,
            "dep_target": dep_target,
            "dep_disc": dep_disc,
        }

    def get_currency_multiplier(self) -> float:
        return max(0.01, self.get_float("currency_multiplier", config.DEFAULT_CURRENCY_MULTIPLIER))

    def get_coins_per_inr(self) -> float:
        return max(0.01, self.get_float("coins_per_inr", config.DEFAULT_COINS_PER_INR))

    def is_fair_revalue_enabled(self) -> bool:
        return self.get_int("fair_revalue_wallets", 1) == 1

    def update_coins_per_inr(self, new_rate: float, revalue_wallets: bool | None = None) -> dict[str, Any]:
        """Atomically update coins_per_inr and fairly revalue all user wallets to preserve exact INR value.

        - If Coin price increases (fewer coins per ₹100, new_rate < old_rate), wallet Coins decrease proportionally.
        - If Coin price decreases (more coins per ₹100, new_rate > old_rate), wallet Coins increase proportionally.
        - Pending unpaid UPI deposits are also synced to the new live rate.
        """
        old_rate = self.get_coins_per_inr()
        clean_rate = round(max(0.01, min(1000000.0, float(new_rate))), 4)
        do_revalue = self.is_fair_revalue_enabled() if revalue_wallets is None else bool(revalue_wallets)
        cur = self.conn.cursor()
        cur.execute(
            "INSERT INTO settings (key, value) VALUES ('coins_per_inr', ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (str(clean_rate),),
        )

        if abs(clean_rate - old_rate) < 1e-9:
            self.conn.commit()
            return {
                "changed": False,
                "revalued": False,
                "old_rate": old_rate,
                "new_rate": clean_rate,
                "ratio": 1.0,
                "direction": "unchanged",
                "users_revalued": 0,
                "pending_deposits_updated": 0,
                "old_total_coins": 0.0,
                "new_total_coins": 0.0,
                "preserved_inr": 0.0,
                "affected_users": [],
            }

        ratio = clean_rate / old_rate
        pending_rows = cur.execute(
            "SELECT order_id, amount FROM deposits WHERE status = 'pending' AND COALESCE(pay_type, 'wallet') = 'wallet'"
        ).fetchall()
        pending_deps_updated = 0
        for pr in pending_rows:
            brk = self.calculate_deposit_coins_breakdown(float(pr["amount"]), rate_override=clean_rate)
            cur.execute(
                "UPDATE deposits SET coins_credited = ?, bonus_coins = ? WHERE order_id = ?",
                (brk["total_coins"], brk["total_bonus_coins"], str(pr["order_id"])),
            )
            pending_deps_updated += 1

        affected_users: list[tuple[int, float, float]] = []
        old_total = 0.0
        new_total = 0.0
        if do_revalue:
            rows = cur.execute("SELECT user_id, balance FROM users WHERE balance > 0").fetchall()
            for r in rows:
                uid = int(r["user_id"])
                old_bal = float(r["balance"])
                new_bal = round(old_bal * ratio, 4)
                old_total += old_bal
                new_total += new_bal
                affected_users.append((uid, round(old_bal, 2), round(new_bal, 2)))
            cur.execute("UPDATE users SET balance = ROUND(balance * ?, 4) WHERE balance > 0", (ratio,))

        self.conn.commit()
        return {
            "changed": True,
            "revalued": do_revalue,
            "old_rate": old_rate,
            "new_rate": clean_rate,
            "ratio": ratio,
            "direction": "price_up" if clean_rate < old_rate else "price_down",
            "users_revalued": len(affected_users),
            "pending_deposits_updated": pending_deps_updated,
            "old_total_coins": round(old_total, 2),
            "new_total_coins": round(new_total, 2),
            "preserved_inr": round(old_total / old_rate, 2) if old_total > 0 else 0.0,
            "affected_users": affected_users,
        }

    def get_coin_name(self) -> str:
        return (self.get_setting("coin_name", config.DEFAULT_COIN_NAME) or "Coins").strip()

    def fmt_coins(self, val: float) -> str:
        return config.fmt_coins(val, self.get_coin_name())

    def fmt_diamonds(self, val: float) -> str:
        return f"{config.fmt_num(val)} 💎"

    def inr_to_coins(self, amount_inr: float) -> float:
        return round(max(0.0, float(amount_inr)) * self.get_coins_per_inr(), 2)

    def coins_to_inr(self, coins: float) -> float:
        return round(max(0.0, float(coins)) / self.get_coins_per_inr(), 2)

    # ---------- Deposit Bonus Tiers & Flash Sale Offer ----------
    def get_deposit_bonus_tiers(self) -> list[dict[str, float]]:
        try:
            raw = json.loads(self.get_setting("deposit_bonus_tiers_json", "[]"))
            if isinstance(raw, list):
                tiers = [
                    {"min_inr": round(float(t["min_inr"]), 2), "bonus_pct": round(float(t["bonus_pct"]), 2)}
                    for t in raw
                    if isinstance(t, dict) and float(t.get("min_inr", 0)) > 0 and float(t.get("bonus_pct", 0)) > 0
                ]
                return sorted(tiers, key=lambda x: x["min_inr"])
        except Exception:
            pass
        return []

    def upsert_deposit_bonus_tier(self, min_inr: float, bonus_pct: float) -> list[dict[str, float]]:
        m_val = round(max(1.0, float(min_inr)), 2)
        p_val = round(max(0.1, min(200.0, float(bonus_pct))), 2)
        tiers = [t for t in self.get_deposit_bonus_tiers() if abs(t["min_inr"] - m_val) > 1e-6]
        tiers.append({"min_inr": m_val, "bonus_pct": p_val})
        tiers.sort(key=lambda x: x["min_inr"])
        self.set_setting("deposit_bonus_tiers_json", json.dumps(tiers))
        return tiers

    def remove_deposit_bonus_tier(self, min_inr: float) -> list[dict[str, float]]:
        tiers = [t for t in self.get_deposit_bonus_tiers() if abs(t["min_inr"] - float(min_inr)) > 1e-6]
        self.set_setting("deposit_bonus_tiers_json", json.dumps(tiers))
        return tiers

    def clear_deposit_bonus_tiers(self) -> None:
        self.set_setting("deposit_bonus_tiers_json", "[]")

    def get_flash_offer(self) -> dict[str, Any]:
        mode = (self.get_setting("flash_mode", "off") or "off").strip().lower()
        pct = round(max(0.0, min(100.0, self.get_float("flash_percent", 0.0))), 2)
        heading = (self.get_setting("flash_heading", "") or "").strip()
        active = mode in ("deposit_bonus", "order_discount") and pct > 0
        return {"mode": mode if active else "off", "percent": pct if active else 0.0, "heading": heading, "active": active}

    def set_flash_offer(self, mode: str, percent: float, heading: str = "") -> dict[str, Any]:
        clean_mode = mode if mode in ("deposit_bonus", "order_discount") and float(percent) > 0 else "off"
        clean_pct = round(max(0.0, min(100.0, float(percent))), 2) if clean_mode != "off" else 0.0
        clean_head = (heading or "").strip()[:80] if clean_mode != "off" else ""
        self.set_setting("flash_mode", clean_mode)
        self.set_setting("flash_percent", clean_pct)
        self.set_setting("flash_heading", clean_head)
        return self.get_flash_offer()

    def calculate_deposit_coins_breakdown(self, amount_inr: float, rate_override: float | None = None) -> dict[str, Any]:
        amt = max(0.0, float(amount_inr))
        rate = max(0.01, float(rate_override)) if rate_override is not None else self.get_coins_per_inr()
        base_coins = round(amt * rate, 2)
        tier_pct = 0.0
        for t in self.get_deposit_bonus_tiers():
            if amt + 1e-9 >= t["min_inr"]:
                tier_pct = t["bonus_pct"]
        tier_bonus = round(base_coins * (tier_pct / 100.0), 2)
        flash = self.get_flash_offer()
        flash_pct = float(flash["percent"]) if flash["active"] and flash["mode"] == "deposit_bonus" else 0.0
        flash_bonus = round(base_coins * (flash_pct / 100.0), 2)
        total_bonus = round(tier_bonus + flash_bonus, 2)
        return {
            "base_coins": base_coins,
            "tier_pct": tier_pct,
            "tier_bonus_coins": tier_bonus,
            "flash_pct": flash_pct,
            "flash_bonus_coins": flash_bonus,
            "flash_heading": flash["heading"] if flash_pct > 0 else "",
            "total_bonus_coins": total_bonus,
            "total_coins": round(base_coins + total_bonus, 2),
        }

    # ---------- Daily Check-In Streak ----------
    def get_checkin_config(self) -> dict[str, Any]:
        return {
            "enabled": self.get_int("checkin_enabled", 1) == 1,
            "base_coins": round(max(0.0, self.get_float("checkin_base_coins", 25.0)), 2),
            "streak_step": round(max(0.0, self.get_float("checkin_streak_step", 10.0)), 2),
            "max_streak": max(1, min(30, self.get_int("checkin_max_streak", 7))),
        }

    def claim_daily_checkin(self, user_id: int) -> dict[str, Any]:
        cfg = self.get_checkin_config()
        if not cfg["enabled"]:
            return {"ok": False, "disabled": True}
        u = self.get_user(user_id)
        today = config.today_ist()
        yesterday = (config.now_ist() - timedelta(days=1)).strftime("%d-%m-%Y")
        last_d = str(u.get("last_checkin_date") or "")
        cur_streak = int(u.get("checkin_streak") or 0)
        if last_d == today:
            eff_next = min(cur_streak + 1, cfg["max_streak"])
            next_reward = round(cfg["base_coins"] + (eff_next - 1) * cfg["streak_step"], 2)
            return {"ok": False, "already_claimed": True, "streak": cur_streak, "max_streak": cfg["max_streak"], "next_reward": next_reward}
        new_streak = (cur_streak + 1) if last_d == yesterday else 1
        eff_day = min(new_streak, cfg["max_streak"])
        reward = round(cfg["base_coins"] + (eff_day - 1) * cfg["streak_step"], 2)
        next_eff = min(new_streak + 1, cfg["max_streak"])
        next_reward = round(cfg["base_coins"] + (next_eff - 1) * cfg["streak_step"], 2)
        self.conn.execute(
            "UPDATE users SET balance = ROUND(balance + ?, 4), last_checkin_date = ?, checkin_streak = ? WHERE user_id = ?",
            (reward, today, new_streak, user_id),
        )
        self.conn.commit()
        new_bal = float(self.get_user(user_id)["balance"])
        return {
            "ok": True,
            "reward": reward,
            "streak": new_streak,
            "max_streak": cfg["max_streak"],
            "next_reward": next_reward,
            "new_balance": new_bal,
        }

    # ---------- User-to-User Coin Transfer ----------
    def get_transfer_config(self) -> dict[str, Any]:
        return {
            "enabled": self.get_int("transfer_enabled", 1) == 1,
            "fee_pct": round(max(0.0, min(50.0, self.get_float("transfer_fee_pct", 2.0))), 2),
            "min_coins": round(max(1.0, self.get_float("transfer_min_coins", 100.0)), 2),
        }

    def transfer_coins(self, sender_id: int, receiver_id: int, amount_coins: float) -> dict[str, Any]:
        cfg = self.get_transfer_config()
        if not cfg["enabled"]:
            return {"ok": False, "error": "Coin transfers are currently disabled by Admin."}
        if sender_id == receiver_id:
            return {"ok": False, "error": "You cannot transfer coins to yourself."}
        amt = round(float(amount_coins), 2)
        if amt < cfg["min_coins"]:
            return {"ok": False, "error": f"Minimum transfer amount is {self.fmt_coins(cfg['min_coins'])}."}
        recv = self.conn.execute("SELECT user_id, username, full_name, balance FROM users WHERE user_id = ?", (receiver_id,)).fetchone()
        if not recv:
            return {"ok": False, "error": "Receiver has not started this bot yet."}
        fee = round(amt * (cfg["fee_pct"] / 100.0), 2)
        total_deduct = round(amt + fee, 2)
        cur = self.conn.cursor()
        sender = cur.execute("SELECT balance FROM users WHERE user_id = ?", (sender_id,)).fetchone()
        if not sender or round(float(sender["balance"]), 2) + 1e-6 < total_deduct:
            return {"ok": False, "error": f"Insufficient balance. Need {self.fmt_coins(total_deduct)} (includes {cfg['fee_pct']:g}% fee)."}
        cur.execute("UPDATE users SET balance = MAX(0.0, ROUND(balance - ?, 4)) WHERE user_id = ?", (total_deduct, sender_id))
        cur.execute("UPDATE users SET balance = ROUND(balance + ?, 4) WHERE user_id = ?", (amt, receiver_id))
        self.conn.commit()
        return {
            "ok": True,
            "amount": amt,
            "fee": fee,
            "fee_pct": cfg["fee_pct"],
            "total_deducted": total_deduct,
            "sender_balance": float(self.get_user(sender_id)["balance"]),
            "receiver_balance": float(self.get_user(receiver_id)["balance"]),
            "receiver": self.get_user(receiver_id),
        }

    # ---------- Diamonds & Exclusive Diamond Store ----------
    def adjust_diamonds(self, user_id: int, delta: float) -> float:
        self.conn.execute(
            "UPDATE users SET diamonds = MAX(0.0, ROUND(COALESCE(diamonds, 0) + ?, 2)) WHERE user_id = ?",
            (delta, user_id),
        )
        self.conn.commit()
        return float(self.get_user(user_id).get("diamonds", 0.0))

    def list_diamond_services(self, active_only: bool = True) -> list[dict[str, Any]]:
        if active_only:
            rows = self.conn.execute("SELECT * FROM diamond_services WHERE active = 1 ORDER BY diamond_price ASC, id ASC").fetchall()
        else:
            rows = self.conn.execute("SELECT * FROM diamond_services ORDER BY id DESC").fetchall()
        return [dict(r) for r in rows]

    def get_diamond_service(self, ds_id: int) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM diamond_services WHERE id = ?", (ds_id,)).fetchone()
        return dict(row) if row else None

    def add_diamond_service(self, service_id: int, title: str, quantity: int, diamond_price: float) -> int:
        cur = self.conn.cursor()
        cur.execute(
            "INSERT INTO diamond_services (service_id, title, quantity, diamond_price, active, created_at) VALUES (?, ?, ?, ?, 1, ?)",
            (int(service_id), title.strip()[:120], max(1, int(quantity)), round(max(0.1, float(diamond_price)), 2), config.full_date_ist()),
        )
        self.conn.commit()
        return int(cur.lastrowid or 1)

    def update_diamond_service(self, ds_id: int, quantity: int, diamond_price: float) -> None:
        self.conn.execute(
            "UPDATE diamond_services SET quantity = ?, diamond_price = ? WHERE id = ?",
            (max(1, int(quantity)), round(max(0.1, float(diamond_price)), 2), ds_id),
        )
        self.conn.commit()

    def delete_diamond_service(self, ds_id: int) -> None:
        self.conn.execute("DELETE FROM diamond_services WHERE id = ?", (ds_id,))
        self.conn.commit()

    # ---------- User Favorites ----------
    def toggle_favorite(self, user_id: int, service_id: int) -> bool:
        exists = self.conn.execute(
            "SELECT 1 FROM user_favorites WHERE user_id = ? AND service_id = ?", (user_id, service_id)
        ).fetchone()
        if exists:
            self.conn.execute("DELETE FROM user_favorites WHERE user_id = ? AND service_id = ?", (user_id, service_id))
            self.conn.commit()
            return False
        self.conn.execute(
            "INSERT OR IGNORE INTO user_favorites (user_id, service_id, created_at) VALUES (?, ?, ?)",
            (user_id, service_id, config.full_date_ist()),
        )
        self.conn.commit()
        return True

    def is_favorite(self, user_id: int, service_id: int) -> bool:
        return self.conn.execute(
            "SELECT 1 FROM user_favorites WHERE user_id = ? AND service_id = ?", (user_id, service_id)
        ).fetchone() is not None

    def list_user_favorites(self, user_id: int) -> list[dict[str, Any]]:
        hidden = self.get_hidden_services()
        rows = self.conn.execute(
            """
            SELECT s.* FROM user_favorites f
            JOIN services_cache s ON s.service_id = f.service_id
            WHERE f.user_id = ?
            ORDER BY f.rowid DESC
            """,
            (user_id,),
        ).fetchall()
        return [dict(r) for r in rows if int(r["service_id"]) not in hidden]

    def get_deposit_packs(self) -> list[int]:
        try:
            raw = json.loads(self.get_setting("deposit_packs_json", "[]"))
            packs = [int(x) for x in raw if int(x) >= int(config.MIN_DEPOSIT_INR)]
            if packs:
                return packs
        except Exception:
            pass
        return list(config.QUICK_DEPOSIT_AMOUNTS)

    def set_deposit_packs(self, packs: list[int]) -> None:
        clean = sorted({int(x) for x in packs if int(x) >= int(config.MIN_DEPOSIT_INR)})
        if clean:
            self.set_setting("deposit_packs_json", json.dumps(clean))

    def get_waiting_period(self) -> str:
        return self.get_setting("waiting_period", config.DEFAULT_WAITING_PERIOD)

    def _upgrade_legacy_emojis_if_needed(self) -> None:
        """Replace old unverified placeholder emoji IDs while keeping custom admin edits (including plain Unicode)."""
        raw = self.get_setting("emojis_json", "{}")
        migrated = self.get_setting("emojis_v2_migrated", "0") == "1"
        try:
            parsed = json.loads(raw)
        except Exception:
            parsed = {}
        if not isinstance(parsed, dict):
            parsed = {}
        changed = False
        for key, (def_id, def_fb) in config.DEFAULT_EMOJIS.items():
            cur = parsed.get(key)
            if not (isinstance(cur, list) and len(cur) == 2):
                parsed[key] = [def_id, def_fb]
                changed = True
            else:
                cur_id = str(cur[0] or "")
                if cur_id in config.LEGACY_UNVERIFIED_EMOJI_IDS or (not migrated and not cur_id):
                    parsed[key] = [def_id, str(cur[1] or def_fb)]
                    changed = True
        if changed:
            self.set_setting("emojis_json", json.dumps(parsed))
        if not migrated:
            self.set_setting("emojis_v2_migrated", "1")

    def get_emojis(self) -> dict[str, tuple[str, str]]:
        raw = self.get_setting("emojis_json", "{}")
        result = dict(config.DEFAULT_EMOJIS)
        try:
            parsed = json.loads(raw)
            for key, val in parsed.items():
                if isinstance(val, list) and len(val) == 2:
                    result[key] = (str(val[0]), str(val[1]))
        except Exception:
            pass
        set_active_emojis(result)
        return result

    def set_emoji_id(self, slot: str, emoji_id: str, fallback: str | None = None) -> None:
        emojis = self.get_emojis()
        _, cur_fb = emojis.get(slot, config.DEFAULT_EMOJIS.get(slot, ("", "✨")))
        emojis[slot] = (emoji_id, fallback if fallback is not None else cur_fb)
        self.set_setting("emojis_json", json.dumps({k: list(v) for k, v in emojis.items()}))
        set_active_emojis(emojis)

    def reset_emoji_slot(self, slot: str) -> tuple[str, str]:
        emojis = self.get_emojis()
        default_pair = config.DEFAULT_EMOJIS.get(slot, ("", "✨"))
        emojis[slot] = default_pair
        self.set_setting("emojis_json", json.dumps({k: list(v) for k, v in emojis.items()}))
        set_active_emojis(emojis)
        return default_pair

    def reset_all_emojis(self) -> dict[str, tuple[str, str]]:
        defaults = dict(config.DEFAULT_EMOJIS)
        self.set_setting("emojis_json", json.dumps({k: list(v) for k, v in defaults.items()}))
        set_active_emojis(defaults)
        return defaults

    # ---------- Admins & Split Powers ----------
    def is_super_owner(self, user_id: int) -> bool:
        return user_id == self.get_super_owner_id()

    def is_admin(self, user_id: int) -> bool:
        if self.is_super_owner(user_id):
            return True
        row = self.conn.execute("SELECT 1 FROM admins WHERE user_id = ?", (user_id,)).fetchone()
        return row is not None

    def get_admin_powers(self, user_id: int) -> list[str]:
        if self.is_super_owner(user_id):
            return [p[0] for p in config.ALL_ADMIN_POWERS]
        row = self.conn.execute("SELECT powers FROM admins WHERE user_id = ?", (user_id,)).fetchone()
        if not row:
            return []
        try:
            return list(json.loads(row["powers"] or "[]"))
        except Exception:
            return []

    def has_power(self, user_id: int, power_key: str) -> bool:
        if self.is_super_owner(user_id):
            return True
        powers = self.get_admin_powers(user_id)
        return power_key in powers or "all" in powers

    def list_admins(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM admins ORDER BY rowid ASC").fetchall()]

    def list_admin_ids(self, required_power: str | None = None) -> list[int]:
        ids = {self.get_super_owner_id()}
        for row in self.list_admins():
            uid = int(row["user_id"])
            if required_power is None or self.has_power(uid, required_power):
                ids.add(uid)
        return list(ids)

    def upsert_admin(self, user_id: int, powers: list[str], added_by: int) -> None:
        self.conn.execute(
            "INSERT INTO admins (user_id, powers, added_by, added_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET powers = excluded.powers",
            (user_id, json.dumps(powers), added_by, config.full_date_ist()),
        )
        self.conn.commit()

    def remove_admin(self, user_id: int) -> None:
        if self.is_super_owner(user_id):
            return
        self.conn.execute("DELETE FROM admins WHERE user_id = ?", (user_id,))
        self.conn.commit()

    # ---------- Users & Wallets ----------
    def upsert_user(self, user_id: int, username: str, full_name: str, referred_by: int | None = None) -> tuple[dict[str, Any], bool]:
        existing = self.conn.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,)).fetchone()
        is_new = existing is None
        if is_new:
            self.conn.execute(
                """
                INSERT INTO users (user_id, username, full_name, referred_by, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, username or "", full_name or "User", referred_by, config.full_date_ist()),
            )
        else:
            self.conn.execute(
                "UPDATE users SET username = ?, full_name = ? WHERE user_id = ?",
                (username or "", full_name or "User", user_id),
            )
        self.conn.commit()
        return self.get_user(user_id), is_new

    def get_user(self, user_id: int) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if row:
            return dict(row)
        return {
            "user_id": user_id,
            "username": "",
            "full_name": "User",
            "balance": 0.0,
            "total_paid_inr": 0.0,
            "total_spent": 0.0,
            "orders_count": 0,
            "referrals": 0,
            "referred_by": None,
            "verified": 0,
            "ref_rewarded": 0,
            "banned": 0,
            "seen_intro": 0,
            "created_at": "",
        }

    def find_user_by_query(self, query: str) -> dict[str, Any] | None:
        clean = (query or "").strip().lstrip("@")
        if not clean:
            return None
        if clean.isdigit():
            row = self.conn.execute("SELECT * FROM users WHERE user_id = ?", (int(clean),)).fetchone()
            return dict(row) if row else None
        row = self.conn.execute("SELECT * FROM users WHERE LOWER(username) = LOWER(?)", (clean,)).fetchone()
        return dict(row) if row else None

    def list_all_users(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM users ORDER BY total_paid_inr DESC, balance DESC").fetchall()]

    def list_all_user_ids(self) -> list[int]:
        return [int(r["user_id"]) for r in self.conn.execute("SELECT user_id FROM users").fetchall()]

    def adjust_balance(self, user_id: int, delta: float) -> float:
        self.conn.execute(
            "UPDATE users SET balance = MAX(0.0, ROUND(balance + ?, 2)) WHERE user_id = ?",
            (delta, user_id),
        )
        self.conn.commit()
        return float(self.get_user(user_id)["balance"])

    def toggle_ban(self, user_id: int) -> int:
        u = self.get_user(user_id)
        new_val = 0 if int(u.get("banned", 0)) == 1 else 1
        self.conn.execute("UPDATE users SET banned = ? WHERE user_id = ?", (new_val, user_id))
        self.conn.commit()
        return new_val

    def mark_user_verified_and_welcome(self, user_id: int) -> tuple[bool, float]:
        u = self.get_user(user_id)
        if int(u.get("verified", 0)) == 1:
            return False, 0.0
        give = self.get_int("bonus_enabled", 0) == 1 and int(u.get("orders_count", 0)) == 0 and float(u.get("balance", 0)) == 0.0
        bonus = self.get_float("welcome_bonus", 0.0) if give else 0.0
        self.conn.execute("UPDATE users SET verified = 1, balance = ROUND(balance + ?, 2) WHERE user_id = ?", (bonus, user_id))
        self.conn.commit()
        return True, bonus

    def grant_referral_if_eligible(self, user_id: int) -> dict[str, Any] | None:
        """Credit free Diamonds (💎) — NOT Coins — to the referrer upon verified join."""
        if self.get_int("referral_enabled", 1) != 1:
            return None
        u = self.get_user(user_id)
        ref_id = u.get("referred_by")
        if not ref_id or int(ref_id) == user_id or int(u.get("ref_rewarded", 0)) == 1:
            return None
        diamonds_award = round(max(0.0, self.get_float("ref_diamonds", 1.0)), 2)
        self.conn.execute("UPDATE users SET ref_rewarded = 1 WHERE user_id = ?", (user_id,))
        self.conn.execute(
            "UPDATE users SET diamonds = ROUND(COALESCE(diamonds, 0) + ?, 2), referrals = referrals + 1 WHERE user_id = ?",
            (diamonds_award, int(ref_id)),
        )
        self.conn.commit()
        ref_u = self.get_user(int(ref_id))
        vip_target = max(1, self.get_int("vip_ref_target", 10))
        vip_disc = max(0.0, self.get_float("vip_ref_discount_pct", 5.0))
        just_unlocked = int(ref_u["referrals"]) == vip_target and vip_disc > 0
        return {
            "referrer_id": int(ref_id),
            "diamonds": diamonds_award,
            "bonus": diamonds_award,
            "referrals": int(ref_u["referrals"]),
            "new_diamonds": float(ref_u.get("diamonds", 0.0)),
            "new_balance": float(ref_u["balance"]),
            "vip_target": vip_target,
            "just_unlocked_vip": just_unlocked,
            "vip_discount_pct": vip_disc,
        }

    def top_referrers(self, limit: int = 10) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT user_id, username, full_name, referrals FROM users WHERE referrals > 0 ORDER BY referrals DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    # ---------- F-Sub Targets ----------
    def list_fsub_targets(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM fsub_targets ORDER BY id ASC").fetchall()]

    def add_fsub_target(self, target_type: str, visibility: str, title: str, chat_ident: str, invite_url: str) -> None:
        self.conn.execute(
            "INSERT INTO fsub_targets (target_type, visibility, title, chat_identifier, invite_url, added_at) VALUES (?, ?, ?, ?, ?, ?)",
            (target_type, visibility, title, chat_ident, invite_url, config.full_date_ist()),
        )
        self.conn.commit()

    def remove_fsub_target(self, target_id: int) -> None:
        self.conn.execute("DELETE FROM fsub_targets WHERE id = ?", (target_id,))
        self.conn.commit()

    # ---------- Promo / Gift Codes ----------
    def create_promo(self, code: str, amount: float, max_uses: int, created_by: int) -> None:
        self.conn.execute(
            "REPLACE INTO promo_codes (code, amount, max_uses, current_uses, created_by, created_at) VALUES (?, ?, ?, 0, ?, ?)",
            (code.upper(), round(amount, 2), max(1, max_uses), created_by, config.full_date_ist()),
        )
        self.conn.commit()

    def list_promos(self, limit: int = 15) -> list[dict[str, Any]]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM promo_codes ORDER BY rowid DESC LIMIT ?", (limit,)).fetchall()]

    def get_promo(self, code: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM promo_codes WHERE code = ?", (code.upper(),)).fetchone()
        return dict(row) if row else None

    def delete_promo(self, code: str) -> None:
        self.conn.execute("DELETE FROM promo_codes WHERE code = ?", (code.upper(),))
        self.conn.execute("DELETE FROM promo_claims WHERE code = ?", (code.upper(),))
        self.conn.commit()

    def buy_gift_code_from_wallet(self, user_id: int, coins_per_user: float, max_users: int) -> dict[str, Any]:
        """Allow any regular user to buy a shareable Promo/Gift Code using their Coin wallet."""
        if self.get_int("user_gift_buy_enabled", 1) != 1:
            return {"ok": False, "error": "Gift code purchases are currently paused by Admin."}
        per_u = round(max(1.0, float(coins_per_user)), 2)
        uses = max(1, min(500, int(max_users)))
        total_cost = round(per_u * uses, 2)
        cur = self.conn.cursor()
        row = cur.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if not row or round(float(row["balance"]), 2) + 1e-6 < total_cost:
            return {"ok": False, "error": f"Insufficient balance. Need {self.fmt_coins(total_cost)}."}
        code = generate_random_gift_code("GIFT", 8)
        while cur.execute("SELECT 1 FROM promo_codes WHERE code = ?", (code,)).fetchone():
            code = generate_random_gift_code("GIFT", 8)
        cur.execute("UPDATE users SET balance = MAX(0.0, ROUND(balance - ?, 4)) WHERE user_id = ?", (total_cost, user_id))
        cur.execute(
            "INSERT INTO promo_codes (code, amount, max_uses, current_uses, created_by, created_at) VALUES (?, ?, ?, 0, ?, ?)",
            (code, per_u, uses, user_id, config.full_date_ist()),
        )
        self.conn.commit()
        return {
            "ok": True,
            "code": code,
            "coins_per_user": per_u,
            "max_users": uses,
            "total_cost": total_cost,
            "new_balance": float(self.get_user(user_id)["balance"]),
        }

    def claim_promo(self, code: str, user_id: int) -> tuple[bool, str, float]:
        clean = (code or "").strip().upper()
        promo = self.get_promo(clean)
        if not promo or int(promo["current_uses"]) >= int(promo["max_uses"]):
            return False, "Invalid or expired promo code.", 0.0
        already = self.conn.execute(
            "SELECT 1 FROM promo_claims WHERE code = ? AND user_id = ?", (clean, user_id)
        ).fetchone()
        if already:
            return False, "You have already claimed this code.", 0.0
        amt = float(promo["amount"])
        self.conn.execute(
            "INSERT INTO promo_claims (code, user_id, claimed_at) VALUES (?, ?, ?)",
            (clean, user_id, config.full_date_ist()),
        )
        self.conn.execute("UPDATE promo_codes SET current_uses = current_uses + 1 WHERE code = ?", (clean,))
        self.conn.execute("UPDATE users SET balance = ROUND(balance + ?, 2) WHERE user_id = ?", (amt, user_id))
        self.conn.commit()
        return True, clean, amt

    # ---------- Services Cache (Read-Only + App/Sub-Service Tree) ----------
    def replace_services(self, items: list[dict[str, Any]]) -> int:
        now = config.full_date_ist()
        cur = self.conn.cursor()
        cur.execute("DELETE FROM services_cache")
        count = 0
        for item in items:
            try:
                cat = str(item.get("category", "General")).strip()
                name = str(item.get("name", "Service")).strip()
                app_key, sub_key = classify_service(cat, name)
                cur.execute(
                    """
                    INSERT OR REPLACE INTO services_cache
                    (service_id, app_key, sub_key, category, name, provider_rate, min_qty, max_qty, refill, description, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        int(item["service"]),
                        app_key,
                        sub_key,
                        cat,
                        name,
                        float(item.get("rate", 0)),
                        int(item.get("min", 10)),
                        int(item.get("max", 100000)),
                        1 if item.get("refill") else 0,
                        str(item.get("description", "")).strip(),
                        now,
                    ),
                )
                count += 1
            except Exception:
                continue
        self.conn.commit()
        return count

    def get_app_counts(self) -> dict[str, int]:
        hidden = self.get_hidden_services()
        rows = self.conn.execute("SELECT service_id, app_key FROM services_cache").fetchall()
        counts: dict[str, int] = {}
        for r in rows:
            if int(r["service_id"]) in hidden:
                continue
            k = str(r["app_key"])
            counts[k] = counts.get(k, 0) + 1
        return counts

    def get_subservice_counts(self, app_key: str) -> dict[str, int]:
        hidden = self.get_hidden_services()
        rows = self.conn.execute(
            "SELECT service_id, sub_key FROM services_cache WHERE app_key = ?",
            (app_key,),
        ).fetchall()
        counts: dict[str, int] = {}
        for r in rows:
            if int(r["service_id"]) in hidden:
                continue
            k = str(r["sub_key"])
            counts[k] = counts.get(k, 0) + 1
        return counts

    def list_services_by_app_sub(self, app_key: str, sub_key: str) -> list[dict[str, Any]]:
        hidden = self.get_hidden_services()
        rows = self.conn.execute(
            "SELECT * FROM services_cache WHERE app_key = ? AND sub_key = ? ORDER BY provider_rate ASC",
            (app_key, sub_key),
        ).fetchall()
        return [dict(r) for r in rows if int(r["service_id"]) not in hidden]

    def list_best_seller_services(self, limit: int = 8) -> list[dict[str, Any]]:
        hidden = self.get_hidden_services()
        pinned = [sid for sid in self.get_pinned_services() if sid not in hidden]
        results: list[dict[str, Any]] = []
        for sid in pinned:
            svc = self.get_service(sid)
            if svc:
                results.append(svc)
            if len(results) >= limit:
                return results
        if results:
            return results
        # Smart fallback if admin hasn't pinned custom Best Sellers yet
        rows = self.conn.execute(
            "SELECT * FROM services_cache WHERE app_key IN ('telegram', 'instagram', 'youtube', 'facebook', 'whatsapp') ORDER BY refill DESC, provider_rate ASC LIMIT 40"
        ).fetchall()
        seen_apps: dict[str, int] = {}
        for r in rows:
            d = dict(r)
            if int(d["service_id"]) in hidden:
                continue
            ak = str(d["app_key"])
            if seen_apps.get(ak, 0) >= 2:
                continue
            seen_apps[ak] = seen_apps.get(ak, 0) + 1
            results.append(d)
            if len(results) >= limit:
                break
        return results

    def search_services(self, query: str, limit: int = 12) -> list[dict[str, Any]]:
        hidden = self.get_hidden_services()
        q = f"%{query.strip()}%"
        rows = self.conn.execute(
            """
            SELECT * FROM services_cache
            WHERE name LIKE ? OR category LIKE ? OR CAST(service_id AS TEXT) = ?
            ORDER BY provider_rate ASC
            LIMIT ?
            """,
            (q, q, query.strip(), limit * 2),
        ).fetchall()
        out = [dict(r) for r in rows if int(r["service_id"]) not in hidden]
        return out[:limit]

    def get_service(self, service_id: int) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM services_cache WHERE service_id = ?", (service_id,)).fetchone()
        return dict(row) if row else None

    def count_services(self) -> int:
        hidden = self.get_hidden_services()
        row = self.conn.execute("SELECT COUNT(*) AS c FROM services_cache").fetchone()
        total = int(row["c"]) if row else 0
        return max(0, total - len(hidden))

    # ---------- FamGateway Deposits (Wallet + User Gift Cards + Tier/Flash Bonuses) ----------
    def create_deposit(
        self,
        order_id: str,
        user_id: int,
        amount: float,
        chat_id: int = 0,
        qr_msg_id: int = 0,
        status_msg_id: int = 0,
        coins_credited: float | None = None,
        pay_type: str = "wallet",
        meta_json: str = "",
        bonus_coins: float = 0.0,
    ) -> float:
        if coins_credited is not None:
            coins = round(float(coins_credited), 2)
            b_coins = round(float(bonus_coins), 2)
        elif pay_type == "wallet":
            brk = self.calculate_deposit_coins_breakdown(amount)
            coins = brk["total_coins"]
            b_coins = brk["total_bonus_coins"]
        else:
            coins = self.inr_to_coins(amount)
            b_coins = 0.0
        self.conn.execute(
            """
            INSERT OR REPLACE INTO deposits
            (order_id, user_id, amount, coins_credited, bonus_coins, pay_type, meta_json, status, chat_id, qr_msg_id, status_msg_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?)
            """,
            (order_id, user_id, round(amount, 2), coins, b_coins, pay_type, meta_json, chat_id, qr_msg_id, status_msg_id, config.full_date_ist()),
        )
        self.conn.commit()
        return coins

    def get_deposit(self, order_id: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM deposits WHERE order_id = ?", (order_id,)).fetchone()
        return dict(row) if row else None

    def list_pending_deposits(self, limit: int = 10) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM deposits WHERE status = 'pending' ORDER BY rowid DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]

    def list_user_deposits(self, user_id: int, limit: int = 8) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM deposits WHERE user_id = ? ORDER BY rowid DESC LIMIT ?", (user_id, limit)
        ).fetchall()
        return [dict(r) for r in rows]

    def mark_deposit_paid(self, order_id: str, utr: str, sender_name: str) -> dict[str, Any] | None:
        cur = self.conn.cursor()
        row = cur.execute("SELECT * FROM deposits WHERE order_id = ? AND status = 'pending'", (order_id,)).fetchone()
        if not row:
            return None
        amount = float(row["amount"])
        pay_type = str(row["pay_type"] or "wallet")
        meta: dict[str, Any] = {}
        try:
            if row["meta_json"]:
                meta = json.loads(str(row["meta_json"]))
        except Exception:
            meta = {}
        coins = float(row["coins_credited"] or 0.0)
        bonus_coins = float(row["bonus_coins"] or 0.0)
        if coins <= 0:
            brk = self.calculate_deposit_coins_breakdown(amount) if pay_type == "wallet" else {"total_coins": self.inr_to_coins(amount), "total_bonus_coins": 0.0}
            coins = brk["total_coins"]
            bonus_coins = brk["total_bonus_coins"]
        user_id = int(row["user_id"])
        cur.execute(
            "UPDATE deposits SET status = 'success', coins_credited = ?, bonus_coins = ?, utr = ?, sender_name = ?, paid_at = ? WHERE order_id = ? AND status = 'pending'",
            (coins, bonus_coins, utr or "", sender_name or "", config.full_date_ist(), order_id),
        )
        if cur.rowcount == 0:
            self.conn.rollback()
            return None

        gift_code = ""
        if pay_type == "giftcard":
            per_u = round(max(1.0, float(meta.get("coins_per_user", coins))), 2)
            max_u = max(1, int(meta.get("max_users", 1)))
            gift_code = generate_random_gift_code("GIFT", 8)
            while cur.execute("SELECT 1 FROM promo_codes WHERE code = ?", (gift_code,)).fetchone():
                gift_code = generate_random_gift_code("GIFT", 8)
            cur.execute(
                "INSERT INTO promo_codes (code, amount, max_uses, current_uses, created_by, created_at) VALUES (?, ?, ?, 0, ?, ?)",
                (gift_code, per_u, max_u, user_id, config.full_date_ist()),
            )
            cur.execute(
                "UPDATE users SET total_paid_inr = ROUND(total_paid_inr + ?, 2) WHERE user_id = ?",
                (amount, user_id),
            )
        else:
            cur.execute(
                "UPDATE users SET balance = ROUND(balance + ?, 4), total_paid_inr = ROUND(total_paid_inr + ?, 2) WHERE user_id = ?",
                (coins, amount, user_id),
            )
        self.conn.commit()
        user = self.get_user(user_id)
        return {
            "order_id": order_id,
            "user_id": user_id,
            "user_name": user["full_name"] or user["username"] or "User",
            "amount": amount,
            "coins_credited": coins,
            "bonus_coins": bonus_coins,
            "pay_type": pay_type,
            "gift_code": gift_code,
            "gift_meta": meta,
            "utr": utr,
            "sender_name": sender_name,
            "new_balance": float(user["balance"]),
            "chat_id": int(row["chat_id"] or user_id),
            "qr_msg_id": int(row["qr_msg_id"] or 0),
            "status_msg_id": int(row["status_msg_id"] or 0),
        }

    def mark_deposit_status(self, order_id: str, status: str) -> None:
        self.conn.execute("UPDATE deposits SET status = ? WHERE order_id = ? AND status = 'pending'", (status, order_id))
        self.conn.commit()

    # ---------- Manual Fulfillment Orders (NO SMM API Execution) ----------
    def create_manual_order(
        self,
        user_id: int,
        service: dict[str, Any],
        link: str,
        quantity: int,
        provider_cost: float,
        charged_amount: float,
        waiting_period: str,
        charged_coins: float | None = None,
    ) -> dict[str, Any] | None:
        coins_to_deduct = round(float(charged_coins), 2) if charged_coins is not None else self.inr_to_coins(charged_amount)
        cur = self.conn.cursor()
        user = cur.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if not user or round(float(user["balance"]), 2) + 1e-6 < round(coins_to_deduct, 2):
            return None

        now = config.full_date_ist()
        profit = round(charged_amount - provider_cost, 2)
        cur.execute(
            "UPDATE users SET balance = MAX(0.0, ROUND(balance - ?, 4)), total_spent = ROUND(total_spent + ?, 2), orders_count = orders_count + 1 WHERE user_id = ?",
            (coins_to_deduct, coins_to_deduct, user_id),
        )
        temp_code = f"TMP-{user_id}-{int(config.now_ist().timestamp())}"
        cur.execute(
            """
            INSERT INTO orders
            (order_code, user_id, service_id, service_name, category, link, quantity,
             provider_cost, charged_amount, charged_coins, profit, status, waiting_period, refill_eligible, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?)
            """,
            (
                temp_code,
                user_id,
                int(service["service_id"]),
                str(service["name"]),
                str(service["category"]),
                link,
                quantity,
                round(provider_cost, 2),
                round(charged_amount, 2),
                coins_to_deduct,
                profit,
                waiting_period,
                1 if service.get("refill") else 0,
                now,
                now,
            ),
        )
        order_pk = int(cur.lastrowid or 1)
        order_code = f"SV{10000 + order_pk}"
        cur.execute("UPDATE orders SET order_code = ? WHERE id = ?", (order_code, order_pk))
        self.conn.commit()
        return self.get_order_by_code(order_code)

    def create_diamond_order(
        self,
        user_id: int,
        ds_item: dict[str, Any],
        link: str,
        waiting_period: str,
    ) -> dict[str, Any] | None:
        """Deduct FREE Diamonds (never Coins) for an Admin-curated Diamond Store service."""
        d_cost = round(float(ds_item["diamond_price"]), 2)
        cur = self.conn.cursor()
        user = cur.execute("SELECT COALESCE(diamonds, 0) AS d FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if not user or round(float(user["d"]), 2) + 1e-6 < d_cost:
            return None
        now = config.full_date_ist()
        cur.execute(
            "UPDATE users SET diamonds = MAX(0.0, ROUND(COALESCE(diamonds, 0) - ?, 2)), orders_count = orders_count + 1 WHERE user_id = ?",
            (d_cost, user_id),
        )
        temp_code = f"TMPD-{user_id}-{int(config.now_ist().timestamp())}"
        cur.execute(
            """
            INSERT INTO orders
            (order_code, user_id, service_id, service_name, category, link, quantity,
             provider_cost, charged_amount, charged_coins, payment_currency, charged_diamonds, profit, status, waiting_period, refill_eligible, created_at, updated_at)
            VALUES (?, ?, ?, ?, 'Diamond Store 💎', ?, ?, 0.0, 0.0, 0.0, 'diamonds', ?, 0.0, 'pending', ?, 0, ?, ?)
            """,
            (
                temp_code,
                user_id,
                int(ds_item["service_id"]),
                str(ds_item["title"]),
                link,
                int(ds_item["quantity"]),
                d_cost,
                waiting_period,
                now,
                now,
            ),
        )
        order_pk = int(cur.lastrowid or 1)
        order_code = f"SV{10000 + order_pk}"
        cur.execute("UPDATE orders SET order_code = ? WHERE id = ?", (order_code, order_pk))
        self.conn.commit()
        return self.get_order_by_code(order_code)

    def set_order_log_msg_id(self, order_code: str, log_msg_id: int) -> None:
        self.conn.execute("UPDATE orders SET log_msg_id = ? WHERE order_code = ?", (int(log_msg_id), order_code))
        self.conn.commit()

    def get_order_by_code(self, order_code: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM orders WHERE order_code = ?", (order_code,)).fetchone()
        return dict(row) if row else None

    def list_user_orders(self, user_id: int, limit: int = 8) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT ?", (user_id, limit)
        ).fetchall()
        return [dict(r) for r in rows]

    def list_pending_orders(self, limit: int = 12) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM orders WHERE status IN ('pending', 'processing') ORDER BY id ASC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]

    def update_order_status(self, order_code: str, new_status: str) -> dict[str, Any] | None:
        order = self.get_order_by_code(order_code)
        if not order or order["status"] in ("completed", "refunded"):
            return order
        cur = self.conn.cursor()
        cur.execute(
            "UPDATE orders SET status = ?, updated_at = ? WHERE order_code = ?",
            (new_status, config.full_date_ist(), order_code),
        )
        refund_coins_out = 0.0
        refund_diamonds_out = 0.0
        if new_status == "refunded":
            if str(order.get("payment_currency") or "coins") == "diamonds":
                refund_diamonds_out = round(float(order.get("charged_diamonds") or 0.0), 2)
                if refund_diamonds_out > 0:
                    cur.execute(
                        "UPDATE users SET diamonds = ROUND(COALESCE(diamonds, 0) + ?, 2) WHERE user_id = ?",
                        (refund_diamonds_out, int(order["user_id"])),
                    )
            else:
                charged_inr = float(order.get("charged_amount") or 0.0)
                if self.is_fair_revalue_enabled() and charged_inr > 0:
                    refund_coins = self.inr_to_coins(charged_inr)
                else:
                    refund_coins = float(order.get("charged_coins") or 0.0)
                    if refund_coins <= 0:
                        refund_coins = self.inr_to_coins(charged_inr)
                refund_coins_out = refund_coins
                cur.execute(
                    "UPDATE users SET balance = ROUND(balance + ?, 4) WHERE user_id = ?",
                    (refund_coins, int(order["user_id"])),
                )
        self.conn.commit()
        updated = self.get_order_by_code(order_code)
        if updated and new_status == "refunded":
            updated["refunded_coins"] = refund_coins_out
            updated["refunded_diamonds"] = refund_diamonds_out
        return updated

    def mark_order_refill_requested(self, order_code: str) -> dict[str, Any] | None:
        now = config.full_date_ist()
        self.conn.execute(
            "UPDATE orders SET refill_requested_at = ?, updated_at = ? WHERE order_code = ?",
            (now, now, order_code),
        )
        self.conn.commit()
        return self.get_order_by_code(order_code)

    def get_order(self, order_code: str) -> dict[str, Any] | None:
        return self.get_order_by_code(order_code)

    def mark_order_refill_done(self, order_code: str) -> dict[str, Any] | None:
        now = config.full_date_ist()
        self.conn.execute(
            "UPDATE orders SET refill_requested_at = 'DONE', admin_note = ?, updated_at = ? WHERE order_code = ?",
            (f"Refilled {now}", now, order_code),
        )
        self.conn.commit()
        return self.get_order_by_code(order_code)

    def get_daily_report_stats(self, date_prefix: str | None = None) -> dict[str, Any]:
        prefix = date_prefix or config.today_ist()
        new_users = self.conn.execute("SELECT COUNT(*) AS c FROM users WHERE created_at LIKE ?", (f"{prefix}%",)).fetchone()["c"]
        dep_today = self.conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS c FROM deposits WHERE status = 'success' AND created_at LIKE ?",
            (f"{prefix}%",),
        ).fetchone()
        ord_placed = self.conn.execute(
            "SELECT COUNT(*) AS c, COALESCE(SUM(charged_amount), 0) AS charged, COALESCE(SUM(provider_cost), 0) AS cost, COALESCE(SUM(profit), 0) AS prof FROM orders WHERE created_at LIKE ? AND status != 'refunded'",
            (f"{prefix}%",),
        ).fetchone()
        ord_comp = self.conn.execute(
            "SELECT COUNT(*) AS c, COALESCE(SUM(profit), 0) AS prof FROM orders WHERE status = 'completed' AND updated_at LIKE ?",
            (f"{prefix}%",),
        ).fetchone()
        pending_now = self.conn.execute("SELECT COUNT(*) AS c FROM orders WHERE status IN ('pending', 'processing')").fetchone()["c"]
        return {
            "date": prefix,
            "new_users": int(new_users),
            "deposits_inr": round(float(dep_today["total"]), 2),
            "deposits_count": int(dep_today["c"]),
            "orders_total": int(ord_placed["c"]),
            "orders_completed": int(ord_comp["c"]),
            "revenue": round(float(ord_placed["charged"]), 2),
            "provider_cost": round(float(ord_placed["cost"]), 2),
            "profit": round(float(ord_placed["prof"]), 2),
            "pending_queue": int(pending_now),
        }

    def get_admin_stats(self) -> dict[str, Any]:
        today_prefix = config.now_ist().strftime("%d-%m-%Y")
        users_count = self.conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
        banned_count = self.conn.execute("SELECT COUNT(*) AS c FROM users WHERE banned = 1").fetchone()["c"]
        pending_orders = self.conn.execute("SELECT COUNT(*) AS c FROM orders WHERE status IN ('pending', 'processing')").fetchone()["c"]
        pending_upi = self.conn.execute("SELECT COUNT(*) AS c FROM deposits WHERE status = 'pending'").fetchone()["c"]
        completed = self.conn.execute(
            "SELECT COUNT(*) AS c, COALESCE(SUM(charged_amount), 0) AS rev, COALESCE(SUM(profit), 0) AS prof FROM orders WHERE status = 'completed'"
        ).fetchone()
        today_orders = self.conn.execute("SELECT COUNT(*) AS c FROM orders WHERE created_at LIKE ?", (f"{today_prefix}%",)).fetchone()["c"]
        deposits_all = self.conn.execute("SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS c FROM deposits WHERE status = 'success'").fetchone()
        deposits_today = self.conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total, COUNT(*) AS c FROM deposits WHERE status = 'success' AND created_at LIKE ?",
            (f"{today_prefix}%",),
        ).fetchone()
        wallets = float(self.conn.execute("SELECT COALESCE(SUM(balance), 0) AS bal FROM users").fetchone()["bal"])
        return {
            "users": int(users_count),
            "banned": int(banned_count),
            "pending_orders": int(pending_orders),
            "pending_upi": int(pending_upi),
            "completed_orders": int(completed["c"]),
            "today_orders": int(today_orders),
            "revenue": round(float(completed["rev"]), 2),
            "profit": round(float(completed["prof"]), 2),
            "deposits_all": round(float(deposits_all["total"]), 2),
            "deposits_all_count": int(deposits_all["c"]),
            "deposits_today": round(float(deposits_today["total"]), 2),
            "deposits_today_count": int(deposits_today["c"]),
            "wallets_total": round(wallets, 2),
            "wallets_total_inr": self.coins_to_inr(wallets),
            "services": self.count_services(),
        }
`;

  const smmSyncPy = `"""Read-Only SMMVault service catalog fetcher and dynamic margin + VIP discount + Coins calculator.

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
`;

  const paymentPy = `"""FamGateway Zero-Fee Automated UPI Payment client with local QR rendering & live progress polling."""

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
`;

  const receiptGenPy = `"""Official Verified PNG Photo Receipt + A4 PDF Invoice Generator (Pillow + QR Verification)."""

from __future__ import annotations

import io
import os
import qrcode
from PIL import Image, ImageDraw, ImageFont

import config


def _receipt_safe_text(val: object, max_len: int = 30) -> str:
    s = "" if val is None else str(val)
    s = s.replace("•", "-").replace("—", "-").replace("–", "-")
    cleaned = "".join(ch if (0x20 <= ord(ch) <= 0x7E) else " " for ch in s)
    cleaned = " ".join(cleaned.split()).strip()
    return (cleaned or "Telegram User")[:max_len]


def _resolve_ttf_path(bold: bool = False) -> str | None:
    priority = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
    ]
    for fp in priority:
        if os.path.exists(fp):
            return fp
    for sdir in ("/usr/share/fonts", "/usr/local/share/fonts"):
        if not os.path.isdir(sdir):
            continue
        for root, _, files in os.walk(sdir):
            for fn in sorted(files):
                low = fn.lower()
                if not (low.endswith(".ttf") or low.endswith(".otf")):
                    continue
                if any(skip in low for skip in ("emoji", "symbol", "dingbat", "math")):
                    continue
                is_b = "bold" in low or "bd" in low
                if bold == is_b and "italic" not in low:
                    return os.path.join(root, fn)
    return None


def generate_receipt_files(
    order_id: str,
    user_id: int,
    user_name: str,
    amount_inr: float,
    utr: str,
    new_balance: float,
    owner_username: str,
    super_owner_id: int,
    logo_enabled: bool = True,
    bot_title: str = config.BOT_NAME,
    coins_credited: float = 0.0,
    coin_name: str = config.DEFAULT_COIN_NAME,
    coins_per_inr: float = config.DEFAULT_COINS_PER_INR,
) -> tuple[bytes, bytes]:
    """Generate crisp verified PNG receipt and matching PDF invoice bytes."""
    W, H = 900, 1180
    img = Image.new("RGB", (W, H), "#0b0f19")
    draw = ImageDraw.Draw(img)

    reg_ttf = _resolve_ttf_path(False)
    bold_ttf = _resolve_ttf_path(True) or reg_ttf

    def load_f(size: int, bold: bool = False):
        fp = bold_ttf if bold else reg_ttf
        if fp:
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                pass
        try:
            return ImageFont.load_default(size=size)
        except TypeError:
            return ImageFont.load_default()

    f_title = load_f(34, True)
    f_sub = load_f(19, False)
    f_sec = load_f(22, True)
    f_lbl = load_f(22, False)
    f_val = load_f(23, True)
    f_big = load_f(44, True)
    f_foot = load_f(17, False)

    credits_val = coins_credited if coins_credited > 0 else round(amount_inr * max(0.01, coins_per_inr), 2)
    safe_coin = _receipt_safe_text(coin_name, 14)

    # Outer frame & top header banner
    draw.rounded_rectangle([35, 35, W - 35, H - 35], radius=28, fill="#131b2e", outline="#2563eb", width=3)
    draw.rounded_rectangle([38, 38, W - 38, 210], radius=26, fill="#1e3a8a")

    draw.text((75, 68), _receipt_safe_text(f"FAMGATEWAY x {bot_title.upper()}", 30), fill="#ffffff", font=f_title)
    draw.text((75, 118), "OFFICIAL VERIFIED UPI CREDIT RECEIPT (PNG / PDF)", fill="#93c5fd", font=f_sub)
    draw.text((75, 152), "MSME Govt. of India Reg: UDYAM-BR-28-0050000", fill="#bfdbfe", font=f_foot)

    # Optional circular Brand Logo uploaded from Admin Panel
    if logo_enabled and os.path.exists(config.BRAND_LOGO_PATH):
        try:
            logo_raw = Image.open(config.BRAND_LOGO_PATH).convert("RGBA").resize((126, 126), Image.Resampling.LANCZOS)
            mask = Image.new("L", (126, 126), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, 126, 126), fill=255)
            lx, ly = W - 200, 60
            draw.ellipse((lx - 4, ly - 4, lx + 130, ly + 130), fill="#38bdf8")
            img.paste(logo_raw, (lx, ly), mask)
        except Exception:
            pass

    # Verified Emerald Amount + Coins Box
    draw.rounded_rectangle([75, 240, W - 75, 395], radius=20, fill="#064e3b", outline="#10b981", width=2)
    draw.text((105, 258), "PAYMENT STATUS: VERIFIED & CREDITED", fill="#34d399", font=f_sec)
    draw.text((105, 302), f"+{config.fmt_coins(credits_val, safe_coin)}", fill="#ffffff", font=f_big)
    draw.text((W - 355, 300), f"Paid: INR {config.fmt_num(amount_inr)}/-", fill="#6ee7b7", font=f_sec)
    draw.text((W - 355, 336), f"Wallet: {config.fmt_coins(new_balance, safe_coin)}", fill="#a7f3d0", font=f_sub)

    # Invoice verification QR
    qr = qrcode.QRCode(box_size=4, border=2)
    qr.add_data(f"https://famgateway.in/transaction-details.php?id={order_id}&utr={utr}")
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="#0b0f19", back_color="#ffffff").convert("RGB").resize((135, 135))

    rows = [
        ("Receipt / Order ID", _receipt_safe_text(order_id, 30)),
        ("Bank UPI UTR No.", _receipt_safe_text(utr or "VERIFIED_INSTANT", 30)),
        ("Date & Time (IST)", _receipt_safe_text(config.full_date_ist(), 30)),
        ("Customer Name", _receipt_safe_text(user_name, 26)),
        ("Customer TG ID", str(user_id)),
        ("Amount Paid", f"Rs. {config.fmt_num(amount_inr)}/- (0% Fee UPI)"),
        ("Credits Added", f"+{config.fmt_coins(credits_val, safe_coin)}"),
        ("Exchange Rate", f"Rs. 100 = {config.fmt_coins(round(100 * coins_per_inr, 2), safe_coin)}"),
        ("Updated Wallet", config.fmt_coins(new_balance, safe_coin)),
        ("Authorized Owner", _receipt_safe_text(f"@{owner_username} ({super_owner_id})", 34)),
    ]

    y = 425
    for label, val in rows:
        draw.text((80, y), label, fill="#94a3b8", font=f_lbl)
        draw.text((390, y), f":  {val}", fill="#f8fafc", font=f_val)
        y += 48
        draw.line([(80, y - 10), (W - 80, y - 10)], fill="#1e293b", width=1)

    img.paste(qr_img, (W - 225, H - 205))
    draw.text((80, H - 190), "Verified Direct UPI Settlement (0% Fee)", fill="#38bdf8", font=f_sec)
    draw.text((80, H - 155), _receipt_safe_text(f"Issued: {config.log_date_ist()} IST - Support: @{owner_username}", 54), fill="#64748b", font=f_foot)
    draw.text((80, H - 120), "Scan QR on the right to verify invoice authenticity.", fill="#475569", font=f_foot)

    png_bio = io.BytesIO()
    img.save(png_bio, format="PNG")
    pdf_bio = io.BytesIO()
    img.save(pdf_bio, format="PDF", resolution=150.0)
    return png_bio.getvalue(), pdf_bio.getvalue()
`;

  const memoryBackupPy = `"""Full JSON Memory Backup & Backward-Compatible Revive Engine (DB + Settings + Brand Logo)."""

from __future__ import annotations

import base64
import json
import os
from typing import Any

import config
from database import Database

BACKUP_TABLES = [
    "users",
    "settings",
    "admins",
    "fsub_targets",
    "promo_codes",
    "promo_claims",
    "services_cache",
    "deposits",
    "orders",
    "diamond_services",
    "user_favorites",
]


def export_full_memory_json(db: Database) -> tuple[bytes, dict[str, int]]:
    logo_b64 = None
    if os.path.exists(config.BRAND_LOGO_PATH):
        try:
            with open(config.BRAND_LOGO_PATH, "rb") as lf:
                logo_b64 = base64.b64encode(lf.read()).decode("utf-8")
        except Exception:
            pass

    dump: dict[str, Any] = {
        "meta": {
            "bot": config.BOT_NAME,
            "version": "v2.0-Enterprise",
            "owner_id": db.get_super_owner_id(),
            "exported_at_ist": config.full_date_ist(),
        },
        "brand_logo_b64": logo_b64,
        "tables": {},
    }
    stats: dict[str, int] = {}
    for tbl in BACKUP_TABLES:
        rows = [dict(r) for r in db.conn.execute(f"SELECT * FROM {tbl}").fetchall()]
        dump["tables"][tbl] = rows
        stats[tbl] = len(rows)

    return json.dumps(dump, indent=2, ensure_ascii=False).encode("utf-8"), stats


def restore_full_memory_json(db: Database, raw_bytes: bytes) -> dict[str, int]:
    """Restore every table + brand logo safely (schema-aware column filtering)."""
    payload = json.loads(raw_bytes.decode("utf-8"))
    tables_data = payload.get("tables", payload)

    if payload.get("brand_logo_b64"):
        try:
            with open(config.BRAND_LOGO_PATH, "wb") as lf:
                lf.write(base64.b64decode(payload["brand_logo_b64"]))
        except Exception:
            pass

    restored_counts: dict[str, int] = {}
    cur = db.conn.cursor()

    for tbl in BACKUP_TABLES:
        rows = tables_data.get(tbl)
        if not isinstance(rows, list):
            continue
        valid_cols = {r["name"] for r in cur.execute(f"PRAGMA table_info({tbl})").fetchall()}
        if not valid_cols:
            continue
        if tbl != "settings":
            cur.execute(f"DELETE FROM {tbl}")
        inserted = 0
        for r in rows:
            if not isinstance(r, dict) or not r:
                continue
            filtered = {k: v for k, v in r.items() if k in valid_cols}
            if not filtered:
                continue
            cols = ", ".join(filtered.keys())
            placeholders = ", ".join(["?"] * len(filtered))
            try:
                cur.execute(f"INSERT OR REPLACE INTO {tbl} ({cols}) VALUES ({placeholders})", tuple(filtered.values()))
                inserted += 1
            except Exception:
                continue
        restored_counts[tbl] = inserted

    # Guarantee Super Owner retains all powers after revive
    owner_id = db.get_super_owner_id()
    all_p = json.dumps([p[0] for p in config.ALL_ADMIN_POWERS])
    cur.execute(
        "INSERT OR REPLACE INTO admins (user_id, powers, added_by, added_at) VALUES (?, ?, ?, ?)",
        (owner_id, all_p, owner_id, config.full_date_ist()),
    )
    db.conn.commit()
    return restored_counts
`;

  const installServiceSh = `#!/usr/bin/env bash
set -euo pipefail

# ==========================================================
# ${config.botName} — 24/7 EC2 Systemd Auto-Restart Installer
# Keeps your Telegram bot live 24/7 even after closing SSH
# and auto-restarts in 3s on reboot or crash.
# ==========================================================

SERVICE_NAME="smmvault-bot"
BOT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$BOT_DIR/.." && pwd)"
RUN_USER="$(whoami)"

if [ -x "$BOT_DIR/venv/bin/python" ]; then
  PY_BIN="$BOT_DIR/venv/bin/python"
elif [ -x "$REPO_DIR/venv/bin/python" ]; then
  PY_BIN="$REPO_DIR/venv/bin/python"
else
  PY_BIN="$(command -v python3)"
fi

echo "Installing systemd service: $SERVICE_NAME"
echo "  User   : $RUN_USER"
echo "  Folder : $BOT_DIR"
echo "  Python : $PY_BIN"

sudo tee "/etc/systemd/system/\${SERVICE_NAME}.service" >/dev/null <<EOF
[Unit]
Description=${config.botName} Telegram SMM Bot
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=\${RUN_USER}
WorkingDirectory=\${BOT_DIR}
ExecStart=\${PY_BIN} \${BOT_DIR}/bot.py
Restart=always
RestartSec=3
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable "\${SERVICE_NAME}"
sudo systemctl restart "\${SERVICE_NAME}"

echo ""
echo "Done! Your bot is now running 24/7 in the background."
echo "Useful commands:"
echo "  Live logs : sudo journalctl -u \${SERVICE_NAME} -f"
echo "  Restart   : sudo systemctl restart \${SERVICE_NAME}"
echo "  Stop      : sudo systemctl stop \${SERVICE_NAME}"
echo "  Status    : sudo systemctl status \${SERVICE_NAME}"
`;

  return [
    { path: 'telegram_api.py', language: 'python', description: 'Telegram Bot API 9.4 client with colored buttons, 3D emoji fallback & multipart uploads', content: telegramApiPy },
    { path: 'ui_theme.py', language: 'python', description: 'Premium HTML blockquote cards, progress bars, numpads & colored buttons', content: uiThemePy },
    { path: 'catalog_tree.py', language: 'python', description: 'App-first 2-level classifier (Telegram/Instagram/YouTube/etc. -> Members/Views/Likes)', content: catalogTreePy },
    { path: 'payment.py', language: 'python', description: 'FamGateway zero-fee UPI QR renderer & live animated progress bar poller', content: paymentPy },
    { path: 'receipt_gen.py', language: 'python', description: 'Official PNG photo receipt & A4 PDF invoice generator with verification QR', content: receiptGenPy },
    { path: 'memory_backup.py', language: 'python', description: 'Full JSON memory export & schema-safe revive engine (users, orders, settings & logo)', content: memoryBackupPy },
    { path: 'smm_sync.py', language: 'python', description: 'Read-only SMMVault catalog fetcher (action=services ONLY), per-app margins & VIP discounts', content: smmSyncPy },
    { path: 'database.py', language: 'python', description: 'SQLite WAL database for wallets, split-power admins, VIP tiers, per-app margins, pins & refills', content: databasePy },
    { path: 'config.py', language: 'python', description: 'IST clock helpers, env config, 12 split admin powers & 3D custom emoji registry', content: configPy },
    { path: 'requirements.txt', language: 'text', description: 'Python dependencies (httpx, python-dotenv, famgateway, qrcode, Pillow)', content: requirements },
    { path: '.env.example', language: 'env', description: 'Environment variables template for Bot Token, Owner ID, SMMVault & FamGateway', content: envExample },
    { path: 'install_service.sh', language: 'text', description: '1-command EC2 24/7 systemd auto-restart installer script', content: installServiceSh },
  ];
}
