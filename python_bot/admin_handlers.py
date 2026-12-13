"""Enterprise Categorized Admin Control Room Mixin for SMMVault Prime.

Includes:
- Stop / Restart Bot Services (Maintenance Mode + Broadcast)
- Pending Manual Orders Fulfillment (Processing / Completed / Refund)
- Read-Only SMMVault Catalog Sync, Dynamic Margin %, Currency Multiplier & Waiting Period
- Split-Power Admin Manager (18 granular powers + Transfer Super Ownership)
- User Lookup, Ban/Unban, Add/Cut Wallet, Export All Users (.txt)
- Pending UPI Manual Approve (with PNG+PDF Receipt) / Cancel & Revenue Stats
- Force-Subscribe Manager (Public & Private Channels/Groups)
- Promo / Gift Codes + 1-Tap Redeem Broadcast
- Referral Bonus, VIP Target & Welcome Gift Manager
- Targeted Broadcast (All / Specific / Except + Premium Quote vs Simple Text)
- Paginated 3D Custom Emoji Editor & First-Time /start Intro Emoji/Sticker
- Forward-to-Set Log Channel, Receipt Brand Logo Upload & Toggle
- Forward-to-Set Backup Channel, Auto-Backup Timer, Export Full Memory (.json) & Revive Memory
- Factory Wipe protected by Secret Code Numpad (with pre-wipe safety backup)
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from typing import Any

import config
from catalog_tree import get_app_meta, get_subservice_label, ordered_app_keys, ordered_sub_keys
from memory_backup import export_full_memory_json, restore_full_memory_json
from receipt_gen import generate_receipt_files
from smm_sync import fetch_smmvault_services
from ui_theme import btn, build_numpad, esc_html, make_progress_bar, markup, premium_card, quote, tg_emoji

logger = logging.getLogger("smmvault_bot")

_TG_EMOJI_TAG_RE = re.compile(r'<tg-emoji\s+emoji-id=["\']?(\d+)["\']?\s*>(.*?)</tg-emoji>', re.IGNORECASE | re.DOTALL)


def _extract_utf16_slice(text: str, offset: int, length: int) -> str:
    try:
        raw16 = text.encode("utf-16-le")
        return raw16[offset * 2 : (offset + length) * 2].decode("utf-16-le", errors="ignore").strip()
    except Exception:
        return ""


def _parse_emoji_input(message: dict[str, Any], cur_fallback: str = "✨") -> tuple[str, str] | None:
    """Parse Telegram Premium Custom Emoji, Custom Emoji Sticker, <tg-emoji> HTML, numeric ID, or Normal Unicode Emoji."""
    sticker = message.get("sticker") or {}
    if isinstance(sticker, dict) and sticker.get("custom_emoji_id"):
        cid = str(sticker["custom_emoji_id"]).strip()
        fb = str(sticker.get("emoji") or cur_fallback or "✨").strip() or "✨"
        return (cid, fb)

    raw_text = (message.get("text") or message.get("caption") or "").strip()
    entities = message.get("entities") or message.get("caption_entities") or []
    for ent in entities:
        if ent.get("type") == "custom_emoji" and ent.get("custom_emoji_id"):
            cid = str(ent["custom_emoji_id"]).strip()
            fb = _extract_utf16_slice(raw_text, int(ent.get("offset", 0)), int(ent.get("length", 0))) or cur_fallback or "✨"
            return (cid, fb)

    if not raw_text or raw_text.startswith("/"):
        return None

    m = _TG_EMOJI_TAG_RE.search(raw_text)
    if m:
        cid = m.group(1).strip()
        fb = (m.group(2) or cur_fallback or "✨").strip() or "✨"
        return (cid, fb)

    if raw_text.isdigit() and len(raw_text) >= 10:
        return (raw_text, cur_fallback or "✨")

    # Plain Unicode emoji (e.g., 🔥, 👑, 💎, ❤️)
    if len(raw_text) <= 8:
        return ("", raw_text)

    return None


def _serialize_intro_html(message: dict[str, Any]) -> str | None:
    """Serialize a full single-line or multi-line Telegram intro message preserving ALL Premium custom emojis."""
    raw_orig = message.get("text") or message.get("caption") or ""
    stripped = raw_orig.strip()
    if not stripped or stripped.startswith("/"):
        return None

    entities = message.get("entities") or message.get("caption_entities") or []
    custom_ents = sorted(
        [e for e in entities if e.get("type") == "custom_emoji" and e.get("custom_emoji_id")],
        key=lambda e: int(e.get("offset", 0)),
    )
    if custom_ents:
        raw16 = raw_orig.encode("utf-16-le")
        total_u16 = len(raw16) // 2
        out: list[str] = []
        cursor = 0
        for ent in custom_ents:
            off = max(cursor, min(total_u16, int(ent.get("offset", 0))))
            ln = max(0, int(ent.get("length", 0)))
            end = min(total_u16, off + ln)
            if off > cursor:
                out.append(esc_html(raw16[cursor * 2 : off * 2].decode("utf-16-le", errors="ignore")))
            cid = str(ent["custom_emoji_id"]).strip()
            fb = raw16[off * 2 : end * 2].decode("utf-16-le", errors="ignore") or "✨"
            out.append(f'<tg-emoji emoji-id="{cid}">{esc_html(fb)}</tg-emoji>')
            cursor = end
        if cursor < total_u16:
            out.append(esc_html(raw16[cursor * 2 :].decode("utf-16-le", errors="ignore")))
        result = "".join(out).strip()
        return result or None

    # Support one or multiple pasted <tg-emoji emoji-id="...">...</tg-emoji> tags
    tag_matches = list(_TG_EMOJI_TAG_RE.finditer(raw_orig))
    if tag_matches:
        out_tags: list[str] = []
        pos = 0
        for m in tag_matches:
            if m.start() > pos:
                out_tags.append(esc_html(raw_orig[pos : m.start()]))
            cid = m.group(1).strip()
            fb = (m.group(2) or "✨").strip() or "✨"
            out_tags.append(f'<tg-emoji emoji-id="{cid}">{esc_html(fb)}</tg-emoji>')
            pos = m.end()
        if pos < len(raw_orig):
            out_tags.append(esc_html(raw_orig[pos:]))
        result = "".join(out_tags).strip()
        return result or None

    # Support one or multiple raw 10+ digit Custom Emoji IDs separated by spaces
    tokens = stripped.split()
    if tokens and all(t.isdigit() and len(t) >= 10 for t in tokens):
        return "".join(f'<tg-emoji emoji-id="{t}">✨</tg-emoji>' for t in tokens)

    # Normal Unicode emoji(s) or short banner text
    return esc_html(stripped[:256])


class AdminHandlersMixin:
    """Mixin inherited by SmmVaultEnterpriseBot."""

    def _can(self, user_id: int, power: str | None = None) -> bool:
        if not self.db.is_admin(user_id):
            return False
        if power is None:
            return True
        return self.db.has_power(user_id, power)

    def _u_label(self, user: dict[str, Any]) -> str:
        uname = user.get("username") or ""
        return f"@{uname}" if uname else (user.get("full_name") or str(user.get("user_id", "")))

    async def show_admin_home(self, chat_id: int, user_id: int, message_id: int | None = None) -> None:
        if not self.db.is_admin(user_id):
            return
        emojis = self.db.get_emojis()
        stats = self.db.get_admin_stats()
        stopped = self.db.is_service_stopped()
        is_owner = self.db.is_super_owner(user_id)
        role_txt = "Super Owner (Full Authority)" if is_owner else "Delegated Admin"
        status_txt = "STOPPED (Maintenance)" if stopped else "LIVE & RUNNING"

        flash = self.db.get_flash_offer()
        flash_line = (
            f"Active Offer: <b>{esc_html(flash['heading'] or 'Limited-Time Offer')}</b> ({'+' if flash['mode'] == 'deposit_bonus' else '-'}{flash['percent']:g}% {'Deposit Bonus' if flash['mode'] == 'deposit_bonus' else 'Order Discount'})"
            if flash["active"]
            else "Flash Offer: <b>OFF</b>"
        )
        text = premium_card(
            emojis,
            "admin",
            "Admin Control Room",
            [
                f"Role: <b>{role_txt}</b>",
                f"Bot Status: <b>{status_txt}</b>",
                f"Users: <b>{stats['users']}</b> | Banned: <b>{stats['banned']}</b>",
                f"Pending Orders: <b>{stats['pending_orders']}</b> | Pending UPI: <b>{stats['pending_upi']}</b>",
                f"Today UPI: <b>₹{stats['deposits_today']:.2f}</b> | All-Time: <b>₹{stats['deposits_all']:.2f}</b>",
                f"Completed Profit: <b>₹{stats['profit']:.2f}</b> | Margin: <b>+{self.db.get_margin_percent():g}%</b>",
                f"Credit Rate: <b>₹100 = {self.db.fmt_coins(self.db.inr_to_coins(100))}</b> ({config.fmt_num(self.db.get_coins_per_inr())}/₹)",
                flash_line,
                f"Support ID: <b>@{esc_html(self.db.get_support_username())}</b> | Wait: <b>{esc_html(self.db.get_waiting_period())}</b>",
                f"Synced Services: <b>{stats['services']}</b>",
            ],
            footer="Tip: Send /update anytime to auto git-pull & restart the bot.",
        )

        rows: list[list[dict[str, Any]]] = []
        if self._can(user_id, "orders"):
            rows.append([btn(f"Pending Orders ({stats['pending_orders']})", callback_data="adm:orders", style="success" if stats["pending_orders"] > 0 else "primary", emojis=emojis, icon_key="clock")])
        if self._can(user_id, "service_control"):
            if stopped:
                rows.append([btn("RESTART BOT SERVICES (GO LIVE)", callback_data="adm:svc_restart", style="success", emojis=emojis, icon_key="check")])
            else:
                rows.append([btn("STOP BOT SERVICES (MAINTENANCE)", callback_data="adm:svc_stop_menu", style="danger", emojis=emojis, icon_key="alert")])

        row1 = []
        if self._can(user_id, "orders") or self._can(user_id, "catalog"):
            row1.append(btn("Orders & Catalog", callback_data="adm:cat:orders", style="primary", emojis=emojis, icon_key="cart"))
        if any(
            self._can(user_id, p)
            for p in ("wallet", "coins_economy", "deposit_tiers", "flash_offers", "checkin", "transfers", "diamond_store", "promos", "referral")
        ):
            row1.append(btn("Economy & Promos", callback_data="adm:cat:economy", style="success", emojis=emojis, icon_key="wallet"))
        if row1:
            rows.append(row1)

        row2 = []
        if self._can(user_id, "users") or self._can(user_id, "fsub"):
            row2.append(btn("Users & F-Sub", callback_data="adm:cat:users", style="primary", emojis=emojis, icon_key="user"))
        if self._can(user_id, "broadcast") or self._can(user_id, "emojis"):
            row2.append(btn("Broadcast & UI", callback_data="adm:cat:ui", style="primary", emojis=emojis, icon_key="star"))
        if row2:
            rows.append(row2)

        row3 = []
        if self._can(user_id, "log_channel") or self._can(user_id, "backup_channel"):
            row3.append(btn("Logs & Backup", callback_data="adm:cat:logs", style="primary", emojis=emojis, icon_key="backup"))
        if is_owner:
            row3.append(btn("Owner & Admins", callback_data="adm:cat:owner", style="danger", emojis=emojis, icon_key="crown"))
        if row3:
            rows.append(row3)

        quick_row = []
        if self._can(user_id, "catalog"):
            hid_n = len(self.db.get_hidden_services())
            quick_row.append(btn(f"Hide / Manage Services ({hid_n})", callback_data="adm:pin_hide", style="danger", emojis=emojis, icon_key="alert"))
        if self._can(user_id, "emojis"):
            quick_row.append(btn(f"Edit Bot Emojis ({len(emojis)})", callback_data="adm:emojis:0", style="primary", emojis=emojis, icon_key="star"))
        if quick_row:
            rows.append(quick_row)

        rows.append([btn("Back to User Menu", callback_data="menu:home", style="danger", emojis=emojis, icon_key="bolt")])
        await self._send_or_edit(chat_id, message_id, text, markup(rows))

    async def show_admin_category(self, chat_id: int, user_id: int, cat: str, message_id: int | None = None) -> None:
        emojis = self.db.get_emojis()
        rows: list[list[dict[str, Any]]] = []

        if cat == "orders":
            stats = self.db.get_admin_stats()
            app_margins = self.db.get_app_margins()
            pinned_cnt = len(self.db.get_pinned_services())
            hidden_cnt = len(self.db.get_hidden_services())
            text = premium_card(
                emojis,
                "cart",
                "Orders & Read-Only Catalog",
                [
                    f"Pending Manual Orders: <b>{stats['pending_orders']}</b>",
                    f"Synced SMMVault Services: <b>{stats['services']}</b> (Hidden: <b>{hidden_cnt}</b>)",
                    f"Global Profit Margin: <b>+{self.db.get_margin_percent():g}%</b> | Custom App Margins: <b>{len(app_margins)}</b>",
                    f"Pinned Best Sellers: <b>{pinned_cnt}</b> | Multiplier: <b>{self.db.get_currency_multiplier():g}x</b>",
                    f"Order Waiting Period: <b>{esc_html(self.db.get_waiting_period())}</b>",
                ],
                footer="SMMVault sync is strictly READ-ONLY (action=services). All orders are manually fulfilled.",
            )
            if self._can(user_id, "orders"):
                rows.append([btn(f"Pending Orders Queue ({stats['pending_orders']})", callback_data="adm:orders", style="primary", emojis=emojis, icon_key="clock")])
            if self._can(user_id, "catalog"):
                rows.append([btn("Sync SMMVault Catalog Now", callback_data="adm:sync", style="success", emojis=emojis, icon_key="bolt")])
                rows.append([
                    btn("Global Margin %", callback_data="adm:set_margin", style="primary", emojis=emojis, icon_key="chart"),
                    btn("Per-App Margins", callback_data="adm:app_margins", style="primary", emojis=emojis, icon_key="fire"),
                ])
                rows.append([
                    btn("Pin / Hide Services", callback_data="adm:pin_hide", style="success", emojis=emojis, icon_key="star"),
                    btn("Set Wait Time", callback_data="adm:set_wait", style="primary", emojis=emojis, icon_key="clock"),
                ])
                rows.append([btn("Set Currency Multiplier", callback_data="adm:set_mult", style="primary", emojis=emojis, icon_key="wallet")])

        elif cat == "economy":
            stats = self.db.get_admin_stats()
            ref_on = "ON" if self.db.get_int("referral_enabled", 1) == 1 else "OFF"
            wel_on = "ON" if self.db.get_int("bonus_enabled", 0) == 1 else "OFF"
            ref_d = self.db.get_float("ref_diamonds", 1.0)
            tiers = self.db.get_deposit_bonus_tiers()
            tiers_txt = ", ".join(f"₹{config.fmt_num(t['min_inr'])}→+{t['bonus_pct']:g}%" for t in tiers) or "None"
            chk = self.db.get_checkin_config()
            trf = self.db.get_transfer_config()
            flash = self.db.get_flash_offer()
            d_svcs = len(self.db.list_diamond_services(active_only=False))
            flash_txt = (
                f"<b>ON</b> ({esc_html(flash['heading'] or 'Limited-Time')} · {'+' if flash['mode'] == 'deposit_bonus' else '-'}{flash['percent']:g}%)"
                if flash["active"]
                else "<b>OFF</b>"
            )
            text = premium_card(
                emojis,
                "wallet",
                "Economy, Offers, Diamonds & Promos",
                [
                    f"Credit Rate: <b>₹100 = {self.db.fmt_coins(self.db.inr_to_coins(100))}</b> ({config.fmt_num(self.db.get_coins_per_inr())}/₹)",
                    f"Deposit Bonus Tiers: <b>{tiers_txt}</b>",
                    f"Flash / Festival Offer: {flash_txt}",
                    f"Daily Check-In: <b>{'ON' if chk['enabled'] else 'OFF'}</b> (Base {self.db.fmt_coins(chk['base_coins'])}, +{config.fmt_num(chk['streak_step'])}/day)",
                    f"Coin Transfer: <b>{'ON' if trf['enabled'] else 'OFF'}</b> (Fee: <b>{trf['fee_pct']:g}%</b>, Min: {self.db.fmt_coins(trf['min_coins'])})",
                    f"Referrals & Diamonds: <b>{ref_on}</b> (<b>{self.db.fmt_diamonds(ref_d)}</b>/ref · <b>{d_svcs}</b> Diamond Services)",
                    f"Today UPI: <b>₹{stats['deposits_today']:.2f}</b> | All-Time: <b>₹{stats['deposits_all']:.2f}</b>",
                    f"Users Wallet Pool: <b>{self.db.fmt_coins(stats['wallets_total'])}</b> (~₹{stats['wallets_total_inr']:.2f})",
                    f"Welcome Gift: <b>{wel_on}</b> ({self.db.fmt_coins(self.db.get_float('welcome_bonus', 0.0))})",
                ],
            )
            econ_r1 = []
            if self._can(user_id, "coins_economy"):
                econ_r1.append(btn("Credit Rate & Packs", callback_data="adm:coin_settings", style="success", emojis=emojis, icon_key="fire"))
            if self._can(user_id, "deposit_tiers"):
                econ_r1.append(btn("Deposit Bonus Tiers", callback_data="adm:dep_tiers", style="success", emojis=emojis, icon_key="star"))
            if econ_r1:
                rows.append(econ_r1)

            econ_r2 = []
            if self._can(user_id, "flash_offers"):
                econ_r2.append(btn("Flash / Festival Offer", callback_data="adm:flash_menu", style="danger" if flash["active"] else "primary", emojis=emojis, icon_key="bolt"))
            if self._can(user_id, "checkin"):
                econ_r2.append(btn("Daily Check-In Coins", callback_data="adm:checkin_menu", style="primary", emojis=emojis, icon_key="gift"))
            if econ_r2:
                rows.append(econ_r2)

            econ_r3 = []
            if self._can(user_id, "transfers"):
                econ_r3.append(btn("Coin Transfer Fee", callback_data="adm:transfer_menu", style="primary", emojis=emojis, icon_key="wallet"))
            if self._can(user_id, "wallet"):
                econ_r3.append(btn(f"Add / Cut {self.db.get_coin_name()}", callback_data="adm:credit_menu", style="primary", emojis=emojis, icon_key="wallet"))
            if econ_r3:
                rows.append(econ_r3)

            if self._can(user_id, "wallet"):
                rows.append([
                    btn(f"Pending UPI ({stats['pending_upi']})", callback_data="adm:pending_upi", style="primary", emojis=emojis, icon_key="clock"),
                    btn("Revenue & Report", callback_data="adm:stats", style="primary", emojis=emojis, icon_key="chart"),
                ])
            if self._can(user_id, "promos"):
                rows.append([btn("Promo Codes & User Gift Buy", callback_data="adm:promos", style="success", emojis=emojis, icon_key="gift")])
            if self._can(user_id, "diamond_store"):
                rows.append([btn(f"Exclusive Diamond Store ({d_svcs}) 💎", callback_data="adm:dstore_list", style="success", emojis=emojis, icon_key="diamond")])
            if self._can(user_id, "referral"):
                rows.append([
                    btn("Referral & VIP Settings", callback_data="adm:ref_settings", style="success", emojis=emojis, icon_key="crown"),
                    btn("Welcome Gift", callback_data="adm:welcome_settings", style="primary", emojis=emojis, icon_key="star"),
                ])

        elif cat == "users":
            fsub_cnt = len(self.db.list_fsub_targets())
            stats = self.db.get_admin_stats()
            text = premium_card(
                emojis,
                "user",
                "Users & Force-Subscribe",
                [
                    f"Registered Users: <b>{stats['users']}</b>",
                    f"Banned Users: <b>{stats['banned']}</b>",
                    f"Active F-Sub Channels/Groups: <b>{fsub_cnt}</b>",
                ],
            )
            if self._can(user_id, "users"):
                rows.append([
                    btn("User Lookup", callback_data="adm:user_lookup", style="primary", emojis=emojis, icon_key="user"),
                    btn("Ban / Unban User", callback_data="adm:ban_prompt", style="danger", emojis=emojis, icon_key="alert"),
                ])
                rows.append([btn("Export All Users (.txt)", callback_data="adm:export_users", style="success", emojis=emojis, icon_key="backup")])
            if self._can(user_id, "fsub"):
                rows.append([btn(f"Force-Subscribe Manager ({fsub_cnt})", callback_data="adm:fsub", style="primary", emojis=emojis, icon_key="bolt")])

        elif cat == "ui":
            intro_cfg = self.db.get_start_intro_config()
            intro_on = "ON" if intro_cfg["enabled"] else "OFF"
            intro_dur = intro_cfg["duration"]
            sup_u = self.db.get_support_username()
            text = premium_card(
                emojis,
                "star",
                "Broadcast & 3D Premium UI",
                [
                    f"Support ID: <b>@{esc_html(sup_u)}</b>",
                    f"Configured 3D Emoji Slots: <b>{len(emojis)}</b>",
                    f"/start Intro Splash: <b>{intro_on}</b> ({intro_dur:g}s auto-delete + bg PFP load)",
                ],
                footer="Send any custom emoji with /getemoji to extract its numeric ID.",
            )
            if self._can(user_id, "broadcast"):
                rows.append([btn("Targeted Broadcast", callback_data="adm:broadcast_menu", style="success", emojis=emojis, icon_key="fire")])
            if self._can(user_id, "emojis"):
                rows.append([btn(f"Edit Support ID (@{sup_u})", callback_data="adm:set_support", style="success", emojis=emojis, icon_key="support")])
                rows.append([btn(f"Edit All Bot Emojis ({len(emojis)})", callback_data="adm:emojis:0", style="primary", emojis=emojis, icon_key="star")])
                rows.append([btn(f"/start Intro Emoji & Timer ({intro_dur:g}s)", callback_data="adm:intro_menu", style="primary", emojis=emojis, icon_key="crown")])

        elif cat == "logs":
            log_id = self.db.get_int("log_channel_id", 0)
            log_title = self.db.get_setting("log_channel_title", "Not Configured")
            bkp_id = self.db.get_int("backup_channel_id", 0)
            bkp_title = self.db.get_setting("backup_channel_title", "Not Configured")
            auto_m = self.db.get_int("auto_backup_mins", 0)
            logo_on = "ON" if self.db.get_int("brand_logo_enabled", 1) == 1 else "OFF"
            logo_exists = "Uploaded" if os.path.exists(config.BRAND_LOGO_PATH) else "Not Set"
            text = premium_card(
                emojis,
                "backup",
                "Logs, Receipt Logo & Memory Backup",
                [
                    f"Log Channel: <b>{esc_html(log_title)}</b> (<code>{log_id or 'OFF'}</code>)",
                    f"Backup Channel: <b>{esc_html(bkp_title)}</b> (<code>{bkp_id or 'OFF'}</code>)",
                    f"Auto-Backup Timer: <b>{f'Every {auto_m} mins' if auto_m > 0 else 'Disabled'}</b>",
                    f"Receipt Brand Logo: <b>{logo_exists}</b> | Display: <b>{logo_on}</b>",
                ],
            )
            if self._can(user_id, "log_channel"):
                rows.append([
                    btn("Set Log Channel", callback_data="adm:set_log_ch", style="primary", emojis=emojis, icon_key="bolt"),
                    btn("Receipt Brand Logo", callback_data="adm:logo_menu", style="primary", emojis=emojis, icon_key="star"),
                ])
            if self._can(user_id, "backup_channel"):
                rows.append([
                    btn("Set Backup Channel", callback_data="adm:set_bkp_ch", style="primary", emojis=emojis, icon_key="backup"),
                    btn("Auto-Backup Timer", callback_data="adm:auto_bkp", style="primary", emojis=emojis, icon_key="clock"),
                ])
                rows.append([
                    btn("Get Full Memory (.json)", callback_data="adm:get_memory", style="success", emojis=emojis, icon_key="backup"),
                    btn("Revive Memory (.json)", callback_data="adm:revive_memory", style="danger", emojis=emojis, icon_key="bolt"),
                ])

        elif cat == "owner" and self.db.is_super_owner(user_id):
            admins = self.db.list_admins()
            sup_u = self.db.get_support_username()
            text = premium_card(
                emojis,
                "crown",
                "Super Owner & Security",
                [
                    f"Super Owner ID: <code>{self.db.get_super_owner_id()}</code>",
                    f"Active Support ID: <b>@{esc_html(sup_u)}</b>",
                    f"Total Configured Admins: <b>{len(admins)}</b>",
                ],
                footer="You can also send /update directly in DM to pull GitHub updates & auto-restart.",
            )
            rows.append([btn(f"Edit Support ID (@{sup_u})", callback_data="adm:set_support", style="primary", emojis=emojis, icon_key="support")])
            rows.append([btn("Pull GitHub Update & Restart", callback_data="adm:git_update", style="success", emojis=emojis, icon_key="bolt")])
            rows.append([btn("Manage Admins & Split Powers", callback_data="adm:admins_list", style="primary", emojis=emojis, icon_key="admin")])
            rows.append([btn("Transfer Super Ownership", callback_data="adm:transfer_owner", style="danger", emojis=emojis, icon_key="crown")])
            rows.append([btn("Factory Wipe All Data", callback_data="adm:wipe_start", style="danger", emojis=emojis, icon_key="alert")])
        else:
            await self.show_admin_home(chat_id, user_id, message_id)
            return

        rows.append([btn("Back to Admin Room", callback_data="adm:home", style="danger", emojis=emojis, icon_key="admin")])
        await self._send_or_edit(chat_id, message_id, text, markup(rows))

    # ==================== ADMIN CALLBACK ROUTER ====================
    async def handle_admin_callback(
        self, cb_id: str, chat_id: int, msg_id: int, user_id: int, data: str
    ) -> bool:
        if not data.startswith("adm:"):
            return False
        if not self.db.is_admin(user_id):
            await self.api.answer_callback(cb_id, "Admin access required.", show_alert=True)
            return True

        emojis = self.db.get_emojis()
        parts = data.split(":")
        action = parts[1] if len(parts) > 1 else "home"

        if action == "home":
            self.states.pop(user_id, None)
            await self.api.answer_callback(cb_id)
            await self.show_admin_home(chat_id, user_id, msg_id)
            return True

        if action == "cat" and len(parts) >= 3:
            self.states.pop(user_id, None)
            await self.api.answer_callback(cb_id)
            await self.show_admin_category(chat_id, user_id, parts[2], msg_id)
            return True

        # ---- Service Control (Stop / Restart) ----
        if action == "svc_stop_menu" and self._can(user_id, "service_control"):
            await self.api.answer_callback(cb_id)
            text = premium_card(
                emojis,
                "alert",
                "Stop Bot Services (Maintenance)",
                ["Choose whether to broadcast the default maintenance notice or write a custom reason to all users."],
            )
            kb = markup([
                [btn("Stop with Default Message", callback_data="adm:svc_stop_default", style="danger", emojis=emojis, icon_key="alert")],
                [btn("Stop with Custom Reason", callback_data="adm:svc_stop_custom", style="primary", emojis=emojis, icon_key="support")],
                [btn("Cancel", callback_data="adm:home", style="primary")],
            ])
            await self._send_or_edit(chat_id, msg_id, text, kb)
            return True

        if action == "svc_stop_default" and self._can(user_id, "service_control"):
            await self.api.answer_callback(cb_id, "Stopping bot services...")
            await self._execute_service_stop(chat_id, user_id, msg_id, "Bot services are temporarily paused for scheduled maintenance. We will be back shortly!")
            return True

        if action == "svc_stop_custom" and self._can(user_id, "service_control"):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_stop_reason"}
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(emojis, "alert", "Custom Maintenance Notice", ["Send the maintenance reason message to broadcast to all users."]),
                markup([[btn("Cancel", callback_data="adm:home", style="danger")]]),
            )
            return True

        if action == "svc_restart" and self._can(user_id, "service_control"):
            await self.api.answer_callback(cb_id, "Restarting bot services...")
            self.db.set_setting("service_stopped", "0")
            notice = premium_card(
                emojis,
                "check",
                f"{config.BOT_NAME} Is Back Live!",
                ["Maintenance is complete. All SMM services and instant UPI deposits are now active again!"],
            )
            sent = await self._broadcast_raw(self.db.list_all_user_ids(), notice)
            await self.send_log("#BOT_SERVICES_RESTARTED", "check", self.db.get_user(user_id), [("Notified Users", str(sent))])
            await self.show_admin_home(chat_id, user_id, msg_id)
            return True

        # ---- Orders Queue, Single Order View & Log Channel Action Buttons ----
        if action == "orders" and self._can(user_id, "orders"):
            await self.api.answer_callback(cb_id)
            await self._show_pending_orders(chat_id, msg_id)
            return True

        if action == "ord_view" and len(parts) >= 3 and self._can(user_id, "orders"):
            order = self.db.get_order_by_code(parts[2])
            if not order:
                await self.api.answer_callback(cb_id, "Order not found.", show_alert=True)
                return True
            await self.api.answer_callback(cb_id)
            await self._show_single_order_admin(chat_id, msg_id, order)
            return True

        if action == "ord" and len(parts) == 4:
            if not self._can(user_id, "orders"):
                await self.api.answer_callback(cb_id, "Only Admin / Owner can update orders.", show_alert=True)
                return True
            order_code, new_status = parts[2], parts[3]
            if new_status not in ("processing", "completed", "refunded"):
                await self.api.answer_callback(cb_id, "Invalid status.")
                return True
            prev_order = self.db.get_order_by_code(order_code)
            if not prev_order:
                await self.api.answer_callback(cb_id, "Order not found.", show_alert=True)
                return True
            if prev_order["status"] in ("completed", "refunded"):
                await self.api.answer_callback(cb_id, f"Order #{order_code} is already {prev_order['status'].upper()}.", show_alert=True)
                return True
            order = self.db.update_order_status(order_code, new_status)
            if not order:
                await self.api.answer_callback(cb_id, "Order update failed.", show_alert=True)
                return True
            await self.api.answer_callback(cb_id, f"Order #{order_code} -> {new_status.upper()}")
            actor = self.db.get_user(user_id)
            actor_lbl = f"@{actor['username']}" if actor.get("username") else (actor.get("full_name") or f"Admin {user_id}")
            log_ch = self.db.get_int("log_channel_id", 0)
            is_channel_tap = log_ch != 0 and chat_id == log_ch
            await self._notify_order_status(order, user_id, skip_new_log=is_channel_tap)
            if is_channel_tap:
                # Edit the exact Log Channel order card in place with live status & remaining action buttons
                card_txt, card_kb = self._build_log_order_card(order, updated_by=actor_lbl)
                try:
                    await self.api.edit_message_text(chat_id, msg_id, card_txt, reply_markup=card_kb)
                except Exception:
                    pass
            else:
                # Also sync the Log Channel post if one exists
                log_mid = int(order.get("log_msg_id") or 0)
                if log_ch and log_mid:
                    card_txt, card_kb = self._build_log_order_card(order, updated_by=actor_lbl)
                    try:
                        await self.api.edit_message_text(log_ch, log_mid, card_txt, reply_markup=card_kb)
                    except Exception:
                        pass
                await self._show_pending_orders(chat_id, msg_id)
            return True

        if action == "refill_done" and len(parts) >= 3 and self._can(user_id, "orders"):
            order_code = parts[2]
            order = self.db.mark_order_refill_done(order_code)
            if not order:
                await self.api.answer_callback(cb_id, "Order not found.", show_alert=True)
                return True
            await self.api.answer_callback(cb_id, f"Refill marked sent for #{order_code}!")
            await self.send_log(
                "#REFILL_COMPLETED",
                "check",
                self.db.get_user(user_id),
                [
                    ("Order Code", order_code),
                    ("Customer ID", str(order["user_id"])),
                    ("Service", f"#{order['service_id']} {order['service_name'][:45]}"),
                ],
            )
            try:
                await self.api.send_message(
                    int(order["user_id"]),
                    premium_card(
                        emojis,
                        "check",
                        f"Refill Initiated for #{order_code}!",
                        [
                            f"Service: <b>{esc_html(order['service_name'])}</b>",
                            f"Target: <code>{esc_html(order['link'])}</code>",
                            "Our fulfillment team has triggered your refill. Drops will recover shortly!",
                        ],
                    ),
                )
            except Exception:
                pass
            log_ch = self.db.get_int("log_channel_id", 0)
            is_ch_tap = log_ch != 0 and chat_id == log_ch
            kb_done = None if is_ch_tap else markup([[btn("Admin Room", callback_data="adm:home", style="primary")]])
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(emojis, "check", f"Refill Completed — #{order_code}", [f"Customer <code>{order['user_id']}</code> has been notified."]),
                kb_done,
            )
            return True

        # ---- Catalog Sync, Per-App Margins, Pin/Hide & Pricing ----
        if action == "sync" and self._can(user_id, "catalog"):
            await self.api.answer_callback(cb_id, "Syncing SMMVault catalog...")
            try:
                services = await fetch_smmvault_services()
                count = self.db.replace_services(services)
                app_counts = self.db.get_app_counts()
                await self.send_log(
                    "#CATALOG_SYNCED",
                    "bolt",
                    self.db.get_user(user_id),
                    [("Synced Packages", str(count)), ("Apps Categorized", str(len(app_counts)))],
                )
                text = premium_card(
                    emojis,
                    "check",
                    "Read-Only Catalog Synced",
                    [
                        f"Imported <b>{count}</b> services from <code>smmvault.in</code>.",
                        f"Auto-classified into <b>{len(app_counts)}</b> social app folders.",
                        f"Active Global Margin: <b>+{self.db.get_margin_percent():g}%</b>",
                    ],
                )
            except Exception as exc:
                text = premium_card(emojis, "cross", "Catalog Sync Failed", [f"Error: <code>{esc_html(exc)}</code>"])
            await self._send_or_edit(chat_id, msg_id, text, markup([[btn("Back", callback_data="adm:cat:orders", style="primary")]]))
            return True

        if action == "app_margins" and self._can(user_id, "catalog"):
            await self.api.answer_callback(cb_id)
            await self._show_app_margins(chat_id, msg_id)
            return True

        if action == "app_margin_set" and len(parts) >= 3 and self._can(user_id, "catalog"):
            app_key = parts[2]
            app_label, _ = get_app_meta(app_key)
            cur_eff = self.db.get_effective_margin(app_key)
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_app_margin", "app_key": app_key}
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "chart",
                    f"Set Margin for {app_label}",
                    [
                        f"Current Effective Margin: <b>+{cur_eff:g}%</b>",
                        f"Send a custom percentage for <b>{esc_html(app_label)}</b> (e.g. <code>25</code> or <code>45</code>).",
                        "Send <code>reset</code> to revert back to the Global Margin.",
                    ],
                ),
                markup([[btn("Cancel", callback_data="adm:app_margins", style="danger")]]),
            )
            return True

        if action == "pin_hide" and self._can(user_id, "catalog"):
            await self.api.answer_callback(cb_id)
            await self._show_pin_hide_menu(chat_id, msg_id)
            return True

        if action == "hide_apps" and self._can(user_id, "catalog"):
            await self.api.answer_callback(cb_id)
            await self._show_hide_apps_menu(chat_id, msg_id)
            return True

        if action == "hide_app" and len(parts) >= 3 and self._can(user_id, "catalog"):
            await self.api.answer_callback(cb_id)
            await self._show_hide_sub_menu(chat_id, msg_id, parts[2])
            return True

        if action == "hide_sub" and len(parts) >= 5 and self._can(user_id, "catalog"):
            await self.api.answer_callback(cb_id)
            page = int(parts[4]) if parts[4].isdigit() else 0
            await self._show_hide_services_page(chat_id, msg_id, parts[2], parts[3], page)
            return True

        if action == "hide_tog" and len(parts) >= 6 and parts[2].isdigit() and self._can(user_id, "catalog"):
            sid = int(parts[2])
            app_k, sub_k = parts[3], parts[4]
            page = int(parts[5]) if parts[5].isdigit() else 0
            is_hid = self.db.toggle_hidden_service(sid)
            svc = self.db.get_service(sid)
            sname = (svc["name"][:40] if svc else f"#{sid}")
            await self.api.answer_callback(cb_id, f"{'🚫 Hidden' if is_hid else '✅ Unhidden'} #{sid} from users!")
            await self.send_log("#SERVICE_VISIBILITY", "alert", self.db.get_user(user_id), [("Service", f"#{sid} {sname}"), ("Action", "Hidden" if is_hid else "Unhidden")])
            await self._show_hide_services_page(chat_id, msg_id, app_k, sub_k, page)
            return True

        if action == "hide_list" and self._can(user_id, "catalog"):
            await self.api.answer_callback(cb_id)
            page = int(parts[2]) if len(parts) >= 3 and parts[2].isdigit() else 0
            await self._show_hidden_list_page(chat_id, msg_id, page)
            return True

        if action == "hide_unhide" and len(parts) >= 3 and parts[2].isdigit() and self._can(user_id, "catalog"):
            sid = int(parts[2])
            page = int(parts[3]) if len(parts) >= 4 and parts[3].isdigit() else 0
            self.db.set_hidden_service(sid, False)
            svc = self.db.get_service(sid)
            sname = (svc["name"][:40] if svc else f"#{sid}")
            await self.api.answer_callback(cb_id, f"✅ Unhidden #{sid} — visible to users again!")
            await self.send_log("#SERVICE_VISIBILITY", "check", self.db.get_user(user_id), [("Service", f"#{sid} {sname}"), ("Action", "Unhidden")])
            await self._show_hidden_list_page(chat_id, msg_id, page)
            return True

        if action == "hide_search" and self._can(user_id, "catalog"):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_hide_search"}
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "alert",
                    "Search Service to Hide / Unhide",
                    [
                        "Send any <b>Service Name keyword</b> or <b>Service ID</b>:",
                        "• Example: <code>Telegram Post Views</code>",
                        "• Example: <code>Superinsta</code> or <code>12624</code>",
                    ],
                    footer="Tap any search result to instantly hide or unhide it from users!",
                ),
                markup([[btn("Cancel", callback_data="adm:pin_hide", style="danger")]]),
            )
            return True

        if action == "hide_search_tog" and len(parts) >= 3 and parts[2].isdigit() and self._can(user_id, "catalog"):
            sid = int(parts[2])
            is_hid = self.db.toggle_hidden_service(sid)
            svc = self.db.get_service(sid)
            sname = (svc["name"][:40] if svc else f"#{sid}")
            await self.api.answer_callback(cb_id, f"{'🚫 Hidden' if is_hid else '✅ Unhidden'} #{sid}!")
            await self.send_log("#SERVICE_VISIBILITY", "alert", self.db.get_user(user_id), [("Service", f"#{sid} {sname}"), ("Action", "Hidden" if is_hid else "Unhidden")])
            last_q = str(getattr(self, "_last_hide_search_by_admin", {}).get(user_id, "")).strip()
            if last_q:
                await self._show_hide_search_results(chat_id, msg_id, last_q)
            else:
                await self._show_pin_hide_menu(chat_id, msg_id)
            return True

        if action == "quick_hide" and len(parts) >= 5 and parts[2].isdigit() and self._can(user_id, "catalog"):
            sid = int(parts[2])
            app_k, sub_k = parts[3], parts[4]
            is_hid = self.db.toggle_hidden_service(sid)
            svc = self.db.get_service(sid)
            sname = (svc["name"][:40] if svc else f"#{sid}")
            await self.api.answer_callback(cb_id, f"{'🚫 Service hidden from all users!' if is_hid else '✅ Service visible to users again!'}", show_alert=True)
            await self.send_log("#SERVICE_VISIBILITY", "alert", self.db.get_user(user_id), [("Service", f"#{sid} {sname}"), ("Action", "Hidden" if is_hid else "Unhidden")])
            await self.show_service_detail(chat_id, user_id, sid, app_k, sub_k, msg_id)
            return True

        if action in ("pin_prompt", "hide_prompt") and self._can(user_id, "catalog"):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": f"adm_{action}"}
            is_pin = action == "pin_prompt"
            title = "Pin / Unpin Best Seller" if is_pin else "Hide / Unhide by Service ID(s)"
            desc = (
                "Send a numeric <b>Service ID</b> (e.g. <code>1042</code>) to toggle it in the <b>Best Sellers</b> menu."
                if is_pin
                else "Send one or multiple <b>Service IDs</b> (space/comma separated) to hide or unhide them from users:\n• Single: <code>12624</code>\n• Multiple: <code>12624 12928 1042</code>"
            )
            await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "star" if is_pin else "alert", title, [desc]), markup([[btn("Cancel", callback_data="adm:pin_hide", style="danger")]]))
            return True

        if action in ("set_margin", "set_wait", "set_mult") and self._can(user_id, "catalog"):
            await self.api.answer_callback(cb_id)
            prompts = {
                "set_margin": ("Set Global Profit Margin %", f"Current: <b>+{self.db.get_margin_percent():g}%</b>. Send new number (e.g. <code>35</code>)."),
                "set_wait": ("Set Order Waiting Period", f"Current: <b>{esc_html(self.db.get_waiting_period())}</b>. Send new text (e.g. <code>4-5 Hours</code>)."),
                "set_mult": ("Set Currency Multiplier", f"Current: <b>{self.db.get_currency_multiplier():g}x</b>. Send <code>1</code> if provider is INR or <code>85</code> if USD."),
            }
            self.states[user_id] = {"step": f"adm_{action}"}
            title, desc = prompts[action]
            await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "chart", title, [desc]), markup([[btn("Cancel", callback_data="adm:cat:orders", style="danger")]]))
            return True

        # ---- Economy: Coin Rate, Packs, Credit, Pending UPI, Stats & Daily Report ----
        if action == "coin_settings" and self._can(user_id, "coins_economy"):
            await self.api.answer_callback(cb_id)
            await self._show_coin_settings(chat_id, msg_id)
            return True

        if action == "toggle_fair_reval" and self._can(user_id, "coins_economy"):
            new_val = "0" if self.db.is_fair_revalue_enabled() else "1"
            self.db.set_setting("fair_revalue_wallets", new_val)
            await self.api.answer_callback(cb_id, f"Fair Wallet Auto-Revalue {'ENABLED' if new_val == '1' else 'DISABLED'}")
            await self._show_coin_settings(chat_id, msg_id)
            return True

        if action == "notify_reval" and self._can(user_id, "coins_economy"):
            cache = getattr(self, "_last_reval_by_admin", {})
            summary = cache.pop(user_id, None)
            if not summary or not summary.get("affected_users"):
                await self.api.answer_callback(cb_id, "No recent revaluation batch to notify.", show_alert=True)
                return True
            await self.api.answer_callback(cb_id, f"Notifying {len(summary['affected_users'])} users...")
            cn = self.db.get_coin_name()
            old_r100 = round(100 * summary["old_rate"], 2)
            new_r100 = round(100 * summary["new_rate"], 2)
            direction_note = (
                f"{cn} price increased — your {cn} count adjusted down, while your exact ₹ value stays 100% same."
                if summary["direction"] == "price_up"
                else f"{cn} price decreased — your {cn} count adjusted up, so your exact ₹ value stays 100% same."
            )
            sent = 0
            for uid, old_b, new_b in summary["affected_users"]:
                inr_val = round(old_b / summary["old_rate"], 2)
                try:
                    await self.api.send_message(
                        uid,
                        premium_card(
                            emojis,
                            "wallet",
                            f"Fair Wallet Auto-Adjusted ({cn})",
                            [
                                f"Rate Updated: <b>₹100 = {self.db.fmt_coins(old_r100)}</b> → <b>₹100 = {self.db.fmt_coins(new_r100)}</b>",
                                f"Your Wallet: <b>{self.db.fmt_coins(old_b)}</b> → <b>{self.db.fmt_coins(new_b)}</b>",
                                f"Protected Value: <b>₹{inr_val:.2f}</b> (100% Unchanged)",
                                "",
                                direction_note,
                            ],
                        ),
                    )
                    sent += 1
                    await asyncio.sleep(0.04)
                except Exception:
                    pass
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(emojis, "check", "Revaluation Notice Sent", [f"Notified <b>{sent}/{len(summary['affected_users'])}</b> users about their fair wallet adjustment."]),
                markup([[btn("Credit Settings", callback_data="adm:coin_settings", style="primary"), btn("Admin Room", callback_data="adm:home", style="primary")]]),
            )
            return True

        if action == "set_coin_rate" and self._can(user_id, "coins_economy"):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_coin_rate"}
            cn = self.db.get_coin_name()
            cur_rate = self.db.get_coins_per_inr()
            fair_on = self.db.is_fair_revalue_enabled()
            fair_hint = (
                f"Fair Auto-Revalue: <b>ON ✅</b> — All existing user wallets will automatically re-scale to keep exact ₹ value (price ↑ → fewer {cn}, price ↓ → more {cn})."
                if fair_on
                else "Fair Auto-Revalue: <b>OFF</b> — Existing user wallet balances will remain unchanged."
            )
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "fire",
                    f"Set {cn} Exchange Rate",
                    [
                        f"Current Rate: <b>₹100 = {self.db.fmt_coins(round(100 * cur_rate, 2))}</b> ({config.fmt_num(cur_rate)}/₹)",
                        fair_hint,
                        "",
                        f"Send either <code>INR {cn.upper()}</code> OR a single number for {cn} per ₹1:",
                        f"• <code>100 10000</code> (price up → ₹100 = 10,000 {cn})",
                        f"• <code>100 13000</code> (default → ₹100 = 13,000 {cn})",
                        f"• <code>100 20000</code> (price down → ₹100 = 20,000 {cn})",
                    ],
                    footer="All deposit packs, catalog prices, order charges & wallets update fairly in one step!",
                ),
                markup([[btn("Cancel", callback_data="adm:coin_settings", style="danger")]]),
            )
            return True

        if action == "set_dep_packs" and self._can(user_id, "coins_economy"):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_dep_packs"}
            cur_packs = " ".join(str(p) for p in self.db.get_deposit_packs())
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "wallet",
                    "Edit Deposit Pack Amounts (₹)",
                    [
                        f"Current Packs: <code>{cur_packs}</code>",
                        "Send space or comma-separated INR amounts (each >= Min Deposit):",
                        "Example: <code>20 50 100 250 500 1000</code>",
                    ],
                    footer="Each pack button automatically shows the exact live Coins for that INR amount.",
                ),
                markup([[btn("Cancel", callback_data="adm:coin_settings", style="danger")]]),
            )
            return True

        if action == "set_coin_name" and self._can(user_id, "coins_economy"):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_coin_name"}
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "star",
                    "Rename Currency Label",
                    [
                        f"Current Label: <b>{esc_html(self.db.get_coin_name())}</b>",
                        "Send a short label (e.g. <code>Coins</code>, <code>Credits</code>, or <code>Points</code>).",
                    ],
                ),
                markup([[btn("Cancel", callback_data="adm:coin_settings", style="danger")]]),
            )
            return True

        if action == "credit_menu" and self._can(user_id, "wallet"):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_credit"}
            cn = self.db.get_coin_name()
            text = premium_card(
                emojis,
                "wallet",
                f"Add / Cut User {cn}",
                [
                    f"Send: <code>USER_ID_OR_USERNAME {cn.upper()}_AMOUNT</code>",
                    "Examples:",
                    f"• Add 13,000 {cn}: <code>123456789 13000</code>",
                    f"• Cut 500 {cn}: <code>@username -500</code>",
                ],
                footer=f"Live Rate: ₹100 = {self.db.fmt_coins(self.db.inr_to_coins(100))}",
            )
            await self._send_or_edit(chat_id, msg_id, text, markup([[btn("Cancel", callback_data="adm:cat:economy", style="danger")]]))
            return True

        if action == "pending_upi" and self._can(user_id, "wallet"):
            await self.api.answer_callback(cb_id)
            await self._show_pending_upi(chat_id, msg_id)
            return True

        if action in ("upi_ok", "upi_cancel") and len(parts) >= 3 and self._can(user_id, "wallet"):
            oid = parts[2]
            if action == "upi_ok":
                await self.api.answer_callback(cb_id, "Approving UPI payment...")
                await self.finalize_paid_deposit(oid, f"MANUAL_ADMIN_{user_id}", "Manual Approval")
            else:
                self.db.mark_deposit_status(oid, "cancelled")
                await self.api.answer_callback(cb_id, "Deposit cancelled.")
            await self._show_pending_upi(chat_id, msg_id)
            return True

        if action == "stats" and self._can(user_id, "wallet"):
            await self.api.answer_callback(cb_id)
            s = self.db.get_admin_stats()
            d = self.db.get_daily_report_stats()
            text = premium_card(
                emojis,
                "chart",
                f"Revenue & Profit Analytics ({d['date']})",
                [
                    f"Today New Users: <b>{d['new_users']}</b> | Total: <b>{s['users']}</b>",
                    f"Today UPI Deposits: <b>₹{d['deposits_inr']:.2f}</b> ({d['deposits_count']} txns)",
                    f"All-Time UPI Deposits: <b>₹{s['deposits_all']:.2f}</b> ({s['deposits_all_count']} txns)",
                    f"Today Orders: <b>{d['orders_total']}</b> (Completed: <b>{d['orders_completed']}</b>)",
                    f"Today Profit: <b>₹{d['profit']:.2f}</b> | All-Time Profit: <b>₹{s['profit']:.2f}</b>",
                    f"Users Wallet Liability: <b>{self.db.fmt_coins(s['wallets_total'])}</b> (~₹{s['wallets_total_inr']:.2f})",
                    f"Live Credit Rate: <b>₹100 = {self.db.fmt_coins(self.db.inr_to_coins(100))}</b>",
                ],
                footer="Auto Daily Profit Report posts to your Log Channel at 11:59 PM IST.",
            )
            kb = markup([
                [btn("Send Today's Report to Log Channel", callback_data="adm:send_daily_report", style="success", emojis=emojis, icon_key="bolt")],
                [btn("Back", callback_data="adm:cat:economy", style="primary")],
            ])
            await self._send_or_edit(chat_id, msg_id, text, kb)
            return True

        if action == "send_daily_report" and self._can(user_id, "wallet"):
            ok = await self.send_daily_profit_report(force=True)
            await self.api.answer_callback(
                cb_id,
                "Daily Profit Report posted to Log Channel!" if ok else "Configure Log Channel first (Logs & Backup).",
                show_alert=not ok,
            )
            return True

        # ---- Promos ----
        if action == "promos" and self._can(user_id, "promos"):
            await self.api.answer_callback(cb_id)
            await self._show_promos_menu(chat_id, msg_id)
            return True

        if action == "promo_new" and self._can(user_id, "promos"):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_promo_new"}
            cn = self.db.get_coin_name()
            text = premium_card(
                emojis,
                "gift",
                "Create Promo / Gift Code",
                [
                    f"Send: <code>CODE {cn.upper()}_AMOUNT MAX_USES</code>",
                    "Example: <code>DIWALI500 500 100</code>",
                ],
            )
            await self._send_or_edit(chat_id, msg_id, text, markup([[btn("Cancel", callback_data="adm:promos", style="danger")]]))
            return True

        if action == "promo_del" and len(parts) >= 3 and self._can(user_id, "promos"):
            self.db.delete_promo(parts[2])
            await self.api.answer_callback(cb_id, f"Deleted promo {parts[2]}")
            await self._show_promos_menu(chat_id, msg_id)
            return True

        if action == "promo_cast" and len(parts) >= 3 and self._can(user_id, "promos"):
            code = parts[2]
            promo = self.db.get_promo(code)
            if not promo:
                await self.api.answer_callback(cb_id, "Promo not found.", show_alert=True)
                return True
            await self.api.answer_callback(cb_id, "Broadcasting promo...")
            bot_uname = await self.api.get_bot_username()
            deep_url = f"https://t.me/{bot_uname}?start=redeem_{code}" if bot_uname else None
            msg_txt = premium_card(
                emojis,
                "gift",
                "Exclusive Gift Code Drop!",
                [
                    f"Code: <code>{esc_html(code)}</code>",
                    f"Instant Reward: <b>+{self.db.fmt_coins(promo['amount'])}</b>",
                    f"Remaining Claims: <b>{int(promo['max_uses']) - int(promo['current_uses'])}/{promo['max_uses']}</b>",
                ],
                footer="Tap the button below for 1-click instant credit!",
            )
            kb = markup([[btn("REDEEM CODE NOW", url=deep_url, style="success", emojis=emojis, icon_key="gift")]]) if deep_url else None
            sent = await self._broadcast_raw(self.db.list_all_user_ids(), msg_txt, kb)
            await self.send_log("#PROMO_BROADCAST", "gift", self.db.get_user(user_id), [("Code", code), ("Reward", self.db.fmt_coins(promo["amount"])), ("Delivered", str(sent))])
            await self._show_promos_menu(chat_id, msg_id, notice=f"Promo {code} broadcasted to {sent} users!")
            return True

        # ---- Deposit Bonus Tiers ----
        if action == "dep_tiers" and self._can(user_id, "deposit_tiers"):
            await self.api.answer_callback(cb_id)
            await self._show_dep_tiers_menu(chat_id, msg_id)
            return True

        if action == "dep_tier_add" and self._can(user_id, "deposit_tiers"):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_dep_tier_add"}
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "star",
                    "Add / Update Deposit Bonus Tier",
                    [
                        "Send: <code>MIN_INR BONUS_PERCENT</code>",
                        "Examples:",
                        "• <code>500 5</code> (₹500+ deposit gets +5% extra Coins)",
                        "• <code>1000 10</code> (₹1,000+ deposit gets +10% extra Coins)",
                        "• <code>2500 15</code> (₹2,500+ deposit gets +15% extra Coins)",
                    ],
                ),
                markup([[btn("Cancel", callback_data="adm:dep_tiers", style="danger")]]),
            )
            return True

        if action == "dep_tier_del" and len(parts) >= 3 and self._can(user_id, "deposit_tiers"):
            try:
                self.db.remove_deposit_bonus_tier(float(parts[2]))
            except Exception:
                pass
            await self.api.answer_callback(cb_id, "Deposit bonus tier removed.")
            await self._show_dep_tiers_menu(chat_id, msg_id)
            return True

        if action == "dep_tier_clear" and self._can(user_id, "deposit_tiers"):
            self.db.clear_deposit_bonus_tiers()
            await self.api.answer_callback(cb_id, "All deposit bonus tiers cleared.")
            await self._show_dep_tiers_menu(chat_id, msg_id)
            return True

        # ---- 1-Click Flash Sale / Festival Offer (2 Modes + Custom Heading + Auto-Broadcast) ----
        if action == "flash_menu" and self._can(user_id, "flash_offers"):
            await self.api.answer_callback(cb_id)
            await self._show_flash_menu(chat_id, msg_id)
            return True

        if action == "flash_off" and self._can(user_id, "flash_offers"):
            self.db.set_flash_offer("off", 0.0, "")
            await self.api.answer_callback(cb_id, "Flash Sale / Festival Offer turned OFF.")
            await self.send_log("#FLASH_OFFER_ENDED", "alert", self.db.get_user(user_id), [("Status", "Disabled")])
            await self._show_flash_menu(chat_id, msg_id)
            return True

        if action in ("flash_setup_deposit", "flash_setup_discount") and self._can(user_id, "flash_offers"):
            await self.api.answer_callback(cb_id)
            mode = "deposit_bonus" if action == "flash_setup_deposit" else "order_discount"
            self.states[user_id] = {"step": "adm_flash_pct", "mode": mode}
            title = "Setup Extra % Bonus on UPI Deposits" if mode == "deposit_bonus" else "Setup Flat % Discount on Orders"
            hint = (
                "Enter the extra bonus % to award on all UPI deposits (1 to 100).\nExample: <code>10</code> for +10% Extra Bonus Coins."
                if mode == "deposit_bonus"
                else "Enter the flat discount % on all SMM orders (1 to 50).\nExample: <code>15</code> for Flat 15% OFF."
            )
            await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "bolt", f"{title} — Step 1/2", [hint]), markup([[btn("Cancel", callback_data="adm:flash_menu", style="danger")]]))
            return True

        if action == "flash_skip_heading" and self._can(user_id, "flash_offers"):
            st = self.states.get(user_id)
            if not st or st.get("step") != "adm_flash_heading":
                await self.api.answer_callback(cb_id, "Session expired.", show_alert=True)
                return True
            await self.api.answer_callback(cb_id, "Applying generic Limited-Time Offer & broadcasting...")
            mode = str(st["mode"])
            pct = float(st["percent"])
            self.states.pop(user_id, None)
            await self._apply_and_broadcast_flash_offer(chat_id, msg_id, user_id, mode, pct, "")
            return True

        # ---- Daily Check-In Streak Settings ----
        if action == "checkin_menu" and self._can(user_id, "checkin"):
            await self.api.answer_callback(cb_id)
            await self._show_checkin_menu(chat_id, msg_id)
            return True

        if action == "checkin_toggle" and self._can(user_id, "checkin"):
            cur = self.db.get_int("checkin_enabled", 1)
            self.db.set_setting("checkin_enabled", "0" if cur == 1 else "1")
            await self.api.answer_callback(cb_id, "Daily Check-In toggled.")
            await self._show_checkin_menu(chat_id, msg_id)
            return True

        if action in ("checkin_base", "checkin_step", "checkin_max") and self._can(user_id, "checkin"):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": f"adm_{action}"}
            cn = self.db.get_coin_name()
            prompts_c = {
                "checkin_base": (f"Set Day 1 Check-In {cn}", f"Enter free {cn} given on Day 1 check-in (e.g. <code>25</code> or <code>50</code>)."),
                "checkin_step": (f"Set Daily Streak Increment ({cn})", f"Extra {cn} added for each consecutive day (e.g. <code>10</code> -> Day 1: 25, Day 2: 35, Day 3: 45)."),
                "checkin_max": ("Set Max Streak Cap (Days)", "Maximum streak days before reward caps (1 to 30, e.g. <code>7</code>)."),
            }
            t_c, d_c = prompts_c[action]
            await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "gift", t_c, [d_c]), markup([[btn("Cancel", callback_data="adm:checkin_menu", style="danger")]]))
            return True

        # ---- Coin Transfer Fee Settings ----
        if action == "transfer_menu" and self._can(user_id, "transfers"):
            await self.api.answer_callback(cb_id)
            await self._show_transfer_menu(chat_id, msg_id)
            return True

        if action == "transfer_toggle" and self._can(user_id, "transfers"):
            cur = self.db.get_int("transfer_enabled", 1)
            self.db.set_setting("transfer_enabled", "0" if cur == 1 else "1")
            await self.api.answer_callback(cb_id, "User-to-User Transfer toggled.")
            await self._show_transfer_menu(chat_id, msg_id)
            return True

        if action in ("transfer_fee", "transfer_min") and self._can(user_id, "transfers"):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": f"adm_{action}"}
            cn = self.db.get_coin_name()
            if action == "transfer_fee":
                t_t, d_t = "Set Coin Transfer Fee (%)", "Enter transfer fee percentage (0 to 50).\nExample: <code>2</code> for 2% fee, or <code>0</code> for Free transfers."
            else:
                t_t, d_t = f"Set Minimum Transfer ({cn})", f"Enter minimum {cn} required per user-to-user transfer (e.g. <code>100</code>)."
            await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "wallet", t_t, [d_t]), markup([[btn("Cancel", callback_data="adm:transfer_menu", style="danger")]]))
            return True

        if action == "toggle_user_gift" and self._can(user_id, "promos"):
            cur = self.db.get_int("user_gift_buy_enabled", 1)
            self.db.set_setting("user_gift_buy_enabled", "0" if cur == 1 else "1")
            await self.api.answer_callback(cb_id, "User Gift Code buying toggled.")
            await self._show_promos_menu(chat_id, msg_id)
            return True

        # ---- Referral Diamonds & Exclusive Diamond Store ----
        if action == "ref_settings" and self._can(user_id, "referral"):
            await self.api.answer_callback(cb_id)
            await self._show_ref_settings(chat_id, msg_id)
            return True

        if action == "ref_toggle" and self._can(user_id, "referral"):
            cur = self.db.get_int("referral_enabled", 1)
            self.db.set_setting("referral_enabled", "0" if cur == 1 else "1")
            await self.api.answer_callback(cb_id, "Referral status toggled.")
            await self._show_ref_settings(chat_id, msg_id)
            return True

        if action in ("ref_diamonds", "ref_vip", "ref_disc", "dep_target", "dep_disc") and self._can(user_id, "referral"):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": f"adm_{action}"}
            prompts = {
                "ref_diamonds": ("Set 💎 Diamonds Per Verified Referral", "Send exact <b>💎 Diamonds</b> rewarded per verified referral (decimals supported!).\nExamples: <code>0.5</code>, <code>1</code>, <code>2</code>, <code>5</code>\nNote: Referrals give FREE Diamonds usable ONLY in your Diamond Store!"),
                "ref_vip": ("Set VIP Referral Limit", "How many verified referrals unlock the VIP Referral Discount?\nExample: <code>10</code>"),
                "ref_disc": ("Set VIP Referral Discount %", "Enter automatic order discount % unlocked once a user hits the VIP Referral Limit (0 to 50).\nExample: <code>5</code> for 5% OFF."),
                "dep_target": ("Set Reseller Deposit Target ₹", "Total UPI deposits (₹) needed to unlock the Reseller Deposit Discount.\nExample: <code>1000</code>"),
                "dep_disc": ("Set Reseller Deposit Discount %", "Enter automatic order discount % unlocked at the Reseller Deposit Target (0 to 50).\nExample: <code>8</code> for 8% OFF."),
            }
            title, lbl = prompts[action]
            await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "crown", title, [lbl]), markup([[btn("Cancel", callback_data="adm:ref_settings", style="danger")]]))
            return True

        if action == "dstore_list" and self._can(user_id, "diamond_store"):
            await self.api.answer_callback(cb_id)
            await self._show_diamond_store_admin(chat_id, msg_id)
            return True

        if action == "dstore_add" and self._can(user_id, "diamond_store"):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_dstore_add"}
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "star",
                    "Add Diamond-Only Service 💎",
                    [
                        "Send: <code>SERVICE_ID QUANTITY DIAMOND_PRICE</code>",
                        "Examples:",
                        "• <code>101 100 5</code> (Service #101 · 100 qty for 5 💎)",
                        "• <code>401 50 3</code> (Service #401 · 50 qty for 3 💎)",
                        "",
                        "You can also append a custom label after the 3rd value:",
                        "<code>101 100 5 IG Real Followers Pack</code>",
                    ],
                ),
                markup([[btn("Cancel", callback_data="adm:dstore_list", style="danger")]]),
            )
            return True

        if action == "dstore_edit" and len(parts) >= 3 and parts[2].isdigit() and self._can(user_id, "diamond_store"):
            ds = self.db.get_diamond_service(int(parts[2]))
            if not ds:
                await self.api.answer_callback(cb_id, "Diamond service not found.", show_alert=True)
                return True
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_dstore_edit", "ds_id": int(parts[2])}
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "star",
                    f"Edit Diamond Service #{ds['id']}",
                    [
                        f"Service: <b>{esc_html(ds['title'])}</b>",
                        f"Current: <b>{ds['quantity']:,} qty</b> for <b>{self.db.fmt_diamonds(ds['diamond_price'])}</b>",
                        "Send new <code>QUANTITY DIAMOND_PRICE</code> (e.g. <code>200 8</code>):",
                    ],
                ),
                markup([[btn("Cancel", callback_data="adm:dstore_list", style="danger")]]),
            )
            return True

        if action == "dstore_del" and len(parts) >= 3 and parts[2].isdigit() and self._can(user_id, "diamond_store"):
            self.db.delete_diamond_service(int(parts[2]))
            await self.api.answer_callback(cb_id, "Removed from Diamond Store.")
            await self._show_diamond_store_admin(chat_id, msg_id)
            return True

        if action == "diamond_credit" and (self._can(user_id, "diamond_store") or self._can(user_id, "referral")):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_diamond_credit"}
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "crown",
                    "Add / Deduct User 💎 Diamonds",
                    [
                        "Send: <code>USER_ID_OR_USERNAME DIAMONDS_DELTA</code>",
                        "• Add: <code>123456 10</code> (+10 💎)",
                        "• Cut: <code>@username -5</code> (-5 💎)",
                    ],
                ),
                markup([[btn("Cancel", callback_data="adm:dstore_list" if self._can(user_id, "diamond_store") else "adm:ref_settings", style="danger")]]),
            )
            return True

        if action == "welcome_settings" and self._can(user_id, "referral"):
            await self.api.answer_callback(cb_id)
            await self._show_welcome_settings(chat_id, msg_id)
            return True

        if action == "welcome_toggle" and self._can(user_id, "referral"):
            cur = self.db.get_int("bonus_enabled", 0)
            self.db.set_setting("bonus_enabled", "0" if cur == 1 else "1")
            await self.api.answer_callback(cb_id, "Welcome gift toggled.")
            await self._show_welcome_settings(chat_id, msg_id)
            return True

        if action == "welcome_amt" and self._can(user_id, "referral"):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_welcome_amt"}
            cn = self.db.get_coin_name()
            await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "star", f"Set Welcome Gift ({cn})", [f"Send welcome bonus <b>{cn}</b> for new verified users (e.g. <code>250</code>)."]), markup([[btn("Cancel", callback_data="adm:welcome_settings", style="danger")]]))
            return True

        # ---- Users & F-Sub ----
        if action in ("user_lookup", "ban_prompt") and self._can(user_id, "users"):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": f"adm_{action}"}
            title = "User Profile Lookup" if action == "user_lookup" else "Ban / Unban User"
            await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "user", title, ["Send User Telegram ID or <code>@username</code>."]), markup([[btn("Cancel", callback_data="adm:cat:users", style="danger")]]))
            return True

        if action == "toggle_ban" and len(parts) >= 3 and self._can(user_id, "users"):
            target_id = int(parts[2])
            if self.db.is_super_owner(target_id):
                await self.api.answer_callback(cb_id, "Cannot ban Super Owner.", show_alert=True)
                return True
            state = self.db.toggle_ban(target_id)
            await self.api.answer_callback(cb_id, "User Banned" if state == 1 else "User Unbanned")
            await self.send_log("#USER_BANNED" if state == 1 else "#USER_UNBANNED", "alert", self.db.get_user(user_id), [("Target ID", str(target_id))])
            await self._show_user_lookup_card(chat_id, msg_id, target_id)
            return True

        if action == "export_users" and self._can(user_id, "users"):
            await self.api.answer_callback(cb_id, "Generating user list...")
            users = self.db.list_all_users()
            lines = [f"=== {config.BOT_NAME} USERS EXPORT ({config.full_date_ist()}) | TOTAL: {len(users)} ===", ""]
            for idx, u in enumerate(users, 1):
                lines.append(
                    f"{idx}. ID: {u['user_id']} | @{u['username'] or 'none'} | {u['full_name']} | Wallet: {self.db.fmt_coins(u['balance'])} | Paid UPI: Rs.{u['total_paid_inr']:.2f} | Orders: {u['orders_count']} | Refs: {u['referrals']}"
                )
            await self.api.send_document_bytes(
                chat_id,
                "\n".join(lines).encode("utf-8"),
                f"users_{config.now_ist().strftime('%Y%m%d_%H%M')}.txt",
                caption=quote(f"Exported <b>{len(users)}</b> registered users."),
                mime_type="text/plain",
            )
            return True

        if action == "fsub" and self._can(user_id, "fsub"):
            await self.api.answer_callback(cb_id)
            await self._show_fsub_manager(chat_id, msg_id)
            return True

        if action == "fsub_add" and self._can(user_id, "fsub"):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_fsub_add"}
            text = premium_card(
                emojis,
                "bolt",
                "Add Force-Subscribe Target",
                [
                    "Make sure this bot is an <b>Admin</b> (with <b>Invite Users</b> permission) in the Channel/Group first!",
                    "<b>Supports Public, Private & Request-to-Join links!</b>",
                    "",
                    "Then either:",
                    "1. <b>Forward a message</b> from the channel here, OR",
                    "2. Send <code>@username</code>, OR",
                    "3. For Private / Request-to-Join link, send:",
                    "   <code>-1001234567890 https://t.me/+requestInviteLink</code>",
                ],
            )
            await self._send_or_edit(chat_id, msg_id, text, markup([[btn("Cancel", callback_data="adm:fsub", style="danger")]]))
            return True

        if action == "fsub_del" and len(parts) >= 3 and self._can(user_id, "fsub"):
            self.db.remove_fsub_target(int(parts[2]))
            await self.api.answer_callback(cb_id, "Removed F-Sub target.")
            await self._show_fsub_manager(chat_id, msg_id)
            return True

        # ---- Broadcast & 3D Emojis ----
        if action == "broadcast_menu" and self._can(user_id, "broadcast"):
            await self.api.answer_callback(cb_id)
            text = premium_card(
                emojis,
                "fire",
                "Targeted Broadcast Center",
                ["Choose your audience below. You can send text or a photo with caption."],
            )
            kb = markup([
                [btn("All Users", callback_data="adm:bcast_aud:all", style="success", emojis=emojis, icon_key="fire")],
                [
                    btn("Specific Users Only", callback_data="adm:bcast_aud:only", style="primary", emojis=emojis, icon_key="user"),
                    btn("All EXCEPT Specific", callback_data="adm:bcast_aud:except", style="danger", emojis=emojis, icon_key="alert"),
                ],
                [btn("Back", callback_data="adm:cat:ui", style="danger")],
            ])
            await self._send_or_edit(chat_id, msg_id, text, kb)
            return True

        if action == "bcast_aud" and len(parts) >= 3 and self._can(user_id, "broadcast"):
            aud = parts[2]
            await self.api.answer_callback(cb_id)
            if aud == "all":
                await self._ask_broadcast_style(chat_id, msg_id, user_id, aud, [])
            else:
                self.states[user_id] = {"step": "adm_bcast_ids", "audience": aud}
                await self._send_or_edit(
                    chat_id,
                    msg_id,
                    premium_card(emojis, "user", "Enter Target User IDs", ["Send comma or space-separated Telegram IDs (e.g. <code>12345 67890</code>)."]),
                    markup([[btn("Cancel", callback_data="adm:broadcast_menu", style="danger")]]),
                )
            return True

        if action == "bcast_style" and len(parts) >= 3 and self._can(user_id, "broadcast"):
            style_mode = parts[2]
            st = self.states.get(user_id, {})
            self.states[user_id] = {
                "step": "adm_bcast_msg",
                "audience": st.get("audience", "all"),
                "target_ids": st.get("target_ids", []),
                "style": style_mode,
            }
            await self.api.answer_callback(cb_id)
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(emojis, "fire", "Send Broadcast Message", [f"Mode: <b>{style_mode.upper()}</b>", "Send text message or a photo with caption now."]),
                markup([[btn("Cancel", callback_data="adm:broadcast_menu", style="danger")]]),
            )
            return True

        if action == "emojis" and len(parts) >= 3 and self._can(user_id, "emojis"):
            self.states.pop(user_id, None)
            await self.api.answer_callback(cb_id)
            page_n = int(parts[2]) if parts[2].isdigit() else 0
            await self._show_emoji_editor(chat_id, msg_id, page_n)
            return True

        if action == "emoji_set" and len(parts) >= 3 and self._can(user_id, "emojis"):
            slot = parts[2]
            page_n = int(parts[3]) if len(parts) >= 4 and parts[3].isdigit() else 0
            loc = config.EMOJI_LOCATIONS.get(slot, slot.replace("_", " ").title())
            cur_id, cur_fb = emojis.get(slot, config.DEFAULT_EMOJIS.get(slot, ("", "✨")))
            mode_lbl = f"3D ID: <code>{cur_id}</code>" if (cur_id and cur_id.isdigit()) else f"Normal Emoji: <b>{esc_html(cur_fb)}</b>"
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_emoji_set", "slot": slot, "page": page_n}
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    slot if slot in emojis else "star",
                    f"Edit Emoji: {slot.upper()}",
                    [
                        f"Location: <b>{esc_html(loc)}</b>",
                        f"Current Emoji: {tg_emoji(emojis, slot)} ({mode_lbl})",
                        "Send your new emoji in chat right now:",
                        "• A <b>Telegram Premium 3D Custom Emoji</b>",
                        "• A <b>Custom Emoji Sticker</b>",
                        "• Any <b>Normal Emoji</b> (e.g. 🔥 💎 👑)",
                        "• A numeric <b>Custom Emoji ID</b> or <code>&lt;tg-emoji&gt;</code> tag",
                    ],
                    footer="Or tap Reset This Emoji below to restore the default 3D icon.",
                ),
                markup([
                    [btn("Reset This Emoji to Default", callback_data=f"adm:emoji_reset_one:{slot}:{page_n}", style="danger", emojis=emojis, icon_key="cross")],
                    [btn(f"Back to Emoji List (Page {page_n + 1})", callback_data=f"adm:emojis:{page_n}", style="primary", emojis=emojis, icon_key="arrow")],
                ]),
            )
            return True

        if action == "emoji_reset_one" and len(parts) >= 3 and self._can(user_id, "emojis"):
            slot = parts[2]
            page_n = int(parts[3]) if len(parts) >= 4 and parts[3].isdigit() else 0
            self.states.pop(user_id, None)
            self.db.reset_emoji_slot(slot)
            await self.api.answer_callback(cb_id, f"Reset {slot.upper()} to default 3D emoji!")
            await self._show_emoji_editor(chat_id, msg_id, page_n)
            return True

        if action == "emoji_reset_all" and self._can(user_id, "emojis"):
            self.states.pop(user_id, None)
            self.db.reset_all_emojis()
            await self.api.answer_callback(cb_id, f"All {len(config.DEFAULT_EMOJIS)} emojis reset to default 3D set!")
            await self._show_emoji_editor(chat_id, msg_id, 0)
            return True

        if action == "set_support" and (self._can(user_id, "emojis") or self.db.is_super_owner(user_id)):
            await self.api.answer_callback(cb_id)
            cur_sup = self.db.get_support_username()
            self.states[user_id] = {"step": "adm_set_support"}
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "support",
                    "Edit Official Support ID",
                    [
                        f"Current Support ID: <b>@{esc_html(cur_sup)}</b>",
                        "Send the new Telegram Support username now (e.g. <code>@lakshmanX</code> or <code>lakshmanX</code>).",
                        "This updates Support Desk, Direct DM button, Help &amp; Guide, Maintenance notices, and all PNG/PDF Receipts instantly!",
                    ],
                ),
                markup([[btn("Cancel", callback_data="adm:cat:ui", style="danger", emojis=emojis, icon_key="arrow")]]),
            )
            return True

        if action == "intro_menu" and self._can(user_id, "emojis"):
            await self.api.answer_callback(cb_id)
            await self._show_intro_menu(chat_id, msg_id)
            return True

        if action == "intro_toggle" and self._can(user_id, "emojis"):
            cur = self.db.get_int("start_intro_enabled", 1)
            self.db.set_setting("start_intro_enabled", "0" if cur == 1 else "1")
            await self.api.answer_callback(cb_id, "Toggled /start intro splash.")
            await self._show_intro_menu(chat_id, msg_id)
            return True

        if action == "intro_set" and self._can(user_id, "emojis"):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_intro_set"}
            dur = self.db.get_start_intro_duration()
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "crown",
                    "Set /start Intro Emoji or Sticker",
                    [
                        f"Current Duration: <b>{dur:g} seconds</b> (auto-deletes before Main Menu appears).",
                        "",
                        "Send any ONE of these:",
                        "• Any <b>Telegram Sticker</b> (animated / video / static)",
                        "• Any <b>Telegram Premium 3D Custom Emoji</b>",
                        "• A <b>Custom Emoji ID</b> (e.g. <code>5357315181649076022</code>)",
                        "• Or a normal <b>Unicode Emoji</b> (e.g. ✨, 🔥, 👑)",
                    ],
                ),
                markup([[btn("Cancel", callback_data="adm:intro_menu", style="danger")]]),
            )
            return True

        if action == "intro_duration" and self._can(user_id, "emojis"):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_intro_duration"}
            dur = self.db.get_start_intro_duration()
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "clock",
                    "Set /start Intro Duration (Seconds)",
                    [
                        f"Current Duration: <b>{dur:g} seconds</b>",
                        "Send the number of seconds (<code>0.5</code> to <code>30</code>) to keep the emoji/sticker on screen while user PFP downloads in background:",
                        "• Examples: <code>3</code>, <code>5</code>, <code>7</code>, <code>2.5</code>",
                    ],
                ),
                markup([[btn("Cancel", callback_data="adm:intro_menu", style="danger")]]),
            )
            return True

        if action == "intro_reset" and self._can(user_id, "emojis"):
            self.db.set_setting("start_intro_sticker_id", "")
            self.db.set_setting("start_intro_emoji", '<tg-emoji emoji-id="5357315181649076022">✨</tg-emoji>')
            self.db.set_start_intro_duration(5.0)
            await self.api.answer_callback(cb_id, "Reset intro to default 3D ✨ (5s).")
            await self._show_intro_menu(chat_id, msg_id)
            return True

        if action == "intro_preview" and self._can(user_id, "emojis"):
            cfg = self.db.get_start_intro_config()
            await self.api.answer_callback(cb_id, f"Playing {cfg['duration']:g}s intro preview...")
            st_id = cfg["sticker_id"]
            em_txt = cfg["emoji"] or tg_emoji(emojis, "welcome")
            try:
                sent_p = await self.api.send_sticker(chat_id, st_id) if st_id else await self.api.send_message(chat_id, em_txt)
                if sent_p and sent_p.get("message_id"):
                    await asyncio.sleep(cfg["duration"])
                    await self.api.delete_message(chat_id, int(sent_p["message_id"]))
            except Exception:
                pass
            return True

        # ---- Logs, Logo & Backup / Memory Revive ----
        if action in ("set_log_ch", "set_bkp_ch"):
            req = "log_channel" if action == "set_log_ch" else "backup_channel"
            if not self._can(user_id, req):
                await self.api.answer_callback(cb_id, "No permission.", show_alert=True)
                return True
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": f"adm_{action}"}
            label = "Main Log Channel" if action == "set_log_ch" else "Dedicated Backup Channel"
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "backup",
                    f"Configure {label}",
                    [
                        "1. Add this bot as an <b>Admin</b> in your channel.",
                        "2. <b>Forward any message</b> from that channel here (or send its <code>-100...</code> ID).",
                        "Send <code>0</code> to disable.",
                    ],
                ),
                markup([[btn("Cancel", callback_data="adm:cat:logs", style="danger")]]),
            )
            return True

        if action == "logo_menu" and self._can(user_id, "log_channel"):
            await self.api.answer_callback(cb_id)
            await self._show_logo_menu(chat_id, msg_id)
            return True

        if action == "logo_toggle" and self._can(user_id, "log_channel"):
            cur = self.db.get_int("brand_logo_enabled", 1)
            self.db.set_setting("brand_logo_enabled", "0" if cur == 1 else "1")
            await self.api.answer_callback(cb_id, "Brand Logo display toggled.")
            await self._show_logo_menu(chat_id, msg_id)
            return True

        if action == "logo_upload" and self._can(user_id, "log_channel"):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_logo_upload"}
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(emojis, "star", "Upload Receipt Brand Logo", ["Send a square Photo now. It will be placed prominently at the top-center of every Crimson Carbon Pro PNG/PDF receipt."]),
                markup([[btn("Cancel", callback_data="adm:logo_menu", style="danger")]]),
            )
            return True

        if action == "logo_preview" and self._can(user_id, "log_channel"):
            await self.api.answer_callback(cb_id, "Generating live sample PNG + PDF receipt...")
            u_rec = self.db.get_user(user_id)
            dp_bytes: bytes | None = None
            try:
                dp_fid = await self.api.get_user_profile_photo_id(user_id)
                if dp_fid:
                    dp_bytes = await self.api.download_file_bytes(dp_fid)
            except Exception:
                dp_bytes = None
            cpr = self.db.get_coins_per_inr()
            cn = self.db.get_coin_name()
            sample_coins = round(100.0 * cpr, 2)
            png_b, pdf_b = await asyncio.to_thread(
                generate_receipt_files,
                order_id="PREVIEW_882410",
                user_id=user_id,
                user_name=str(u_rec.get("full_name") or "Admin Preview"),
                amount_inr=100.0,
                utr="428712345678",
                new_balance=float(u_rec.get("balance", sample_coins)),
                owner_username=self.db.get_owner_username(),
                super_owner_id=self.db.get_super_owner_id(),
                logo_enabled=self.db.get_int("brand_logo_enabled", 1) == 1,
                bot_title=config.BOT_NAME,
                coins_credited=sample_coins,
                coin_name=cn,
                coins_per_inr=cpr,
                user_username=str(u_rec.get("username") or ""),
                user_photo_bytes=dp_bytes,
            )
            await self.api.send_photo_bytes(
                chat_id,
                png_b,
                "Sample_CrimsonCarbon_Receipt.png",
                caption=premium_card(
                    emojis,
                    "check",
                    "Live Receipt Preview (Crimson Carbon Pro)",
                    [
                        "Showing your active Top Brand Logo, your exact Telegram Profile Photo & Profile Name.",
                        "Matching PDF Invoice is attached right below.",
                    ],
                ),
                reply_markup=markup([[btn("Back to Brand Logo Menu", callback_data="adm:logo_menu", style="primary", emojis=emojis, icon_key="arrow")]]),
            )
            await self.api.send_document_bytes(
                chat_id,
                pdf_b,
                "Sample_CrimsonCarbon_Invoice.pdf",
                caption=quote("Sample Verified PDF Invoice — Crimson Carbon Pro"),
                mime_type="application/pdf",
            )
            return True

        if action == "auto_bkp" and self._can(user_id, "backup_channel"):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_auto_bkp"}
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(emojis, "clock", "Auto-Backup Interval", [f"Current: <b>{self.db.get_int('auto_backup_mins', 0)}</b> mins.", "Send interval in minutes (e.g. <code>60</code> for hourly, or <code>0</code> to disable)."]),
                markup([[btn("Cancel", callback_data="adm:cat:logs", style="danger")]]),
            )
            return True

        if action == "get_memory" and self._can(user_id, "backup_channel"):
            await self.api.answer_callback(cb_id, "Exporting full bot memory...")
            raw, counts = export_full_memory_json(self.db)
            fname = f"SMM_MEMORY_{config.now_ist().strftime('%Y%m%d_%H%M')}.json"
            cap = premium_card(
                emojis,
                "backup",
                "Full Memory Backup (.json)",
                [
                    f"Users: <b>{counts.get('users', 0)}</b> | Orders: <b>{counts.get('orders', 0)}</b>",
                    f"Deposits: <b>{counts.get('deposits', 0)}</b> | Services: <b>{counts.get('services_cache', 0)}</b>",
                    f"Admins: <b>{counts.get('admins', 0)}</b> | Promos: <b>{counts.get('promo_codes', 0)}</b>",
                ],
                footer="Upload this file in Revive Memory anytime to restore the entire bot.",
            )
            await self.api.send_document_bytes(chat_id, raw, fname, caption=cap, mime_type="application/json")
            bkp_ch = self.db.get_int("backup_channel_id", 0)
            if bkp_ch and bkp_ch != chat_id:
                try:
                    await self.api.send_document_bytes(bkp_ch, raw, fname, caption=cap, mime_type="application/json")
                except Exception:
                    pass
            return True

        if action == "revive_memory" and self._can(user_id, "backup_channel"):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_revive_memory"}
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "bolt",
                    "Revive Full Bot Memory",
                    ["Upload your previously exported <code>.json</code> backup file now.", "All users, wallets, orders, admins, F-Sub, promos, emojis & Brand Logo will be restored immediately."],
                ),
                markup([[btn("Cancel", callback_data="adm:cat:logs", style="danger")]]),
            )
            return True

        # ---- Super Owner: GitHub Self-Update, Split-Power Admins, Transfer Ownership, Factory Wipe ----
        if action == "git_update" and self.db.is_super_owner(user_id):
            await self.api.answer_callback(cb_id, "Checking GitHub for updates...")
            await self.run_self_update(chat_id, user_id, msg_id, force=False)
            return True

        if action == "admins_list" and self.db.is_super_owner(user_id):
            await self.api.answer_callback(cb_id)
            await self._show_admins_manager(chat_id, msg_id)
            return True

        if action == "admin_add" and self.db.is_super_owner(user_id):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_add_admin"}
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "admin",
                    "Add New Admin",
                    [
                        "Send any ONE of these to promote a user:",
                        "1. Their numeric <b>Telegram User ID</b> (e.g. <code>6123456789</code>)",
                        "2. <b>Forward any message</b> from them here (or share their Contact)",
                        "3. Their <code>@username</code> (if they have already pressed /start in this bot)",
                    ],
                ),
                markup([[btn("Cancel", callback_data="adm:admins_list", style="danger")]]),
            )
            return True

        if action == "admin_edit" and len(parts) >= 3 and self.db.is_super_owner(user_id):
            target_id = int(parts[2])
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_powers_edit", "target_id": target_id, "powers": set(self.db.get_admin_powers(target_id))}
            await self._show_admin_powers_grid(chat_id, msg_id, user_id, target_id)
            return True

        if action == "pow_tog" and len(parts) >= 3 and self.db.is_super_owner(user_id):
            st = self.states.get(user_id)
            if not st or st.get("step") != "adm_powers_edit":
                await self.api.answer_callback(cb_id, "Session expired.")
                return True
            key = parts[2]
            powers: set[str] = st["powers"]
            if key == "ALL":
                powers = {p[0] for p in config.ALL_ADMIN_POWERS}
            elif key == "NONE":
                powers = set()
            elif key in powers:
                powers.remove(key)
            else:
                powers.add(key)
            st["powers"] = powers
            await self.api.answer_callback(cb_id)
            await self._show_admin_powers_grid(chat_id, msg_id, user_id, int(st["target_id"]))
            return True

        if action == "pow_save" and self.db.is_super_owner(user_id):
            st = self.states.pop(user_id, None)
            if not st or st.get("step") != "adm_powers_edit":
                await self.api.answer_callback(cb_id, "Session expired.")
                return True
            target_id = int(st["target_id"])
            plist = sorted(st["powers"])
            self.db.upsert_admin(target_id, plist, user_id)
            await self.api.answer_callback(cb_id, "Admin powers saved!")
            await self.send_log("#ADMIN_UPDATED", "admin", self.db.get_user(user_id), [("Admin ID", str(target_id)), ("Powers", ", ".join(plist) or "None")])
            await self._show_admins_manager(chat_id, msg_id)
            return True

        if action == "admin_del" and len(parts) >= 3 and self.db.is_super_owner(user_id):
            target_id = int(parts[2])
            self.db.remove_admin(target_id)
            await self.api.answer_callback(cb_id, "Admin removed.")
            await self.send_log("#ADMIN_REMOVED", "alert", self.db.get_user(user_id), [("Removed Admin ID", str(target_id))])
            await self._show_admins_manager(chat_id, msg_id)
            return True

        if action == "transfer_owner" and self.db.is_super_owner(user_id):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_transfer_owner"}
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(emojis, "crown", "Transfer Super Ownership", ["Send the numeric Telegram User ID of the new Super Owner.", "You will lose Super Owner privileges once confirmed."]),
                markup([[btn("Cancel", callback_data="adm:cat:owner", style="danger")]]),
            )
            return True

        if action == "wipe_start" and self.db.is_super_owner(user_id):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_wipe_pin", "pin": ""}
            await self._show_wipe_numpad(chat_id, msg_id, "")
            return True

        if action == "wipe_pad" and len(parts) >= 3 and self.db.is_super_owner(user_id):
            key = parts[2]
            st = self.states.get(user_id)
            if not st or st.get("step") != "adm_wipe_pin":
                await self.api.answer_callback(cb_id, "Expired.")
                return True
            pin = str(st.get("pin", ""))
            if key == "clear":
                pin = ""
            elif key == "submit":
                if pin != config.SECRET_ADMIN_CODE:
                    st["pin"] = ""
                    await self.api.answer_callback(cb_id, "Wrong Secret Admin Code!", show_alert=True)
                    await self._show_wipe_numpad(chat_id, msg_id, "")
                    return True
                await self.api.answer_callback(cb_id, "Code verified! Taking safety backup & wiping...")
                self.states.pop(user_id, None)
                raw, _ = export_full_memory_json(self.db)
                bkp_ch = self.db.get_int("backup_channel_id", 0) or self.db.get_int("log_channel_id", 0) or chat_id
                try:
                    await self.api.send_document_bytes(bkp_ch, raw, "PRE_WIPE_SAFETY_BACKUP.json", caption=quote("Automatic pre-wipe safety backup."), mime_type="application/json")
                except Exception:
                    pass
                for tbl in ("users", "fsub_targets", "fsub_join_requests", "promo_codes", "promo_claims", "deposits", "orders"):
                    self.db.conn.execute(f"DELETE FROM {tbl}")
                self.db.conn.commit()
                await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "check", "Factory Wipe Completed", ["Safety backup exported and operational tables cleared."]), markup([[btn("Admin Room", callback_data="adm:home", style="primary")]]))
                return True
            elif key.isdigit() and len(pin) < 8:
                pin += key
            st["pin"] = pin
            await self.api.answer_callback(cb_id)
            await self._show_wipe_numpad(chat_id, msg_id, pin)
            return True

        if action == "reply_ticket" and len(parts) >= 3:
            target_uid = int(parts[2])
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_reply_ticket", "target_uid": target_uid}
            await self.api.send_message(
                chat_id,
                premium_card(emojis, "support", f"Reply to User #{target_uid}", ["Send your reply message now and it will be delivered directly to the user."]),
                reply_markup=markup([[btn("Cancel", callback_data="adm:home", style="danger")]]),
            )
            return True

        await self.api.answer_callback(cb_id)
        return True

    # ==================== ADMIN TEXT / DOCUMENT / PHOTO INPUT HANDLER ====================
    async def handle_admin_input(self, message: dict[str, Any], user_id: int, chat_id: int) -> bool:
        st = self.states.get(user_id)
        if not st or not str(st.get("step", "")).startswith("adm_"):
            return False
        step = st["step"]
        text = (message.get("text") or "").strip()
        emojis = self.db.get_emojis()

        if step == "adm_stop_reason" and text:
            self.states.pop(user_id, None)
            await self._execute_service_stop(chat_id, user_id, None, text)
            return True

        if step == "adm_set_margin":
            try:
                val = float(text)
                assert 0.0 <= val <= 500.0
            except Exception:
                await self.api.send_message(chat_id, quote("Enter a valid percentage between 0 and 500."))
                return True
            self.db.set_setting("margin_percent", val)
            self.states.pop(user_id, None)
            await self.send_log("#MARGIN_UPDATED", "chart", self.db.get_user(user_id), [("New Margin", f"+{val:g}%")])
            await self.api.send_message(chat_id, premium_card(emojis, "check", "Profit Margin Updated", [f"All SMM rates now include <b>+{val:g}%</b> profit margin."]), reply_markup=markup([[btn("Orders & Catalog", callback_data="adm:cat:orders", style="primary")]]))
            return True

        if step == "adm_set_wait" and text:
            self.db.set_setting("waiting_period", text)
            self.states.pop(user_id, None)
            await self.api.send_message(chat_id, premium_card(emojis, "check", "Waiting Period Updated", [f"New order confirmation wait window: <b>{esc_html(text)}</b>"]), reply_markup=markup([[btn("Orders & Catalog", callback_data="adm:cat:orders", style="primary")]]))
            return True

        if step == "adm_set_mult":
            try:
                val = float(text)
                assert 0.01 <= val <= 500.0
            except Exception:
                await self.api.send_message(chat_id, quote("Send a valid multiplier like 1 or 85."))
                return True
            self.db.set_setting("currency_multiplier", val)
            self.states.pop(user_id, None)
            await self.api.send_message(chat_id, premium_card(emojis, "check", "Multiplier Updated", [f"Currency multiplier set to <b>{val:g}x</b>."]), reply_markup=markup([[btn("Orders & Catalog", callback_data="adm:cat:orders", style="primary")]]))
            return True

        if step == "adm_coin_rate":
            pieces = text.replace("=", " ").replace(":", " ").split()
            try:
                if len(pieces) == 2:
                    inr_val = float(pieces[0])
                    coins_val = float(pieces[1])
                    assert inr_val > 0 and coins_val > 0
                    new_rate = round(coins_val / inr_val, 4)
                elif len(pieces) == 1:
                    new_rate = round(float(pieces[0]), 4)
                    assert new_rate > 0
                else:
                    raise ValueError("bad format")
                assert 0.01 <= new_rate <= 1000000.0
            except Exception:
                await self.api.send_message(chat_id, quote("Send <code>100 13000</code> (INR COINS) or <code>130</code> (Coins per ₹1)."))
                return True
            summary = self.db.update_coins_per_inr(new_rate)
            self.states.pop(user_id, None)
            cn = self.db.get_coin_name()
            old_r100 = round(100 * summary["old_rate"], 2)
            new_r100 = round(100 * summary["new_rate"], 2)
            dir_label = (
                f"{cn} Price Increased (Wallets Scaled Down)"
                if summary["direction"] == "price_up"
                else (f"{cn} Price Decreased (Wallets Scaled Up)" if summary["direction"] == "price_down" else "Unchanged")
            )
            log_fields = [
                ("Old Rate", f"₹100 = {self.db.fmt_coins(old_r100)} ({config.fmt_num(summary['old_rate'])}/₹)"),
                ("New Rate", f"₹100 = {self.db.fmt_coins(new_r100)} ({config.fmt_num(summary['new_rate'])}/₹)"),
                ("Adjustment", dir_label),
                ("Fair Revalue", f"{'ON' if summary['revalued'] else 'OFF'} ({summary['users_revalued']} wallets)"),
            ]
            if summary["revalued"] and summary["users_revalued"] > 0:
                log_fields.append(("Wallets Pool", f"{self.db.fmt_coins(summary['old_total_coins'])} → {self.db.fmt_coins(summary['new_total_coins'])} (₹{summary['preserved_inr']:.2f} preserved)"))
            await self.send_log("#CREDIT_RATE_REVALUED" if summary["revalued"] else "#CREDIT_RATE_UPDATED", "fire", self.db.get_user(user_id), log_fields)

            lines = [
                f"Old Rate: <b>₹100 = {self.db.fmt_coins(old_r100)}</b>",
                f"New Rate: <b>₹100 = {self.db.fmt_coins(new_r100)}</b> ({config.fmt_num(summary['new_rate'])}/₹)",
                f"Direction: <b>{esc_html(dir_label)}</b>",
            ]
            rows: list[list[dict[str, Any]]] = []
            if summary["revalued"] and summary["users_revalued"] > 0:
                if not hasattr(self, "_last_reval_by_admin"):
                    self._last_reval_by_admin = {}
                self._last_reval_by_admin[user_id] = summary
                lines.extend([
                    "",
                    f"<b>Fair Wallet Auto-Revaluation Complete:</b>",
                    f"• Active Wallets Adjusted: <b>{summary['users_revalued']}</b>",
                    f"• Total Pool: <b>{self.db.fmt_coins(summary['old_total_coins'])}</b> → <b>{self.db.fmt_coins(summary['new_total_coins'])}</b>",
                    f"• Exact ₹ Value Preserved: <b>₹{summary['preserved_inr']:,.2f}</b> (100% Fair)",
                ])
                if summary["pending_deposits_updated"] > 0:
                    lines.append(f"• Pending UPI Deposits Synced: <b>{summary['pending_deposits_updated']}</b>")
                rows.append([btn(f"Notify {summary['users_revalued']} Revalued Users", callback_data="adm:notify_reval", style="success", emojis=emojis, icon_key="fire")])
            elif summary["revalued"]:
                lines.append("No users currently hold a non-zero wallet balance to revalue.")
            else:
                lines.append("Fair Wallet Auto-Revalue is OFF — existing wallet balances were not modified.")
            rows.append([btn("Credit Settings", callback_data="adm:coin_settings", style="primary"), btn("Admin Room", callback_data="adm:home", style="primary")])
            await self.api.send_message(chat_id, premium_card(emojis, "check", f"{cn} Rate Updated & Revalued", lines), reply_markup=markup(rows))
            return True

        if step == "adm_dep_packs":
            nums = []
            for tok in text.replace(",", " ").split():
                if tok.isdigit() and int(tok) >= int(config.MIN_DEPOSIT_INR):
                    nums.append(int(tok))
            if not nums:
                await self.api.send_message(chat_id, quote(f"Send at least one INR amount >= ₹{config.MIN_DEPOSIT_INR:g} (e.g. <code>50 100 250 500 1000</code>)."))
                return True
            self.db.set_deposit_packs(nums)
            self.states.pop(user_id, None)
            await self.send_log("#DEPOSIT_PACKS_UPDATED", "wallet", self.db.get_user(user_id), [("Packs", ", ".join(f"₹{p}" for p in self.db.get_deposit_packs()))])
            await self._show_coin_settings(chat_id, None)
            return True

        if step == "adm_coin_name" and text:
            clean_name = text.strip()[:16]
            self.db.set_setting("coin_name", clean_name)
            self.states.pop(user_id, None)
            await self._show_coin_settings(chat_id, None)
            return True

        if step == "adm_credit":
            pieces = text.split()
            if len(pieces) != 2:
                await self.api.send_message(chat_id, quote("Format: <code>USER_ID_OR_USERNAME COINS_AMOUNT</code> (e.g. <code>123456 13000</code>)"))
                return True
            target = self.db.find_user_by_query(pieces[0])
            if not target:
                await self.api.send_message(chat_id, quote("User not found in database."))
                return True
            try:
                delta = float(pieces[1])
            except Exception:
                await self.api.send_message(chat_id, quote("Invalid numeric amount."))
                return True
            new_bal = self.db.adjust_balance(int(target["user_id"]), delta)
            self.states.pop(user_id, None)
            action_word = "Added" if delta >= 0 else "Deducted"
            sign = "+" if delta >= 0 else "-"
            await self.send_log("#CREDIT_MODIFIED", "wallet", self.db.get_user(user_id), [("Target User", f"{target['user_id']} ({self._u_label(target)})"), ("Change", f"{sign}{self.db.fmt_coins(abs(delta))}"), ("New Balance", self.db.fmt_coins(new_bal))])
            try:
                await self.api.send_message(int(target["user_id"]), premium_card(emojis, "wallet", "Wallet Credits Updated", [f"Admin {action_word.lower()}: <b>{sign}{self.db.fmt_coins(abs(delta))}</b>", f"Current Balance: <b>{self.db.fmt_coins(new_bal)}</b>"]))
            except Exception:
                pass
            await self.api.send_message(chat_id, premium_card(emojis, "check", f"Credits {action_word}", [f"User: <b>{esc_html(self._u_label(target))}</b> (<code>{target['user_id']}</code>)", f"Change: <b>{sign}{self.db.fmt_coins(abs(delta))}</b>", f"New Balance: <b>{self.db.fmt_coins(new_bal)}</b> (~₹{self.db.coins_to_inr(new_bal):.2f})"]), reply_markup=markup([[btn("Economy Menu", callback_data="adm:cat:economy", style="primary")]]))
            return True

        if step == "adm_promo_new":
            pieces = text.split()
            if len(pieces) != 3:
                await self.api.send_message(chat_id, quote("Format: <code>CODE COINS_AMOUNT MAX_USES</code> (e.g. <code>BONUS500 500 50</code>)"))
                return True
            try:
                code = pieces[0].upper()
                amt = float(pieces[1])
                uses = int(pieces[2])
                assert amt > 0 and uses > 0
            except Exception:
                await self.api.send_message(chat_id, quote("Invalid promo parameters."))
                return True
            self.db.create_promo(code, amt, uses, user_id)
            self.states.pop(user_id, None)
            await self.send_log("#PROMO_CREATED", "gift", self.db.get_user(user_id), [("Code", code), ("Reward", self.db.fmt_coins(amt)), ("Max Uses", str(uses))])
            await self._show_promos_menu(chat_id, None, notice=f"Created promo {code} ({self.db.fmt_coins(amt)} x {uses})")
            return True

        if step == "adm_app_margin":
            app_key = str(st.get("app_key", ""))
            app_label, _ = get_app_meta(app_key)
            if text.lower() in ("reset", "default", "clear"):
                self.db.set_app_margin(app_key, None)
                self.states.pop(user_id, None)
                await self.send_log("#APP_MARGIN_RESET", "chart", self.db.get_user(user_id), [("App", app_label)])
                await self._show_app_margins(chat_id, None)
                return True
            try:
                val = float(text)
                assert 0.0 <= val <= 500.0
            except Exception:
                await self.api.send_message(chat_id, quote("Enter a valid percentage (0–500) or send <code>reset</code>."))
                return True
            self.db.set_app_margin(app_key, val)
            self.states.pop(user_id, None)
            await self.send_log("#APP_MARGIN_UPDATED", "chart", self.db.get_user(user_id), [("App", app_label), ("Margin", f"+{val:g}%")])
            await self._show_app_margins(chat_id, None)
            return True

        if step == "adm_hide_search" and text:
            self.states.pop(user_id, None)
            if not hasattr(self, "_last_hide_search_by_admin"):
                self._last_hide_search_by_admin = {}
            self._last_hide_search_by_admin[user_id] = text.strip()
            await self._show_hide_search_results(chat_id, None, text.strip())
            return True

        if step == "adm_pin_prompt":
            clean_txt = text.strip().lstrip("#")
            if not clean_txt.isdigit():
                await self.api.send_message(chat_id, quote("Send a valid numeric Service ID (e.g. <code>1042</code>)."))
                return True
            sid = int(clean_txt)
            svc = self.db.get_service(sid)
            if not svc:
                await self.api.send_message(chat_id, quote(f"Service <code>#{sid}</code> not found in synced catalog."))
                return True
            self.states.pop(user_id, None)
            added = self.db.toggle_pinned_service(sid)
            await self.send_log("#BEST_SELLER_UPDATED", "star", self.db.get_user(user_id), [("Service", f"#{sid} {svc['name'][:40]}"), ("Action", "Pinned" if added else "Unpinned")])
            await self._show_pin_hide_menu(chat_id, None)
            return True

        if step == "adm_hide_prompt":
            raw_tokens = [tok.strip().lstrip("#") for tok in re.split(r"[\s,]+", text.strip()) if tok.strip()]
            sids = [int(t) for t in raw_tokens if t.isdigit()]
            if not sids:
                await self.api.send_message(chat_id, quote("Send valid numeric Service ID(s), e.g. <code>12624</code> or <code>12624 12928</code>."))
                return True
            self.states.pop(user_id, None)
            summary_lines: list[str] = []
            for sid in dict.fromkeys(sids):
                svc = self.db.get_service(sid)
                is_hid = self.db.toggle_hidden_service(sid)
                sname = svc["name"][:44] if svc else "(Not yet synced — will stay hidden after sync)"
                summary_lines.append(f"• {'🚫 Hidden' if is_hid else '✅ Unhidden'}: <b>#{sid}</b> — {esc_html(sname)}")
                await self.send_log("#SERVICE_VISIBILITY", "alert", self.db.get_user(user_id), [("Service", f"#{sid} {sname[:40]}"), ("Action", "Hidden" if is_hid else "Unhidden")])
            await self.api.send_message(chat_id, premium_card(emojis, "check", f"Updated {len(summary_lines)} Service(s)", summary_lines))
            await self._show_pin_hide_menu(chat_id, None)
            return True

        if step == "adm_dep_tier_add":
            pieces = text.replace("%", "").replace("₹", "").split()
            try:
                assert len(pieces) == 2
                m_inr = float(pieces[0])
                b_pct = float(pieces[1])
                assert m_inr >= 1 and 0.1 <= b_pct <= 200
            except Exception:
                await self.api.send_message(chat_id, quote("Format: <code>MIN_INR BONUS_PERCENT</code> (e.g. <code>500 5</code> or <code>1000 10</code>)."))
                return True
            self.db.upsert_deposit_bonus_tier(m_inr, b_pct)
            self.states.pop(user_id, None)
            await self.send_log("#DEPOSIT_TIER_UPDATED", "star", self.db.get_user(user_id), [("Tier", f"₹{config.fmt_num(m_inr)}+ -> +{b_pct:g}% Bonus")])
            await self._show_dep_tiers_menu(chat_id, None)
            return True

        if step == "adm_flash_pct":
            mode = str(st.get("mode", "deposit_bonus"))
            max_p = 100.0 if mode == "deposit_bonus" else 50.0
            try:
                pct = round(float(text.replace("%", "").strip()), 2)
                assert 0.5 <= pct <= max_p
            except Exception:
                await self.api.send_message(chat_id, quote(f"Enter a valid percentage between <code>0.5</code> and <code>{max_p:g}</code>."))
                return True
            self.states[user_id] = {"step": "adm_flash_heading", "mode": mode, "percent": pct}
            offer_desc = f"+{pct:g}% Extra Bonus Coins on UPI Deposits" if mode == "deposit_bonus" else f"Flat {pct:g}% OFF on All Orders"
            await self.api.send_message(
                chat_id,
                premium_card(
                    emojis,
                    "fire",
                    "Flash / Festival Offer — Step 2/2",
                    [
                        f"Selected Offer: <b>{offer_desc}</b>",
                        "",
                        "Send a <b>Custom Event Heading</b> (e.g. <code>Diwali Mega Sale</code>, <code>Holi Festival Offer</code>, <code>Weekend Dhamaka</code>):",
                        "OR tap <b>Skip Heading</b> below to broadcast as a generic Limited-Time Offer!",
                    ],
                ),
                reply_markup=markup([
                    [btn("Skip Heading (Limited-Time Offer)", callback_data="adm:flash_skip_heading", style="success", emojis=emojis, icon_key="bolt")],
                    [btn("Cancel", callback_data="adm:flash_menu", style="danger")],
                ]),
            )
            return True

        if step == "adm_flash_heading":
            mode = str(st.get("mode", "deposit_bonus"))
            pct = float(st.get("percent", 0.0))
            heading = text.strip()[:80]
            self.states.pop(user_id, None)
            await self._apply_and_broadcast_flash_offer(chat_id, None, user_id, mode, pct, heading)
            return True

        if step in ("adm_checkin_base", "adm_checkin_step", "adm_checkin_max"):
            try:
                val = round(float(text), 2)
                assert val >= 0
                if step == "adm_checkin_max":
                    assert 1 <= int(val) <= 30
            except Exception:
                await self.api.send_message(chat_id, quote("Enter a valid number (for max streak: 1 to 30)."))
                return True
            self.states.pop(user_id, None)
            if step == "adm_checkin_base":
                self.db.set_setting("checkin_base_coins", val)
            elif step == "adm_checkin_step":
                self.db.set_setting("checkin_streak_step", val)
            else:
                self.db.set_setting("checkin_max_streak", int(val))
            await self._show_checkin_menu(chat_id, None)
            return True

        if step in ("adm_transfer_fee", "adm_transfer_min"):
            try:
                val = round(float(text.replace("%", "").strip()), 2)
                if step == "adm_transfer_fee":
                    assert 0 <= val <= 50
                else:
                    assert val >= 1
            except Exception:
                await self.api.send_message(chat_id, quote("Enter a valid number (fee: 0–50%, min transfer: >= 1)."))
                return True
            self.states.pop(user_id, None)
            if step == "adm_transfer_fee":
                self.db.set_setting("transfer_fee_pct", val)
                await self.send_log("#TRANSFER_FEE_UPDATED", "wallet", self.db.get_user(user_id), [("Transfer Fee", f"{val:g}%")])
            else:
                self.db.set_setting("transfer_min_coins", val)
            await self._show_transfer_menu(chat_id, None)
            return True

        if step == "adm_dstore_add":
            pieces = text.split(maxsplit=3)
            try:
                assert len(pieces) >= 3
                sid = int(pieces[0])
                qty = int(pieces[1])
                d_price = round(float(pieces[2]), 2)
                assert sid > 0 and qty >= 1 and d_price > 0
            except Exception:
                await self.api.send_message(chat_id, quote("Format: <code>SERVICE_ID QUANTITY DIAMOND_PRICE [Optional Title]</code>\nExample: <code>101 100 5</code>"))
                return True
            svc = self.db.get_service(sid)
            custom_title = pieces[3].strip() if len(pieces) == 4 else (svc["name"] if svc else f"Service #{sid}")
            self.db.add_diamond_service(sid, custom_title, qty, d_price)
            self.states.pop(user_id, None)
            await self.send_log("#DIAMOND_SERVICE_ADDED", "star", self.db.get_user(user_id), [("Service", f"#{sid} {custom_title[:45]}"), ("Pack", f"{qty:,} qty for {self.db.fmt_diamonds(d_price)}")])
            await self._show_diamond_store_admin(chat_id, None)
            return True

        if step == "adm_dstore_edit":
            ds_id = int(st.get("ds_id", 0))
            pieces = text.split()
            try:
                assert len(pieces) == 2
                qty = int(pieces[0])
                d_price = round(float(pieces[1]), 2)
                assert qty >= 1 and d_price > 0
            except Exception:
                await self.api.send_message(chat_id, quote("Format: <code>QUANTITY DIAMOND_PRICE</code> (e.g. <code>200 8</code>)."))
                return True
            self.db.update_diamond_service(ds_id, qty, d_price)
            self.states.pop(user_id, None)
            await self._show_diamond_store_admin(chat_id, None)
            return True

        if step == "adm_diamond_credit":
            pieces = text.split()
            if len(pieces) != 2:
                await self.api.send_message(chat_id, quote("Format: <code>USER_ID_OR_USERNAME DIAMONDS_DELTA</code> (e.g. <code>123456 10</code>)"))
                return True
            target = self.db.find_user_by_query(pieces[0])
            if not target:
                await self.api.send_message(chat_id, quote("User not found in database."))
                return True
            try:
                delta = round(float(pieces[1]), 2)
            except Exception:
                await self.api.send_message(chat_id, quote("Invalid numeric diamond amount."))
                return True
            new_d = self.db.adjust_diamonds(int(target["user_id"]), delta)
            self.states.pop(user_id, None)
            sign = "+" if delta >= 0 else "-"
            await self.send_log("#DIAMONDS_MODIFIED", "crown", self.db.get_user(user_id), [("Target", f"{target['user_id']} ({self._u_label(target)})"), ("Change", f"{sign}{self.db.fmt_diamonds(abs(delta))}"), ("New Diamonds", self.db.fmt_diamonds(new_d))])
            try:
                await self.api.send_message(int(target["user_id"]), premium_card(emojis, "crown", "Diamonds Balance Updated 💎", [f"Admin adjusted: <b>{sign}{self.db.fmt_diamonds(abs(delta))}</b>", f"Current Diamonds: <b>{self.db.fmt_diamonds(new_d)}</b>"]))
            except Exception:
                pass
            await self.api.send_message(chat_id, premium_card(emojis, "check", "Diamonds Updated 💎", [f"User: <b>{esc_html(self._u_label(target))}</b>", f"Change: <b>{sign}{self.db.fmt_diamonds(abs(delta))}</b>", f"New Balance: <b>{self.db.fmt_diamonds(new_d)}</b>"]), reply_markup=markup([[btn("Diamond Settings", callback_data="adm:ref_settings", style="primary")]]))
            return True

        if step in ("adm_ref_diamonds", "adm_ref_vip", "adm_ref_disc", "adm_dep_target", "adm_dep_disc", "adm_welcome_amt"):
            try:
                val = round(float(text), 4)
                assert val >= 0
            except Exception:
                await self.api.send_message(chat_id, quote("Enter a valid non-negative number (e.g. <code>1</code> or <code>5</code>)."))
                return True
            if step in ("adm_ref_disc", "adm_dep_disc") and val > 50:
                await self.api.send_message(chat_id, quote("Discount percentage must be between <code>0</code> and <code>50</code>."))
                return True
            self.states.pop(user_id, None)
            if step == "adm_ref_diamonds":
                self.db.set_setting("ref_diamonds", round(val, 2))
                await self.send_log("#REF_DIAMONDS_UPDATED", "crown", self.db.get_user(user_id), [("Per Referral", self.db.fmt_diamonds(round(val, 2)))])
                await self._show_ref_settings(chat_id, None)
            elif step == "adm_ref_vip":
                self.db.set_setting("vip_ref_target", max(1, int(val)))
                await self.send_log("#VIP_LIMIT_UPDATED", "crown", self.db.get_user(user_id), [("VIP Ref Limit", str(max(1, int(val))))])
                await self._show_ref_settings(chat_id, None)
            elif step == "adm_ref_disc":
                self.db.set_setting("vip_ref_discount_pct", round(val, 2))
                await self.send_log("#VIP_DISCOUNT_UPDATED", "crown", self.db.get_user(user_id), [("VIP Ref Discount", f"-{val:g}%")])
                await self._show_ref_settings(chat_id, None)
            elif step == "adm_dep_target":
                self.db.set_setting("vip_deposit_target", round(val, 2))
                await self._show_ref_settings(chat_id, None)
            elif step == "adm_dep_disc":
                self.db.set_setting("vip_deposit_discount_pct", round(val, 2))
                await self._show_ref_settings(chat_id, None)
            else:
                self.db.set_setting("welcome_bonus", round(val, 2))
                await self._show_welcome_settings(chat_id, None)
            return True

        if step in ("adm_user_lookup", "adm_ban_prompt"):
            tid = await self._resolve_target_user_id(message, text)
            target = self.db.get_user(tid) if tid else None
            self.states.pop(user_id, None)
            if not tid or not target or not target.get("created_at"):
                await self.api.send_message(
                    chat_id,
                    quote("User not found in database yet. Send their numeric User ID, forward a message from them, or make sure they pressed /start once."),
                    reply_markup=markup([[btn("Back", callback_data="adm:cat:users", style="primary")]]),
                )
                return True
            if step == "adm_ban_prompt" and not self.db.is_super_owner(tid):
                new_st = self.db.toggle_ban(tid)
                await self.send_log("#USER_BANNED" if new_st == 1 else "#USER_UNBANNED", "alert", self.db.get_user(user_id), [("Target ID", str(tid))])
            await self._show_user_lookup_card(chat_id, None, tid)
            return True

        if step == "adm_fsub_add":
            fwd = message.get("forward_from_chat")
            chat_ident = ""
            invite_url = ""
            title = "Channel"
            target_type = "channel"
            visibility = "public"
            if fwd and fwd.get("id"):
                chat_ident = str(fwd["id"])
                title = str(fwd.get("title") or "Channel")
                target_type = "group" if fwd.get("type") in ("group", "supergroup") else "channel"
                if fwd.get("username"):
                    invite_url = f"https://t.me/{fwd['username']}"
                else:
                    visibility = "private"
                    try:
                        invite_url = await self.api.export_chat_invite_link(chat_ident)
                    except Exception:
                        invite_url = ""
            else:
                pieces = text.split()
                if not pieces:
                    return True
                raw_id = pieces[0]
                if raw_id.startswith("https://t.me/") and not raw_id.startswith("https://t.me/+"):
                    raw_id = "@" + raw_id.split("t.me/", 1)[1].strip("/").split("/")[0]
                chat_ident = raw_id
                invite_url = pieces[1] if len(pieces) > 1 else ""
                try:
                    info = await self.api.get_chat(chat_ident)
                    if info.get("id"):
                        chat_ident = str(info["id"])
                    title = str(info.get("title") or chat_ident)
                    target_type = "group" if info.get("type") in ("group", "supergroup") else "channel"
                    if info.get("username") and not invite_url:
                        invite_url = f"https://t.me/{info['username']}"
                    else:
                        if invite_url and "/+" in invite_url:
                            visibility = "private"
                        elif not info.get("username"):
                            visibility = "private"
                        if not invite_url:
                            invite_url = info.get("invite_link") or await self.api.export_chat_invite_link(chat_ident)
                except Exception as exc:
                    await self.api.send_message(chat_id, quote(f"Could not verify chat (make bot Admin first): <code>{esc_html(exc)}</code>"))
                    return True

            if not invite_url:
                await self.api.send_message(chat_id, quote("For private channels, send: <code>-1001234567890 https://t.me/+inviteLink</code>"))
                return True
            self.db.add_fsub_target(target_type, visibility, title, chat_ident, invite_url)
            self.states.pop(user_id, None)
            await self._show_fsub_manager(chat_id, None)
            return True

        if step == "adm_bcast_ids":
            ids = [int(tok) for tok in text.replace(",", " ").split() if tok.isdigit()]
            if not ids:
                await self.api.send_message(chat_id, quote("Send at least one numeric Telegram User ID."))
                return True
            await self._ask_broadcast_style(chat_id, None, user_id, st.get("audience", "only"), ids)
            return True

        if step == "adm_bcast_msg":
            self.states.pop(user_id, None)
            all_ids = self.db.list_all_user_ids()
            aud = st.get("audience", "all")
            tids = set(st.get("target_ids", []))
            if aud == "only":
                recipients = list(tids)
            elif aud == "except":
                recipients = [uid for uid in all_ids if uid not in tids]
            else:
                recipients = all_ids
            style_mode = st.get("style", "quoted")
            photos = message.get("photo")
            if photos:
                file_id = photos[-1]["file_id"]
                cap_raw = message.get("caption") or ""
                cap = premium_card(emojis, "fire", f"{config.BOT_NAME} Announcement", [esc_html(cap_raw)]) if (style_mode == "quoted" and cap_raw) else esc_html(cap_raw)
                sent = await self._broadcast_raw(recipients, cap, photo_file_id=file_id)
            else:
                body = premium_card(emojis, "fire", f"{config.BOT_NAME} Announcement", [esc_html(text)]) if style_mode == "quoted" else esc_html(text)
                sent = await self._broadcast_raw(recipients, body)
            await self.send_log("#BROADCAST_SENT", "fire", self.db.get_user(user_id), [("Audience", aud), ("Delivered", f"{sent}/{len(recipients)}")])
            await self.api.send_message(chat_id, premium_card(emojis, "check", "Broadcast Completed", [f"Delivered to <b>{sent}</b> / {len(recipients)} users."]), reply_markup=markup([[btn("Admin Room", callback_data="adm:home", style="primary")]]))
            return True

        if step == "adm_emoji_set":
            slot = st["slot"]
            page_n = int(st.get("page", 0))
            loc = config.EMOJI_LOCATIONS.get(slot, slot.replace("_", " ").title())
            _, cur_fb = emojis.get(slot, config.DEFAULT_EMOJIS.get(slot, ("", "✨")))

            if text.lower() in ("reset", "default", "clear"):
                self.states.pop(user_id, None)
                self.db.reset_emoji_slot(slot)
                updated_emojis = self.db.get_emojis()
                await self.api.send_message(
                    chat_id,
                    premium_card(
                        updated_emojis,
                        slot if slot in updated_emojis else "check",
                        f"Emoji Reset: {slot.upper()}",
                        [
                            f"Location: <b>{esc_html(loc)}</b>",
                            f"Restored Default: {tg_emoji(updated_emojis, slot)}",
                        ],
                    ),
                    reply_markup=markup([
                        [btn(f"Back to Emoji List (Page {page_n + 1})", callback_data=f"adm:emojis:{page_n}", style="primary", emojis=updated_emojis, icon_key="arrow")],
                    ]),
                )
                return True

            parsed = _parse_emoji_input(message, cur_fallback=cur_fb)
            if not parsed:
                await self.api.send_message(
                    chat_id,
                    premium_card(
                        emojis,
                        "alert",
                        "Invalid Emoji Input",
                        [
                            "Could not detect a valid emoji.",
                            "Send a <b>Premium 3D Custom Emoji</b>, <b>Custom Emoji Sticker</b>, <b>Normal Emoji</b> (e.g. 🔥), or <b>numeric Custom Emoji ID</b>.",
                        ],
                    ),
                    reply_markup=markup([
                        [btn("Cancel & Go Back", callback_data=f"adm:emojis:{page_n}", style="danger", emojis=emojis, icon_key="arrow")],
                    ]),
                )
                return True

            self.states.pop(user_id, None)
            new_id, new_fb = parsed
            self.db.set_emoji_id(slot, new_id, new_fb)
            updated_emojis = self.db.get_emojis()
            kind_lbl = f"3D Custom ID <code>{new_id}</code>" if new_id else f"Normal Emoji (<b>{esc_html(new_fb)}</b>)"
            await self.send_log(
                "#EMOJI_UPDATED",
                slot if slot in updated_emojis else "star",
                self.db.get_user(user_id),
                [("Slot", slot.upper()), ("Location", loc), ("New Value", new_id or new_fb)],
            )
            await self.api.send_message(
                chat_id,
                premium_card(
                    updated_emojis,
                    slot if slot in updated_emojis else "check",
                    f"Emoji Updated: {slot.upper()}",
                    [
                        f"Location: <b>{esc_html(loc)}</b>",
                        f"New Live Emoji: {tg_emoji(updated_emojis, slot)}",
                        f"Type: {kind_lbl}",
                        "Applied immediately across all screens & buttons!",
                    ],
                ),
                reply_markup=markup([
                    [btn("Edit This Slot Again", callback_data=f"adm:emoji_set:{slot}:{page_n}", style="success", emojis=updated_emojis, icon_key=slot)],
                    [btn(f"Back to Emoji List (Page {page_n + 1})", callback_data=f"adm:emojis:{page_n}", style="primary", emojis=updated_emojis, icon_key="arrow")],
                ]),
            )
            return True

        if step == "adm_set_support":
            raw_u = text.strip()
            if "t.me/" in raw_u.lower():
                raw_u = raw_u.split("t.me/", 1)[1].strip("/").split("?")[0].split("/")[0]
            clean_u = raw_u.lstrip("@").strip()
            if not re.fullmatch(r"[A-Za-z0-9_]{3,32}", clean_u):
                await self.api.send_message(
                    chat_id,
                    premium_card(
                        emojis,
                        "alert",
                        "Invalid Telegram Username",
                        [
                            "Please send a valid Telegram username (3–32 letters, numbers, or underscores).",
                            "Example: <code>@lakshmanX</code> or <code>lakshmanX</code>",
                        ],
                    ),
                    reply_markup=markup([[btn("Cancel", callback_data="adm:cat:ui", style="danger", emojis=emojis, icon_key="arrow")]]),
                )
                return True
            self.states.pop(user_id, None)
            saved_u = self.db.set_support_username(clean_u)
            await self.send_log("#SUPPORT_ID_UPDATED", "support", self.db.get_user(user_id), [("New Support ID", f"@{saved_u}")])
            await self.api.send_message(
                chat_id,
                premium_card(
                    emojis,
                    "check",
                    "Support ID Updated!",
                    [
                        f"Active Support ID: <b>@{esc_html(saved_u)}</b>",
                        "Updated everywhere — Support Desk, Direct DM button, Help, and all PNG/PDF Receipts!",
                    ],
                ),
                reply_markup=markup([[btn("Back to Admin Room", callback_data="adm:home", style="primary", emojis=emojis, icon_key="admin")]]),
            )
            return True

        if step == "adm_intro_set":
            sticker = message.get("sticker") or {}
            if isinstance(sticker, dict) and sticker.get("file_id"):
                self.states.pop(user_id, None)
                if sticker.get("type") == "custom_emoji" or sticker.get("custom_emoji_id"):
                    cid = str(sticker.get("custom_emoji_id") or "").strip()
                    fb = esc_html(str(sticker.get("emoji") or "✨").strip() or "✨")
                    if cid:
                        self.db.set_setting("start_intro_emoji", f'<tg-emoji emoji-id="{cid}">{fb}</tg-emoji>')
                        self.db.set_setting("start_intro_sticker_id", "")
                    else:
                        self.db.set_setting("start_intro_sticker_id", str(sticker["file_id"]))
                        self.db.set_setting("start_intro_emoji", "")
                else:
                    self.db.set_setting("start_intro_sticker_id", str(sticker["file_id"]))
                    self.db.set_setting("start_intro_emoji", "")
                await self._show_intro_menu(chat_id, None)
                return True

            intro_html = _serialize_intro_html(message)
            if not intro_html:
                await self.api.send_message(
                    chat_id,
                    quote("Send a valid <b>Sticker</b>, <b>Premium 3D Custom Emoji(s)</b> (single or full banner line!), <b>Emoji ID(s)</b>, or <b>Normal Emoji(s)</b>."),
                )
                return True
            self.states.pop(user_id, None)
            self.db.set_setting("start_intro_emoji", intro_html)
            self.db.set_setting("start_intro_sticker_id", "")
            await self._show_intro_menu(chat_id, None)
            return True

        if step == "adm_intro_duration":
            clean_num = text.strip().lower().replace("sec", "").replace("s", "").strip()
            try:
                sec = float(clean_num)
                assert 0.5 <= sec <= 30.0
            except Exception:
                await self.api.send_message(chat_id, quote("Enter a valid duration between <b>0.5</b> and <b>30</b> seconds (e.g. <code>5</code> or <code>3.5</code>)."))
                return True
            self.states.pop(user_id, None)
            saved_sec = self.db.set_start_intro_duration(sec)
            await self.send_log("#INTRO_DURATION_UPDATED", "clock", self.db.get_user(user_id), [("Duration", f"{saved_sec:g}s")])
            await self._show_intro_menu(chat_id, None)
            return True

        if step in ("adm_set_log_ch", "adm_set_bkp_ch"):
            is_log = step == "adm_set_log_ch"
            id_key = "log_channel_id" if is_log else "backup_channel_id"
            title_key = "log_channel_title" if is_log else "backup_channel_title"
            self.states.pop(user_id, None)
            if text == "0":
                self.db.set_setting(id_key, "0")
                self.db.set_setting(title_key, "Not Configured")
                await self.show_admin_category(chat_id, user_id, "logs")
                return True
            fwd = message.get("forward_from_chat")
            ch_id = int(fwd["id"]) if (fwd and fwd.get("id")) else (int(text) if text.lstrip("-").isdigit() else 0)
            if not ch_id:
                await self.api.send_message(chat_id, quote("Forward a message from the channel or send its numeric <code>-100...</code> ID."))
                return True
            try:
                info = await self.api.get_chat(ch_id)
                title = str(info.get("title") or ch_id)
                await self.api.send_message(ch_id, premium_card(emojis, "check", f"{config.BOT_NAME} Channel Linked", [f"Role: <b>{'Main Log Channel' if is_log else 'Dedicated Backup Channel'}</b>", f"Linked by: <code>{user_id}</code>"]))
            except Exception as exc:
                await self.api.send_message(chat_id, quote(f"Cannot post to channel (add bot as Admin first): <code>{esc_html(exc)}</code>"))
                return True
            self.db.set_setting(id_key, str(ch_id))
            self.db.set_setting(title_key, title)
            await self.show_admin_category(chat_id, user_id, "logs")
            return True

        if step == "adm_logo_upload":
            photos = message.get("photo")
            if not photos:
                await self.api.send_message(chat_id, quote("Please send a Photo image for the Brand Logo."))
                return True
            raw = await self.api.download_file_bytes(photos[-1]["file_id"])
            with open(config.BRAND_LOGO_PATH, "wb") as lf:
                lf.write(raw)
            self.db.set_setting("brand_logo_enabled", "1")
            self.states.pop(user_id, None)
            await self._show_logo_menu(chat_id, None)
            return True

        if step == "adm_auto_bkp":
            try:
                mins = int(text)
                assert 0 <= mins <= 10080
            except Exception:
                await self.api.send_message(chat_id, quote("Send minutes between 0 (off) and 10080."))
                return True
            self.db.set_setting("auto_backup_mins", str(mins))
            self.states.pop(user_id, None)
            await self.show_admin_category(chat_id, user_id, "logs")
            return True

        if step == "adm_revive_memory":
            doc = message.get("document")
            if not doc or not str(doc.get("file_name", "")).lower().endswith(".json"):
                await self.api.send_message(chat_id, quote("Please upload a valid <code>.json</code> memory backup file."))
                return True
            self.states.pop(user_id, None)
            try:
                raw = await self.api.download_file_bytes(doc["file_id"])
                counts = restore_full_memory_json(self.db, raw)
                await self.send_log("#MEMORY_REVIVED", "bolt", self.db.get_user(user_id), [("Users", str(counts.get("users", 0))), ("Orders", str(counts.get("orders", 0)))])
                await self.api.send_message(
                    chat_id,
                    premium_card(
                        emojis,
                        "check",
                        "Memory Revived Successfully!",
                        [
                            f"Users Restored: <b>{counts.get('users', 0)}</b>",
                            f"Orders Restored: <b>{counts.get('orders', 0)}</b>",
                            f"Deposits Restored: <b>{counts.get('deposits', 0)}</b>",
                            f"Services Restored: <b>{counts.get('services_cache', 0)}</b>",
                            f"Admins Restored: <b>{counts.get('admins', 0)}</b>",
                        ],
                    ),
                    reply_markup=markup([[btn("Admin Room", callback_data="adm:home", style="primary")]]),
                )
            except Exception as exc:
                await self.api.send_message(chat_id, quote(f"Memory revive failed: <code>{esc_html(exc)}</code>"))
            return True

        if step == "adm_add_admin" and self.db.is_super_owner(user_id):
            tid = await self._resolve_target_user_id(message, text)
            if not tid:
                hint = (
                    f"Telegram does not let bots look up <b>{esc_html(text)}</b> until they press <code>/start</code> once.\n\n"
                    "Do any ONE of these instead:\n"
                    "• Ask them to send <code>/start</code> to this bot once, then send their @username again\n"
                    "• <b>Forward any message</b> from them here (or share their Contact)\n"
                    "• Send their numeric <b>User ID</b> (from @userinfobot)"
                )
                await self.api.send_message(
                    chat_id,
                    premium_card(emojis, "alert", "Could Not Resolve User", [hint]),
                    reply_markup=markup([[btn("Cancel", callback_data="adm:admins_list", style="danger")]]),
                )
                return True
            self.states[user_id] = {"step": "adm_powers_edit", "target_id": tid, "powers": set(self.db.get_admin_powers(tid) or ["orders", "catalog"])}
            await self._show_admin_powers_grid(chat_id, None, user_id, tid)
            return True

        if step == "adm_transfer_owner" and self.db.is_super_owner(user_id):
            new_owner = await self._resolve_target_user_id(message, text)
            if not new_owner:
                await self.api.send_message(chat_id, quote("Send a numeric Telegram User ID, forward a message from the new owner, or use a known @username."))
                return True
            self.db.set_setting("super_owner_id", str(new_owner))
            self.db.upsert_admin(new_owner, [p[0] for p in config.ALL_ADMIN_POWERS], user_id)
            self.states.pop(user_id, None)
            await self.send_log("#OWNERSHIP_TRANSFERRED", "crown", self.db.get_user(user_id), [("New Super Owner", str(new_owner))])
            await self.api.send_message(chat_id, premium_card(emojis, "crown", "Ownership Transferred", [f"New Super Owner ID: <code>{new_owner}</code>"]))
            return True

        if step == "adm_reply_ticket":
            target_uid = int(st["target_uid"])
            self.states.pop(user_id, None)
            try:
                await self.api.send_message(target_uid, premium_card(emojis, "support", "Support Reply from Admin", [esc_html(text)]))
                await self.api.send_message(chat_id, quote(f"Reply delivered to User <code>{target_uid}</code>."))
            except Exception as exc:
                await self.api.send_message(chat_id, quote(f"Failed to send reply: <code>{esc_html(exc)}</code>"))
            return True

        return False

    async def _resolve_target_user_id(self, message: dict[str, Any], text: str) -> int | None:
        """Resolve a Telegram user ID from forwarded message, shared contact, numeric ID, DB @username, or getChat."""
        # 1. Forwarded message (Bot API 7+ forward_origin or legacy forward_from)
        fwd_origin = message.get("forward_origin")
        if isinstance(fwd_origin, dict) and fwd_origin.get("type") == "user":
            sender = fwd_origin.get("sender_user") or {}
            if sender.get("id"):
                return int(sender["id"])
        fwd_from = message.get("forward_from")
        if isinstance(fwd_from, dict) and fwd_from.get("id"):
            return int(fwd_from["id"])

        # 2. Shared contact
        contact = message.get("contact")
        if isinstance(contact, dict) and contact.get("user_id"):
            return int(contact["user_id"])

        clean = (text or "").strip()
        if not clean:
            return None

        # 3. Direct numeric User ID
        if clean.isdigit():
            return int(clean)

        # 4. Known @username in bot DB
        target = self.db.find_user_by_query(clean)
        if target:
            return int(target["user_id"])

        # 5. Best-effort Telegram API lookup (works for public chats/known users)
        handle = clean if clean.startswith("@") else f"@{clean}"
        try:
            chat = await self.api.get_chat(handle)
            if isinstance(chat, dict) and chat.get("id") and int(chat["id"]) > 0:
                return int(chat["id"])
        except Exception:
            pass
        return None

    # ==================== ADMIN VIEW HELPERS ====================
    async def _execute_service_stop(self, chat_id: int, user_id: int, msg_id: int | None, reason: str) -> None:
        emojis = self.db.get_emojis()
        self.db.set_setting("service_stopped", "1")
        notice = premium_card(emojis, "alert", f"{config.BOT_NAME} — Maintenance Notice", [esc_html(reason)], footer=f"Support: @{self.db.get_owner_username()}")
        sent = await self._broadcast_raw(self.db.list_all_user_ids(), notice)
        await self.send_log("#BOT_SERVICES_STOPPED", "alert", self.db.get_user(user_id), [("Reason", reason), ("Notified", str(sent))])
        await self.show_admin_home(chat_id, user_id, msg_id)

    async def _broadcast_raw(
        self,
        user_ids: list[int],
        text: str,
        reply_markup: dict[str, Any] | None = None,
        photo_file_id: str | None = None,
    ) -> int:
        sent = 0
        for uid in user_ids:
            try:
                if photo_file_id:
                    await self.api.send_photo(uid, photo_file_id, text, reply_markup=reply_markup)
                else:
                    await self.api.send_message(uid, text, reply_markup=reply_markup)
                sent += 1
                await asyncio.sleep(0.05)
            except Exception:
                continue
        return sent

    def _build_log_order_card(self, order: dict[str, Any], updated_by: str = "") -> tuple[str, dict[str, Any] | None]:
        emojis = self.db.get_emojis()
        st = str(order.get("status", "pending")).lower()
        is_diamond = str(order.get("payment_currency") or "coins") == "diamonds"
        customer = self.db.get_user(int(order["user_id"]))
        uname = f"@{customer['username']}" if customer.get("username") else "None"
        o_coins = float(order.get("charged_coins") or self.db.inr_to_coins(float(order.get("charged_amount", 0.0))))
        paid_str = (
            f"{self.db.fmt_diamonds(float(order.get('charged_diamonds', 0.0)))} (FREE Diamond Store)"
            if is_diamond
            else f"{self.db.fmt_coins(o_coins)} (₹{float(order.get('charged_amount', 0.0)):.2f})"
        )
        badge_map = {
            "pending": ("cart", "PENDING"),
            "processing": ("bolt", "UNDER PROCESS"),
            "completed": ("check", "COMPLETED"),
            "refunded": ("cross", "REFUNDED"),
        }
        icon_k, status_lbl = badge_map.get(st, ("cart", st.upper()))
        lines = [
            f"Order ID: <code>#{order['order_code']}</code> | Status: <b>{status_lbl}</b>",
            f"Customer: <b>{esc_html(customer.get('full_name') or 'User')}</b> ({esc_html(uname)}) | ID: <code>{order['user_id']}</code>",
            f"Service: <b>#{order['service_id']} — {esc_html(order['service_name'])}</b>",
            f"Target Link: <code>{esc_html(order['link'])}</code>",
            f"Quantity: <b>{int(order['quantity']):,}</b>",
            f"User Paid: <b>{paid_str}</b>",
        ]
        if not is_diamond:
            lines.append(f"Provider Cost: <b>₹{float(order['provider_cost']):.2f}</b> | Profit: <b>₹{float(order['profit']):.2f}</b>")
        lines.append(f"Time: <code>{esc_html(str(order.get('updated_at') or order.get('created_at') or config.full_date_ist()))}</code>")
        if updated_by:
            lines.append(f"Updated By: <b>{esc_html(updated_by)}</b>")

        card = premium_card(emojis, icon_k, f"#NEW_ORDER | #{order['order_code']} — {status_lbl}", lines)
        if st == "pending":
            kb = markup([
                [
                    btn("Under Process", callback_data=f"adm:ord:{order['order_code']}:processing", style="primary", emojis=emojis, icon_key="clock"),
                    btn("Mark Completed", callback_data=f"adm:ord:{order['order_code']}:completed", style="success", emojis=emojis, icon_key="check"),
                ],
                [btn("Cancel & Refund", callback_data=f"adm:ord:{order['order_code']}:refunded", style="danger", emojis=emojis, icon_key="cross")],
            ])
        elif st == "processing":
            kb = markup([
                [
                    btn("Mark Completed", callback_data=f"adm:ord:{order['order_code']}:completed", style="success", emojis=emojis, icon_key="check"),
                    btn("Cancel & Refund", callback_data=f"adm:ord:{order['order_code']}:refunded", style="danger", emojis=emojis, icon_key="cross"),
                ],
            ])
        else:
            kb = None
        return card, kb

    async def _show_pending_orders(self, chat_id: int, msg_id: int | None) -> None:
        emojis = self.db.get_emojis()
        orders = self.db.list_pending_orders(12)
        if not orders:
            text = premium_card(emojis, "check", "Pending Orders Queue", ["All pending orders are cleared!"])
            await self._send_or_edit(chat_id, msg_id, text, markup([[btn("Admin Home", callback_data="adm:home", style="primary")]]))
            return
        lines = [
            f"Tap any order below to open full details & mark <b>Under Process</b>, <b>Completed</b>, or <b>Refund</b>:",
            "",
        ]
        rows: list[list[dict[str, Any]]] = []
        for o in orders:
            is_d = str(o.get("payment_currency") or "coins") == "diamonds"
            tag = "⚙️" if o["status"] == "processing" else "⏳"
            paid = self.db.fmt_diamonds(o.get("charged_diamonds", 0.0)) if is_d else self.db.fmt_coins(o.get("charged_coins") or self.db.inr_to_coins(o["charged_amount"]))
            lines.append(f"{tag} <b>#{o['order_code']}</b> · {esc_html(o['service_name'][:32])} · <b>{o['quantity']:,}</b> ({paid})")
            rows.append([
                btn(f"{tag} #{o['order_code']} · {o['service_name'][:22]} ({o['quantity']:,})", callback_data=f"adm:ord_view:{o['order_code']}", style="primary" if o["status"] == "pending" else "success")
            ])
        rows.append([btn("Refresh Queue", callback_data="adm:orders", style="success", emojis=emojis, icon_key="bolt"), btn("Admin Home", callback_data="adm:home", style="danger")])
        await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "clock", f"Pending Orders ({len(orders)})", lines), markup(rows))

    async def _show_single_order_admin(self, chat_id: int, msg_id: int | None, order: dict[str, Any]) -> None:
        emojis = self.db.get_emojis()
        card_txt, _ = self._build_log_order_card(order)
        st = str(order.get("status", "pending")).lower()
        rows: list[list[dict[str, Any]]] = []
        if st == "pending":
            rows.append([
                btn("Under Process", callback_data=f"adm:ord:{order['order_code']}:processing", style="primary", emojis=emojis, icon_key="clock"),
                btn("Mark Completed", callback_data=f"adm:ord:{order['order_code']}:completed", style="success", emojis=emojis, icon_key="check"),
            ])
            rows.append([btn("Cancel & Refund", callback_data=f"adm:ord:{order['order_code']}:refunded", style="danger", emojis=emojis, icon_key="cross")])
        elif st == "processing":
            rows.append([
                btn("Mark Completed", callback_data=f"adm:ord:{order['order_code']}:completed", style="success", emojis=emojis, icon_key="check"),
                btn("Cancel & Refund", callback_data=f"adm:ord:{order['order_code']}:refunded", style="danger", emojis=emojis, icon_key="cross"),
            ])
        rows.append([btn("Back to Pending Orders", callback_data="adm:orders", style="primary"), btn("Admin Home", callback_data="adm:home", style="danger")])
        await self._send_or_edit(chat_id, msg_id, card_txt, markup(rows))

    async def _notify_order_status(self, order: dict[str, Any], admin_id: int, skip_new_log: bool = False) -> None:
        emojis = self.db.get_emojis()
        st = order["status"]
        tag = f"#ORDER_{st.upper()}"
        is_d = str(order.get("payment_currency") or "coins") == "diamonds"
        o_coins = float(order.get("charged_coins") or self.db.inr_to_coins(float(order.get("charged_amount", 0.0))))
        paid_txt = self.db.fmt_diamonds(order.get("charged_diamonds", 0.0)) if is_d else f"{self.db.fmt_coins(o_coins)} (₹{order['charged_amount']:.2f})"
        if not skip_new_log:
            await self.send_log(
                tag,
                "check" if st == "completed" else ("cross" if st == "refunded" else "clock"),
                self.db.get_user(admin_id),
                [
                    ("Order Code", order["order_code"]),
                    ("Customer ID", str(order["user_id"])),
                    ("Service", f"#{order['service_id']} {order['service_name'][:45]}"),
                    ("Qty / Paid", f"{order['quantity']:,} / {paid_txt}"),
                ],
            )
        if st == "processing":
            msg = premium_card(emojis, "bolt", f"Order #{order['order_code']} Under Process", [f"Service: <b>{esc_html(order['service_name'])}</b>", f"Quantity: <b>{order['quantity']:,}</b>", "Your order is now actively being fulfilled by our team."])
        elif st == "completed":
            msg = premium_card(emojis, "check", f"Order #{order['order_code']} Completed!", [f"Service: <b>{esc_html(order['service_name'])}</b>", f"Quantity: <b>{order['quantity']:,}</b>", "Delivery is complete. Thank you for ordering with us!"])
        else:
            u = self.db.get_user(int(order["user_id"]))
            if is_d:
                ref_d = float(order.get("refunded_diamonds") or order.get("charged_diamonds") or 0.0)
                msg = premium_card(
                    emojis,
                    "cross",
                    f"Order #{order['order_code']} Refunded",
                    [
                        f"Refunded: <b>+{self.db.fmt_diamonds(ref_d)}</b> back to your Diamond wallet.",
                        f"Updated Diamonds: <b>{self.db.fmt_diamonds(u.get('diamonds', 0.0))}</b>",
                    ],
                )
            else:
                ref_coins = float(order.get("refunded_coins") or o_coins)
                msg = premium_card(
                    emojis,
                    "cross",
                    f"Order #{order['order_code']} Refunded",
                    [
                        f"Refunded: <b>+{self.db.fmt_coins(ref_coins)}</b> (₹{order['charged_amount']:.2f} fair value at current rate).",
                        f"Updated Balance: <b>{self.db.fmt_coins(u['balance'])}</b>",
                    ],
                )
        try:
            await self.api.send_message(int(order["user_id"]), msg)
        except Exception:
            pass

    async def _show_pending_upi(self, chat_id: int, msg_id: int | None) -> None:
        emojis = self.db.get_emojis()
        deps = self.db.list_pending_deposits(6)
        if not deps:
            await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "check", "Pending UPI Payments", ["No pending UPI transactions right now."]), markup([[btn("Back", callback_data="adm:cat:economy", style="primary")]]))
            return
        lines = [
            f"• <code>{d['order_id']}</code> | User <code>{d['user_id']}</code> | <b>₹{d['amount']:.2f}</b> -> <b>{self.db.fmt_coins(float(d.get('coins_credited') or self.db.inr_to_coins(float(d['amount']))))}</b>"
            for d in deps
        ]
        rows = [
            [
                btn(f"Approve ₹{config.fmt_num(d['amount'])} ({d['order_id'][-6:]})", callback_data=f"adm:upi_ok:{d['order_id']}", style="success", emojis=emojis, icon_key="check"),
                btn("Cancel", callback_data=f"adm:upi_cancel:{d['order_id']}", style="danger", emojis=emojis, icon_key="cross"),
            ]
            for d in deps
        ]
        rows.append([btn("Back", callback_data="adm:cat:economy", style="primary")])
        await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "clock", f"Pending UPI Requests ({len(deps)})", lines), markup(rows))

    async def _show_coin_settings(self, chat_id: int, msg_id: int | None) -> None:
        emojis = self.db.get_emojis()
        rate = self.db.get_coins_per_inr()
        cn = self.db.get_coin_name()
        packs = self.db.get_deposit_packs()
        fair_on = self.db.is_fair_revalue_enabled()
        lines = [
            f"Currency Label: <b>{esc_html(cn)}</b>",
            f"Exchange Rate: <b>₹1 = {self.db.fmt_coins(rate)}</b> | <b>₹100 = {self.db.fmt_coins(round(100 * rate, 2))}</b>",
            f"Global Margin: <b>+{self.db.get_margin_percent():g}%</b> (auto-applied to all {cn} prices)",
            f"Fair Wallet Auto-Revalue: <b>{'ON ✅ (Exact ₹ value preserved)' if fair_on else 'OFF ❌'}</b>",
            "",
            "<b>Live Deposit Pack List (with Active Bonuses):</b>",
        ]
        for p in packs:
            brk = self.db.calculate_deposit_coins_breakdown(p)
            b_tag = f" (+{brk['tier_pct'] + brk['flash_pct']:g}% Bonus)" if brk["total_bonus_coins"] > 0 else ""
            lines.append(f"• ₹{p:,} → <b>{self.db.fmt_coins(brk['total_coins'])}</b>{b_tag}")
        kb = markup([
            [btn(f"Set {cn} Rate (₹ -> {cn})", callback_data="adm:set_coin_rate", style="success", emojis=emojis, icon_key="fire")],
            [btn(f"Fair Auto-Revalue: {'ON ✅' if fair_on else 'OFF ❌'}", callback_data="adm:toggle_fair_reval", style="success" if fair_on else "danger", emojis=emojis, icon_key="shield")],
            [
                btn("Edit Deposit Packs", callback_data="adm:set_dep_packs", style="primary", emojis=emojis, icon_key="wallet"),
                btn("Rename Label", callback_data="adm:set_coin_name", style="primary", emojis=emojis, icon_key="star"),
            ],
            [btn("Back", callback_data="adm:cat:economy", style="danger")],
        ])
        await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "fire", f"{cn} Pricing & Deposit Packs", lines, footer="With Fair Auto-Revalue ON, changing rate scales all existing wallets to keep their exact ₹ value!"), kb)

    async def _show_dep_tiers_menu(self, chat_id: int, msg_id: int | None) -> None:
        emojis = self.db.get_emojis()
        tiers = self.db.get_deposit_bonus_tiers()
        lines = [
            "Reward users with automatic extra bonus Coins when they deposit higher amounts:",
            "",
        ]
        rows: list[list[dict[str, Any]]] = [[btn("Add / Edit Bonus Tier", callback_data="adm:dep_tier_add", style="success", emojis=emojis, icon_key="star")]]
        if not tiers:
            lines.append("No deposit bonus tiers configured yet.")
        else:
            for t in tiers:
                lines.append(f"• Deposit <b>₹{config.fmt_num(t['min_inr'])}+</b> → <b>+{t['bonus_pct']:g}% Extra {esc_html(self.db.get_coin_name())}</b>")
                rows.append([btn(f"Delete ₹{config.fmt_num(t['min_inr'])}+ (+{t['bonus_pct']:g}%)", callback_data=f"adm:dep_tier_del:{t['min_inr']}", style="danger", emojis=emojis, icon_key="cross")])
            rows.append([btn("Clear All Tiers", callback_data="adm:dep_tier_clear", style="danger")])
        rows.append([btn("Back", callback_data="adm:cat:economy", style="primary")])
        await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "star", "Deposit Volume Bonus Tiers", lines), markup(rows))

    async def _show_flash_menu(self, chat_id: int, msg_id: int | None) -> None:
        emojis = self.db.get_emojis()
        f = self.db.get_flash_offer()
        if f["active"]:
            mode_lbl = "Extra Bonus on UPI Deposits" if f["mode"] == "deposit_bonus" else "Flat Discount on All Orders"
            lines = [
                f"Status: <b>ACTIVE 🔥</b>",
                f"Event Heading: <b>{esc_html(f['heading'] or 'Limited-Time Offer (Generic)')}</b>",
                f"Offer Type: <b>{mode_lbl}</b>",
                f"Percentage: <b>{'+' if f['mode'] == 'deposit_bonus' else '-'}{f['percent']:g}%</b>",
            ]
        else:
            lines = [
                "Status: <b>OFF</b>",
                "Pick one of the 2 offer modes below, set %, optionally add a Custom Event Heading, and apply — all users will automatically receive a live broadcast!",
            ]
        rows = [
            [btn("Extra % Bonus on UPI Deposits", callback_data="adm:flash_setup_deposit", style="success", emojis=emojis, icon_key="wallet")],
            [btn("Flat % Discount on All Orders", callback_data="adm:flash_setup_discount", style="primary", emojis=emojis, icon_key="fire")],
        ]
        if f["active"]:
            rows.append([btn("Turn OFF Active Offer", callback_data="adm:flash_off", style="danger", emojis=emojis, icon_key="cross")])
        rows.append([btn("Back", callback_data="adm:cat:economy", style="danger")])
        await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "bolt", "Flash Sale & Festival Offer Mode", lines), markup(rows))

    async def _apply_and_broadcast_flash_offer(
        self, chat_id: int, msg_id: int | None, admin_id: int, mode: str, pct: float, heading: str
    ) -> None:
        emojis = self.db.get_emojis()
        offer = self.db.set_flash_offer(mode, pct, heading)
        cn = self.db.get_coin_name()
        is_dep = mode == "deposit_bonus"
        if heading:
            title = f"{heading} — {'EXTRA BONUS' if is_dep else 'MEGA DISCOUNT'}!"
            body = [
                f"<b>{esc_html(heading)}</b> ke liye special offer live ho gaya hai!",
                f"{'Har UPI Deposit par milega' if is_dep else 'Sabhi SMM Services par milega'}: <b>{'+' + config.fmt_num(pct) + '% Extra Bonus ' + esc_html(cn) if is_dep else 'Flat ' + config.fmt_num(pct) + '% OFF'}</b>!",
                "Abhi tap karein aur limited-time event ka fayda uthayein!",
            ]
        else:
            title = "Limited-Time Flash Offer Live!"
            body = [
                "<b>Limited-Time Offer</b> abhi live hai!",
                f"{'Har UPI Deposit par milega' if is_dep else 'Sabhi SMM Services par milega'}: <b>{'+' + config.fmt_num(pct) + '% Extra Bonus ' + esc_html(cn) if is_dep else 'Flat ' + config.fmt_num(pct) + '% OFF'}</b>!",
                "Jaldi grab karein — offer kisi bhi waqt band ho sakta hai!",
            ]
        bcast_card = premium_card(emojis, "fire", title, body)
        bcast_kb = markup([[btn(f"Add {cn} Now" if is_dep else "Order Now with Discount", callback_data="menu:deposit" if is_dep else "menu:apps", style="success", emojis=emojis, icon_key="bolt")]])
        sent = await self._broadcast_raw(self.db.list_all_user_ids(), bcast_card, bcast_kb)
        await self.send_log(
            "#FLASH_OFFER_ACTIVATED",
            "fire",
            self.db.get_user(admin_id),
            [
                ("Heading", heading or "Limited-Time Offer (Generic)"),
                ("Offer", f"+{pct:g}% UPI Bonus" if is_dep else f"-{pct:g}% Order Discount"),
                ("Broadcasted To", f"{sent} users"),
            ],
        )
        await self._send_or_edit(
            chat_id,
            msg_id,
            premium_card(
                emojis,
                "check",
                "Offer Live & Broadcast Sent!",
                [
                    f"Event: <b>{esc_html(offer['heading'] or 'Limited-Time Offer')}</b>",
                    f"Value: <b>{'+' if is_dep else '-'}{pct:g}%</b> ({'UPI Deposit Bonus' if is_dep else 'Order Discount'})",
                    f"Delivered to: <b>{sent}</b> members!",
                ],
            ),
            markup([[btn("Flash Offer Menu", callback_data="adm:flash_menu", style="primary"), btn("Admin Home", callback_data="adm:home", style="danger")]]),
        )

    async def _show_checkin_menu(self, chat_id: int, msg_id: int | None) -> None:
        emojis = self.db.get_emojis()
        cfg = self.db.get_checkin_config()
        cn = self.db.get_coin_name()
        day_max = round(cfg["base_coins"] + (cfg["max_streak"] - 1) * cfg["streak_step"], 2)
        lines = [
            f"Status: <b>{'ENABLED ✅' if cfg['enabled'] else 'DISABLED ❌'}</b>",
            f"Day 1 Reward: <b>{self.db.fmt_coins(cfg['base_coins'])}</b>",
            f"Daily Streak Step: <b>+{self.db.fmt_coins(cfg['streak_step'])}</b> / day",
            f"Max Streak Cap: <b>Day {cfg['max_streak']}</b> (<b>{self.db.fmt_coins(day_max)}</b>/day)",
        ]
        kb = markup([
            [btn("Disable Check-In" if cfg["enabled"] else "Enable Check-In", callback_data="adm:checkin_toggle", style="danger" if cfg["enabled"] else "success")],
            [
                btn(f"Day 1 {cn}", callback_data="adm:checkin_base", style="primary", emojis=emojis, icon_key="gift"),
                btn("Streak +Step", callback_data="adm:checkin_step", style="primary", emojis=emojis, icon_key="fire"),
            ],
            [btn(f"Max Streak ({cfg['max_streak']}d)", callback_data="adm:checkin_max", style="primary", emojis=emojis, icon_key="star")],
            [btn("Back", callback_data="adm:cat:economy", style="danger")],
        ])
        await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "gift", "Daily Check-In Streak Rewards", lines), kb)

    async def _show_transfer_menu(self, chat_id: int, msg_id: int | None) -> None:
        emojis = self.db.get_emojis()
        cfg = self.db.get_transfer_config()
        lines = [
            f"User-to-User Transfers: <b>{'ENABLED ✅' if cfg['enabled'] else 'DISABLED ❌'}</b>",
            f"Transfer Fee: <b>{cfg['fee_pct']:g}%</b> (charged on sender)",
            f"Minimum Transfer: <b>{self.db.fmt_coins(cfg['min_coins'])}</b>",
        ]
        kb = markup([
            [btn("Disable Transfers" if cfg["enabled"] else "Enable Transfers", callback_data="adm:transfer_toggle", style="danger" if cfg["enabled"] else "success")],
            [
                btn(f"Set Fee ({cfg['fee_pct']:g}%)", callback_data="adm:transfer_fee", style="success", emojis=emojis, icon_key="wallet"),
                btn("Set Min Amount", callback_data="adm:transfer_min", style="primary", emojis=emojis, icon_key="chart"),
            ],
            [btn("Back", callback_data="adm:cat:economy", style="danger")],
        ])
        await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "wallet", "User-to-User Coin Transfer Settings", lines), kb)

    async def _show_promos_menu(self, chat_id: int, msg_id: int | None, notice: str = "") -> None:
        emojis = self.db.get_emojis()
        promos = self.db.list_promos(8)
        user_buy_on = self.db.get_int("user_gift_buy_enabled", 1) == 1
        lines = [f"<b>{esc_html(notice)}</b>"] if notice else []
        lines.append(f"Normal User Gift Code Buying: <b>{'ENABLED ✅' if user_buy_on else 'DISABLED ❌'}</b>")
        rows: list[list[dict[str, Any]]] = [
            [btn("Create New Promo Code", callback_data="adm:promo_new", style="success", emojis=emojis, icon_key="gift")],
            [btn(f"User Gift Buy: {'ON ✅' if user_buy_on else 'OFF ❌'}", callback_data="adm:toggle_user_gift", style="primary" if user_buy_on else "danger", emojis=emojis, icon_key="wallet")],
        ]
        if not promos:
            lines.append("No promo codes created yet.")
        else:
            for p in promos:
                lines.append(f"• <code>{p['code']}</code> — <b>{self.db.fmt_coins(p['amount'])}</b> ({p['current_uses']}/{p['max_uses']} used)")
                rows.append([
                    btn(f"Broadcast {p['code']}", callback_data=f"adm:promo_cast:{p['code']}", style="primary", emojis=emojis, icon_key="fire"),
                    btn("Delete", callback_data=f"adm:promo_del:{p['code']}", style="danger", emojis=emojis, icon_key="cross"),
                ])
        rows.append([btn("Back", callback_data="adm:cat:economy", style="danger")])
        await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "gift", "Promo Codes & User Gift Buy", lines), markup(rows))

    async def _show_app_margins(self, chat_id: int, msg_id: int | None) -> None:
        emojis = self.db.get_emojis()
        global_m = self.db.get_margin_percent()
        overrides = self.db.get_app_margins()
        lines = [f"Global Default Margin: <b>+{global_m:g}%</b>", "Tap any Social App below to set a custom margin % or reset it:"]
        rows: list[list[dict[str, Any]]] = []
        keys = ordered_app_keys()
        for idx in range(0, len(keys), 2):
            row = []
            for app_key in keys[idx : idx + 2]:
                lbl, icon = get_app_meta(app_key)
                if app_key in overrides:
                    tag = f"+{overrides[app_key]:g}% ★"
                    st = "success"
                else:
                    tag = f"+{global_m:g}%"
                    st = "primary"
                row.append(btn(f"{lbl} ({tag})", callback_data=f"adm:app_margin_set:{app_key}", style=st, emojis=emojis, icon_key=icon))
            rows.append(row)
        rows.append([btn("Back", callback_data="adm:cat:orders", style="danger")])
        await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "chart", "Per-App Custom Profit Margins", lines), markup(rows))

    async def _show_pin_hide_menu(self, chat_id: int, msg_id: int | None) -> None:
        emojis = self.db.get_emojis()
        pinned = self.db.get_pinned_services()
        hidden = sorted(self.db.get_hidden_services())
        pin_txt = ", ".join(f"#{i}" for i in pinned[:12]) if pinned else "None (auto-picks top services)"
        if len(pinned) > 12:
            pin_txt += f" (+{len(pinned) - 12} more)"
        hid_txt = ", ".join(f"#{i}" for i in hidden[:15]) if hidden else "None"
        if len(hidden) > 15:
            hid_txt += f" (+{len(hidden) - 15} more)"
        text = premium_card(
            emojis,
            "alert",
            "Hide / Unhide Services & Best Sellers",
            [
                f"Hidden Services ({len(hidden)}): <code>{hid_txt}</code>",
                f"Pinned Best Sellers ({len(pinned)}): <code>{pin_txt}</code>",
                "",
                "<b>4 Easy Ways to Hide Any Service:</b>",
                "• <b>Browse by App</b> — 1-tap Hide/Unhide from any list",
                "• <b>Search Service</b> — search by name or ID & tap to hide",
                "• <b>Type Service ID(s)</b> — hide 1 or multiple IDs at once",
                "• <b>Direct on Service Page</b> — open any service as user & tap Hide!",
            ],
            footer="Hidden services immediately disappear from Catalog, Search, Best Sellers, Favorites & Orders.",
        )
        kb = markup([
            [btn("Browse Apps to Hide / Unhide", callback_data="adm:hide_apps", style="danger", emojis=emojis, icon_key="cart")],
            [
                btn("Search to Hide / Unhide", callback_data="adm:hide_search", style="primary", emojis=emojis, icon_key="fire"),
                btn("Hide by ID(s)", callback_data="adm:hide_prompt", style="danger", emojis=emojis, icon_key="alert"),
            ],
            [btn(f"View Hidden Services List ({len(hidden)})", callback_data="adm:hide_list:0", style="primary", emojis=emojis, icon_key="cross")],
            [btn("Pin / Unpin Best Seller ID", callback_data="adm:pin_prompt", style="success", emojis=emojis, icon_key="star")],
            [btn("Back to Orders & Catalog", callback_data="adm:cat:orders", style="primary"), btn("Admin Room", callback_data="adm:home", style="danger")],
        ])
        await self._send_or_edit(chat_id, msg_id, text, kb)

    async def _show_hide_apps_menu(self, chat_id: int, msg_id: int | None) -> None:
        emojis = self.db.get_emojis()
        app_counts = self.db.get_all_app_counts()
        ordered = [(ak, app_counts[ak]) for ak in ordered_app_keys() if ak in app_counts]
        rows: list[list[dict[str, Any]]] = []
        for idx in range(0, len(ordered), 2):
            row = []
            for ak, (tot, hid) in ordered[idx : idx + 2]:
                lbl, icon = get_app_meta(ak)
                tag = f"{tot} · 🚫{hid}" if hid > 0 else f"{tot}"
                row.append(btn(f"{lbl} ({tag})", callback_data=f"adm:hide_app:{ak}", style="danger" if hid > 0 else "primary", emojis=emojis, icon_key=icon))
            rows.append(row)
        rows.append([btn("Back to Hide Manager", callback_data="adm:pin_hide", style="danger")])
        text = premium_card(
            emojis,
            "alert",
            "Browse App -> Hide / Unhide Services",
            [
                "Select any social app to browse its services and 1-tap Hide or Unhide them from users.",
                "Red apps already have one or more hidden services (🚫 count shown).",
            ],
        )
        await self._send_or_edit(chat_id, msg_id, text, markup(rows))

    async def _show_hide_sub_menu(self, chat_id: int, msg_id: int | None, app_key: str) -> None:
        emojis = self.db.get_emojis()
        app_label, app_icon = get_app_meta(app_key)
        sub_counts = self.db.get_all_subservice_counts(app_key)
        ordered = [(sk, sub_counts[sk]) for sk in ordered_sub_keys(app_key) if sk in sub_counts]
        rows: list[list[dict[str, Any]]] = []
        for idx in range(0, len(ordered), 2):
            row = []
            for sk, (tot, hid) in ordered[idx : idx + 2]:
                lbl = get_subservice_label(app_key, sk)
                tag = f"{tot} · 🚫{hid}" if hid > 0 else f"{tot}"
                row.append(btn(f"{lbl} ({tag})", callback_data=f"adm:hide_sub:{app_key}:{sk}:0", style="danger" if hid > 0 else "primary", emojis=emojis, icon_key=app_icon))
            rows.append(row)
        rows.append([btn("All Apps", callback_data="adm:hide_apps", style="primary"), btn("Hide Manager", callback_data="adm:pin_hide", style="danger")])
        text = premium_card(
            emojis,
            app_icon,
            f"Hide Services -> {app_label}",
            [f"Choose a <b>{esc_html(app_label)}</b> category to toggle visibility for individual services:"],
        )
        await self._send_or_edit(chat_id, msg_id, text, markup(rows))

    async def _show_hide_services_page(self, chat_id: int, msg_id: int | None, app_key: str, sub_key: str, page: int = 0) -> None:
        emojis = self.db.get_emojis()
        app_label, app_icon = get_app_meta(app_key)
        sub_label = get_subservice_label(app_key, sub_key)
        items = self.db.list_all_services_by_app_sub(app_key, sub_key)
        hidden = self.db.get_hidden_services()
        per_page = 8
        total_pages = max(1, (len(items) + per_page - 1) // per_page)
        page = max(0, min(page, total_pages - 1))
        chunk = items[page * per_page : (page + 1) * per_page]

        lines: list[str] = ["Tap any service button below to <b>instant-toggle</b> 🚫 Hidden / ✅ Visible:"]
        rows: list[list[dict[str, Any]]] = []
        for svc in chunk:
            sid = int(svc["service_id"])
            is_h = sid in hidden
            badge = "🚫 HIDDEN" if is_h else "✅ LIVE"
            lines.append(f"• {badge} <b>#{sid}</b> — {esc_html(svc['name'][:52])}")
            rows.append([
                btn(
                    f"{'🚫 HIDDEN' if is_h else '✅ LIVE'} #{sid} — {svc['name'][:26]}",
                    callback_data=f"adm:hide_tog:{sid}:{app_key}:{sub_key}:{page}",
                    style="danger" if is_h else "success",
                )
            ])
        nav = []
        if page > 0:
            nav.append(btn("Prev", callback_data=f"adm:hide_sub:{app_key}:{sub_key}:{page - 1}", style="primary"))
        if page + 1 < total_pages:
            nav.append(btn("Next", callback_data=f"adm:hide_sub:{app_key}:{sub_key}:{page + 1}", style="primary"))
        if nav:
            rows.append(nav)
        rows.append([btn(f"{app_label} Categories", callback_data=f"adm:hide_app:{app_key}", style="primary"), btn("Hide Manager", callback_data="adm:pin_hide", style="danger")])
        text = premium_card(emojis, app_icon, f"Visibility: {app_label} -> {sub_label} ({page + 1}/{total_pages})", lines)
        await self._send_or_edit(chat_id, msg_id, text, markup(rows))

    async def _show_hidden_list_page(self, chat_id: int, msg_id: int | None, page: int = 0) -> None:
        emojis = self.db.get_emojis()
        hidden_ids = sorted(self.db.get_hidden_services())
        per_page = 8
        total_pages = max(1, (len(hidden_ids) + per_page - 1) // per_page)
        page = max(0, min(page, total_pages - 1))
        chunk = hidden_ids[page * per_page : (page + 1) * per_page]

        lines: list[str] = []
        rows: list[list[dict[str, Any]]] = []
        if not chunk:
            lines.append("No services are currently hidden. All synced services are visible to users.")
        else:
            lines.append("Tap any hidden service below to <b>Unhide</b> it immediately:")
            for sid in chunk:
                svc = self.db.get_service(sid)
                sname = svc["name"][:48] if svc else "Not in current catalog sync"
                lines.append(f"• 🚫 <b>#{sid}</b> — {esc_html(sname)}")
                rows.append([btn(f"✅ Unhide #{sid} — {sname[:26]}", callback_data=f"adm:hide_unhide:{sid}:{page}", style="success")])
        nav = []
        if page > 0:
            nav.append(btn("Prev", callback_data=f"adm:hide_list:{page - 1}", style="primary"))
        if page + 1 < total_pages:
            nav.append(btn("Next", callback_data=f"adm:hide_list:{page + 1}", style="primary"))
        if nav:
            rows.append(nav)
        rows.append([btn("Hide More Services", callback_data="adm:hide_apps", style="danger"), btn("Back", callback_data="adm:pin_hide", style="primary")])
        text = premium_card(emojis, "alert", f"All Hidden Services ({len(hidden_ids)}) — Page {page + 1}/{total_pages}", lines)
        await self._send_or_edit(chat_id, msg_id, text, markup(rows))

    async def _show_hide_search_results(self, chat_id: int, msg_id: int | None, query: str) -> None:
        emojis = self.db.get_emojis()
        results = self.db.search_all_services(query, 10)
        hidden = self.db.get_hidden_services()
        lines: list[str] = []
        rows: list[list[dict[str, Any]]] = []
        if not results:
            lines.append(f"No services matched <code>{esc_html(query)}</code>.")
            lines.append("Tip: You can still hide any Service ID directly using <b>Hide by ID(s)</b>.")
        else:
            lines.append(f"Found <b>{len(results)}</b> matching service(s). Tap to 1-tap Hide / Unhide:")
            for svc in results:
                sid = int(svc["service_id"])
                is_h = sid in hidden
                lines.append(f"• {'🚫 HIDDEN' if is_h else '✅ LIVE'} <b>#{sid}</b> — {esc_html(svc['name'][:50])}")
                rows.append([
                    btn(
                        f"{'🚫 HIDDEN' if is_h else '✅ LIVE'} #{sid} — {svc['name'][:26]}",
                        callback_data=f"adm:hide_search_tog:{sid}",
                        style="danger" if is_h else "success",
                    )
                ])
        rows.append([btn("Search Again", callback_data="adm:hide_search", style="primary"), btn("Hide Manager", callback_data="adm:pin_hide", style="danger")])
        text = premium_card(emojis, "fire", f"Hide Search: {query[:28]}", lines)
        await self._send_or_edit(chat_id, msg_id, text, markup(rows))

    async def _show_diamond_store_admin(self, chat_id: int, msg_id: int | None) -> None:
        emojis = self.db.get_emojis()
        items = self.db.list_diamond_services(active_only=False)
        lines = [
            "Users can spend their free Referral <b>💎 Diamonds</b> ONLY on the services listed here:",
            "",
        ]
        rows: list[list[dict[str, Any]]] = [[
            btn("Add Diamond Service 💎", callback_data="adm:dstore_add", style="success", emojis=emojis, icon_key="star"),
            btn("Add / Cut User 💎", callback_data="adm:diamond_credit", style="primary", emojis=emojis, icon_key="coin"),
        ]]
        if not items:
            lines.append("No Diamond Store services configured yet. Tap Add above to pick any Service ID, Qty & Diamond Price!")
        else:
            for it in items:
                lines.append(f"• <b>#{it['id']}</b> (Svc #{it['service_id']}) — {esc_html(it['title'][:36])} | <b>{it['quantity']:,} qty</b> = <b>{self.db.fmt_diamonds(it['diamond_price'])}</b>")
                rows.append([
                    btn(f"Edit #{it['id']} ({self.db.fmt_diamonds(it['diamond_price'])})", callback_data=f"adm:dstore_edit:{it['id']}", style="primary"),
                    btn("Delete", callback_data=f"adm:dstore_del:{it['id']}", style="danger", emojis=emojis, icon_key="cross"),
                ])
        rows.append([btn("Back to Economy", callback_data="adm:cat:economy", style="danger")])
        await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "crown", f"Exclusive Diamond Store ({len(items)})", lines), markup(rows))

    async def _show_ref_settings(self, chat_id: int, msg_id: int | None) -> None:
        emojis = self.db.get_emojis()
        on = self.db.get_int("referral_enabled", 1) == 1
        ref_d = self.db.get_float("ref_diamonds", 1.0)
        d_count = len(self.db.list_diamond_services(active_only=False))
        vip_target = self.db.get_int("vip_ref_target", 10)
        vip_disc = self.db.get_float("vip_ref_discount_pct", 5.0)
        dep_target = self.db.get_float("vip_deposit_target", 1000.0)
        dep_disc = self.db.get_float("vip_deposit_discount_pct", 8.0)
        text = premium_card(
            emojis,
            "crown",
            "Referrals (💎 Diamonds), Diamond Store & VIP",
            [
                f"Referral System: <b>{'ENABLED' if on else 'DISABLED'}</b>",
                f"Reward per Verified Referral: <b>{self.db.fmt_diamonds(ref_d)}</b> (FREE Diamonds, NOT Coins)",
                f"Diamond-Only Services Configured: <b>{d_count}</b>",
                f"VIP Referral Limit: <b>{vip_target} Referrals</b> -> Unlocks <b>-{vip_disc:g}% OFF</b>",
                f"Reseller Deposit Tier: <b>₹{config.fmt_num(dep_target)}</b> UPI -> Unlocks <b>-{dep_disc:g}% OFF</b>",
            ],
            footer="Referral Diamonds can ONLY be spent inside your curated Diamond Store!",
        )
        kb = markup([
            [btn(f"Manage Diamond Store Services ({d_count})", callback_data="adm:dstore_list", style="success", emojis=emojis, icon_key="diamond")],
            [
                btn(f"Set 💎 Per Ref ({config.fmt_num(ref_d)})", callback_data="adm:ref_diamonds", style="success", emojis=emojis, icon_key="diamond"),
                btn("Add / Cut User 💎", callback_data="adm:diamond_credit", style="primary", emojis=emojis, icon_key="coin"),
            ],
            [
                btn("Set VIP Ref Limit", callback_data="adm:ref_vip", style="primary", emojis=emojis, icon_key="crown"),
                btn(f"VIP Disc ({vip_disc:g}%)", callback_data="adm:ref_disc", style="primary", emojis=emojis, icon_key="fire"),
            ],
            [
                btn("Deposit Target ₹", callback_data="adm:dep_target", style="primary", emojis=emojis, icon_key="chart"),
                btn(f"Deposit Disc ({dep_disc:g}%)", callback_data="adm:dep_disc", style="primary", emojis=emojis, icon_key="star"),
            ],
            [btn("Disable Referral" if on else "Enable Referral", callback_data="adm:ref_toggle", style="danger" if on else "success")],
            [btn("Back", callback_data="adm:cat:economy", style="danger")],
        ])
        await self._send_or_edit(chat_id, msg_id, text, kb)

    async def _show_welcome_settings(self, chat_id: int, msg_id: int | None) -> None:
        emojis = self.db.get_emojis()
        on = self.db.get_int("bonus_enabled", 0) == 1
        cn = self.db.get_coin_name()
        text = premium_card(emojis, "star", "New User Welcome Gift", [f"Status: <b>{'ENABLED' if on else 'DISABLED'}</b>", f"Reward: <b>{self.db.fmt_coins(self.db.get_float('welcome_bonus', 0.0))}</b>"])
        kb = markup([
            [btn("Disable Welcome Gift" if on else "Enable Welcome Gift", callback_data="adm:welcome_toggle", style="danger" if on else "success")],
            [btn(f"Set Welcome {cn}", callback_data="adm:welcome_amt", style="primary", emojis=emojis, icon_key="gift")],
            [btn("Back", callback_data="adm:cat:economy", style="danger")],
        ])
        await self._send_or_edit(chat_id, msg_id, text, kb)

    async def _show_user_lookup_card(self, chat_id: int, msg_id: int | None, target_id: int) -> None:
        emojis = self.db.get_emojis()
        u = self.db.get_user(target_id)
        vip_goal = self.db.get_int("vip_ref_target", 10)
        bar, pct = make_progress_bar(int(u["referrals"]), vip_goal)
        banned = int(u.get("banned", 0)) == 1
        text = premium_card(
            emojis,
            "user",
            f"User Profile — #{u['user_id']}",
            [
                f"Name: <b>{esc_html(u['full_name'])}</b> (@{esc_html(u['username'] or 'none')})",
                f"Wallet Balance: <b>{self.db.fmt_coins(u['balance'])}</b> (~₹{self.db.coins_to_inr(u['balance']):.2f})",
                f"Free Diamonds: <b>{self.db.fmt_diamonds(u.get('diamonds', 0.0))}</b> | Check-In Streak: <b>{int(u.get('checkin_streak', 0))}d</b>",
                f"Total Paid (UPI): <b>₹{u['total_paid_inr']:.2f}</b> | Spent: <b>{self.db.fmt_coins(u['total_spent'])}</b>",
                f"Orders Placed: <b>{u['orders_count']}</b> | Referrals: <b>{u['referrals']}</b>",
                f"VIP Progress: <code>{bar}</code> <b>{pct}%</b>",
                f"Status: <b>{'BANNED' if banned else 'ACTIVE'}</b>",
            ],
        )
        kb = markup([
            [btn("Unban User" if banned else "Ban User", callback_data=f"adm:toggle_ban:{target_id}", style="success" if banned else "danger", emojis=emojis, icon_key="alert")],
            [btn("Back", callback_data="adm:cat:users", style="primary")],
        ])
        await self._send_or_edit(chat_id, msg_id, text, kb)

    async def _show_fsub_manager(self, chat_id: int, msg_id: int | None) -> None:
        emojis = self.db.get_emojis()
        targets = self.db.list_fsub_targets()
        lines = [f"• [{t['target_type'].upper()}/{t['visibility']}] <b>{esc_html(t['title'])}</b> (<code>{t['chat_identifier']}</code>)" for t in targets] or ["No Force-Subscribe targets configured."]
        rows: list[list[dict[str, Any]]] = [[btn("Add Channel / Group", callback_data="adm:fsub_add", style="success", emojis=emojis, icon_key="bolt")]]
        for t in targets:
            rows.append([btn(f"Remove {t['title'][:22]}", callback_data=f"adm:fsub_del:{t['id']}", style="danger", emojis=emojis, icon_key="cross")])
        rows.append([btn("Back", callback_data="adm:cat:users", style="primary")])
        await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "bolt", f"Force-Subscribe Targets ({len(targets)})", lines), markup(rows))

    async def _ask_broadcast_style(self, chat_id: int, msg_id: int | None, user_id: int, audience: str, target_ids: list[int]) -> None:
        emojis = self.db.get_emojis()
        self.states[user_id] = {"step": "adm_bcast_style", "audience": audience, "target_ids": target_ids}
        text = premium_card(emojis, "fire", "Choose Broadcast Style", [f"Audience: <b>{audience.upper()}</b>", "Select whether to wrap your broadcast in a Premium Quoted Card or send Plain Text."])
        kb = markup([
            [btn("Premium Quoted Card", callback_data="adm:bcast_style:quoted", style="success", emojis=emojis, icon_key="crown")],
            [btn("Simple Text", callback_data="adm:bcast_style:plain", style="primary")],
            [btn("Cancel", callback_data="adm:broadcast_menu", style="danger")],
        ])
        await self._send_or_edit(chat_id, msg_id, text, kb)

    async def _show_emoji_editor(self, chat_id: int, msg_id: int | None, page: int) -> None:
        emojis = self.db.get_emojis()
        keys = list(config.DEFAULT_EMOJIS.keys())
        for k in emojis:
            if k not in keys:
                keys.append(k)
        per_page = 8
        total_pages = max(1, (len(keys) + per_page - 1) // per_page)
        page = max(0, min(page, total_pages - 1))
        chunk = keys[page * per_page : (page + 1) * per_page]

        lines = [
            f"Total Editable Locations: <b>{len(keys)}</b> (Page <b>{page + 1}/{total_pages}</b>)",
            "Tap any location below to change its emoji:",
        ]
        rows: list[list[dict[str, Any]]] = []
        for k in chunk:
            loc = config.EMOJI_LOCATIONS.get(k, k.replace("_", " ").title())
            lines.append(f"{tg_emoji(emojis, k)} <b>{k.upper()}</b> — {esc_html(loc)}")
            short_loc = loc if len(loc) <= 32 else (loc[:29] + "...")
            rows.append([
                btn(
                    f"{k.upper()} — {short_loc}",
                    callback_data=f"adm:emoji_set:{k}:{page}",
                    style="primary",
                    emojis=emojis,
                    icon_key=k,
                )
            ])

        nav = []
        if page > 0:
            nav.append(btn("Prev", callback_data=f"adm:emojis:{page - 1}", style="primary", emojis=emojis, icon_key="arrow"))
        if page + 1 < total_pages:
            nav.append(btn("Next", callback_data=f"adm:emojis:{page + 1}", style="primary", emojis=emojis, icon_key="arrow"))
        if nav:
            rows.append(nav)

        rows.append([
            btn("Reset All Emojis", callback_data="adm:emoji_reset_all", style="danger", emojis=emojis, icon_key="cross"),
            btn("Admin Panel", callback_data="adm:home", style="danger", emojis=emojis, icon_key="arrow"),
        ])
        await self._send_or_edit(
            chat_id,
            msg_id,
            premium_card(
                emojis,
                "star",
                f"Edit All Bot Emojis ({page + 1}/{total_pages})",
                lines,
                footer="Supports Premium 3D Emojis, Custom Stickers, Normal Emojis & Emoji IDs.",
            ),
            markup(rows),
        )

    async def _show_intro_menu(self, chat_id: int, msg_id: int | None) -> None:
        emojis = self.db.get_emojis()
        cfg = self.db.get_start_intro_config()
        on = cfg["enabled"]
        st_id = cfg["sticker_id"]
        em = cfg["emoji"]
        dur = cfg["duration"]
        cur_txt = "Custom Sticker" if st_id else (em or tg_emoji(emojis, "welcome"))
        text = premium_card(
            emojis,
            "crown",
            "/start Intro Emoji / Sticker Splash",
            [
                f"Status: <b>{'ENABLED' if on else 'DISABLED'}</b>",
                f"Active Media: {cur_txt}",
                f"Stay Duration: <b>{dur:g} seconds</b> (then auto-deletes)",
                "Background Loading: <b>User PFP + F-Sub preload while playing</b>",
            ],
            footer="On every /start, the intro plays while user PFP downloads in background, then auto-deletes and opens Main Menu.",
        )
        kb = markup([
            [btn("Disable Intro" if on else "Enable Intro", callback_data="adm:intro_toggle", style="danger" if on else "success")],
            [
                btn("Set Emoji / Sticker", callback_data="adm:intro_set", style="primary", emojis=emojis, icon_key="star"),
                btn(f"Set Duration ({dur:g}s)", callback_data="adm:intro_duration", style="success", emojis=emojis, icon_key="clock"),
            ],
            [
                btn("Preview Intro Now", callback_data="adm:intro_preview", style="primary", emojis=emojis, icon_key="bolt"),
                btn("Reset Default", callback_data="adm:intro_reset", style="danger", emojis=emojis, icon_key="cross"),
            ],
            [btn("Back", callback_data="adm:cat:ui", style="danger")],
        ])
        await self._send_or_edit(chat_id, msg_id, text, kb)

    async def _show_logo_menu(self, chat_id: int, msg_id: int | None) -> None:
        emojis = self.db.get_emojis()
        on = self.db.get_int("brand_logo_enabled", 1) == 1
        exists = os.path.exists(config.BRAND_LOGO_PATH)
        text = premium_card(
            emojis,
            "star",
            "Receipt Brand Logo (Crimson Carbon Pro)",
            [
                f"Logo Uploaded: <b>{'YES' if exists else 'NO'}</b>",
                f"Show at Top of Receipts: <b>{'ON' if on else 'OFF'}</b>",
                "Also automatically displays each customer's Telegram Profile Photo & exact multi-language name.",
            ],
        )
        kb = markup([
            [btn("Upload / Replace Brand Logo", callback_data="adm:logo_upload", style="success", emojis=emojis, icon_key="star")],
            [btn("Preview Sample Receipt (PNG + PDF)", callback_data="adm:logo_preview", style="primary", emojis=emojis, icon_key="qr")],
            [btn("Disable Logo" if on else "Enable Logo", callback_data="adm:logo_toggle", style="danger" if on else "primary")],
            [btn("Back", callback_data="adm:cat:logs", style="danger")],
        ])
        await self._send_or_edit(chat_id, msg_id, text, kb)

    async def _show_admins_manager(self, chat_id: int, msg_id: int | None) -> None:
        emojis = self.db.get_emojis()
        owner_id = self.db.get_super_owner_id()
        admins = self.db.list_admins()
        total_p = len(config.ALL_ADMIN_POWERS)
        lines = [f"• <code>{owner_id}</code> — <b>SUPER OWNER</b> (All {total_p} Powers)"]
        rows: list[list[dict[str, Any]]] = [[btn("Add New Admin", callback_data="adm:admin_add", style="success", emojis=emojis, icon_key="admin")]]
        for a in admins:
            aid = int(a["user_id"])
            if aid == owner_id:
                continue
            p_cnt = len(self.db.get_admin_powers(aid))
            lines.append(f"• <code>{aid}</code> — <b>{p_cnt}/{total_p} Powers</b>")
            rows.append([
                btn(f"Edit {aid} ({p_cnt}/{total_p})", callback_data=f"adm:admin_edit:{aid}", style="primary", emojis=emojis, icon_key="admin"),
                btn("Remove", callback_data=f"adm:admin_del:{aid}", style="danger", emojis=emojis, icon_key="cross"),
            ])
        rows.append([btn("Back", callback_data="adm:cat:owner", style="danger")])
        await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "admin", f"Manage Admins & Split Powers ({total_p})", lines), markup(rows))

    async def _show_admin_powers_grid(self, chat_id: int, msg_id: int | None, owner_id: int, target_id: int) -> None:
        emojis = self.db.get_emojis()
        powers: set[str] = self.states.get(owner_id, {}).get("powers", set())
        lines = [f"Editing Admin ID: <code>{target_id}</code>", f"Selected Powers: <b>{len(powers)}/{len(config.ALL_ADMIN_POWERS)}</b>"]
        rows: list[list[dict[str, Any]]] = []
        for idx in range(0, len(config.ALL_ADMIN_POWERS), 2):
            row = []
            for p_key, p_lbl in config.ALL_ADMIN_POWERS[idx : idx + 2]:
                active = p_key in powers
                row.append(btn(f"{'✅' if active else '⬜'} {p_lbl[:18]}", callback_data=f"adm:pow_tog:{p_key}", style="success" if active else "primary"))
            rows.append(row)
        rows.append([
            btn("Select All", callback_data="adm:pow_tog:ALL", style="success"),
            btn("Clear All", callback_data="adm:pow_tog:NONE", style="danger"),
        ])
        rows.append([
            btn("Save Admin Powers", callback_data="adm:pow_save", style="success", emojis=emojis, icon_key="check"),
            btn("Cancel", callback_data="adm:admins_list", style="danger"),
        ])
        await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "admin", "Toggle Granular Powers", lines), markup(rows))

    async def _show_wipe_numpad(self, chat_id: int, msg_id: int | None, pin: str) -> None:
        emojis = self.db.get_emojis()
        masked = "•" * len(pin) if pin else "(empty)"
        text = premium_card(
            emojis,
            "alert",
            "DANGER: Factory Wipe Verification",
            [
                f"Entered Code: <code>{masked}</code>",
                "Enter your <code>SECRET_ADMIN_CODE</code> using the numpad below.",
                "A safety .json backup will automatically be sent before clearing tables.",
            ],
        )
        await self._send_or_edit(chat_id, msg_id, text, build_numpad("adm:wipe_pad", emojis, back_cb="adm:cat:owner", back_label="Cancel"))
