import io
import os
import re
import sys
import json
import time
import hmac
import wave
import string
import random
import struct
import base64
import signal
import hashlib
import logging
import sqlite3
import asyncio
import traceback
from datetime import datetime, timezone, timedelta

import qrcode
from PIL import Image, ImageDraw, ImageFont
from aiohttp import web

from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart, Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, BufferedInputFile
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.dispatcher.middlewares.base import BaseMiddleware

from famgateway import FamGateway, FamGatewayError

# =====================================================================
# 0. LOGGING & INDIAN STANDARD TIME (IST - UTC+05:30) ENGINE
# =====================================================================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("PaidVCBotV6")

IST = timezone(timedelta(hours=5, minutes=30))


def now_ist() -> datetime:
    """Return current datetime in Indian Standard Time (UTC+05:30)."""
    return datetime.now(IST)


def log_date_ist() -> str:
    """Short IST timestamp for logs and UI headers."""
    return now_ist().strftime("%b %d %H:%M:%S")


def full_date_ist() -> str:
    """Full readable IST timestamp for receipts and database records."""
    return now_ist().strftime("%d-%m-%Y %I:%M:%S %p IST")


def fmt_num(val: float) -> int | float:
    """Format float cleanly without scientific/precision bloat."""
    try:
        fval = float(val)
        if not (fval == fval) or abs(fval) > 1e12:
            return 0
        # Round cleanly to 2 decimals first so float noise like .999999999 doesn't skew is_integer()
        rval = round(fval, 2)
        if rval == int(rval):
            return int(rval)
        return rval
    except Exception:
        return 0


def _receipt_safe_text(val, max_len: int = 28) -> str:
    """Sanitize text for Pillow receipt rendering so unsupported glyphs/emojis don't become [] boxes."""
    s = "" if val is None else str(val)
    # Replace bullet symbol with '-' if needed and keep clean printable ASCII + basic Latin punctuation
    s = s.replace("•", "-").replace("—", "-").replace("–", "-")
    cleaned = "".join(ch if (0x20 <= ord(ch) <= 0x7E) else " " for ch in s)
    cleaned = " ".join(cleaned.split()).strip()
    if not cleaned:
        return "Telegram User"
    return cleaned[:max_len]


def esc_html(text: str) -> str:
    """Escape HTML special characters safely for Telegram HTML parse mode."""
    if text is None:
        return ""
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def make_progress_bar(current: int, total: int, length: int = 10) -> tuple[str, int]:
    """Generate a clean progress bar string and integer percentage."""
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


def generate_random_gift_code(prefix: str = "GIFT", length: int = 8) -> str:
    """Generate a unique uppercase alphanumeric gift/redeem code."""
    chars = string.ascii_uppercase + string.digits
    body = "".join(random.choices(chars, k=length))
    return f"{prefix}{body}"


# =====================================================================
# 1. UNIVERSAL AUTO-PATCH FOR PYROGRAM / KURIGRAM & PYTGCALLS
# =====================================================================
try:
    import pyrogram.utils as _pu

    _pu.MIN_CHAT_ID = -999999999999
    _pu.MIN_CHANNEL_ID = -100999999999999
    _pu.MAX_CHANNEL_ID = -1000000000000
    _pu.MAX_USER_ID = 999999999999

    def _patched_get_peer_type(peer_id: int) -> str:
        if peer_id < 0:
            if -999999999999 <= peer_id < 0 and not str(peer_id).startswith("-100"):
                return "chat"
            if str(peer_id).startswith("-100"):
                return "channel"
        elif peer_id > 0:
            return "user"
        raise ValueError(f"Peer id invalid: {peer_id}")

    _pu.get_peer_type = _patched_get_peer_type

    import pyrogram.errors as _pe

    _missing_groupcall_errors = [
        "GroupcallForbidden",
        "GroupcallInvalid",
        "GroupcallNotModified",
        "GroupcallAlreadyStarted",
        "GroupcallJoinMissing",
        "GroupcallParticipantsTooMuch",
        "GroupcallSsrcDuplicateMuch",
        "GroupcallAddParticipantsFailed",
        "VoiceMessagesForbidden",
    ]
    for _err_name in _missing_groupcall_errors:
        if not hasattr(_pe, _err_name):
            setattr(_pe, _err_name, type(_err_name, (Exception,), {}))

    def _pe_getattr(name: str):
        cls = type(name, (Exception,), {})
        setattr(_pe, name, cls)
        return cls

    _pe.__getattr__ = _pe_getattr

    from pyrogram import Client
    from pyrogram.errors import (
        SessionPasswordNeeded,
        PhoneCodeInvalid,
        PhoneCodeExpired,
        PasswordHashInvalid,
        FloodWait,
        UserAlreadyParticipant,
    )
    from pytgcalls import PyTgCalls

    try:
        from pytgcalls.types import MediaStream
        HAS_MEDIA_STREAM = True
    except ImportError:
        from pytgcalls.types.input_stream import AudioPiped
        HAS_MEDIA_STREAM = False

    VC_ENGINE_AVAILABLE = True
except ImportError as e:
    VC_ENGINE_AVAILABLE = False
    logger.warning(f"VC Engine dependencies missing ({e}). Install kurigram/pyrogram & py-tgcalls.")


# =====================================================================
# 2. CONFIGURATION, FULL PREMIUM EMOJI REGISTRY & 17 SPLIT ADMIN POWERS
# =====================================================================
BOT_TOKEN = "9143394951:AAFTroskFeXZc8xaW3GHM9B_J0j25LVjKwg"
FAMGATEWAY_API_KEY = "fam_992c7775340cc78d1206cb26ee98263ef271490e"

DEFAULT_SUPER_OWNER_ID = 8710593064
OWNER_USERNAME = "LakshmanX"

TG_API_ID = 2040
TG_API_HASH = "b18441a1ff607e10a989891a5462e627"

WEBHOOK_HOST = "0.0.0.0"
WEBHOOK_PORT = 8080
SECRET_ADMIN_CODE = "7872"

# Rich Telegram Premium Custom Emoji Registry (Every single emoji editable in Admin Panel)
DEFAULT_EMOJIS: dict[str, tuple[str, str]] = {
    "WELCOME":     ('<tg-emoji emoji-id="5357315181649076022">✨</tg-emoji>', "Welcome Splash Header"),
    "CROWN":       ('<tg-emoji emoji-id="5357315181649076022">👑</tg-emoji>', "Home Header & Super Owner"),
    "STAR":        ('<tg-emoji emoji-id="5359785904535774578">⭐</tg-emoji>', "Highlights, Referrals & Promos"),
    "FIRE":        ('<tg-emoji emoji-id="5424972470023104089">🔥</tg-emoji>', "Live VC Worker Pool Status"),
    "BOLT":        ('⚡', "VC Rates, Instant Launch & Refs"),
    "DIAMOND":     ('<tg-emoji emoji-id="5472164874886846699">💎</tg-emoji>', "Credit Price, VIP & Deposits"),
    "COIN":        ('<tg-emoji emoji-id="5373141891321699086">🪙</tg-emoji>', "Wallet Balance & Credits"),
    "CHECK":       ('<tg-emoji emoji-id="5206607081334906820">☑️</tg-emoji>', "Verified, Paid & Success Alerts"),
    "ROCKET":      ('<tg-emoji emoji-id="5445284980978621387">🚀</tg-emoji>', "VIP Progress, Promo & Launch"),
    "USER":        ('<tg-emoji emoji-id="5373012449597335010">👤</tg-emoji>', "User Name, Limit & Account"),
    "PROFILE":     ('<tg-emoji emoji-id="5368324170671202286">👾</tg-emoji>', "My Profile Card Header"),
    "WOLF":        ('<tg-emoji emoji-id="5375296873982604963">🐺</tg-emoji>', "VC Orders Counter"),
    "ARROW":       ('<tg-emoji emoji-id="5416117059207572332">↪️</tg-emoji>', "Referral & Code Pointer"),
    "PLUS":        ('<tg-emoji emoji-id="5397782960512444700">➕</tg-emoji>', "Add ID / Credit / Join Logs"),
    "MINUS":       ('<tg-emoji emoji-id="5397916757333648639">➖</tg-emoji>', "Remove ID / Leave / Fine Logs"),
    "BELL":        ('<tg-emoji emoji-id="5458603043203327669">🔔</tg-emoji>', "Scheduled VC & Alerts"),
    "SHIELD":      ('<tg-emoji emoji-id="5370724846936267183">🛡️</tg-emoji>', "Security, F-Sub & Backup"),
    "ALERT":       ('<tg-emoji emoji-id="5447644880824181073">⚠️</tg-emoji>', "Warnings, Fines & Dead IDs"),
    "GIFT":        ('<tg-emoji emoji-id="5359785904535774578">🎁</tg-emoji>', "Gift Cards & Welcome Bonus"),
    "TROPHY":      ('<tg-emoji emoji-id="5357315181649076022">🏆</tg-emoji>', "VIP Unlock & Leaderboard"),
    "HISTORY":     ('<tg-emoji emoji-id="5368324170671202286">📜</tg-emoji>', "Order & Payment History"),
    "GUIDE":       ('<tg-emoji emoji-id="5431449001532594346">📘</tg-emoji>', "Help & Admin Guide"),
    "FINE":        ('<tg-emoji emoji-id="5447644880824181073">⚖️</tg-emoji>', "Join-Request Fine Setup"),
    "MIC_ON":      ('<tg-emoji emoji-id="5424972470023104089">🎙️</tg-emoji>', "VC Members Mic ON Status"),
    "MIC_OFF":     ('<tg-emoji emoji-id="5397916757333648639">🔇</tg-emoji>', "VC Members Mic OFF (Muted)"),
    "DYNAMIC":     ('<tg-emoji emoji-id="5445284980978621387">🔄</tg-emoji>', "Dynamic Joining Mode"),
    "TIMER":       ('<tg-emoji emoji-id="5458603043203327669">⏳</tg-emoji>', "VC Duration & Idle Timer"),
    "LINK":        ('<tg-emoji emoji-id="5416117059207572332">🔗</tg-emoji>', "VC Target Group/Call Link"),
    "ADMIN":       ('<tg-emoji emoji-id="5370724846936267183">🛠️</tg-emoji>', "Admin Control Room Header"),
    "MONEY":       ('<tg-emoji emoji-id="5373141891321699086">💵</tg-emoji>', "Starting Fee & INR Revenue"),
    "QR":          ('<tg-emoji emoji-id="5472164874886846699">📲</tg-emoji>', "UPI QR Payment Card"),
    "PROMO":       ('<tg-emoji emoji-id="5359785904535774578">🎟️</tg-emoji>', "Promo Code Redeem & Manager"),
    "STOP_SVC":    ('<tg-emoji emoji-id="5447644880824181073">🛑</tg-emoji>', "Stop Services / Maintenance"),
    "RESTART_SVC": ('<tg-emoji emoji-id="5206607081334906820">🟢</tg-emoji>', "Restart Bot Services"),
    "WATCHDOG":    ('<tg-emoji emoji-id="5370724846936267183">🐕</tg-emoji>', "Stuck-ID Watchdog Recall"),
    "BACKUP":      ('<tg-emoji emoji-id="5472164874886846699">💾</tg-emoji>', "Backup Channel & Memory"),
    "SUPPORT":     ('<tg-emoji emoji-id="5458603043203327669">💬</tg-emoji>', "Support Ticket & Replies"),
    "BAN":         ('<tg-emoji emoji-id="5447644880824181073">🚫</tg-emoji>', "User Ban / Unban Alerts"),
    "STATS":       ('<tg-emoji emoji-id="5373141891321699086">📊</tg-emoji>', "Revenue & Live Stats Card"),
}

# 17 Completely Split Granular Admin Powers (1 power = 1 exact control)
ALL_ADMIN_POWERS: list[tuple[str, str]] = [
    ("vc_login",        "📱 Login / Add VC IDs"),
    ("vc_manage",       "🗂️ Manage VC IDs & Ping"),
    ("active_vcs",      "🔴 Active VCs & Live Controls"),
    ("service_control", "🛑 Stop / Restart Bot Services"),
    ("idle_leave",      "⏳ Idle Chat Auto-Leave Timer"),
    ("fsub",            "📢 Force-Subscribe Control"),
    ("credits",         "💰 Add / Cut User Credits"),
    ("rates",           "💱 Credit Price, Ratio & Start Fee"),
    ("welcome_gift",    "🎁 Welcome Gift Settings"),
    ("promos",          "🎟️ Promo / Gift Codes"),
    ("referral",        "⚡ Referral & VIP Settings"),
    ("fine_setup",      "⚖️ VC Fine Setup"),
    ("emojis",          "🎨 Edit Bot Emojis"),
    ("broadcast",       "📣 Broadcast Messages"),
    ("log_channel",     "📡 Log Channel & Receipt Logo"),
    ("backup_channel",  "💾 Backup Channel & Memory"),
    ("user_lookup",     "🔍 User Lookup & Exports"),
]

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()
fg = FamGateway(api_key=FAMGATEWAY_API_KEY)

pending_logins: dict[int, dict] = {}
background_tasks: set[asyncio.Task] = set()
auto_backup_task: asyncio.Task | None = None
health_check_task: asyncio.Task | None = None
watchdog_task: asyncio.Task | None = None
name_rot_task: asyncio.Task | None = None


def track_task(coro) -> asyncio.Task:
    """Create and track a background asyncio task so it is never garbage-collected."""
    t = asyncio.create_task(coro)
    background_tasks.add(t)
    t.add_done_callback(background_tasks.discard)
    return t


# =====================================================================
# 3. SAFE CALLBACK ANSWER & SAFE MESSAGE EDITOR
# =====================================================================
async def safe_answer(callback: types.CallbackQuery, text: str = None, show_alert: bool = False):
    """Safely answer callback queries without crashing on expired query IDs."""
    try:
        if text is not None:
            return await callback.answer(text=text, show_alert=show_alert)
        return await callback.answer()
    except TelegramBadRequest as e:
        err = str(e).lower()
        if (
            "query is too old" in err
            or "query id is invalid" in err
            or "response timeout expired" in err
        ):
            return None
        raise e
    except Exception:
        return None


async def safe_edit(
    message: types.Message,
    text: str,
    reply_markup: InlineKeyboardMarkup = None,
):
    """Safely edit a text message, or delete-and-resend if it is a media message."""
    try:
        if message.photo or message.document or message.video or message.text is None:
            try:
                await message.delete()
            except Exception:
                pass
            return await message.answer(
                text,
                reply_markup=reply_markup,
                parse_mode="HTML",
                disable_web_page_preview=True,
            )
        return await message.edit_text(
            text,
            reply_markup=reply_markup,
            parse_mode="HTML",
            disable_web_page_preview=True,
        )
    except TelegramBadRequest as e:
        err_str = str(e).lower()
        if "message is not modified" in err_str:
            return message
        if (
            "there is no text in the message to edit" in err_str
            or "message can't be edited" in err_str
            or "message to edit not found" in err_str
        ):
            try:
                await message.delete()
            except Exception:
                pass
            return await message.answer(
                text,
                reply_markup=reply_markup,
                parse_mode="HTML",
                disable_web_page_preview=True,
            )
        raise e


# =====================================================================
# 4. SILENT AUDIO, BRAND LOGO & PERSISTENT SQLITE DATABASE
# =====================================================================
SILENT_WAV_PATH = os.path.abspath("silent_vc_stream.wav")
BRAND_LOGO_PATH = os.path.abspath("brand_logo.png")
DB_PATH = "vc_bot_production.db"


def ensure_silent_wav():
    """Generate a lightweight 30-second 48kHz mono silent WAV file for PyTgCalls."""
    if not os.path.exists(SILENT_WAV_PATH):
        with wave.open(SILENT_WAV_PATH, "w") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(48000)
            silence = struct.pack("<h", 0) * 48000 * 30
            f.writeframes(silence)


db_conn = sqlite3.connect(DB_PATH, check_same_thread=False)
db_conn.row_factory = sqlite3.Row
cursor = db_conn.cursor()


def init_db():
    """Initialize all SQLite tables, run safe migrations, and seed default settings."""
    cursor.execute("PRAGMA journal_mode=WAL;")
    cursor.execute("PRAGMA synchronous=NORMAL;")
    cursor.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY,
        username TEXT DEFAULT '',
        first_name TEXT DEFAULT '',
        credits REAL DEFAULT 0.0,
        total_paid_inr REAL DEFAULT 0.0,
        total_credits_spent REAL DEFAULT 0.0,
        total_vc_minutes INTEGER DEFAULT 0,
        verified INTEGER DEFAULT 0,
        ref_rewarded INTEGER DEFAULT 0,
        orders_count INTEGER DEFAULT 0,
        referrals INTEGER DEFAULT 0,
        referred_by INTEGER DEFAULT NULL,
        fines_paid REAL DEFAULT 0.0,
        banned INTEGER DEFAULT 0,
        seen_intro INTEGER DEFAULT 0,
        joined_at TEXT DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT
    );
    CREATE TABLE IF NOT EXISTS admins (
        user_id INTEGER PRIMARY KEY,
        powers TEXT DEFAULT '[]',
        added_by INTEGER,
        added_at TEXT
    );
    CREATE TABLE IF NOT EXISTS fsub_targets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        target_type TEXT,
        visibility TEXT,
        title TEXT,
        chat_identifier TEXT,
        invite_url TEXT,
        added_at TEXT
    );
    CREATE TABLE IF NOT EXISTS promo_codes (
        code TEXT PRIMARY KEY,
        amount REAL,
        max_uses INTEGER,
        current_uses INTEGER DEFAULT 0,
        created_by INTEGER DEFAULT 0,
        created_at TEXT DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS promo_claims (
        code TEXT,
        user_id INTEGER,
        claimed_at TEXT DEFAULT '',
        PRIMARY KEY (code, user_id)
    );
    CREATE TABLE IF NOT EXISTS payments (
        order_id TEXT PRIMARY KEY,
        user_id INTEGER,
        amount REAL,
        credits REAL,
        status TEXT DEFAULT 'pending',
        utr TEXT DEFAULT '',
        chat_id INTEGER DEFAULT 0,
        message_id INTEGER DEFAULT 0,
        pay_type TEXT DEFAULT 'deposit',
        meta_json TEXT DEFAULT '{}',
        created_at TEXT DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS vc_sessions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        phone TEXT,
        session_string TEXT UNIQUE,
        label TEXT,
        added_at TEXT DEFAULT ''
    );
    CREATE TABLE IF NOT EXISTS vc_history (
        job_id TEXT PRIMARY KEY,
        user_id INTEGER,
        target_link TEXT,
        qty INTEGER,
        duration_mins INTEGER,
        cost_credits REAL,
        fine_deducted REAL DEFAULT 0.0,
        scheduled_ist TEXT,
        status TEXT
    );
    CREATE TABLE IF NOT EXISTS chat_activity (
        chat_id INTEGER PRIMARY KEY,
        title TEXT DEFAULT '',
        last_vc_ts REAL DEFAULT 0.0
    );
    CREATE TABLE IF NOT EXISTS name_bank (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        gender TEXT NOT NULL,
        name TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS name_bank_prev (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        gender TEXT NOT NULL,
        name TEXT NOT NULL
    );
    CREATE INDEX IF NOT EXISTS idx_name_bank_gender ON name_bank(gender);
    CREATE INDEX IF NOT EXISTS idx_name_bank_prev_gender ON name_bank_prev(gender);
    """)

    migrations = [
        "ALTER TABLE users ADD COLUMN first_name TEXT DEFAULT ''",
        "ALTER TABLE users ADD COLUMN total_paid_inr REAL DEFAULT 0.0",
        "ALTER TABLE users ADD COLUMN total_credits_spent REAL DEFAULT 0.0",
        "ALTER TABLE users ADD COLUMN total_vc_minutes INTEGER DEFAULT 0",
        "ALTER TABLE users ADD COLUMN joined_at TEXT DEFAULT ''",
        "ALTER TABLE users ADD COLUMN ref_rewarded INTEGER DEFAULT 0",
        "ALTER TABLE users ADD COLUMN fines_paid REAL DEFAULT 0.0",
        "ALTER TABLE payments ADD COLUMN created_at TEXT DEFAULT ''",
        "ALTER TABLE payments ADD COLUMN pay_type TEXT DEFAULT 'deposit'",
        "ALTER TABLE payments ADD COLUMN meta_json TEXT DEFAULT '{}'",
        "ALTER TABLE admins ADD COLUMN powers TEXT DEFAULT '[]'",
        "ALTER TABLE promo_codes ADD COLUMN created_at TEXT DEFAULT ''",
        "ALTER TABLE promo_codes ADD COLUMN created_by INTEGER DEFAULT 0",
        "ALTER TABLE promo_claims ADD COLUMN claimed_at TEXT DEFAULT ''",
        "ALTER TABLE vc_sessions ADD COLUMN added_at TEXT DEFAULT ''",
        "ALTER TABLE vc_history ADD COLUMN fine_deducted REAL DEFAULT 0.0",
        "ALTER TABLE users ADD COLUMN banned INTEGER DEFAULT 0",
        "ALTER TABLE users ADD COLUMN seen_intro INTEGER DEFAULT 0",
    ]
    for col_sql in migrations:
        try:
            cursor.execute(col_sql)
        except Exception:
            pass

    default_settings = {
        "super_owner_id": str(DEFAULT_SUPER_OWNER_ID),
        "owner_username": OWNER_USERNAME,
        "service_stopped": "0",
        "base_ids": "1",
        "base_time": "1",
        "base_credits": "5.0",
        "vc_start_fee": "10.0",
        "global_mic_muted": "1",
        "idle_leave_mins": "60",
        "welcome_bonus": "50.0",
        "bonus_enabled": "1",
        "referral_enabled": "1",
        "ref_bonus": "25.0",
        "vip_ref_target": "10",
        "vc_request_fine": "10.0",
        "rupee_to_credit": "1.0",
        "log_channel_id": "0",
        "log_channel_title": "Not Configured",
        "backup_channel_id": "0",
        "backup_channel_title": "Not Configured",
        "auto_backup_mins": "0",
        "brand_logo_enabled": "1",
        "health_ping_mins": "10",
        "name_rot_hours": "5",
        "start_intro_enabled": "1",
        "start_intro_emoji": '<tg-emoji emoji-id="5445284980978621387">🚀</tg-emoji>',
        "start_intro_sticker_id": "",
    }
    for ek, (eval_default, _) in DEFAULT_EMOJIS.items():
        default_settings[f"emoji_{ek}"] = eval_default

    for k, v in default_settings.items():
        cursor.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v))

    all_p = json.dumps([p[0] for p in ALL_ADMIN_POWERS])
    cursor.execute(
        "INSERT OR IGNORE INTO admins (user_id, powers, added_by, added_at) VALUES (?, ?, ?, ?)",
        (DEFAULT_SUPER_OWNER_ID, all_p, DEFAULT_SUPER_OWNER_ID, full_date_ist()),
    )
    # Auto-fix broken BOLT custom emoji ID in existing DBs
    cursor.execute(
        "UPDATE settings SET value = '⚡' WHERE key = 'emoji_BOLT' AND value LIKE '%5431449001532594346%'"
    )
    db_conn.commit()


init_db()
ensure_silent_wav()


def get_setting(key: str, as_type=str):
    cursor.execute("SELECT value FROM settings WHERE key = ?", (key,))
    row = cursor.fetchone()
    if row is None:
        return as_type(0) if as_type in (int, float) else ""
    try:
        return as_type(row["value"])
    except Exception:
        return as_type(0) if as_type in (int, float) else ""


def set_setting(key: str, value):
    cursor.execute("REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(value)))
    db_conn.commit()


def is_service_stopped() -> bool:
    return get_setting("service_stopped", int) == 1


def get_super_owner_id() -> int:
    try:
        val = get_setting("super_owner_id", str)
        return int(val) if val else DEFAULT_SUPER_OWNER_ID
    except Exception:
        return DEFAULT_SUPER_OWNER_ID


def get_owner_username() -> str:
    val = get_setting("owner_username", str)
    return val if val else OWNER_USERNAME


def pe(key: str) -> str:
    """Fetch customizable emoji (normal or <tg-emoji>) for a given bot location."""
    val = get_setting(f"emoji_{key}", str)
    if val:
        return val
    return DEFAULT_EMOJIS.get(key, ("✨", ""))[0]


def get_cost_per_id_min() -> float:
    b_ids = max(1, get_setting("base_ids", int))
    b_time = max(1, get_setting("base_time", int))
    b_cr = max(0.0, get_setting("base_credits", float))
    return b_cr / (b_ids * b_time)


def get_global_mic_muted() -> bool:
    return get_setting("global_mic_muted", int) == 1


def touch_chat_activity(chat_id: int, title: str = ""):
    """Update last active VC timestamp for a group/channel (used for idle auto-leave)."""
    if not isinstance(chat_id, int) or chat_id >= 0:
        return
    cursor.execute(
        "INSERT OR REPLACE INTO chat_activity (chat_id, title, last_vc_ts) VALUES (?, ?, ?)",
        (chat_id, title or str(chat_id), time.time()),
    )
    db_conn.commit()


def get_user(user_id: int) -> sqlite3.Row | None:
    cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
    return cursor.fetchone()


def get_user_short_name(user_id: int) -> str:
    """Return clean display name (no Chat ID) for inline buttons."""
    u = get_user(user_id)
    if u:
        fname = (u["first_name"] or "").strip()
        uname = (u["username"] or "").strip()
        if fname:
            return fname[:22]
        if uname:
            return f"@{uname}"[:22]
    if is_super_owner(user_id):
        return f"@{get_owner_username()}"[:22]
    return "Admin" if is_admin(user_id) else "User"


def format_user_display(user_id: int) -> str:
    """Return HTML clickable Name + @username (if set) + [Chat ID]."""
    u = get_user(user_id)
    if u:
        fname = esc_html((u["first_name"] or "").strip() or "User")
        uname = (u["username"] or "").strip()
        u_part = f" (@{esc_html(uname)})" if uname else ""
        return f"<a href='tg://user?id={user_id}'>{fname}</a>{u_part} [<code>{user_id}</code>]"
    if is_super_owner(user_id):
        return f"<a href='tg://user?id={user_id}'>@{esc_html(get_owner_username())}</a> [<code>{user_id}</code>]"
    return f"<a href='tg://user?id={user_id}'>User</a> [<code>{user_id}</code>]" 


def is_user_banned(user_id: int) -> bool:
    if is_admin(user_id):
        return False
    u = get_user(user_id)
    return bool(u and u["banned"] == 1)


def get_user_recent_vc_links(user_id: int, limit: int = 3) -> list[tuple[str, str]]:
    """Return up to `limit` unique (display_title, invite_link) tuples for recent VCs."""
    cursor.execute(
        "SELECT target_link FROM vc_history WHERE user_id = ? ORDER BY rowid DESC LIMIT 25",
        (user_id,),
    )
    items: list[tuple[str, str]] = []
    seen_links: set[str] = set()
    for r in cursor.fetchall():
        raw = (r["target_link"] or "").strip()
        m = re.search(r"(https?://t\.me/\S+|t\.me/\S+|@[A-Za-z0-9_]{3,})", raw)
        link = m.group(1).rstrip(")") if m else raw
        if not link or link in seen_links:
            continue
        # Extract group/channel title from "Title (https://t.me/...)"
        title = raw
        if "(" in raw and raw.endswith(")"):
            cand_title = raw.rsplit("(", 1)[0].strip()
            if cand_title and not cand_title.startswith("http") and "t.me/" not in cand_title:
                title = cand_title
        if title == raw or title.startswith("http") or "t.me/" in title:
            if "t.me/call/" in link:
                title = "Private VC Call"
            else:
                title = link.replace("https://", "").replace("http://", "")
        seen_links.add(link)
        items.append((title[:30], link))
        if len(items) >= limit:
            break
    return items


def ensure_user_exists(user: types.User, referred_by: int | None = None) -> sqlite3.Row:
    u = get_user(user.id)
    if not u:
        cursor.execute(
            """
            INSERT INTO users (user_id, username, first_name, credits, verified, referred_by, joined_at)
            VALUES (?, ?, ?, 0.0, 0, ?, ?)
            """,
            (
                user.id,
                user.username or "",
                user.first_name or "User",
                referred_by,
                full_date_ist(),
            ),
        )
        db_conn.commit()
        return get_user(user.id)
    cursor.execute(
        "UPDATE users SET username = ?, first_name = ? WHERE user_id = ?",
        (user.username or "", user.first_name or "User", user.id),
    )
    db_conn.commit()
    return get_user(user.id)


async def resolve_target_user(raw_input: str) -> sqlite3.Row | None:
    """Resolve a user from numeric ID or @username via local DB or Telegram API."""
    clean_q = (raw_input or "").strip().lstrip("@")
    if not clean_q:
        return None
    if clean_q.isdigit():
        uid = int(clean_q)
        row = get_user(uid)
        if row:
            return row
        try:
            ch = await bot.get_chat(uid)
            cursor.execute(
                """
                INSERT OR IGNORE INTO users (user_id, username, first_name, credits, verified, joined_at)
                VALUES (?, ?, ?, 0.0, 1, ?)
                """,
                (ch.id, ch.username or "", ch.first_name or "User", full_date_ist()),
            )
            db_conn.commit()
            return get_user(ch.id)
        except Exception:
            return None

    cursor.execute("SELECT * FROM users WHERE LOWER(username) = LOWER(?)", (clean_q,))
    row = cursor.fetchone()
    if row:
        return row
    try:
        ch = await bot.get_chat("@" + clean_q)
        cursor.execute(
            """
            INSERT OR IGNORE INTO users (user_id, username, first_name, credits, verified, joined_at)
            VALUES (?, ?, ?, 0.0, 1, ?)
            """,
            (ch.id, ch.username or clean_q, ch.first_name or "User", full_date_ist()),
        )
        db_conn.commit()
        return get_user(ch.id)
    except Exception:
        return None


async def resolve_multi_user_ids(raw_text: str) -> list[int]:
    """Parse space/comma/newline separated Chat IDs or @usernames into unique user IDs."""
    tokens = [t.strip() for t in re.split(r"[\s,]+", raw_text or "") if t.strip()]
    uids: list[int] = []
    for tok in tokens:
        u = await resolve_target_user(tok)
        if u and u["user_id"] not in uids:
            uids.append(u["user_id"])
    return uids


def is_super_owner(user_id: int) -> bool:
    return user_id == get_super_owner_id()


def is_admin(user_id: int) -> bool:
    if is_super_owner(user_id):
        return True
    cursor.execute("SELECT 1 FROM admins WHERE user_id = ?", (user_id,))
    return cursor.fetchone() is not None


def get_admin_powers(user_id: int) -> list[str]:
    if is_super_owner(user_id):
        return [p[0] for p in ALL_ADMIN_POWERS]
    cursor.execute("SELECT powers FROM admins WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    if not row:
        return []
    try:
        return json.loads(row["powers"] or "[]")
    except Exception:
        return []


def has_power(user_id: int, power_key: str) -> bool:
    if is_super_owner(user_id):
        return True
    plist = get_admin_powers(user_id)
    return power_key in plist or "all" in plist


def get_fsub_targets() -> list[sqlite3.Row]:
    cursor.execute("SELECT * FROM fsub_targets ORDER BY id ASC")
    return cursor.fetchall()


def build_vip_bar(refs: int, vip_target: int) -> tuple[str, int, bool]:
    bar, pct = make_progress_bar(refs, max(1, vip_target), length=10)
    return bar, pct, (refs >= max(1, vip_target))

# =====================================================================
# 5. RICH PREMIUM-EMOJI LOG CHANNEL DISPATCHER (EVERY ACTION LOGGED)
# =====================================================================
async def send_bot_log(
    tag: str,
    emoji_prefix: str,
    user: types.User | dict | sqlite3.Row | None = None,
    fields: list[tuple[str, str]] | None = None,
    extra_id_tags: list[int] | None = None,
    photo_file: BufferedInputFile | None = None,
):
    """Send aesthetic, premium-emoji formatted HTML logs to the configured Log Channel."""
    log_cid = get_setting("log_channel_id", int)
    if not log_cid or log_cid == 0:
        return

    lines = [
        f"<blockquote>{pe('SHIELD')} <b>VC BOT LIVE LOGS</b> {pe('STAR')}",
        "━━━━━━━━━━━━━━━━━━",
        f"{emoji_prefix} <b>Event:</b> <code>#{tag}</code>",
    ]

    id_tags = []
    if user is not None:
        if isinstance(user, types.User):
            uid = user.id
            uname = esc_html(user.first_name or user.username or "User")
        else:
            uid = user["user_id"] if "user_id" in user.keys() else 0
            uname = esc_html(user["first_name"] or user["username"] or "User")
        lines.append(f"{pe('USER')} <b>User:</b> <a href='tg://user?id={uid}'>{uname}</a> [<code>{uid}</code>]")
        id_tags.append(f"#id{uid}")

    if fields:
        for k, v in fields:
            lines.append(f"{pe('ARROW')} <b>{k}:</b> {v}")

    lines.append(f"{pe('TIMER')} <b>Time:</b> <code>{log_date_ist()} IST</code>")
    lines.append("━━━━━━━━━━━━━━━━━━")

    if extra_id_tags:
        for eid in extra_id_tags:
            t_str = f"#id{str(eid).replace('-', '')}"
            if t_str not in id_tags:
                id_tags.append(t_str)

    if id_tags:
        lines.append(" ".join(id_tags))

    lines.append("</blockquote>")
    log_html = "\n".join(lines)

    try:
        if photo_file:
            await bot.send_photo(
                chat_id=log_cid,
                photo=photo_file,
                caption=log_html,
                parse_mode="HTML",
            )
        else:
            await bot.send_message(
                chat_id=log_cid,
                text=log_html,
                parse_mode="HTML",
                disable_web_page_preview=True,
            )
    except Exception as e:
        logger.warning(f"Failed to send log to {log_cid}: {e}")


# =====================================================================
# 6. CUSTOM PHOTO + PDF RECEIPT GENERATOR (CRISP OLD DESIGN + AUTO-FONT)
# =====================================================================
def generate_custom_receipt_files(
    order_id: str,
    user_id: int,
    user_name: str,
    amount_inr: float,
    credits_added: float,
    utr: str,
    new_balance: float,
    receipt_title: str = "OFFICIAL VERIFIED UPI PAYMENT RECEIPT (PDF / PHOTO)",
) -> tuple[bytes, bytes]:
    W, H = 900, 1180
    img = Image.new("RGB", (W, H), "#0b0f19")
    draw = ImageDraw.Draw(img)

    def _resolve_ttf_path(bold: bool = False) -> str | None:
        # 1. Explicit priority paths (Windows, Ubuntu/Debian DejaVu/Liberation/Noto, Termux/Android)
        priority = [
            "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
            "/system/fonts/Roboto-Bold.ttf" if bold else "/system/fonts/Roboto-Regular.ttf",
        ]
        for fp in priority:
            if os.path.exists(fp):
                return fp

        # 2. Recursive scan across standard Linux / Termux / Python font directories
        search_dirs = [
            "/usr/share/fonts",
            "/usr/local/share/fonts",
            "/data/data/com.termux/files/usr/share/fonts",
            os.path.join(os.path.dirname(ImageFont.__file__), "fonts"),
        ]
        for sdir in search_dirs:
            if not os.path.isdir(sdir):
                continue
            fallback_any = None
            for root, _, files in os.walk(sdir):
                for fn in sorted(files):
                    low = fn.lower()
                    if not (low.endswith(".ttf") or low.endswith(".otf")):
                        continue
                    if any(skip in low for skip in ("emoji", "symbol", "dingbat", "math", "braille")):
                        continue
                    full_p = os.path.join(root, fn)
                    if fallback_any is None:
                        fallback_any = full_p
                    is_b = ("bold" in low or "bd" in low or "heavy" in low)
                    if bold and is_b and "italic" not in low:
                        return full_p
                    if not bold and not is_b and "italic" not in low:
                        return full_p
            if fallback_any:
                return fallback_any
        return None

    _reg_ttf = _resolve_ttf_path(False)
    _bold_ttf = _resolve_ttf_path(True) or _reg_ttf

    def load_f(size: int, bold: bool = False):
        fp = _bold_ttf if bold else _reg_ttf
        if fp:
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                pass
        # Pillow >= 10 supports sized load_default(size=...)
        try:
            return ImageFont.load_default(size=size)
        except TypeError:
            return ImageFont.load_default()

    f_title = load_f(34, True)
    f_sub   = load_f(19, False)
    f_sec   = load_f(22, True)
    f_lbl   = load_f(22, False)
    f_val   = load_f(23, True)
    f_big   = load_f(48, True)
    f_foot  = load_f(17, False)

    draw.rounded_rectangle([35, 35, W - 35, H - 35], radius=28, fill="#131b2e", outline="#2563eb", width=3)
    draw.rounded_rectangle([38, 38, W - 38, 210], radius=26, fill="#1e3a8a")

    draw.text((75, 68), "FAMGATEWAY x PAID VC BOT", fill="#ffffff", font=f_title)
    draw.text((75, 118), "OFFICIAL VERIFIED UPI PAYMENT RECEIPT (PDF / PHOTO)", fill="#93c5fd", font=f_sub)
    draw.text((75, 152), "MSME Govt. of India Reg: UDYAM-BR-28-0050000", fill="#bfdbfe", font=f_foot)

    if get_setting("brand_logo_enabled", int) == 1 and os.path.exists(BRAND_LOGO_PATH):
        try:
            logo_raw = Image.open(BRAND_LOGO_PATH).convert("RGBA")
            logo_size = 126
            logo_raw = logo_raw.resize((logo_size, logo_size), Image.Resampling.LANCZOS)
            mask = Image.new("L", (logo_size, logo_size), 0)
            mask_draw = ImageDraw.Draw(mask)
            mask_draw.ellipse((0, 0, logo_size, logo_size), fill=255)
            logo_x, logo_y = W - 200, 60
            draw.ellipse((logo_x - 4, logo_y - 4, logo_x + logo_size + 4, logo_y + logo_size + 4), fill="#38bdf8")
            img.paste(logo_raw, (logo_x, logo_y), mask)
        except Exception:
            pass

    draw.rounded_rectangle([75, 240, W - 75, 395], radius=20, fill="#064e3b", outline="#10b981", width=2)
    draw.text((105, 260), "PAYMENT STATUS: VERIFIED & CREDITED", fill="#34d399", font=f_sec)
    draw.text((105, 305), f"INR {fmt_num(amount_inr)}.00 /-", fill="#ffffff", font=f_big)
    draw.text((W - 340, 318), f"+{fmt_num(credits_added)} Credits", fill="#6ee7b7", font=f_title)

    qr = qrcode.QRCode(box_size=4, border=2)
    qr.add_data(f"https://famgateway.in/transaction-details.php?id={order_id}&utr={utr}")
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="#0b0f19", back_color="#ffffff").convert("RGB").resize((135, 135))

    rows = [
        ("Receipt / Order ID", _receipt_safe_text(order_id, 32)),
        ("Bank UPI UTR No.", _receipt_safe_text(utr or "VERIFIED_INSTANT", 32)),
        ("Date & Time (IST)", _receipt_safe_text(full_date_ist(), 32)),
        ("Customer Name", _receipt_safe_text(user_name, 26)),
        ("Customer TG ID", str(user_id)),
        ("Amount Paid", f"Rs. {fmt_num(amount_inr)}/- (Locked QR)"),
        ("Credits Purchased", f"+{fmt_num(credits_added)} Cr"),
        ("Updated Balance", f"{fmt_num(new_balance)} Cr"),
        ("Payment Gateway", "FamGateway Zero-Fee P2P UPI"),
        ("Authorized Owner", _receipt_safe_text(f"@{get_owner_username()} ({get_super_owner_id()})", 34)),
    ]

    y = 430
    for label, val in rows:
        draw.text((80, y), label, fill="#94a3b8", font=f_lbl)
        draw.text((390, y), f":  {val}", fill="#f8fafc", font=f_val)
        y += 50
        draw.line([(80, y - 10), (W - 80, y - 10)], fill="#1e293b", width=1)

    img.paste(qr_img, (W - 225, H - 210))
    draw.text((80, H - 195), "Cryptographically Verified via HMAC-SHA256", fill="#38bdf8", font=f_sec)
    draw.text((80, H - 160), "Non-Custodial Direct UPI Settlement - 0% Fee", fill="#64748b", font=f_foot)
    draw.text((80, H - 130), _receipt_safe_text(f"Timestamp: {log_date_ist()} IST - Support: @{get_owner_username()}", 56), fill="#64748b", font=f_foot)
    draw.text((80, H - 95), "Scan QR on the right to verify invoice authenticity.", fill="#475569", font=f_foot)

    png_bio = io.BytesIO()
    img.save(png_bio, format="PNG")

    pdf_bio = io.BytesIO()
    img.save(pdf_bio, format="PDF", resolution=150.0)

    return png_bio.getvalue(), pdf_bio.getvalue()


# =====================================================================
# 7. FULL MEMORY BACKUP (.JSON) — OLD-BACKUP COMPATIBLE + SEPARATE BACKUP CHANNEL
# =====================================================================
BACKUP_TABLES = [
    "users",
    "settings",
    "admins",
    "fsub_targets",
    "promo_codes",
    "promo_claims",
    "payments",
    "vc_sessions",
    "vc_history",
    "chat_activity",
    "name_bank",
    "name_bank_prev",
]


def _get_table_columns(table_name: str) -> set[str]:
    cursor.execute(f"PRAGMA table_info({table_name})")
    return {row["name"] for row in cursor.fetchall()}


def export_full_memory_json() -> tuple[bytes, dict]:
    """
    Export EVERY table including vc_sessions (active IDs), settings, users, admins,
    F-Sub, promos, payments, history, chat_activity + Brand Logo into a single JSON file.
    """
    logo_b64 = None
    if os.path.exists(BRAND_LOGO_PATH):
        try:
            with open(BRAND_LOGO_PATH, "rb") as lf:
                logo_b64 = base64.b64encode(lf.read()).decode("utf-8")
        except Exception:
            pass

    dump = {
        "meta": {
            "bot": "Paid VC Bot Enterprise",
            "version": "v6.8-Enterprise",
            "owner_id": get_super_owner_id(),
            "exported_at_ist": full_date_ist(),
            "active_vc_sessions_count": len(vc_engine.workers),
        },
        "brand_logo_b64": logo_b64,
        "tables": {},
    }

    stats = {}
    for t in BACKUP_TABLES:
        cursor.execute(f"SELECT * FROM {t}")
        rows = [dict(r) for r in cursor.fetchall()]
        dump["tables"][t] = rows
        stats[t] = len(rows)

    raw_bytes = json.dumps(dump, indent=2, ensure_ascii=False).encode("utf-8")
    return raw_bytes, stats


async def restore_full_memory_json(raw_bytes: bytes) -> tuple[dict, int, int]:
    """
    Backward-compatible Memory Revive:
    - Accepts BOTH old-version JSON backups and v6 JSON backups seamlessly.
    - Filters columns against current SQLite schema so missing/extra columns never fail.
    - Properly stops old workers, reloads EVERY restored vc_sessions row, and boots them live!
    Returns: (restored_table_counts, booted_workers, failed_workers)
    """
    payload = json.loads(raw_bytes.decode("utf-8"))
    tables_data = payload.get("tables", payload)

    if payload.get("brand_logo_b64"):
        try:
            with open(BRAND_LOGO_PATH, "wb") as lf:
                lf.write(base64.b64decode(payload["brand_logo_b64"]))
        except Exception:
            pass

    restored_counts = {}
    for table_name in BACKUP_TABLES:
        rows = tables_data.get(table_name)
        if not isinstance(rows, list):
            continue
        valid_cols = _get_table_columns(table_name)
        if not valid_cols:
            continue

        # For settings, merge rather than wipe new v6 defaults
        if table_name != "settings":
            cursor.execute(f"DELETE FROM {table_name}")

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
                cursor.execute(
                    f"INSERT OR REPLACE INTO {table_name} ({cols}) VALUES ({placeholders})",
                    tuple(filtered.values()),
                )
                inserted += 1
            except Exception as e:
                logger.warning(f"Skipping row in {table_name}: {e}")
        restored_counts[table_name] = inserted

    # Ensure Super Owner always retains all split powers after restoring an old backup
    owner_id = get_super_owner_id()
    all_p = json.dumps([p[0] for p in ALL_ADMIN_POWERS])
    cursor.execute(
        "INSERT OR REPLACE INTO admins (user_id, powers, added_by, added_at) VALUES (?, ?, ?, ?)",
        (owner_id, all_p, owner_id, full_date_ist()),
    )
    db_conn.commit()

    ensure_name_bank_seeded()

    # Cleanly stop any existing worker clients & boot all restored sessions from vc_sessions!
    await vc_engine.shutdown_all()
    booted, failed = await vc_engine.load_all_workers()
    return restored_counts, booted, failed


async def send_memory_backup_to_channel(reason: str = "SCHEDULED_AUTO_BACKUP") -> bool:
    """
    Push full JSON backup to the dedicated Backup Channel (if configured),
    otherwise fallback to the Log Channel so backups are never lost.
    """
    target_cid = get_setting("backup_channel_id", int)
    if not target_cid or target_cid == 0:
        target_cid = get_setting("log_channel_id", int)
    if not target_cid or target_cid == 0:
        return False

    try:
        raw_bytes, stats = export_full_memory_json()
        fname = f"VCBot_Memory_{now_ist().strftime('%Y%m%d_%H%M%S')}_IST.json"
        caption = (
            f"<blockquote>{pe('BACKUP')} <b>VC BOT MEMORY BACKUP</b>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"{pe('SHIELD')} <b>Tag:</b> <code>#{reason}</code>\n"
            f"{pe('USER')} <b>Users:</b> <code>{stats.get('users', 0)}</code> | "
            f"{pe('FIRE')} <b>VC Sessions:</b> <code>{stats.get('vc_sessions', 0)}</code>\n"
            f"{pe('DIAMOND')} <b>Payments:</b> <code>{stats.get('payments', 0)}</code> | "
            f"{pe('PROMO')} <b>Promos:</b> <code>{stats.get('promo_codes', 0)}</code>\n"
            f"{pe('TIMER')} <b>Date:</b> <code>{log_date_ist()} IST</code>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"#backup #id{get_super_owner_id()}</blockquote>"
        )
        await bot.send_document(
            chat_id=target_cid,
            document=BufferedInputFile(raw_bytes, filename=fname),
            caption=caption,
            parse_mode="HTML",
        )
        return True
    except Exception as e:
        logger.warning(f"Backup dispatch failed to {target_cid}: {e}")
        return False


async def auto_backup_loop():
    """Background task that sends automatic JSON memory backups to Backup Channel."""
    while True:
        try:
            mins = get_setting("auto_backup_mins", int)
            if mins <= 0:
                await asyncio.sleep(20)
                continue
            await asyncio.sleep(mins * 60)
            if get_setting("auto_backup_mins", int) > 0:
                await send_memory_backup_to_channel("AUTO_MEMORY_BACKUP")
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"Auto backup loop error: {e}")
            await asyncio.sleep(30)



# =====================================================================
# 7.5 CARTRIDGE-BASED DYNAMIC NAME ENGINE (500+ BGMI/DESI BOYS, GIRLS, NEUTRAL)
# =====================================================================
_BOY_DIRECT_NAMES = [
    # Exact user-requested & signature desi/chapri/BGMI names
    "Monuj sharma", "Sonam yadav", "Avi yadav", "Raj Kumar", "Raja jii",
    "Sabka baap", "Khish Rathod", "Harsh Karan", "Pankaj Meena",
    "Tera yaar", "Badmash boy", "Desi chhora", "Royal jaat", "Nawab sahab",
    "Khatarnak launda", "Mr. Khiladi", "Attitude king", "Pochinki king",
    "BGMI lover", "M416 lover", "Clutch god", "Conqueror boy", "Squad killer",
    "Rush master", "TDM king", "Headshot boy", "Zone camper", "Drop looter",
    "Chicken dinner", "Noob slayer", "Pro camper", "Awm king", "Groza OP",
    "Red zone", "Blue zone", "Georgopol king", "Novorepnoye king", "Erangel boy",
    "Livik king", "Miramar pro", "Sanhok snake", "BGMI addict", "Stream sniper",
    "Live viewer", "Superchat boy", "OP bolte", "Bawa OP", "Bhai OP",
    "Chacha vidhayak", "Apna time aayega", "Sher dil", "Single launda", "Sakht launda",
    "Diljala boy", "Aawara ladka", "Pagal deewana", "Ziddi boy", "Dabang jaat",
    "Thakur sahab", "Pandit ji", "Yadav ji", "Gurjar boy", "Rajputana",
    "Banna sa", "Mahakal bhakt", "Bhole ka bhakt", "Jai shree ram", "Desi kalakar",
    "Gully boy", "Chhota don", "Kamina dost", "Shararti ladka", "Mast maula",
    "Bindass boy", "Chilled guy", "Night owl", "Free fire hater", "Pubg return",
]

_BOY_FIRST_NAMES = [
    "Rohit", "Aman", "Vicky", "Saurabh", "Karan", "Aryan", "Sumit", "Nitin",
    "Rahul", "Deepak", "Vikas", "Ankit", "Mohit", "Ravi", "Sachin", "Akash",
    "Manish", "Gaurav", "Ashish", "Vishal", "Suraj", "Ajay", "Vijay", "Sanjay",
    "Rakesh", "Mukesh", "Dinesh", "Mahesh", "Ramesh", "Suresh", "Naresh", "Yogesh",
    "Lokesh", "Ritesh", "Nitesh", "Hitesh", "Jitesh", "Pradeep", "Sandeep", "Kuldeep",
    "Mandeep", "Navdeep", "Harish", "Girish", "Satish", "Manoj", "Vinod", "Pramod",
    "Subodh", "Arvind", "Govind", "Chandan", "Kundan", "Nandan", "Rajan", "Sajan",
    "Pawan", "Sawan", "Bhanu", "Sonu", "Monu", "Golu", "Tinku", "Bittu",
    "Chintu", "Pintu", "Bunty", "Bablu", "Guddu", "Raju", "Kalu", "Lallu",
    "Sunny", "Rocky", "Lucky", "Vicky", "Nicky", "Micky", "Bobby", "Monty",
    "Prince", "King", "Raja", "Badshah", "Nawab", "Sultan", "Tiger", "Rocky",
    "Sahil", "Sameer", "Aamir", "Salman", "Shahrukh", "Imran", "Irfan", "Farhan",
    "Rehan", "Armaan", "Ayaan", "Zaid", "Faizan", "Danish", "Arbaz", "Sohail",
    "Tushar", "Mayank", "Kartik", "Parth", "Raghav", "Madhav", "Keshav", "Pranav",
    "Arnav", "Aarav", "Vivaan", "Aditya", "Abhishek", "Anurag", "Ayush", "Piyush",
    "Harshit", "Lalit", "Udit", "Pulkit", "Mudit", "Shobhit", "Rishabh", "Shubham",
    "Shivam", "Satyam", "Sundaram", "Utkarsh", "Yash", "Harsh", "Vansh", "Ansh",
    "Dev", "Neel", "Veer", "Kabir", "Dhruv", "Kunal", "Varun", "Tarun", "Arun",
]

_BOY_SURNAMES = [
    "sharma", "yadav", "Kumar", "Rathod", "Meena", "Verma", "Gupta", "Chauhan",
    "Singh", "Thakur", "Rajput", "Patel", "Mishra", "Tiwari", "Pandey", "Dubey",
    "Shukla", "Srivastava", "Jaiswal", "Soni", "Sahu", "Maurya", "Kushwaha", "Pal",
    "Prajapati", "Vishwakarma", "Chaudhary", "Jat", "Gurjar", "Saini", "Bishnoi",
    "Solanki", "Parmar", "Jadeja", "Choudhary", "Bhardwaj", "Kashyap", "Gautam",
    "Jha", "Thakur", "Nayak", "Das", "Roy", "Biswas", "Mandal", "Malik",
    "Tomar", "Rawat", "Negi", "Bisht", "Joshi", "Bhatt", "Kulkarni", "Deshmukh",
    "Pawar", "Shinde", "Jadhav", "More", "Kadam", "Patil", "Gaikwad", "Sawant",
]

_BOY_DESI_TAGS = [
    "jii", "bhai", "boss", "king", "don", "dada", "sarkar", "babu",
    "rock", "star", "boy", "official", "real", "007", "786", "07",
    "99", "420", "143", "69", "ji", "sahab", "raja", "badmash",
]

_BOY_BGMI_TAGS = [
    "OP", "BGMI", "YT", "Gaming", "TDM", "IGL", "Clutch", "M416",
    "X BGMI", "Live", "Pro", "Plays", "Gamer", "Esports", "Scout",
    "Mortal", "Jonathan", "Dynamo", "Snax", "Goblin", "AWM", "AKM",
    "Rush", "Sniper", "Bot", "Noob", "Killer", "Hunter", "4Fingers",
]

_GIRL_BASE_NAMES = [
    "Angel", "Blossom", "Cherry", "Winne", "Haylee", "Khamoshi", "Aanya", "Diya", "Myra",
    "Ananya", "Kiara", "Riya", "Saanvi", "Pari", "Aaradhya", "Navya", "Tara", "Ira",
    "Meera", "Kavya", "Nisha", "Pooja", "Sneha", "Anjali", "Shreya", "Neha", "Aditi",
    "Tanya", "Simran", "Roshni", "Khushi", "Mahi", "Sana", "Zoya", "Aisha", "Inaya",
    "Noor", "Mehak", "Siya", "Avni", "Prisha", "Vanya", "Rhea", "Isha", "Aadhya", "Aria",
    "Luna", "Nova", "Chloe", "Bella", "Zoe", "Lily", "Mia", "Maya", "Elena", "Sofia",
    "Camila", "Scarlett", "Victoria", "Grace", "Layla", "Penelope", "Riley", "Zoey",
    "Nora", "Hazel", "Violet", "Aurora", "Savannah", "Audrey", "Claire", "Skylar", "Lucy",
    "Paisley", "Everly", "Caroline", "Aaliyah", "Kinsley", "Serenity", "Autumn", "Quinn",
    "Hailey", "Gianna", "Valentina", "Isla", "Eliana", "Ivy", "Sadie", "Piper", "Lydia",
    "Alexa", "Emery", "Julia", "Delilah", "Arianna", "Vivian", "Kaylee", "Sophie",
    "Brielle", "Madeline", "Clara", "Hadley", "Melanie", "Reagan", "Liliana", "Jade",
    "Isabelle", "Natalia", "Athena", "Leilani", "Cora", "Mila", "Sienna", "Rose", "Daisy",
    "Peony", "Lotus", "Velvet", "Pearl", "Ruby", "Misty", "Pixie", "Bambi", "Peach",
    "Honey", "Kitten", "Nymph", "Siren", "Aurelia", "Celeste", "Lyra", "Freya", "Vesper",
]

_NEUTRAL_BASE_NAMES = [
    "Voice", "Khamoshi", "Echo", "Vibe", "Aura", "Solace", "Zephyr", "Noir", "Eclipse",
    "Mirage", "Velvet", "Rhythm", "Lyric", "Mystic", "Chaos", "Serene", "Phantom",
    "Enigma", "Zenith", "Aether", "Vortex", "Pulse", "Spark", "Drift", "Haze", "Dusk",
    "Dawn", "Ember", "Frost", "Storm", "Cloud", "Breeze", "Ocean", "River", "Sky", "Star",
    "Moon", "Cosmos", "Nebula", "Nova", "Orbit", "Pixel", "Glitch", "Cipher", "Rune",
    "Fable", "Myth", "Sage", "Onyx", "Quartz", "Jade", "Amber", "Ivory", "Crimson",
    "Indigo", "Silver", "Ash", "Slate", "Flint", "Wren", "Lark", "Raven", "Fox", "Wolf",
    "Lynx", "Viper", "Lotus", "Fern", "Thorn", "Briar", "Hollow", "Vale", "Sukun", "Raat",
]

_FONT_MAPS = {
    "bold_italic": str.maketrans(
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz",
        "𝘼𝘽𝘾𝘿𝙀𝙁𝙂𝙃𝙄𝙅𝙆𝙇𝙈𝙉𝙊𝙋𝙌𝙍𝙎𝙏𝙐𝙑𝙒𝙓𝙔𝙕𝙖𝙗𝙘𝙙𝙚𝙛𝙜𝙝𝙞𝙟𝙠𝙡𝙢𝙣𝙤𝙥𝙦𝙧𝙨𝙩𝙪𝙫𝙬𝙭𝙮𝙯",
    ),
    "serif_bold": str.maketrans(
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz",
        "𝐀𝐁𝐂𝐃𝐄𝐅𝐆𝐇𝐈𝐉𝐊𝐋𝐌𝐍𝐎𝐏𝐐𝐑𝐒𝐓𝐔𝐕𝐖𝐗𝐘𝐙𝐚𝐛𝐜𝐝𝐞𝐟𝐠𝐡𝐢𝐣𝐤𝐥𝐦𝐧𝐨𝐩𝐪𝐫𝐬𝐭𝐮𝐯𝐰𝐱𝐲𝐳",
    ),
    "serif_italic": str.maketrans(
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz",
        "𝐴𝐵𝐶𝐷𝐸𝐹𝐺𝐻𝐼𝐽𝐾𝐿𝑀𝑁𝑂𝑃𝑄𝑅𝑆𝑇𝑈𝑉𝑊𝑋𝑌𝑍𝑎𝑏𝑐𝑑𝑒𝑓𝑔ℎ𝑖𝑗𝑘𝑙𝑚𝑛𝑜𝑝𝑞𝑟𝑠𝑡𝑢𝑣𝑤𝑥𝑦𝑧",
    ),
    "fraktur": str.maketrans(
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz",
        "𝔄𝔅ℭ𝔇𝔈𝔉𝔊ℌℑ𝔍𝔎𝔏𝔐𝔑𝔒𝔓𝔔ℜ𝔖𝔗𝔘𝔙𝔚𝔛𝔜ℨ𝔞𝔟𝔠𝔡𝔢𝔣𝔤𝔥𝔦𝔧𝔨𝔩𝔪𝔫𝔬𝔭𝔮𝔯𝔰𝔱𝔲𝔳𝔴𝔵𝔶𝔷",
    ),
    "small_caps": str.maketrans(
        "abcdefghijklmnopqrstuvwxyz",
        "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀꜱᴛᴜᴠᴡxʏᴢ",
    ),
    "greek_aes": str.maketrans(
        "AEIOUYaeiouy",
        "ΛΞΙΘЦΨΛΞΙΘЦΨ",
    ),
}


def build_default_names_for_gender(gender: str, target_count: int = 550) -> list[str]:
    """
    Build deterministic default name cartridge (550+ unique names per gender):
    - 'boy': 100% Plain-text mix of Normal Indian + Desi/Chapri + BGMI Gaming Community.
    - 'girl': Aesthetic fonts, symbols & clean modern names.
    - 'neutral': Aesthetic neutral display names.
    """
    rng = random.Random(f"vcbot_v64_{gender}")
    seen: set[str] = set()
    out: list[str] = []

    def _add(nm: str):
        nm = nm.strip()[:60]
        if nm and nm not in seen:
            seen.add(nm)
            out.append(nm)

    if gender == "boy":
        for d in _BOY_DIRECT_NAMES:
            _add(d)
        # 1) Normal Indian First + Surname (~220)
        for fn in _BOY_FIRST_NAMES:
            sn = rng.choice(_BOY_SURNAMES)
            _add(f"{fn} {sn}")
            if len(out) >= 240:
                break
        # 2) Desi / Chapri style (~150)
        for fn in rng.sample(_BOY_FIRST_NAMES, len(_BOY_FIRST_NAMES)):
            tag = rng.choice(_BOY_DESI_TAGS)
            fmt = rng.choice([f"{fn} {tag}", f"{fn.lower()} {tag}", f"Mr {fn}", f"{fn} {tag.upper()}"])
            _add(fmt)
            if len(out) >= 390:
                break
        # 3) BGMI / Gaming Community style (~180+)
        for fn in rng.sample(_BOY_FIRST_NAMES, len(_BOY_FIRST_NAMES)):
            btag = rng.choice(_BOY_BGMI_TAGS)
            fmt = rng.choice([f"{fn} {btag}", f"{fn} x {btag}", f"{fn}_{btag}", f"{btag} {fn}"])
            _add(fmt)
            if len(out) >= target_count:
                break
        # Fill any remainder with varied Normal+BGMI combos
        while len(out) < target_count:
            fn = rng.choice(_BOY_FIRST_NAMES)
            sn = rng.choice(_BOY_SURNAMES + _BOY_BGMI_TAGS + _BOY_DESI_TAGS)
            _add(f"{fn} {sn}")
    elif gender == "girl":
        templates = [
            lambda s: f"—☆ {' '.join(s.upper())} 💗🍷'",
            lambda s: f"*•.¸≡{s.translate(_FONT_MAPS['bold_italic'])}≡¸.•*",
            lambda s: f"{s.upper()} ⋮",
            lambda s: f"{s.translate(_FONT_MAPS['serif_italic'])} 🌸",
            lambda s: f"— {s.translate(_FONT_MAPS['serif_bold'])} 🦋",
            lambda s: f"✦ {s.translate(_FONT_MAPS['small_caps'])} ✦",
            lambda s: f"{s} ♡",
            lambda s: f"{s}",
            lambda s: f"·˚ ༘ {s.translate(_FONT_MAPS['serif_italic'])} 🍷",
            lambda s: f"✧ {s.translate(_FONT_MAPS['bold_italic'])} 🎀",
        ]
        for tmpl in templates:
            for base in _GIRL_BASE_NAMES:
                _add(tmpl(base))
                if len(out) >= target_count:
                    break
            if len(out) >= target_count:
                break
    else:
        templates = [
            lambda s: f"{s.upper().translate(_FONT_MAPS['bold_italic'])} :) 🍷",
            lambda s: f"{s.upper()} ⋮",
            lambda s: f"—☆ {s.translate(_FONT_MAPS['serif_bold'])} ✧",
            lambda s: f"- {s.upper().translate(_FONT_MAPS['greek_aes'])} ༆",
            lambda s: f"*•.¸≡{s.translate(_FONT_MAPS['serif_italic'])}≡¸.•*",
            lambda s: f"{s.translate(_FONT_MAPS['small_caps'])} 🌙",
            lambda s: f"{s}",
            lambda s: f"~ {s.translate(_FONT_MAPS['serif_italic'])}",
        ]
        for tmpl in templates:
            for base in _NEUTRAL_BASE_NAMES:
                _add(tmpl(base))
                if len(out) >= target_count:
                    break
            if len(out) >= target_count:
                break
    return out


def ensure_name_bank_seeded():
    """Seed SQLite `name_bank` with 550+ default names per gender if empty."""
    for g in ("boy", "girl", "neutral"):
        cursor.execute("SELECT COUNT(*) as c FROM name_bank WHERE gender = ?", (g,))
        if (cursor.fetchone()["c"] or 0) == 0:
            defaults = build_default_names_for_gender(g, target_count=550)
            cursor.executemany(
                "INSERT INTO name_bank (gender, name) VALUES (?, ?)",
                [(g, n) for n in defaults],
            )
    db_conn.commit()


ensure_name_bank_seeded()


def get_name_bank_counts() -> dict[str, int]:
    counts = {}
    for g in ("boy", "girl", "neutral"):
        cursor.execute("SELECT COUNT(*) as c FROM name_bank WHERE gender = ?", (g,))
        counts[g] = int(cursor.fetchone()["c"] or 0)
    return counts


def get_name_bank_prev_counts() -> dict[str, int]:
    counts = {}
    for g in ("boy", "girl", "neutral"):
        cursor.execute("SELECT COUNT(*) as c FROM name_bank_prev WHERE gender = ?", (g,))
        counts[g] = int(cursor.fetchone()["c"] or 0)
    return counts


def get_name_bank_list(gender: str) -> list[str]:
    g = gender if gender in ("boy", "girl", "neutral") else "neutral"
    cursor.execute("SELECT name FROM name_bank WHERE gender = ? ORDER BY id ASC", (g,))
    rows = [r["name"] for r in cursor.fetchall() if (r["name"] or "").strip()]
    if not rows:
        ensure_name_bank_seeded()
        cursor.execute("SELECT name FROM name_bank WHERE gender = ? ORDER BY id ASC", (g,))
        rows = [r["name"] for r in cursor.fetchall() if (r["name"] or "").strip()]
    return rows


def renew_name_cartridge(gender: str, raw_text: str) -> tuple[int, int]:
    """
    Replace all names for `gender` in `name_bank` with lines from uploaded `.txt`.
    Saves the old list into `name_bank_prev` first so admin can Reset to Previous anytime.
    Returns: (new_count, prev_saved_count)
    """
    g = gender if gender in ("boy", "girl", "neutral") else "neutral"
    seen: set[str] = set()
    cleaned: list[str] = []
    for line in (raw_text or "").splitlines():
        nm = line.strip()[:60]
        if nm and nm not in seen:
            seen.add(nm)
            cleaned.append(nm)
    if not cleaned:
        return 0, 0

    # Backup current cartridge into name_bank_prev
    cursor.execute("SELECT name FROM name_bank WHERE gender = ? ORDER BY id ASC", (g,))
    old_names = [r["name"] for r in cursor.fetchall()]
    cursor.execute("DELETE FROM name_bank_prev WHERE gender = ?", (g,))
    if old_names:
        cursor.executemany(
            "INSERT INTO name_bank_prev (gender, name) VALUES (?, ?)",
            [(g, n) for n in old_names],
        )

    # Replace active cartridge
    cursor.execute("DELETE FROM name_bank WHERE gender = ?", (g,))
    cursor.executemany(
        "INSERT INTO name_bank (gender, name) VALUES (?, ?)",
        [(g, n) for n in cleaned],
    )
    db_conn.commit()
    return len(cleaned), len(old_names)


def rollback_name_cartridge_to_previous(gender: str) -> tuple[bool, int]:
    """
    Restore `name_bank_prev` back into `name_bank` for `gender` (and swap current into prev).
    Returns: (success, restored_count)
    """
    g = gender if gender in ("boy", "girl", "neutral") else "neutral"
    cursor.execute("SELECT name FROM name_bank_prev WHERE gender = ? ORDER BY id ASC", (g,))
    prev_names = [r["name"] for r in cursor.fetchall()]
    if not prev_names:
        return False, 0

    cursor.execute("SELECT name FROM name_bank WHERE gender = ? ORDER BY id ASC", (g,))
    cur_names = [r["name"] for r in cursor.fetchall()]

    cursor.execute("DELETE FROM name_bank WHERE gender = ?", (g,))
    cursor.executemany(
        "INSERT INTO name_bank (gender, name) VALUES (?, ?)",
        [(g, n) for n in prev_names],
    )
    cursor.execute("DELETE FROM name_bank_prev WHERE gender = ?", (g,))
    if cur_names:
        cursor.executemany(
            "INSERT INTO name_bank_prev (gender, name) VALUES (?, ?)",
            [(g, n) for n in cur_names],
        )
    db_conn.commit()
    return True, len(prev_names)


def detect_gender_from_bio_strict(bio: str) -> str:
    """
    Strictly detect lowercase 'girl' or 'boy' in bio (case-sensitive).
    Ignores 'Boy', 'Girl', 'BOY', 'GIRL', etc. Falls back to 'neutral'.
    """
    if not bio:
        return "neutral"
    has_girl = bool(re.search(r"(?<![a-zA-Z])girl(?![a-zA-Z])", bio))
    has_boy = bool(re.search(r"(?<![a-zA-Z])boy(?![a-zA-Z])", bio))
    if has_girl and not has_boy:
        return "girl"
    if has_boy and not has_girl:
        return "boy"
    return "neutral"


# =====================================================================
# 8. ENTERPRISE MULTI-VC ENGINE v6
#    - Private Voice Call & Group/Channel Links
#    - Fast Parallel Joining + Progress Bar + Mid-Join Cancel
#    - Variable Dynamic Joining (1 or 2 IDs staggered, maintains ordered qty)
#    - Stuck-ID Watchdog + Idle Chat Auto-Leave
#    - Per-Minute Billing + Immediate Credit-Cut Auto-Stop
# =====================================================================
class VCEngineManager:
    """
    Enterprise Multi-VC Engine v6.1:
    - Parallel Health Ping (Semaphore 10) + Permanent-Auth-Only Removal + 3-Strike Auto-Reconnect
    - Parallel Stuck-ID Watchdog (Semaphore 10) + 2-Strike Grace Period + Transition Protection
    - Strict Worker Deduplication (Zero ghost/duplicate member counts)
    - Dynamic Joining (1-2 IDs real cycle) + Auto-Refill when turned OFF mid-cycle
    - Shortfall Tracking (User simple notice + Admin technical log + 15s Smart Auto-Retry)
    - Strict Per-Minute Billing + 2-Min Low-Balance Warning + Instant Credit-Cut Enforcement
    """

    PERMANENT_DEAD_ERRORS = (
        "AUTH_KEY_UNREGISTERED",
        "AUTH_KEY_INVALID",
        "AUTH_KEY_DUPLICATED",
        "SESSION_REVOKED",
        "SESSION_EXPIRED",
        "USER_DEACTIVATED",
        "USER_DEACTIVATED_BAN",
        "ACTIVE_USER_REQUIRED",
    )

    def __init__(self):
        self.workers: list[dict] = []
        self.active_jobs: dict[str, dict] = {}
        self.scheduled_jobs: dict[str, dict] = {}
        self.joining_sessions: dict[str, dict] = {}
        self.protected_workers: set[int] = set()
        self.watchdog_strikes: dict[tuple[int, int | str], int] = {}
        self.drop_strikes: dict[tuple[str, int], int] = {}
        self.timeout_strikes: dict[int, int] = {}
        self.reconnect_cooldowns: dict[int, float] = {}
        self._name_rot_lock = asyncio.Lock()
        # Persist job_counter across restarts so vc_history is never overwritten
        try:
            cursor.execute("SELECT COUNT(*) as c FROM vc_history")
            self.job_counter: int = 1000 + int(cursor.fetchone()["c"] or 0)
        except Exception:
            self.job_counter: int = 1000

    @classmethod
    def _is_permanent_session_error(cls, err_str: str) -> bool:
        up = (err_str or "").upper()
        return any(tok in up for tok in cls.PERMANENT_DEAD_ERRORS)

    def _add_worker_to_job_unique(self, job: dict, w: dict, cid: int) -> bool:
        """Append worker to job['workers'] ONLY if not already present (prevents duplicate counts)."""
        if any(existing["id"] == w["id"] for existing in job["workers"]):
            job["chat_ids"][w["id"]] = cid
            job["qty"] = len(job["workers"])
            return False
        job["workers"].append(w)
        job["chat_ids"][w["id"]] = cid
        job["qty"] = len(job["workers"])
        return True

    def _remove_worker_from_job_by_id(self, job: dict, wid: int):
        job["workers"] = [x for x in job["workers"] if x["id"] != wid]
        job["chat_ids"].pop(wid, None)
        job["qty"] = len(job["workers"])

    async def load_all_workers(self) -> tuple[int, int]:
        """Boot all saved VC sessions from SQLite. Returns (booted_count, failed_count)."""
        cursor.execute("SELECT * FROM vc_sessions ORDER BY id ASC")
        rows = cursor.fetchall()
        booted, failed = 0, 0
        for r in rows:
            ok = await self.start_single_worker(
                r["id"], r["session_string"], r["label"], r["phone"]
            )
            if ok:
                booted += 1
            else:
                failed += 1
        return booted, failed

    async def sync_and_repair_pool(self) -> tuple[int, int, int]:
        """
        One-Tap Sync & Repair Pool:
        Checks every session in SQLite `vc_sessions`; boots any that are missing from `self.workers`.
        Returns: (already_online, newly_booted, failed)
        """
        cursor.execute("SELECT * FROM vc_sessions ORDER BY id ASC")
        rows = cursor.fetchall()
        online_ids = {w["id"] for w in self.workers}
        already = 0
        booted = 0
        failed = 0
        sem = asyncio.Semaphore(5)

        async def _try_boot(r):
            nonlocal booted, failed
            async with sem:
                ok = await self.start_single_worker(
                    r["id"], r["session_string"], r["label"], r["phone"]
                )
                if ok:
                    booted += 1
                else:
                    failed += 1

        tasks = []
        for r in rows:
            if r["id"] in online_ids:
                already += 1
            else:
                tasks.append(_try_boot(r))
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        return already, booted, failed

    async def start_single_worker(
        self, db_id: int, session_str: str, label: str, phone: str = ""
    ) -> bool:
        if not VC_ENGINE_AVAILABLE:
            return False
        if any(w["id"] == db_id for w in self.workers):
            return True
        try:
            app = Client(
                f"vc_worker_{db_id}_{int(time.time())}",
                api_id=TG_API_ID,
                api_hash=TG_API_HASH,
                session_string=session_str,
                in_memory=True,
            )
            await app.start()
            call = PyTgCalls(app)
            self._bind_call_disconnect_hooks(db_id, call)
            await call.start()
            self.workers.append({
                "id": db_id,
                "phone": phone,
                "session_string": session_str,
                "client": app,
                "call": call,
                "active_chats": set(),
                "label": label,
            })
            self.timeout_strikes.pop(db_id, None)
            logger.info(f"REAL VC Worker Ready: {label} (ID #{db_id})")
            return True
        except Exception as e:
            logger.error(f"Failed VC Worker #{db_id} ({label}): {e}")
            await send_bot_log(
                "SESSION_BOOT_FAILED",
                pe("ALERT"),
                fields=[
                    ("Account", f"<code>{esc_html(label)}</code>"),
                    ("Error", f"<code>{esc_html(str(e)[:120])}</code>"),
                ],
            )
            return False

    def _bind_call_disconnect_hooks(self, db_id: int, call_obj):
        """Hook PyTgCalls disconnect/kicked/closed events so stale chat IDs clear instantly."""
        async def _clear_chat_from_worker(cid):
            if cid is None:
                return
            for w in list(self.workers):
                if w["id"] == db_id:
                    w["active_chats"].discard(cid)
                    self.watchdog_strikes.pop((db_id, cid), None)
                    break

        try:
            if hasattr(call_obj, "on_update"):
                @call_obj.on_update()
                async def _on_tgcalls_update(_, update):
                    cls_name = type(update).__name__.lower()
                    if any(k in cls_name for k in ("left", "kicked", "closed", "ended")):
                        cid = getattr(update, "chat_id", None)
                        await _clear_chat_from_worker(cid)
            else:
                for ev_name in ("on_kicked", "on_closed_voice_chat", "on_left"):
                    if hasattr(call_obj, ev_name):
                        dec = getattr(call_obj, ev_name)
                        @dec()
                        async def _on_legacy_dc(_, cid):
                            await _clear_chat_from_worker(cid)
        except Exception:
            pass

    async def _reconnect_worker(self, w: dict, reason: str = "Recovered after 3 timeouts") -> bool:
        """Cleanly restart a single worker's Client + PyTgCalls to wipe zombie C++/RAM call state."""
        wid = w["id"]
        label = w["label"]
        phone = w.get("phone", "")
        s_str = w.get("session_string", "")
        if not s_str:
            cursor.execute("SELECT session_string FROM vc_sessions WHERE id = ?", (wid,))
            row = cursor.fetchone()
            s_str = row["session_string"] if row else ""
        if not s_str:
            return False

        self.protected_workers.add(wid)
        self.reconnect_cooldowns[wid] = time.time()
        try:
            w["active_chats"].clear()
            for pair in list(self.watchdog_strikes.keys()):
                if pair[0] == wid:
                    self.watchdog_strikes.pop(pair, None)
            try:
                await w["client"].stop()
            except Exception:
                pass
            if w in self.workers:
                self.workers.remove(w)
            ok = await self.start_single_worker(wid, s_str, label, phone)
            if ok:
                logger.info(f"Worker {label} cleanly reconnected ({reason})")
                await send_bot_log(
                    "SESSION_AUTO_RECONNECTED",
                    pe("CHECK"),
                    fields=[
                        ("Account", f"<code>{esc_html(label)}</code>"),
                        ("Reason", f"<code>{esc_html(reason[:140])}</code>"),
                    ],
                )
            return ok
        finally:
            self.protected_workers.discard(wid)

    async def ping_and_verify_all_workers(self) -> tuple[int, list[dict], int]:
        """
        Parallel Health Check (Semaphore 10):
        - Removes ONLY permanent auth/ban errors (AuthKeyUnregistered, SessionRevoked, UserDeactivated, etc.).
        - Temporary timeouts (like DC-5 15s wait) are NEVER deleted; after 3 consecutive strikes, auto-reconnects!
        Returns: (alive_count, dead_list, timed_out_count)
        """
        alive = 0
        dead: list[dict] = []
        timed_out = 0
        sem = asyncio.Semaphore(10)
        lock = asyncio.Lock()

        async def _ping_one(w: dict):
            nonlocal alive, timed_out
            wid = w["id"]
            async with sem:
                try:
                    await asyncio.wait_for(w["client"].get_me(), timeout=12.0)
                    async with lock:
                        alive += 1
                        self.timeout_strikes.pop(wid, None)
                except Exception as e:
                    err_str = str(e)
                    if self._is_permanent_session_error(err_str):
                        try:
                            await w["client"].stop()
                        except Exception:
                            pass
                        async with lock:
                            dead.append({"id": wid, "label": w["label"], "error": err_str})
                            if w in self.workers:
                                self.workers.remove(w)
                        await send_bot_log(
                            "SESSION_DEAD_REMOVED",
                            pe("ALERT"),
                            fields=[
                                ("Account", f"<code>{esc_html(w['label'])}</code>"),
                                ("Permanent Error", f"<code>{esc_html(err_str[:120])}</code>"),
                            ],
                        )
                    else:
                        # Temporary network / DC timeout -> DO NOT DELETE!
                        async with lock:
                            timed_out += 1
                            strikes = self.timeout_strikes.get(wid, 0) + 1
                            self.timeout_strikes[wid] = strikes
                        if strikes >= 3 and not w["active_chats"]:
                            self.timeout_strikes[wid] = 0
                            await self._reconnect_worker(w)

        await asyncio.gather(*(_ping_one(w) for w in list(self.workers)), return_exceptions=True)
        return alive, dead, timed_out

    async def remove_worker(self, db_id: int):
        cursor.execute("DELETE FROM vc_sessions WHERE id = ?", (db_id,))
        db_conn.commit()
        for w in list(self.workers):
            if w["id"] == db_id:
                for cid in list(w["active_chats"]):
                    try:
                        await self._leave_worker_vc_call(w.get("call"), cid)
                    except Exception:
                        pass
                w["active_chats"].clear()
                try:
                    await w["client"].stop()
                except Exception:
                    pass
                self.workers.remove(w)

    def available_count(self) -> int:
        return len(self.workers)

    def total_active_streams(self) -> int:
        return sum(len(w["active_chats"]) for w in self.workers)

    def _is_worker_owned_by_active_job(
        self, wid: int, chat_id: int | str, exclude_job_id: str | None = None
    ) -> bool:
        """Return True if worker `wid` is currently assigned to any active job on `chat_id`."""
        for jid, j in list(self.active_jobs.items()):
            if exclude_job_id and jid == exclude_job_id:
                continue
            for w in list(j.get("workers", [])):
                if w["id"] == wid:
                    w_cid = j.get("chat_ids", {}).get(wid, j.get("chat_id_num"))
                    if w_cid == chat_id:
                        return True
        return False

    @staticmethod
    async def _get_worker_live_call_ids(call_obj) -> tuple[bool, set[int | str]]:
        """Query PyTgCalls for actual live call chat IDs (handles v2 & v3 async CallHolder)."""
        if call_obj is None:
            return False, set()
        live_cids: set[int | str] = set()
        got_valid = False
        for attr in ("calls", "active_calls"):
            try:
                raw_calls = getattr(call_obj, attr, None)
                if raw_calls is None:
                    continue
                if asyncio.iscoroutine(raw_calls):
                    raw_calls = await raw_calls
                if isinstance(raw_calls, dict):
                    got_valid = True
                    for k in raw_calls.keys():
                        if isinstance(k, (int, str)):
                            live_cids.add(k)
                    break
                elif isinstance(raw_calls, (list, set, tuple)):
                    got_valid = True
                    for item in raw_calls:
                        cid_attr = getattr(item, "chat_id", None)
                        if isinstance(cid_attr, (int, str)):
                            live_cids.add(cid_attr)
                        elif isinstance(item, (int, str)):
                            live_cids.add(item)
                    break
            except Exception:
                pass
        return got_valid, live_cids

    def eligible_workers_for_chat(
        self,
        chat_id: int | str,
        exclude_ids: set[int] | None = None,
        owner_job_id: str | None = None,
    ) -> list[dict]:
        """
        Return workers eligible to join `chat_id`:
        - Excludes workers already in `exclude_ids` or owned by another active job on `chat_id`.
        - Prioritizes clean workers (not in stale active_chats) first, while still allowing
          orphan workers from previous stopped/crashed sessions to be auto-reclaimed!
        """
        excl = exclude_ids or set()
        eligible = [
            w for w in self.workers
            if w["id"] not in excl
            and not self._is_worker_owned_by_active_job(w["id"], chat_id, exclude_job_id=owner_job_id)
        ]
        return sorted(eligible, key=lambda x: (1 if chat_id in x["active_chats"] else 0, len(x["active_chats"])))

    @staticmethod
    def _is_conference_call_link(invite_link: str) -> bool:
        low = (invite_link or "").strip().lower()
        return "t.me/call/" in low

    def _normalize_vc_target(self, invite_link: str) -> str:
        target = invite_link.strip()
        if self._is_conference_call_link(target):
            return target if target.startswith("http") else f"https://{target.lstrip('/')}"
        base_part = target.split("?")[0].strip().rstrip("/")
        if "t.me/c/" in base_part:
            after_c = base_part.split("t.me/c/")[-1].split("/")[0]
            if after_c.isdigit():
                return f"-100{after_c}"
        if "t.me/+" in base_part or "joinchat/" in base_part:
            return base_part
        if "t.me/" in base_part:
            slug = base_part.split("t.me/")[-1].split("/")[0].strip()
            if slug and not slug.startswith("+"):
                return slug
        if base_part.startswith("@"):
            return base_part[1:]
        return base_part

    async def _resolve_and_join_chat(self, client: Client, invite_link: str) -> tuple[int, str]:
        target = self._normalize_vc_target(invite_link)
        if target.startswith("-100") and target[1:].isdigit():
            cid_int = int(target)
            chat = await client.get_chat(cid_int)
            return chat.id, (chat.title or invite_link)

        try:
            chat = await client.join_chat(target)
            return chat.id, (chat.title or invite_link)
        except UserAlreadyParticipant:
            chat = await client.get_chat(target)
            return chat.id, (chat.title or invite_link)
        except Exception as e:
            err_up = str(e).upper()
            if "INVITE_REQUEST_SENT" in err_up or "REQUEST" in err_up or "APPROVE" in err_up:
                raise e
            chat = await client.get_chat(target)
            return chat.id, (chat.title or invite_link)

    async def _apply_mic_state(self, call, chat_id: int | str, muted: bool):
        if call is None or not isinstance(chat_id, (int, str)):
            return
        method_candidates = (
            ("mute_stream", "mute") if muted else ("unmute_stream", "unmute")
        )
        for m_name in method_candidates:
            if hasattr(call, m_name):
                try:
                    await getattr(call, m_name)(chat_id)
                    return
                except Exception:
                    pass

    async def _play_silent_stream(self, call, chat_id: int | str):
        if HAS_MEDIA_STREAM:
            stream = MediaStream(SILENT_WAV_PATH)
            if hasattr(call, "play"):
                await asyncio.wait_for(call.play(chat_id, stream), timeout=30.0)
            else:
                await asyncio.wait_for(call.join_group_call(chat_id, stream), timeout=30.0)
        else:
            await asyncio.wait_for(call.join_group_call(chat_id, AudioPiped(SILENT_WAV_PATH)), timeout=30.0)

    async def _join_single_worker_to_vc(
        self,
        w: dict,
        invite_link: str,
        mic_muted: bool = True,
        owner_job_id: str | None = None,
    ) -> tuple[bool, int | str | None, str, str]:
        chat_id = None
        wid = w["id"]
        self.protected_workers.add(wid)
        try:
            if self._is_conference_call_link(invite_link):
                chat_id = self._normalize_vc_target(invite_link)
                slug = chat_id.split("t.me/call/")[-1].split("?")[0][:12]
                chat_title = f"Private VC ({slug})"
            else:
                chat_id, chat_title = await asyncio.wait_for(
                    self._resolve_and_join_chat(w["client"], invite_link), timeout=25.0
                )

            # Never steal a worker that is actively owned by another running VC order on this chat
            if self._is_worker_owned_by_active_job(wid, chat_id, exclude_job_id=owner_job_id):
                return False, chat_id, chat_title, "ID busy in another active VC order"

            # Auto-reclaim orphan/stale session if this worker was left stuck in this VC earlier
            has_live_info, live_cids = await self._get_worker_live_call_ids(w.get("call"))
            is_orphan_stuck = (chat_id in w["active_chats"]) or (has_live_info and chat_id in live_cids)
            if is_orphan_stuck:
                await self._leave_worker_vc_call(w.get("call"), chat_id)
                w["active_chats"].discard(chat_id)
                await asyncio.sleep(1.0)

            w["active_chats"].add(chat_id)
            try:
                await self._play_silent_stream(w["call"], chat_id)
            except Exception as first_err:
                # Post-timeout / transient verification: if Telegram actually joined the ID, adopt it!
                has_after, live_after = await self._get_worker_live_call_ids(w.get("call"))
                if has_after and chat_id in live_after:
                    pass  # Already live in VC! Count & bill it properly.
                else:
                    err_low = f"{type(first_err).__name__} {first_err}".lower()
                    if isinstance(first_err, asyncio.TimeoutError) or any(
                        k in err_low for k in ("already", "groupcall", "call", "timeout", "timed out")
                    ):
                        await self._leave_worker_vc_call(w.get("call"), chat_id)
                        await asyncio.sleep(1.2)
                        await self._play_silent_stream(w["call"], chat_id)
                    else:
                        raise first_err

            await self._apply_mic_state(w["call"], chat_id, mic_muted)
            touch_chat_activity(chat_id, chat_title)
            self.watchdog_strikes.pop((wid, chat_id), None)
            return True, chat_id, chat_title, ""
        except Exception as e:
            if chat_id is not None:
                w["active_chats"].discard(chat_id)
            return False, None, invite_link, str(e)
        finally:
            self.protected_workers.discard(wid)

    async def _leave_worker_vc_call(self, call, chat_id: int | str) -> bool:
        """Leave VC call and verify `chat_id` is gone from PyTgCalls. Returns False if zombie-stuck."""
        if call is None or not isinstance(chat_id, (int, str)):
            return True
        for attempt in range(2):
            for method_name in ("leave_call", "leave_group_call"):
                if hasattr(call, method_name):
                    try:
                        await asyncio.wait_for(getattr(call, method_name)(chat_id), timeout=8.0)
                        break
                    except Exception:
                        pass
            has_info, live_cids = await self._get_worker_live_call_ids(call)
            if not has_info or chat_id not in live_cids:
                return True
            if attempt == 0:
                await asyncio.sleep(0.5)
        return False

    async def set_job_mic_state(self, job_id: str, muted: bool, actor_id: int = 0) -> bool:
        job = self.active_jobs.get(job_id)
        if not job:
            return False
        job["mic_muted"] = muted
        tasks = []
        for w in list(job["workers"]):
            cid = job["chat_ids"].get(w["id"])
            if cid is not None:
                tasks.append(self._apply_mic_state(w.get("call"), cid, muted))
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        await send_bot_log(
            "VC_MIC_TOGGLED",
            pe("MIC_OFF") if muted else pe("MIC_ON"),
            user=get_user(actor_id) if actor_id else get_user(job["user_id"]),
            fields=[
                ("Job ID", f"<code>{job_id}</code>"),
                ("Mic State", "Muted (OFF)" if muted else "Unmuted (ON)"),
            ],
        )
        return True

    async def set_all_jobs_mic_state(self, muted: bool, actor_id: int = 0):
        for jid in list(self.active_jobs.keys()):
            await self.set_job_mic_state(jid, muted, actor_id=actor_id)

    async def add_member_to_job(self, job_id: str, actor_id: int = 0) -> tuple[bool, str]:
        job = self.active_jobs.get(job_id)
        if not job:
            return False, "VC order active nahi hai."
        job_lock = job.setdefault("lock", asyncio.Lock())
        async with job_lock:
            job = self.active_jobs.get(job_id)
            if not job:
                return False, "VC order active nahi hai."
            cid = job["chat_id_num"]
            already_in_job = {x["id"] for x in job["workers"]}
            eligible = self.eligible_workers_for_chat(cid, exclude_ids=already_in_job, owner_job_id=job_id)
            if not eligible:
                return False, "Koi aur extra VC ID available nahi hai!"

            last_err = ""
            for w in eligible:
                ok, joined_cid, _, err_s = await self._join_single_worker_to_vc(
                    w, job["link"], mic_muted=job.get("mic_muted", True), owner_job_id=job_id
                )
                if not ok:
                    last_err = err_s or last_err
                if ok and joined_cid is not None:
                    self._add_worker_to_job_unique(job, w, joined_cid)
                    job.setdefault("joined_at", {})[w["id"]] = time.time()
                    job["target_qty"] = max(job.get("target_qty", 1) + 1, len(job["workers"]))
                    cursor.execute("UPDATE vc_history SET qty = ? WHERE job_id = ?", (job["qty"], job_id))
                    db_conn.commit()
                    await send_bot_log(
                        "VC_MEMBER_ADDED",
                        pe("PLUS"),
                        user=get_user(actor_id) if actor_id else get_user(job["user_id"]),
                        fields=[("Job ID", f"<code>{job_id}</code>"), ("New Count", f"<code>{job['qty']} IDs</code>")],
                    )
                    return True, f"Added {w['label']} (Now {job['qty']} IDs live)"
            return False, f"Extra ID join nahi ho payi ({last_err[:65] if last_err else 'account restricted/busy'})." 

    async def remove_member_from_job(self, job_id: str, actor_id: int = 0) -> tuple[bool, str]:
        job = self.active_jobs.get(job_id)
        if not job:
            return False, "VC order active nahi hai."
        job_lock = job.setdefault("lock", asyncio.Lock())
        async with job_lock:
            job = self.active_jobs.get(job_id)
            if not job:
                return False, "VC order active nahi hai."
            if len(job["workers"]) <= 1:
                return False, "Kam se kam 1 ID honi chahiye (poora band karne ke liye Stop dabayein)."

            w = job["workers"].pop()
            cid = job["chat_ids"].pop(w["id"], job["chat_id_num"])
            job.get("joined_at", {}).pop(w["id"], None)
            self.drop_strikes.pop((job_id, w["id"]), None)
            self.protected_workers.add(w["id"])
            try:
                await self._leave_worker_vc_call(w.get("call"), cid)
            finally:
                if cid is not None:
                    w["active_chats"].discard(cid)
                self.protected_workers.discard(w["id"])

            job["qty"] = len(job["workers"])
            job["target_qty"] = max(1, min(job.get("target_qty", job["qty"]) - 1, job["qty"]))
            cursor.execute("UPDATE vc_history SET qty = ? WHERE job_id = ?", (job["qty"], job_id))
            db_conn.commit()
            await send_bot_log(
                "VC_MEMBER_REMOVED",
                pe("MINUS"),
                user=get_user(actor_id) if actor_id else get_user(job["user_id"]),
                fields=[("Job ID", f"<code>{job_id}</code>"), ("New Count", f"<code>{job['qty']} IDs</code>")],
            )
            return True, f"Removed {w['label']} (Now {job['qty']} IDs live)"

    async def extend_job_time(self, job_id: str, extra_mins: int, actor_id: int = 0) -> tuple[bool, str]:
        job = self.active_jobs.get(job_id)
        if not job:
            return False, "VC order active nahi hai."

        uid = job["user_id"]
        if not is_admin(uid) and not is_admin(actor_id):
            rem_mins = max(1, int((job["end_time"] - time.time()) / 60) + 1)
            needed_total = round((rem_mins + extra_mins) * len(job["workers"]) * get_cost_per_id_min(), 2)
            u = get_user(uid)
            bal = u["credits"] if u else 0.0
            if bal < needed_total:
                return False, f"Insufficient Balance! Extra {extra_mins}m ke liye kam se kam {fmt_num(needed_total)} Cr chahiye (Aapke paas {fmt_num(bal)} Cr hain)."

        job["end_time"] += extra_mins * 60
        job["duration_mins"] += extra_mins
        job["low_bal_warned"] = False
        cursor.execute("UPDATE vc_history SET duration_mins = ? WHERE job_id = ?", (job["duration_mins"], job_id))
        db_conn.commit()
        await send_bot_log(
            "VC_TIME_EXTENDED",
            pe("TIMER"),
            user=get_user(actor_id) if actor_id else get_user(uid),
            fields=[("Job ID", f"<code>{job_id}</code>"), ("Added Time", f"<code>+{extra_mins} Mins</code>")],
        )
        return True, f"+{extra_mins} Mins added!"

    async def _refresh_job_panel_ui(self, job_id: str):
        """Auto-refresh the user's/admin's Live VC Control Panel message in PM after background updates."""
        job = self.active_jobs.get(job_id)
        if not job:
            return
        p_cid = job.get("panel_chat_id")
        p_mid = job.get("panel_msg_id")
        if not p_cid or not p_mid:
            return
        try:
            text, kb = build_live_vc_control_view(job_id, back_to_admin=bool(job.get("panel_is_admin", False)))
            if text:
                await bot.edit_message_text(
                    chat_id=p_cid,
                    message_id=p_mid,
                    text=text,
                    reply_markup=kb,
                    parse_mode="HTML",
                    disable_web_page_preview=True,
                )
        except Exception:
            pass

    async def _refill_job_to_target(self, job_id: str, silent: bool = True) -> int:
        """
        Full-Pool Parallel Refill (Zero `eligible[:3]` cutoff!):
        Tries ALL eligible workers across up to 2 passes to restore `job['workers']` back to
        `job['target_qty']`. Serialized with `job['refill_lock']` & `job['lock']`.
        """
        job = self.active_jobs.get(job_id)
        if not job:
            return 0
        refill_lock = job.setdefault("refill_lock", asyncio.Lock())
        if refill_lock.locked():
            return 0

        async with refill_lock:
            total_added = 0
            for pass_idx in range(2):
                job = self.active_jobs.get(job_id)
                if not job:
                    break
                target_qty = max(1, job.get("target_qty", len(job["workers"])))
                missing = target_qty - len(job["workers"])
                if missing <= 0:
                    break

                cid = job["chat_id_num"]
                already_in_job = {x["id"] for x in job["workers"]}
                eligible = self.eligible_workers_for_chat(cid, exclude_ids=already_in_job, owner_job_id=job_id)
                if not eligible:
                    break

                sem = asyncio.Semaphore(6)
                job_lock = job.setdefault("lock", asyncio.Lock())
                pass_added = 0

                async def _try_one(w: dict):
                    nonlocal pass_added, total_added
                    async with sem:
                        cur_job = self.active_jobs.get(job_id)
                        if not cur_job:
                            return
                        if len(cur_job["workers"]) >= max(1, cur_job.get("target_qty", 1)):
                            return
                        ok, joined_cid, _, _ = await self._join_single_worker_to_vc(
                            w, cur_job["link"], mic_muted=cur_job.get("mic_muted", True), owner_job_id=job_id
                        )
                        if not ok or joined_cid is None:
                            return
                        async with job_lock:
                            cur_job2 = self.active_jobs.get(job_id)
                            if not cur_job2 or len(cur_job2["workers"]) >= max(1, cur_job2.get("target_qty", 1)):
                                await self._leave_worker_vc_call(w.get("call"), joined_cid)
                                w["active_chats"].discard(joined_cid)
                                return
                            if self._add_worker_to_job_unique(cur_job2, w, joined_cid):
                                cur_job2.setdefault("joined_at", {})[w["id"]] = time.time()
                                self.drop_strikes.pop((job_id, w["id"]), None)
                                pass_added += 1
                                total_added += 1

                # Try in waves across the ENTIRE eligible pool
                idx = 0
                while idx < len(eligible):
                    cur_job = self.active_jobs.get(job_id)
                    if not cur_job:
                        break
                    need_now = max(1, cur_job.get("target_qty", 1)) - len(cur_job["workers"])
                    if need_now <= 0:
                        break
                    batch = eligible[idx : idx + max(need_now, 8)]
                    idx += len(batch)
                    await asyncio.gather(*(_try_one(w) for w in batch), return_exceptions=True)

                cur_job = self.active_jobs.get(job_id)
                if not cur_job or len(cur_job["workers"]) >= max(1, cur_job.get("target_qty", 1)):
                    break
                if pass_idx == 0:
                    await asyncio.sleep(2.0)

            job = self.active_jobs.get(job_id)
            if total_added > 0 and job:
                cursor.execute("UPDATE vc_history SET qty = ? WHERE job_id = ?", (len(job["workers"]), job_id))
                db_conn.commit()
                track_task(self._refresh_job_panel_ui(job_id))
                if not silent:
                    await send_bot_log(
                        "VC_SHORTFALL_AUTO_FILLED",
                        pe("CHECK"),
                        user=get_user(job["user_id"]),
                        fields=[
                            ("Job ID", f"<code>{job_id}</code>"),
                            ("Auto-Filled", f"<code>+{total_added} IDs</code>"),
                            ("Now Live", f"<code>{len(job['workers'])}/{job.get('target_qty', len(job['workers']))} IDs</code>"),
                        ],
                    )
            return total_added

    async def _retry_shortfall_after_delay(self, job_id: str, delay_secs: float = 15.0):
        """15s Smart Auto-Retry for missing IDs after an initial join shortfall."""
        try:
            await asyncio.sleep(delay_secs)
            if job_id not in self.active_jobs:
                return
            await self._refill_job_to_target(job_id, silent=False)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.warning(f"Shortfall auto-retry error for {job_id}: {e}")

    async def toggle_dynamic_mode(self, job_id: str) -> tuple[bool, bool, int]:
        """
        Toggle Dynamic Mode cleanly:
        - ON: starts self-healing dynamic join loop.
        - OFF: cancels & awaits dynamic loop cleanly, then IMMEDIATELY refills any missing IDs
          back to `target_qty` before returning!
        Returns: (ok, is_now_on, refilled_count)
        """
        job = self.active_jobs.get(job_id)
        if not job:
            return False, False, 0
        new_state = not job.get("dynamic_mode", False)
        job["dynamic_mode"] = new_state
        if new_state:
            if not job.get("dyn_task") or job["dyn_task"].done():
                job["dyn_task"] = track_task(self._dynamic_join_loop(job_id))
            return True, True, 0
        else:
            dyn_t = job.get("dyn_task")
            if dyn_t and not dyn_t.done():
                dyn_t.cancel()
                try:
                    await asyncio.wait_for(asyncio.shield(dyn_t), timeout=4.0)
                except (asyncio.CancelledError, asyncio.TimeoutError, Exception):
                    pass
            # Immediately compensate & restore full target_qty!
            refilled = await self._refill_job_to_target(job_id, silent=True)
            return True, False, refilled

    async def _dynamic_join_loop(self, job_id: str):
        """
        Zero-Drift Dynamic Joining Loop (v6.5):
        - NEVER drops any ID if current count < target_qty (heals back to target_qty first!).
        - Protects mutations with per-job `lock`.
        - Uses safe 2.5-3.5s cooldown before rejoining a just-left worker.
        - NEVER breaks on a single failed join; retries across entire eligible pool up to 3 rounds.
        """
        try:
            while job_id in self.active_jobs:
                await asyncio.sleep(random.uniform(9.0, 12.0))
                job = self.active_jobs.get(job_id)
                if not job or not job.get("dynamic_mode", False):
                    return
                if not job["workers"]:
                    await self._refill_job_to_target(job_id, silent=True)
                    continue

                cid = job["chat_id_num"]
                target_qty = max(1, job.get("target_qty", len(job["workers"])))

                # RULE 1: Never drop while under target_qty — refill first!
                if len(job["workers"]) < target_qty:
                    await self._refill_job_to_target(job_id, silent=True)
                    continue

                job_lock = job.setdefault("lock", asyncio.Lock())
                leaving_list: list[dict] = []
                async with job_lock:
                    job = self.active_jobs.get(job_id)
                    if not job or not job.get("dynamic_mode", False) or not job["workers"]:
                        return
                    churn_count = 2 if (len(job["workers"]) >= 3 and random.random() < 0.5) else 1
                    leaving_list = random.sample(job["workers"], min(churn_count, len(job["workers"])))
                    for lw in leaving_list:
                        self.protected_workers.add(lw["id"])
                        try:
                            await self._leave_worker_vc_call(lw.get("call"), cid)
                        except Exception:
                            pass
                        finally:
                            lw["active_chats"].discard(cid)
                            self._remove_worker_from_job_by_id(job, lw["id"])
                            job.get("joined_at", {}).pop(lw["id"], None)
                            self.protected_workers.discard(lw["id"])
                        await asyncio.sleep(0.5)

                # Safe cooldown so Telegram/NTgCalls releases the leaving peer cleanly
                await asyncio.sleep(random.uniform(2.5, 3.5))

                # RULE 2: Rejoin back to target_qty — NEVER break on 1 error; up to 3 rounds!
                leaving_ids = {x["id"] for x in leaving_list}
                for retry_round in range(3):
                    job = self.active_jobs.get(job_id)
                    if not job or not job.get("dynamic_mode", False):
                        return
                    target_qty = max(1, job.get("target_qty", len(job["workers"])))
                    if len(job["workers"]) >= target_qty:
                        break

                    already_in_job = {x["id"] for x in job["workers"]}
                    eligible = self.eligible_workers_for_chat(cid, exclude_ids=already_in_job, owner_job_id=job_id)
                    fresh_eligible = [w for w in eligible if w["id"] not in leaving_ids]
                    rejoin_pool = fresh_eligible + [w for w in eligible if w["id"] in leaving_ids]
                    random.shuffle(fresh_eligible)
                    rejoin_pool = fresh_eligible + [w for w in eligible if w["id"] in leaving_ids]

                    for jw in rejoin_pool:
                        job = self.active_jobs.get(job_id)
                        if not job or not job.get("dynamic_mode", False):
                            return
                        target_qty = max(1, job.get("target_qty", len(job["workers"])))
                        if len(job["workers"]) >= target_qty:
                            break

                        ok, joined_cid, _, _ = await self._join_single_worker_to_vc(
                            jw, job["link"], mic_muted=job.get("mic_muted", True), owner_job_id=job_id
                        )
                        if ok and joined_cid is not None:
                            async with job_lock:
                                cur_j = self.active_jobs.get(job_id)
                                if not cur_j or len(cur_j["workers"]) >= max(1, cur_j.get("target_qty", 1)):
                                    await self._leave_worker_vc_call(jw.get("call"), joined_cid)
                                    jw["active_chats"].discard(joined_cid)
                                    break
                                self._add_worker_to_job_unique(cur_j, jw, joined_cid)
                                cur_j.setdefault("joined_at", {})[jw["id"]] = time.time()
                            await asyncio.sleep(random.uniform(1.2, 2.2))

                    job = self.active_jobs.get(job_id)
                    if not job or len(job["workers"]) >= max(1, job.get("target_qty", 1)):
                        break
                    await asyncio.sleep(1.5)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"Dynamic join loop error for {job_id}: {e}")

    async def dispatch_vc_order(
        self,
        user_id: int,
        invite_link: str,
        requested_qty: int,
        duration_mins: int,
        mic_muted: bool = True,
        dynamic_mode: bool = False,
        progress_msg: types.Message | None = None,
        join_token: str | None = None,
    ) -> tuple[str | None, int, str, bool]:
        candidate_workers = sorted(self.workers, key=lambda x: len(x["active_chats"]))
        selected_pool = candidate_workers[: max(requested_qty, len(candidate_workers))]

        token = join_token or f"JT_{int(time.time() * 1000)}_{user_id}"
        session = {
            "token": token,
            "user_id": user_id,
            "cancelled": False,
            "attempted": 0,
            "joined": 0,
            "total": requested_qty,
        }
        self.joining_sessions[token] = session

        joined_workers: list[dict] = []
        joined_ids: set[int] = set()
        worker_chat_ids: dict[int, int] = {}
        shortfall_reasons: list[str] = []
        last_error = ""
        resolved_title = invite_link
        resolved_cid = 0
        lock = asyncio.Lock()
        sem = asyncio.Semaphore(10)
        last_ui_update = 0.0

        async def update_progress_ui(force: bool = False):
            nonlocal last_ui_update
            if progress_msg is None:
                return
            now_t = time.time()
            if not force and (now_t - last_ui_update) < 1.1:
                return
            last_ui_update = now_t
            bar, pct = make_progress_bar(len(joined_workers), requested_qty, length=10)
            mic_txt = f"{pe('MIC_OFF')} Muted" if mic_muted else f"{pe('MIC_ON')} Unmuted"
            dyn_txt = f"{pe('DYNAMIC')} ON" if dynamic_mode else "OFF"
            kb = InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="❌ Cancel Joining", callback_data=f"canceljoin_{token}", style="danger")]
                ]
            )
            try:
                await safe_edit(
                    progress_msg,
                    f"<blockquote>{pe('BOLT')} <b>FAST JOINING VC IN PROGRESS...</b>\n\n"
                    f"{pe('LINK')} <b>Target:</b> <code>{esc_html(invite_link)}</code>\n"
                    f"{pe('WOLF')} <b>Progress:</b> <code>{len(joined_workers)}/{requested_qty} IDs Joined</code>\n"
                    f"<code>{bar} {pct}%</code>\n\n"
                    f"🎙️ <b>Mic:</b> {mic_txt} | 🔄 <b>Dynamic:</b> {dyn_txt}\n"
                    f"<i>Parallel high-speed joining active... Beech mein bhi cancel kar sakte hain.</i></blockquote>",
                    reply_markup=kb,
                )
            except Exception:
                pass

        await update_progress_ui(force=True)

        async def worker_task(w: dict):
            nonlocal last_error, resolved_title, resolved_cid
            async with sem:
                if session["cancelled"]:
                    return
                async with lock:
                    if len(joined_workers) >= requested_qty or w["id"] in joined_ids:
                        return
                ok, cid, ctitle, err = await self._join_single_worker_to_vc(
                    w, invite_link, mic_muted=mic_muted
                )
                async with lock:
                    session["attempted"] += 1
                    if session["cancelled"]:
                        if ok and cid is not None:
                            await self._leave_worker_vc_call(w.get("call"), cid)
                            w["active_chats"].discard(cid)
                        return
                    if ok and cid is not None:
                        if len(joined_workers) < requested_qty and w["id"] not in joined_ids:
                            joined_workers.append(w)
                            joined_ids.add(w["id"])
                            worker_chat_ids[w["id"]] = cid
                            resolved_title = ctitle
                            resolved_cid = cid
                            session["joined"] = len(joined_workers)
                        else:
                            await self._leave_worker_vc_call(w.get("call"), cid)
                            w["active_chats"].discard(cid)
                    else:
                        last_error = err
                        shortfall_reasons.append(f"{w['label']}: {str(err)[:55]}")
                track_task(update_progress_ui(force=False))

        wave_size = 12
        idx = 0
        while idx < len(selected_pool) and len(joined_workers) < requested_qty and not session["cancelled"]:
            needed = requested_qty - len(joined_workers)
            batch = selected_pool[idx : idx + max(needed, wave_size)]
            idx += len(batch)
            await asyncio.gather(*(worker_task(w) for w in batch), return_exceptions=True)

        self.joining_sessions.pop(token, None)

        if session["cancelled"]:
            for w in joined_workers:
                cid = worker_chat_ids.get(w["id"])
                try:
                    await self._leave_worker_vc_call(w.get("call"), cid)
                finally:
                    if cid is not None:
                        w["active_chats"].discard(cid)
            await send_bot_log(
                "VC_JOIN_CANCELLED",
                pe("ALERT"),
                user=get_user(user_id),
                fields=[("Target", f"<code>{esc_html(invite_link)}</code>")],
            )
            return None, 0, "Cancelled by user during joining", True

        if not joined_workers:
            return None, 0, last_error or "No eligible IDs could join the VC", False

        start_fee = 0.0 if is_admin(user_id) else max(0.0, get_setting("vc_start_fee", float))
        if start_fee > 0:
            cursor.execute(
                "UPDATE users SET credits = MAX(0, credits - ?), total_credits_spent = total_credits_spent + ? WHERE user_id = ?",
                (start_fee, start_fee, user_id),
            )

        self.job_counter += 1
        job_id = f"VC_{self.job_counter}"
        total_seconds = max(10, int(duration_mins * 60))
        end_time = time.time() + total_seconds

        cursor.execute(
            """
            INSERT OR REPLACE INTO vc_history
            (job_id, user_id, target_link, qty, duration_mins, cost_credits, fine_deducted, scheduled_ist, status)
            VALUES (?, ?, ?, ?, ?, ?, 0.0, ?, 'ACTIVE')
            """,
            (
                job_id,
                user_id,
                f"{resolved_title} ({invite_link})",
                len(joined_workers),
                duration_mins,
                start_fee,
                full_date_ist(),
            ),
        )
        cursor.execute("UPDATE users SET orders_count = orders_count + 1 WHERE user_id = ?", (user_id,))
        db_conn.commit()
        touch_chat_activity(resolved_cid, resolved_title)

        job_obj = {
            "job_id": job_id,
            "user_id": user_id,
            "link": invite_link,
            "title": resolved_title,
            "chat_id_num": resolved_cid,
            "target_qty": requested_qty,
            "qty": len(joined_workers),
            "duration_mins": duration_mins,
            "start_fee": start_fee,
            "cost": start_fee,
            "minutes_billed": 0,
            "low_bal_warned": False,
            "mic_muted": mic_muted,
            "dynamic_mode": dynamic_mode,
            "end_time": end_time,
            "workers": joined_workers,
            "chat_ids": worker_chat_ids,
            "joined_at": {w["id"]: time.time() for w in joined_workers},
            "lock": asyncio.Lock(),
            "refill_lock": asyncio.Lock(),
            "task": None,
            "dyn_task": None,
        }
        self.active_jobs[job_id] = job_obj
        job_obj["task"] = track_task(self._per_minute_billing_and_timer(job_id))
        if dynamic_mode:
            job_obj["dyn_task"] = track_task(self._dynamic_join_loop(job_id))

        await send_bot_log(
            "VC_ORDER_LIVE",
            pe("ROCKET"),
            user=get_user(user_id),
            fields=[
                ("Job ID", f"<code>{job_id}</code>"),
                ("Target", f"<code>{esc_html(resolved_title)}</code>"),
                ("Accounts", f"<code>{len(joined_workers)}/{requested_qty} IDs</code>"),
                ("Duration", f"<code>{duration_mins} Mins</code>"),
                ("Start Fee", f"<code>{fmt_num(start_fee)} Cr</code>"),
                ("Mic", "Muted" if mic_muted else "Unmuted"),
                ("Dynamic", "ON" if dynamic_mode else "OFF"),
            ],
            extra_id_tags=[resolved_cid] if isinstance(resolved_cid, int) and resolved_cid else None,
        )

        # SHORTFALL HANDLING: Simple notice to User + Technical Log to Admin + 15s Smart Auto-Retry
        if len(joined_workers) < requested_qty:
            missing_cnt = requested_qty - len(joined_workers)
            try:
                await bot.send_message(
                    user_id,
                    f"<blockquote>{pe('ALERT')} <b>ORDER UPDATE ({job_id})</b>\n\n"
                    f"<code>{len(joined_workers)}/{requested_qty} IDs</code> VC mein join ho gayi hain "
                    f"(<code>{missing_cnt} ID</code> abhi join nahi ho payi).\n"
                    f"{pe('COIN')} <i>Chinta na karein — billing sirf live chal rahi IDs ke hisab se hi hogi, aur bot 15s mein ek baar dobara try karega!</i></blockquote>",
                    parse_mode="HTML",
                )
            except Exception:
                pass
            sample_errs = "\n".join(shortfall_reasons[:5]) or "Pool exhausted / temporary error"
            await send_bot_log(
                "VC_JOIN_SHORTFALL",
                pe("ALERT"),
                user=get_user(user_id),
                fields=[
                    ("Job ID", f"<code>{job_id}</code>"),
                    ("Joined", f"<code>{len(joined_workers)}/{requested_qty} IDs</code> (Missing: {missing_cnt})"),
                    ("Reasons", f"<code>{esc_html(sample_errs[:350])}</code>"),
                ],
            )
            track_task(self._retry_shortfall_after_delay(job_id, delay_secs=15.0))

        return job_id, len(joined_workers), "", False

    async def enforce_user_credit_cut(self, user_id: int):
        if is_admin(user_id):
            return
        u = get_user(user_id)
        bal = u["credits"] if u else 0.0
        for jid, job in list(self.active_jobs.items()):
            if job["user_id"] != user_id:
                continue
            per_min_cost = round(max(1, len(job["workers"])) * get_cost_per_id_min(), 2)
            if bal < per_min_cost:
                try:
                    await bot.send_message(
                        user_id,
                        f"<blockquote>{pe('ALERT')} <b>INSUFFICIENT BALANCE — VC STOPPED IMMEDIATELY!</b>\n\n"
                        f"🆔 <b>Job ID:</b> <code>{jid}</code>\n"
                        f"{pe('COIN')} <b>Current Balance:</b> <code>{fmt_num(bal)} Cr</code>\n"
                        f"💸 <b>Required / Min:</b> <code>{fmt_num(per_min_cost)} Cr</code>\n"
                        f"<i>Wallet balance kam hone ke karan saari IDs ne VC chhod diya hai.</i></blockquote>",
                        reply_markup=make_nav_kb("deposit_menu", "💳 Deposit Credits"),
                        parse_mode="HTML",
                    )
                except Exception:
                    pass
                await self.stop_vc_job(jid, notify_user=False, auto_expired=True)

    async def _per_minute_billing_and_timer(self, job_id: str):
        try:
            elapsed_in_min = 0.0
            while job_id in self.active_jobs:
                job = self.active_jobs.get(job_id)
                if not job:
                    return
                remaining = job["end_time"] - time.time()
                if remaining <= 0:
                    await self.stop_vc_job(job_id, notify_user=True, auto_expired=True)
                    return

                step = min(15.0, remaining, 60.0 - elapsed_in_min)
                await asyncio.sleep(step)
                elapsed_in_min += step

                job = self.active_jobs.get(job_id)
                if not job:
                    return

                uid = job["user_id"]
                live_ids = len(job["workers"])
                touch_chat_activity(job["chat_id_num"], job["title"])

                if not is_admin(uid) and live_ids > 0:
                    u_now = get_user(uid)
                    bal_now = u_now["credits"] if u_now else 0.0
                    per_min_rate = live_ids * get_cost_per_id_min()
                    needed_now = round(per_min_rate * (elapsed_in_min / 60.0), 2)
                    if bal_now < needed_now:
                        await self.enforce_user_credit_cut(uid)
                        return

                    # 2-Minute Low-Balance Warning Alert (once per job)
                    if (
                        not job.get("low_bal_warned", False)
                        and per_min_rate > 0
                        and remaining > 120
                        and bal_now <= (per_min_rate * 2.1)
                    ):
                        job["low_bal_warned"] = True
                        try:
                            await bot.send_message(
                                uid,
                                f"<blockquote>{pe('BELL')} <b>LOW BALANCE WARNING (2 MINS LEFT)!</b>\n\n"
                                f"🆔 <b>Live Job:</b> <code>{job_id}</code> ({live_ids} IDs)\n"
                                f"{pe('COIN')} <b>Wallet Balance:</b> <code>{fmt_num(bal_now)} Cr</code>\n"
                                f"💸 <b>Rate:</b> <code>{fmt_num(per_min_rate)} Cr/min</code>\n\n"
                                f"<i>~2 minute mein balance khatam hone par VC auto-stop ho jayega. Abhi deposit karein!</i></blockquote>",
                                reply_markup=make_nav_kb("deposit_menu", "💳 Deposit Now"),
                                parse_mode="HTML",
                            )
                        except Exception:
                            pass

                if elapsed_in_min >= 59.5 or time.time() >= job["end_time"]:
                    frac = min(1.0, elapsed_in_min / 60.0)
                    elapsed_in_min = 0.0
                    if not is_admin(uid) and live_ids > 0:
                        chunk_cost = round(live_ids * get_cost_per_id_min() * frac, 2)
                        u = get_user(uid)
                        bal = u["credits"] if u else 0.0
                        if bal < chunk_cost:
                            deducted = round(bal, 2)
                            cursor.execute(
                                "UPDATE users SET credits = 0, total_credits_spent = total_credits_spent + ?, total_vc_minutes = total_vc_minutes + 1 WHERE user_id = ?",
                                (deducted, uid),
                            )
                            job["cost"] = round(job["cost"] + deducted, 2)
                            job["minutes_billed"] += 1
                            cursor.execute("UPDATE vc_history SET cost_credits = ? WHERE job_id = ?", (job["cost"], job_id))
                            db_conn.commit()
                            try:
                                await bot.send_message(
                                    uid,
                                    f"<blockquote>{pe('ALERT')} <b>BALANCE EXHAUSTED — VC AUTO-STOPPED!</b>\n\n"
                                    f"🆔 <b>Job ID:</b> <code>{job_id}</code>\n"
                                    f"⏱️ <b>Minutes Ran:</b> <code>{job['minutes_billed']}m</code>\n"
                                    f"💸 <b>Total Billed:</b> <code>{fmt_num(job['cost'])} Cr</code></blockquote>",
                                    reply_markup=make_nav_kb("deposit_menu", "💳 Deposit Credits"),
                                    parse_mode="HTML",
                                )
                            except Exception:
                                pass
                            await self.stop_vc_job(job_id, notify_user=False, auto_expired=True)
                            return

                        cursor.execute(
                            "UPDATE users SET credits = credits - ?, total_credits_spent = total_credits_spent + ?, total_vc_minutes = total_vc_minutes + 1 WHERE user_id = ?",
                            (chunk_cost, chunk_cost, uid),
                        )
                        job["cost"] = round(job["cost"] + chunk_cost, 2)
                        job["minutes_billed"] += 1
                        cursor.execute("UPDATE vc_history SET cost_credits = ? WHERE job_id = ?", (job["cost"], job_id))
                        db_conn.commit()
                    else:
                        job["minutes_billed"] += 1

                if time.time() >= job["end_time"]:
                    await self.stop_vc_job(job_id, notify_user=True, auto_expired=True)
                    return
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"Billing timer error for {job_id}: {e}")

    def schedule_future_vc_order(
        self,
        user_id: int,
        invite_link: str,
        req_qty: int,
        duration_mins: int,
        mic_muted: bool,
        dynamic_mode: bool,
        delay_secs: float,
        target_ist_str: str,
    ) -> str:
        self.job_counter += 1
        sched_id = f"SCHED_{self.job_counter}"
        cursor.execute(
            """
            INSERT OR REPLACE INTO vc_history
            (job_id, user_id, target_link, qty, duration_mins, cost_credits, fine_deducted, scheduled_ist, status)
            VALUES (?, ?, ?, ?, ?, 0.0, 0.0, ?, 'SCHEDULED')
            """,
            (sched_id, user_id, invite_link, req_qty, duration_mins, target_ist_str),
        )
        db_conn.commit()

        task = track_task(
            self._run_scheduled_job(
                sched_id, user_id, invite_link, req_qty, duration_mins, mic_muted, dynamic_mode, delay_secs, target_ist_str
            )
        )
        self.scheduled_jobs[sched_id] = {
            "job_id": sched_id,
            "user_id": user_id,
            "link": invite_link,
            "qty": req_qty,
            "duration_mins": duration_mins,
            "mic_muted": mic_muted,
            "dynamic_mode": dynamic_mode,
            "run_at_ist": target_ist_str,
            "task": task,
        }
        return sched_id

    async def _run_scheduled_job(
        self, sched_id, user_id, link, req_qty, duration_mins, mic_muted, dynamic_mode, delay_secs, target_ist_str
    ):
        try:
            await asyncio.sleep(delay_secs)
            self.scheduled_jobs.pop(sched_id, None)
            if is_service_stopped() or is_user_banned(user_id):
                cursor.execute("UPDATE vc_history SET status = 'CANCELLED_MAINT' WHERE job_id = ?", (sched_id,))
                db_conn.commit()
                return

            if not is_admin(user_id):
                start_fee = max(0.0, get_setting("vc_start_fee", float))
                min_req = round(start_fee + (req_qty * get_cost_per_id_min()), 2)
                u = get_user(user_id)
                if not u or u["credits"] < min_req:
                    cursor.execute("UPDATE vc_history SET status = 'FAILED_LOW_BAL' WHERE job_id = ?", (sched_id,))
                    db_conn.commit()
                    await bot.send_message(
                        user_id,
                        f"<blockquote>{pe('ALERT')} Scheduled VC <code>{sched_id}</code> cancel ho gaya — balance kam hai.</blockquote>",
                        parse_mode="HTML",
                    )
                    return

            job_id, actual_joined, err_reason, _ = await self.dispatch_vc_order(
                user_id, link, req_qty, duration_mins, mic_muted=mic_muted, dynamic_mode=dynamic_mode
            )
            if actual_joined == 0:
                fine_amt = get_setting("vc_request_fine", float) if not is_admin(user_id) else 0.0
                is_req_fail = any(k in (err_reason or "").lower() for k in ["request", "approve", "invite_request"])
                if is_req_fail and fine_amt > 0:
                    cursor.execute(
                        "UPDATE users SET credits = MAX(0, credits - ?), fines_paid = fines_paid + ? WHERE user_id = ?",
                        (fine_amt, fine_amt, user_id),
                    )
                    cursor.execute(
                        "UPDATE vc_history SET status = 'FAILED_FINED', fine_deducted = ? WHERE job_id = ?",
                        (fine_amt, sched_id),
                    )
                    db_conn.commit()
                    await bot.send_message(
                        user_id,
                        f"<blockquote>{pe('ALERT')} <b>SCHEDULED VC FAILED (JOIN-REQUEST FINE)!</b>\n⚖️ Fine: <code>-{fmt_num(fine_amt)} Cr</code></blockquote>",
                        parse_mode="HTML",
                    )
                    return
                cursor.execute("UPDATE vc_history SET status = 'FAILED' WHERE job_id = ?", (sched_id,))
                db_conn.commit()
                await bot.send_message(
                    user_id,
                    f"<blockquote>❌ Scheduled VC <code>{sched_id}</code> Failed: <code>{esc_html(err_reason)}</code></blockquote>",
                    parse_mode="HTML",
                )
                return

            cursor.execute("UPDATE vc_history SET status = 'EXECUTED' WHERE job_id = ?", (sched_id,))
            db_conn.commit()
            await bot.send_message(
                user_id,
                f"<blockquote>{pe('BELL')} <b>SCHEDULED VC STARTED!</b>\n🆔 <code>{job_id}</code> | 🤖 <code>{actual_joined}/{req_qty} IDs</code></blockquote>",
                reply_markup=InlineKeyboardMarkup(
                    inline_keyboard=[
                        [InlineKeyboardButton(text=f"🎛️ Live Controls ({job_id})", callback_data=f"managevc_u_{job_id}", style="success")]
                    ]
                ),
                parse_mode="HTML",
            )
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"Scheduled job {sched_id} error: {e}")

    async def stop_vc_job(
        self, job_id: str, notify_user: bool = False, auto_expired: bool = False
    ) -> bool:
        job = self.active_jobs.pop(job_id, None)
        if not job:
            return False

        cur_task = asyncio.current_task()
        if job.get("task") and not job["task"].done() and job["task"] is not cur_task:
            job["task"].cancel()
        if job.get("dyn_task") and not job["dyn_task"].done() and job["dyn_task"] is not cur_task:
            job["dyn_task"].cancel()

        sem = asyncio.Semaphore(10)

        async def _leave_one(w: dict):
            cid = job["chat_ids"].get(w["id"], job["chat_id_num"])
            async with sem:
                try:
                    await self._leave_worker_vc_call(w.get("call"), cid)
                finally:
                    if cid is not None:
                        w["active_chats"].discard(cid)
                        self.watchdog_strikes.pop((w["id"], cid), None)

        await asyncio.gather(*(_leave_one(w) for w in list(job["workers"])), return_exceptions=True)

        touch_chat_activity(job["chat_id_num"], job["title"])
        status_val = "AUTO_COMPLETED" if auto_expired else "STOPPED_MANUAL"
        cursor.execute(
            "UPDATE vc_history SET status = ?, cost_credits = ? WHERE job_id = ?",
            (status_val, job["cost"], job_id),
        )
        db_conn.commit()

        await send_bot_log(
            "VC_AUTO_LEFT" if auto_expired else "VC_ORDER_LEFT",
            pe("MINUS"),
            user=get_user(job["user_id"]),
            fields=[
                ("Job ID", f"<code>{job_id}</code>"),
                ("Target", f"<code>{esc_html(job['title'])}</code>"),
                ("Accounts", f"<code>{job['qty']} IDs</code>"),
                ("Total Billed", f"<code>{fmt_num(job['cost'])} Cr</code>"),
            ],
        )

        if notify_user:
            try:
                await bot.send_message(
                    job["user_id"],
                    f"<blockquote>{pe('CHECK')} <b>VC COMPLETED — ALL IDs LEFT VC!</b>\n\n"
                    f"🆔 <b>Job ID:</b> <code>{job_id}</code>\n"
                    f"{pe('LINK')} <b>Target:</b> <code>{esc_html(job['link'])}</code>\n"
                    f"{pe('TIMER')} <b>Minutes Ran:</b> <code>{job['minutes_billed']}m</code>\n"
                    f"{pe('COIN')} <b>Total Credits Used:</b> <code>{fmt_num(job['cost'])} Cr</code></blockquote>",
                    reply_markup=InlineKeyboardMarkup(
                        inline_keyboard=[
                            [InlineKeyboardButton(text="🚀 Join Another VC", callback_data="start_vc_flow", style="success")],
                            [InlineKeyboardButton(text="🏠 Back to Home", callback_data="main_menu", style="primary")],
                        ]
                    ),
                    parse_mode="HTML",
                )
            except Exception:
                pass
        return True

    async def stop_all_active_vcs(self) -> int:
        for s in list(self.joining_sessions.values()):
            s["cancelled"] = True
        count = 0
        for jid in list(self.active_jobs.keys()):
            if await self.stop_vc_job(jid, notify_user=False, auto_expired=False):
                count += 1
        for w in list(self.workers):
            for cid in list(w["active_chats"]):
                try:
                    await self._leave_worker_vc_call(w.get("call"), cid)
                finally:
                    w["active_chats"].discard(cid)
        self.watchdog_strikes.clear()
        return count

    async def audit_stuck_ids_and_idle_chats(self):
        """
        Enterprise Self-Healing Watchdog (v6.5):
        1) Silent-Drop Detection & Auto-Heal for Active Jobs: detects if any worker in an
           active order silently dropped out of PyTgCalls, removes ghost entry, and refills!
        2) Orphan Stuck-ID Recall (2-strike grace period, supports int & str conference calls).
        3) Parallel Idle Chat Auto-Leave.
        """
        valid_pairs: set[tuple[int, int | str]] = set()
        active_chat_ids: set[int | str] = set()
        for job in list(self.active_jobs.values()):
            cid_main = job["chat_id_num"]
            active_chat_ids.add(cid_main)
            for w in list(job["workers"]):
                cid = job["chat_ids"].get(w["id"], cid_main)
                valid_pairs.add((w["id"], cid))
                active_chat_ids.add(cid)

        # Clear orphan strikes for all valid active pairs
        for pair in list(self.watchdog_strikes.keys()):
            if pair in valid_pairs:
                self.watchdog_strikes.pop(pair, None)

        if not self.joining_sessions:
            sem = asyncio.Semaphore(10)

            # 1. LIVE CALL SYNC & SILENT-DROP SELF-HEAL FOR ACTIVE JOBS
            for jid, job in list(self.active_jobs.items()):
                job_lock = job.get("lock")
                refill_lock = job.get("refill_lock")
                if (job_lock and job_lock.locked()) or (refill_lock and refill_lock.locked()):
                    continue
                cid_main = job["chat_id_num"]
                dropped_workers: list[dict] = []

                async def _check_active_worker(w: dict):
                    wid = w["id"]
                    if wid in self.protected_workers:
                        return
                    # Give newly joined workers 20s grace period before auditing
                    if (time.time() - job.get("joined_at", {}).get(wid, 0.0)) < 20.0:
                        return
                    async with sem:
                        has_info, live_cids = await self._get_worker_live_call_ids(w.get("call"))
                        if not has_info:
                            return
                        w_cid = job["chat_ids"].get(wid, cid_main)
                        if w_cid not in live_cids:
                            strikes = self.drop_strikes.get((jid, wid), 0) + 1
                            if strikes >= 2:
                                self.drop_strikes.pop((jid, wid), None)
                                dropped_workers.append(w)
                            else:
                                self.drop_strikes[(jid, wid)] = strikes
                        else:
                            self.drop_strikes.pop((jid, wid), None)

                await asyncio.gather(*(_check_active_worker(w) for w in list(job["workers"])), return_exceptions=True)

                if dropped_workers and jid in self.active_jobs:
                    async with job.setdefault("lock", asyncio.Lock()):
                        for dw in dropped_workers:
                            w_cid = job["chat_ids"].get(dw["id"], cid_main)
                            dw["active_chats"].discard(w_cid)
                            self._remove_worker_from_job_by_id(job, dw["id"])
                            job.get("joined_at", {}).pop(dw["id"], None)
                    logger.info(f"Self-Heal: Detected {len(dropped_workers)} silent drop(s) in {jid}, auto-refilling...")
                    track_task(self._refresh_job_panel_ui(jid))
                    track_task(self._refill_job_to_target(jid, silent=True))
                elif (
                    jid in self.active_jobs
                    and not job.get("dynamic_mode", False)
                    and len(job["workers"]) < max(1, job.get("target_qty", 1))
                ):
                    # Keep static orders automatically topped up to target_qty
                    track_task(self._refill_job_to_target(jid, silent=True))

            # 2. ORPHAN STUCK-ID WATCHDOG (2-STRIKE GRACE PERIOD)
            async def _audit_worker(w: dict):
                wid = w["id"]
                if wid in self.protected_workers:
                    return
                async with sem:
                    live_cids: set[int | str] = set(w["active_chats"])
                    call_obj = w.get("call")
                    has_info, real_cids = await self._get_worker_live_call_ids(call_obj)
                    if has_info:
                        live_cids.update(real_cids)

                    for cid in live_cids:
                        if wid in self.protected_workers:
                            continue
                        if (wid, cid) in valid_pairs:
                            self.watchdog_strikes.pop((wid, cid), None)
                            continue
                        if cid in active_chat_ids:
                            if any(
                                j["chat_id_num"] == cid and (j.get("dynamic_mode", False) or (j.get("lock") and j["lock"].locked()))
                                for j in self.active_jobs.values()
                            ):
                                continue
                        strikes = self.watchdog_strikes.get((wid, cid), 0) + 1
                        if strikes < 2:
                            self.watchdog_strikes[(wid, cid)] = strikes
                            continue

                        self.watchdog_strikes.pop((wid, cid), None)
                        cleared = False
                        try:
                            cleared = await self._leave_worker_vc_call(call_obj, cid)
                        finally:
                            w["active_chats"].discard(cid)

                        if cleared:
                            logger.info(f"Watchdog recalled truly stuck worker {w['label']} from VC {cid}")
                            await send_bot_log(
                                "WATCHDOG_STUCK_ID_RECALLED",
                                pe("WATCHDOG"),
                                fields=[
                                    ("Worker", f"<code>{esc_html(w['label'])}</code>"),
                                    ("Stuck VC Chat", f"<code>{cid}</code>"),
                                    ("Reason", "Confirmed orphan VC call (2-strike audit)"),
                                ],
                            )
                        else:
                            # Confirmed Zombie PyTgCalls RAM state: leave_call couldn't clear it!
                            # Fix the root cause by reconnecting ONLY this worker (if not busy in another active VC).
                            busy_elsewhere = any(vw == wid for (vw, _) in valid_pairs)
                            last_rec = self.reconnect_cooldowns.get(wid, 0.0)
                            if not busy_elsewhere and (time.time() - last_rec) >= 120.0:
                                logger.warning(f"Zombie PyTgCalls cache on {w['label']} for VC {cid} — auto-reconnecting worker...")
                                await self._reconnect_worker(w, reason=f"Reset zombie PyTgCalls state on VC {cid}")
                                return

            await asyncio.gather(*(_audit_worker(w) for w in list(self.workers)), return_exceptions=True)

        # 3. PARALLEL IDLE CHAT AUTO-LEAVE
        idle_mins = get_setting("idle_leave_mins", int)
        if idle_mins > 0:
            cutoff = time.time() - (idle_mins * 60)
            cursor.execute("SELECT chat_id, title, last_vc_ts FROM chat_activity WHERE last_vc_ts < ?", (cutoff,))
            stale_rows = cursor.fetchall()
            sem_leave = asyncio.Semaphore(10)
            for r in stale_rows:
                cid = r["chat_id"]
                if cid in active_chat_ids:
                    continue
                left_cnt = 0

                async def _leave_chat_one(w: dict):
                    nonlocal left_cnt
                    async with sem_leave:
                        try:
                            await w["client"].leave_chat(cid)
                            left_cnt += 1
                        except Exception:
                            pass

                await asyncio.gather(*(_leave_chat_one(w) for w in list(self.workers)), return_exceptions=True)
                cursor.execute("DELETE FROM chat_activity WHERE chat_id = ?", (cid,))
                db_conn.commit()
                if left_cnt > 0:
                    await send_bot_log(
                        "IDLE_CHAT_AUTO_LEFT",
                        pe("TIMER"),
                        fields=[
                            ("Chat", f"<code>{esc_html(r['title'])}</code> [<code>{cid}</code>]"),
                            ("IDs Left", f"<code>{left_cnt} IDs</code>"),
                            ("Idle Limit", f"<code>{idle_mins} Mins</code>"),
                        ],
                    )

    async def rotate_all_worker_names(self, triggered_by_uid: int = 0) -> tuple[bool, dict]:
        """
        Safely rotate display names of all online VC worker IDs with 3-5s stagger.
        Protected by an asyncio.Lock to prevent overlapping/duplicate runs.
        """
        if self._name_rot_lock.locked():
            return False, {"error": "Name rotation already in progress"}

        async with self._name_rot_lock:
            stats = {"boy": 0, "girl": 0, "neutral": 0, "failed": 0, "total": len(self.workers)}
            # Load shuffled unique pools from SQLite cartridges (Zero duplicates in same cycle!)
            pools: dict[str, list[str]] = {}
            for g in ("boy", "girl", "neutral"):
                plist = list(get_name_bank_list(g))
                random.shuffle(plist)
                pools[g] = plist

            def _pop_unique_name(g: str) -> str:
                if not pools.get(g):
                    fresh = list(get_name_bank_list(g))
                    random.shuffle(fresh)
                    pools[g] = fresh
                return pools[g].pop() if pools[g] else "User"

            for w in list(self.workers):
                try:
                    full_chat = await asyncio.wait_for(w["client"].get_chat("me"), timeout=10.0)
                    bio = getattr(full_chat, "bio", "") or ""
                    gender = detect_gender_from_bio_strict(bio)
                    new_name = _pop_unique_name(gender)
                    await asyncio.wait_for(
                        w["client"].update_profile(first_name=new_name, last_name=""),
                        timeout=10.0,
                    )
                    phone_tail = (w.get("phone") or "")[-4:]
                    new_label = f"{new_name[:22]} ({phone_tail})" if phone_tail else new_name[:24]
                    w["label"] = new_label
                    cursor.execute("UPDATE vc_sessions SET label = ? WHERE id = ?", (new_label, w["id"]))
                    db_conn.commit()
                    stats[gender] += 1
                except FloodWait as fw:
                    stats["failed"] += 1
                    logger.warning(f"Name rotation FloodWait ({fw.value}s) on worker #{w['id']}")
                except Exception as e:
                    stats["failed"] += 1
                    logger.warning(f"Name rotation failed on worker #{w['id']}: {e}")
                await asyncio.sleep(random.uniform(3.0, 5.0))

            changed_cnt = stats["boy"] + stats["girl"] + stats["neutral"]
            await send_bot_log(
                "VC_NAMES_ROTATED",
                pe("STAR"),
                user=get_user(triggered_by_uid) if triggered_by_uid else None,
                fields=[
                    ("Trigger", "Manual (Admin)" if triggered_by_uid else "Auto-Timer"),
                    ("Changed", f"<code>{changed_cnt}/{stats['total']} IDs</code>"),
                    ("Breakdown", f"Boy: <code>{stats['boy']}</code> | Girl: <code>{stats['girl']}</code> | Neutral: <code>{stats['neutral']}</code>"),
                    ("Failed", f"<code>{stats['failed']}</code>"),
                ],
            )
            if triggered_by_uid:
                try:
                    await bot.send_message(
                        triggered_by_uid,
                        f"<blockquote>{pe('CHECK')} <b>AESTHETIC NAME ROTATION COMPLETE!</b>\n"
                        f"━━━━━━━━━━━━━━━━━━\n"
                        f"👦 <b>Boys Changed:</b> <code>{stats['boy']}</code>\n"
                        f"👧 <b>Girls Changed:</b> <code>{stats['girl']}</code>\n"
                        f"✨ <b>Neutral Changed:</b> <code>{stats['neutral']}</code>\n"
                        f"⚠️ <b>Failed/Skipped:</b> <code>{stats['failed']}</code></blockquote>",
                        reply_markup=make_nav_kb("admin_name_rot_menu", "🔙 Name Rotation"),
                        parse_mode="HTML",
                    )
                except Exception:
                    pass
            return True, stats

    async def shutdown_all(self):
        await self.stop_all_active_vcs()
        for s in list(self.scheduled_jobs.values()):
            if s.get("task") and not s["task"].done():
                s["task"].cancel()
        self.scheduled_jobs.clear()
        for w in list(self.workers):
            try:
                await w["client"].stop()
            except Exception:
                pass
        self.workers.clear()

vc_engine = VCEngineManager()


async def session_health_monitor_loop():
    while True:
        try:
            mins = max(5, get_setting("health_ping_mins", int) or 10)
            await asyncio.sleep(mins * 60)
            if vc_engine.workers:
                await vc_engine.ping_and_verify_all_workers()
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"Health monitor error: {e}")
            await asyncio.sleep(60)


async def stuck_id_watchdog_loop():
    """Continuous self-healing watchdog running every 20s to sync drops, recall stuck VC IDs & auto-leave idle chats."""
    while True:
        try:
            await asyncio.sleep(20)
            if vc_engine.workers:
                await vc_engine.audit_stuck_ids_and_idle_chats()
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"Watchdog loop error: {e}")
            await asyncio.sleep(30)


async def name_rotation_loop():
    """Background loop that rotates VC worker display names every N hours (0 = OFF)."""
    while True:
        try:
            hrs = get_setting("name_rot_hours", int)
            if hrs <= 0:
                await asyncio.sleep(60)
                continue
            await asyncio.sleep(hrs * 3600)
            if get_setting("name_rot_hours", int) > 0 and vc_engine.workers:
                await vc_engine.rotate_all_worker_names(triggered_by_uid=0)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"Name rotation loop error: {e}")
            await asyncio.sleep(60)


# =====================================================================
# 9. FSM STATES
# =====================================================================
class VCJoinFlow(StatesGroup):
    waiting_for_link = State()
    waiting_for_quantity = State()
    waiting_for_time = State()
    waiting_for_launch_mode = State()
    waiting_for_schedule_ist = State()


class DepositFlow(StatesGroup):
    waiting_for_amount = State()


class GiftCardFlow(StatesGroup):
    waiting_for_credits_per_user = State()
    waiting_for_max_users = State()


class RedeemFlow(StatesGroup):
    waiting_for_code = State()


class SupportFlow(StatesGroup):
    waiting_for_ticket = State()


class AdminFlow(StatesGroup):
    waiting_for_ratio = State()
    waiting_for_start_fee = State()
    waiting_for_idle_leave = State()
    waiting_for_credit_price = State()
    waiting_for_welcome_bonus = State()
    waiting_for_code_creation = State()
    waiting_for_credit_mod = State()
    waiting_for_broadcast_target_list = State()
    waiting_for_broadcast = State()
    waiting_for_broadcast_style = State()
    waiting_for_promo_bc_target_list = State()
    waiting_for_phone = State()
    waiting_for_otp = State()
    waiting_for_2fa = State()
    waiting_for_new_admin = State()
    waiting_for_fsub_input = State()
    waiting_for_log_forward = State()
    waiting_for_backup_forward = State()
    waiting_for_revive_json = State()
    waiting_for_backup_interval = State()
    waiting_for_health_interval = State()
    waiting_for_user_lookup = State()
    waiting_for_brand_logo = State()
    waiting_for_wipe_code = State()
    waiting_for_ref_bonus = State()
    waiting_for_vip_target = State()
    waiting_for_fine_amount = State()
    waiting_for_emoji_value = State()
    waiting_for_transfer_owner = State()
    waiting_for_ban_user = State()
    waiting_for_stop_reason = State()
    waiting_for_intro_emoji = State()
    waiting_for_support_reply = State()
    waiting_for_name_rot_hours = State()
    waiting_for_name_rot_code = State()
    waiting_for_cartridge_file = State()


# =====================================================================
# 10. REFERRAL PROCESSOR, SERVICE-STOPPED GATE & CLEAN F-SUB MIDDLEWARE
# =====================================================================
async def process_referral_reward(new_user: types.User):
    if get_setting("referral_enabled", int) != 1:
        return

    u = get_user(new_user.id)
    if not u or not u["referred_by"] or u["ref_rewarded"] == 1:
        return

    ref_id = u["referred_by"]
    if ref_id == new_user.id:
        return

    ref_bonus = get_setting("ref_bonus", float)
    vip_target = max(1, get_setting("vip_ref_target", int))

    cursor.execute("UPDATE users SET ref_rewarded = 1 WHERE user_id = ?", (new_user.id,))
    cursor.execute(
        "UPDATE users SET credits = credits + ?, referrals = referrals + 1 WHERE user_id = ?",
        (ref_bonus, ref_id),
    )
    db_conn.commit()

    ref_u = get_user(ref_id)
    refs_now = ref_u["referrals"] if ref_u else 1
    ref_bal = fmt_num(ref_u["credits"]) if ref_u else fmt_num(ref_bonus)
    bar, pct, is_vip = build_vip_bar(refs_now, vip_target)

    if is_vip:
        vip_block = f"{pe('CROWN')} <b>VIP STATUS:</b> <code>🏆 UNLOCKED!</code>\n<code>{bar} 100%</code>"
    else:
        vip_block = f"{pe('ROCKET')} <b>VIP PROGRESS:</b> <code>{refs_now}/{vip_target} Referrals</code>\n<code>{bar} {pct}%</code>"

    invited_label = f"@{esc_html(new_user.username)}" if new_user.username else esc_html(new_user.first_name or "New User")
    alert_text = (
        f"<blockquote>{pe('STAR')} <b>NEW REFERRAL VERIFIED!</b> {pe('GIFT')}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{pe('USER')} <b>Invited User:</b> {invited_label} [<code>{new_user.id}</code>]\n"
        f"{pe('CHECK')} <b>Verification:</b> F-Sub Completed &amp; Verified\n"
        f"{pe('COIN')} <b>Credit Reward:</b> <code>+{fmt_num(ref_bonus)} Credits</code>\n"
        f"{pe('DIAMOND')} <b>Updated Balance:</b> <code>{ref_bal} Cr</code>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{vip_block}\n\n"
        f"<i>Keep sharing your invite link to earn unlimited free VC credits!</i></blockquote>"
    )

    try:
        await bot.send_message(ref_id, alert_text, parse_mode="HTML")
    except Exception:
        pass

    await send_bot_log(
        "REFERRAL_VERIFIED",
        pe("STAR"),
        user=new_user,
        fields=[
            ("Referred By", f"<code>{ref_id}</code>"),
            ("Credit Given", f"<code>+{fmt_num(ref_bonus)} Cr</code>"),
            ("Referrer Total Refs", f"<code>{refs_now}/{vip_target}</code>"),
        ],
        extra_id_tags=[ref_id],
    )


async def check_user_all_fsubs(user_id: int) -> list[sqlite3.Row]:
    targets = get_fsub_targets()
    if not targets:
        return []
    missing = []
    active_statuses = {"member", "administrator", "creator", "restricted"}
    for t in targets:
        ident = (t["chat_identifier"] or "").strip()
        if not ident:
            inv = (t["invite_url"] or "").strip()
            if "t.me/" in inv and not ("t.me/+" in inv or "joinchat/" in inv):
                slug = inv.split("t.me/")[-1].split("/")[0].split("?")[0].strip()
                if slug:
                    ident = "@" + slug
        if not ident:
            missing.append(t)
            continue

        chat_key = int(ident) if (ident.startswith("-100") or ident.lstrip("-").isdigit()) else ident
        try:
            member = await bot.get_chat_member(chat_id=chat_key, user_id=user_id)
            if member.status not in active_statuses:
                missing.append(t)
        except Exception:
            missing.append(t)
    return missing


def build_fsub_gate_keyboard(targets: list[sqlite3.Row]) -> InlineKeyboardMarkup:
    """Clean F-Sub buttons: Join Channel 1, Join Channel 2, Join Group 1, Join Group 2."""
    ch_count, grp_count, rows = 0, 0, []
    for t in targets:
        inv = (t["invite_url"] or "").strip()
        ident = (t["chat_identifier"] or "").strip()
        if not inv and ident.startswith("@"):
            inv = f"https://t.me/{ident.lstrip('@')}"
        if t["target_type"] == "channel":
            ch_count += 1
            lbl = f"Join Channel {ch_count}"
        else:
            grp_count += 1
            lbl = f"Join Group {grp_count}"
        if inv and inv.startswith("http"):
            rows.append([InlineKeyboardButton(text=lbl, url=inv, style="primary")])

    rows.append([InlineKeyboardButton(text="🔄 Verify Membership", callback_data="verify_fsub", style="success")])
    rows.append([
        InlineKeyboardButton(
            text=f"👑 Owner (@{get_owner_username()})",
            url=f"https://t.me/{get_owner_username()}",
            style="primary",
        )
    ])
    return InlineKeyboardMarkup(inline_keyboard=rows)


class ForceSubscribeMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        user = getattr(event, "from_user", None)
        if not user:
            return await handler(event, data)
        user_id = user.id

        # Capture /start & referral parameter
        if isinstance(event, types.Message) and event.text and event.text.startswith("/start"):
            parts = event.text.split()
            ref_by = None
            if len(parts) > 1 and parts[1].startswith("ref_"):
                try:
                    cand = int(parts[1].replace("ref_", ""))
                    if cand != user_id:
                        ref_by = cand
                except Exception:
                    pass
            is_new = get_user(user_id) is None
            ensure_user_exists(user, referred_by=ref_by)
            if is_new:
                await send_bot_log(
                    "NEW_USER_JOINED",
                    pe("USER"),
                    user=user,
                    fields=[("Referred By", f"<code>{ref_by or 'Direct'}</code>")],
                )
        else:
            ensure_user_exists(user)

        # USER BAN GATE (Blocks banned users from using any bot feature)
        if is_user_banned(user_id):
            ban_msg = (
                f"<blockquote>{pe('BAN')} <b>ACCOUNT RESTRICTED</b>\n"
                f"━━━━━━━━━━━━━━━━━━\n"
                f"Aapka account admin dwara ban kar diya gaya hai.\n"
                f"{pe('CROWN')} <b>Appeal / Support:</b> @{get_owner_username()}</blockquote>"
            )
            if isinstance(event, types.CallbackQuery):
                await safe_answer(event, "🚫 Your account is banned!", show_alert=True)
            elif isinstance(event, types.Message):
                await event.answer(ban_msg, parse_mode="HTML")
            return

        # GLOBAL SERVICE-STOPPED GATE (Blocks all non-authorized users when bot is OFF)
        if is_service_stopped():
            can_control = is_super_owner(user_id) or has_power(user_id, "service_control")
            if not can_control:
                stopped_msg = (
                    f"<blockquote>{pe('STOP_SVC')} <b>BOT SERVICES PAUSED</b> {pe('ALERT')}\n"
                    f"━━━━━━━━━━━━━━━━━━\n"
                    f"Bot ki services abhi temporary roki gayi hain (Maintenance / Update).\n"
                    f"Jaise hi services wapas chalu hongi aapko notification mil jayega!\n"
                    f"━━━━━━━━━━━━━━━━━━\n"
                    f"{pe('CROWN')} <b>Support:</b> @{get_owner_username()}</blockquote>"
                )
                if isinstance(event, types.CallbackQuery):
                    await safe_answer(event, "🛑 Bot services abhi band hain! Baad mein try karein.", show_alert=True)
                elif isinstance(event, types.Message):
                    await event.answer(stopped_msg, parse_mode="HTML")
                return

        if is_admin(user_id):
            return await handler(event, data)

        if isinstance(event, types.CallbackQuery) and event.data == "verify_fsub":
            return await handler(event, data)

        all_targets = get_fsub_targets()
        if not all_targets:
            u_row = get_user(user_id)
            if u_row and u_row["verified"] == 0:
                bonus = get_setting("welcome_bonus", float) if get_setting("bonus_enabled", int) == 1 else 0.0
                cursor.execute("UPDATE users SET verified = 1, credits = credits + ? WHERE user_id = ?", (bonus, user_id))
                db_conn.commit()
                await process_referral_reward(user)
            return await handler(event, data)

        missing_targets = await check_user_all_fsubs(user_id)
        if missing_targets:
            u_prev = get_user(user_id)
            if u_prev and u_prev["verified"] == 1:
                cursor.execute("UPDATE users SET verified = 0 WHERE user_id = ?", (user_id,))
                db_conn.commit()

            kb = build_fsub_gate_keyboard(all_targets)
            lock_msg = (
                f"<blockquote>{pe('SHIELD')} <b>JOIN TO UNLOCK ACCESS</b> {pe('STAR')}\n"
                f"━━━━━━━━━━━━━━━━━━\n"
                f"Bot ko access karne ke liye niche diye gaye sabhi Channels aur Groups join karein.\n"
                f"🔒 <i>Join kiye bina ya leave karne par access locked rahega!</i>\n\n"
                f"{pe('CHECK')} Join karne ke baad <b>🔄 Verify Membership</b> dabayein.</blockquote>"
            )
            if isinstance(event, types.Message):
                await event.answer(lock_msg, reply_markup=kb, parse_mode="HTML")
            elif isinstance(event, types.CallbackQuery):
                await safe_answer(event, "⚠️ Pehle sabhi Channels & Groups join karein!", show_alert=True)
                await safe_edit(event.message, lock_msg, reply_markup=kb)
            return

        return await handler(event, data)


dp.message.middleware(ForceSubscribeMiddleware())
dp.callback_query.middleware(ForceSubscribeMiddleware())

# =====================================================================
# 11. NAVIGATION, NUMPAD, WELCOME DP SPLASH & HOME / PROFILE BUILDERS
# =====================================================================
def get_nav_rows(prev_callback: str | None = None, prev_label: str = "🔙 Back") -> list[list[InlineKeyboardButton]]:
    rows = []
    if prev_callback and prev_callback != "main_menu":
        rows.append([InlineKeyboardButton(text=prev_label, callback_data=prev_callback, style="primary")])
    rows.append([InlineKeyboardButton(text="🏠 Back to Home", callback_data="main_menu", style="danger")])
    return rows


def make_nav_kb(prev_callback: str | None = None, prev_label: str = "🔙 Back") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=get_nav_rows(prev_callback, prev_label))


def get_numpad(prefix: str, prev_callback: str = "main_menu", prev_label: str = "🔙 Back") -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=str(n), callback_data=f"{prefix}_{n}", style="primary") for n in (1, 2, 3)],
        [InlineKeyboardButton(text=str(n), callback_data=f"{prefix}_{n}", style="primary") for n in (4, 5, 6)],
        [InlineKeyboardButton(text=str(n), callback_data=f"{prefix}_{n}", style="primary") for n in (7, 8, 9)],
        [
            InlineKeyboardButton(text="⌫ Clear", callback_data=f"{prefix}_clear", style="danger"),
            InlineKeyboardButton(text="0", callback_data=f"{prefix}_0", style="primary"),
            InlineKeyboardButton(text="✅ Submit", callback_data=f"{prefix}_submit", style="success"),
        ],
    ]
    rows.extend(get_nav_rows(prev_callback, prev_label))
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def build_promo_broadcast_card(code: str, credits_amt: float, max_uses: int, custom_header: str = "") -> tuple[str, InlineKeyboardMarkup]:
    """Build aesthetic premium-quoted promo/gift card with 1-tap deep-link REDEEM CODE button."""
    me = await bot.get_me()
    deep_url = f"https://t.me/{me.username}?start=redeem_{code}"
    header_line = f"{custom_header}\n\n" if custom_header else ""
    text = (
        f"<blockquote>{header_line}"
        f"{pe('ROCKET')} <b>REDEEM CODE CREATED!</b>\n\n"
        f"{pe('ARROW')} <b>CODE:</b> <code>{code}</code>\n"
        f"{pe('CHECK')} <b>CREDITS:</b> <code>{fmt_num(credits_amt)}</code>\n"
        f"{pe('USER')} <b>USER LIMIT:</b> <code>{max_uses}</code>\n\n"
        f"{pe('GIFT')} <b>CLICK THE GIFT BUTTON BELOW TO CLAIM</b></blockquote>"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="☑️ REDEEM CODE", url=deep_url, style="success")]
        ]
    )
    return text, kb


async def execute_redeem_code_for_user(user: types.User, code: str) -> tuple[bool, str]:
    """Shared promo/gift code redemption engine (used by both manual input & deep-link /start redeem_)."""
    clean_code = (code or "").strip().upper()
    cursor.execute("SELECT * FROM promo_codes WHERE code = ?", (clean_code,))
    p = cursor.fetchone()
    if not p or p["current_uses"] >= p["max_uses"]:
        return False, f"<blockquote>{pe('ALERT')} <b>Invalid ya Expired Code!</b> (<code>{esc_html(clean_code)}</code>)</blockquote>"

    cursor.execute("SELECT 1 FROM promo_claims WHERE code = ? AND user_id = ?", (clean_code, user.id))
    if cursor.fetchone():
        return False, f"<blockquote>{pe('ALERT')} Aap code <code>{esc_html(clean_code)}</code> pehle hi claim kar chuke hain!</blockquote>"

    cursor.execute("INSERT INTO promo_claims (code, user_id, claimed_at) VALUES (?, ?, ?)", (clean_code, user.id, full_date_ist()))
    cursor.execute("UPDATE promo_codes SET current_uses = current_uses + 1 WHERE code = ?", (clean_code,))
    cursor.execute("UPDATE users SET credits = credits + ? WHERE user_id = ?", (p["amount"], user.id))
    db_conn.commit()

    new_bal = fmt_num(get_user(user.id)["credits"])
    await send_bot_log(
        "PROMO_CLAIMED",
        pe("GIFT"),
        user=user,
        fields=[
            ("Code", f"<code>{clean_code}</code>"),
            ("Credits Added", f"<code>+{fmt_num(p['amount'])} Cr</code>"),
            ("New Balance", f"<code>{new_bal} Cr</code>"),
        ],
    )
    return True, (
        f"<blockquote>{pe('GIFT')} <b>CODE REDEEMED SUCCESSFULLY!</b> {pe('CHECK')}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{pe('ARROW')} <b>Code:</b> <code>{clean_code}</code>\n"
        f"{pe('COIN')} <b>Added:</b> <code>+{fmt_num(p['amount'])} Credits</code>\n"
        f"{pe('DIAMOND')} <b>New Balance:</b> <code>{new_bal} Cr</code></blockquote>"
    )


async def play_first_time_intro_emoji(chat_id: int, user_id: int):
    """
    When a new user starts the bot for the first time, send a single admin-configured
    emoji/sticker, wait 2 seconds, delete it, and mark seen_intro = 1.
    """
    if get_setting("start_intro_enabled", int) != 1:
        return
    u = get_user(user_id)
    if u and u["seen_intro"] == 1:
        return

    cursor.execute("UPDATE users SET seen_intro = 1 WHERE user_id = ?", (user_id,))
    db_conn.commit()

    sticker_id = (get_setting("start_intro_sticker_id", str) or "").strip()
    emoji_html = (get_setting("start_intro_emoji", str) or "").strip()
    sent_intro = None
    try:
        if sticker_id:
            sent_intro = await bot.send_sticker(chat_id=chat_id, sticker=sticker_id)
        elif emoji_html:
            sent_intro = await bot.send_message(chat_id=chat_id, text=emoji_html, parse_mode="HTML")
    except Exception:
        sent_intro = None

    if sent_intro is not None:
        await asyncio.sleep(2.0)
        try:
            await bot.delete_message(chat_id=chat_id, message_id=sent_intro.message_id)
        except Exception:
            pass


async def send_welcome_splash(target_chat_id: int, user: types.User, delete_msg: types.Message | None = None):
    if delete_msg is not None:
        try:
            await delete_msg.delete()
        except Exception:
            pass

    uname = f"@{esc_html(user.username)}" if user.username else esc_html(user.first_name or "Friend")
    start_fee = fmt_num(get_setting("vc_start_fee", float))
    caption = (
        f"<blockquote>{pe('WELCOME')} <b>WELCOME TO PREMIUM PAID VC BOT</b> {pe('CROWN')}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{pe('USER')} <b>Hello, {uname}!</b>\n\n"
        f"{pe('ROCKET')} <b>Fast Multi-VC &amp; Private Call Engine</b> — Ek saath multiple groups, channels &amp; private VCs!\n"
        f"{pe('MIC_ON')} <b>Full Live Controls</b> — Mic ON/OFF, +Time, +ID / -ID &amp; Real Dynamic Mode!\n"
        f"{pe('MONEY')} <b>Smart Per-Minute Billing</b> — Fixed <code>{start_fee} Cr</code> start fee + live usage billing.\n"
        f"{pe('GIFT')} <b>Buy Gift Cards &amp; VIP Referrals</b> — Instant UPI QR with live progress detection!\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{pe('BOLT')} <i>Bot mein enter karne ke liye niche button par click karein:</i></blockquote>"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🚀 Enter Bot (Main Menu)", callback_data="main_menu", style="success")],
            [
                InlineKeyboardButton(text="📖 Help & Guide", callback_data="help_menu", style="primary"),
                InlineKeyboardButton(text="👑 Owner", url=f"https://t.me/{get_owner_username()}", style="primary"),
            ],
        ]
    )

    dp_file_id = None
    try:
        photos = await bot.get_user_profile_photos(user.id, limit=1)
        if photos and photos.total_count > 0 and photos.photos:
            dp_file_id = photos.photos[0][-1].file_id
    except Exception:
        dp_file_id = None

    if dp_file_id:
        try:
            await bot.send_photo(chat_id=target_chat_id, photo=dp_file_id, caption=caption, reply_markup=kb, parse_mode="HTML")
            return
        except Exception:
            pass

    if os.path.exists(BRAND_LOGO_PATH):
        try:
            with open(BRAND_LOGO_PATH, "rb") as bf:
                await bot.send_photo(chat_id=target_chat_id, photo=BufferedInputFile(bf.read(), filename="welcome.png"), caption=caption, reply_markup=kb, parse_mode="HTML")
                return
        except Exception:
            pass

    await bot.send_message(chat_id=target_chat_id, text=caption, reply_markup=kb, parse_mode="HTML", disable_web_page_preview=True)


async def build_home_text(user: types.User) -> str:
    u = get_user(user.id)
    bal_disp = "∞ Unlimited (Admin)" if is_admin(user.id) else f"{fmt_num(u['credits']) if u else 0} Credits"
    rate = get_setting("rupee_to_credit", float)
    price_per_cr = round(1.0 / rate, 2) if rate > 0 else 1.0
    start_fee = fmt_num(get_setting("vc_start_fee", float))
    ref_on = get_setting("referral_enabled", int) == 1
    ref_line = (
        f"{pe('GIFT')} <b>Referral Bonus:</b> <code>+{fmt_num(get_setting('ref_bonus', float))} Cr/Ref</code> (VIP @ <code>{get_setting('vip_ref_target', int)} Refs</code>)\n"
        if ref_on
        else ""
    )
    svc_banner = f"{pe('STOP_SVC')} <b>STATUS:</b> <code>MAINTENANCE (PAUSED)</code>\n" if is_service_stopped() else ""
    return (
        f"<blockquote>{pe('CROWN')} <b>PREMIUM PAID VC BOT — HOME</b> {pe('STAR')}\n"
        f"{svc_banner}"
        f"{pe('USER')} <b>Welcome:</b> @{esc_html(user.username) if user.username else esc_html(user.first_name)}\n"
        f"{pe('COIN')} <b>Wallet Balance:</b> <code>{bal_disp}</code>\n"
        f"{pe('FIRE')} <b>Live VC Worker Pool:</b> <code>{vc_engine.available_count()} IDs Online</code> "
        f"(<code>{vc_engine.total_active_streams()} Live VCs</code>)\n"
        f"{pe('TIMER')} <b>Server Time (IST):</b> <code>{log_date_ist()} IST</code>\n\n"
        f"{pe('DIAMOND')} <b>Credit Price:</b> <code>₹1/- = {fmt_num(rate)} Cr</code> (<code>₹{fmt_num(price_per_cr)}/Cr</code>)\n"
        f"{pe('BOLT')} <b>VC Usage Rate:</b> <code>{get_setting('base_ids', int)} IDs × {get_setting('base_time', int)} Min = {fmt_num(get_setting('base_credits', float))} Cr</code>\n"
        f"{pe('MONEY')} <b>Fixed Starting Fee:</b> <code>{start_fee} Cr</code> (+ per-min live billing)\n"
        f"{ref_line}"
        f"{pe('STAR')} <b>Owner:</b> @{get_owner_username()} | <b>ID:</b> <code>{get_super_owner_id()}</code></blockquote>"
    )


async def build_my_profile_card(user: types.User) -> str:
    u = get_user(user.id)
    bal_disp = "∞ Unlimited (Admin)" if is_admin(user.id) else f"{fmt_num(u['credits']) if u else 0} Cr"
    orders = u["orders_count"] if u else 0
    refs = u["referrals"] if u else 0
    paid_inr = fmt_num(u["total_paid_inr"]) if u else 0
    vc_mins = u["total_vc_minutes"] if u else 0
    vip_target = max(1, get_setting("vip_ref_target", int))
    bar, pct, is_vip = build_vip_bar(refs, vip_target)
    vip_txt = f"{pe('TROPHY')} VIP UNLOCKED!" if is_vip else f"{refs}/{vip_target} Referrals"
    ref_status = "🟢 Active" if get_setting("referral_enabled", int) == 1 else "🔴 Paused"
    me = await bot.get_me()
    ref_link = f"https://t.me/{me.username}?start=ref_{user.id}"

    return (
        f"<blockquote>{pe('PROFILE')} <b>MY PROFILE &amp; VIP CARD</b> {pe('STAR')}\n\n"
        f"{pe('USER')} <b>Account:</b> @{esc_html(user.username) if user.username else esc_html(user.first_name)}\n"
        f"{pe('CHECK')} <b>User ID:</b> <code>{user.id}</code>\n"
        f"{pe('COIN')} <b>Wallet Credits:</b> <code>{bal_disp}</code>\n"
        f"{pe('DIAMOND')} <b>Total Deposited:</b> <code>₹{paid_inr}/-</code>\n"
        f"{pe('WOLF')} <b>VC Orders:</b> <code>{orders}</code> (<code>{vc_mins} Mins</code>)\n"
        f"{pe('BOLT')} <b>Successful Referrals:</b> <code>{refs}</code> ({ref_status})\n\n"
        f"{pe('ROCKET')} <b>VIP UNLOCK PROGRESS ({vip_txt}):</b>\n"
        f"<code>{bar} {pct}%</code>\n\n"
        f"{pe('ARROW')} <b>YOUR REFERRAL LINK:</b>\n"
        f"<code>{ref_link}</code>\n"
        f"<i>Per verified referral: +{fmt_num(get_setting('ref_bonus', float))} Cr</i></blockquote>"
    )


def get_main_menu_kb(user_id: int) -> InlineKeyboardMarkup:
    active_cnt = len([j for j in vc_engine.active_jobs.values() if j["user_id"] == user_id])
    sched_cnt = len([j for j in vc_engine.scheduled_jobs.values() if j["user_id"] == user_id])
    total_live = active_cnt + sched_cnt

    rows = [
        [InlineKeyboardButton(text="🚀 JOIN / SCHEDULE VC NOW", callback_data="start_vc_flow", style="success")],
        [
            InlineKeyboardButton(text="👤 My Profile & VIP", callback_data="my_profile", style="primary"),
            InlineKeyboardButton(text="💳 Deposit (₹ QR)", callback_data="deposit_menu", style="success"),
        ],
        [
            InlineKeyboardButton(text="🎁 Buy Gift Card", callback_data="buy_gift_card", style="success"),
            InlineKeyboardButton(text="🎟️ Redeem Code", callback_data="redeem_menu", style="primary"),
        ],
        [
            InlineKeyboardButton(text=f"🎛️ Live / Sched VC ({total_live})", callback_data="my_active_orders", style="primary"),
            InlineKeyboardButton(text="📜 Order History", callback_data="my_vc_history", style="primary"),
        ],
        [
            InlineKeyboardButton(text="🏆 Top Referrers", callback_data="ref_leaderboard", style="primary"),
            InlineKeyboardButton(text="📖 Help & Guide", callback_data="help_menu", style="primary"),
        ],
        [
            InlineKeyboardButton(text="💬 Contact Support", callback_data="contact_support", style="primary"),
            InlineKeyboardButton(text=f"👑 Owner (@{get_owner_username()})", url=f"https://t.me/{get_owner_username()}", style="primary"),
        ],
    ]
    if is_admin(user_id):
        rows.append([InlineKeyboardButton(text="🛠️ ADMIN CONTROL ROOM", callback_data="admin_panel", style="danger")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


# =====================================================================
# 12. START (WITH DEEP-LINK REDEEM), VERIFY F-SUB, HOME, PROFILE & HELP
# =====================================================================
@dp.callback_query(F.data == "show_owner_info")
async def show_owner_info_alert(callback: types.CallbackQuery):
    await safe_answer(callback, f"👑 Super Owner: @{get_owner_username()}\n🆔 ID: {get_super_owner_id()}", show_alert=True)


@dp.callback_query(F.data == "verify_fsub")
async def verify_fsub_callback(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    user_id = callback.from_user.id
    missing = await check_user_all_fsubs(user_id)
    if missing:
        return await safe_answer(callback, f"⚠️ Abhi bhi {len(missing)} Channel/Group join karna baki hai!", show_alert=True)

    u = get_user(user_id)
    if not u:
        bonus = get_setting("welcome_bonus", float) if get_setting("bonus_enabled", int) == 1 else 0.0
        cursor.execute(
            "INSERT INTO users (user_id, username, first_name, credits, verified, joined_at) VALUES (?, ?, ?, ?, 1, ?)",
            (user_id, callback.from_user.username or "", callback.from_user.first_name or "User", bonus, full_date_ist()),
        )
        db_conn.commit()
        await process_referral_reward(callback.from_user)
    elif u["verified"] == 0:
        give_welcome = get_setting("bonus_enabled", int) == 1 and u["orders_count"] == 0 and u["credits"] == 0.0
        bonus = get_setting("welcome_bonus", float) if give_welcome else 0.0
        cursor.execute("UPDATE users SET verified = 1, credits = credits + ? WHERE user_id = ?", (bonus, user_id))
        db_conn.commit()
        await process_referral_reward(callback.from_user)

    await send_bot_log("FSUB_VERIFIED", pe("CHECK"), user=callback.from_user)
    await safe_answer(callback, "✅ Membership Verified!", show_alert=True)
    try:
        await callback.message.delete()
    except Exception:
        pass
    await play_first_time_intro_emoji(callback.message.chat.id, callback.from_user.id)
    await send_welcome_splash(callback.message.chat.id, callback.from_user)


@dp.message(CommandStart())
async def start_cmd_handler(message: types.Message, state: FSMContext):
    await state.clear()
    parts = (message.text or "").split()
    # Handle 1-tap deep-link promo redemption: /start redeem_<CODE>
    if len(parts) > 1 and parts[1].startswith("redeem_"):
        code = parts[1].replace("redeem_", "", 1).strip().upper()
        _, reply_html = await execute_redeem_code_for_user(message.from_user, code)
        await message.answer(reply_html, reply_markup=make_nav_kb(), parse_mode="HTML")
        return

    await play_first_time_intro_emoji(message.chat.id, message.from_user.id)
    await send_welcome_splash(message.chat.id, message.from_user)


@dp.message(Command("admin"))
async def admin_cmd_shortcut(message: types.Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return await message.reply("<blockquote>❌ Unauthorized!</blockquote>", parse_mode="HTML")
    await state.clear()
    sent = await message.answer("<blockquote>🛠️ Loading Admin Control Room...</blockquote>", parse_mode="HTML")
    fake_cb = types.CallbackQuery(id="0", from_user=message.from_user, chat_instance="0", message=sent, data="admin_panel")
    await admin_panel_cb(fake_cb, state)


@dp.callback_query(F.data == "main_menu")
async def main_menu_cb(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await safe_answer(callback)
    await safe_edit(callback.message, await build_home_text(callback.from_user), reply_markup=get_main_menu_kb(callback.from_user.id))


@dp.callback_query(F.data == "my_profile")
async def my_profile_cb(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await safe_answer(callback)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="💳 Deposit Credits", callback_data="deposit_menu", style="success"),
                InlineKeyboardButton(text="🎁 Buy Gift Card", callback_data="buy_gift_card", style="success"),
            ],
            [
                InlineKeyboardButton(text="📜 VC History", callback_data="my_vc_history", style="primary"),
                InlineKeyboardButton(text="💵 Payment History", callback_data="my_pay_history", style="primary"),
            ],
            [InlineKeyboardButton(text="🏠 Back to Home", callback_data="main_menu", style="danger")],
        ]
    )
    await safe_edit(callback.message, await build_my_profile_card(callback.from_user), reply_markup=kb)


@dp.callback_query(F.data == "my_vc_history")
async def my_vc_history_cb(callback: types.CallbackQuery):
    await safe_answer(callback)
    cursor.execute("SELECT * FROM vc_history WHERE user_id = ? ORDER BY rowid DESC LIMIT 10", (callback.from_user.id,))
    rows = cursor.fetchall()
    if not rows:
        return await safe_edit(
            callback.message,
            f"<blockquote>{pe('HISTORY')} <b>YOUR VC ORDER HISTORY</b>\n\nAbhi tak koi VC order nahi hai.</blockquote>",
            reply_markup=make_nav_kb("my_profile", "🔙 Back to Profile"),
        )
    lines = [f"<blockquote>{pe('HISTORY')} <b>LAST 10 VC ORDERS</b>\n"]
    for r in rows:
        fine_note = f" | {pe('FINE')} Fine: -{fmt_num(r['fine_deducted'])}Cr" if r["fine_deducted"] > 0 else ""
        lines.append(
            f"• <b>{r['job_id']}</b> [{r['status']}]\n"
            f"  🤖 <code>{r['qty']} IDs × {r['duration_mins']}m</code> | 💸 <code>{fmt_num(r['cost_credits'])} Cr</code>{fine_note}\n"
            f"  🕒 <i>{r['scheduled_ist']}</i>"
        )
    lines.append("</blockquote>")
    await safe_edit(callback.message, "\n".join(lines), reply_markup=make_nav_kb("my_profile", "🔙 Back to Profile"))


@dp.callback_query(F.data == "my_pay_history")
async def my_pay_history_cb(callback: types.CallbackQuery):
    await safe_answer(callback)
    cursor.execute("SELECT * FROM payments WHERE user_id = ? ORDER BY rowid DESC LIMIT 10", (callback.from_user.id,))
    rows = cursor.fetchall()
    if not rows:
        return await safe_edit(
            callback.message,
            f"<blockquote>{pe('DIAMOND')} <b>YOUR PAYMENT HISTORY</b>\n\nAbhi tak koi deposit record nahi hai.</blockquote>",
            reply_markup=make_nav_kb("my_profile", "🔙 Back to Profile"),
        )
    lines = [f"<blockquote>{pe('DIAMOND')} <b>LAST 10 PAYMENTS</b>\n"]
    for r in rows:
        icon = "✅" if r["status"] == "paid" else ("⏳" if r["status"] == "pending" else "❌")
        pt = "🎁 GiftCard" if r["pay_type"] == "giftcard" else "💳 Deposit"
        lines.append(
            f"• {icon} [{pt}] <code>{r['order_id']}</code> — <b>₹{fmt_num(r['amount'])}/-</b>\n"
            f"  Status: <code>{r['status'].upper()}</code> | 🕒 <i>{r['created_at']}</i>"
        )
    lines.append("</blockquote>")
    await safe_edit(callback.message, "\n".join(lines), reply_markup=make_nav_kb("my_profile", "🔙 Back to Profile"))


@dp.callback_query(F.data == "ref_leaderboard")
async def ref_leaderboard_cb(callback: types.CallbackQuery):
    await safe_answer(callback)
    cursor.execute("SELECT user_id, username, first_name, referrals FROM users WHERE referrals > 0 ORDER BY referrals DESC LIMIT 10")
    rows = cursor.fetchall()
    vip_target = max(1, get_setting("vip_ref_target", int))
    if not rows:
        return await safe_edit(
            callback.message,
            f"<blockquote>{pe('TROPHY')} <b>TOP REFERRERS LEADERBOARD</b>\n\nAbhi tak kisi ne referrals complete nahi kiye hain. Pehle ban kar VIP unlock karein!</blockquote>",
            reply_markup=make_nav_kb(),
        )
    medals = ["🥇", "🥈", "🥉"]
    lines = [f"<blockquote>{pe('TROPHY')} <b>TOP REFERRERS (VIP GOAL: {vip_target})</b>\n"]
    for idx, r in enumerate(rows):
        m = medals[idx] if idx < 3 else f"#{idx + 1}"
        name = f"@{esc_html(r['username'])}" if r["username"] else esc_html(r["first_name"] or str(r["user_id"]))
        badge = " 🏆VIP" if r["referrals"] >= vip_target else ""
        lines.append(f"{m} {name} — <code>{r['referrals']} Refs</code>{badge}")
    lines.append("</blockquote>")
    await safe_edit(callback.message, "\n".join(lines), reply_markup=make_nav_kb())


@dp.callback_query(F.data == "help_menu")
async def help_menu_cb(callback: types.CallbackQuery):
    await safe_answer(callback)
    fine_amt = fmt_num(get_setting("vc_request_fine", float))
    start_fee = fmt_num(get_setting("vc_start_fee", float))
    ref_bonus = fmt_num(get_setting("ref_bonus", float))
    vip_target = get_setting("vip_ref_target", int)
    text = (
        f"<blockquote>{pe('GUIDE')} <b>COMPLETE HELP &amp; USER GUIDE</b> {pe('STAR')}\n\n"
        f"1️⃣ <b>Multi-VC &amp; Private Voice Call Support:</b> Group, Channel ya Private Voice Call link bhejein. Fast parallel joining + live progress bar + mid-join cancel sab available hai!\n\n"
        f"2️⃣ <b>Mic ON/OFF &amp; Real Dynamic Mode:</b> Launch se pehle ya live VC mein sabhi members ka Mic Mute/Unmute karein. <b>Dynamic Mode</b> ON karne par har 10s mein kabhi 1 aur kabhi 2 random IDs leave/join karengi (total ordered count wahi rahega)!\n\n"
        f"3️⃣ <b>Live +Time, +ID &amp; -ID Controls:</b> Chalte hue VC mein extra time add karein ya live members badhayein/ghatayein.\n\n"
        f"4️⃣ <b>Smart Billing ({pe('MONEY')} Start Fee + Per-Min):</b> Fixed <code>{start_fee} Cr</code> start fee + har 1 minute mein live IDs ka usage charge. Balance kam hone par VC auto-stop hoga.\n\n"
        f"5️⃣ <b>Buy Gift Cards ({pe('GIFT')}):</b> Apne doston ke liye custom credits × users ka gift card UPI QR se buy karein — payment verify hote hi instant random redeem code milega!\n\n"
        f"6️⃣ <b>Direct Link Rule ({pe('FINE')} Fine):</b> Hamesha Direct Join Link dein. Join-Request link fail hone par <code>{fine_amt} Cr</code> fine katega.\n\n"
        f"7️⃣ <b>Referrals &amp; VIP:</b> Per verified referral <code>+{ref_bonus} Cr</code> aur <code>{vip_target} Refs</code> par VIP unlock!\n\n"
        f"{pe('CROWN')} <b>Support:</b> @{get_owner_username()}</blockquote>"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="💬 Contact Support / Ticket", callback_data="contact_support", style="success")],
            *get_nav_rows(),
        ]
    )
    await safe_edit(callback.message, text, reply_markup=kb)


@dp.callback_query(F.data == "contact_support")
async def contact_support_start(callback: types.CallbackQuery, state: FSMContext):
    await safe_answer(callback)
    await state.set_state(SupportFlow.waiting_for_ticket)
    await safe_edit(
        callback.message,
        f"<blockquote>{pe('SUPPORT')} <b>CONTACT SUPPORT TICKET</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"Apni problem, payment screenshot ya sawaal yahan bhejein.\n"
        f"Aapka message seedha <b>Super Owner (@{get_owner_username()})</b> tak pahunch jayega aur yahin reply milega!</blockquote>",
        reply_markup=make_nav_kb(),
    )


@dp.message(SupportFlow.waiting_for_ticket)
async def contact_support_submit(message: types.Message, state: FSMContext):
    user = message.from_user
    owner_id = get_super_owner_id()
    photo_id = message.photo[-1].file_id if message.photo else None
    body = esc_html((message.caption or message.text or "").strip())
    if not photo_id and not body:
        return await message.reply("<blockquote>❌ Kripya text ya photo bhejein!</blockquote>", parse_mode="HTML")

    await state.clear()
    uname = f"@{esc_html(user.username)}" if user.username else esc_html(user.first_name or "User")
    ticket_html = (
        f"<blockquote>{pe('SUPPORT')} <b>NEW SUPPORT TICKET</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{pe('USER')} <b>From:</b> {uname} [<code>{user.id}</code>]\n"
        f"{pe('TIMER')} <b>Time:</b> <code>{log_date_ist()} IST</code>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{body or '(Photo Attachment)'}</blockquote>"
    )
    reply_kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"↩️ Reply to {user.id}", callback_data=f"supreply_{user.id}", style="success")]
        ]
    )
    try:
        if photo_id:
            await bot.send_photo(owner_id, photo=photo_id, caption=ticket_html, reply_markup=reply_kb, parse_mode="HTML")
        else:
            await bot.send_message(owner_id, ticket_html, reply_markup=reply_kb, parse_mode="HTML")
    except Exception:
        pass

    await send_bot_log("SUPPORT_TICKET", pe("SUPPORT"), user=user, fields=[("Message", f"<code>{(body or 'Photo')[:180]}</code>")])
    await message.reply(
        f"<blockquote>{pe('CHECK')} <b>SUPPORT TICKET SENT!</b>\nOwner jaldi hi aapko yahin reply karenge.</blockquote>",
        reply_markup=make_nav_kb(),
        parse_mode="HTML",
    )


@dp.callback_query(F.data.startswith("supreply_"))
async def admin_support_reply_ask(callback: types.CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        return await safe_answer(callback, "❌ Unauthorized!", show_alert=True)
    await safe_answer(callback)
    target_uid = int(callback.data.replace("supreply_", ""))
    await state.update_data(support_reply_uid=target_uid)
    await state.set_state(AdminFlow.waiting_for_support_reply)
    await callback.message.answer(
        f"<blockquote>{pe('SUPPORT')} <b>REPLY TO {format_user_display(target_uid)}</b>\n\nApna reply text ya photo bhejein:</blockquote>",
        reply_markup=make_nav_kb("admin_panel", "❌ Cancel"),
        parse_mode="HTML",
    )


@dp.message(AdminFlow.waiting_for_support_reply)
async def admin_support_reply_send(message: types.Message, state: FSMContext):
    data = await state.get_data()
    target_uid = data.get("support_reply_uid")
    await state.clear()
    if not target_uid:
        return
    photo_id = message.photo[-1].file_id if message.photo else None
    body = esc_html((message.caption or message.text or "").strip())
    reply_html = (
        f"<blockquote>{pe('SUPPORT')} <b>SUPPORT REPLY FROM TEAM</b> {pe('CROWN')}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{body or '(Photo Attachment)'}</blockquote>"
    )
    try:
        if photo_id:
            await bot.send_photo(target_uid, photo=photo_id, caption=reply_html, parse_mode="HTML")
        else:
            await bot.send_message(target_uid, reply_html, parse_mode="HTML")
        await message.reply(f"<blockquote>✅ Reply sent to {format_user_display(target_uid)}!</blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Admin Panel"), parse_mode="HTML")
    except Exception as e:
        await message.reply(f"<blockquote>❌ Could not send reply: <code>{esc_html(str(e))}</code></blockquote>", parse_mode="HTML")


# =====================================================================
# 13. LIVE VC CONTROL PANEL (USER + ADMIN SHARED FULL CONTROLS)
# =====================================================================
def build_live_vc_control_view(job_id: str, back_to_admin: bool = False) -> tuple[str, InlineKeyboardMarkup] | tuple[None, None]:
    job = vc_engine.active_jobs.get(job_id)
    if not job:
        return None, None

    rem = max(0, int(job["end_time"] - time.time()))
    mic_muted = job.get("mic_muted", True)
    dyn_on = job.get("dynamic_mode", False)
    eligible_more = len(vc_engine.eligible_workers_for_chat(job["chat_id_num"], exclude_ids={x["id"] for x in job["workers"]}, owner_job_id=job_id))
    per_min_now = round(len(job["workers"]) * get_cost_per_id_min(), 2)

    mic_disp = f"{pe('MIC_OFF')} OFF (Muted)" if mic_muted else f"{pe('MIC_ON')} ON (Unmuted)"
    dyn_disp = f"{pe('DYNAMIC')} ON (1-2 IDs Dynamic)" if dyn_on else "🔴 OFF (Static)"
    admin_tag = " [ADMIN VIEW]" if back_to_admin else ""
    src_flag = "a" if back_to_admin else "u"

    text = (
        f"<blockquote>{pe('ROCKET')} <b>LIVE VC CONTROL PANEL — <code>{job_id}</code>{admin_tag}</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{pe('USER')} <b>Owner:</b> {format_user_display(job['user_id'])}\n"
        f"{pe('LINK')} <b>Target:</b> <code>{esc_html(job['title'])}</code>\n"
        f"{pe('WOLF')} <b>Live Members:</b> <code>{len(job['workers'])}/{job.get('target_qty', len(job['workers']))} IDs</code> "
        f"(Extra Available: <code>{eligible_more}</code>)\n"
        f"{pe('TIMER')} <b>Time Left:</b> <code>{rem // 60}m {rem % 60}s</code>\n"
        f"🎙️ <b>Members Mic:</b> {mic_disp}\n"
        f"🔄 <b>Dynamic Joining:</b> {dyn_disp}\n"
        f"{pe('COIN')} <b>Current Rate:</b> <code>{fmt_num(per_min_now)} Cr/min</code> | "
        f"<b>Billed So Far:</b> <code>{fmt_num(job['cost'])} Cr</code>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"<i>Full live controls active — Mic, Dynamic, +ID/-ID, +Time &amp; Stop:</i></blockquote>"
    )

    kb_rows = [
        [
            InlineKeyboardButton(
                text="🔇 Mic: OFF (Tap ON)" if mic_muted else "🎙️ Mic: ON (Tap OFF)",
                callback_data=f"vcmic_{src_flag}_{job_id}",
                style="primary" if mic_muted else "success",
            ),
            InlineKeyboardButton(
                text="🔄 Dynamic: ON" if dyn_on else "🔄 Dynamic: OFF",
                callback_data=f"vcdyn_{src_flag}_{job_id}",
                style="success" if dyn_on else "primary",
            ),
        ]
    ]

    member_row = []
    if eligible_more > 0:
        member_row.append(InlineKeyboardButton(text="➕ Add +1 ID", callback_data=f"vcaddid_{src_flag}_{job_id}", style="success"))
    if len(job["workers"]) > 1:
        member_row.append(InlineKeyboardButton(text="➖ Remove -1 ID", callback_data=f"vcremid_{src_flag}_{job_id}", style="danger"))
    if member_row:
        kb_rows.append(member_row)

    kb_rows.append([
        InlineKeyboardButton(text="⏱️ +5 Min", callback_data=f"vcext_{src_flag}_{job_id}_5", style="success"),
        InlineKeyboardButton(text="⏱️ +15 Min", callback_data=f"vcext_{src_flag}_{job_id}_15", style="success"),
        InlineKeyboardButton(text="⏱️ +30 Min", callback_data=f"vcext_{src_flag}_{job_id}_30", style="success"),
    ])

    kb_rows.append([
        InlineKeyboardButton(text="🔄 Refresh", callback_data=f"managevc_{src_flag}_{job_id}", style="primary"),
        InlineKeyboardButton(text="🛑 Stop VC Now", callback_data=f"stopvc_{src_flag}_{job_id}", style="danger"),
    ])

    if back_to_admin:
        kb_rows.extend(get_nav_rows("admin_live_vcs", "🔙 Back to Active VCs (Admin)"))
    else:
        kb_rows.extend(get_nav_rows("my_active_orders", "🔙 All Active Orders"))
    return text, InlineKeyboardMarkup(inline_keyboard=kb_rows)


def _parse_vc_cb(data: str) -> tuple[bool, str]:
    """Extract (is_admin_view, job_id) from callbacks like prefix_a_VC_1001 or prefix_u_VC_1001."""
    parts = data.split("_", 2)
    if len(parts) == 3 and parts[1] in ("a", "u"):
        return parts[1] == "a", parts[2]
    return False, data.split("_", 1)[1]


@dp.callback_query(F.data == "my_active_orders")
async def show_active_vc_orders(callback: types.CallbackQuery):
    await safe_answer(callback)
    uid = callback.from_user.id
    jobs = [j for j in vc_engine.active_jobs.values() if j["user_id"] == uid]
    scheds = [j for j in vc_engine.scheduled_jobs.values() if j["user_id"] == uid]

    if not jobs and not scheds:
        return await safe_edit(
            callback.message,
            f"<blockquote>{pe('BELL')} Abhi aapka koi active ya scheduled VC order nahi chal raha hai.</blockquote>",
            reply_markup=make_nav_kb(),
        )

    lines = [f"<blockquote>{pe('ROCKET')} <b>YOUR ACTIVE &amp; SCHEDULED VC ORDERS</b>\n"]
    kb_rows = []
    for j in jobs:
        rem = max(0, int(j["end_time"] - time.time()))
        mic_i = "🔇" if j.get("mic_muted", True) else "🎙️"
        dyn_i = "🔄" if j.get("dynamic_mode", False) else ""
        lines.append(
            f"🟢 <b>{j['job_id']}</b> {mic_i}{dyn_i} | <code>{esc_html(j['title'][:20])}</code>\n"
            f"   🤖 <code>{len(j['workers'])} IDs</code> | ⏳ <code>{rem // 60}m {rem % 60}s left</code> | 💸 <code>{fmt_num(j['cost'])} Cr</code>"
        )
        kb_rows.append([
            InlineKeyboardButton(text=f"🎛️ Live Controls ({j['job_id']})", callback_data=f"managevc_u_{j['job_id']}", style="success"),
            InlineKeyboardButton(text="🛑 Stop", callback_data=f"stopvc_u_{j['job_id']}", style="danger"),
        ])

    for s in scheds:
        lines.append(f"📅 <b>{s['job_id']}</b> | 🤖 <code>{s['qty']} IDs × {s['duration_mins']}m</code>\n   🕒 <code>{s['run_at_ist']}</code>")
        kb_rows.append([InlineKeyboardButton(text=f"❌ Cancel {s['job_id']}", callback_data=f"cancelsched_{s['job_id']}", style="danger")])

    lines.append("</blockquote>")
    kb_rows.append([InlineKeyboardButton(text="🔄 Refresh List", callback_data="my_active_orders", style="primary")])
    kb_rows.extend(get_nav_rows())
    await safe_edit(callback.message, "\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows))


def _can_control_job(uid: int, job: dict) -> bool:
    return job["user_id"] == uid or has_power(uid, "active_vcs")


@dp.callback_query(F.data.startswith("managevc_"))
async def manage_single_live_vc(callback: types.CallbackQuery):
    is_adm_view, jid = _parse_vc_cb(callback.data)
    job = vc_engine.active_jobs.get(jid)
    if not job or not _can_control_job(callback.from_user.id, job):
        return await safe_answer(callback, "⚠️ VC Order already completed!", show_alert=True)
    await safe_answer(callback)
    text, kb = build_live_vc_control_view(jid, back_to_admin=is_adm_view)
    if text:
        sent_p = await safe_edit(callback.message, text, reply_markup=kb)
        if sent_p and jid in vc_engine.active_jobs:
            vc_engine.active_jobs[jid]["panel_chat_id"] = sent_p.chat.id
            vc_engine.active_jobs[jid]["panel_msg_id"] = sent_p.message_id
            vc_engine.active_jobs[jid]["panel_is_admin"] = is_adm_view


@dp.callback_query(F.data.startswith("vcmic_"))
async def toggle_live_vc_mic(callback: types.CallbackQuery):
    is_adm_view, jid = _parse_vc_cb(callback.data)
    job = vc_engine.active_jobs.get(jid)
    if not job or not _can_control_job(callback.from_user.id, job):
        return await safe_answer(callback, "⚠️ Order expired!", show_alert=True)
    new_muted = not job.get("mic_muted", True)
    await vc_engine.set_job_mic_state(jid, new_muted, actor_id=callback.from_user.id)
    await safe_answer(callback, "🔇 All members Mic OFF (Muted)!" if new_muted else "🎙️ All members Mic ON!", show_alert=True)
    text, kb = build_live_vc_control_view(jid, back_to_admin=is_adm_view)
    if text:
        await safe_edit(callback.message, text, reply_markup=kb)


@dp.callback_query(F.data.startswith("vcdyn_"))
async def toggle_live_vc_dynamic(callback: types.CallbackQuery):
    is_adm_view, jid = _parse_vc_cb(callback.data)
    job = vc_engine.active_jobs.get(jid)
    if not job or not _can_control_job(callback.from_user.id, job):
        return await safe_answer(callback, "⚠️ Order expired!", show_alert=True)
    turning_off = bool(job.get("dynamic_mode", False))
    if turning_off:
        await safe_answer(callback, "🔴 Stopping Dynamic Mode & restoring full IDs...")
    ok, is_on, refilled = await vc_engine.toggle_dynamic_mode(jid)
    if ok:
        await send_bot_log(
            "VC_DYNAMIC_TOGGLED",
            pe("DYNAMIC"),
            user=callback.from_user,
            fields=[("Job ID", f"<code>{jid}</code>"), ("State", "ON" if is_on else f"OFF (Restored +{refilled} IDs)")],
        )
        if not turning_off:
            await safe_answer(callback, "🔄 Dynamic Joining ON (Zero-Drift Cycle)!", show_alert=True)
    text, kb = build_live_vc_control_view(jid, back_to_admin=is_adm_view)
    if text:
        await safe_edit(callback.message, text, reply_markup=kb)


@dp.callback_query(F.data.startswith("vcaddid_"))
async def live_add_vc_member(callback: types.CallbackQuery):
    is_adm_view, jid = _parse_vc_cb(callback.data)
    job = vc_engine.active_jobs.get(jid)
    if not job or not _can_control_job(callback.from_user.id, job):
        return await safe_answer(callback, "⚠️ Order expired!", show_alert=True)
    await safe_answer(callback, "➕ Adding +1 ID to live VC...")
    ok, msg = await vc_engine.add_member_to_job(jid, actor_id=callback.from_user.id)
    text, kb = build_live_vc_control_view(jid, back_to_admin=is_adm_view)
    if text:
        await safe_edit(callback.message, text, reply_markup=kb)
    if not ok:
        await callback.message.answer(f"<blockquote>⚠️ {esc_html(msg)}</blockquote>", parse_mode="HTML")


@dp.callback_query(F.data.startswith("vcremid_"))
async def live_remove_vc_member(callback: types.CallbackQuery):
    is_adm_view, jid = _parse_vc_cb(callback.data)
    job = vc_engine.active_jobs.get(jid)
    if not job or not _can_control_job(callback.from_user.id, job):
        return await safe_answer(callback, "⚠️ Order expired!", show_alert=True)
    ok, msg = await vc_engine.remove_member_from_job(jid, actor_id=callback.from_user.id)
    await safe_answer(callback, f"✅ {msg}" if ok else f"⚠️ {msg}", show_alert=True)
    text, kb = build_live_vc_control_view(jid, back_to_admin=is_adm_view)
    if text:
        await safe_edit(callback.message, text, reply_markup=kb)


@dp.callback_query(F.data.startswith("vcext_"))
async def live_extend_vc_time(callback: types.CallbackQuery):
    parts = callback.data.split("_")
    is_adm_view = parts[1] == "a"
    jid = f"{parts[2]}_{parts[3]}"
    extra_mins = int(parts[4])
    job = vc_engine.active_jobs.get(jid)
    if not job or not _can_control_job(callback.from_user.id, job):
        return await safe_answer(callback, "⚠️ Order expired!", show_alert=True)
    ok, msg = await vc_engine.extend_job_time(jid, extra_mins, actor_id=callback.from_user.id)
    await safe_answer(callback, f"✅ {msg}" if ok else f"❌ {msg}", show_alert=True)
    text, kb = build_live_vc_control_view(jid, back_to_admin=is_adm_view)
    if text:
        await safe_edit(callback.message, text, reply_markup=kb)


@dp.callback_query(F.data.startswith("stopvc_"))
async def force_stop_vc_order(callback: types.CallbackQuery):
    is_adm_view, jid = _parse_vc_cb(callback.data)
    job = vc_engine.active_jobs.get(jid)
    if not job or not _can_control_job(callback.from_user.id, job):
        return await safe_answer(callback, "⚠️ Order already finished!", show_alert=True)
    await vc_engine.stop_vc_job(jid, notify_user=False, auto_expired=False)
    await safe_answer(callback, "✅ All IDs left this VC safely!", show_alert=True)
    if is_adm_view:
        await admin_live_vcs_cb(callback)
    else:
        await show_active_vc_orders(callback)


@dp.callback_query(F.data.startswith("cancelsched_"))
async def cancel_scheduled_vc_order(callback: types.CallbackQuery):
    sid = callback.data.replace("cancelsched_", "")
    s = vc_engine.scheduled_jobs.pop(sid, None)
    if not s or (s["user_id"] != callback.from_user.id and not has_power(callback.from_user.id, "active_vcs")):
        return await safe_answer(callback, "⚠️ Already executed or cancelled!", show_alert=True)
    if s.get("task") and not s["task"].done():
        s["task"].cancel()
    cursor.execute("UPDATE vc_history SET status = 'CANCELLED' WHERE job_id = ?", (sid,))
    db_conn.commit()
    await safe_answer(callback, "✅ Scheduled VC Cancelled!", show_alert=True)
    await show_active_vc_orders(callback)


# =====================================================================
# 14. FAMGATEWAY DEPOSIT + BUY GIFT CARD + LIVE PAYMENT PROGRESS BAR
# =====================================================================
def fulfill_payment_in_db(order_id: str, utr: str, sender_name: str = "Verified Payer") -> tuple[bool, dict]:
    cursor.execute("SELECT * FROM payments WHERE order_id = ?", (order_id,))
    pay = cursor.fetchone()
    if not pay or pay["status"] == "paid":
        return False, {}

    pay_type = pay["pay_type"] or "deposit"
    meta = {}
    try:
        meta = json.loads(pay["meta_json"] or "{}")
    except Exception:
        meta = {}

    cursor.execute("UPDATE payments SET status = 'paid', utr = ? WHERE order_id = ?", (utr, order_id))
    cursor.execute(
        "UPDATE users SET total_paid_inr = total_paid_inr + ? WHERE user_id = ?",
        (pay["amount"], pay["user_id"]),
    )

    generated_code = ""
    if pay_type == "giftcard":
        cr_per_user = float(meta.get("credits_per_user", 1.0))
        max_users = int(meta.get("max_users", 1))
        generated_code = generate_random_gift_code("GIFT", 8)
        cursor.execute(
            "REPLACE INTO promo_codes (code, amount, max_uses, current_uses, created_by, created_at) VALUES (?, ?, ?, 0, ?, ?)",
            (generated_code, cr_per_user, max_users, pay["user_id"], full_date_ist()),
        )
    else:
        cursor.execute("UPDATE users SET credits = credits + ? WHERE user_id = ?", (pay["credits"], pay["user_id"]))

    db_conn.commit()
    u = get_user(pay["user_id"])
    return True, {
        "user_id": pay["user_id"],
        "user_name": (u["first_name"] or u["username"] or "User") if u else sender_name,
        "amount": pay["amount"],
        "credits": pay["credits"],
        "new_balance": fmt_num(u["credits"]) if u else fmt_num(pay["credits"]),
        "chat_id": pay["chat_id"],
        "message_id": pay["message_id"],
        "status_msg_id": meta.get("status_msg_id", 0),
        "utr": utr,
        "pay_type": pay_type,
        "meta": meta,
        "gift_code": generated_code,
    }


async def generate_and_send_locked_qr(
    callback: types.CallbackQuery,
    amount: float,
    pay_type: str = "deposit",
    gift_meta: dict | None = None,
):
    """Unified QR generator for BOTH Wallet Deposit and Buy Gift Card + Live Progress Bar."""
    rate = get_setting("rupee_to_credit", float)
    if pay_type == "giftcard" and gift_meta:
        credits_total = fmt_num(gift_meta["credits_per_user"] * gift_meta["max_users"])
        title_lbl = f"{pe('GIFT')} <b>GIFT CARD UPI PAYMENT QR</b>"
        extra_desc = (
            f"{pe('COIN')} <b>Per User Credit:</b> <code>{fmt_num(gift_meta['credits_per_user'])} Cr</code>\n"
            f"{pe('USER')} <b>Total Users Limit:</b> <code>{gift_meta['max_users']} Users</code>\n"
        )
        back_cb, back_lbl = "buy_gift_card", "🔙 Back to Gift Card"
    else:
        credits_total = fmt_num(amount * rate)
        title_lbl = f"{pe('QR')} <b>LOCKED UPI PAYMENT QR</b>"
        extra_desc = f"{pe('COIN')} <b>Credits to Receive:</b> <code>+{credits_total} Cr</code>\n"
        back_cb, back_lbl = "deposit_menu", "🔙 Back to Deposit"

    await safe_edit(callback.message, f"<blockquote>{pe('BOLT')} Generating ₹{fmt_num(amount)}/- Locked UPI QR...</blockquote>")

    order = None
    last_err = None
    for attempt in range(2):
        try:
            order = await asyncio.to_thread(
                fg.create_order,
                amount=float(amount),
                customer_name=callback.from_user.first_name or f"User_{callback.from_user.id}",
            )
            break
        except Exception as e:
            last_err = e
            if attempt == 0:
                await asyncio.sleep(1.5)

    if order is None:
        await send_bot_log(
            "PAYMENT_GATEWAY_ERROR",
            pe("ALERT"),
            user=callback.from_user,
            fields=[
                ("Type", f"<code>{pay_type.upper()}</code>"),
                ("Amount", f"<code>₹{fmt_num(amount)}/-</code>"),
                ("Internal Error", f"<code>{esc_html(str(last_err)[:220])}</code>"),
            ],
        )
        err_kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=f"👑 Contact Owner (@{get_owner_username()})", url=f"https://t.me/{get_owner_username()}", style="primary")],
                *get_nav_rows(back_cb, back_lbl),
            ]
        )
        return await safe_edit(
            callback.message,
            f"<blockquote>{pe('ALERT')} <b>PAYMENT SERVER BUSY</b>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"Abhi payment server temporary busy hai, isliye QR generate nahi ho paya.\n"
            f"Kripya 1–2 minute baad dobara try karein ya <b>Owner / Admin (@{get_owner_username()})</b> se contact karein.</blockquote>",
            reply_markup=err_kb,
        )

    qr = qrcode.QRCode(box_size=10, border=4)
    qr.add_data(order.upi_intent)
    qr.make(fit=True)
    bio = io.BytesIO()
    qr.make_image(fill_color="black", back_color="white").save(bio, format="PNG")

    try:
        await callback.message.delete()
    except Exception:
        pass

    sent = await callback.message.answer_photo(
        photo=BufferedInputFile(bio.getvalue(), filename=f"{order.order_id}.png"),
        caption=(
            f"<blockquote>{title_lbl}\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"🆔 <b>Order ID:</b> <code>{order.order_id}</code>\n"
            f"{pe('MONEY')} <b>Exact Amount:</b> <code>₹{fmt_num(amount)}/-</code>\n"
            f"{extra_desc}\n"
            f"{pe('TIMER')} <b>Valid For:</b> <code>10 Minutes</code>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"<i>Scan &amp; Pay using any UPI app (GPay / PhonePe / Paytm / FamPay).</i></blockquote>"
        ),
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=f"📲 Pay ₹{fmt_num(amount)}/- Now", url=order.checkout_url, style="success")],
                *get_nav_rows(back_cb, back_lbl),
            ]
        ),
        parse_mode="HTML",
    )

    # Live Payment Detection Progress Bar Message (Premium Quoted)
    status_msg = await callback.message.answer(
        f"<blockquote>{pe('BOLT')} <b>LIVE PAYMENT DETECTION ACTIVE</b> {pe('SHIELD')}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🆔 <b>Order:</b> <code>{order.order_id}</code> | 💵 <code>₹{fmt_num(amount)}/-</code>\n"
        f"📡 <b>Status:</b> <i>Waiting for UPI confirmation...</i>\n"
        f"<code>▰▱▱▱▱▱▱▱▱▱</code> <b>Scanning...</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"<i>Payment karte hi 3–5 seconds mein auto-verify hoga. Kripya wait karein!</i></blockquote>",
        parse_mode="HTML",
    )

    meta_dict = dict(gift_meta or {})
    meta_dict["status_msg_id"] = status_msg.message_id

    cursor.execute(
        """
        INSERT INTO payments (order_id, user_id, amount, credits, status, chat_id, message_id, pay_type, meta_json, created_at)
        VALUES (?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?)
        """,
        (
            order.order_id,
            callback.from_user.id,
            float(amount),
            float(credits_total),
            sent.chat.id,
            sent.message_id,
            pay_type,
            json.dumps(meta_dict),
            full_date_ist(),
        ),
    )
    db_conn.commit()
    await send_bot_log(
        "PAYMENT_QR_CREATED",
        pe("QR"),
        user=callback.from_user,
        fields=[
            ("Type", f"<code>{pay_type.upper()}</code>"),
            ("Order ID", f"<code>{order.order_id}</code>"),
            ("Amount", f"<code>₹{fmt_num(amount)}/-</code>"),
        ],
    )
    track_task(poll_famgateway_payment(order.order_id))


@dp.callback_query(F.data == "deposit_menu")
async def show_deposit_menu(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await safe_answer(callback)
    rate = get_setting("rupee_to_credit", float)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=f"₹50 ({fmt_num(50 * rate)} Cr)", callback_data="quickdep_50", style="success"),
                InlineKeyboardButton(text=f"₹80 ({fmt_num(80 * rate)} Cr)", callback_data="quickdep_80", style="success"),
            ],
            [
                InlineKeyboardButton(text=f"₹100 ({fmt_num(100 * rate)} Cr)", callback_data="quickdep_100", style="success"),
                InlineKeyboardButton(text=f"₹200 ({fmt_num(200 * rate)} Cr)", callback_data="quickdep_200", style="primary"),
            ],
            [InlineKeyboardButton(text=f"🔥 ₹500 ({fmt_num(500 * rate)} Cr)", callback_data="quickdep_500", style="primary")],
            [InlineKeyboardButton(text="🔢 Custom Amount (Numpad)", callback_data="custom_dep_numpad", style="primary")],
            *get_nav_rows(),
        ]
    )
    await safe_edit(
        callback.message,
        f"<blockquote>{pe('DIAMOND')} <b>INSTANT ZERO-FEE UPI DEPOSIT</b> {pe('STAR')}\n\n"
        f"💱 <b>Exchange Rate:</b> <code>₹1/- = {fmt_num(rate)} Credits</code>\n"
        f"{pe('BOLT')} <b>Live Auto-Detection:</b> Real-time progress bar + PNG &amp; PDF Invoice\n\n"
        f"Select a pack below or enter a custom amount:</blockquote>",
        reply_markup=kb,
    )


@dp.callback_query(F.data.startswith("quickdep_"))
async def handle_premade_deposit_click(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    await safe_answer(callback)
    await generate_and_send_locked_qr(callback, float(callback.data.replace("quickdep_", "")), pay_type="deposit")


@dp.callback_query(F.data == "custom_dep_numpad")
async def start_custom_deposit_numpad(callback: types.CallbackQuery, state: FSMContext):
    await safe_answer(callback)
    await state.set_state(DepositFlow.waiting_for_amount)
    await state.update_data(dep_amount="")
    await safe_edit(
        callback.message,
        f"<blockquote>{pe('COIN')} <b>CUSTOM DEPOSIT AMOUNT</b>\n\n💵 <b>Entered Amount:</b> <code>₹_/-</code></blockquote>",
        reply_markup=get_numpad("dep", "deposit_menu", "🔙 Back"),
    )


@dp.callback_query(DepositFlow.waiting_for_amount, F.data.startswith("dep_"))
async def handle_deposit_numpad(callback: types.CallbackQuery, state: FSMContext):
    act = callback.data.split("_")[1]
    val = (await state.get_data()).get("dep_amount", "")
    if act == "clear":
        val = ""
    elif act == "submit":
        if not val or int(val) < 1:
            return await safe_answer(callback, "⚠️ Minimum deposit ₹1/- hai!", show_alert=True)
        await state.clear()
        return await generate_and_send_locked_qr(callback, float(val), pay_type="deposit")
    elif len(val) < 5:
        val += act
    await state.update_data(dep_amount=val)
    await safe_answer(callback)
    await safe_edit(
        callback.message,
        f"<blockquote>{pe('COIN')} <b>CUSTOM DEPOSIT AMOUNT</b>\n\n💵 <b>Entered Amount:</b> <code>₹{val or '_'}/-</code></blockquote>",
        reply_markup=get_numpad("dep", "deposit_menu", "🔙 Back"),
    )


# --- USER BUY GIFT CARD FLOW (CUSTOM CREDITS x USERS -> UPI QR -> RANDOM CODE) ---
@dp.callback_query(F.data == "buy_gift_card")
async def start_buy_gift_card(callback: types.CallbackQuery, state: FSMContext):
    await safe_answer(callback)
    await state.set_state(GiftCardFlow.waiting_for_credits_per_user)
    await state.update_data(gc_cr="", gc_users="")
    rate = get_setting("rupee_to_credit", float)
    price_per_cr = round(1.0 / rate, 2) if rate > 0 else 1.0
    await safe_edit(
        callback.message,
        f"<blockquote>{pe('GIFT')} <b>BUY CUSTOM GIFT CARD — STEP 1/2</b>\n\n"
        f"💱 <b>Rate:</b> <code>₹{fmt_num(price_per_cr)} / Credit</code> (<code>₹1 = {fmt_num(rate)} Cr</code>)\n\n"
        f"Har ek user ko kitne credits milenge? Keypad se enter karein:\n"
        f"{pe('COIN')} <b>Credits / User:</b> <code>_</code></blockquote>",
        reply_markup=get_numpad("gccr", "main_menu", "🔙 Cancel"),
    )


@dp.callback_query(GiftCardFlow.waiting_for_credits_per_user, F.data.startswith("gccr_"))
async def handle_gc_credits_numpad(callback: types.CallbackQuery, state: FSMContext):
    act = callback.data.split("_")[1]
    val = (await state.get_data()).get("gc_cr", "")
    if act == "clear":
        val = ""
    elif act == "submit":
        if not val or int(val) < 1:
            return await safe_answer(callback, "⚠️ Minimum 1 credit per user enter karein!", show_alert=True)
        await state.update_data(gc_cr=val, gc_users="")
        await state.set_state(GiftCardFlow.waiting_for_max_users)
        await safe_answer(callback)
        return await safe_edit(
            callback.message,
            f"<blockquote>{pe('GIFT')} <b>BUY CUSTOM GIFT CARD — STEP 2/2</b>\n\n"
            f"{pe('COIN')} <b>Credits / User:</b> <code>{val} Cr</code>\n\n"
            f"Yeh gift code kitne users claim kar sakenge? Keypad se enter karein:\n"
            f"{pe('USER')} <b>Total Users:</b> <code>_</code></blockquote>",
            reply_markup=get_numpad("gcusr", "buy_gift_card", "🔙 Back"),
        )
    elif len(val) < 5:
        val += act
    await state.update_data(gc_cr=val)
    await safe_answer(callback)
    await safe_edit(
        callback.message,
        f"<blockquote>{pe('GIFT')} <b>BUY CUSTOM GIFT CARD — STEP 1/2</b>\n\n"
        f"{pe('COIN')} <b>Credits / User:</b> <code>{val or '_'}</code></blockquote>",
        reply_markup=get_numpad("gccr", "main_menu", "🔙 Cancel"),
    )


@dp.callback_query(GiftCardFlow.waiting_for_max_users, F.data.startswith("gcusr_"))
async def handle_gc_users_numpad(callback: types.CallbackQuery, state: FSMContext):
    act = callback.data.split("_")[1]
    data = await state.get_data()
    val = data.get("gc_users", "")
    cr_per = int(data.get("gc_cr", "1"))
    if act == "clear":
        val = ""
    elif act == "submit":
        if not val or int(val) < 1:
            return await safe_answer(callback, "⚠️ Minimum 1 user enter karein!", show_alert=True)
        max_u = int(val)
        total_cr = cr_per * max_u
        rate = max(0.01, get_setting("rupee_to_credit", float))
        total_inr = max(1.0, round(total_cr / rate, 2))
        await state.update_data(gc_users=val, gc_inr=total_inr)
        await safe_answer(callback)
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=f"📲 Pay ₹{fmt_num(total_inr)}/- (Generate QR)", callback_data="gc_pay_now", style="success")],
                *get_nav_rows("buy_gift_card", "🔙 Edit Gift Card"),
            ]
        )
        return await safe_edit(
            callback.message,
            f"<blockquote>{pe('GIFT')} <b>GIFT CARD ORDER SUMMARY</b> {pe('STAR')}\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"{pe('COIN')} <b>Credits / User:</b> <code>{cr_per} Cr</code>\n"
            f"{pe('USER')} <b>Max Users Limit:</b> <code>{max_u} Users</code>\n"
            f"{pe('DIAMOND')} <b>Total Credits Value:</b> <code>{total_cr} Cr</code>\n"
            f"{pe('MONEY')} <b>Total Payable Amount:</b> <code>₹{fmt_num(total_inr)}/-</code>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"<i>Pay button dabate hi UPI QR generate hoga aur payment verify hote hi aapko ek random Redeem Code mil jayega!</i></blockquote>",
            reply_markup=kb,
        )
    elif len(val) < 4:
        val += act
    await state.update_data(gc_users=val)
    await safe_answer(callback)
    await safe_edit(
        callback.message,
        f"<blockquote>{pe('GIFT')} <b>BUY CUSTOM GIFT CARD — STEP 2/2</b>\n\n"
        f"{pe('COIN')} <b>Credits / User:</b> <code>{cr_per} Cr</code>\n"
        f"{pe('USER')} <b>Total Users:</b> <code>{val or '_'}</code></blockquote>",
        reply_markup=get_numpad("gcusr", "buy_gift_card", "🔙 Back"),
    )


@dp.callback_query(F.data == "gc_pay_now")
async def gc_generate_qr_cb(callback: types.CallbackQuery, state: FSMContext):
    data = await state.get_data()
    if not data.get("gc_cr") or not data.get("gc_users"):
        return await safe_answer(callback, "⚠️ Session expired! Dobara select karein.", show_alert=True)
    cr_per = int(data["gc_cr"])
    max_u = int(data["gc_users"])
    total_inr = float(data["gc_inr"])
    await state.clear()
    await safe_answer(callback)
    await generate_and_send_locked_qr(
        callback,
        total_inr,
        pay_type="giftcard",
        gift_meta={"credits_per_user": cr_per, "max_users": max_u},
    )


async def notify_payment_success(order_id: str, info: dict):
    is_gc = info.get("pay_type") == "giftcard"
    png_b, pdf_b = await asyncio.to_thread(
        generate_custom_receipt_files,
        order_id,
        info["user_id"],
        info["user_name"],
        info["amount"],
        info["credits"],
        info["utr"],
        info["new_balance"],
        "GIFT CARD UPI PAYMENT RECEIPT" if is_gc else "OFFICIAL VERIFIED UPI PAYMENT RECEIPT",
    )
    for mid in (info.get("message_id"), info.get("status_msg_id")):
        if mid:
            try:
                await bot.delete_message(info["chat_id"], mid)
            except Exception:
                pass

    try:
        if is_gc:
            gcode = info["gift_code"]
            cr_per = info["meta"].get("credits_per_user", 1)
            max_u = info["meta"].get("max_users", 1)
            card_txt, card_kb = await build_promo_broadcast_card(
                gcode, cr_per, max_u, custom_header=f"{pe('CHECK')} <b>GIFT CARD PURCHASED SUCCESSFULLY!</b>"
            )
            await bot.send_photo(
                info["chat_id"],
                BufferedInputFile(png_b, filename=f"GiftCard_{order_id}.png"),
                caption=(
                    f"<blockquote>{pe('GIFT')} <b>GIFT CARD READY!</b>\n"
                    f"🆔 <b>Order:</b> <code>{order_id}</code> | 💵 <code>₹{fmt_num(info['amount'])}/-</code>\n"
                    f"🎟️ <b>Code:</b> <code>{gcode}</code> ({cr_per} Cr × {max_u} Users)</blockquote>"
                ),
                parse_mode="HTML",
            )
            await bot.send_message(info["chat_id"], card_txt, reply_markup=card_kb, parse_mode="HTML")
        else:
            await bot.send_photo(
                info["chat_id"],
                BufferedInputFile(png_b, filename=f"Receipt_{order_id}.png"),
                caption=(
                    f"<blockquote>{pe('CHECK')} <b>PAYMENT VERIFIED &amp; CREDITED!</b>\n\n"
                    f"🆔 <b>Order:</b> <code>{order_id}</code>\n"
                    f"💵 <b>Paid:</b> <code>₹{fmt_num(info['amount'])}/-</code>\n"
                    f"🪙 <b>Added:</b> <code>+{fmt_num(info['credits'])} Cr</code>\n"
                    f"💎 <b>New Balance:</b> <code>{info['new_balance']} Cr</code></blockquote>"
                ),
                reply_markup=make_nav_kb(),
                parse_mode="HTML",
            )
            await bot.send_document(
                info["chat_id"],
                BufferedInputFile(pdf_b, filename=f"Invoice_{order_id}.pdf"),
                caption=f"📄 Official PDF Invoice — <code>{order_id}</code>",
                parse_mode="HTML",
            )
    except Exception:
        pass

    await send_bot_log(
        "GIFT_CARD_PURCHASED" if is_gc else "CREDIT_PURCHASE",
        pe("GIFT") if is_gc else pe("DIAMOND"),
        user=get_user(info["user_id"]),
        fields=[
            ("Order ID", f"<code>{order_id}</code>"),
            ("UTR", f"<code>{esc_html(info['utr'] or 'INSTANT')}</code>"),
            ("Paid", f"<code>₹{fmt_num(info['amount'])}/-</code>"),
            ("Value", f"<code>{info['gift_code']}</code>" if is_gc else f"<code>+{fmt_num(info['credits'])} Cr</code>"),
        ],
        photo_file=BufferedInputFile(png_b, filename=f"Log_{order_id}.png"),
    )


async def poll_famgateway_payment(order_id: str):
    """
    Polls FamGateway every 3s AND animates the live Payment Detection Progress Bar
    so users always see real-time scanning feedback while paying.
    """
    start_t = time.time()
    tick = 0
    stages = [
        "Scanning UPI Gateway...",
        "Checking Bank Settlement...",
        "Verifying Transaction UTR...",
        "Listening for Instant Webhook...",
    ]
    while time.time() - start_t < 600:
        await asyncio.sleep(3)
        tick += 1
        cursor.execute("SELECT status, chat_id, amount, meta_json FROM payments WHERE order_id = ?", (order_id,))
        row = cursor.fetchone()
        if not row or row["status"] != "pending":
            return

        # Animate live payment detection progress bar every 6 seconds
        if tick % 2 == 0:
            try:
                meta = json.loads(row["meta_json"] or "{}")
                s_mid = meta.get("status_msg_id", 0)
                if s_mid:
                    elapsed = int(time.time() - start_t)
                    rem_s = max(0, 600 - elapsed)
                    pos = (tick // 2) % 10 + 1
                    anim_bar = "▰" * pos + "▱" * (10 - pos)
                    stage_txt = stages[(tick // 2) % len(stages)]
                    await bot.edit_message_text(
                        chat_id=row["chat_id"],
                        message_id=s_mid,
                        text=(
                            f"<blockquote>{pe('BOLT')} <b>LIVE PAYMENT DETECTION ACTIVE</b> {pe('SHIELD')}\n"
                            f"━━━━━━━━━━━━━━━━━━\n"
                            f"🆔 <b>Order:</b> <code>{order_id}</code> | 💵 <code>₹{fmt_num(row['amount'])}/-</code>\n"
                            f"📡 <b>Status:</b> <i>{stage_txt}</i>\n"
                            f"<code>{anim_bar}</code> <b>{rem_s // 60}m {rem_s % 60}s left</b>\n"
                            f"━━━━━━━━━━━━━━━━━━\n"
                            f"<i>Bot lagatar aapki UPI payment detect kar raha hai — pay karte hi instant credit milega!</i></blockquote>"
                        ),
                        parse_mode="HTML",
                    )
            except Exception:
                pass

        try:
            st = await asyncio.to_thread(fg.get_status, order_id)
            if st.is_paid:
                ok, info = fulfill_payment_in_db(order_id, st.utr, st.sender_name or "UPI User")
                if ok:
                    await notify_payment_success(order_id, info)
                return
            if st.is_expired:
                cursor.execute("UPDATE payments SET status = 'expired' WHERE order_id = ?", (order_id,))
                db_conn.commit()
                try:
                    meta = json.loads(row["meta_json"] or "{}")
                    if meta.get("status_msg_id"):
                        await bot.edit_message_text(
                            chat_id=row["chat_id"],
                            message_id=meta["status_msg_id"],
                            text=f"<blockquote>{pe('ALERT')} <b>QR EXPIRED</b> (<code>{order_id}</code>). Naya QR generate karein.</blockquote>",
                            parse_mode="HTML",
                        )
                except Exception:
                    pass
                return
        except Exception:
            pass


# =====================================================================
# 15. VC JOIN FLOW (MIC TOGGLE + DYNAMIC TOGGLE + PRIVATE CALL SUPPORT)
# =====================================================================
def build_step4_confirm_view(uid: int, data: dict) -> tuple[str, InlineKeyboardMarkup]:
    req_qty = int(data["qty_input"])
    time_mins = int(data["time_input"])
    mic_muted = data.get("mic_muted", get_global_mic_muted())
    dyn_mode = data.get("dynamic_mode", False)
    start_fee = 0.0 if is_admin(uid) else max(0.0, get_setting("vc_start_fee", float))
    per_min = 0.0 if is_admin(uid) else round(req_qty * get_cost_per_id_min(), 2)
    est_total = 0.0 if is_admin(uid) else round(start_fee + (per_min * time_mins), 2)

    cost_block = (
        "<code>FREE (Admin Unlimited)</code>"
        if is_admin(uid)
        else f"<code>{fmt_num(start_fee)} Cr Start Fee</code> + <code>{fmt_num(per_min)} Cr/min</code> (Est. <code>{fmt_num(est_total)} Cr</code>)"
    )
    mic_txt = f"{pe('MIC_OFF')} OFF (All Muted)" if mic_muted else f"{pe('MIC_ON')} ON (Unmuted)"
    dyn_txt = f"{pe('DYNAMIC')} ON (1-2 IDs Dynamic)" if dyn_mode else "🔴 OFF (Static)"

    text = (
        f"<blockquote>{pe('ROCKET')} <b>STEP 4/4: CONFIGURE &amp; LAUNCH VC</b>\n\n"
        f"{pe('LINK')} <b>Target:</b> <code>{esc_html(data.get('invite_link', ''))}</code>\n"
        f"{pe('WOLF')} <b>Order:</b> <code>{req_qty} IDs × {time_mins} Mins</code>\n"
        f"🎙️ <b>Members Mic:</b> {mic_txt}\n"
        f"🔄 <b>Dynamic Joining:</b> {dyn_txt}\n"
        f"{pe('COIN')} <b>Billing:</b> {cost_block}</blockquote>"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🔇 Mic: OFF (Tap ON)" if mic_muted else "🎙️ Mic: ON (Tap OFF)",
                    callback_data="pre_toggle_mic",
                    style="primary" if mic_muted else "success",
                ),
                InlineKeyboardButton(
                    text="🔄 Dynamic: ON" if dyn_mode else "🔄 Dynamic: OFF",
                    callback_data="pre_toggle_dyn",
                    style="success" if dyn_mode else "primary",
                ),
            ],
            [InlineKeyboardButton(text="⚡ Launch Fast Instant VC", callback_data="vcmode_instant", style="success")],
            [InlineKeyboardButton(text="📅 Schedule Future VC (IST)", callback_data="vcmode_schedule", style="primary")],
            *get_nav_rows("vc_back_to_step2", "🔙 Back"),
        ]
    )
    return text, kb


@dp.callback_query(F.data == "start_vc_flow")
async def vc_step1_link(callback: types.CallbackQuery, state: FSMContext):
    await safe_answer(callback)
    if vc_engine.available_count() == 0:
        return await safe_edit(
            callback.message,
            f"<blockquote>{pe('ALERT')} Filhal koi VC ID online nahi hai! Admin se sampark karein.</blockquote>",
            reply_markup=make_nav_kb(),
        )
    await state.set_state(VCJoinFlow.waiting_for_link)
    fine_amt = fmt_num(get_setting("vc_request_fine", float))
    start_fee = fmt_num(get_setting("vc_start_fee", float))
    fine_warn = (
        f"Agar aapne <b>Join-Request wala link</b> diya aur request fail hua, "
        f"toh penalty ke roop mein <code>{fine_amt} Credits</code> ka <b>Fine</b> katega!"
        if fine_amt > 0
        else "Join-Request link dene par IDs VC join nahi kar payengi."
    )
    recent_links = get_user_recent_vc_links(callback.from_user.id, limit=3)
    await state.update_data(recent_links=recent_links)
    kb_rows = []
    for idx_r, (rtitle, rlink) in enumerate(recent_links):
        kb_rows.append([
            InlineKeyboardButton(text=f"⚡ Quick: {rtitle}", callback_data=f"quicklink_{idx_r}", style="success")
        ])
    kb_rows.extend(get_nav_rows())
    recent_hint = "\n<i>Ya niche apne recent links par 1-tap karein:</i>" if recent_links else ""
    await safe_edit(
        callback.message,
        f"<blockquote>{pe('LINK')} <b>STEP 1/4: SEND VC / PRIVATE CALL LINK</b>\n\n"
        f"🟢 <b>Online VC Pool:</b> <code>{vc_engine.available_count()} IDs Ready</code> (Multi-VC)\n"
        f"{pe('MONEY')} <b>Starting Fee:</b> <code>{start_fee} Cr</code> (+ per-min usage billing)\n"
        f"<i>Supports: Group/Channel links, <code>@username</code>, Private Invite links &amp; Private Voice Call links (<code>t.me/call/...</code> / <code>?voicechat=...</code>)!</i>\n\n"
        f"{pe('ALERT')} <b>SAFF WARNING (DIRECT LINK ONLY):</b>\n"
        f"Hamesha <b>Direct Join Link</b> dein! {fine_warn}{recent_hint}</blockquote>",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows),
    )


@dp.callback_query(VCJoinFlow.waiting_for_link, F.data.startswith("quicklink_"))
async def vc_step1_quick_recent_link(callback: types.CallbackQuery, state: FSMContext):
    data = await state.get_data()
    recents = data.get("recent_links", [])
    idx_r = int(callback.data.replace("quicklink_", ""))
    if idx_r < 0 or idx_r >= len(recents):
        return await safe_answer(callback, "⚠️ Link expired!", show_alert=True)
    item = recents[idx_r]
    link = item[1] if isinstance(item, (list, tuple)) else item
    await safe_answer(callback, "⚡ Recent link selected!")
    await state.update_data(invite_link=link, qty_input="", mic_muted=get_global_mic_muted(), dynamic_mode=False)
    await state.set_state(VCJoinFlow.waiting_for_quantity)
    await safe_edit(
        callback.message,
        f"<blockquote>🔢 <b>STEP 2/4: SELECT NUMBER OF VC IDs</b>\n\n"
        f"{pe('LINK')} <b>Target:</b> <code>{esc_html(link)}</code>\n"
        f"🟢 <b>Max Available:</b> <code>{vc_engine.available_count()} IDs</code>\n"
        f"🤖 <b>Selected:</b> <code>_</code></blockquote>",
        reply_markup=get_numpad("qty", "start_vc_flow", "🔙 Back"),
    )


@dp.message(VCJoinFlow.waiting_for_link)
async def vc_step2_qty(message: types.Message, state: FSMContext):
    link = (message.text or "").strip()
    if not ("t.me/" in link or link.startswith("@")):
        return await message.reply(
            "<blockquote>❌ Valid Telegram group, channel ya private voice call link bhejein!</blockquote>",
            reply_markup=make_nav_kb(),
            parse_mode="HTML",
        )
    await state.update_data(invite_link=link, qty_input="", mic_muted=get_global_mic_muted(), dynamic_mode=False)
    await state.set_state(VCJoinFlow.waiting_for_quantity)
    await message.reply(
        f"<blockquote>🔢 <b>STEP 2/4: SELECT NUMBER OF VC IDs</b>\n\n"
        f"{pe('LINK')} <b>Target:</b> <code>{esc_html(link)}</code>\n"
        f"🟢 <b>Max Available:</b> <code>{vc_engine.available_count()} IDs</code>\n"
        f"🤖 <b>Selected:</b> <code>_</code></blockquote>",
        reply_markup=get_numpad("qty", "start_vc_flow", "🔙 Back"),
        parse_mode="HTML",
    )


@dp.callback_query(F.data == "vc_back_to_step2")
async def vc_back_to_step2_cb(callback: types.CallbackQuery, state: FSMContext):
    await safe_answer(callback)
    link = (await state.get_data()).get("invite_link", "")
    await state.update_data(qty_input="")
    await state.set_state(VCJoinFlow.waiting_for_quantity)
    await safe_edit(
        callback.message,
        f"<blockquote>🔢 <b>STEP 2/4: SELECT NUMBER OF VC IDs</b>\n\n"
        f"{pe('LINK')} <b>Target:</b> <code>{esc_html(link)}</code>\n"
        f"🟢 <b>Max Available:</b> <code>{vc_engine.available_count()} IDs</code>\n"
        f"🤖 <b>Selected:</b> <code>_</code></blockquote>",
        reply_markup=get_numpad("qty", "start_vc_flow", "🔙 Back"),
    )


@dp.callback_query(VCJoinFlow.waiting_for_quantity, F.data.startswith("qty_"))
async def vc_qty_numpad_handler(callback: types.CallbackQuery, state: FSMContext):
    act = callback.data.split("_")[1]
    data = await state.get_data()
    val = data.get("qty_input", "")
    if act == "clear":
        val = ""
    elif act == "submit":
        max_avail = vc_engine.available_count()
        if not val or int(val) < 1 or int(val) > max_avail:
            return await safe_answer(callback, f"⚠️ 1 se {max_avail} ke beech enter karein!", show_alert=True)
        await state.update_data(time_input="")
        await state.set_state(VCJoinFlow.waiting_for_time)
        await safe_answer(callback)
        return await safe_edit(
            callback.message,
            f"<blockquote>{pe('TIMER')} <b>STEP 3/4: SELECT VC DURATION (MINUTES)</b>\n\n"
            f"🤖 <b>Selected IDs:</b> <code>{val}</code>\n"
            f"⏱️ <b>Duration:</b> <code>_ mins</code></blockquote>",
            reply_markup=get_numpad("time", "vc_back_to_step2", "🔙 Back"),
        )
    elif len(val) < 3:
        val += act
    await state.update_data(qty_input=val)
    await safe_answer(callback)
    await safe_edit(
        callback.message,
        f"<blockquote>🔢 <b>STEP 2/4: SELECT NUMBER OF VC IDs</b>\n\n"
        f"{pe('LINK')} <b>Target:</b> <code>{esc_html(data.get('invite_link', ''))}</code>\n"
        f"🟢 <b>Max Available:</b> <code>{vc_engine.available_count()} IDs</code>\n"
        f"🤖 <b>Selected:</b> <code>{val or '_'}</code></blockquote>",
        reply_markup=get_numpad("qty", "start_vc_flow", "🔙 Back"),
    )


@dp.callback_query(VCJoinFlow.waiting_for_time, F.data.startswith("time_"))
async def vc_time_numpad_handler(callback: types.CallbackQuery, state: FSMContext):
    act = callback.data.split("_")[1]
    data = await state.get_data()
    val = data.get("time_input", "")
    if act == "clear":
        val = ""
    elif act == "submit":
        if not val or int(val) < 1:
            return await safe_answer(callback, "⚠️ Minimum 1 minute enter karein!", show_alert=True)
        req_qty = int(data["qty_input"])
        uid = callback.from_user.id
        if not is_admin(uid):
            start_fee = max(0.0, get_setting("vc_start_fee", float))
            min_needed = round(start_fee + (req_qty * get_cost_per_id_min()), 2)
            u = get_user(uid)
            bal = u["credits"] if u else 0.0
            if bal < min_needed:
                await safe_answer(callback)
                return await safe_edit(
                    callback.message,
                    f"<blockquote>❌ <b>INSUFFICIENT CREDITS!</b>\n\n"
                    f"Start Fee (<code>{fmt_num(start_fee)} Cr</code>) + 1st Minute ke liye minimum <code>{fmt_num(min_needed)} Cr</code> chahiye.\n"
                    f"🪙 <b>Your Balance:</b> <code>{fmt_num(bal)} Cr</code></blockquote>",
                    reply_markup=make_nav_kb("deposit_menu", "💳 Deposit Now"),
                )
        await state.update_data(time_input=val)
        await state.set_state(VCJoinFlow.waiting_for_launch_mode)
        await safe_answer(callback)
        text, kb = build_step4_confirm_view(uid, await state.get_data())
        return await safe_edit(callback.message, text, reply_markup=kb)
    elif len(val) < 4:
        val += act
    await state.update_data(time_input=val)
    await safe_answer(callback)
    await safe_edit(
        callback.message,
        f"<blockquote>{pe('TIMER')} <b>STEP 3/4: SELECT VC DURATION (MINUTES)</b>\n\n"
        f"🤖 <b>Selected IDs:</b> <code>{data.get('qty_input')}</code>\n"
        f"⏱️ <b>Duration:</b> <code>{val or '_'} mins</code></blockquote>",
        reply_markup=get_numpad("time", "vc_back_to_step2", "🔙 Back"),
    )


@dp.callback_query(VCJoinFlow.waiting_for_launch_mode, F.data == "pre_toggle_mic")
async def pre_launch_toggle_mic(callback: types.CallbackQuery, state: FSMContext):
    data = await state.get_data()
    new_muted = not data.get("mic_muted", get_global_mic_muted())
    await state.update_data(mic_muted=new_muted)
    await safe_answer(callback, "🔇 Mic set to OFF (Muted)" if new_muted else "🎙️ Mic set to ON")
    text, kb = build_step4_confirm_view(callback.from_user.id, await state.get_data())
    await safe_edit(callback.message, text, reply_markup=kb)


@dp.callback_query(VCJoinFlow.waiting_for_launch_mode, F.data == "pre_toggle_dyn")
async def pre_launch_toggle_dyn(callback: types.CallbackQuery, state: FSMContext):
    data = await state.get_data()
    new_dyn = not data.get("dynamic_mode", False)
    await state.update_data(dynamic_mode=new_dyn)
    await safe_answer(callback, "🔄 Dynamic Joining ON (1-2 IDs real cycle)" if new_dyn else "🔴 Dynamic Joining OFF")
    text, kb = build_step4_confirm_view(callback.from_user.id, await state.get_data())
    await safe_edit(callback.message, text, reply_markup=kb)


@dp.callback_query(F.data.startswith("canceljoin_"))
async def cancel_mid_joining_cb(callback: types.CallbackQuery):
    token = callback.data.replace("canceljoin_", "")
    sess = vc_engine.joining_sessions.get(token)
    if not sess:
        return await safe_answer(callback, "⚠️ Joining already finished!", show_alert=True)
    if sess["user_id"] != callback.from_user.id and not is_admin(callback.from_user.id):
        return await safe_answer(callback, "❌ Unauthorized!", show_alert=True)
    sess["cancelled"] = True
    await safe_answer(callback, "🛑 Cancelling joining & removing already joined IDs...", show_alert=True)


@dp.callback_query(VCJoinFlow.waiting_for_launch_mode, F.data == "vcmode_instant")
async def execute_instant_vc_order(callback: types.CallbackQuery, state: FSMContext):
    await safe_answer(callback)
    data = await state.get_data()
    req_qty = int(data["qty_input"])
    time_mins = int(data["time_input"])
    link = data["invite_link"]
    mic_muted = data.get("mic_muted", get_global_mic_muted())
    dyn_mode = data.get("dynamic_mode", False)
    uid = callback.from_user.id
    await state.clear()

    job_id, actual_joined, err_reason, was_cancelled = await vc_engine.dispatch_vc_order(
        uid, link, req_qty, time_mins, mic_muted=mic_muted, dynamic_mode=dyn_mode, progress_msg=callback.message
    )

    if was_cancelled:
        return await safe_edit(
            callback.message,
            f"<blockquote>🛑 <b>JOINING CANCELLED!</b>\n\nJo IDs beech mein join hui thi sabko safely VC se hata diya gaya hai. Koi credit nahi kata!</blockquote>",
            reply_markup=make_nav_kb("start_vc_flow", "🚀 New VC Order"),
        )

    if actual_joined == 0:
        fine_amt = get_setting("vc_request_fine", float) if not is_admin(uid) else 0.0
        is_req_fail = any(k in (err_reason or "").lower() for k in ["request", "approve", "invite_request"])
        if is_req_fail and fine_amt > 0:
            cursor.execute("UPDATE users SET credits = MAX(0, credits - ?), fines_paid = fines_paid + ? WHERE user_id = ?", (fine_amt, fine_amt, uid))
            db_conn.commit()
            await send_bot_log("VC_REQUEST_FINE", pe("MINUS"), user=callback.from_user, fields=[("Target", f"<code>{esc_html(link)}</code>"), ("Fine", f"<code>-{fmt_num(fine_amt)} Cr</code>")])
            return await safe_edit(
                callback.message,
                f"<blockquote>{pe('ALERT')} <b>JOIN-REQUEST LINK FAILED — FINE APPLIED!</b>\n\n{pe('FINE')} <b>Fine Deducted:</b> <code>-{fmt_num(fine_amt)} Cr</code></blockquote>",
                reply_markup=make_nav_kb("start_vc_flow", "🔙 Try Direct Link"),
            )
        return await safe_edit(
            callback.message,
            f"<blockquote>❌ <b>VC Join Failed (No Credits Charged)</b>\n\nReason: <code>{esc_html(err_reason)}</code></blockquote>",
            reply_markup=make_nav_kb("start_vc_flow", "🔙 Try Again"),
        )

    text, kb = build_live_vc_control_view(job_id, back_to_admin=False)
    if text:
        sent_p = await safe_edit(callback.message, text, reply_markup=kb)
        if sent_p and job_id in vc_engine.active_jobs:
            vc_engine.active_jobs[job_id]["panel_chat_id"] = sent_p.chat.id
            vc_engine.active_jobs[job_id]["panel_msg_id"] = sent_p.message_id
            vc_engine.active_jobs[job_id]["panel_is_admin"] = False


@dp.callback_query(VCJoinFlow.waiting_for_launch_mode, F.data == "vcmode_schedule")
async def ask_schedule_ist_time(callback: types.CallbackQuery, state: FSMContext):
    await safe_answer(callback)
    await state.set_state(VCJoinFlow.waiting_for_schedule_ist)
    await safe_edit(
        callback.message,
        f"<blockquote>📅 <b>SCHEDULE FUTURE VC (IST)</b>\n\n🕒 <b>Current IST:</b> <code>{now_ist().strftime('%d-%m-%Y %H:%M')}</code>\nSend <code>HH:MM</code> or <code>DD-MM-YYYY HH:MM</code>:</blockquote>",
        reply_markup=make_nav_kb("vc_back_to_step2", "🔙 Back"),
    )


@dp.message(VCJoinFlow.waiting_for_schedule_ist)
async def process_schedule_ist_input(message: types.Message, state: FSMContext):
    raw = (message.text or "").strip()
    now_dt = now_ist()
    try:
        if len(raw) <= 5 and ":" in raw:
            hh, mm = map(int, raw.split(":"))
            target_dt = now_dt.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if target_dt <= now_dt:
                target_dt += timedelta(days=1)
        else:
            target_dt = datetime.strptime(raw, "%d-%m-%Y %H:%M").replace(tzinfo=IST)
    except Exception:
        return await message.reply("<blockquote>❌ Invalid format! Use <code>HH:MM</code> or <code>DD-MM-YYYY HH:MM</code>.</blockquote>", parse_mode="HTML")

    delay = (target_dt - now_dt).total_seconds()
    if delay < 15:
        return await message.reply("<blockquote>⚠️ Kam se kam 15 second baad ka future IST time dalein!</blockquote>", parse_mode="HTML")

    data = await state.get_data()
    uid = message.from_user.id
    await state.clear()

    target_str = target_dt.strftime("%d-%m-%Y %I:%M %p IST")
    sid = vc_engine.schedule_future_vc_order(
        uid,
        data["invite_link"],
        int(data["qty_input"]),
        int(data["time_input"]),
        data.get("mic_muted", get_global_mic_muted()),
        data.get("dynamic_mode", False),
        delay,
        target_str,
    )
    await send_bot_log("VC_SCHEDULED", pe("BELL"), user=message.from_user, fields=[("Sched ID", f"<code>{sid}</code>"), ("Run At", f"<code>{target_str}</code>")])
    await message.reply(
        f"<blockquote>{pe('CHECK')} <b>VC SCHEDULED SUCCESSFULLY!</b>\n\n🆔 <code>{sid}</code> | 🕒 <code>{target_str}</code></blockquote>",
        reply_markup=make_nav_kb("my_active_orders", "📊 View Scheduled"),
        parse_mode="HTML",
    )


# =====================================================================
# 16. REDEEM PROMO CODE (MANUAL INPUT)
# =====================================================================
@dp.callback_query(F.data == "redeem_menu")
async def redeem_menu_cb(callback: types.CallbackQuery, state: FSMContext):
    await safe_answer(callback)
    await state.set_state(RedeemFlow.waiting_for_code)
    await safe_edit(
        callback.message,
        f"<blockquote>{pe('PROMO')} <b>REDEEM PROMO / GIFT CODE</b>\n\nApna promo ya gift card code yahan send karein:</blockquote>",
        reply_markup=make_nav_kb(),
    )


@dp.message(RedeemFlow.waiting_for_code)
async def redeem_code_process(message: types.Message, state: FSMContext):
    ok, reply_html = await execute_redeem_code_for_user(message.from_user, message.text or "")
    if ok:
        await state.clear()
    await message.reply(reply_html, reply_markup=make_nav_kb(), parse_mode="HTML")

# =====================================================================
# 17. ROLE-BASED SUPER ADMIN CONTROL ROOM (17 SPLIT GRANULAR POWERS)
# =====================================================================
async def cleanup_pending_login(admin_id: int):
    info = pending_logins.pop(admin_id, None)
    if info and info.get("client"):
        try:
            await info["client"].disconnect()
        except Exception:
            pass


@dp.callback_query(F.data == "admin_panel")
async def admin_panel_cb(callback: types.CallbackQuery, state: FSMContext):
    uid = callback.from_user.id
    if not is_admin(uid):
        return await safe_answer(callback, "❌ Unauthorized!", show_alert=True)
    await safe_answer(callback)
    await cleanup_pending_login(uid)
    await state.clear()

    cursor.execute("SELECT COUNT(*) as c FROM users")
    u_cnt = cursor.fetchone()["c"]
    cursor.execute("SELECT SUM(amount) as r FROM payments WHERE status = 'paid'")
    rev = cursor.fetchone()["r"] or 0.0
    cursor.execute("SELECT COUNT(*) as c FROM vc_sessions")
    sess_total = cursor.fetchone()["c"]
    cursor.execute("SELECT COUNT(*) as c FROM payments WHERE status = 'pending'")
    pend_pay = cursor.fetchone()["c"]

    svc_stopped = is_service_stopped()
    role_badge = "👑 SUPER OWNER" if is_super_owner(uid) else f"👮 ADMIN ({len(get_admin_powers(uid))} Powers)"

    text = (
        f"<blockquote>{pe('ADMIN')} <b>ADMIN CONTROL ROOM ({role_badge})</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{pe('CROWN')} <b>Super Owner ID:</b> <code>{get_super_owner_id()}</code>\n"
        f"⚡ <b>Bot Service:</b> <code>{'🔴 STOPPED' if svc_stopped else '🟢 RUNNING'}</code>\n"
        f"👥 <b>Users:</b> <code>{u_cnt}</code> | 💵 <b>Revenue:</b> <code>₹{fmt_num(rev)}/-</code>\n"
        f"📱 <b>VC Pool:</b> <code>{vc_engine.available_count()}/{sess_total} Online</code> "
        f"(<code>{len(vc_engine.active_jobs)} Active VCs</code>)\n"
        f"⏳ <b>Pending UPI:</b> <code>{pend_pay}</code> | "
        f"📡 <b>Logs:</b> <code>{esc_html(get_setting('log_channel_title', str))}</code>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"<i>Select a category below to manage controls cleanly:</i></blockquote>"
    )

    kb_rows: list[list[InlineKeyboardButton]] = []

    # Emergency Stop / Restart Service button always on top for fast access
    if has_power(uid, "service_control"):
        if svc_stopped:
            kb_rows.append([InlineKeyboardButton(text="🟢 Restart Bot Services", callback_data="admin_restart_service_now", style="success")])
        else:
            kb_rows.append([InlineKeyboardButton(text="🛑 Stop Services", callback_data="admin_stop_service_menu", style="danger")])

    # Build Category Buttons (Only show categories the admin has at least 1 power for!)
    cat_buttons: list[InlineKeyboardButton] = []
    if any(has_power(uid, p) for p in ("vc_login", "vc_manage", "active_vcs", "idle_leave")):
        cat_buttons.append(InlineKeyboardButton(text=f"📱 VC & Pool ({len(vc_engine.active_jobs)})", callback_data="admcat_vc", style="primary"))
    if any(has_power(uid, p) for p in ("user_lookup", "fsub")):
        cat_buttons.append(InlineKeyboardButton(text="👥 Users & F-Sub", callback_data="admcat_users", style="primary"))
    if any(has_power(uid, p) for p in ("credits", "rates", "welcome_gift", "promos", "referral", "fine_setup")):
        cat_buttons.append(InlineKeyboardButton(text="💱 Economy & Promos", callback_data="admcat_economy", style="success"))
    if any(has_power(uid, p) for p in ("broadcast", "emojis")):
        cat_buttons.append(InlineKeyboardButton(text="📣 Broadcast & UI", callback_data="admcat_ui", style="primary"))
    if any(has_power(uid, p) for p in ("log_channel", "backup_channel")):
        cat_buttons.append(InlineKeyboardButton(text="💾 Logs & Backup", callback_data="admcat_logs", style="primary"))
    if is_super_owner(uid):
        cat_buttons.append(InlineKeyboardButton(text="👑 Owner & Security", callback_data="admcat_owner", style="danger"))

    for i in range(0, len(cat_buttons), 2):
        kb_rows.append(cat_buttons[i : i + 2])

    kb_rows.append([InlineKeyboardButton(text="📘 My Admin Guide", callback_data="admin_guide", style="primary")])
    kb_rows.append([InlineKeyboardButton(text="🏠 Back to Home", callback_data="main_menu", style="danger")])
    await safe_edit(callback.message, text, reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows))


# --- CATEGORY 1: VC & POOL MANAGER ---
@dp.callback_query(F.data == "admcat_vc")
async def admcat_vc_cb(callback: types.CallbackQuery, state: FSMContext):
    uid = callback.from_user.id
    if not any(has_power(uid, p) for p in ("vc_login", "vc_manage", "active_vcs", "idle_leave")):
        return await safe_answer(callback, "❌ Unauthorized!", show_alert=True)
    await safe_answer(callback)
    await state.clear()

    cursor.execute("SELECT COUNT(*) as c FROM vc_sessions")
    db_tot = cursor.fetchone()["c"]
    in_vc = sum(1 for w in vc_engine.workers if len(w["active_chats"]) > 0)
    idle_w = max(0, len(vc_engine.workers) - in_vc)
    idle_mins = get_setting("idle_leave_mins", int)

    kb_rows = []
    row1 = []
    if has_power(uid, "vc_login"):
        row1.append(InlineKeyboardButton(text="📱 Login VC ID", callback_data="admin_phone_login", style="success"))
    if has_power(uid, "vc_manage"):
        row1.append(InlineKeyboardButton(text="🗂️ Manage VC IDs", callback_data="admin_manage_ids_0", style="primary"))
    if row1:
        kb_rows.append(row1)

    if has_power(uid, "active_vcs"):
        mic_def_off = get_global_mic_muted()
        kb_rows.append([
            InlineKeyboardButton(text=f"🔴 Active VCs ({len(vc_engine.active_jobs)})", callback_data="admin_live_vcs", style="primary"),
            InlineKeyboardButton(
                text="🔇 Default Mic: OFF" if mic_def_off else "🎙️ Default Mic: ON",
                callback_data="admin_toggle_global_mic",
                style="danger" if mic_def_off else "success",
            ),
        ])

    if has_power(uid, "vc_manage"):
        kb_rows.append([
            InlineKeyboardButton(text="🩺 Ping VC IDs", callback_data="admin_ping_sessions_now", style="primary"),
            InlineKeyboardButton(text="🔄 Sync & Repair Pool", callback_data="admin_sync_pool", style="success"),
        ])

    timer_row = []
    if has_power(uid, "idle_leave"):
        timer_row.append(InlineKeyboardButton(text=f"⏳ Idle Leave ({idle_mins}m)", callback_data="admin_idle_leave", style="primary"))
    if has_power(uid, "vc_manage"):
        timer_row.append(InlineKeyboardButton(text=f"🩺 Health ({get_setting('health_ping_mins', int)}m)", callback_data="admin_health_interval", style="primary"))
    if timer_row:
        kb_rows.append(timer_row)

    if has_power(uid, "vc_manage"):
        rot_hrs = get_setting("name_rot_hours", int)
        rot_lbl = f"{rot_hrs}h" if rot_hrs > 0 else "OFF"
        kb_rows.append([
            InlineKeyboardButton(text=f"🎭 Auto Name Rotate ({rot_lbl})", callback_data="admin_name_rot_menu", style="success")
        ])

    kb_rows.extend(get_nav_rows("admin_panel", "🔙 Back to Admin Panel"))
    await safe_edit(
        callback.message,
        f"<blockquote>{pe('FIRE')} <b>VC &amp; POOL MANAGER</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"💾 <b>DB Sessions:</b> <code>{db_tot}</code> | 🟢 <b>Online:</b> <code>{len(vc_engine.workers)}</code>\n"
        f"🎙️ <b>In VC:</b> <code>{in_vc}</code> | 💤 <b>Idle:</b> <code>{idle_w}</code>\n"
        f"🔴 <b>Active Orders:</b> <code>{len(vc_engine.active_jobs)}</code> | ⏳ <b>Idle Leave:</b> <code>{idle_mins}m</code></blockquote>",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows),
    )


@dp.callback_query(F.data == "admin_name_rot_menu")
async def admin_name_rot_menu_cb(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "vc_manage"):
        return await safe_answer(callback, "❌ No VC Manage Power!", show_alert=True)
    await safe_answer(callback)
    await state.clear()
    hrs = get_setting("name_rot_hours", int)
    hrs_disp = f"Every {hrs} Hours" if hrs > 0 else "🔴 OFF"
    running_disp = "🔄 Running Now..." if vc_engine._name_rot_lock.locked() else "🟢 Idle"
    cnts = get_name_bank_counts()
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔄 Change All Names Now", callback_data="admin_name_rot_now_ask", style="success")],
            [
                InlineKeyboardButton(text="♻️ Renew Cartridge", callback_data="admin_name_renew_menu", style="primary"),
                InlineKeyboardButton(text="📥 Export (.txt)", callback_data="admin_name_export_menu", style="primary"),
            ],
            [InlineKeyboardButton(text=f"⏱️ Set Auto-Rotate Timer ({hrs}h)", callback_data="admin_name_rot_timer", style="primary")],
            *get_nav_rows("admcat_vc", "🔙 Back to VC & Pool"),
        ]
    )
    await safe_edit(
        callback.message,
        f"<blockquote>🎭 <b>DYNAMIC NAME ROTATION &amp; CARTRIDGE</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"⏱️ <b>Auto-Rotate Timer:</b> <code>{hrs_disp}</code>\n"
        f"📡 <b>Status:</b> <code>{running_disp}</code> | 📱 <b>Online:</b> <code>{vc_engine.available_count()} IDs</code>\n"
        f"📦 <b>Loaded Cartridges:</b>\n"
        f"  👦 Boys: <code>{cnts['boy']}</code> | 👧 Girls: <code>{cnts['girl']}</code> | ✨ Neutral: <code>{cnts['neutral']}</code>\n"
        f"🔍 <b>Bio Rule:</b> Exact lowercase <code>boy</code> / <code>girl</code> (else Neutral)\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"<i>Manual trigger ke liye Secret Code required hai. Unique names guaranteed!</i></blockquote>",
        reply_markup=kb,
    )


@dp.callback_query(F.data == "admin_name_renew_menu")
async def admin_name_renew_menu_cb(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "vc_manage"):
        return await safe_answer(callback, "❌ Unauthorized!", show_alert=True)
    await safe_answer(callback)
    await state.clear()
    cnts = get_name_bank_counts()
    prevs = get_name_bank_prev_counts()
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"👦 Boys Cartridge ({cnts['boy']})", callback_data="renewcat_boy", style="success")],
            [InlineKeyboardButton(text=f"👧 Girls Cartridge ({cnts['girl']})", callback_data="renewcat_girl", style="success")],
            [InlineKeyboardButton(text=f"✨ Neutral Cartridge ({cnts['neutral']})", callback_data="renewcat_neutral", style="success")],
            [InlineKeyboardButton(text="↩️ Reset to Previous", callback_data="admin_name_rollback_menu", style="danger")],
            *get_nav_rows("admin_name_rot_menu", "🔙 Back to Name Rotation"),
        ]
    )
    await safe_edit(
        callback.message,
        f"<blockquote>♻️ <b>RENEW NAME CARTRIDGE</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"Jis category ke naam badalne hain us par click karein aur nayi <code>.txt</code> file bhejein (har line mein 1 naam).\n"
        f"Purane naam automatically <b>Previous Backup</b> mein save ho jayenge.\n\n"
        f"📦 <b>Active:</b> Boys <code>{cnts['boy']}</code> | Girls <code>{cnts['girl']}</code> | Neutral <code>{cnts['neutral']}</code>\n"
        f"↩️ <b>Previous Backup:</b> Boys <code>{prevs['boy']}</code> | Girls <code>{prevs['girl']}</code> | Neutral <code>{prevs['neutral']}</code></blockquote>",
        reply_markup=kb,
    )


@dp.callback_query(F.data.startswith("renewcat_"))
async def admin_ask_cartridge_file_cb(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "vc_manage"):
        return await safe_answer(callback, "❌ Unauthorized!", show_alert=True)
    await safe_answer(callback)
    gender = callback.data.replace("renewcat_", "")
    label_map = {"boy": "👦 Boys", "girl": "👧 Girls", "neutral": "✨ Neutral"}
    await state.update_data(cartridge_gender=gender)
    await state.set_state(AdminFlow.waiting_for_cartridge_file)
    await safe_edit(
        callback.message,
        f"<blockquote>♻️ <b>UPLOAD {label_map.get(gender, gender).upper()} CARTRIDGE (.txt)</b>\n\n"
        f"Apni <code>.txt</code> file yahan document ke roop mein bhejein (har line mein ek naam).\n"
        f"<i>Purane saare {gender} names hata kar naye names database mein load ho jayenge aur purani list Previous Backup mein save ho jayegi.</i></blockquote>",
        reply_markup=make_nav_kb("admin_name_renew_menu", "🔙 Cancel"),
    )


@dp.message(AdminFlow.waiting_for_cartridge_file, F.document)
async def admin_receive_cartridge_file(message: types.Message, state: FSMContext):
    if not has_power(message.from_user.id, "vc_manage"):
        return
    data = await state.get_data()
    gender = data.get("cartridge_gender", "boy")
    label_map = {"boy": "👦 Boys", "girl": "👧 Girls", "neutral": "✨ Neutral"}
    try:
        bio = io.BytesIO()
        file_obj = await bot.get_file(message.document.file_id)
        await bot.download_file(file_obj.file_path, destination=bio)
        raw_bytes = bio.getvalue()
        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw_bytes.decode("latin-1", errors="ignore")

        new_cnt, prev_cnt = renew_name_cartridge(gender, text)
        if new_cnt == 0:
            return await message.reply(
                "<blockquote>❌ File khali hai ya koi valid naam nahi mila! Ek valid <code>.txt</code> file bhejein.</blockquote>",
                parse_mode="HTML",
            )
        await state.clear()
        await send_bot_log(
            "NAME_CARTRIDGE_RENEWED",
            pe("STAR"),
            user=message.from_user,
            fields=[
                ("Category", f"<code>{gender.upper()}</code>"),
                ("New Names Loaded", f"<code>{new_cnt}</code>"),
                ("Saved to Previous", f"<code>{prev_cnt}</code>"),
            ],
        )
        await message.reply(
            f"<blockquote>{pe('CHECK')} <b>{label_map.get(gender, gender)} CARTRIDGE RENEWED!</b>\n"
            f"━━━━━━━━━━━━━━━━━━\n"
            f"✨ <b>New Names Loaded:</b> <code>{new_cnt}</code>\n"
            f"↩️ <b>Old List Saved to Previous:</b> <code>{prev_cnt}</code>\n"
            f"<i>Agle name rotation par yeh naye names apply ho jayenge!</i></blockquote>",
            reply_markup=make_nav_kb("admin_name_renew_menu", "🔙 Renew Menu"),
            parse_mode="HTML",
        )
    except Exception as e:
        await message.reply(f"<blockquote>❌ File read error: <code>{esc_html(str(e))}</code></blockquote>", parse_mode="HTML")


@dp.message(AdminFlow.waiting_for_cartridge_file)
async def admin_cartridge_file_invalid(message: types.Message):
    await message.reply("<blockquote>⚠️ Kripya <code>.txt</code> file ko Document ke roop mein upload karein!</blockquote>", parse_mode="HTML")


@dp.callback_query(F.data == "admin_name_rollback_menu")
async def admin_name_rollback_menu_cb(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "vc_manage"):
        return await safe_answer(callback, "❌ Unauthorized!", show_alert=True)
    await safe_answer(callback)
    await state.clear()
    prevs = get_name_bank_prev_counts()
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"↩️ Boys Previous ({prevs['boy']})", callback_data="rollbackcat_boy", style="danger")],
            [InlineKeyboardButton(text=f"↩️ Girls Previous ({prevs['girl']})", callback_data="rollbackcat_girl", style="danger")],
            [InlineKeyboardButton(text=f"↩️ Neutral Previous ({prevs['neutral']})", callback_data="rollbackcat_neutral", style="danger")],
            *get_nav_rows("admin_name_renew_menu", "🔙 Back to Renew"),
        ]
    )
    await safe_edit(
        callback.message,
        f"<blockquote>↩️ <b>RESET TO PREVIOUS CARTRIDGE</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"Agar koi galat file upload ho gayi ho toh jis category ko pichhli list pe wapas laana hai us par tap karein:</blockquote>",
        reply_markup=kb,
    )


@dp.callback_query(F.data.startswith("rollbackcat_"))
async def admin_execute_rollback_cb(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "vc_manage"):
        return await safe_answer(callback, "❌ Unauthorized!", show_alert=True)
    gender = callback.data.replace("rollbackcat_", "")
    ok, restored_cnt = rollback_name_cartridge_to_previous(gender)
    if not ok:
        return await safe_answer(callback, f"⚠️ {gender.title()} ka koi previous backup available nahi hai!", show_alert=True)
    await send_bot_log(
        "NAME_CARTRIDGE_ROLLBACK",
        pe("CHECK"),
        user=callback.from_user,
        fields=[("Category", f"<code>{gender.upper()}</code>"), ("Restored Names", f"<code>{restored_cnt}</code>")],
    )
    await safe_answer(callback, f"✅ {gender.title()} previous list ({restored_cnt} names) restored!", show_alert=True)
    await admin_name_renew_menu_cb(callback, state)


@dp.callback_query(F.data == "admin_name_export_menu")
async def admin_name_export_menu_cb(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "vc_manage"):
        return await safe_answer(callback, "❌ Unauthorized!", show_alert=True)
    await safe_answer(callback)
    await state.clear()
    cnts = get_name_bank_counts()
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"📥 Export Boys ({cnts['boy']})", callback_data="exportcat_boy", style="success")],
            [InlineKeyboardButton(text=f"📥 Export Girls ({cnts['girl']})", callback_data="exportcat_girl", style="success")],
            [InlineKeyboardButton(text=f"📥 Export Neutral ({cnts['neutral']})", callback_data="exportcat_neutral", style="success")],
            *get_nav_rows("admin_name_rot_menu", "🔙 Back to Name Rotation"),
        ]
    )
    await safe_edit(
        callback.message,
        f"<blockquote>📥 <b>EXPORT CURRENT CARTRIDGE (.txt)</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"Select karein kis category ke current database names <code>.txt</code> mein download karne hain:</blockquote>",
        reply_markup=kb,
    )


@dp.callback_query(F.data.startswith("exportcat_"))
async def admin_export_cartridge_cb(callback: types.CallbackQuery):
    if not has_power(callback.from_user.id, "vc_manage"):
        return await safe_answer(callback, "❌ Unauthorized!", show_alert=True)
    gender = callback.data.replace("exportcat_", "")
    names = get_name_bank_list(gender)
    await safe_answer(callback, f"📥 Exporting {len(names)} {gender} names...")
    raw_txt = "\n".join(names).encode("utf-8")
    fname = f"{gender}_names_cartridge_{now_ist().strftime('%Y%m%d')}.txt"
    await callback.message.answer_document(
        BufferedInputFile(raw_txt, filename=fname),
        caption=f"<blockquote>📥 <b>{gender.upper()} NAME CARTRIDGE</b>\nTotal Names: <code>{len(names)}</code> (1 line = 1 name)</blockquote>",
        parse_mode="HTML",
    )


@dp.callback_query(F.data == "admin_name_rot_timer")
async def admin_ask_name_rot_hours(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "vc_manage"):
        return await safe_answer(callback, "❌ Unauthorized!", show_alert=True)
    await safe_answer(callback)
    await state.set_state(AdminFlow.waiting_for_name_rot_hours)
    await safe_edit(
        callback.message,
        f"<blockquote>⏱️ <b>SET AUTO NAME-ROTATE TIMER (HOURS)</b>\n\n"
        f"Current: <code>{get_setting('name_rot_hours', int)} Hours</code>\n"
        f"Naya interval (hours mein) bhejein (e.g. <code>5</code> ya <code>0</code> = OFF):</blockquote>",
        reply_markup=make_nav_kb("admin_name_rot_menu", "🔙 Back"),
    )


@dp.message(AdminFlow.waiting_for_name_rot_hours)
async def admin_save_name_rot_hours(message: types.Message, state: FSMContext):
    try:
        val = max(0, int((message.text or "").strip()))
        set_setting("name_rot_hours", val)
        await state.clear()
        await send_bot_log("NAME_ROT_TIMER_UPDATED", pe("TIMER"), user=message.from_user, fields=[("Interval", f"<code>{val} Hours</code>")])
        await message.reply(
            f"<blockquote>✅ Auto Name Rotation set to <code>{'OFF' if val == 0 else f'Every {val} Hours'}</code>!</blockquote>",
            reply_markup=make_nav_kb("admin_name_rot_menu", "🔙 Name Rotation"),
            parse_mode="HTML",
        )
    except Exception:
        await message.reply("<blockquote>❌ Valid number (hours) bhejein!</blockquote>", parse_mode="HTML")


@dp.callback_query(F.data == "admin_name_rot_now_ask")
async def admin_name_rot_now_ask_cb(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "vc_manage"):
        return await safe_answer(callback, "❌ Unauthorized!", show_alert=True)
    if vc_engine._name_rot_lock.locked():
        return await safe_answer(callback, "⚠️ Name rotation pehle se chal raha hai! Complete hone dein.", show_alert=True)
    await safe_answer(callback)
    await state.set_state(AdminFlow.waiting_for_name_rot_code)
    await state.update_data(rot_code="")
    await safe_edit(
        callback.message,
        f"<blockquote>🔐 <b>SECRET CODE REQUIRED</b>\n\n"
        f"Sabhi <code>{vc_engine.available_count()}</code> VC IDs ke names rotate karne ke liye keypad se <b>Secret Code</b> enter karein:\n"
        f"⌨️ <b>Code:</b> <code>_</code></blockquote>",
        reply_markup=get_numpad("rotc", "admin_name_rot_menu", "🔙 Cancel"),
    )


@dp.callback_query(AdminFlow.waiting_for_name_rot_code, F.data.startswith("rotc_"))
async def admin_name_rot_code_numpad(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "vc_manage"):
        return await safe_answer(callback, "❌ Unauthorized!", show_alert=True)
    act = callback.data.split("_")[1]
    val = (await state.get_data()).get("rot_code", "")
    if act == "clear":
        val = ""
    elif act == "submit":
        if val != SECRET_ADMIN_CODE:
            return await safe_answer(callback, "❌ Galat Secret Code!", show_alert=True)
        await state.clear()
        if vc_engine._name_rot_lock.locked():
            return await safe_answer(callback, "⚠️ Name rotation already running!", show_alert=True)
        await safe_answer(callback, "✅ Secret Code Verified! Name rotation started...", show_alert=True)
        track_task(vc_engine.rotate_all_worker_names(triggered_by_uid=callback.from_user.id))
        return await safe_edit(
            callback.message,
            f"<blockquote>🎭 <b>NAME ROTATION STARTED IN BACKGROUND!</b>\n\n"
            f"Bot safe staggered mode (3–5s gap) mein sabhi <code>{vc_engine.available_count()}</code> IDs ke names update kar raha hai.\n"
            f"Complete hote hi aapko final report mil jayegi!</blockquote>",
            reply_markup=make_nav_kb("admin_name_rot_menu", "🔙 Name Rotation"),
        )
    elif len(val) < 4:
        val += act

    await state.update_data(rot_code=val)
    await safe_answer(callback)
    masked = "•" * len(val) if val else "_"
    await safe_edit(
        callback.message,
        f"<blockquote>🔐 <b>SECRET CODE REQUIRED</b>\n\n"
        f"Sabhi <code>{vc_engine.available_count()}</code> VC IDs ke names rotate karne ke liye keypad se <b>Secret Code</b> enter karein:\n"
        f"⌨️ <b>Code:</b> <code>{masked}</code></blockquote>",
        reply_markup=get_numpad("rotc", "admin_name_rot_menu", "🔙 Cancel"),
    )


@dp.callback_query(F.data == "admin_sync_pool")
async def admin_sync_pool_cb(callback: types.CallbackQuery):
    if not has_power(callback.from_user.id, "vc_manage"):
        return await safe_answer(callback, "❌ No VC Manage Power!", show_alert=True)
    await safe_answer(callback, "🔄 Syncing & repairing offline VC IDs...")
    already, booted, failed = await vc_engine.sync_and_repair_pool()
    await send_bot_log(
        "POOL_SYNC_REPAIR",
        pe("CHECK"),
        user=callback.from_user,
        fields=[("Already Online", f"<code>{already}</code>"), ("Newly Booted", f"<code>{booted}</code>"), ("Failed", f"<code>{failed}</code>")],
    )
    await callback.message.answer(
        f"<blockquote>🔄 <b>POOL SYNC &amp; REPAIR COMPLETE</b>\n\n"
        f"🟢 <b>Already Online:</b> <code>{already}</code>\n"
        f"✨ <b>Newly Reconnected:</b> <code>{booted}</code>\n"
        f"🔴 <b>Failed:</b> <code>{failed}</code>\n"
        f"📱 <b>Total Online Now:</b> <code>{vc_engine.available_count()}</code></blockquote>",
        reply_markup=make_nav_kb("admcat_vc", "🔙 Back to VC & Pool"),
        parse_mode="HTML",
    )


# --- CATEGORY 2: USERS & F-SUB ---
@dp.callback_query(F.data == "admcat_users")
async def admcat_users_cb(callback: types.CallbackQuery, state: FSMContext):
    uid = callback.from_user.id
    if not any(has_power(uid, p) for p in ("user_lookup", "fsub")):
        return await safe_answer(callback, "❌ Unauthorized!", show_alert=True)
    await safe_answer(callback)
    await state.clear()

    cursor.execute("SELECT COUNT(*) as c FROM users")
    u_tot = cursor.fetchone()["c"]
    cursor.execute("SELECT COUNT(*) as c FROM users WHERE banned = 1")
    b_tot = cursor.fetchone()["c"]

    kb_rows = []
    if has_power(uid, "user_lookup"):
        kb_rows.append([
            InlineKeyboardButton(text="🔍 User Lookup", callback_data="admin_user_lookup", style="success"),
            InlineKeyboardButton(text="🚫 Ban / Unban User", callback_data="admin_ban_user_menu", style="danger"),
        ])
        kb_rows.append([InlineKeyboardButton(text="📋 Export All Users (.txt)", callback_data="admin_all_users_txt", style="primary")])

    if has_power(uid, "fsub"):
        kb_rows.append([
            InlineKeyboardButton(text="➕ Add F-Sub Channel", callback_data="admin_fsub_ch_menu", style="success"),
            InlineKeyboardButton(text="➕ Add F-Sub Group", callback_data="admin_fsub_grp_menu", style="success"),
        ])
        kb_rows.append([InlineKeyboardButton(text=f"🗂️ Manage F-Sub ({len(get_fsub_targets())})", callback_data="admin_manage_fsub", style="primary")])

    kb_rows.extend(get_nav_rows("admin_panel", "🔙 Back to Admin Panel"))
    await safe_edit(
        callback.message,
        f"<blockquote>{pe('USER')} <b>USERS &amp; F-SUB MANAGER</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"👥 <b>Total Users:</b> <code>{u_tot}</code> | 🚫 <b>Banned:</b> <code>{b_tot}</code>\n"
        f"📢 <b>Active F-Sub Targets:</b> <code>{len(get_fsub_targets())}</code></blockquote>",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows),
    )


@dp.callback_query(F.data == "admin_ban_user_menu")
async def admin_ask_ban_user(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "user_lookup"):
        return await safe_answer(callback, "❌ Unauthorized!", show_alert=True)
    await safe_answer(callback)
    await state.set_state(AdminFlow.waiting_for_ban_user)
    await safe_edit(
        callback.message,
        f"<blockquote>{pe('BAN')} <b>BAN / UNBAN USER</b>\n\n"
        f"User ki <b>Chat ID</b> ya <b><code>@username</code></b> bhejein (agar banned hai toh unban hoga, warna ban ho jayega):</blockquote>",
        reply_markup=make_nav_kb("admcat_users", "🔙 Back"),
    )


@dp.message(AdminFlow.waiting_for_ban_user)
async def admin_toggle_ban_user_exec(message: types.Message, state: FSMContext):
    u = await resolve_target_user(message.text or "")
    if not u:
        return await message.reply("<blockquote>❌ User nahi mila!</blockquote>", parse_mode="HTML")
    if is_admin(u["user_id"]):
        return await message.reply("<blockquote>⚠️ Admin ya Super Owner ko ban nahi kiya ja sakta!</blockquote>", parse_mode="HTML")

    new_ban = 0 if u["banned"] == 1 else 1
    cursor.execute("UPDATE users SET banned = ? WHERE user_id = ?", (new_ban, u["user_id"]))
    db_conn.commit()
    await state.clear()

    if new_ban == 1:
        # Stop any active VC jobs of banned user immediately
        for jid, j in list(vc_engine.active_jobs.items()):
            if j["user_id"] == u["user_id"]:
                await vc_engine.stop_vc_job(jid, notify_user=False, auto_expired=False)

    await send_bot_log(
        "USER_BANNED" if new_ban == 1 else "USER_UNBANNED",
        pe("BAN") if new_ban == 1 else pe("CHECK"),
        user=u,
        fields=[("By Admin", f"<code>{message.from_user.id}</code>")],
    )
    status_txt = "🚫 BANNED (Active VCs stopped)" if new_ban == 1 else "✅ UNBANNED"
    await message.reply(
        f"<blockquote>User {format_user_display(u['user_id'])} is now <b>{status_txt}</b>!</blockquote>",
        reply_markup=make_nav_kb("admcat_users", "🔙 Users & F-Sub"),
        parse_mode="HTML",
    )


# --- CATEGORY 3: ECONOMY & PROMOS (INCLUDES ADD/CUT CREDITS, REVENUE STATS, PENDING UPI) ---
@dp.callback_query(F.data == "admcat_economy")
async def admcat_economy_cb(callback: types.CallbackQuery, state: FSMContext):
    uid = callback.from_user.id
    if not any(has_power(uid, p) for p in ("credits", "rates", "welcome_gift", "promos", "referral", "fine_setup")):
        return await safe_answer(callback, "❌ Unauthorized!", show_alert=True)
    await safe_answer(callback)
    await state.clear()

    ref_st = "🟢 ON" if get_setting("referral_enabled", int) == 1 else "🔴 OFF"
    b_st = "🟢 ON" if get_setting("bonus_enabled", int) == 1 else "🔴 OFF"
    start_fee = fmt_num(get_setting("vc_start_fee", float))
    cursor.execute("SELECT COUNT(*) as c FROM payments WHERE status = 'pending'")
    pend_cnt = cursor.fetchone()["c"]

    kb_rows = []
    if has_power(uid, "credits"):
        kb_rows.append([
            InlineKeyboardButton(text="💰 Add / Cut Credits", callback_data="admin_mod_credits", style="success"),
            InlineKeyboardButton(text=f"⏳ Pending UPI ({pend_cnt})", callback_data="admin_pending_payments", style="primary"),
        ])
        kb_rows.append([InlineKeyboardButton(text="📊 Revenue & Live Stats", callback_data="admin_revenue_stats", style="success")])

    if has_power(uid, "rates"):
        kb_rows.append([
            InlineKeyboardButton(text="💱 Credit Price", callback_data="admin_set_credit_price", style="primary"),
            InlineKeyboardButton(text="⚙️ VC Ratio", callback_data="admin_set_ratio", style="primary"),
        ])
        kb_rows.append([InlineKeyboardButton(text=f"💸 Start Fee ({start_fee} Cr)", callback_data="admin_set_start_fee", style="primary")])

    rf_row = []
    if has_power(uid, "referral"):
        rf_row.append(InlineKeyboardButton(text=f"🎁 Referral & VIP ({ref_st})", callback_data="admin_ref_menu", style="success"))
    if has_power(uid, "fine_setup"):
        rf_row.append(InlineKeyboardButton(text=f"⚖️ Fine ({fmt_num(get_setting('vc_request_fine', float))} Cr)", callback_data="admin_fine_setup", style="primary"))
    if rf_row:
        kb_rows.append(rf_row)

    wp_row = []
    if has_power(uid, "welcome_gift"):
        wp_row.append(InlineKeyboardButton(text=f"🎁 Welcome Gift ({b_st})", callback_data="admin_edit_bonus_amt", style="success"))
    if has_power(uid, "promos"):
        wp_row.append(InlineKeyboardButton(text="🎟️ Promo Codes", callback_data="admin_promo_menu", style="primary"))
    if wp_row:
        kb_rows.append(wp_row)

    kb_rows.extend(get_nav_rows("admin_panel", "🔙 Back to Admin Panel"))
    await safe_edit(
        callback.message,
        f"<blockquote>{pe('DIAMOND')} <b>ECONOMY, CREDITS &amp; PROMOS</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"💱 <b>Rate:</b> <code>₹1 = {fmt_num(get_setting('rupee_to_credit', float))} Cr</code> | 💸 <b>Start Fee:</b> <code>{start_fee} Cr</code>\n"
        f"⚖️ <b>Fine:</b> <code>{fmt_num(get_setting('vc_request_fine', float))} Cr</code> | ⏳ <b>Pending UPI:</b> <code>{pend_cnt}</code></blockquote>",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows),
    )


@dp.callback_query(F.data == "admin_revenue_stats")
async def admin_revenue_stats_cb(callback: types.CallbackQuery):
    if not has_power(callback.from_user.id, "credits"):
        return await safe_answer(callback, "❌ Unauthorized!", show_alert=True)
    await safe_answer(callback)
    today_prefix = now_ist().strftime("%d-%m-%Y")

    cursor.execute("SELECT SUM(amount) as s, COUNT(*) as c FROM payments WHERE status = 'paid'")
    tot_pay = cursor.fetchone()
    cursor.execute("SELECT SUM(amount) as s, COUNT(*) as c FROM payments WHERE status = 'paid' AND created_at LIKE ?", (f"{today_prefix}%",))
    day_pay = cursor.fetchone()
    cursor.execute("SELECT COUNT(*) as c FROM vc_history")
    tot_vc = cursor.fetchone()["c"]
    cursor.execute("SELECT COUNT(*) as c FROM vc_history WHERE scheduled_ist LIKE ?", (f"{today_prefix}%",))
    day_vc = cursor.fetchone()["c"]
    cursor.execute("SELECT SUM(total_credits_spent) as sp, SUM(credits) as bal FROM users")
    u_eco = cursor.fetchone()

    await safe_edit(
        callback.message,
        f"<blockquote>{pe('STATS')} <b>REVENUE &amp; ECONOMY REPORT</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"📅 <b>Today ({today_prefix} IST):</b>\n"
        f"  💵 Revenue: <code>₹{fmt_num(day_pay['s'] or 0)}/-</code> (<code>{day_pay['c']} Payments</code>)\n"
        f"  🚀 VC Orders Today: <code>{day_vc}</code>\n\n"
        f"🏆 <b>All-Time Totals:</b>\n"
        f"  💵 Total Revenue: <code>₹{fmt_num(tot_pay['s'] or 0)}/-</code> (<code>{tot_pay['c']} Paid</code>)\n"
        f"  🚀 Total VC Orders: <code>{tot_vc}</code>\n"
        f"  💸 Total Credits Spent: <code>{fmt_num(u_eco['sp'] or 0)} Cr</code>\n"
        f"  🪙 Live User Wallets: <code>{fmt_num(u_eco['bal'] or 0)} Cr</code></blockquote>",
        reply_markup=make_nav_kb("admcat_economy", "🔙 Back to Economy"),
    )


@dp.callback_query(F.data == "admin_pending_payments")
async def admin_pending_payments_cb(callback: types.CallbackQuery):
    if not has_power(callback.from_user.id, "credits"):
        return await safe_answer(callback, "❌ Unauthorized!", show_alert=True)
    await safe_answer(callback)
    cursor.execute("SELECT * FROM payments WHERE status = 'pending' ORDER BY rowid DESC LIMIT 10")
    rows = cursor.fetchall()
    if not rows:
        return await safe_edit(
            callback.message,
            f"<blockquote>{pe('CHECK')} Koi bhi pending UPI payment nahi hai!</blockquote>",
            reply_markup=make_nav_kb("admcat_economy", "🔙 Back to Economy"),
        )
    lines = ["<blockquote>⏳ <b>PENDING UPI PAYMENTS (MANUAL APPROVE / CANCEL)</b>\n"]
    kb_rows = []
    for r in rows:
        pt = "🎁 GiftCard" if r["pay_type"] == "giftcard" else "💳 Deposit"
        lines.append(
            f"• [{pt}] <code>{r['order_id']}</code>\n"
            f"  👤 {format_user_display(r['user_id'])}\n"
            f"  💵 <code>₹{fmt_num(r['amount'])}/-</code> | 🕒 <i>{r['created_at']}</i>"
        )
        kb_rows.append([
            InlineKeyboardButton(text=f"✅ Approve {r['order_id'][-6:]}", callback_data=f"apppay_{r['order_id']}", style="success"),
            InlineKeyboardButton(text="❌ Cancel", callback_data=f"canpay_{r['order_id']}", style="danger"),
        ])
    lines.append("</blockquote>")
    kb_rows.append([InlineKeyboardButton(text="🔄 Refresh", callback_data="admin_pending_payments", style="primary")])
    kb_rows.extend(get_nav_rows("admcat_economy", "🔙 Back to Economy"))
    await safe_edit(callback.message, "\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows))


@dp.callback_query(F.data.startswith("apppay_"))
async def admin_manual_approve_pay(callback: types.CallbackQuery):
    if not has_power(callback.from_user.id, "credits"):
        return
    oid = callback.data.replace("apppay_", "")
    ok, info = fulfill_payment_in_db(oid, f"MANUAL_BY_{callback.from_user.id}", "Manual Admin Approval")
    if ok:
        await safe_answer(callback, "✅ Payment Manually Approved & Credited!", show_alert=True)
        await notify_payment_success(oid, info)
    else:
        await safe_answer(callback, "⚠️ Already processed or not found!", show_alert=True)
    await admin_pending_payments_cb(callback)


@dp.callback_query(F.data.startswith("canpay_"))
async def admin_manual_cancel_pay(callback: types.CallbackQuery):
    if not has_power(callback.from_user.id, "credits"):
        return
    oid = callback.data.replace("canpay_", "")
    cursor.execute("UPDATE payments SET status = 'cancelled' WHERE order_id = ? AND status = 'pending'", (oid,))
    db_conn.commit()
    await safe_answer(callback, "❌ Pending order cancelled!", show_alert=True)
    await admin_pending_payments_cb(callback)


# --- CATEGORY 4: BROADCAST & UI (INCLUDES START INTRO EMOJI SETUP) ---
@dp.callback_query(F.data == "admcat_ui")
async def admcat_ui_cb(callback: types.CallbackQuery, state: FSMContext):
    uid = callback.from_user.id
    if not any(has_power(uid, p) for p in ("broadcast", "emojis")):
        return await safe_answer(callback, "❌ Unauthorized!", show_alert=True)
    await safe_answer(callback)
    await state.clear()

    intro_on = get_setting("start_intro_enabled", int) == 1
    kb_rows = []
    if has_power(uid, "broadcast"):
        kb_rows.append([InlineKeyboardButton(text="📢 Targeted / All Broadcast", callback_data="admin_broadcast_menu", style="success")])
    if has_power(uid, "emojis"):
        kb_rows.append([InlineKeyboardButton(text="🎨 Edit All Bot Emojis", callback_data="admin_edit_emojis_0", style="primary")])
        kb_rows.append([
            InlineKeyboardButton(
                text=f"✨ Start Intro Emoji ({'🟢 ON' if intro_on else '🔴 OFF'})",
                callback_data="admin_intro_emoji_menu",
                style="success" if intro_on else "danger",
            )
        ])
    kb_rows.extend(get_nav_rows("admin_panel", "🔙 Back to Admin Panel"))
    await safe_edit(
        callback.message,
        f"<blockquote>{pe('STAR')} <b>BROADCAST &amp; UI CUSTOMIZATION</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"✨ <b>First-Time /start Intro Emoji:</b> {'🟢 ON' if intro_on else '🔴 OFF'} ({get_setting('start_intro_emoji', str) or 'Sticker'})</blockquote>",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows),
    )


@dp.callback_query(F.data == "admin_intro_emoji_menu")
async def admin_intro_emoji_menu_cb(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "emojis"):
        return await safe_answer(callback, "❌ No Emojis Power!", show_alert=True)
    await safe_answer(callback)
    await state.set_state(AdminFlow.waiting_for_intro_emoji)
    on = get_setting("start_intro_enabled", int) == 1
    cur_disp = "(Sticker Set)" if get_setting("start_intro_sticker_id", str) else (get_setting("start_intro_emoji", str) or "🚀")
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"Intro Emoji: {'🟢 ON' if on else '🔴 OFF'}", callback_data="admin_toggle_intro_emoji", style="success" if on else "danger")],
            *get_nav_rows("admcat_ui", "🔙 Back to Broadcast & UI"),
        ]
    )
    await safe_edit(
        callback.message,
        f"<blockquote>✨ <b>FIRST-TIME /start INTRO EMOJI</b>\n\n"
        f"🔹 <b>Current:</b> {cur_disp}\n"
        f"⚡ <b>Effect:</b> Jab koi new user pehli baar <code>/start</code> karega, bot sirf yeh ek single emoji bhejega, 2 second baad use delete karega aur phir Main Interface kholega!\n\n"
        f"Naya <b>Single Emoji</b>, <b>Telegram Premium Custom Emoji</b> ya <b>Sticker</b> yahan bhejein:</blockquote>",
        reply_markup=kb,
    )


@dp.callback_query(F.data == "admin_toggle_intro_emoji")
async def admin_toggle_intro_emoji_cb(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "emojis"):
        return
    set_setting("start_intro_enabled", 0 if get_setting("start_intro_enabled", int) == 1 else 1)
    await admin_intro_emoji_menu_cb(callback, state)


@dp.message(AdminFlow.waiting_for_intro_emoji)
async def admin_save_intro_emoji(message: types.Message, state: FSMContext):
    if message.sticker:
        if getattr(message.sticker, "custom_emoji_id", None):
            fallback = message.sticker.emoji or "✨"
            set_setting("start_intro_emoji", f'<tg-emoji emoji-id="{message.sticker.custom_emoji_id}">{fallback}</tg-emoji>')
            set_setting("start_intro_sticker_id", "")
        else:
            set_setting("start_intro_sticker_id", message.sticker.file_id)
            set_setting("start_intro_emoji", "")
    elif message.entities:
        custom_ent = next((e for e in message.entities if e.type == "custom_emoji" and getattr(e, "custom_emoji_id", None)), None)
        if custom_ent:
            html_val = (message.html_text or "").strip()
            val = html_val if "<tg-emoji" in html_val else f'<tg-emoji emoji-id="{custom_ent.custom_emoji_id}">{(message.text or "✨").strip()}</tg-emoji>'
            set_setting("start_intro_emoji", val)
            set_setting("start_intro_sticker_id", "")
        else:
            set_setting("start_intro_emoji", (message.text or "").strip())
            set_setting("start_intro_sticker_id", "")
    elif message.text:
        set_setting("start_intro_emoji", message.text.strip())
        set_setting("start_intro_sticker_id", "")
    else:
        return await message.reply("<blockquote>❌ Ek valid emoji ya sticker bhejein!</blockquote>", parse_mode="HTML")

    set_setting("start_intro_enabled", 1)
    await state.clear()
    await message.reply(
        "<blockquote>✅ First-Time /start Intro Emoji saved &amp; enabled!</blockquote>",
        reply_markup=make_nav_kb("admcat_ui", "🔙 Broadcast & UI"),
        parse_mode="HTML",
    )


# --- CATEGORY 5: LOGS & BACKUP ---
@dp.callback_query(F.data == "admcat_logs")
async def admcat_logs_cb(callback: types.CallbackQuery, state: FSMContext):
    uid = callback.from_user.id
    if not any(has_power(uid, p) for p in ("log_channel", "backup_channel")):
        return await safe_answer(callback, "❌ Unauthorized!", show_alert=True)
    await safe_answer(callback)
    await state.clear()

    logo_st = "🟢 ON" if get_setting("brand_logo_enabled", int) == 1 else "🔴 OFF"
    kb_rows = []
    if has_power(uid, "log_channel"):
        kb_rows.append([
            InlineKeyboardButton(text="📡 Set Log Channel", callback_data="admin_set_log_channel", style="success"),
            InlineKeyboardButton(text=f"🖼️ Receipt Logo ({logo_st})", callback_data="admin_brand_logo_menu", style="primary"),
        ])
    if has_power(uid, "backup_channel"):
        kb_rows.append([
            InlineKeyboardButton(text="💾 Set Backup Channel", callback_data="admin_set_backup_channel", style="success"),
            InlineKeyboardButton(text=f"⏰ Auto-Backup ({get_setting('auto_backup_mins', int)}m)", callback_data="admin_auto_backup", style="primary"),
        ])
        kb_rows.append([
            InlineKeyboardButton(text="📦 Get Full Memory", callback_data="admin_get_memory", style="success"),
            InlineKeyboardButton(text="♻️ Revive Memory", callback_data="admin_revive_memory", style="danger"),
        ])
    kb_rows.extend(get_nav_rows("admin_panel", "🔙 Back to Admin Panel"))
    await safe_edit(
        callback.message,
        f"<blockquote>{pe('BACKUP')} <b>LOGS, LOGO &amp; BACKUP MANAGER</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"📡 <b>Main Log Channel:</b> <code>{esc_html(get_setting('log_channel_title', str))}</code>\n"
        f"💾 <b>Backup Channel:</b> <code>{esc_html(get_setting('backup_channel_title', str))}</code>\n"
        f"⏰ <b>Auto-Backup:</b> <code>{get_setting('auto_backup_mins', int)} Mins</code></blockquote>",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows),
    )


# --- CATEGORY 6: OWNER & SECURITY (SUPER OWNER ONLY) ---
@dp.callback_query(F.data == "admcat_owner")
async def admcat_owner_cb(callback: types.CallbackQuery, state: FSMContext):
    if not is_super_owner(callback.from_user.id):
        return await safe_answer(callback, "❌ Sirf Super Owner!", show_alert=True)
    await safe_answer(callback)
    await state.clear()
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="👮 Admins & 17 Split Powers", callback_data="admin_manage_admins", style="primary")],
            [InlineKeyboardButton(text="👑 Transfer Super Ownership", callback_data="admin_transfer_owner", style="danger")],
            [InlineKeyboardButton(text="🗑️ Delete All Bot Data", callback_data="admin_delete_all_data", style="danger")],
            *get_nav_rows("admin_panel", "🔙 Back to Admin Panel"),
        ]
    )
    await safe_edit(
        callback.message,
        f"<blockquote>{pe('CROWN')} <b>SUPER OWNER &amp; SECURITY CONTROLS</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"🆔 <b>Super Owner ID:</b> <code>{get_super_owner_id()}</code> (@{get_owner_username()})</blockquote>",
        reply_markup=kb,
    )


# --- 17.0 STOP SERVICES (DEFAULT OR CUSTOM REASON + RECALL ALL VCs) / RESTART BOT ---
async def _execute_stop_services(actor: types.User, custom_reason: str = ""):
    recalled_jobs = await vc_engine.stop_all_active_vcs()
    set_setting("service_stopped", 1)

    reason_block = (
        f"📝 <b>Notice:</b> {esc_html(custom_reason)}\n"
        if custom_reason
        else "Bot ki saari VC services abhi temporary roki gayi hain (Maintenance / Upgrade).\n"
    )
    stop_notice = (
        f"<blockquote>{pe('STOP_SVC')} <b>BOT SERVICES TEMPORARILY STOPPED</b> {pe('ALERT')}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{reason_block}\n"
        f"{pe('SHIELD')} Sabhi active VC IDs ko safely recall kar liya gaya hai.\n"
        f"{pe('BELL')} Jaise hi services wapas live hongi aapko alert mil jayega!\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"{pe('CROWN')} <b>Team:</b> @{get_owner_username()}</blockquote>"
    )
    cursor.execute("SELECT user_id FROM users")
    all_users = cursor.fetchall()
    sent = 0
    for r in all_users:
        if r["user_id"] == actor.id:
            continue
        try:
            await bot.send_message(r["user_id"], stop_notice, parse_mode="HTML")
            sent += 1
            await asyncio.sleep(0.04)
        except Exception:
            pass

    await send_bot_log(
        "BOT_SERVICES_STOPPED",
        pe("STOP_SVC"),
        user=actor,
        fields=[
            ("Active VCs Recalled", f"<code>{recalled_jobs}</code>"),
            ("Users Notified", f"<code>{sent}/{len(all_users)}</code>"),
            ("Reason", f"<code>{esc_html(custom_reason or 'Default Maintenance')}</code>"),
        ],
    )
    return recalled_jobs, sent


@dp.callback_query(F.data == "admin_stop_service_menu")
async def admin_stop_service_menu_cb(callback: types.CallbackQuery, state: FSMContext):
    uid = callback.from_user.id
    if not (is_super_owner(uid) or has_power(uid, "service_control")):
        return await safe_answer(callback, "❌ No Service Control Power!", show_alert=True)
    await safe_answer(callback)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="⚡ Stop Now (Default Notice)", callback_data="admin_stop_default", style="danger")],
            [InlineKeyboardButton(text="📝 Enter Custom Reason & Stop", callback_data="admin_stop_custom", style="primary")],
            *get_nav_rows("admin_panel", "🔙 Cancel"),
        ]
    )
    await safe_edit(
        callback.message,
        f"<blockquote>{pe('STOP_SVC')} <b>STOP BOT SERVICES</b>\n\n"
        f"Stop karte hi saare active VCs se IDs recall hongi, bot lock hoga aur sabhi users ko broadcast notice jayega.\n"
        f"Choose an option:</blockquote>",
        reply_markup=kb,
    )


@dp.callback_query(F.data == "admin_stop_default")
async def admin_stop_default_cb(callback: types.CallbackQuery, state: FSMContext):
    uid = callback.from_user.id
    if not (is_super_owner(uid) or has_power(uid, "service_control")):
        return
    await safe_answer(callback, "🛑 Recalling VCs & stopping services...")
    await _execute_stop_services(callback.from_user, custom_reason="")
    await admin_panel_cb(callback, state)


@dp.callback_query(F.data == "admin_stop_custom")
async def admin_stop_custom_ask(callback: types.CallbackQuery, state: FSMContext):
    uid = callback.from_user.id
    if not (is_super_owner(uid) or has_power(uid, "service_control")):
        return
    await safe_answer(callback)
    await state.set_state(AdminFlow.waiting_for_stop_reason)
    await safe_edit(
        callback.message,
        f"<blockquote>📝 <b>CUSTOM STOP-SERVICE REASON</b>\n\nApna message bhejein (e.g. <code>Server upgrade — 20 mins mein wapas live honge!</code>):</blockquote>",
        reply_markup=make_nav_kb("admin_panel", "❌ Cancel"),
    )


@dp.message(AdminFlow.waiting_for_stop_reason)
async def admin_stop_custom_exec(message: types.Message, state: FSMContext):
    reason = (message.text or "").strip()
    await state.clear()
    wait_m = await message.reply("<blockquote>🛑 Recalling all active VCs &amp; broadcasting notice...</blockquote>", parse_mode="HTML")
    recalled, sent = await _execute_stop_services(message.from_user, custom_reason=reason)
    await safe_edit(
        wait_m,
        f"<blockquote>🛑 <b>BOT SERVICES STOPPED!</b>\nRecalled VCs: <code>{recalled}</code> | Notified: <code>{sent}</code> users.</blockquote>",
        reply_markup=make_nav_kb("admin_panel", "🔙 Admin Panel"),
    )


@dp.callback_query(F.data == "admin_restart_service_now")
async def admin_restart_service_now_cb(callback: types.CallbackQuery, state: FSMContext):
    uid = callback.from_user.id
    if not (is_super_owner(uid) or has_power(uid, "service_control")):
        return await safe_answer(callback, "❌ No Service Control Power!", show_alert=True)
    await safe_answer(callback, "🟢 Restarting Bot Services...")
    set_setting("service_stopped", 0)

    cursor.execute("SELECT user_id FROM users")
    all_users = cursor.fetchall()
    restart_notice = (
        f"<blockquote>{pe('RESTART_SVC')} <b>BOT SERVICES ARE BACK LIVE!</b> {pe('ROCKET')}\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"Bot ki saari services ab dobara chalu ho chuki hain!\n"
        f"{pe('FIRE')} <b>Live Pool:</b> <code>{vc_engine.available_count()} VC IDs Ready</code>\n"
        f"<i>Ab aap phir se VC join, Deposit aur Gift Cards use kar sakte hain!</i></blockquote>"
    )
    sent = 0
    for r in all_users:
        if r["user_id"] == uid:
            continue
        try:
            await bot.send_message(r["user_id"], restart_notice, parse_mode="HTML")
            sent += 1
            await asyncio.sleep(0.04)
        except Exception:
            pass

    await send_bot_log(
        "BOT_SERVICES_RESTARTED",
        pe("RESTART_SVC"),
        user=callback.from_user,
        fields=[("Users Notified", f"<code>{sent}/{len(all_users)}</code>")],
    )
    await admin_panel_cb(callback, state)


# --- 17.1 GLOBAL DEFAULT MIC & IDLE AUTO-LEAVE TIMER ---
@dp.callback_query(F.data == "admin_toggle_global_mic")
async def admin_toggle_global_mic_cb(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "active_vcs"):
        return await safe_answer(callback, "❌ No Active VCs Power!", show_alert=True)
    new_muted = not get_global_mic_muted()
    set_setting("global_mic_muted", 1 if new_muted else 0)
    await vc_engine.set_all_jobs_mic_state(new_muted, actor_id=callback.from_user.id)
    await safe_answer(
        callback,
        "🔇 Default Mic set to OFF & applied to all live VCs!" if new_muted else "🎙️ Default Mic set to ON & applied to all live VCs!",
        show_alert=True,
    )
    await admin_panel_cb(callback, state)


@dp.callback_query(F.data == "admin_idle_leave")
async def admin_ask_idle_leave(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "idle_leave"):
        return await safe_answer(callback, "❌ No Idle Auto-Leave Power!", show_alert=True)
    await safe_answer(callback)
    await state.set_state(AdminFlow.waiting_for_idle_leave)
    await safe_edit(
        callback.message,
        f"<blockquote>{pe('TIMER')} <b>IDLE GROUP/CHANNEL AUTO-LEAVE TIMER</b>\n\n"
        f"Current Idle Limit: <code>{get_setting('idle_leave_mins', int)} Minutes</code>\n\n"
        f"Agar kisi group ya channel mein itne minutes tak koi active VC call nahi aati, toh bot apni saari IDs se us chat ko automatically leave kar dega.\n"
        f"Naya time (minutes mein) bhejein (<code>0</code> = Disable Auto-Leave):</blockquote>",
        reply_markup=make_nav_kb("admin_panel", "🔙 Back"),
    )


@dp.message(AdminFlow.waiting_for_idle_leave)
async def admin_save_idle_leave(message: types.Message, state: FSMContext):
    try:
        val = max(0, int((message.text or "").strip()))
        set_setting("idle_leave_mins", val)
        await state.clear()
        await send_bot_log("IDLE_LEAVE_UPDATED", pe("TIMER"), user=message.from_user, fields=[("Idle Mins", f"<code>{val}m</code>")])
        await message.reply(
            f"<blockquote>✅ Idle Auto-Leave Timer updated to <code>{val} Minutes</code>!</blockquote>",
            reply_markup=make_nav_kb("admin_panel", "🔙 Back"),
            parse_mode="HTML",
        )
    except Exception:
        await message.reply("<blockquote>❌ Valid number (minutes) bhejein!</blockquote>", parse_mode="HTML")


# --- 17.2 ACTIVE VCs LIST (TAP ANY VC FOR FULL LIVE CONTROLS: MIC, +ID, -ID, +TIME, STOP) ---
@dp.callback_query(F.data == "admin_live_vcs")
async def admin_live_vcs_cb(callback: types.CallbackQuery):
    if not has_power(callback.from_user.id, "active_vcs"):
        return await safe_answer(callback, "❌ No Active VCs Power!", show_alert=True)
    await safe_answer(callback)
    jobs = list(vc_engine.active_jobs.values())
    if not jobs:
        return await safe_edit(
            callback.message,
            f"<blockquote>{pe('CHECK')} Filhal koi live VC order active nahi hai.</blockquote>",
            reply_markup=make_nav_kb("admin_panel", "🔙 Back"),
        )
    lines = [f"<blockquote>{pe('FIRE')} <b>ALL ACTIVE VCs — TAP ANY TO CONTROL</b>\n"]
    kb_rows = []
    for j in jobs:
        rem = max(0, int(j["end_time"] - time.time()))
        mic_badge = "🔇 Mic OFF" if j.get("mic_muted", True) else "🎙️ Mic ON"
        dyn_badge = "🔄" if j.get("dynamic_mode", False) else ""
        lines.append(
            f"• <b>{j['job_id']}</b> [{mic_badge}] {dyn_badge}\n"
            f"  👤 {format_user_display(j['user_id'])}\n"
            f"  🔗 <code>{esc_html(j['title'][:22])}</code> | 🤖 <code>{len(j['workers'])} IDs</code> | ⏳ <code>{rem // 60}m {rem % 60}s</code>"
        )
        btn_lbl = f"{'🔇' if j.get('mic_muted', True) else '🎙️'} {j['job_id']} • {j['title'][:14]} ({len(j['workers'])} IDs)"
        kb_rows.append([
            InlineKeyboardButton(text=btn_lbl, callback_data=f"managevc_a_{j['job_id']}", style="primary")
        ])
    lines.append("\n<i>Kisi bhi VC button par tap karke uska Mic, +ID, -ID, +Time, Dynamic aur Stop control karein!</i></blockquote>")
    kb_rows.append([InlineKeyboardButton(text="🔄 Refresh Active VCs", callback_data="admin_live_vcs", style="success")])
    kb_rows.extend(get_nav_rows("admin_panel", "🔙 Back to Admin Panel"))
    await safe_edit(callback.message, "\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows))


# --- 17.3 FIXED STARTING FEE, DELETE ALL DATA (7872), REFERRAL, FINE ---
@dp.callback_query(F.data == "admin_set_start_fee")
async def admin_ask_start_fee(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "rates"):
        return await safe_answer(callback, "❌ No Rates Power!", show_alert=True)
    await safe_answer(callback)
    await state.set_state(AdminFlow.waiting_for_start_fee)
    await safe_edit(
        callback.message,
        f"<blockquote>{pe('MONEY')} <b>VC FIXED STARTING FEE</b>\nCurrent: <code>{fmt_num(get_setting('vc_start_fee', float))} Cr</code>\nNaya number bhejein (<code>0</code> = OFF):</blockquote>",
        reply_markup=make_nav_kb("admin_panel", "🔙 Back"),
    )


@dp.message(AdminFlow.waiting_for_start_fee)
async def admin_save_start_fee(message: types.Message, state: FSMContext):
    try:
        val = max(0.0, float((message.text or "").strip()))
        set_setting("vc_start_fee", val)
        await state.clear()
        await send_bot_log("START_FEE_UPDATED", pe("MONEY"), user=message.from_user, fields=[("New Fee", f"<code>{fmt_num(val)} Cr</code>")])
        await message.reply(f"<blockquote>✅ VC Starting Fee updated to <code>{fmt_num(val)} Cr</code>!</blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Back"), parse_mode="HTML")
    except Exception:
        await message.reply("<blockquote>❌ Valid number bhejein!</blockquote>", parse_mode="HTML")


@dp.callback_query(F.data == "admin_delete_all_data")
async def admin_ask_wipe_code(callback: types.CallbackQuery, state: FSMContext):
    if not is_super_owner(callback.from_user.id):
        return await safe_answer(callback, "❌ Sirf Super Owner data wipe kar sakta hai!", show_alert=True)
    await safe_answer(callback)
    await state.set_state(AdminFlow.waiting_for_wipe_code)
    await state.update_data(wipe_code="")
    await safe_edit(
        callback.message,
        f"<blockquote>{pe('ALERT')} <b>DANGER ZONE: DELETE ALL BOT DATA</b>\n\n"
        f"Isse saare Users, Credits, Payments, VC IDs, F-Sub, Promos, Admins aur History clear ho jayegi.\n"
        f"<i>(Wipe se pehle Backup Channel mein safety backup jayega; aap ♻️ Revive Memory se sab recover kar sakte hain.)</i>\n\n"
        f"🔐 Confirm karne ke liye keypad se <b>Secret Code</b> enter karein:\n"
        f"⌨️ <b>Entered Code:</b> <code>_</code></blockquote>",
        reply_markup=get_numpad("wipe", "admin_panel", "🔙 Cancel"),
    )


@dp.callback_query(AdminFlow.waiting_for_wipe_code, F.data.startswith("wipe_"))
async def admin_wipe_numpad(callback: types.CallbackQuery, state: FSMContext):
    if not is_super_owner(callback.from_user.id):
        return await safe_answer(callback, "❌ Unauthorized!", show_alert=True)

    act = callback.data.split("_")[1]
    val = (await state.get_data()).get("wipe_code", "")
    if act == "clear":
        val = ""
    elif act == "submit":
        if val != SECRET_ADMIN_CODE:
            return await safe_answer(callback, "❌ Galat Secret Code!", show_alert=True)
        await safe_answer(callback, "🗑️ Wiping all bot data...")
        await send_memory_backup_to_channel("PRE_WIPE_SAFETY_BACKUP")

        owner_id = get_super_owner_id()
        owner_uname = get_owner_username()
        log_cid = get_setting("log_channel_id", int)
        log_title = get_setting("log_channel_title", str)
        bk_cid = get_setting("backup_channel_id", int)
        bk_title = get_setting("backup_channel_title", str)

        await vc_engine.shutdown_all()
        for tbl in BACKUP_TABLES:
            cursor.execute(f"DELETE FROM {tbl}")
        db_conn.commit()
        init_db()
        set_setting("super_owner_id", owner_id)
        set_setting("owner_username", owner_uname)
        if log_cid:
            set_setting("log_channel_id", log_cid)
            set_setting("log_channel_title", log_title)
        if bk_cid:
            set_setting("backup_channel_id", bk_cid)
            set_setting("backup_channel_title", bk_title)

        all_p = json.dumps([p[0] for p in ALL_ADMIN_POWERS])
        cursor.execute(
            "INSERT OR REPLACE INTO admins (user_id, powers, added_by, added_at) VALUES (?, ?, ?, ?)",
            (owner_id, all_p, owner_id, full_date_ist()),
        )
        db_conn.commit()
        await state.clear()
        return await safe_edit(
            callback.message,
            f"<blockquote>{pe('CHECK')} <b>ALL BOT DATA WIPED!</b>\n♻️ Data recover karne ke liye <b>Revive Memory</b> se `.json` backup upload karein.</blockquote>",
            reply_markup=make_nav_kb("admin_panel", "🔙 Admin Panel"),
        )
    elif len(val) < 4:
        val += act

    await state.update_data(wipe_code=val)
    await safe_answer(callback)
    await safe_edit(
        callback.message,
        f"<blockquote>{pe('ALERT')} <b>DANGER ZONE: DELETE ALL BOT DATA</b>\n\n🔐 Confirm karne ke liye <b>Secret Code</b> enter karein:\n⌨️ <b>Code:</b> <code>{'•' * len(val) if val else '_'}</code></blockquote>",
        reply_markup=get_numpad("wipe", "admin_panel", "🔙 Cancel"),
    )


@dp.callback_query(F.data == "admin_ref_menu")
async def admin_ref_menu_cb(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "referral"):
        return await safe_answer(callback, "❌ No Referral Power!", show_alert=True)
    await safe_answer(callback)
    await state.clear()
    on = get_setting("referral_enabled", int) == 1
    ref_bonus = fmt_num(get_setting("ref_bonus", float))
    vip_goal = get_setting("vip_ref_target", int)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"Referral Program: {'🟢 ON' if on else '🔴 OFF'}", callback_data="admin_toggle_ref", style="success" if on else "danger")],
            [
                InlineKeyboardButton(text=f"💰 Per Ref ({ref_bonus} Cr)", callback_data="admin_set_ref_bonus", style="primary"),
                InlineKeyboardButton(text=f"🏆 VIP Goal ({vip_goal} Refs)", callback_data="admin_set_vip_target", style="primary"),
            ],
            *get_nav_rows("admin_panel", "🔙 Back"),
        ]
    )
    await safe_edit(
        callback.message,
        f"<blockquote>{pe('BOLT')} <b>REFERRAL &amp; VIP CONTROL</b>\n• Status: <code>{'ON' if on else 'OFF'}</code>\n• Per Ref: <code>+{ref_bonus} Cr</code> | VIP: <code>{vip_goal} Refs</code></blockquote>",
        reply_markup=kb,
    )


@dp.callback_query(F.data == "admin_toggle_ref")
async def admin_toggle_ref_cb(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "referral"):
        return
    set_setting("referral_enabled", 0 if get_setting("referral_enabled", int) == 1 else 1)
    await admin_ref_menu_cb(callback, state)


@dp.callback_query(F.data == "admin_set_ref_bonus")
async def admin_ask_ref_bonus(callback: types.CallbackQuery, state: FSMContext):
    await safe_answer(callback)
    await state.set_state(AdminFlow.waiting_for_ref_bonus)
    await safe_edit(callback.message, f"<blockquote>💰 Per-referral credit amount bhejein (Current: <code>{fmt_num(get_setting('ref_bonus', float))} Cr</code>):</blockquote>", reply_markup=make_nav_kb("admin_ref_menu", "🔙 Back"))


@dp.message(AdminFlow.waiting_for_ref_bonus)
async def admin_save_ref_bonus(message: types.Message, state: FSMContext):
    try:
        val = max(0.0, float((message.text or "").strip()))
        set_setting("ref_bonus", val)
        await state.clear()
        await message.reply(f"<blockquote>✅ Per-referral bonus: <code>+{fmt_num(val)} Cr</code>!</blockquote>", reply_markup=make_nav_kb("admin_ref_menu", "🔙 Back"), parse_mode="HTML")
    except Exception:
        await message.reply("<blockquote>❌ Valid number bhejein!</blockquote>", parse_mode="HTML")


@dp.callback_query(F.data == "admin_set_vip_target")
async def admin_ask_vip_target(callback: types.CallbackQuery, state: FSMContext):
    await safe_answer(callback)
    await state.set_state(AdminFlow.waiting_for_vip_target)
    await safe_edit(callback.message, f"<blockquote>🏆 VIP unlock referral goal bhejein (Current: <code>{get_setting('vip_ref_target', int)}</code>):</blockquote>", reply_markup=make_nav_kb("admin_ref_menu", "🔙 Back"))


@dp.message(AdminFlow.waiting_for_vip_target)
async def admin_save_vip_target(message: types.Message, state: FSMContext):
    try:
        val = max(1, int((message.text or "").strip()))
        set_setting("vip_ref_target", val)
        await state.clear()
        await message.reply(f"<blockquote>✅ VIP unlock goal: <code>{val} Referrals</code>!</blockquote>", reply_markup=make_nav_kb("admin_ref_menu", "🔙 Back"), parse_mode="HTML")
    except Exception:
        await message.reply("<blockquote>❌ Valid integer bhejein!</blockquote>", parse_mode="HTML")


@dp.callback_query(F.data == "admin_fine_setup")
async def admin_fine_setup_cb(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "fine_setup"):
        return await safe_answer(callback, "❌ No Fine Setup Power!", show_alert=True)
    await safe_answer(callback)
    await state.set_state(AdminFlow.waiting_for_fine_amount)
    await safe_edit(callback.message, f"<blockquote>{pe('FINE')} <b>JOIN-REQUEST FINE</b>\nCurrent: <code>{fmt_num(get_setting('vc_request_fine', float))} Cr</code>\nNaya number bhejein (<code>0</code> = OFF):</blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Back"))


@dp.message(AdminFlow.waiting_for_fine_amount)
async def admin_save_fine(message: types.Message, state: FSMContext):
    try:
        val = max(0.0, float((message.text or "").strip()))
        set_setting("vc_request_fine", val)
        await state.clear()
        await send_bot_log("FINE_UPDATED", pe("FINE"), user=message.from_user, fields=[("New Fine", f"<code>{fmt_num(val)} Cr</code>")])
        await message.reply(f"<blockquote>✅ Fine updated to <code>{fmt_num(val)} Cr</code>!</blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Back"), parse_mode="HTML")
    except Exception:
        await message.reply("<blockquote>❌ Valid number bhejein!</blockquote>", parse_mode="HTML")


# --- 17.4 PAGINATED EDIT EMOJI (ALL 36 LOCATIONS + PREMIUM CUSTOM EMOJI FIX) ---
EMOJIS_PER_PAGE = 10


@dp.callback_query(F.data.startswith("admin_edit_emojis"))
async def admin_edit_emojis_cb(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "emojis"):
        return await safe_answer(callback, "❌ No Edit Emoji Power!", show_alert=True)
    await safe_answer(callback)
    await state.clear()

    parts = callback.data.split("_")
    page = int(parts[-1]) if parts[-1].isdigit() else 0
    all_items = list(DEFAULT_EMOJIS.items())
    total_pages = max(1, (len(all_items) + EMOJIS_PER_PAGE - 1) // EMOJIS_PER_PAGE)
    page = max(0, min(page, total_pages - 1))
    chunk = all_items[page * EMOJIS_PER_PAGE : (page + 1) * EMOJIS_PER_PAGE]

    rows = [[InlineKeyboardButton(text=f"✏️ {k} — {loc}", callback_data=f"editemoji_{k}_{page}", style="primary")] for k, (_, loc) in chunk]
    nav_p = []
    if page > 0:
        nav_p.append(InlineKeyboardButton(text="⬅️ Prev", callback_data=f"admin_edit_emojis_{page - 1}", style="primary"))
    if page < total_pages - 1:
        nav_p.append(InlineKeyboardButton(text="Next ➡️", callback_data=f"admin_edit_emojis_{page + 1}", style="primary"))
    if nav_p:
        rows.append(nav_p)
    rows.append([InlineKeyboardButton(text="♻️ Reset All Emojis", callback_data="reset_all_emojis", style="danger")])
    rows.extend(get_nav_rows("admin_panel", "🔙 Back"))

    await safe_edit(
        callback.message,
        f"<blockquote>🎨 <b>EDIT ALL BOT EMOJIS (Page {page + 1}/{total_pages})</b>\nTotal Locations: <code>{len(all_items)}</code></blockquote>",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )


@dp.callback_query(F.data == "reset_all_emojis")
async def admin_reset_all_emojis_cb(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "emojis"):
        return
    for ek, (eval_default, _) in DEFAULT_EMOJIS.items():
        set_setting(f"emoji_{ek}", eval_default)
    await safe_answer(callback, "✅ All emojis reset!", show_alert=True)
    await admin_edit_emojis_cb(callback.model_copy(update={"data": "admin_edit_emojis_0"}), state)


@dp.callback_query(F.data.startswith("editemoji_"))
async def admin_ask_new_emoji(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "emojis"):
        return
    await safe_answer(callback)
    ekey, page_s = callback.data.replace("editemoji_", "").rsplit("_", 1)
    loc_desc = DEFAULT_EMOJIS.get(ekey, ("✨", "Bot UI"))[1]
    await state.update_data(edit_emoji_key=ekey, edit_emoji_page=page_s)
    await state.set_state(AdminFlow.waiting_for_emoji_value)
    await safe_edit(
        callback.message,
        f"<blockquote>🎨 <b>CHANGE EMOJI: {ekey}</b>\n📍 {loc_desc}\n🔹 Current: {pe(ekey)}\n\nNaya Premium Custom Emoji, sticker ya normal emoji bhejein:</blockquote>",
        reply_markup=make_nav_kb(f"admin_edit_emojis_{page_s}", "🔙 Back"),
    )


@dp.message(AdminFlow.waiting_for_emoji_value)
async def admin_save_new_emoji(message: types.Message, state: FSMContext):
    data = await state.get_data()
    ekey = data.get("edit_emoji_key")
    page_s = data.get("edit_emoji_page", "0")
    if not ekey:
        return await state.clear()

    new_val = ""
    if message.sticker and getattr(message.sticker, "custom_emoji_id", None):
        fallback = message.sticker.emoji or "✨"
        new_val = f'<tg-emoji emoji-id="{message.sticker.custom_emoji_id}">{fallback}</tg-emoji>'
    elif message.entities:
        custom_ent = next((e for e in message.entities if e.type == "custom_emoji" and getattr(e, "custom_emoji_id", None)), None)
        if custom_ent:
            html_val = (message.html_text or "").strip()
            new_val = html_val if "<tg-emoji" in html_val else f'<tg-emoji emoji-id="{custom_ent.custom_emoji_id}">{(message.text or "✨").strip()}</tg-emoji>'
        else:
            new_val = (message.text or "").strip()
    elif message.text:
        new_val = message.text.strip()

    if not new_val:
        return await message.reply("<blockquote>❌ Valid emoji bhejein!</blockquote>", parse_mode="HTML")

    set_setting(f"emoji_{ekey}", new_val)
    await state.clear()
    await message.reply(
        f"<blockquote>✅ Emoji <b>{ekey}</b> updated to {new_val}!</blockquote>",
        reply_markup=make_nav_kb(f"admin_edit_emojis_{page_s}", "🔙 Emoji List"),
        parse_mode="HTML",
    )


# --- 17.5 PERSONALIZED ADMIN GUIDE (17 SPLIT POWERS FILTERED) ---
@dp.callback_query(F.data == "admin_guide")
async def admin_guide_cb(callback: types.CallbackQuery):
    uid = callback.from_user.id
    if not is_admin(uid):
        return await safe_answer(callback, "❌ Unauthorized!", show_alert=True)
    await safe_answer(callback)

    power_guides = [
        ("service_control", "🛑 <b>Stop / Restart Services:</b> Red button dabate hi saare active VC IDs recall ho jayenge, users ko premium notice broadcast hoga aur bot pause ho jayega. Green button se restart karein."),
        ("vc_login",        "📱 <b>Login VC ID:</b> Phone + OTP + 2FA se nayi VC worker ID add karein."),
        ("vc_manage",       "🗂️ <b>Manage VC IDs &amp; Ping:</b> Pool status dekhein, IDs remove karein, Ping karein aur Health Interval set karein."),
        ("active_vcs",      "🔴 <b>Active VCs &amp; Live Controls:</b> Kisi bhi live VC button par tap karke uska Mic ON/OFF, +ID, -ID, +Time, Dynamic aur Stop control karein."),
        ("idle_leave",      "⏳ <b>Idle Auto-Leave:</b> Set karein kitne minutes bina active VC ke rehne par IDs us group/channel ko leave kar dein."),
        ("fsub",            "📢 <b>Force-Subscribe:</b> Public/Private Channels &amp; Groups add/remove karein (Bot ko wahan Admin banayein)."),
        ("credits",         "💰 <b>Add/Cut Credits:</b> Chat ID ya @username se credits badhayein/ghatayein. Credit cut hote hi agar active VC ke liye balance kam pada toh VC turant stop ho jayega."),
        ("rates",           "💱 <b>Rates &amp; Start Fee:</b> Credit Price (₹1 = Cr), VC Per-Min Ratio aur Fixed Starting Fee set karein."),
        ("welcome_gift",    "🎁 <b>Welcome Gift:</b> Naye users ke liye Welcome Gift ON/OFF aur amount set karein."),
        ("promos",          "🎟️ <b>Promo / Gift Codes:</b> Codes banayein aur seedha <b>Broadcast Code</b> button se All / Specific / Exception users ko 1-tap Redeem button ke saath bhejein."),
        ("referral",        "⚡ <b>Referral &amp; VIP:</b> Referral ON/OFF, per-ref credit aur VIP unlock goal set karein."),
        ("fine_setup",      "⚖️ <b>Fine Setup:</b> Join-Request link fail hone par penalty fine credits set karein."),
        ("emojis",          "🎨 <b>Edit Emoji:</b> Bot ke saare 36 emoji locations ko Premium Custom Emoji / Sticker se replace karein."),
        ("broadcast",       "📢 <b>Targeted Broadcast:</b> All Users, Specific Users ya Exception Users select karke Premium Quote ya Simple Text mein broadcast karein."),
        ("log_channel",     "📡 <b>Log Channel &amp; Logo:</b> Main Log Channel forward karke set karein aur Payment Receipt Brand Logo upload karein."),
        ("backup_channel",  "💾 <b>Backup Channel &amp; Memory:</b> Alag Backup Channel set karein, auto-backup chalayein, aur purane/naye `.json` backup se full sessions + data revive karein."),
        ("user_lookup",     "🔍 <b>User Lookup &amp; Export:</b> Chat ID/@username se user report dekhein aur All Users (.txt) export karein."),
    ]
    sections = [txt for pkey, txt in power_guides if has_power(uid, pkey)]
    if is_super_owner(uid):
        sections.append("👑 <b>Super Owner Only:</b> Split Admin Powers assign karein, Transfer Ownership karein, ya Delete All Data (Secret Code protected) use karein.")

    body = "\n\n".join(f"{i + 1}. {s}" for i, s in enumerate(sections))
    await safe_edit(callback.message, f"<blockquote>{pe('GUIDE')} <b>YOUR PERSONALIZED ADMIN GUIDE</b>\n\n{body}</blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Back"))


# --- 17.6 TRANSFER OWNERSHIP & SPLIT ADMIN POWERS MANAGER ---
@dp.callback_query(F.data == "admin_transfer_owner")
async def admin_ask_transfer_owner(callback: types.CallbackQuery, state: FSMContext):
    if not is_super_owner(callback.from_user.id):
        return await safe_answer(callback, "❌ Sirf Super Owner!", show_alert=True)
    await safe_answer(callback)
    await state.set_state(AdminFlow.waiting_for_transfer_owner)
    await safe_edit(callback.message, f"<blockquote>{pe('CROWN')} Naye Super Owner ki <b>Chat ID</b> ya <b><code>@username</code></b> bhejein:</blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Cancel"))


@dp.message(AdminFlow.waiting_for_transfer_owner)
async def admin_confirm_transfer_owner(message: types.Message, state: FSMContext):
    if not is_super_owner(message.from_user.id):
        return
    u_row = await resolve_target_user(message.text or "")
    if not u_row:
        return await message.reply("<blockquote>❌ User nahi mila!</blockquote>", parse_mode="HTML")
    new_oid = u_row["user_id"]
    uname = u_row["username"] or u_row["first_name"] or str(new_oid)
    await state.clear()
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"✅ Confirm Transfer to {new_oid}", callback_data=f"confirm_owner_{new_oid}", style="danger")],
            *get_nav_rows("admin_panel", "🔙 Cancel"),
        ]
    )
    await message.reply(f"<blockquote>⚠️ Confirm Super Ownership transfer to <b>@{esc_html(uname)}</b> (<code>{new_oid}</code>)?</blockquote>", reply_markup=kb, parse_mode="HTML")


@dp.callback_query(F.data.startswith("confirm_owner_"))
async def admin_execute_transfer_owner(callback: types.CallbackQuery):
    if not is_super_owner(callback.from_user.id):
        return
    new_oid = int(callback.data.replace("confirm_owner_", ""))
    u_row = get_user(new_oid)
    set_setting("super_owner_id", new_oid)
    if u_row and u_row["username"]:
        set_setting("owner_username", u_row["username"])
    cursor.execute(
        "INSERT OR REPLACE INTO admins (user_id, powers, added_by, added_at) VALUES (?, ?, ?, ?)",
        (new_oid, json.dumps([p[0] for p in ALL_ADMIN_POWERS]), callback.from_user.id, full_date_ist()),
    )
    db_conn.commit()
    await send_bot_log("OWNERSHIP_TRANSFERRED", pe("CROWN"), user=callback.from_user, fields=[("New Owner", f"<code>{new_oid}</code>")], extra_id_tags=[new_oid])
    try:
        await bot.send_message(new_oid, f"<blockquote>{pe('CROWN')} Aapko is bot ka naya <b>Super Owner</b> appoint kiya gaya hai!</blockquote>", parse_mode="HTML")
    except Exception:
        pass
    await safe_answer(callback, "👑 Transferred!", show_alert=True)
    await safe_edit(callback.message, f"<blockquote>{pe('CROWN')} Ownership transferred to {format_user_display(new_oid)}!</blockquote>", reply_markup=make_nav_kb("main_menu", "🏠 Home"))


POWERS_PER_PAGE = 9


def build_admin_powers_kb(target_uid: int, selected: list[str], page: int = 0) -> InlineKeyboardMarkup:
    total_pages = max(1, (len(ALL_ADMIN_POWERS) + POWERS_PER_PAGE - 1) // POWERS_PER_PAGE)
    page = max(0, min(page, total_pages - 1))
    chunk = ALL_ADMIN_POWERS[page * POWERS_PER_PAGE : (page + 1) * POWERS_PER_PAGE]
    rows = [
        [
            InlineKeyboardButton(
                text=f"{'✅' if pkey in selected else '❌'} {plbl}",
                callback_data=f"togpow_{target_uid}_{page}_{pkey}",
                style="success" if pkey in selected else "danger",
            )
        ]
        for pkey, plbl in chunk
    ]
    nav_r = []
    if page > 0:
        nav_r.append(InlineKeyboardButton(text="⬅️ Prev", callback_data=f"editpow_{target_uid}_{page - 1}", style="primary"))
    if page < total_pages - 1:
        nav_r.append(InlineKeyboardButton(text="Next ➡️", callback_data=f"editpow_{target_uid}_{page + 1}", style="primary"))
    if nav_r:
        rows.append(nav_r)
    rows.append([
        InlineKeyboardButton(text="✅ All", callback_data=f"allpow_{target_uid}_{page}", style="success"),
        InlineKeyboardButton(text="❌ None", callback_data=f"clrpow_{target_uid}_{page}", style="danger"),
        InlineKeyboardButton(text="💾 Save", callback_data=f"savepow_{target_uid}", style="primary"),
    ])
    rows.extend(get_nav_rows("admin_manage_admins", "🔙 Back to Admins"))
    return InlineKeyboardMarkup(inline_keyboard=rows)


@dp.callback_query(F.data == "admin_manage_admins")
async def admin_manage_admins_cb(callback: types.CallbackQuery, state: FSMContext):
    if not is_super_owner(callback.from_user.id):
        return await safe_answer(callback, "❌ Sirf Super Owner!", show_alert=True)
    await safe_answer(callback)
    await state.clear()
    cursor.execute("SELECT * FROM admins")
    rows = cursor.fetchall()
    lines, kb_rows = ["<blockquote>👮 <b>BOT ADMINS &amp; 17 SPLIT POWERS</b>\n"], []
    for r in rows:
        uid = r["user_id"]
        u_disp = format_user_display(uid)
        short_nm = get_user_short_name(uid)
        if is_super_owner(uid):
            lines.append(f"• {u_disp} — 👑 <b>SUPER OWNER</b>")
        else:
            p_cnt = len(json.loads(r["powers"] or "[]"))
            lines.append(f"• {u_disp} — 👮 Admin (<code>{p_cnt}/{len(ALL_ADMIN_POWERS)} Powers</code>)")
            kb_rows.append([
                InlineKeyboardButton(text=f"⚙️ Powers ({short_nm})", callback_data=f"editpow_{uid}_0", style="primary"),
                InlineKeyboardButton(text=f"🗑️ {short_nm}", callback_data=f"deladmin_{uid}", style="danger"),
            ])
    lines.append("</blockquote>")
    kb_rows.append([InlineKeyboardButton(text="➕ Add New Admin (ID / @user)", callback_data="admin_add_new_admin", style="success")])
    kb_rows.extend(get_nav_rows("admin_panel", "🔙 Back"))
    await safe_edit(callback.message, "\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows))


@dp.callback_query(F.data == "admin_add_new_admin")
async def admin_ask_new_admin(callback: types.CallbackQuery, state: FSMContext):
    if not is_super_owner(callback.from_user.id):
        return
    await safe_answer(callback)
    await state.set_state(AdminFlow.waiting_for_new_admin)
    await safe_edit(callback.message, "<blockquote>👮 Naye Admin ki <b>Chat ID</b> ya <b><code>@username</code></b> bhejein:</blockquote>", reply_markup=make_nav_kb("admin_manage_admins", "🔙 Back"))


@dp.message(AdminFlow.waiting_for_new_admin)
async def admin_save_new_admin(message: types.Message, state: FSMContext):
    if not is_super_owner(message.from_user.id):
        return
    u_row = await resolve_target_user(message.text or "")
    if not u_row:
        return await message.reply("<blockquote>❌ User nahi mila!</blockquote>", parse_mode="HTML")
    uid = u_row["user_id"]
    cursor.execute("INSERT OR REPLACE INTO admins (user_id, powers, added_by, added_at) VALUES (?, '[]', ?, ?)", (uid, message.from_user.id, full_date_ist()))
    db_conn.commit()
    await state.clear()
    await send_bot_log("ADMIN_ADDED", pe("SHIELD"), user=u_row, fields=[("Added By", f"<code>{message.from_user.id}</code>")])
    await message.reply(
        f"<blockquote>⚙️ <b>SELECT EXACT SPLIT POWERS FOR {format_user_display(uid)}</b> (Page 1/2):</blockquote>",
        reply_markup=build_admin_powers_kb(uid, [], page=0),
        parse_mode="HTML",
    )


@dp.callback_query(F.data.startswith("editpow_"))
async def admin_edit_powers_cb(callback: types.CallbackQuery):
    if not is_super_owner(callback.from_user.id):
        return
    await safe_answer(callback)
    _, uid_s, page_s = callback.data.split("_")
    uid, page = int(uid_s), int(page_s)
    await safe_edit(callback.message, f"<blockquote>⚙️ <b>EDIT SPLIT POWERS: {format_user_display(uid)}</b> (Page {page + 1}/2)</blockquote>", reply_markup=build_admin_powers_kb(uid, get_admin_powers(uid), page=page))


@dp.callback_query(F.data.startswith("togpow_"))
async def admin_toggle_power_cb(callback: types.CallbackQuery):
    if not is_super_owner(callback.from_user.id):
        return
    await safe_answer(callback)
    _, uid_s, page_s, pkey = callback.data.split("_", 3)
    uid, page = int(uid_s), int(page_s)
    cur_p = get_admin_powers(uid)
    if pkey in cur_p:
        cur_p.remove(pkey)
    else:
        cur_p.append(pkey)
    cursor.execute("UPDATE admins SET powers = ? WHERE user_id = ?", (json.dumps(cur_p), uid))
    db_conn.commit()
    await safe_edit(callback.message, f"<blockquote>⚙️ <b>EDIT SPLIT POWERS: {format_user_display(uid)}</b> (Page {page + 1}/2)</blockquote>", reply_markup=build_admin_powers_kb(uid, cur_p, page=page))


@dp.callback_query(F.data.startswith("allpow_"))
async def admin_select_all_powers_cb(callback: types.CallbackQuery):
    if not is_super_owner(callback.from_user.id):
        return
    await safe_answer(callback, "✅ All powers ON!")
    _, uid_s, page_s = callback.data.split("_")
    uid, page = int(uid_s), int(page_s)
    all_p = [p[0] for p in ALL_ADMIN_POWERS]
    cursor.execute("UPDATE admins SET powers = ? WHERE user_id = ?", (json.dumps(all_p), uid))
    db_conn.commit()
    await safe_edit(callback.message, f"<blockquote>⚙️ <b>EDIT SPLIT POWERS: {format_user_display(uid)}</b> (Page {page + 1}/2)</blockquote>", reply_markup=build_admin_powers_kb(uid, all_p, page=page))


@dp.callback_query(F.data.startswith("clrpow_"))
async def admin_clear_all_powers_cb(callback: types.CallbackQuery):
    if not is_super_owner(callback.from_user.id):
        return
    await safe_answer(callback, "❌ All powers cleared!")
    _, uid_s, page_s = callback.data.split("_")
    uid, page = int(uid_s), int(page_s)
    cursor.execute("UPDATE admins SET powers = '[]' WHERE user_id = ?", (uid,))
    db_conn.commit()
    await safe_edit(callback.message, f"<blockquote>⚙️ <b>EDIT SPLIT POWERS: {format_user_display(uid)}</b> (Page {page + 1}/2)</blockquote>", reply_markup=build_admin_powers_kb(uid, [], page=page))


@dp.callback_query(F.data.startswith("savepow_"))
async def admin_save_power_cb(callback: types.CallbackQuery, state: FSMContext):
    await safe_answer(callback, "✅ Split Powers Saved!", show_alert=True)
    await admin_manage_admins_cb(callback, state)


@dp.callback_query(F.data.startswith("deladmin_"))
async def admin_delete_admin(callback: types.CallbackQuery, state: FSMContext):
    if not is_super_owner(callback.from_user.id):
        return
    uid = int(callback.data.replace("deladmin_", ""))
    if not is_super_owner(uid):
        cursor.execute("DELETE FROM admins WHERE user_id = ?", (uid,))
        db_conn.commit()
    await safe_answer(callback, "🗑️ Admin Removed!", show_alert=True)
    await admin_manage_admins_cb(callback, state)


# --- 17.7 PROMO CODE MANAGER + 1-TAP BROADCAST WITH DEEP-LINK REDEEM BUTTON ---
@dp.callback_query(F.data == "admin_promo_menu")
async def admin_promo_menu_cb(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "promos"):
        return await safe_answer(callback, "❌ No Promos Power!", show_alert=True)
    await safe_answer(callback)
    await state.clear()
    cursor.execute("SELECT * FROM promo_codes ORDER BY rowid DESC LIMIT 15")
    rows = cursor.fetchall()
    lines, kb_rows = [f"<blockquote>{pe('PROMO')} <b>PROMO &amp; GIFT CODES MANAGER</b>\n"], []
    if not rows:
        lines.append("<i>No active promo codes.</i>")
    for r in rows:
        lines.append(f"• <code>{r['code']}</code> — <b>{fmt_num(r['amount'])} Cr</b> ({r['current_uses']}/{r['max_uses']} used)")
        kb_rows.append([
            InlineKeyboardButton(text=f"📣 Broadcast {r['code']}", callback_data=f"bcpromo_{r['code']}", style="success"),
            InlineKeyboardButton(text="🗑️ Del", callback_data=f"delpromo_{r['code']}", style="danger"),
        ])
    lines.append("</blockquote>")
    kb_rows.append([InlineKeyboardButton(text="➕ Create New Promo Code", callback_data="admin_create_code", style="success")])
    kb_rows.extend(get_nav_rows("admin_panel", "🔙 Back"))
    await safe_edit(callback.message, "\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows))


@dp.callback_query(F.data.startswith("delpromo_"))
async def admin_delete_promo_cb(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "promos"):
        return
    code = callback.data.replace("delpromo_", "")
    cursor.execute("DELETE FROM promo_codes WHERE code = ?", (code,))
    cursor.execute("DELETE FROM promo_claims WHERE code = ?", (code,))
    db_conn.commit()
    await safe_answer(callback, f"🗑️ Deleted {code}!", show_alert=True)
    await admin_promo_menu_cb(callback, state)


@dp.callback_query(F.data == "admin_create_code")
async def admin_ask_code(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "promos"):
        return
    await safe_answer(callback)
    await state.set_state(AdminFlow.waiting_for_code_creation)
    await safe_edit(
        callback.message,
        f"<blockquote>{pe('PROMO')} <b>CREATE PROMO / GIFT CODE</b>\n\nFormat: <code>CODE CREDITS MAX_USES</code>\nExample: <code>HEARTFAILER 10 4000</code></blockquote>",
        reply_markup=make_nav_kb("admin_promo_menu", "🔙 Back"),
    )


@dp.message(AdminFlow.waiting_for_code_creation)
async def admin_save_code(message: types.Message, state: FSMContext):
    try:
        p = (message.text or "").split()
        code = p[0].upper()
        amt = float(p[1])
        max_u = int(p[2]) if len(p) > 2 else 1
        cursor.execute(
            "REPLACE INTO promo_codes (code, amount, max_uses, current_uses, created_by, created_at) VALUES (?, ?, ?, 0, ?, ?)",
            (code, amt, max_u, message.from_user.id, full_date_ist()),
        )
        db_conn.commit()
        await state.clear()
        await send_bot_log("PROMO_CREATED", pe("PROMO"), user=message.from_user, fields=[("Code", f"<code>{code}</code>"), ("Credits", f"<code>{fmt_num(amt)} Cr</code>"), ("Limit", f"<code>{max_u}</code>")])

        preview_txt, _ = await build_promo_broadcast_card(code, amt, max_u)
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=f"📣 Broadcast Code ({code})", callback_data=f"bcpromo_{code}", style="success")],
                *get_nav_rows("admin_promo_menu", "🔙 Promo Manager"),
            ]
        )
        await message.reply(preview_txt, reply_markup=kb, parse_mode="HTML")
    except Exception:
        await message.reply("<blockquote>❌ Invalid format! Use <code>CODE CREDITS MAX_USES</code>.</blockquote>", parse_mode="HTML")


@dp.callback_query(F.data.startswith("bcpromo_"))
async def admin_promo_bc_target_menu(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "promos"):
        return await safe_answer(callback, "❌ No Promos Power!", show_alert=True)
    await safe_answer(callback)
    code = callback.data.replace("bcpromo_", "")
    await state.update_data(promo_bc_code=code)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🌐 Broadcast to ALL Users", callback_data=f"pbcrun_all_{code}", style="success")],
            [InlineKeyboardButton(text="🎯 Specific Users Only", callback_data=f"pbcask_only_{code}", style="primary")],
            [InlineKeyboardButton(text="🚫 All EXCEPT Specific Users", callback_data=f"pbcask_except_{code}", style="danger")],
            *get_nav_rows("admin_promo_menu", "🔙 Back"),
        ]
    )
    await safe_edit(
        callback.message,
        f"<blockquote>📣 <b>BROADCAST PROMO CODE: <code>{code}</code></b>\n\nTarget audience select karein (code ke niche 1-tap <b>☑️ REDEEM CODE</b> deep-link button automatically lagega):</blockquote>",
        reply_markup=kb,
    )


async def _dispatch_promo_broadcast(msg_obj: types.Message, code: str, mode: str, filter_ids: list[int], admin_user: types.User):
    cursor.execute("SELECT * FROM promo_codes WHERE code = ?", (code,))
    p = cursor.fetchone()
    if not p:
        return await safe_edit(msg_obj, "<blockquote>❌ Promo code not found!</blockquote>", reply_markup=make_nav_kb("admin_promo_menu", "🔙 Back"))

    card_txt, card_kb = await build_promo_broadcast_card(code, p["amount"], p["max_uses"])
    if mode == "only":
        target_ids = filter_ids
    else:
        cursor.execute("SELECT user_id FROM users")
        all_ids = [r["user_id"] for r in cursor.fetchall()]
        target_ids = [u for u in all_ids if u not in filter_ids] if mode == "except" else all_ids

    await safe_edit(msg_obj, f"<blockquote>📣 Broadcasting promo <code>{code}</code> to <code>{len(target_ids)}</code> users...</blockquote>")
    sent, failed = 0, 0
    for uid in target_ids:
        try:
            await bot.send_message(uid, card_txt, reply_markup=card_kb, parse_mode="HTML")
            sent += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.05)

    await send_bot_log("PROMO_BROADCAST", pe("PROMO"), user=admin_user, fields=[("Code", f"<code>{code}</code>"), ("Mode", mode.upper()), ("Sent", f"<code>{sent}/{len(target_ids)}</code>")])
    await safe_edit(
        msg_obj,
        f"<blockquote>✅ <b>PROMO BROADCAST COMPLETE!</b>\n🎟️ Code: <code>{code}</code>\n🟢 Sent: <code>{sent}</code> | 🔴 Failed: <code>{failed}</code></blockquote>",
        reply_markup=make_nav_kb("admin_promo_menu", "🔙 Promo Manager"),
    )


@dp.callback_query(F.data.startswith("pbcrun_all_"))
async def admin_promo_bc_all(callback: types.CallbackQuery, state: FSMContext):
    await safe_answer(callback, "📣 Broadcasting promo...")
    await state.clear()
    code = callback.data.replace("pbcrun_all_", "")
    await _dispatch_promo_broadcast(callback.message, code, "all", [], callback.from_user)


@dp.callback_query(F.data.startswith("pbcask_"))
async def admin_promo_bc_ask_ids(callback: types.CallbackQuery, state: FSMContext):
    await safe_answer(callback)
    _, mode, code = callback.data.split("_", 2)
    await state.update_data(promo_bc_code=code, promo_bc_mode=mode)
    await state.set_state(AdminFlow.waiting_for_promo_bc_target_list)
    desc = "sirf jin users ko bhejna hai" if mode == "only" else "jin users ko SKIP (exception) karna hai"
    await safe_edit(
        callback.message,
        f"<blockquote>🎯 <b>PROMO BROADCAST ({mode.upper()})</b>\n\nSend Chat IDs ya <code>@usernames</code> (space/comma separated) {desc}:</blockquote>",
        reply_markup=make_nav_kb("admin_promo_menu", "🔙 Cancel"),
    )


@dp.message(AdminFlow.waiting_for_promo_bc_target_list)
async def admin_promo_bc_exec_filtered(message: types.Message, state: FSMContext):
    data = await state.get_data()
    code = data.get("promo_bc_code", "")
    mode = data.get("promo_bc_mode", "only")
    uids = await resolve_multi_user_ids(message.text or "")
    if not uids:
        return await message.reply("<blockquote>❌ Koi valid user ID ya @username nahi mila!</blockquote>", parse_mode="HTML")
    await state.clear()
    status_m = await message.reply("<blockquote>📣 Preparing promo broadcast...</blockquote>", parse_mode="HTML")
    await _dispatch_promo_broadcast(status_m, code, mode, uids, message.from_user)


# --- 17.8 TARGETED / EXCEPTION / ALL BROADCAST (QUOTE VS SIMPLE TEXT) ---
@dp.callback_query(F.data == "admin_broadcast_menu")
async def admin_broadcast_target_menu(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "broadcast"):
        return await safe_answer(callback, "❌ No Broadcast Power!", show_alert=True)
    await safe_answer(callback)
    await state.clear()
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🌐 All Users", callback_data="bcmode_all", style="success")],
            [InlineKeyboardButton(text="🎯 Specific Users Only (ID / @user)", callback_data="bcmode_only", style="primary")],
            [InlineKeyboardButton(text="🚫 All EXCEPT Specific Users", callback_data="bcmode_except", style="danger")],
            *get_nav_rows("admin_panel", "🔙 Back"),
        ]
    )
    await safe_edit(callback.message, "<blockquote>📢 <b>BROADCAST TARGETING</b>\n\nAudience select karein:</blockquote>", reply_markup=kb)


@dp.callback_query(F.data.startswith("bcmode_"))
async def admin_broadcast_mode_chosen(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "broadcast"):
        return
    await safe_answer(callback)
    mode = callback.data.replace("bcmode_", "")
    await state.update_data(bc_mode=mode, bc_filter_ids=[])
    if mode == "all":
        await state.set_state(AdminFlow.waiting_for_broadcast)
        await safe_edit(
            callback.message,
            "<blockquote>📢 <b>SEND BROADCAST CONTENT</b>\n\nText ya Photo+Caption bhejein (next step mein Premium Quote ya Simple Text select kar payenge):</blockquote>",
            reply_markup=make_nav_kb("admin_broadcast_menu", "🔙 Back"),
        )
    else:
        await state.set_state(AdminFlow.waiting_for_broadcast_target_list)
        desc = "jin users ko broadcast bhejna hai" if mode == "only" else "jin users ko SKIP (exception) karna hai"
        await safe_edit(
            callback.message,
            f"<blockquote>🎯 <b>ENTER TARGET / EXCEPTION USERS</b>\n\nChat IDs ya <code>@usernames</code> (space ya comma se alag karke) bhejein {desc}:</blockquote>",
            reply_markup=make_nav_kb("admin_broadcast_menu", "🔙 Back"),
        )


@dp.message(AdminFlow.waiting_for_broadcast_target_list)
async def admin_broadcast_save_filter_list(message: types.Message, state: FSMContext):
    uids = await resolve_multi_user_ids(message.text or "")
    if not uids:
        return await message.reply("<blockquote>❌ Koi valid Chat ID ya @username nahi mila!</blockquote>", parse_mode="HTML")
    await state.update_data(bc_filter_ids=uids)
    await state.set_state(AdminFlow.waiting_for_broadcast)
    await message.reply(
        f"<blockquote>✅ <code>{len(uids)}</code> users selected!\n\nAb apna broadcast Text ya Photo+Caption bhejein:</blockquote>",
        reply_markup=make_nav_kb("admin_broadcast_menu", "🔙 Cancel"),
        parse_mode="HTML",
    )


@dp.message(AdminFlow.waiting_for_broadcast)
async def admin_choose_broadcast_style(message: types.Message, state: FSMContext):
    photo_id = message.photo[-1].file_id if message.photo else None
    raw_html = (message.html_text or message.caption or message.text or "").strip()
    if not photo_id and not raw_html:
        return await message.reply("<blockquote>❌ Text ya Photo bhejein!</blockquote>", parse_mode="HTML")

    await state.update_data(bc_photo_id=photo_id, bc_html=raw_html)
    await state.set_state(AdminFlow.waiting_for_broadcast_style)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✨ Send in Premium Quote", callback_data="bcstyle_quote", style="success")],
            [InlineKeyboardButton(text="📝 Send as Simple Text", callback_data="bcstyle_simple", style="primary")],
            *get_nav_rows("admin_broadcast_menu", "❌ Cancel Broadcast"),
        ]
    )
    await message.reply(
        f"<blockquote>📢 <b>SELECT BROADCAST FORMAT</b>\n\nPreview:\n{raw_html[:300] or '(Photo only)'}</blockquote>",
        reply_markup=kb,
        parse_mode="HTML",
    )


@dp.callback_query(AdminFlow.waiting_for_broadcast_style, F.data.startswith("bcstyle_"))
async def admin_execute_broadcast(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "broadcast"):
        return
    await safe_answer(callback, "📢 Broadcasting...")
    style = callback.data.replace("bcstyle_", "")
    data = await state.get_data()
    photo_id = data.get("bc_photo_id")
    raw_html = data.get("bc_html", "")
    mode = data.get("bc_mode", "all")
    filter_ids = data.get("bc_filter_ids", [])
    await state.clear()

    final_body = (f"<blockquote>{raw_html}</blockquote>" if style == "quote" else raw_html) if raw_html else ""
    if mode == "only":
        target_ids = filter_ids
    else:
        cursor.execute("SELECT user_id FROM users")
        all_ids = [r["user_id"] for r in cursor.fetchall()]
        target_ids = [u for u in all_ids if u not in filter_ids] if mode == "except" else all_ids

    await safe_edit(callback.message, f"<blockquote>📢 Sending to <code>{len(target_ids)}</code> users...</blockquote>")
    sent, failed = 0, 0
    for uid in target_ids:
        try:
            if photo_id:
                await bot.send_photo(uid, photo=photo_id, caption=final_body or None, parse_mode="HTML" if final_body else None)
            else:
                await bot.send_message(uid, final_body, parse_mode="HTML", disable_web_page_preview=True)
            sent += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.05)

    await send_bot_log("BROADCAST_SENT", pe("BELL"), user=callback.from_user, fields=[("Mode", mode.upper()), ("Sent", f"<code>{sent}/{len(target_ids)}</code>")])
    await safe_edit(
        callback.message,
        f"<blockquote>✅ <b>BROADCAST COMPLETE!</b>\nMode: <code>{mode.upper()}</code> | 🟢 Sent: <code>{sent}</code> | 🔴 Failed: <code>{failed}</code></blockquote>",
        reply_markup=make_nav_kb("admin_panel", "🔙 Admin Panel"),
    )


# --- 17.9 CREDITS (WITH INSTANT CUT-CREDIT ENFORCEMENT), F-SUB, LOOKUP, BACKUP CHANNEL, LOG CHANNEL, VC LOGIN ---
@dp.callback_query(F.data == "admin_mod_credits")
async def admin_ask_credit_mod(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "credits"):
        return await safe_answer(callback, "❌ No Credits Power!", show_alert=True)
    await safe_answer(callback)
    await state.set_state(AdminFlow.waiting_for_credit_mod)
    await safe_edit(callback.message, "<blockquote>💰 Format: <code>ID_OR_@USER AMOUNT</code> (e.g. <code>@user 100</code> or <code>12345 -50</code>)</blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Back"))


@dp.message(AdminFlow.waiting_for_credit_mod)
async def admin_save_credit_mod(message: types.Message, state: FSMContext):
    try:
        p = (message.text or "").split()
        u = await resolve_target_user(p[0])
        delta = float(p[1])
        if not u:
            return await message.reply("<blockquote>❌ User not found!</blockquote>", parse_mode="HTML")
        cursor.execute("UPDATE users SET credits = MAX(0, credits + ?) WHERE user_id = ?", (delta, u["user_id"]))
        db_conn.commit()
        new_bal = fmt_num(get_user(u["user_id"])["credits"])
        await state.clear()

        # If credits were CUT, immediately enforce live VC balance check!
        if delta < 0:
            await vc_engine.enforce_user_credit_cut(u["user_id"])

        try:
            action_word = "added to" if delta >= 0 else "deducted from"
            await bot.send_message(
                u["user_id"],
                f"<blockquote>{pe('COIN')} <b>WALLET UPDATED BY ADMIN</b>\n"
                f"<code>{'+' if delta >= 0 else ''}{fmt_num(delta)} Cr</code> {action_word} your wallet.\n"
                f"💎 <b>New Balance:</b> <code>{new_bal} Cr</code></blockquote>",
                parse_mode="HTML",
            )
        except Exception:
            pass
        await send_bot_log("ADMIN_CREDIT_MOD", pe("PLUS") if delta >= 0 else pe("MINUS"), user=get_user(u["user_id"]), fields=[("Change", f"<code>{delta} Cr</code>"), ("New Bal", f"<code>{new_bal} Cr</code>")])
        await message.reply(f"<blockquote>✅ Updated! New Balance of {format_user_display(u['user_id'])}: <code>{new_bal} Cr</code></blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Back"), parse_mode="HTML")
    except Exception:
        await message.reply("<blockquote>❌ Invalid format! Use <code>@user 100</code> or <code>12345 -50</code>.</blockquote>", parse_mode="HTML")


@dp.callback_query(F.data == "admin_fsub_ch_menu")
async def admin_fsub_ch_menu_cb(callback: types.CallbackQuery):
    if not has_power(callback.from_user.id, "fsub"):
        return await safe_answer(callback, "❌ No F-Sub Power!", show_alert=True)
    await safe_answer(callback)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🌐 Public Channel", callback_data="addfsub_channel_public", style="success")],
        [InlineKeyboardButton(text="🔒 Private Channel", callback_data="addfsub_channel_private", style="primary")],
        *get_nav_rows("admin_panel", "🔙 Back"),
    ])
    await safe_edit(callback.message, "<blockquote>📢 <b>ADD F-SUB CHANNEL</b></blockquote>", reply_markup=kb)


@dp.callback_query(F.data == "admin_fsub_grp_menu")
async def admin_fsub_grp_menu_cb(callback: types.CallbackQuery):
    if not has_power(callback.from_user.id, "fsub"):
        return await safe_answer(callback, "❌ No F-Sub Power!", show_alert=True)
    await safe_answer(callback)
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🌐 Public Group", callback_data="addfsub_group_public", style="success")],
        [InlineKeyboardButton(text="🔒 Private Group", callback_data="addfsub_group_private", style="primary")],
        *get_nav_rows("admin_panel", "🔙 Back"),
    ])
    await safe_edit(callback.message, "<blockquote>👥 <b>ADD F-SUB GROUP</b></blockquote>", reply_markup=kb)


@dp.callback_query(F.data.startswith("addfsub_"))
async def admin_ask_fsub_details(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "fsub"):
        return
    await safe_answer(callback)
    _, ttype, vis = callback.data.split("_")
    await state.update_data(fsub_type=ttype, fsub_vis=vis)
    await state.set_state(AdminFlow.waiting_for_fsub_input)
    await safe_edit(callback.message, f"<blockquote>Send <b>{vis.upper()} {ttype.upper()}</b> link/@username (or Invite Link + `-100...` ID, or forward a message):</blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Back"))


@dp.message(AdminFlow.waiting_for_fsub_input)
async def admin_save_fsub_details(message: types.Message, state: FSMContext):
    data = await state.get_data()
    ttype, vis = data.get("fsub_type", "channel"), data.get("fsub_vis", "public")
    invite_url, chat_ident, title = "", "", f"{vis.title()} {ttype.title()}"
    f_chat = getattr(getattr(message, "forward_origin", None), "chat", None) or getattr(message, "forward_from_chat", None)
    if f_chat:
        chat_ident, title = str(f_chat.id), f_chat.title or title
        try:
            invite_url = await bot.export_chat_invite_link(f_chat.id)
        except Exception:
            if f_chat.username:
                invite_url = f"https://t.me/{f_chat.username}"
    else:
        for tok in (message.text or "").replace("\n", " ").split():
            if tok.startswith("-100") or (tok.lstrip("-").isdigit() and len(tok) > 6):
                chat_ident = tok
            elif "t.me/" in tok or tok.startswith("http"):
                invite_url = tok if tok.startswith("http") else "https://" + tok
                if not ("t.me/+" in tok or "joinchat/" in tok):
                    slug = tok.split("t.me/")[-1].split("/")[0].split("?")[0].strip()
                    if slug and not chat_ident:
                        chat_ident = "@" + slug
            elif tok.startswith("@"):
                chat_ident = tok
                if not invite_url:
                    invite_url = f"https://t.me/{tok.lstrip('@')}"
    if not chat_ident and not invite_url:
        return await message.reply("<blockquote>❌ Invalid link or ID!</blockquote>", parse_mode="HTML")
    try:
        c_info = await bot.get_chat(int(chat_ident) if chat_ident.startswith("-100") else chat_ident)
        title = c_info.title or title
    except Exception:
        pass
    cursor.execute("INSERT INTO fsub_targets (target_type, visibility, title, chat_identifier, invite_url, added_at) VALUES (?, ?, ?, ?, ?, ?)", (ttype, vis, title, chat_ident, invite_url, full_date_ist()))
    db_conn.commit()
    await state.clear()
    await send_bot_log("FSUB_ADDED", pe("SHIELD"), user=message.from_user, fields=[("Title", f"<code>{esc_html(title)}</code>")])
    await message.reply(f"<blockquote>✅ F-Sub Added: <b>{esc_html(title)}</b>!</blockquote>", reply_markup=make_nav_kb("admin_manage_fsub", "🔙 F-Sub List"), parse_mode="HTML")


@dp.callback_query(F.data == "admin_manage_fsub")
async def admin_manage_fsub_cb(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "fsub"):
        return
    await safe_answer(callback)
    await state.clear()
    targets = get_fsub_targets()
    if not targets:
        return await safe_edit(callback.message, "<blockquote>📢 Koi F-Sub target nahi hai.</blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Back"))
    lines, kb_rows = ["<blockquote>📢 <b>ACTIVE F-SUB TARGETS</b>\n"], []
    for t in targets:
        lines.append(f"• #{t['id']} [{t['visibility'].upper()}] <b>{esc_html(t['title'])}</b>")
        kb_rows.append([InlineKeyboardButton(text=f"🗑️ Remove #{t['id']}", callback_data=f"delfsub_{t['id']}", style="danger")])
    lines.append("</blockquote>")
    kb_rows.extend(get_nav_rows("admin_panel", "🔙 Back"))
    await safe_edit(callback.message, "\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows))


@dp.callback_query(F.data.startswith("delfsub_"))
async def admin_delete_fsub(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "fsub"):
        return
    cursor.execute("DELETE FROM fsub_targets WHERE id = ?", (int(callback.data.replace("delfsub_", "")),))
    db_conn.commit()
    await safe_answer(callback, "🗑️ Removed!", show_alert=True)
    await admin_manage_fsub_cb(callback, state)


@dp.callback_query(F.data == "admin_user_lookup")
async def admin_ask_user_lookup(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "user_lookup"):
        return await safe_answer(callback, "❌ No User Lookup Power!", show_alert=True)
    await safe_answer(callback)
    await state.set_state(AdminFlow.waiting_for_user_lookup)
    await safe_edit(callback.message, "<blockquote>🔍 Send User <b>Chat ID</b> or <b><code>@username</code></b>:</blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Back"))


@dp.message(AdminFlow.waiting_for_user_lookup)
async def admin_process_user_lookup(message: types.Message, state: FSMContext):
    u = await resolve_target_user(message.text or "")
    if not u:
        return await message.reply("<blockquote>❌ User not found!</blockquote>", parse_mode="HTML")
    await state.clear()
    vip_target = max(1, get_setting("vip_ref_target", int))
    bar, pct, is_vip = build_vip_bar(u["referrals"], vip_target)
    await message.reply(
        f"<blockquote>🔍 <b>DETAILED USER REPORT</b>\n━━━━━━━━━━━━━━━━━━\n"
        f"👤 {esc_html(u['first_name'])} (@{esc_html(u['username'] or 'None')})\n"
        f"🆔 <code>{u['user_id']}</code> | 🪙 <code>{fmt_num(u['credits'])} Cr</code>\n"
        f"💵 Paid: <code>₹{fmt_num(u['total_paid_inr'])}/-</code> | 💸 Spent: <code>{fmt_num(u['total_credits_spent'])} Cr</code>\n"
        f"⚖️ Fines: <code>{fmt_num(u['fines_paid'])} Cr</code> | 🐺 Orders: <code>{u['orders_count']}</code>\n"
        f"⚡ Refs: <code>{u['referrals']}/{vip_target}</code> ({'🏆 VIP' if is_vip else f'{pct}%'})\n<code>{bar}</code></blockquote>",
        reply_markup=make_nav_kb("admin_panel", "🔙 Back"),
        parse_mode="HTML",
    )


@dp.callback_query(F.data == "admin_ping_sessions_now")
async def admin_ping_sessions_now_cb(callback: types.CallbackQuery):
    if not has_power(callback.from_user.id, "vc_manage"):
        return
    await safe_answer(callback, "🩺 Fast parallel ping running...")
    alive, dead, timed_out = await vc_engine.ping_and_verify_all_workers()
    await callback.message.answer(
        f"<blockquote>🩺 <b>PARALLEL HEALTH CHECK COMPLETE</b>\n\n"
        f"🟢 <b>Alive &amp; Ready:</b> <code>{alive}</code>\n"
        f"⏳ <b>Temp Timeout (Kept Safe):</b> <code>{timed_out}</code>\n"
        f"🔴 <b>Permanent Dead Removed:</b> <code>{len(dead)}</code></blockquote>",
        reply_markup=make_nav_kb("admcat_vc", "🔙 Back to VC & Pool"),
        parse_mode="HTML",
    )


@dp.callback_query(F.data == "admin_health_interval")
async def admin_health_interval_cb(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "vc_manage"):
        return
    await safe_answer(callback)
    await state.set_state(AdminFlow.waiting_for_health_interval)
    await safe_edit(callback.message, f"<blockquote>🩺 Current Health Ping: <code>{get_setting('health_ping_mins', int)}m</code>. Enter new mins (min 5):</blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Back"))


@dp.message(AdminFlow.waiting_for_health_interval)
async def admin_save_health_interval(message: types.Message, state: FSMContext):
    try:
        val = max(5, int((message.text or "").strip()))
        set_setting("health_ping_mins", val)
        await state.clear()
        await message.reply(f"<blockquote>✅ Health ping set to <code>{val}m</code>!</blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Back"), parse_mode="HTML")
    except Exception:
        await message.reply("<blockquote>❌ Valid number bhejein!</blockquote>", parse_mode="HTML")


@dp.callback_query(F.data == "admin_brand_logo_menu")
async def admin_brand_logo_menu_cb(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "log_channel"):
        return
    await safe_answer(callback)
    await state.set_state(AdminFlow.waiting_for_brand_logo)
    on = get_setting("brand_logo_enabled", int) == 1
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"Logo: {'🟢 ON' if on else '🔴 OFF'}", callback_data="admin_toggle_logo", style="success" if on else "danger")],
        *get_nav_rows("admin_panel", "🔙 Back"),
    ])
    await safe_edit(callback.message, "<blockquote>🖼️ Send Brand Logo photo or toggle ON/OFF:</blockquote>", reply_markup=kb)


@dp.callback_query(F.data == "admin_toggle_logo")
async def admin_toggle_logo_cb(callback: types.CallbackQuery, state: FSMContext):
    set_setting("brand_logo_enabled", 0 if get_setting("brand_logo_enabled", int) == 1 else 1)
    await admin_brand_logo_menu_cb(callback, state)


@dp.message(AdminFlow.waiting_for_brand_logo, F.photo | F.document)
async def admin_receive_brand_logo(message: types.Message, state: FSMContext):
    fid = message.photo[-1].file_id if message.photo else message.document.file_id
    bio = io.BytesIO()
    await bot.download_file((await bot.get_file(fid)).file_path, destination=bio)
    bio.seek(0)
    Image.open(bio).convert("RGBA").save(BRAND_LOGO_PATH, format="PNG")
    set_setting("brand_logo_enabled", 1)
    await state.clear()
    await message.reply("<blockquote>✅ Brand Logo Saved!</blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Back"), parse_mode="HTML")


@dp.callback_query(F.data == "admin_set_log_channel")
async def admin_ask_log_forward(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "log_channel"):
        return
    await safe_answer(callback)
    await state.set_state(AdminFlow.waiting_for_log_forward)
    await safe_edit(callback.message, f"<blockquote>📡 <b>SET MAIN LOG CHANNEL</b>\nCurrent: <code>{esc_html(get_setting('log_channel_title', str))}</code>\nForward any message from your Log Channel:</blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Back"))


@dp.message(AdminFlow.waiting_for_log_forward)
async def admin_receive_log_forward(message: types.Message, state: FSMContext):
    f_chat = getattr(getattr(message, "forward_origin", None), "chat", None) or getattr(message, "forward_from_chat", None)
    if not f_chat:
        return await message.reply("<blockquote>❌ Forward a message from channel!</blockquote>", parse_mode="HTML")
    set_setting("log_channel_id", f_chat.id)
    set_setting("log_channel_title", f_chat.title or str(f_chat.id))
    await state.clear()
    await message.reply(f"<blockquote>✅ Main Log Channel set: <code>{esc_html(f_chat.title or str(f_chat.id))}</code></blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Back"), parse_mode="HTML")


@dp.callback_query(F.data == "admin_set_backup_channel")
async def admin_ask_backup_forward(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "backup_channel"):
        return await safe_answer(callback, "❌ No Backup Channel Power!", show_alert=True)
    await safe_answer(callback)
    await state.set_state(AdminFlow.waiting_for_backup_forward)
    await safe_edit(
        callback.message,
        f"<blockquote>{pe('BACKUP')} <b>SET DEDICATED BACKUP CHANNEL</b>\n"
        f"Current: <code>{esc_html(get_setting('backup_channel_title', str))}</code>\n\n"
        f"Apne alag Backup Store Channel se koi bhi message yahan Forward karein (Bot ko wahan Admin banayein). Auto-backups aur pre-wipe backups ab seedha isi channel mein jayenge!</blockquote>",
        reply_markup=make_nav_kb("admin_panel", "🔙 Back"),
    )


@dp.message(AdminFlow.waiting_for_backup_forward)
async def admin_receive_backup_forward(message: types.Message, state: FSMContext):
    f_chat = getattr(getattr(message, "forward_origin", None), "chat", None) or getattr(message, "forward_from_chat", None)
    if not f_chat:
        return await message.reply("<blockquote>❌ Channel se message forward karein!</blockquote>", parse_mode="HTML")
    set_setting("backup_channel_id", f_chat.id)
    set_setting("backup_channel_title", f_chat.title or str(f_chat.id))
    await state.clear()
    await send_bot_log("BACKUP_CHANNEL_SET", pe("BACKUP"), user=message.from_user, fields=[("Backup Channel", f"<code>{esc_html(f_chat.title or str(f_chat.id))}</code>")])
    await message.reply(f"<blockquote>✅ Dedicated Backup Channel set: <code>{esc_html(f_chat.title or str(f_chat.id))}</code></blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Back"), parse_mode="HTML")


@dp.callback_query(F.data == "admin_get_memory")
async def admin_get_full_memory_cb(callback: types.CallbackQuery):
    if not has_power(callback.from_user.id, "backup_channel"):
        return
    await safe_answer(callback, "📦 Exporting full memory + sessions...")
    raw_b, stats = export_full_memory_json()
    fname = f"VCBot_Memory_{now_ist().strftime('%Y%m%d_%H%M')}_IST.json"
    await callback.message.answer_document(
        BufferedInputFile(raw_b, filename=fname),
        caption=(
            f"<blockquote>{pe('BACKUP')} <b>FULL MEMORY BACKUP (WITH ACTIVE SESSIONS)</b>\n"
            f"👥 Users: <code>{stats['users']}</code> | 📱 VC Sessions: <code>{stats['vc_sessions']}</code> | 💵 Payments: <code>{stats['payments']}</code></blockquote>"
        ),
        parse_mode="HTML",
    )


@dp.callback_query(F.data == "admin_revive_memory")
async def admin_ask_revive_json(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "backup_channel"):
        return
    await safe_answer(callback)
    await state.set_state(AdminFlow.waiting_for_revive_json)
    await safe_edit(
        callback.message,
        f"<blockquote>♻️ <b>REVIVE MEMORY (OLD &amp; NEW JSON SUPPORTED)</b>\n\nApni purani ya nayi <code>.json</code> backup file bhejein — bot saara data + saari VC IDs ko live boot kar dega:</blockquote>",
        reply_markup=make_nav_kb("admin_panel", "🔙 Back"),
    )


@dp.message(AdminFlow.waiting_for_revive_json, F.document)
async def admin_process_revive_json(message: types.Message, state: FSMContext):
    try:
        wait_m = await message.reply("<blockquote>♻️ Restoring database &amp; booting all saved VC sessions...</blockquote>", parse_mode="HTML")
        bio = io.BytesIO()
        await bot.download_file((await bot.get_file(message.document.file_id)).file_path, destination=bio)
        counts, booted, failed = await restore_full_memory_json(bio.getvalue())
        await state.clear()
        await send_bot_log("MEMORY_REVIVED", pe("BACKUP"), user=message.from_user, fields=[("Sessions Booted", f"<code>{booted}</code>"), ("Failed", f"<code>{failed}</code>")])
        await safe_edit(
            wait_m,
            f"<blockquote>🎉 <b>MEMORY &amp; SESSIONS REVIVED!</b>\n\n"
            f"👥 Users: <code>{counts.get('users', 0)}</code> | 💵 Payments: <code>{counts.get('payments', 0)}</code>\n"
            f"📱 <b>VC Sessions Booted Live:</b> <code>{booted}</code> (Failed/Expired: <code>{failed}</code>)</blockquote>",
            reply_markup=make_nav_kb("admin_panel", "🔙 Admin Panel"),
        )
    except Exception as e:
        await message.reply(f"<blockquote>❌ Revive Error: <code>{esc_html(str(e))}</code></blockquote>", parse_mode="HTML")


@dp.callback_query(F.data == "admin_auto_backup")
async def admin_auto_backup_menu(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "backup_channel"):
        return
    await safe_answer(callback)
    await state.set_state(AdminFlow.waiting_for_backup_interval)
    await safe_edit(callback.message, f"<blockquote>⏰ Auto-Backup Interval (mins, 0=OFF). Current: <code>{get_setting('auto_backup_mins', int)}m</code></blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Back"))


@dp.message(AdminFlow.waiting_for_backup_interval)
async def admin_custom_backup_mins(message: types.Message, state: FSMContext):
    try:
        val = max(0, int((message.text or "").strip()))
        set_setting("auto_backup_mins", val)
        await state.clear()
        await message.reply(f"<blockquote>✅ Auto-Backup set to <code>{val}m</code>!</blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Back"), parse_mode="HTML")
    except Exception:
        await message.reply("<blockquote>❌ Enter valid minutes!</blockquote>", parse_mode="HTML")


@dp.callback_query(F.data == "admin_all_users_txt")
async def admin_export_all_users_txt(callback: types.CallbackQuery):
    if not has_power(callback.from_user.id, "user_lookup"):
        return
    await safe_answer(callback, "📋 Exporting...")
    cursor.execute("SELECT * FROM users ORDER BY total_paid_inr DESC")
    rows = cursor.fetchall()
    lines = [f"Name: {u['first_name'] or 'User'} | ID: {u['user_id']} | @{u['username'] or 'None'} | Bal: {fmt_num(u['credits'])} Cr | Paid: Rs.{fmt_num(u['total_paid_inr'])} | Refs: {u['referrals']}" for u in rows]
    await callback.message.answer_document(BufferedInputFile("\n".join(lines).encode("utf-8"), filename=f"All_Users_{now_ist().strftime('%Y%m%d')}.txt"))


@dp.callback_query(F.data == "admin_set_credit_price")
async def admin_ask_credit_price(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "rates"):
        return
    await safe_answer(callback)
    await state.set_state(AdminFlow.waiting_for_credit_price)
    await safe_edit(callback.message, f"<blockquote>💱 Current: <code>₹1 = {fmt_num(get_setting('rupee_to_credit', float))} Cr</code>\nSend new Credits per ₹1/-:</blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Back"))


@dp.message(AdminFlow.waiting_for_credit_price)
async def admin_save_credit_price(message: types.Message, state: FSMContext):
    try:
        val = float((message.text or "").strip())
        if val <= 0:
            raise ValueError()
        set_setting("rupee_to_credit", val)
        await state.clear()
        await message.reply(f"<blockquote>✅ Rate updated: <code>₹1 = {fmt_num(val)} Cr</code>!</blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Back"), parse_mode="HTML")
    except Exception:
        await message.reply("<blockquote>❌ Positive number bhejein!</blockquote>", parse_mode="HTML")


@dp.callback_query(F.data == "admin_set_ratio")
async def admin_ask_ratio(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "rates"):
        return
    await safe_answer(callback)
    await state.set_state(AdminFlow.waiting_for_ratio)
    await safe_edit(callback.message, "<blockquote>⚙️ Format: <code>IDs Mins Credits</code> (e.g. <code>1 1 5</code>):</blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Back"))


@dp.message(AdminFlow.waiting_for_ratio)
async def admin_save_ratio(message: types.Message, state: FSMContext):
    try:
        p = (message.text or "").split()
        set_setting("base_ids", max(1, int(p[0])))
        set_setting("base_time", max(1, int(p[1])))
        set_setting("base_credits", max(0.0, float(p[2])))
        await state.clear()
        await message.reply("<blockquote>✅ VC Usage Ratio Updated!</blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Back"), parse_mode="HTML")
    except Exception:
        await message.reply("<blockquote>❌ Invalid format!</blockquote>", parse_mode="HTML")


@dp.callback_query(F.data == "admin_edit_bonus_amt")
async def admin_ask_welcome_bonus_amt(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "welcome_gift"):
        return
    await safe_answer(callback)
    await state.set_state(AdminFlow.waiting_for_welcome_bonus)
    on = get_setting("bonus_enabled", int) == 1
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"Welcome Gift: {'🟢 ON' if on else '🔴 OFF'}", callback_data="admin_toggle_bonus", style="success" if on else "danger")],
        *get_nav_rows("admin_panel", "🔙 Back"),
    ])
    await safe_edit(callback.message, f"<blockquote>🎁 Current: <code>{fmt_num(get_setting('welcome_bonus', float))} Cr</code>\nSend new amount or toggle:</blockquote>", reply_markup=kb)


@dp.callback_query(F.data == "admin_toggle_bonus")
async def admin_toggle_bonus_cb(callback: types.CallbackQuery, state: FSMContext):
    set_setting("bonus_enabled", 0 if get_setting("bonus_enabled", int) == 1 else 1)
    await admin_ask_welcome_bonus_amt(callback, state)


@dp.message(AdminFlow.waiting_for_welcome_bonus)
async def admin_save_welcome_bonus_amt(message: types.Message, state: FSMContext):
    try:
        val = max(0.0, float((message.text or "").strip()))
        set_setting("welcome_bonus", val)
        await state.clear()
        await message.reply(f"<blockquote>✅ Welcome Gift set to <code>{fmt_num(val)} Cr</code>!</blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Back"), parse_mode="HTML")
    except Exception:
        await message.reply("<blockquote>❌ Valid number bhejein!</blockquote>", parse_mode="HTML")


@dp.callback_query(F.data == "admin_phone_login")
async def admin_start_phone_login(callback: types.CallbackQuery, state: FSMContext):
    if not has_power(callback.from_user.id, "vc_login") or not VC_ENGINE_AVAILABLE:
        return await safe_answer(callback, "❌ Unauthorized or VC Engine missing!", show_alert=True)
    await safe_answer(callback)
    await cleanup_pending_login(callback.from_user.id)
    await state.set_state(AdminFlow.waiting_for_phone)
    await safe_edit(callback.message, "<blockquote>📱 Send Phone Number (e.g. <code>+919876543210</code>):</blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Back"))


@dp.message(AdminFlow.waiting_for_phone)
async def admin_receive_phone(message: types.Message, state: FSMContext):
    phone = (message.text or "").strip().replace(" ", "")
    client = Client(f"login_temp_{int(time.time())}", api_id=TG_API_ID, api_hash=TG_API_HASH, in_memory=True)
    try:
        await client.connect()
        sent_code = await client.send_code(phone)
        pending_logins[message.from_user.id] = {"client": client, "phone": phone, "code_hash": sent_code.phone_code_hash}
        await state.update_data(otp_input="")
        await state.set_state(AdminFlow.waiting_for_otp)
        await message.reply(f"<blockquote>📩 Enter OTP for <code>{esc_html(phone)}</code>:\n🔑 <code>_</code></blockquote>", reply_markup=get_numpad("adm_otp", "admin_phone_login", "🔙 Back"), parse_mode="HTML")
    except Exception as e:
        try:
            await client.disconnect()
        except Exception:
            pass
        await state.clear()
        await message.reply(f"<blockquote>❌ OTP Error: <code>{esc_html(str(e))}</code></blockquote>", parse_mode="HTML")


@dp.callback_query(AdminFlow.waiting_for_otp, F.data.startswith("adm_otp_"))
async def admin_handle_otp_numpad(callback: types.CallbackQuery, state: FSMContext):
    act = callback.data.split("_")[2]
    otp_val = (await state.get_data()).get("otp_input", "")
    info = pending_logins.get(callback.from_user.id)
    if not info:
        await state.clear()
        return await safe_answer(callback, "⚠️ Expired!", show_alert=True)
    if act == "clear":
        otp_val = ""
    elif act == "submit":
        try:
            await info["client"].sign_in(info["phone"], info["code_hash"], otp_val)
            return await finalize_new_vc_account(callback.message, callback.from_user.id, state)
        except SessionPasswordNeeded:
            await state.set_state(AdminFlow.waiting_for_2fa)
            await safe_answer(callback)
            return await safe_edit(callback.message, "<blockquote>🔐 Send 2FA Password:</blockquote>", reply_markup=make_nav_kb("admin_phone_login", "🔙 Back"))
        except Exception as e:
            await cleanup_pending_login(callback.from_user.id)
            await state.clear()
            return await safe_edit(callback.message, f"<blockquote>❌ Sign-in Error: <code>{esc_html(str(e))}</code></blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Back"))
    elif len(otp_val) < 6:
        otp_val += act
    await state.update_data(otp_input=otp_val)
    await safe_answer(callback)
    await safe_edit(callback.message, f"<blockquote>📩 Enter OTP:\n🔑 <code>{otp_val or '_'}</code></blockquote>", reply_markup=get_numpad("adm_otp", "admin_phone_login", "🔙 Back"))


@dp.message(AdminFlow.waiting_for_2fa)
async def admin_receive_2fa_password(message: types.Message, state: FSMContext):
    info = pending_logins.get(message.from_user.id)
    if not info:
        return await state.clear()
    try:
        await info["client"].check_password((message.text or "").strip())
        await finalize_new_vc_account(message, message.from_user.id, state)
    except Exception as e:
        await message.reply(f"<blockquote>❌ 2FA Error: <code>{esc_html(str(e))}</code></blockquote>", parse_mode="HTML")


async def finalize_new_vc_account(msg_obj: types.Message, admin_id: int, state: FSMContext):
    info = pending_logins.pop(admin_id, None)
    await state.clear()
    if not info:
        return
    client, phone = info["client"], info["phone"]
    try:
        me = await client.get_me()
        s_str = await client.export_session_string()
        label = f"{me.first_name or 'VC_ID'} ({phone[-4:]})"
        await client.disconnect()
        cursor.execute("INSERT INTO vc_sessions (phone, session_string, label, added_at) VALUES (?, ?, ?, ?)", (phone, s_str, label, full_date_ist()))
        db_conn.commit()
        await vc_engine.start_single_worker(cursor.lastrowid, s_str, label, phone)
        await send_bot_log("VC_ID_ADDED", pe("PLUS"), fields=[("Account", f"<code>{esc_html(label)}</code>"), ("By Admin", f"<code>{admin_id}</code>")])
        await safe_edit(msg_obj, f"<blockquote>🎉 VC ID <code>{esc_html(label)}</code> Activated!</blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Admin Panel"))
    except Exception as e:
        await safe_edit(msg_obj, f"<blockquote>❌ Error: <code>{esc_html(str(e))}</code></blockquote>", reply_markup=make_nav_kb("admin_panel", "🔙 Admin Panel"))


VC_IDS_PER_PAGE = 15


@dp.callback_query(F.data.startswith("admin_manage_ids"))
async def admin_manage_vc_ids(callback: types.CallbackQuery):
    if not has_power(callback.from_user.id, "vc_manage"):
        return await safe_answer(callback, "❌ No Manage VC IDs Power!", show_alert=True)
    await safe_answer(callback)
    parts = callback.data.split("_")
    page = int(parts[-1]) if parts[-1].isdigit() else 0

    cursor.execute("SELECT id, label FROM vc_sessions ORDER BY id ASC")
    rows = cursor.fetchall()
    if not rows:
        return await safe_edit(callback.message, "<blockquote>🗂️ Koi VC Worker ID added nahi hai.</blockquote>", reply_markup=make_nav_kb("admcat_vc", "🔙 Back"))

    online_map = {w["id"]: w for w in vc_engine.workers}
    in_vc_cnt = sum(1 for w in vc_engine.workers if len(w["active_chats"]) > 0)
    idle_cnt = max(0, len(vc_engine.workers) - in_vc_cnt)
    total_pages = max(1, (len(rows) + VC_IDS_PER_PAGE - 1) // VC_IDS_PER_PAGE)
    page = max(0, min(page, total_pages - 1))
    chunk = rows[page * VC_IDS_PER_PAGE : (page + 1) * VC_IDS_PER_PAGE]

    lines = [
        f"<blockquote>🗂️ <b>MULTI-VC WORKER POOL (Page {page + 1}/{total_pages})</b>",
        f"💾 DB: <code>{len(rows)}</code> | 🟢 Online: <code>{len(vc_engine.workers)}</code> | 🎙️ In VC: <code>{in_vc_cnt}</code> | 💤 Idle: <code>{idle_cnt}</code>\n",
    ]
    kb_rows = []
    for r in chunk:
        w = online_map.get(r["id"])
        st_txt = f"🟢 Online ({len(w['active_chats'])} VCs)" if (w and len(w["active_chats"]) > 0) else ("🟢 Idle" if w else "⚪ Offline")
        lines.append(f"• #{r['id']} <code>{esc_html(r['label'])}</code> — {st_txt}")
        kb_rows.append([InlineKeyboardButton(text=f"🗑️ Remove #{r['id']} {r['label'][:18]}", callback_data=f"delvcid_{r['id']}_{page}", style="danger")])
    lines.append("</blockquote>")

    nav_p = []
    if page > 0:
        nav_p.append(InlineKeyboardButton(text="⬅️ Prev", callback_data=f"admin_manage_ids_{page - 1}", style="primary"))
    if page < total_pages - 1:
        nav_p.append(InlineKeyboardButton(text="Next ➡️", callback_data=f"admin_manage_ids_{page + 1}", style="primary"))
    if nav_p:
        kb_rows.append(nav_p)
    kb_rows.append([InlineKeyboardButton(text="🔄 Sync & Repair Offline IDs", callback_data="admin_sync_pool", style="success")])
    kb_rows.extend(get_nav_rows("admcat_vc", "🔙 Back to VC & Pool"))
    await safe_edit(callback.message, "\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=kb_rows))


@dp.callback_query(F.data.startswith("delvcid_"))
async def admin_delete_vc_id(callback: types.CallbackQuery):
    if not has_power(callback.from_user.id, "vc_manage"):
        return
    parts = callback.data.split("_")
    vid = int(parts[1])
    page = parts[2] if len(parts) > 2 else "0"
    await vc_engine.remove_worker(vid)
    await safe_answer(callback, "🗑️ VC ID Removed!", show_alert=True)
    await admin_manage_vc_ids(callback.model_copy(update={"data": f"admin_manage_ids_{page}"}))


# =====================================================================
# 18. CATCH-ALL FALLBACK, FAMGATEWAY WEBHOOK SERVER & MAIN LIFECYCLE
# =====================================================================
@dp.message()
async def catch_all_to_main_menu(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(await build_home_text(message.from_user), reply_markup=get_main_menu_kb(message.from_user.id), parse_mode="HTML", disable_web_page_preview=True)


async def famgateway_webhook_handler(request: web.Request):
    sig = request.headers.get("X-FamGateway-Signature", "")
    raw = await request.read()
    expected = hmac.new(FAMGATEWAY_API_KEY.encode(), raw, hashlib.sha256).hexdigest()
    if not sig or not hmac.compare_digest(expected, sig):
        return web.json_response({"error": "Invalid signature"}, status=401)
    payload = await request.json()
    if payload.get("event") == "payment.success":
        oid = payload.get("order_id")
        ok, info = fulfill_payment_in_db(oid, payload.get("utr", ""), payload.get("sender_name", "UPI Payer"))
        if ok:
            track_task(notify_payment_success(oid, info))
    return web.json_response({"status": "ok"}, status=200)


async def start_webhook_server() -> web.AppRunner:
    app = web.Application()
    app.router.add_post("/api/famgateway-webhook", famgateway_webhook_handler)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, WEBHOOK_HOST, WEBHOOK_PORT).start()
    logger.info(f"FamGateway Webhook listening on http://{WEBHOOK_HOST}:{WEBHOOK_PORT}/api/famgateway-webhook")
    return runner


async def main():
    global auto_backup_task, health_check_task, watchdog_task, name_rot_task
    # Startup Ghost-Order Cleanup: mark any leftover ACTIVE rows from previous crash/restart as INTERRUPTED
    cursor.execute("UPDATE vc_history SET status = 'INTERRUPTED' WHERE status = 'ACTIVE'")
    db_conn.commit()
    booted, failed = await vc_engine.load_all_workers()
    runner = await start_webhook_server()
    auto_backup_task = track_task(auto_backup_loop())
    health_check_task = track_task(session_health_monitor_loop())
    watchdog_task = track_task(stuck_id_watchdog_loop())
    name_rot_task = track_task(name_rotation_loop())
    logger.info(f"Paid VC Bot v6.8 Enterprise LIVE with {booted} REAL VC IDs (Failed: {failed})!")
    try:
        await dp.start_polling(bot, drop_pending_updates=True)
    finally:
        logger.info("Shutting down bot & recalling all active VCs cleanly...")
        await vc_engine.shutdown_all()
        await runner.cleanup()
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Bot stopped by user.")
