"""Configuration loader for SMMVault Prime."""

import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN: str = os.getenv("BOT_TOKEN", "").strip()
ADMIN_IDS: list[int] = [
    int(uid.strip())
    for uid in os.getenv("ADMIN_IDS", "123456789").split(",")
    if uid.strip().isdigit()
]

# Read-only SMMVault catalog sync settings (NO automated order execution)
SMMVAULT_API_URL: str = os.getenv("SMMVAULT_API_URL", "https://smmvault.in/api/v2").strip()
SMMVAULT_API_KEY: str = os.getenv("SMMVAULT_API_KEY", "").strip()

# FamGateway automated zero-fee UPI payment gateway
FAMGATEWAY_API_KEY: str = os.getenv("FAMGATEWAY_API_KEY", "").strip()

BOT_NAME: str = os.getenv("BOT_NAME", "SMMVault Prime").strip()
SUPPORT_USERNAME: str = os.getenv("SUPPORT_USERNAME", "smmvault_support").strip().lstrip("@")
DEFAULT_MARGIN_PERCENT: float = float(os.getenv("DEFAULT_MARGIN_PERCENT", "35"))
DEFAULT_CURRENCY_MULTIPLIER: float = float(os.getenv("DEFAULT_CURRENCY_MULTIPLIER", "1"))
DEFAULT_WAITING_PERIOD: str = os.getenv("DEFAULT_WAITING_PERIOD", "4–5 Hours").strip()
MIN_DEPOSIT_INR: float = float(os.getenv("MIN_DEPOSIT_INR", "10"))
QUICK_DEPOSIT_AMOUNTS: list[int] = [50,100,250,500]

DB_PATH: str = os.getenv("DB_PATH", "smm_bot.db").strip()

# Default 3D Animated Telegram Premium Custom Emoji IDs
# Use /getemoji inside the bot to replace any icon with your favorite 3D pack IDs!
DEFAULT_EMOJIS: dict[str, tuple[str, str]] = {
    "crown": ("5368324170671202286", "👑"),
    "bolt": ("5456140674028019486", "⚡"),
    "wallet": ("5375296873982604963", "💳"),
    "cart": ("5372981976804366741", "🛍️"),
    "clock": ("5382194935057372936", "⏳"),
    "check": ("5206607081334906820", "✅"),
    "cross": ("5210952531676504517", "❌"),
    "fire": ("5424972470023104089", "🔥"),
    "star": ("5438496463044752972", "⭐"),
    "admin": ("5341715473882955310", "🛡️"),
    "chart": ("5231200819986047254", "📊"),
    "support": ("5373098009640836781", "💬"),
}
