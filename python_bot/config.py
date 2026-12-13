"""Configuration, IST clock helpers, 3D Emoji Registry & Split Admin Powers for SMMVault Prime."""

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

_raw_owner = os.getenv("SUPER_OWNER_ID") or os.getenv("ADMIN_IDS", "123456789").split(",")[0]
DEFAULT_SUPER_OWNER_ID: int = int(_raw_owner.strip()) if _raw_owner.strip().isdigit() else 123456789

OWNER_USERNAME: str = os.getenv("OWNER_USERNAME", "smmvault_support").strip().lstrip("@")
SUPPORT_USERNAME: str = os.getenv("SUPPORT_USERNAME", OWNER_USERNAME).strip().lstrip("@")
BOT_NAME: str = os.getenv("BOT_NAME", "SMMVault Prime").strip()

# Read-only SMMVault catalog sync settings (NO automated order execution)
SMMVAULT_API_URL: str = os.getenv("SMMVAULT_API_URL", "https://smmvault.in/api/v2").strip()
SMMVAULT_API_KEY: str = os.getenv("SMMVAULT_API_KEY", "").strip()

# FamGateway automated zero-fee UPI payment gateway
FAMGATEWAY_API_KEY: str = os.getenv("FAMGATEWAY_API_KEY", "").strip()

DEFAULT_MARGIN_PERCENT: float = float(os.getenv("DEFAULT_MARGIN_PERCENT", "35"))
DEFAULT_CURRENCY_MULTIPLIER: float = float(os.getenv("DEFAULT_CURRENCY_MULTIPLIER", "1"))
DEFAULT_COINS_PER_INR: float = float(os.getenv("DEFAULT_COINS_PER_INR", "130"))
DEFAULT_COIN_NAME: str = os.getenv("DEFAULT_COIN_NAME", "Coins").strip() or "Coins"
DEFAULT_REFERRAL_COINS: float = float(os.getenv("DEFAULT_REFERRAL_COINS", "50"))
DEFAULT_WAITING_PERIOD: str = os.getenv("DEFAULT_WAITING_PERIOD", "4–5 Hours").strip()
MIN_DEPOSIT_INR: float = float(os.getenv("MIN_DEPOSIT_INR", "10"))
QUICK_DEPOSIT_AMOUNTS: list[int] = [50,100,250,500,1000]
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

# Default 3D Animated Telegram Premium Custom Emoji IDs (live-editable in Admin Panel or /getemoji)
DEFAULT_EMOJIS: dict[str, tuple[str, str]] = {
    "crown":   ("5368324170671202286", "👑"),
    "bolt":    ("5456140674028019486", "⚡"),
    "wallet":  ("5375296873982604963", "💳"),
    "cart":    ("5372981976804366741", "🛍️"),
    "clock":   ("5382194935057372936", "⏳"),
    "check":   ("5206607081334906820", "✅"),
    "cross":   ("5210952531676504517", "❌"),
    "fire":    ("5424972470023104089", "🔥"),
    "star":    ("5438496463044752972", "⭐"),
    "admin":   ("5341715473882955310", "🛡️"),
    "chart":   ("5231200819986047254", "📊"),
    "support": ("5373098009640836781", "💬"),
    "gift":    ("5438496463044752972", "🎁"),
    "backup":  ("5375296873982604963", "💾"),
    "alert":   ("5210952531676504517", "⚠️"),
    "user":    ("5368324170671202286", "👤"),
}
