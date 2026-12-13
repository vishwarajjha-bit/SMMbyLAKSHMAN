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

OWNER_USERNAME: str = os.getenv("OWNER_USERNAME", "lakshmanX").strip().lstrip("@")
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
DEFAULT_HIDDEN_SERVICES: list[int] = [12624, 12928]
SECRET_ADMIN_CODE: str = os.getenv("SECRET_ADMIN_CODE", "7872").strip()

DB_PATH: str = os.getenv("DB_PATH", "smm_bot.db").strip()
BRAND_LOGO_PATH: str = os.path.abspath(os.getenv("BRAND_LOGO_PATH", "brand_logo.png"))

# Granular Split Admin Powers (Super Owner can toggle per-admin — 18 Powers)
ALL_ADMIN_POWERS: list[tuple[str, str]] = [
    ("orders",          "Manual Order Queue & Fulfillment"),
    ("catalog",         "Sync Catalog, Margins & Pin/Hide"),
    ("service_control", "Stop / Restart Bot Services"),
    ("wallet",          "Add/Cut Coins, Pending UPI & Stats"),
    ("coins_economy",   "Credit Rate, Packs & Fair Revalue"),
    ("deposit_tiers",   "Deposit Volume Bonus Tiers"),
    ("flash_offers",    "Flash / Festival Offers & Broadcast"),
    ("checkin",         "Daily Check-In & Streak Rewards"),
    ("transfers",       "Coin Transfer & Fee % Settings"),
    ("diamond_store",   "Exclusive Referral Diamond Store"),
    ("promos",          "Promo Codes & User Gift Buy"),
    ("referral",        "Referral Bonus, VIP & Welcome Gift"),
    ("users",           "User Lookup, Ban & Export Users"),
    ("fsub",            "Force-Subscribe Channels & Groups"),
    ("broadcast",       "Targeted Broadcasts"),
    ("emojis",          "3D Emojis, Support ID & Intro"),
    ("log_channel",     "Log Channel & Receipt Logo"),
    ("backup_channel",  "Backup Channel, Auto-Backup & Revive"),
]

# Default 3D Animated Telegram Premium Custom Emoji IDs (32 verified slots, live-editable in /admin or /getemoji)
DEFAULT_EMOJIS: dict[str, tuple[str, str]] = {
    "crown":   ("5357315181649076022", "👑"),
    "welcome": ("5357315181649076022", "✨"),
    "star":    ("5359785904535774578", "⭐"),
    "fire":    ("5424972470023104089", "🔥"),
    "diamond": ("5472164874886846699", "💎"),
    "coin":    ("5373141891321699086", "🪙"),
    "wallet":  ("5373141891321699086", "💳"),
    "cart":    ("5368324170671202286", "🛍️"),
    "bolt":    ("5445284980978621387", "⚡"),
    "rocket":  ("5445284980978621387", "🚀"),
    "check":   ("5206607081334906820", "✅"),
    "cross":   ("5447644880824181073", "❌"),
    "clock":   ("5458603043203327669", "⏳"),
    "bell":    ("5458603043203327669", "🔔"),
    "user":    ("5373012449597335010", "👤"),
    "admin":   ("5370724846936267183", "🛡️"),
    "shield":  ("5370724846936267183", "🛡️"),
    "chart":   ("5373141891321699086", "📊"),
    "support": ("5458603043203327669", "💬"),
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
