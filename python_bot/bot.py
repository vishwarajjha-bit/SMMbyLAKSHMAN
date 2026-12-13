"""Main Enterprise Telegram SMM Reseller Bot runner for SMMVault Prime.

Features:
- Dynamic Coins/Credits Economy (Default: ₹100 = 13,000 Coins, Fair Wallet Auto-Revalue, Deposit Bonus Tiers, 2-Mode Flash Sales)
- Daily Free Check-In Streak Rewards, User-to-User Coin Transfers (Admin Fee %), Normal User Gift Code Buying (Wallet or UPI)
- Free Referral Diamonds (💎) + Admin-Curated Exclusive Diamond Store
- Strict Word-Boundary App-First 3-Level Service Browser + ⭐ Favorites + Bulk Multi-Link Orders + Best Sellers
- Log Channel Order Dispatch with Direct In-Channel Action Buttons (Zero Admin DM Spam!) + Upgraded Admin Pending Orders
- Bot DM /update Self-Updater, FamGateway Zero-Fee UPI + PNG/PDF Receipts, Auto-Backup & Memory Revive
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import sys
import time
from pathlib import Path
from typing import Any

import config
from admin_handlers import AdminHandlersMixin
from catalog_tree import get_app_meta, get_subservice_label, ordered_app_keys, ordered_sub_keys
from database import Database
from memory_backup import export_full_memory_json
from payment import FamPaymentClient
from receipt_gen import generate_receipt_files
from smm_sync import calculate_order_pricing_coins, calculate_selling_rate_coins, fetch_smmvault_services
from telegram_api import TelegramAPI
from ui_theme import btn, build_numpad, esc_html, make_progress_bar, markup, premium_card, quote, tg_emoji

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(name)s | %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logger = logging.getLogger("smmvault_bot")

ITEMS_PER_PAGE = 6


class SmmVaultEnterpriseBot(AdminHandlersMixin):
    def __init__(self) -> None:
        if not config.BOT_TOKEN:
            raise RuntimeError("BOT_TOKEN missing in .env")
        self.api = TelegramAPI(config.BOT_TOKEN)
        self.db = Database(config.DB_PATH)
        self.payments = FamPaymentClient(config.FAMGATEWAY_API_KEY)
        self.states: dict[int, dict[str, Any]] = {}
        self.poll_tasks: dict[str, asyncio.Task[Any]] = {}
        self._pfp_cache: dict[int, dict[str, Any]] = {}
        self._last_offset: int = self.db.get_int("last_update_id", 0)

    async def _preload_user_pfp(self, user_id: int) -> tuple[str | None, bytes | None]:
        """Download user's live Telegram profile photo in background & cache both file_id and raw bytes."""
        dp_id: str | None = None
        dp_bytes: bytes | None = None
        try:
            dp_id = await self.api.get_user_profile_photo_id(user_id)
            if dp_id:
                dp_bytes = await self.api.download_file_bytes(dp_id)
        except Exception:
            dp_id = dp_id or None
            dp_bytes = None
        if len(self._pfp_cache) > 500:
            oldest_key = next(iter(self._pfp_cache))
            self._pfp_cache.pop(oldest_key, None)
        self._pfp_cache[user_id] = {"file_id": dp_id, "bytes": dp_bytes, "ts": time.monotonic()}
        return dp_id, dp_bytes

    async def _get_cached_or_fetch_pfp(self, user_id: int, max_age_sec: float = 900.0) -> tuple[str | None, bytes | None]:
        entry = self._pfp_cache.get(user_id)
        if entry and (time.monotonic() - float(entry.get("ts", 0.0))) <= max_age_sec:
            return entry.get("file_id"), entry.get("bytes")
        return await self._preload_user_pfp(user_id)

    async def _send_or_edit(
        self,
        chat_id: int,
        message_id: int | None,
        text: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if message_id:
            return await self.api.edit_message_text(chat_id, message_id, text, reply_markup=reply_markup)
        return await self.api.send_message(chat_id, text, reply_markup=reply_markup)

    # ==================== UNIFIED LOG CHANNEL ENGINE ====================
    async def send_log(
        self,
        tag: str,
        icon_key: str,
        user: dict[str, Any],
        fields: list[tuple[str, str]],
        photo_bytes: bytes | None = None,
        photo_name: str = "receipt.png",
    ) -> None:
        log_ch = self.db.get_int("log_channel_id", 0)
        if not log_ch:
            return
        emojis = self.db.get_emojis()
        uid = user.get("user_id", 0)
        uname = f"@{user['username']}" if user.get("username") else "None"
        lines = [
            f"Time: <code>{config.log_date_ist()} IST</code>",
            f"Actor: <b>{esc_html(user.get('full_name') or 'User')}</b> ({esc_html(uname)})",
            f"User ID: <code>{uid}</code> #id{uid}",
        ]
        for k, v in fields:
            lines.append(f"{esc_html(k)}: <b>{esc_html(v)}</b>")
        text = premium_card(emojis, icon_key, f"{tag} | {config.BOT_NAME}", lines)
        try:
            if photo_bytes:
                await self.api.send_photo_bytes(log_ch, photo_bytes, photo_name, text)
            else:
                await self.api.send_message(log_ch, text)
        except Exception as exc:
            logger.warning("Log channel send failed: %s", exc)

    # ==================== FORCE-SUBSCRIBE & GATES ====================
    async def handle_chat_join_request(self, req: dict[str, Any]) -> None:
        """Record Request-to-Join F-Sub requests immediately when user taps Request to Join."""
        chat = req.get("chat") or {}
        from_user = req.get("from") or {}
        uid = int(from_user.get("id") or 0)
        if not uid:
            return
        idents: list[str] = []
        if chat.get("id") is not None:
            idents.append(str(chat["id"]))
        uname = str(chat.get("username") or "").strip().lstrip("@")
        if uname:
            idents.append(f"@{uname.lower()}")
        if idents:
            self.db.record_fsub_join_request(idents, uid)
            logger.info("Recorded F-Sub join request: user=%s chat=%s", uid, idents[0])

    async def handle_chat_member_update(self, update: dict[str, Any]) -> None:
        """Clear saved join-request entry if a user later leaves or is kicked from an F-Sub channel."""
        chat = update.get("chat") or {}
        new_m = update.get("new_chat_member") or {}
        u = new_m.get("user") or {}
        uid = int(u.get("id") or 0)
        status = str(new_m.get("status") or "")
        if not uid or status not in ("left", "kicked"):
            return
        idents: list[str] = []
        if chat.get("id") is not None:
            idents.append(str(chat["id"]))
        uname = str(chat.get("username") or "").strip().lstrip("@")
        if uname:
            idents.append(f"@{uname.lower()}")
        if idents:
            self.db.clear_fsub_join_request(idents, uid)

    async def check_fsub(self, user_id: int) -> list[dict[str, Any]]:
        if self.db.is_admin(user_id):
            return []
        targets = self.db.list_fsub_targets()
        missing: list[dict[str, Any]] = []
        for t in targets:
            ident = str(t["chat_identifier"])
            # 1. Verify Request-to-Join F-Sub (user already sent join request to this channel)
            if self.db.has_fsub_join_request(ident, user_id):
                continue
            # 2. Verify live membership via Telegram getChatMember
            try:
                member = await self.api.get_chat_member(ident, user_id)
                st = member.get("status")
                if st in ("member", "administrator", "creator"):
                    continue
                if st == "restricted" and member.get("is_member", True):
                    continue
                missing.append(t)
            except Exception:
                missing.append(t)
        return missing

    async def send_fsub_gate(self, chat_id: int, missing: list[dict[str, Any]], message_id: int | None = None) -> None:
        emojis = self.db.get_emojis()
        rows: list[list[dict[str, Any]]] = []
        ch_idx = 0
        gp_idx = 0
        for t in missing:
            if t["target_type"] == "group":
                gp_idx += 1
                lbl = f"Join Group {gp_idx}"
            else:
                ch_idx += 1
                lbl = f"Join Channel {ch_idx}"
            rows.append([btn(lbl, url=t["invite_url"], style="primary", emojis=emojis, icon_key="bolt")])
        rows.append([btn("Verify Membership", callback_data="fsub:verify", style="success", emojis=emojis, icon_key="check")])
        text = premium_card(
            emojis,
            "crown",
            f"Join Required Channels ({len(missing)})",
            [
                f"To unlock wholesale SMM pricing & instant UPI {esc_html(self.db.get_coin_name())} deposits, please join our official channels below.",
                "After joining, tap <b>Verify Membership</b>.",
            ],
        )
        await self._send_or_edit(chat_id, message_id, text, markup(rows))

    def _user_service_rate(self, user: dict[str, Any], svc: dict[str, Any]) -> tuple[float, float, float, dict[str, Any]]:
        """Return (rate_coins_per_1k, rate_inr_per_1k, effective_margin, discount_info) at current live rate & margin."""
        margin = self.db.get_effective_margin(svc.get("app_key"))
        mult = self.db.get_currency_multiplier()
        disc = self.db.get_user_discount_info(user)
        cpr = self.db.get_coins_per_inr()
        rate_inr, rate_coins = calculate_selling_rate_coins(
            float(svc["provider_rate"]), margin, mult, disc["discount_pct"], cpr
        )
        return rate_coins, rate_inr, margin, disc

    async def _post_verification_rewards(self, chat_id: int, user_id: int) -> None:
        emojis = self.db.get_emojis()
        verified_now, w_bonus = self.db.mark_user_verified_and_welcome(user_id)
        if verified_now and w_bonus > 0:
            try:
                await self.api.send_message(
                    chat_id,
                    premium_card(
                        emojis,
                        "gift",
                        "Welcome Bonus Credited!",
                        [f"You received <b>+{self.db.fmt_coins(w_bonus)}</b> free starter wallet credit!"],
                    ),
                )
            except Exception:
                pass
        ref_info = self.db.grant_referral_if_eligible(user_id)
        if ref_info:
            rid = ref_info["referrer_id"]
            vip_goal = int(ref_info.get("vip_target", self.db.get_int("vip_ref_target", 10)))
            bar, pct = make_progress_bar(ref_info["referrals"], vip_goal)
            d_award = float(ref_info.get("diamonds", 0.0))
            d_bal = float(ref_info.get("new_diamonds", 0.0))
            lines = [
                f"Free Diamonds Earned: <b>+{self.db.fmt_diamonds(d_award)}</b>",
                f"Diamond Wallet: <b>{self.db.fmt_diamonds(d_bal)}</b> (Redeem in 💎 Diamond Store!)",
                f"VIP Progress: <code>{bar}</code> <b>{pct}%</b> ({ref_info['referrals']}/{vip_goal})",
            ]
            if ref_info.get("just_unlocked_vip") and float(ref_info.get("vip_discount_pct", 0.0)) > 0:
                lines.append(
                    f"{tg_emoji(emojis, 'fire')} <b>VIP DISCOUNT UNLOCKED!</b> You now get <b>-{ref_info['vip_discount_pct']:g}% OFF</b> automatically on every order!"
                )
            try:
                await self.api.send_message(
                    rid,
                    premium_card(emojis, "crown", "Referral Diamonds Credited! 💎", lines),
                    reply_markup=markup([[btn("Open 💎 Diamond Store", callback_data="menu:dstore", style="success", emojis=emojis, icon_key="star")]]),
                )
            except Exception:
                pass

    # ==================== MAIN MENU, FAVORITES, DIAMOND STORE, WALLET TOOLS & PROFILE ====================
    async def show_main_menu(
        self,
        chat_id: int,
        user_id: int,
        message_id: int | None = None,
        with_splash: bool = False,
        preloaded_dp_id: str | None = None,
        pfp_already_checked: bool = False,
    ) -> None:
        emojis = self.db.get_emojis()
        user = self.db.get_user(user_id)
        disc = self.db.get_user_discount_info(user)
        flash = self.db.get_flash_offer()
        svc_count = self.db.count_services()
        wait_txt = self.db.get_waiting_period()
        cn = self.db.get_coin_name()
        coins_100 = self.db.inr_to_coins(100)

        lines = [
            f"Welcome, <b>{esc_html(user['full_name'])}</b>!",
            f"{tg_emoji(emojis, 'wallet')} Wallet: <b>{self.db.fmt_coins(user['balance'])}</b> | Free Diamonds: <b>{self.db.fmt_diamonds(user.get('diamonds', 0.0))}</b>",
            f"{tg_emoji(emojis, 'star')} Live Rate: <b>₹100 = {self.db.fmt_coins(coins_100)}</b> | Services: <b>{svc_count}</b>",
            f"{tg_emoji(emojis, 'clock')} Fulfillment Window: <b>{esc_html(wait_txt)}</b>",
        ]
        if flash["active"]:
            f_head = flash["heading"] or "Limited-Time Flash Offer"
            f_tag = f"+{flash['percent']:g}% UPI Bonus" if flash["mode"] == "deposit_bonus" else f"Flat {flash['percent']:g}% OFF Orders"
            lines.append(f"{tg_emoji(emojis, 'fire')} <b>{esc_html(f_head)}:</b> <b>{f_tag}</b> LIVE!")
        if disc["discount_pct"] > 0:
            lines.append(f"{tg_emoji(emojis, 'crown')} Active Discount: <b>{esc_html(disc['tier_label'])} (-{disc['discount_pct']:g}% OFF)</b>")

        text = premium_card(
            emojis,
            "crown",
            f"{config.BOT_NAME} — Premium SMM Panel",
            lines,
            footer=f"Order Services, Claim Daily Streak Coins, or spend Referral 💎 in the Diamond Store!",
        )

        rows: list[list[dict[str, Any]]] = [
            [
                btn("Order Services", callback_data="menu:apps", style="primary", emojis=emojis, icon_key="cart"),
                btn("Best Sellers", callback_data="menu:bestsellers", style="success", emojis=emojis, icon_key="fire"),
            ],
            [
                btn("Favorites", callback_data="menu:favorites", style="primary", emojis=emojis, icon_key="star"),
                btn("Diamond Store", callback_data="menu:dstore", style="success", emojis=emojis, icon_key="diamond"),
            ],
            [
                btn(f"Add {cn} (UPI)", callback_data="menu:deposit", style="success", emojis=emojis, icon_key="coin"),
                btn("Daily Check-In", callback_data="menu:checkin", style="primary", emojis=emojis, icon_key="gift"),
            ],
            [
                btn("My Orders", callback_data="menu:orders", style="primary", emojis=emojis, icon_key="history"),
                btn("Search Service", callback_data="menu:search", style="primary", emojis=emojis, icon_key="rocket"),
            ],
            [
                btn("Wallet & Gifts", callback_data="menu:tools", style="success", emojis=emojis, icon_key="promo"),
                btn("My Profile & Ref", callback_data="menu:profile", style="primary", emojis=emojis, icon_key="user"),
            ],
            [
                btn("Help & Guide", callback_data="menu:help", style="primary", emojis=emojis, icon_key="guide"),
                btn("Contact Support", callback_data="menu:support", style="primary", emojis=emojis, icon_key="support"),
            ],
        ]
        if self.db.is_admin(user_id):
            rows.append([btn("Admin Control Room", callback_data="adm:home", style="danger", emojis=emojis, icon_key="admin")])
        kb = markup(rows)

        if with_splash and message_id is None:
            dp_id = preloaded_dp_id if pfp_already_checked else await self.api.get_user_profile_photo_id(user_id)
            if dp_id:
                try:
                    await self.api.send_photo(chat_id, dp_id, text, reply_markup=kb)
                    return
                except Exception:
                    pass
            if self.db.get_int("brand_logo_enabled", 1) == 1 and os.path.exists(config.BRAND_LOGO_PATH):
                try:
                    with open(config.BRAND_LOGO_PATH, "rb") as lf:
                        await self.api.send_photo_bytes(chat_id, lf.read(), "welcome.png", text, reply_markup=kb)
                    return
                except Exception:
                    pass
        await self._send_or_edit(chat_id, message_id, text, kb)

    async def show_favorites_menu(self, chat_id: int, user_id: int, message_id: int | None = None) -> None:
        emojis = self.db.get_emojis()
        user = self.db.get_user(user_id)
        cn = self.db.get_coin_name()
        favs = self.db.list_user_favorites(user_id)
        if not favs:
            text = premium_card(
                emojis,
                "star",
                "My Favorite Services ⭐",
                [
                    "You haven't bookmarked any favorite services yet.",
                    "Open any service package and tap <b>⭐ Save Favorite</b> for 1-tap access anytime!",
                ],
            )
            await self._send_or_edit(chat_id, message_id, text, markup([[btn("Browse Services", callback_data="menu:apps", style="success", emojis=emojis, icon_key="cart"), btn("Main Menu", callback_data="menu:home", style="danger")]]))
            return
        lines: list[str] = ["Tap any saved service below to order or place a Bulk Multi-Link order:"]
        rows: list[list[dict[str, Any]]] = []
        for svc in favs[:10]:
            rate_coins, _, _, _ = self._user_service_rate(user, svc)
            lines.append(f"• ⭐ <b>#{svc['service_id']}</b> — {esc_html(self.db.fmt_coins(rate_coins))}/1K\n  {esc_html(svc['name'][:52])}")
            rows.append([
                btn(
                    f"⭐ #{svc['service_id']} · {self.db.fmt_coins(rate_coins)}/1K — {svc['name'][:20]}",
                    callback_data=f"svc:{svc['service_id']}:{svc['app_key']}:{svc['sub_key']}",
                    style="primary",
                )
            ])
        rows.append([btn("All Social Apps", callback_data="menu:apps", style="success", emojis=emojis, icon_key="cart"), btn("Main Menu", callback_data="menu:home", style="danger")])
        await self._send_or_edit(chat_id, message_id, premium_card(emojis, "star", f"My Favorite Services ({len(favs)}) ⭐", lines), markup(rows))

    async def show_diamond_store_menu(self, chat_id: int, user_id: int, message_id: int | None = None) -> None:
        emojis = self.db.get_emojis()
        user = self.db.get_user(user_id)
        d_bal = float(user.get("diamonds", 0.0))
        ref_d = self.db.get_float("ref_diamonds", 1.0)
        items = self.db.list_diamond_services(active_only=True)
        lines = [
            f"Your Free Diamonds: <b>{self.db.fmt_diamonds(d_bal)}</b>",
            f"Earn <b>+{self.db.fmt_diamonds(ref_d)}</b> for every verified friend you invite!",
            "",
        ]
        rows: list[list[dict[str, Any]]] = []
        if not items:
            lines.append("Admin hasn't added Diamond Store services yet. Invite friends now to stack free 💎!")
        else:
            lines.append("<b>Exclusive Diamond-Only Packages (Redeem with Free 💎):</b>")
            for it in items:
                can = d_bal + 1e-6 >= float(it["diamond_price"])
                lines.append(f"• <b>{esc_html(it['title'][:40])}</b> — <b>{it['quantity']:,} qty</b> = <b>{self.db.fmt_diamonds(it['diamond_price'])}</b>")
                rows.append([
                    btn(
                        f"💎 {it['title'][:22]} ({it['quantity']:,}) — {self.db.fmt_diamonds(it['diamond_price'])}",
                        callback_data=f"dstore:pick:{it['id']}",
                        style="success" if can else "primary",
                    )
                ])
        rows.append([
            btn("Invite Friends (+💎)", callback_data="menu:profile", style="success", emojis=emojis, icon_key="crown"),
            btn("Main Menu", callback_data="menu:home", style="danger"),
        ])
        await self._send_or_edit(chat_id, message_id, premium_card(emojis, "diamond", "Exclusive Referral Diamond Store", lines, footer="Free Referral Diamonds can ONLY be redeemed for these curated packages!"), markup(rows))

    async def show_wallet_tools_menu(self, chat_id: int, user_id: int, message_id: int | None = None) -> None:
        emojis = self.db.get_emojis()
        u = self.db.get_user(user_id)
        cn = self.db.get_coin_name()
        t_cfg = self.db.get_transfer_config()
        gift_on = self.db.get_int("user_gift_buy_enabled", 1) == 1
        lines = [
            f"Wallet Balance: <b>{self.db.fmt_coins(u['balance'])}</b>",
            f"Free Diamonds: <b>{self.db.fmt_diamonds(u.get('diamonds', 0.0))}</b>",
            f"Daily Check-In Streak: <b>{int(u.get('checkin_streak', 0))} days</b>",
            f"User Transfer Fee: <b>{t_cfg['fee_pct']:g}%</b> (Min: {self.db.fmt_coins(t_cfg['min_coins'])})",
        ]
        rows: list[list[dict[str, Any]]] = [
            [
                btn("Redeem Promo Code", callback_data="menu:redeem", style="success", emojis=emojis, icon_key="gift"),
                btn("Buy Gift / Promo Code", callback_data="menu:buy_gift", style="primary" if gift_on else "danger", emojis=emojis, icon_key="star"),
            ],
            [
                btn(f"Transfer {cn} to User", callback_data="menu:transfer", style="primary" if t_cfg["enabled"] else "danger", emojis=emojis, icon_key="wallet"),
                btn("Daily Check-In", callback_data="menu:checkin", style="success", emojis=emojis, icon_key="fire"),
            ],
            [
                btn("Top Referrers", callback_data="menu:leaders", style="primary", emojis=emojis, icon_key="crown"),
                btn("Main Menu", callback_data="menu:home", style="danger"),
            ],
        ]
        await self._send_or_edit(chat_id, message_id, premium_card(emojis, "gift", f"Wallet Tools, Transfers & Gift Codes", lines), markup(rows))

    async def show_best_sellers(self, chat_id: int, user_id: int, message_id: int | None = None) -> None:
        emojis = self.db.get_emojis()
        user = self.db.get_user(user_id)
        disc = self.db.get_user_discount_info(user)
        cn = self.db.get_coin_name()
        items = self.db.list_best_seller_services(8)
        if not items:
            await self._send_or_edit(
                chat_id,
                message_id,
                premium_card(emojis, "fire", "Best Sellers", ["No services synced yet. Please check back shortly."]),
                markup([[btn("Main Menu", callback_data="menu:home", style="danger")]]),
            )
            return

        lines: list[str] = []
        if disc["discount_pct"] > 0:
            lines.append(f"{tg_emoji(emojis, 'crown')} <b>VIP Pricing Active:</b> -{disc['discount_pct']:g}% OFF applied below!")
        rows: list[list[dict[str, Any]]] = []
        for svc in items:
            rate_coins, _, _, _ = self._user_service_rate(user, svc)
            refill_txt = " | Refill" if svc["refill"] else ""
            lines.append(f"• <b>#{svc['service_id']}</b> — {esc_html(self.db.fmt_coins(rate_coins))}/1K{refill_txt}\n  {esc_html(svc['name'][:54])}")
            rows.append([
                btn(
                    f"#{svc['service_id']} • {self.db.fmt_coins(rate_coins)}/1K — {svc['name'][:22]}",
                    callback_data=f"svc:{svc['service_id']}:{svc['app_key']}:{svc['sub_key']}",
                    style="success",
                    emojis=emojis,
                    icon_key="fire",
                )
            ])
        rows.append([
            btn("All Social Apps", callback_data="menu:apps", style="primary", emojis=emojis, icon_key="cart"),
            btn("Main Menu", callback_data="menu:home", style="danger", emojis=emojis, icon_key="crown"),
        ])
        await self._send_or_edit(chat_id, message_id, premium_card(emojis, "fire", "Top Best-Selling Packages", lines), markup(rows))

    async def show_help_menu(
        self, chat_id: int, user_id: int, section: str = "main", message_id: int | None = None
    ) -> None:
        emojis = self.db.get_emojis()
        user = self.db.get_user(user_id)
        disc = self.db.get_user_discount_info(user)
        cn = self.db.get_coin_name()
        coins_100 = self.db.inr_to_coins(100)
        ref_d = self.db.get_float("ref_diamonds", 1.0)
        wait_txt = self.db.get_waiting_period()
        owner_u = self.db.get_owner_username()

        if section == "upi":
            text = premium_card(
                emojis,
                "wallet",
                f"Guide: Buy {cn} via Zero-Fee UPI",
                [
                    f"{tg_emoji(emojis, 'star')} <b>Live Exchange Rate:</b> <b>₹100 = {self.db.fmt_coins(coins_100)}</b> (+ automatic Deposit Bonus Tiers & Flash Offers!).",
                    f"{tg_emoji(emojis, 'bolt')} <b>Step 1:</b> Tap <b>Add {esc_html(cn)} (UPI)</b> and pick a pack or enter any custom ₹ amount (Min ₹{config.MIN_DEPOSIT_INR:g}).",
                    f"{tg_emoji(emojis, 'fire')} <b>Step 2:</b> Scan the crisp QR in GPay, PhonePe, Paytm, or BHIM — or tap the green Checkout button.",
                    f"{tg_emoji(emojis, 'check')} <b>Step 3:</b> {esc_html(cn)} credit instantly along with your official <b>PNG Receipt + A4 PDF Invoice</b>.",
                ],
                footer="Need help with a pending UTR? Tap Contact Support and share your Order ID.",
            )
        elif section == "order":
            text = premium_card(
                emojis,
                "cart",
                "Guide: Single, Bulk Multi-Link & Favorites",
                [
                    f"{tg_emoji(emojis, 'star')} <b>Single Order:</b> Open <b>Order Services</b> -> Pick App -> Sub-Service -> Package -> Send Link & Qty.",
                    f"{tg_emoji(emojis, 'bolt')} <b>Bulk Multi-Link Order:</b> On any package, tap <b>Bulk Multi-Link Order</b> and paste up to 20 links (one per line)!",
                    f"{tg_emoji(emojis, 'fire')} <b>⭐ Favorites:</b> Bookmark your go-to packages for instant 1-tap ordering from the Main Menu.",
                    f"{tg_emoji(emojis, 'clock')} <b>Fulfillment:</b> Orders complete within <b>{esc_html(wait_txt)}</b> with live status alerts & 1-tap Re-Order.",
                ],
                footer="Always keep target profile/channel public until delivery completes.",
            )
        elif section == "vip":
            tier_status_txt = (
                f"-{disc['discount_pct']:g}% OFF Active"
                if disc["discount_pct"] > 0
                else "Invite friends or deposit to unlock"
            )
            text = premium_card(
                emojis,
                "crown",
                "Guide: Free 💎 Diamonds, Store & VIP Discounts",
                [
                    f"{tg_emoji(emojis, 'gift')} <b>Referral Diamonds:</b> Earn <b>+{self.db.fmt_diamonds(ref_d)}</b> for every verified friend who joins via your link!",
                    f"{tg_emoji(emojis, 'star')} <b>Exclusive 💎 Diamond Store:</b> Spend your free Diamonds ONLY on curated Diamond Store packages!",
                    f"{tg_emoji(emojis, 'crown')} <b>VIP Referral Tier:</b> Hit <b>{disc['ref_target']} Referrals</b> to unlock <b>-{disc['ref_disc']:g}% OFF</b> on Coin orders!",
                    f"{tg_emoji(emojis, 'wallet')} <b>Reseller Deposit Tier:</b> Reach <b>₹{config.fmt_num(disc['dep_target'])}</b> UPI deposits for <b>-{disc['dep_disc']:g}% OFF</b>!",
                    f"{tg_emoji(emojis, 'check')} <b>Your Current Tier:</b> <b>{esc_html(disc['tier_label'])}</b> ({tier_status_txt})",
                ],
                footer="Open 💎 Diamond Store from the Main Menu to see available Diamond packages!",
            )
        elif section == "refill":
            text = premium_card(
                emojis,
                "check",
                "Guide: Refill, Transfers, Gift Codes & Refunds",
                [
                    f"{tg_emoji(emojis, 'bolt')} <b>1-Tap Refill:</b> On completed refill-eligible orders inside <b>My Orders</b>, tap <b>Refill #Order</b>.",
                    f"{tg_emoji(emojis, 'wallet')} <b>Coin Transfers & Gift Codes:</b> Open <b>Wallet & Gifts</b> to send {esc_html(cn)} to friends or buy shareable Gift Codes!",
                    f"{tg_emoji(emojis, 'check')} <b>Fair Refunds:</b> Cancelled orders refund 100% back to your Coin or 💎 Diamond wallet automatically.",
                    f"{tg_emoji(emojis, 'support')} <b>Direct Desk:</b> Reach @{esc_html(owner_u)} anytime via Contact Support.",
                ],
                footer="Note: Changing username or making account private voids refill guarantee.",
            )
        else:
            text = premium_card(
                emojis,
                "star",
                f"{config.BOT_NAME} — Help & Quick Guide",
                [
                    f"{tg_emoji(emojis, 'crown')} Welcome to the official <b>{esc_html(config.BOT_NAME)}</b> knowledge center!",
                    f"{tg_emoji(emojis, 'wallet')} <b>Live Rate:</b> <b>₹100 = {self.db.fmt_coins(coins_100)}</b> (0% UPI fee + Bonus Tiers).",
                    f"{tg_emoji(emojis, 'gift')} <b>Daily Streak + Free 💎:</b> Claim Daily Check-In Coins & earn <b>+{self.db.fmt_diamonds(ref_d)}/ref</b> for the 💎 Diamond Store!",
                    f"{tg_emoji(emojis, 'support')} <b>Official Desk:</b> @{esc_html(owner_u)}",
                ],
                footer="Tap any guide topic below for detailed step-by-step instructions:",
            )

        rows: list[list[dict[str, Any]]] = [
            [
                btn(f"Buy {cn} (UPI)", callback_data="help:upi", style="success" if section == "upi" else "primary", emojis=emojis, icon_key="wallet"),
                btn("Orders & Bulk", callback_data="help:order", style="success" if section == "order" else "primary", emojis=emojis, icon_key="cart"),
            ],
            [
                btn("💎 Diamonds & VIP", callback_data="help:vip", style="success" if section == "vip" else "primary", emojis=emojis, icon_key="crown"),
                btn("Refill & Gifts", callback_data="help:refill", style="success" if section == "refill" else "primary", emojis=emojis, icon_key="check"),
            ],
            [
                btn("My Referral Link", callback_data="menu:profile", style="success", emojis=emojis, icon_key="user"),
                btn("Contact Support", callback_data="menu:support", style="primary", emojis=emojis, icon_key="support"),
            ],
            [btn("Main Menu", callback_data="menu:home", style="danger", emojis=emojis, icon_key="crown")],
        ]
        await self._send_or_edit(chat_id, message_id, text, markup(rows))

    async def show_profile(self, chat_id: int, user_id: int, message_id: int | None = None) -> None:
        emojis = self.db.get_emojis()
        u = self.db.get_user(user_id)
        disc = self.db.get_user_discount_info(u)
        cn = self.db.get_coin_name()
        ref_bar, ref_pct = make_progress_bar(int(u["referrals"]), disc["ref_target"])
        dep_bar, dep_pct = make_progress_bar(int(u["total_paid_inr"]), max(1, int(disc["dep_target"])))
        bot_uname = await self.api.get_bot_username()
        ref_link = f"https://t.me/{bot_uname}?start=ref_{user_id}" if bot_uname else f"/start ref_{user_id}"
        ref_d = self.db.get_float("ref_diamonds", 1.0)
        disc_badge = f" (-{disc['discount_pct']:g}% OFF Active)" if disc["discount_pct"] > 0 else ""

        text = premium_card(
            emojis,
            "user",
            "My Profile, 💎 Referral & VIP Card",
            [
                f"Name: <b>{esc_html(u['full_name'])}</b> (<code>{user_id}</code>)",
                f"Active Tier: <b>{esc_html(disc['tier_label'])}{disc_badge}</b>",
                f"Wallet Balance: <b>{self.db.fmt_coins(u['balance'])}</b>",
                f"Free Diamonds: <b>{self.db.fmt_diamonds(u.get('diamonds', 0.0))}</b> | Streak: <b>{int(u.get('checkin_streak', 0))}d</b>",
                f"Total Deposited: <b>₹{u['total_paid_inr']:.2f}</b> | Orders: <b>{u['orders_count']}</b>",
                f"VIP Ref Tier (-{disc['ref_disc']:g}%): <code>{ref_bar}</code> <b>{ref_pct}%</b> ({u['referrals']}/{disc['ref_target']})",
                f"Reseller Tier (-{disc['dep_disc']:g}%): <code>{dep_bar}</code> <b>{dep_pct}%</b> (₹{u['total_paid_inr']:.0f}/₹{config.fmt_num(disc['dep_target'])})",
                f"Invite Link (Earn <b>+{self.db.fmt_diamonds(ref_d)}</b>/ref for 💎 Store):\n<code>{ref_link}</code>",
            ],
        )
        kb = markup([
            [
                btn("Open Diamond Store", callback_data="menu:dstore", style="success", emojis=emojis, icon_key="diamond"),
                btn(f"Add {cn} (UPI)", callback_data="menu:deposit", style="primary", emojis=emojis, icon_key="coin"),
            ],
            [btn("Wallet Tools & Transfers", callback_data="menu:tools", style="primary", emojis=emojis, icon_key="gift")],
            [btn("Main Menu", callback_data="menu:home", style="danger", emojis=emojis, icon_key="crown")],
        ])
        await self._send_or_edit(chat_id, message_id, text, kb)

    # ==================== APP-FIRST 3-LEVEL SERVICES BROWSER ====================
    async def show_apps_menu(self, chat_id: int, message_id: int | None = None) -> None:
        emojis = self.db.get_emojis()
        counts = self.db.get_app_counts()
        if not counts:
            text = premium_card(emojis, "clock", "Catalog Empty", ["Admin has not synced SMMVault services yet. Please check back shortly."])
            await self._send_or_edit(chat_id, message_id, text, markup([[btn("Main Menu", callback_data="menu:home", style="danger")]]))
            return

        available = [(k, counts[k]) for k in ordered_app_keys() if counts.get(k, 0) > 0]
        rows: list[list[dict[str, Any]]] = []
        for idx in range(0, len(available), 2):
            row = []
            for app_key, cnt in available[idx : idx + 2]:
                label, icon_key = get_app_meta(app_key)
                row.append(btn(f"{label} ({cnt})", callback_data=f"app:{app_key}", style="primary", emojis=emojis, icon_key=icon_key))
            rows.append(row)
        rows.append([
            btn("Best Sellers", callback_data="menu:bestsellers", style="success", emojis=emojis, icon_key="fire"),
            btn("Search Service", callback_data="menu:search", style="primary", emojis=emojis, icon_key="bolt"),
        ])
        rows.append([btn("Main Menu", callback_data="menu:home", style="danger", emojis=emojis, icon_key="crown")])

        text = premium_card(
            emojis,
            "cart",
            "Choose Social App",
            [
                "Select a platform below to explore its sub-services (Members, Views, Reactions, Followers, Likes & more).",
                f"Total Live Packages: <b>{sum(counts.values())}</b>",
            ],
        )
        await self._send_or_edit(chat_id, message_id, text, markup(rows))

    async def show_subservices_menu(self, chat_id: int, app_key: str, message_id: int | None = None) -> None:
        emojis = self.db.get_emojis()
        app_label, app_icon = get_app_meta(app_key)
        sub_counts = self.db.get_subservice_counts(app_key)
        ordered = [(sk, sub_counts[sk]) for sk in ordered_sub_keys(app_key) if sub_counts.get(sk, 0) > 0]

        rows: list[list[dict[str, Any]]] = []
        for idx in range(0, len(ordered), 2):
            row = []
            for sk, cnt in ordered[idx : idx + 2]:
                lbl = get_subservice_label(app_key, sk)
                row.append(btn(f"{lbl} ({cnt})", callback_data=f"sub:{app_key}:{sk}:0", style="primary", emojis=emojis, icon_key=app_icon))
            rows.append(row)
        rows.append([
            btn("All Social Apps", callback_data="menu:apps", style="primary", emojis=emojis, icon_key="cart"),
            btn("Main Menu", callback_data="menu:home", style="danger", emojis=emojis, icon_key="crown"),
        ])

        text = premium_card(
            emojis,
            app_icon,
            f"{app_label} Services",
            [f"Choose what you want to boost on <b>{esc_html(app_label)}</b>:"],
        )
        await self._send_or_edit(chat_id, message_id, text, markup(rows))

    async def show_packages_page(
        self, chat_id: int, user_id: int, app_key: str, sub_key: str, page: int, message_id: int | None = None
    ) -> None:
        emojis = self.db.get_emojis()
        user = self.db.get_user(user_id)
        disc = self.db.get_user_discount_info(user)
        margin = self.db.get_effective_margin(app_key)
        mult = self.db.get_currency_multiplier()
        cpr = self.db.get_coins_per_inr()
        cn = self.db.get_coin_name()
        app_label, app_icon = get_app_meta(app_key)
        sub_label = get_subservice_label(app_key, sub_key)
        items = self.db.list_services_by_app_sub(app_key, sub_key)

        total_pages = max(1, (len(items) + ITEMS_PER_PAGE - 1) // ITEMS_PER_PAGE)
        page = max(0, min(page, total_pages - 1))
        chunk = items[page * ITEMS_PER_PAGE : (page + 1) * ITEMS_PER_PAGE]

        lines: list[str] = []
        if disc["discount_pct"] > 0:
            lines.append(f"{tg_emoji(emojis, 'crown')} <b>{esc_html(disc['tier_label'])}:</b> -{disc['discount_pct']:g}% OFF applied!")
        rows: list[list[dict[str, Any]]] = []
        for svc in chunk:
            _, rate_coins = calculate_selling_rate_coins(float(svc["provider_rate"]), margin, mult, disc["discount_pct"], cpr)
            refill_txt = " | Refill" if svc["refill"] else ""
            lines.append(f"• <b>#{svc['service_id']}</b> — {esc_html(self.db.fmt_coins(rate_coins))}/1K{refill_txt}\n  {esc_html(svc['name'][:58])}")
            rows.append([
                btn(
                    f"#{svc['service_id']} • {self.db.fmt_coins(rate_coins)}/1K — {svc['name'][:22]}",
                    callback_data=f"svc:{svc['service_id']}:{app_key}:{sub_key}",
                    style="primary",
                    emojis=emojis,
                    icon_key="bolt",
                )
            ])

        nav = []
        if page > 0:
            nav.append(btn("Prev", callback_data=f"sub:{app_key}:{sub_key}:{page - 1}", style="primary"))
        if page + 1 < total_pages:
            nav.append(btn("Next", callback_data=f"sub:{app_key}:{sub_key}:{page + 1}", style="primary"))
        if nav:
            rows.append(nav)
        rows.append([
            btn(f"{app_label} Menu", callback_data=f"app:{app_key}", style="primary", emojis=emojis, icon_key=app_icon),
            btn("Main Menu", callback_data="menu:home", style="danger", emojis=emojis, icon_key="crown"),
        ])

        text = premium_card(
            emojis,
            app_icon,
            f"{app_label} -> {sub_label} ({page + 1}/{total_pages})",
            lines or ["No packages found in this section."],
        )
        await self._send_or_edit(chat_id, message_id, text, markup(rows))

    async def show_service_detail(
        self, chat_id: int, user_id: int, service_id: int, app_key: str, sub_key: str, message_id: int | None = None
    ) -> None:
        svc = self.db.get_service(service_id)
        emojis = self.db.get_emojis()
        is_hidden = self.db.is_service_hidden(service_id)
        can_manage = self._can(user_id, "catalog")
        if not svc or (is_hidden and not can_manage):
            await self.show_apps_menu(chat_id, message_id)
            return
        user = self.db.get_user(user_id)
        rate_coins, _, _, disc = self._user_service_rate(user, svc)
        bal = user["balance"]
        wait_txt = self.db.get_waiting_period()
        lines = [
            f"Package: <b>{esc_html(svc['name'])}</b>",
            f"Category: <code>{esc_html(svc['category'])}</code>",
            f"Rate: <b>{self.db.fmt_coins(rate_coins)} / 1,000</b>",
            f"Min / Max: <b>{svc['min_qty']:,}</b> – <b>{svc['max_qty']:,}</b>",
            f"Refill Support: <b>{'Yes' if svc['refill'] else 'No'}</b>",
            f"Estimated Wait: <b>{esc_html(wait_txt)}</b>",
            f"Your Wallet: <b>{self.db.fmt_coins(bal)}</b>",
        ]
        if is_hidden:
            lines.insert(0, "⚠️ <b>STATUS: HIDDEN FROM CUSTOMERS (Admin Preview Only)</b>")
        if disc["discount_pct"] > 0:
            lines.insert(3, f"Active Discount: <b>-{disc['discount_pct']:g}% OFF ({esc_html(disc['tier_label'])})</b>")
        is_fav = self.db.is_favorite(user_id, service_id)
        text = premium_card(emojis, "fire", f"Service #{svc['service_id']}", lines)
        rows = [
            [btn("Place Order Now", callback_data=f"buy:{svc['service_id']}", style="success", emojis=emojis, icon_key="check")],
            [
                btn("Bulk Multi-Link Order", callback_data=f"bulk:{svc['service_id']}", style="primary", emojis=emojis, icon_key="bolt"),
                btn("★ Saved Favorite" if is_fav else "⭐ Save Favorite", callback_data=f"fav:tog:{svc['service_id']}:{app_key}:{sub_key}", style="success" if is_fav else "primary"),
            ],
        ]
        if can_manage:
            rows.append([
                btn(
                    "✅ Admin: Unhide for Users" if is_hidden else "🚫 Admin: Hide from Users",
                    callback_data=f"adm:quick_hide:{svc['service_id']}:{app_key}:{sub_key}",
                    style="success" if is_hidden else "danger",
                    emojis=emojis,
                    icon_key="alert",
                )
            ])
        rows.append([
            btn("Back to Packages", callback_data=f"sub:{app_key}:{sub_key}:0", style="primary", emojis=emojis, icon_key="cart"),
            btn("Main Menu", callback_data="menu:home", style="danger", emojis=emojis, icon_key="crown"),
        ])
        await self._send_or_edit(chat_id, message_id, text, markup(rows))

    # ==================== ENTERPRISE FAMGATEWAY UPI + BONUS TIERS + GIFT BUY + PNG/PDF RECEIPT ====================
    async def show_deposit_menu(self, chat_id: int, user_id: int, message_id: int | None = None) -> None:
        emojis = self.db.get_emojis()
        bal = self.db.get_user(user_id)["balance"]
        cn = self.db.get_coin_name()
        packs = self.db.get_deposit_packs()
        tiers = self.db.get_deposit_bonus_tiers()
        flash = self.db.get_flash_offer()
        coins_100 = self.db.inr_to_coins(100)

        rows: list[list[dict[str, Any]]] = []
        pack_lines: list[str] = [
            f"Current Balance: <b>{self.db.fmt_coins(bal)}</b>",
            f"Live Exchange Rate: <b>₹100 = {self.db.fmt_coins(coins_100)}</b>",
            f"Minimum Deposit: <b>₹{config.MIN_DEPOSIT_INR:g}</b> (0% UPI Fee)",
        ]
        if flash["active"] and flash["mode"] == "deposit_bonus":
            f_head = flash["heading"] or "Limited-Time Flash Bonus"
            pack_lines.append(f"{tg_emoji(emojis, 'fire')} <b>{esc_html(f_head)}:</b> <b>+{flash['percent']:g}% Extra {esc_html(cn)}</b> on EVERY UPI Deposit!")
        if tiers:
            t_str = " | ".join(f"₹{config.fmt_num(t['min_inr'])}+ → +{t['bonus_pct']:g}%" for t in tiers[:4])
            pack_lines.append(f"{tg_emoji(emojis, 'star')} <b>Volume Bonus Tiers:</b> {t_str}")
        pack_lines.append("Choose a pack below for instant credit + official PNG & PDF invoice:")

        for amt in packs:
            brk = self.db.calculate_deposit_coins_breakdown(amt)
            b_pct = round(brk["tier_pct"] + brk["flash_pct"], 2)
            b_tag = f" (+{b_pct:g}%)" if b_pct > 0 else ""
            rows.append([
                btn(
                    f"₹{config.fmt_num(amt)} -> {self.db.fmt_coins(brk['total_coins'])}{b_tag}",
                    callback_data=f"dep:amt:{config.fmt_num(amt)}",
                    style="success",
                    emojis=emojis,
                    icon_key="wallet",
                )
            ])
        rows.append([btn("Custom ₹ Amount (Numpad)", callback_data="dep:custom", style="primary", emojis=emojis, icon_key="bolt")])
        rows.append([btn("Main Menu", callback_data="menu:home", style="danger", emojis=emojis, icon_key="crown")])

        text = premium_card(emojis, "wallet", f"Buy {cn} — Instant Zero-Fee UPI", pack_lines)
        await self._send_or_edit(chat_id, message_id, text, markup(rows))

    async def start_upi_payment(
        self,
        chat_id: int,
        user_id: int,
        amount: float,
        message_id: int | None = None,
        pay_type: str = "wallet",
        meta: dict[str, Any] | None = None,
    ) -> None:
        emojis = self.db.get_emojis()
        if amount < config.MIN_DEPOSIT_INR:
            await self._send_or_edit(chat_id, message_id, quote(f"Minimum UPI amount is <b>₹{config.MIN_DEPOSIT_INR:g}</b>."), markup([[btn("Back", callback_data="menu:deposit", style="primary")]]))
            return

        user = self.db.get_user(user_id)
        cn = self.db.get_coin_name()
        meta_dict = meta or {}
        if pay_type == "giftcard":
            per_u = float(meta_dict.get("coins_per_user", self.db.inr_to_coins(amount)))
            max_u = int(meta_dict.get("max_users", 1))
            coins_expected = round(per_u * max_u, 2)
            bonus_coins = 0.0
            purpose_line = f"Gift Code Value: <b>{self.db.fmt_coins(per_u)} × {max_u} users</b> (Total {self.db.fmt_coins(coins_expected)})"
        else:
            brk = self.db.calculate_deposit_coins_breakdown(amount)
            coins_expected = brk["total_coins"]
            bonus_coins = brk["total_bonus_coins"]
            b_note = f" (Includes +{self.db.fmt_coins(bonus_coins)} Bonus!)" if bonus_coins > 0 else ""
            purpose_line = f"You Receive: <b>+{self.db.fmt_coins(coins_expected)}</b>{b_note}"

        try:
            order = await self.payments.create_upi_order(amount, user["full_name"] or f"User_{user_id}")
        except Exception as exc:
            await self._send_or_edit(chat_id, message_id, premium_card(emojis, "cross", "UPI Gateway Error", [f"<code>{esc_html(exc)}</code>"]), markup([[btn("Back", callback_data="menu:deposit", style="danger")]]))
            return

        order_id = order["order_id"]
        if message_id:
            await self.api.delete_message(chat_id, message_id)

        qr_caption = premium_card(
            emojis,
            "gift" if pay_type == "giftcard" else "wallet",
            f"Scan & Pay ₹{config.fmt_num(amount)}/- (0% Fee)",
            [
                purpose_line,
                f"Order ID: <code>{order_id}</code>",
                "Scan this QR in GPay, PhonePe, Paytm or BHIM, OR tap the green button below.",
                "Do not close — your Gift Code will auto-generate the second bank settles!" if pay_type == "giftcard" else f"Do not close — {esc_html(cn)} credit automatically the second bank settles!",
            ],
        )
        # Telegram inline buttons require HTTPS URLs (never upi://)
        qr_kb = markup([
            [btn(f"Pay ₹{config.fmt_num(amount)}/- Now", url=order["checkout_url"], style="success", emojis=emojis, icon_key="bolt")],
            [btn("Cancel Payment", callback_data=f"dep:cancel:{order_id}", style="danger", emojis=emojis, icon_key="cross")],
        ])
        qr_msg = await self.api.send_photo_bytes(chat_id, order["qr_bytes"], f"UPI_{order_id}.png", qr_caption, reply_markup=qr_kb)
        qr_msg_id = int(qr_msg.get("message_id", 0))

        # Live Payment Detection Progress Bar message right beneath QR
        prog_txt = premium_card(
            emojis,
            "clock",
            "Live Payment Detection Active",
            [
                "<code>▰▱▱▱▱▱▱▱▱▱</code> <b>Scanning UPI Gateway...</b>",
                f"Order: <code>{order_id}</code> | Value: <b>{self.db.fmt_coins(coins_expected)}</b>",
                "Time Left: <b>10m 00s</b>",
            ],
        )
        prog_msg = await self.api.send_message(chat_id, prog_txt)
        status_msg_id = int(prog_msg.get("message_id", 0))

        self.db.create_deposit(
            order_id,
            user_id,
            amount,
            chat_id=chat_id,
            qr_msg_id=qr_msg_id,
            status_msg_id=status_msg_id,
            coins_credited=coins_expected,
            pay_type=pay_type,
            meta_json=json.dumps(meta_dict) if meta_dict else "",
            bonus_coins=bonus_coins,
        )
        await self.send_log(
            "#GIFT_UPI_QR_CREATED" if pay_type == "giftcard" else "#PAYMENT_QR_CREATED",
            "gift" if pay_type == "giftcard" else "wallet",
            user,
            [
                ("Order ID", order_id),
                ("Amount (INR)", f"₹{amount:.2f}"),
                ("Coins Locked", self.db.fmt_coins(coins_expected)),
                ("Bonus Included", self.db.fmt_coins(bonus_coins)),
            ],
        )

        async def _on_progress(rem_s: int, _pos: int, anim_bar: str, stage_txt: str) -> None:
            mm, ss = divmod(rem_s, 60)
            updated = premium_card(
                self.db.get_emojis(),
                "clock",
                "Live Payment Detection Active",
                [
                    f"<code>{anim_bar}</code> <b>{esc_html(stage_txt)}</b>",
                    f"Order: <code>{order_id}</code> | Time Left: <b>{mm}m {ss:02d}s</b>",
                ],
            )
            if status_msg_id:
                await self.api.edit_message_text(chat_id, status_msg_id, updated)

        async def _on_paid(utr: str, sender: str, _paid_amt: float) -> None:
            await self.finalize_paid_deposit(order_id, utr, sender)

        async def _on_expired() -> None:
            dep = self.db.get_deposit(order_id)
            if not dep or dep["status"] != "pending":
                return
            self.db.mark_deposit_status(order_id, "expired")
            if qr_msg_id:
                await self.api.delete_message(chat_id, qr_msg_id)
            if status_msg_id:
                await self.api.edit_message_text(
                    chat_id,
                    status_msg_id,
                    premium_card(self.db.get_emojis(), "cross", "UPI Session Expired", [f"Order <code>{order_id}</code> timed out after 10 minutes."]),
                    reply_markup=markup([[btn("Try Again", callback_data="menu:deposit", style="primary"), btn("Home", callback_data="menu:home", style="danger")]]),
                )

        task = asyncio.create_task(
            self.payments.poll_with_progress(
                order_id=order_id,
                is_still_pending=lambda: (self.db.get_deposit(order_id) or {}).get("status") == "pending",
                on_progress=_on_progress,
                on_paid=_on_paid,
                on_expired=_on_expired,
            )
        )
        self.poll_tasks[order_id] = task

    async def finalize_paid_deposit(self, order_id: str, utr: str, sender_name: str) -> None:
        credited = self.db.mark_deposit_paid(order_id, utr, sender_name)
        if not credited:
            return
        emojis = self.db.get_emojis()
        chat_id = credited["chat_id"]
        if credited["qr_msg_id"]:
            await self.api.delete_message(chat_id, credited["qr_msg_id"])
        if credited["status_msg_id"]:
            await self.api.delete_message(chat_id, credited["status_msg_id"])

        coins_added = float(credited.get("coins_credited") or self.db.inr_to_coins(credited["amount"]))
        bonus_added = float(credited.get("bonus_coins") or 0.0)
        pay_type = str(credited.get("pay_type") or "wallet")
        cn = self.db.get_coin_name()
        cpr = self.db.get_coins_per_inr()

        # Pull customer's exact Telegram profile name, @username & live Telegram Profile Photo (DP)
        buyer_uid = int(credited["user_id"])
        buyer_rec = self.db.get_user(buyer_uid)
        buyer_exact_name = str(buyer_rec.get("full_name") or credited.get("user_name") or "Telegram User")
        buyer_username = str(buyer_rec.get("username") or "")
        buyer_photo_bytes: bytes | None = None
        try:
            _, buyer_photo_bytes = await self._get_cached_or_fetch_pfp(buyer_uid)
        except Exception:
            buyer_photo_bytes = None

        png_bytes, pdf_bytes = await asyncio.to_thread(
            generate_receipt_files,
            order_id=order_id,
            user_id=buyer_uid,
            user_name=buyer_exact_name,
            amount_inr=credited["amount"],
            utr=utr or "VERIFIED_INSTANT",
            new_balance=credited["new_balance"],
            owner_username=self.db.get_owner_username(),
            super_owner_id=self.db.get_super_owner_id(),
            logo_enabled=self.db.get_int("brand_logo_enabled", 1) == 1,
            bot_title=config.BOT_NAME,
            coins_credited=coins_added,
            coin_name=cn,
            coins_per_inr=cpr,
            user_username=buyer_username,
            user_photo_bytes=buyer_photo_bytes,
        )

        if pay_type == "giftcard" and credited.get("gift_code"):
            gcode = str(credited["gift_code"])
            gmeta = credited.get("gift_meta") or {}
            per_u = float(gmeta.get("coins_per_user", coins_added))
            max_u = int(gmeta.get("max_users", 1))
            bot_u = await self.api.get_bot_username()
            share_link = f"https://t.me/{bot_u}?start=redeem_{gcode}" if bot_u else f"/start redeem_{gcode}"
            caption = premium_card(
                emojis,
                "gift",
                "Gift / Promo Code Generated! 🎁",
                [
                    f"Gift Code: <code>{gcode}</code>",
                    f"Reward per User: <b>{self.db.fmt_coins(per_u)}</b> | Max Claims: <b>{max_u}</b>",
                    f"Amount Paid (UPI): <b>₹{credited['amount']:.2f}</b>",
                    f"Bank UTR: <code>{esc_html(utr or 'VERIFIED')}</code>",
                    f"1-Tap Claim Link:\n<code>{share_link}</code>",
                ],
                footer="Share the code or link above with anyone! Official PDF Invoice attached below.",
            )
            kb = markup([
                [btn("Buy Another Gift Code", callback_data="menu:buy_gift", style="primary", emojis=emojis, icon_key="gift")],
                [btn("Main Menu", callback_data="menu:home", style="success", emojis=emojis, icon_key="crown")],
            ])
            await self.api.send_photo_bytes(chat_id, png_bytes, f"GiftReceipt_{order_id}.png", caption, reply_markup=kb)
            await self.api.send_document_bytes(
                chat_id,
                pdf_bytes,
                f"Invoice_{order_id}.pdf",
                caption=quote(f"Official Verified PDF Invoice — <code>{order_id}</code>"),
                mime_type="application/pdf",
            )
            await self.send_log(
                "#USER_GIFT_CODE_BOUGHT",
                "gift",
                self.db.get_user(credited["user_id"]),
                [
                    ("Code", gcode),
                    ("Mode", f"UPI (₹{credited['amount']:.2f})"),
                    ("Value", f"{self.db.fmt_coins(per_u)} × {max_u} users"),
                    ("UTR", utr or "VERIFIED"),
                ],
                photo_bytes=png_bytes,
                photo_name=f"LogGift_{order_id}.png",
            )
            return

        cap_lines = [
            f"Credits Added: <b>+{self.db.fmt_coins(coins_added)}</b>",
            f"Amount Paid: <b>₹{credited['amount']:.2f}</b>",
            f"Updated Wallet: <b>{self.db.fmt_coins(credited['new_balance'])}</b>",
            f"Bank UTR: <code>{esc_html(utr or 'VERIFIED')}</code>",
            f"Order ID: <code>{order_id}</code>",
        ]
        if bonus_added > 0:
            cap_lines.insert(1, f"Bonus Included: <b>+{self.db.fmt_coins(bonus_added)} Extra Free! 🎉</b>")
        caption = premium_card(
            emojis,
            "check",
            "Payment Verified & Credited!",
            cap_lines,
            footer="Your official A4 PDF Invoice is attached right below.",
        )
        kb = markup([
            [btn("Order Services Now", callback_data="menu:apps", style="primary", emojis=emojis, icon_key="cart")],
            [btn("Main Menu", callback_data="menu:home", style="success", emojis=emojis, icon_key="crown")],
        ])
        await self.api.send_photo_bytes(chat_id, png_bytes, f"Receipt_{order_id}.png", caption, reply_markup=kb)
        await self.api.send_document_bytes(
            chat_id,
            pdf_bytes,
            f"Invoice_{order_id}.pdf",
            caption=quote(f"Official Verified PDF Invoice — <code>{order_id}</code>"),
            mime_type="application/pdf",
        )
        await self.send_log(
            "#UPI_DEPOSIT_VERIFIED",
            "check",
            self.db.get_user(credited["user_id"]),
            [
                ("Order ID", order_id),
                ("Amount Paid", f"₹{credited['amount']:.2f}"),
                ("Credits Added", f"+{self.db.fmt_coins(coins_added)} (Bonus: +{self.db.fmt_coins(bonus_added)})"),
                ("UTR", utr or "VERIFIED"),
                ("Sender", sender_name or "UPI User"),
                ("New Balance", self.db.fmt_coins(credited["new_balance"])),
            ],
            photo_bytes=png_bytes,
            photo_name=f"LogReceipt_{order_id}.png",
        )

    # ==================== BOT DM /update GITHUB SELF-UPDATER ====================
    def _find_git_repo(self) -> Path | None:
        here = Path(__file__).resolve().parent
        for cand in (here, here.parent, here.parent.parent):
            if (cand / ".git").exists():
                return cand
        return None

    async def _run_shell(self, args: list[str], cwd: Path, timeout: int = 120) -> tuple[int, str, str]:
        proc = await asyncio.create_subprocess_exec(
            *args,
            cwd=str(cwd),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            out_b, err_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except asyncio.TimeoutError:
            try:
                proc.kill()
            except Exception:
                pass
            return 124, "", f"Command timed out after {timeout}s"
        return int(proc.returncode or 0), out_b.decode("utf-8", errors="replace").strip(), err_b.decode("utf-8", errors="replace").strip()

    async def run_self_update(
        self,
        chat_id: int,
        user_id: int,
        msg_id: int | None = None,
        force: bool = False,
    ) -> None:
        emojis = self.db.get_emojis()
        if not self.db.is_super_owner(user_id):
            await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "alert", "Super Owner Only", ["Only the Super Owner can run <code>/update</code>."]))
            return

        repo = self._find_git_repo()
        if not repo:
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "cross",
                    "Git Repository Not Found",
                    ["No <code>.git</code> directory was found in this bot folder or its parent directory."],
                ),
            )
            return

        status_res = await self._send_or_edit(
            chat_id,
            msg_id,
            premium_card(
                emojis,
                "bolt",
                "Pulling Latest Code from GitHub...",
                [
                    f"Repository: <code>{esc_html(str(repo))}</code>",
                    "Running <code>git pull</code> and verifying syntax...",
                ],
            ),
        )
        live_msg_id = msg_id or int((status_res or {}).get("message_id") or 0)

        rc_before, before_sha, _ = await self._run_shell(["git", "rev-parse", "--short", "HEAD"], repo)
        if force:
            await self._run_shell(["git", "fetch", "--all", "--prune"], repo)
            rc_pull, out_pull, err_pull = await self._run_shell(["git", "pull", "--ff-only"], repo)
            if rc_pull != 0:
                rc_pull, out_pull, err_pull = await self._run_shell(["git", "reset", "--hard", "@{u}"], repo)
        else:
            rc_pull, out_pull, err_pull = await self._run_shell(["git", "pull", "--ff-only"], repo)

        if rc_pull != 0:
            detail = (err_pull or out_pull or "Unknown git error")[-400:]
            await self._send_or_edit(
                chat_id,
                live_msg_id or None,
                premium_card(
                    emojis,
                    "cross",
                    "Git Pull Failed",
                    [
                        f"<code>{esc_html(detail)}</code>",
                        "Tip: Send <code>/update force</code> if local tracked files were edited on VPS.",
                    ],
                ),
                markup([[btn("Admin Home", callback_data="adm:home", style="primary")]]),
            )
            return

        _, after_sha, _ = await self._run_shell(["git", "rev-parse", "--short", "HEAD"], repo)
        _, commit_msg, _ = await self._run_shell(["git", "log", "-1", "--pretty=format:%s"], repo)

        already_latest = ("Already up to date" in out_pull or (rc_before == 0 and before_sha == after_sha)) and not force
        if already_latest:
            await self._send_or_edit(
                chat_id,
                live_msg_id or None,
                premium_card(
                    emojis,
                    "check",
                    "Bot Already Up To Date!",
                    [
                        f"Current Commit: <code>{esc_html(after_sha)}</code>",
                        f"Latest Change: <b>{esc_html(commit_msg[:120])}</b>",
                        "No new GitHub commits found. Send <code>/update force</code> to restart anyway.",
                    ],
                ),
                markup([[btn("Admin Home", callback_data="adm:home", style="primary"), btn("Main Menu", callback_data="menu:home", style="danger")]]),
            )
            return

        # Install any updated Python packages if requirements.txt exists
        bot_dir = Path(__file__).resolve().parent
        req_file = bot_dir / "requirements.txt"
        pip_note = "Dependencies unchanged"
        if req_file.exists():
            rc_pip, _, err_pip = await self._run_shell([sys.executable, "-m", "pip", "install", "-q", "-r", str(req_file)], repo, timeout=180)
            pip_note = "Dependencies synced" if rc_pip == 0 else f"pip warning: {err_pip[-120:]}"

        # Safety syntax verification BEFORE restarting so broken code never takes the bot offline
        py_files = [str(p) for p in sorted(bot_dir.glob("*.py"))]
        if py_files:
            rc_chk, _, err_chk = await self._run_shell([sys.executable, "-m", "py_compile", *py_files], bot_dir, timeout=45)
            if rc_chk != 0:
                await self._send_or_edit(
                    chat_id,
                    live_msg_id or None,
                    premium_card(
                        emojis,
                        "alert",
                        "Syntax Check Failed — Restart Aborted!",
                        [
                            f"<code>{esc_html((err_chk or 'Compile error')[-400:])}</code>",
                            "Bot stayed online to protect uptime. Fix syntax & run <code>/update</code> again.",
                        ],
                    ),
                )
                return

        await self._send_or_edit(
            chat_id,
            live_msg_id or None,
            premium_card(
                emojis,
                "bolt",
                "Update Pulled! Restarting Bot...",
                [
                    f"Commit: <code>{esc_html(before_sha)}</code> -> <code>{esc_html(after_sha)}</code>",
                    f"Change: <b>{esc_html(commit_msg[:120])}</b>",
                    f"Packages: <b>{esc_html(pip_note)}</b>",
                    "Restarting cleanly now — confirmation message will appear in 3–5 seconds!",
                ],
            ),
        )
        await self.send_log(
            "#BOT_SELF_UPDATE",
            "bolt",
            self.db.get_user(user_id),
            [
                ("Commit", f"{before_sha} -> {after_sha}"),
                ("Summary", commit_msg[:100]),
                ("Mode", "Force" if force else "Fast-Forward"),
            ],
        )

        # Persist update notification target & flush Telegram offset so /update never loops!
        self.db.set_setting("pending_update_chat_id", str(chat_id))
        self.db.set_setting("pending_update_msg_id", str(live_msg_id))
        if self._last_offset > 0:
            self.db.set_setting("last_update_id", str(self._last_offset))
            try:
                await self.api.get_updates(offset=self._last_offset, timeout=0)
            except Exception:
                pass

        try:
            await self.api.close()
        except Exception:
            pass
        try:
            self.db.conn.close()
        except Exception:
            pass

        logger.info("Executing in-place bot restart via os.execv...")
        os.execv(sys.executable, [sys.executable, *sys.argv])

    # ==================== USER CALLBACK HANDLER ====================
    async def handle_callback(self, cb: dict[str, Any]) -> None:
        cb_id = cb["id"]
        data = str(cb.get("data", ""))
        from_user = cb["from"]
        user_id = int(from_user["id"])
        msg = cb.get("message") or {}
        chat_id = int(msg.get("chat", {}).get("id", user_id))
        msg_id = int(msg.get("message_id", 0))
        emojis = self.db.get_emojis()

        user, is_new = self.db.upsert_user(user_id, from_user.get("username", ""), f"{from_user.get('first_name', '')} {from_user.get('last_name', '')}".strip())
        if is_new:
            await self.send_log("#NEW_USER_JOINED", "user", user, [("Source", "Callback")])

        if int(user.get("banned", 0)) == 1 and not self.db.is_super_owner(user_id):
            await self.api.answer_callback(cb_id, "Your account is restricted.", show_alert=True)
            return

        if data.startswith("adm:"):
            await self.handle_admin_callback(cb_id, chat_id, msg_id, user_id, data)
            return

        if self.db.is_service_stopped() and not self.db.is_admin(user_id):
            await self.api.answer_callback(cb_id, "Bot is under maintenance. Please wait.", show_alert=True)
            return

        if data == "fsub:verify":
            missing = await self.check_fsub(user_id)
            if missing:
                await self.api.answer_callback(cb_id, f"Please join all {len(missing)} required channels first!", show_alert=True)
                await self.send_fsub_gate(chat_id, missing, msg_id)
                return
            await self.api.answer_callback(cb_id, "Membership Verified!")
            await self._post_verification_rewards(chat_id, user_id)
            await self.show_main_menu(chat_id, user_id, msg_id)
            return

        missing = await self.check_fsub(user_id)
        if missing:
            await self.api.answer_callback(cb_id, "Join required channels first.")
            await self.send_fsub_gate(chat_id, missing, msg_id)
            return

        # ---- Main Menu Actions ----
        if data == "menu:home":
            self.states.pop(user_id, None)
            await self.api.answer_callback(cb_id)
            await self.show_main_menu(chat_id, user_id, msg_id)
            return

        if data == "menu:apps":
            await self.api.answer_callback(cb_id)
            await self.show_apps_menu(chat_id, msg_id)
            return

        if data == "menu:bestsellers":
            await self.api.answer_callback(cb_id)
            await self.show_best_sellers(chat_id, user_id, msg_id)
            return

        if data == "menu:favorites":
            await self.api.answer_callback(cb_id)
            await self.show_favorites_menu(chat_id, user_id, msg_id)
            return

        if data == "menu:dstore":
            await self.api.answer_callback(cb_id)
            await self.show_diamond_store_menu(chat_id, user_id, msg_id)
            return

        if data == "menu:tools":
            await self.api.answer_callback(cb_id)
            await self.show_wallet_tools_menu(chat_id, user_id, msg_id)
            return

        if data == "menu:checkin":
            res = self.db.claim_daily_checkin(user_id)
            if res.get("disabled"):
                await self.api.answer_callback(cb_id, "Daily Check-In is currently paused.", show_alert=True)
                return
            bar, pct = make_progress_bar(int(res.get("streak", 1)), int(res.get("max_streak", 7)))
            if res.get("already_claimed"):
                await self.api.answer_callback(cb_id, "Already claimed today! Come back tomorrow.", show_alert=True)
                card = premium_card(
                    emojis,
                    "clock",
                    "Daily Check-In Already Claimed!",
                    [
                        f"Current Streak: <b>Day {res['streak']}/{res['max_streak']}</b>",
                        f"Progress: <code>{bar}</code> <b>{pct}%</b>",
                        f"Tomorrow's Reward: <b>+{self.db.fmt_coins(res['next_reward'])}</b>",
                    ],
                )
            else:
                await self.api.answer_callback(cb_id, f"+{self.db.fmt_coins(res['reward'])} Claimed! 🔥")
                card = premium_card(
                    emojis,
                    "gift",
                    f"Daily Check-In Claimed! (Day {res['streak']})",
                    [
                        f"Free Reward Credited: <b>+{self.db.fmt_coins(res['reward'])}</b>",
                        f"Updated Wallet: <b>{self.db.fmt_coins(res['new_balance'])}</b>",
                        f"Streak: <code>{bar}</code> <b>{pct}%</b> ({res['streak']}/{res['max_streak']} days)",
                        f"Come back tomorrow for: <b>+{self.db.fmt_coins(res['next_reward'])}</b>!",
                    ],
                )
                await self.send_log("#DAILY_CHECKIN", "gift", self.db.get_user(user_id), [("Streak", f"Day {res['streak']}"), ("Reward", f"+{self.db.fmt_coins(res['reward'])}")])
            await self._send_or_edit(chat_id, msg_id, card, markup([[btn("Order Services", callback_data="menu:apps", style="success", emojis=emojis, icon_key="cart"), btn("Main Menu", callback_data="menu:home", style="danger")]]))
            return

        if data.startswith("fav:tog:"):
            parts = data.split(":")
            sid = int(parts[2])
            saved = self.db.toggle_favorite(user_id, sid)
            await self.api.answer_callback(cb_id, "⭐ Added to Favorites!" if saved else "Removed from Favorites.")
            await self.show_service_detail(chat_id, user_id, sid, parts[3], parts[4], msg_id)
            return

        if data.startswith("bulk:") and data != "bulk:confirm":
            sid = int(data.split(":")[1])
            svc = self.db.get_service(sid)
            if not svc or self.db.is_service_hidden(sid):
                await self.api.answer_callback(cb_id, "This service is currently unavailable.", show_alert=True)
                return
            self.states[user_id] = {"step": "bulk_links", "service_id": sid}
            await self.api.answer_callback(cb_id)
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "bolt",
                    f"Bulk Multi-Link Order — Step 1/2 (#{sid})",
                    [
                        f"Service: <b>{esc_html(svc['name'])}</b>",
                        "Send <b>2 to 20 target links</b>, <b>one link per line</b>:",
                        "<code>https://instagram.com/p/link1\nhttps://instagram.com/p/link2\nhttps://instagram.com/p/link3</code>",
                    ],
                ),
                markup([[btn("Cancel", callback_data="menu:home", style="danger")]]),
            )
            return

        if data == "bulk:confirm":
            st = self.states.pop(user_id, None)
            if not st or st.get("step") != "bulk_confirm":
                await self.api.answer_callback(cb_id, "Bulk order session expired.", show_alert=True)
                return
            svc = self.db.get_service(int(st["service_id"]))
            if not svc:
                await self.api.answer_callback(cb_id, "Service missing.")
                return
            links: list[str] = list(st.get("links") or [])
            qty = int(st["quantity"])
            margin = self.db.get_effective_margin(svc.get("app_key"))
            disc = self.db.get_user_discount_info(user)
            cpr = self.db.get_coins_per_inr()
            p_cost, chg_inr, chg_coins, _ = calculate_order_pricing_coins(
                float(svc["provider_rate"]), margin, qty, self.db.get_currency_multiplier(), disc["discount_pct"], cpr
            )
            total_needed = round(chg_coins * len(links), 2)
            cur_bal = float(self.db.get_user(user_id)["balance"])
            if cur_bal + 1e-6 < total_needed:
                await self.api.answer_callback(cb_id, f"Insufficient {self.db.get_coin_name()} balance!", show_alert=True)
                await self.show_deposit_menu(chat_id, user_id, msg_id)
                return
            created_codes: list[str] = []
            wait_p = self.db.get_waiting_period()
            for lk in links:
                ord_obj = self.db.create_manual_order(user_id, svc, lk, qty, p_cost, chg_inr, wait_p, charged_coins=chg_coins)
                if ord_obj:
                    created_codes.append(ord_obj["order_code"])
                    await self._dispatch_order_to_log_channel(ord_obj)
            await self.api.answer_callback(cb_id, f"{len(created_codes)} Bulk Orders Placed!")
            rem_bal = self.db.get_user(user_id)["balance"]
            codes_str = ", ".join(f"#{c}" for c in created_codes)
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "check",
                    f"Bulk Order Placed! ({len(created_codes)} Links)",
                    [
                        f"Service: <b>{esc_html(svc['name'])}</b>",
                        f"Qty per Link: <b>{qty:,}</b> | Total Links: <b>{len(created_codes)}</b>",
                        f"Total Deducted: <b>{self.db.fmt_coins(round(chg_coins * len(created_codes), 2))}</b>",
                        f"Remaining Wallet: <b>{self.db.fmt_coins(rem_bal)}</b>",
                        f"Order IDs: <code>{esc_html(codes_str)}</code>",
                    ],
                ),
                markup([[btn("My Orders", callback_data="menu:orders", style="primary", emojis=emojis, icon_key="clock"), btn("Main Menu", callback_data="menu:home", style="success")]]),
            )
            return

        if data.startswith("dstore:pick:"):
            ds_id = int(data.split(":")[2])
            item = self.db.get_diamond_service(ds_id)
            if not item:
                await self.api.answer_callback(cb_id, "Diamond package no longer available.", show_alert=True)
                return
            d_bal = float(self.db.get_user(user_id).get("diamonds", 0.0))
            if d_bal + 1e-6 < float(item["diamond_price"]):
                need = round(float(item["diamond_price"]) - d_bal, 2)
                await self.api.answer_callback(cb_id, f"Need {self.db.fmt_diamonds(need)} more! Invite friends to earn free 💎.", show_alert=True)
                return
            self.states[user_id] = {"step": "dstore_link", "ds_id": ds_id}
            await self.api.answer_callback(cb_id)
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "crown",
                    f"💎 Redeem Diamond Package",
                    [
                        f"Package: <b>{esc_html(item['title'])}</b>",
                        f"Quantity: <b>{item['quantity']:,}</b>",
                        f"Cost: <b>{self.db.fmt_diamonds(item['diamond_price'])}</b> (Your Balance: {self.db.fmt_diamonds(d_bal)})",
                        "Send your public target link or @username now:",
                    ],
                ),
                markup([[btn("Cancel", callback_data="menu:dstore", style="danger")]]),
            )
            return

        if data == "dstore:confirm":
            st = self.states.pop(user_id, None)
            if not st or st.get("step") != "dstore_confirm":
                await self.api.answer_callback(cb_id, "Session expired.", show_alert=True)
                return
            item = self.db.get_diamond_service(int(st["ds_id"]))
            if not item:
                await self.api.answer_callback(cb_id, "Package missing.", show_alert=True)
                return
            order = self.db.create_diamond_order(user_id, item, str(st["link"]), self.db.get_waiting_period())
            if not order:
                await self.api.answer_callback(cb_id, "Insufficient 💎 Diamonds!", show_alert=True)
                await self.show_diamond_store_menu(chat_id, user_id, msg_id)
                return
            await self.api.answer_callback(cb_id, f"💎 Order #{order['order_code']} Confirmed!")
            rem_d = float(self.db.get_user(user_id).get("diamonds", 0.0))
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "check",
                    f"💎 Diamond Order #{order['order_code']} Placed!",
                    [
                        f"Package: <b>{esc_html(order['service_name'])}</b>",
                        f"Quantity: <b>{order['quantity']:,}</b>",
                        f"Target: <code>{esc_html(order['link'])}</code>",
                        f"Paid: <b>{self.db.fmt_diamonds(order['charged_diamonds'])}</b>",
                        f"Remaining Diamonds: <b>{self.db.fmt_diamonds(rem_d)}</b>",
                    ],
                ),
                markup([[btn("My Orders", callback_data="menu:orders", style="primary"), btn("Main Menu", callback_data="menu:home", style="success")]]),
            )
            await self._dispatch_order_to_log_channel(order)
            return

        if data == "menu:buy_gift":
            if self.db.get_int("user_gift_buy_enabled", 1) != 1:
                await self.api.answer_callback(cb_id, "Gift code purchases are currently disabled.", show_alert=True)
                return
            self.states[user_id] = {"step": "user_buygift_amt"}
            await self.api.answer_callback(cb_id)
            cn = self.db.get_coin_name()
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "gift",
                    "Buy Shareable Gift / Promo Code (Step 1/2)",
                    [
                        f"Create your own gift code to share with friends, giveaways, or groups!",
                        f"Send how many <b>{esc_html(cn)} per user</b> the code should grant (e.g. <code>500</code>):",
                    ],
                ),
                markup([[btn("Cancel", callback_data="menu:tools", style="danger")]]),
            )
            return

        if data == "buygift:wallet":
            st = self.states.pop(user_id, None)
            if not st or st.get("step") != "user_buygift_confirm":
                await self.api.answer_callback(cb_id, "Session expired.", show_alert=True)
                return
            res = self.db.buy_gift_code_from_wallet(user_id, float(st["per_user"]), int(st["max_users"]))
            if not res["ok"]:
                await self.api.answer_callback(cb_id, res["error"], show_alert=True)
                await self.show_wallet_tools_menu(chat_id, user_id, msg_id)
                return
            await self.api.answer_callback(cb_id, f"Gift Code {res['code']} Created! 🎁")
            bot_u = await self.api.get_bot_username()
            share_link = f"https://t.me/{bot_u}?start=redeem_{res['code']}" if bot_u else f"/start redeem_{res['code']}"
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "gift",
                    "Gift / Promo Code Created! 🎁",
                    [
                        f"Gift Code: <code>{res['code']}</code>",
                        f"Value: <b>{self.db.fmt_coins(res['coins_per_user'])}</b> × <b>{res['max_users']} users</b>",
                        f"Deducted from Wallet: <b>{self.db.fmt_coins(res['total_cost'])}</b>",
                        f"Remaining Wallet: <b>{self.db.fmt_coins(res['new_balance'])}</b>",
                        f"1-Tap Claim Link:\n<code>{share_link}</code>",
                    ],
                ),
                markup([[btn("Wallet Tools", callback_data="menu:tools", style="primary"), btn("Main Menu", callback_data="menu:home", style="success")]]),
            )
            await self.send_log(
                "#USER_GIFT_CODE_BOUGHT",
                "gift",
                self.db.get_user(user_id),
                [("Code", res["code"]), ("Mode", "Coin Wallet"), ("Value", f"{self.db.fmt_coins(res['coins_per_user'])} × {res['max_users']}"), ("Total", self.db.fmt_coins(res["total_cost"]))],
            )
            return

        if data == "buygift:upi":
            st = self.states.pop(user_id, None)
            if not st or st.get("step") != "user_buygift_confirm":
                await self.api.answer_callback(cb_id, "Session expired.", show_alert=True)
                return
            inr_cost = max(config.MIN_DEPOSIT_INR, round(float(st["inr_cost"]), 2))
            await self.api.answer_callback(cb_id, f"Generating ₹{config.fmt_num(inr_cost)} Gift UPI QR...")
            await self.start_upi_payment(
                chat_id,
                user_id,
                inr_cost,
                msg_id,
                pay_type="giftcard",
                meta={"coins_per_user": float(st["per_user"]), "max_users": int(st["max_users"])},
            )
            return

        if data == "menu:transfer":
            t_cfg = self.db.get_transfer_config()
            if not t_cfg["enabled"]:
                await self.api.answer_callback(cb_id, "Coin transfers are currently disabled.", show_alert=True)
                return
            self.states[user_id] = {"step": "transfer_target"}
            await self.api.answer_callback(cb_id)
            cn = self.db.get_coin_name()
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "wallet",
                    f"Transfer {cn} to User (Step 1/2)",
                    [
                        f"Transfer Fee: <b>{t_cfg['fee_pct']:g}%</b> | Minimum: <b>{self.db.fmt_coins(t_cfg['min_coins'])}</b>",
                        "Send the receiver's <b>Telegram User ID</b> or <b>@username</b>:",
                    ],
                ),
                markup([[btn("Cancel", callback_data="menu:tools", style="danger")]]),
            )
            return

        if data == "transfer:confirm":
            st = self.states.pop(user_id, None)
            if not st or st.get("step") != "transfer_confirm":
                await self.api.answer_callback(cb_id, "Transfer session expired.", show_alert=True)
                return
            res = self.db.transfer_coins(user_id, int(st["target_id"]), float(st["amount"]))
            if not res["ok"]:
                await self.api.answer_callback(cb_id, res["error"], show_alert=True)
                await self.show_wallet_tools_menu(chat_id, user_id, msg_id)
                return
            await self.api.answer_callback(cb_id, "Transfer Successful! ✅")
            recv = res["receiver"]
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "check",
                    "Transfer Sent Successfully!",
                    [
                        f"Receiver: <b>{esc_html(recv['full_name'])}</b> (<code>{recv['user_id']}</code>)",
                        f"Sent Amount: <b>{self.db.fmt_coins(res['amount'])}</b>",
                        f"Transfer Fee ({res['fee_pct']:g}%): <b>{self.db.fmt_coins(res['fee'])}</b>",
                        f"Total Deducted: <b>{self.db.fmt_coins(res['total_deducted'])}</b>",
                        f"Your New Wallet: <b>{self.db.fmt_coins(res['sender_balance'])}</b>",
                    ],
                ),
                markup([[btn("Wallet Tools", callback_data="menu:tools", style="primary"), btn("Main Menu", callback_data="menu:home", style="success")]]),
            )
            try:
                await self.api.send_message(
                    int(recv["user_id"]),
                    premium_card(
                        emojis,
                        "wallet",
                        "Coins Received! 💰",
                        [
                            f"From: <b>{esc_html(user['full_name'])}</b> (<code>{user_id}</code>)",
                            f"Credited: <b>+{self.db.fmt_coins(res['amount'])}</b>",
                            f"Updated Wallet: <b>{self.db.fmt_coins(res['receiver_balance'])}</b>",
                        ],
                    ),
                )
            except Exception:
                pass
            await self.send_log(
                "#COIN_TRANSFER",
                "wallet",
                self.db.get_user(user_id),
                [
                    ("Receiver", f"{recv['full_name']} ({recv['user_id']})"),
                    ("Amount", self.db.fmt_coins(res["amount"])),
                    ("Fee", f"{self.db.fmt_coins(res['fee'])} ({res['fee_pct']:g}%)"),
                ],
            )
            return

        if data == "menu:help":
            await self.api.answer_callback(cb_id)
            await self.show_help_menu(chat_id, user_id, "main", msg_id)
            return

        if data.startswith("help:"):
            await self.api.answer_callback(cb_id)
            await self.show_help_menu(chat_id, user_id, data.split(":", 1)[1], msg_id)
            return

        if data.startswith("app:"):
            await self.api.answer_callback(cb_id)
            await self.show_subservices_menu(chat_id, data.split(":", 1)[1], msg_id)
            return

        if data.startswith("sub:"):
            _, app_key, sub_key, page_s = data.split(":")
            await self.api.answer_callback(cb_id)
            await self.show_packages_page(chat_id, user_id, app_key, sub_key, int(page_s), msg_id)
            return

        if data.startswith("svc:"):
            parts = data.split(":")
            await self.api.answer_callback(cb_id)
            await self.show_service_detail(chat_id, user_id, int(parts[1]), parts[2], parts[3], msg_id)
            return

        if data.startswith("buy:"):
            sid = int(data.split(":")[1])
            svc = self.db.get_service(sid)
            if not svc or self.db.is_service_hidden(sid):
                await self.api.answer_callback(cb_id, "This service is currently unavailable.", show_alert=True)
                return
            self.states[user_id] = {"step": "order_link", "service_id": sid}
            await self.api.answer_callback(cb_id)
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(emojis, "cart", f"Step 1/2 — Send Target Link (#{sid})", [f"Service: <b>{esc_html(svc['name'])}</b>", "Send the exact profile/post/channel link or @username now."]),
                markup([[btn("Cancel Order", callback_data="menu:home", style="danger", emojis=emojis, icon_key="cross")]]),
            )
            return

        if data.startswith("reorder:"):
            code = data.split(":", 1)[1]
            prev = self.db.get_order(code)
            if not prev or int(prev["user_id"]) != user_id:
                await self.api.answer_callback(cb_id, "Order not found.", show_alert=True)
                return
            svc = self.db.get_service(int(prev["service_id"]))
            if not svc or self.db.is_service_hidden(int(prev["service_id"])):
                await self.api.answer_callback(cb_id, "This service is currently hidden or unavailable.", show_alert=True)
                return
            rate_coins, _, _, disc = self._user_service_rate(user, svc)
            self.states[user_id] = {"step": "order_qty", "service_id": int(svc["service_id"]), "link": prev["link"]}
            await self.api.answer_callback(cb_id, f"Re-ordering #{code} — enter quantity!")
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "fire",
                    f"1-Tap Re-Order (#{svc['service_id']})",
                    [
                        f"Service: <b>{esc_html(svc['name'])}</b>",
                        f"Pre-filled Target: <code>{esc_html(prev['link'])}</code>",
                        f"Current Rate: <b>{self.db.fmt_coins(rate_coins)} / 1,000</b>" + (f" (-{disc['discount_pct']:g}% VIP)" if disc["discount_pct"] > 0 else ""),
                        f"Allowed Range: <b>{svc['min_qty']:,}</b> to <b>{svc['max_qty']:,}</b>",
                        f"Last Quantity: <b>{prev['quantity']:,}</b> — send your new quantity now!",
                    ],
                ),
                markup([[btn("Cancel", callback_data="menu:orders", style="danger")]]),
            )
            return

        if data.startswith("refill:"):
            code = data.split(":", 1)[1]
            prev = self.db.get_order(code)
            if not prev or int(prev["user_id"]) != user_id:
                await self.api.answer_callback(cb_id, "Order not found.", show_alert=True)
                return
            if prev["status"] != "completed" or int(prev.get("refill_eligible", 0)) != 1:
                await self.api.answer_callback(cb_id, "This order is not eligible for refill.", show_alert=True)
                return
            if prev.get("refill_requested_at") and prev.get("refill_requested_at") != "DONE":
                await self.api.answer_callback(cb_id, "Refill is already queued with our team!", show_alert=True)
                return
            updated = self.db.mark_order_refill_requested(code)
            await self.api.answer_callback(cb_id, f"Refill requested for #{code}!", show_alert=True)
            if updated:
                await self._alert_admins_refill(updated, user)
                await self.send_log(
                    "#REFILL_REQUESTED",
                    "bolt",
                    user,
                    [
                        ("Order Code", updated["order_code"]),
                        ("Service", f"#{updated['service_id']} — {updated['service_name'][:45]}"),
                        ("Target Link", updated["link"]),
                        ("Quantity", f"{updated['quantity']:,}"),
                    ],
                )
            await self._show_user_orders(chat_id, user_id, msg_id)
            return

        if data == "order:confirm":
            st = self.states.pop(user_id, None)
            if not st or st.get("step") != "order_confirm":
                await self.api.answer_callback(cb_id, "Order session expired.", show_alert=True)
                return
            svc = self.db.get_service(int(st["service_id"]))
            if not svc:
                await self.api.answer_callback(cb_id, "Service missing.")
                return
            qty = int(st["quantity"])
            link = str(st["link"])
            margin = self.db.get_effective_margin(svc.get("app_key"))
            disc = self.db.get_user_discount_info(user)
            cpr = self.db.get_coins_per_inr()
            p_cost, charged_inr, charged_coins, _ = calculate_order_pricing_coins(
                float(svc["provider_rate"]), margin, qty, self.db.get_currency_multiplier(), disc["discount_pct"], cpr
            )
            order = self.db.create_manual_order(
                user_id,
                svc,
                link,
                qty,
                p_cost,
                charged_inr,
                self.db.get_waiting_period(),
                charged_coins=charged_coins,
            )
            if not order:
                await self.api.answer_callback(cb_id, f"Insufficient {self.db.get_coin_name()} balance!", show_alert=True)
                await self.show_deposit_menu(chat_id, user_id, msg_id)
                return
            await self.api.answer_callback(cb_id, f"Order #{order['order_code']} Confirmed!")
            rem_bal = self.db.get_user(user_id)["balance"]
            confirm_txt = premium_card(
                emojis,
                "check",
                f"Order #{order['order_code']} Placed!",
                [
                    f"Service: <b>{esc_html(order['service_name'])}</b>",
                    f"Quantity: <b>{order['quantity']:,}</b>",
                    f"Target Link: <code>{esc_html(order['link'])}</code>",
                    f"Deducted: <b>{self.db.fmt_coins(order['charged_coins'])}</b>",
                    f"Remaining Wallet: <b>{self.db.fmt_coins(rem_bal)}</b>",
                    f"Estimated Fulfillment: <b>{esc_html(order['waiting_period'])}</b>",
                ],
                footer="Our fulfillment team has received your order. You will get an instant alert upon completion.",
            )
            await self._send_or_edit(chat_id, msg_id, confirm_txt, markup([[btn("My Orders", callback_data="menu:orders", style="primary", emojis=emojis, icon_key="clock"), btn("Main Menu", callback_data="menu:home", style="success", emojis=emojis, icon_key="crown")]]))
            await self._dispatch_order_to_log_channel(order)
            return

        if data == "menu:deposit":
            await self.api.answer_callback(cb_id)
            await self.show_deposit_menu(chat_id, user_id, msg_id)
            return

        if data.startswith("dep:amt:"):
            amt = float(data.split(":")[2])
            await self.api.answer_callback(cb_id, f"Creating ₹{config.fmt_num(amt)} UPI QR...")
            await self.start_upi_payment(chat_id, user_id, amt, msg_id)
            return

        if data == "dep:custom":
            self.states[user_id] = {"step": "dep_pad", "val": ""}
            await self.api.answer_callback(cb_id)
            await self._show_dep_numpad(chat_id, msg_id, "")
            return

        if data.startswith("dep_pad:"):
            key = data.split(":")[1]
            st = self.states.get(user_id)
            if not st or st.get("step") != "dep_pad":
                await self.api.answer_callback(cb_id, "Expired.")
                return
            val = str(st.get("val", ""))
            if key == "clear":
                val = ""
            elif key == "submit":
                if not val or float(val) < config.MIN_DEPOSIT_INR:
                    await self.api.answer_callback(cb_id, f"Min deposit is ₹{config.MIN_DEPOSIT_INR:g}", show_alert=True)
                    return
                self.states.pop(user_id, None)
                await self.api.answer_callback(cb_id, f"Generating ₹{val} UPI QR...")
                await self.start_upi_payment(chat_id, user_id, float(val), msg_id)
                return
            elif key.isdigit() and len(val) < 6:
                val += key
            st["val"] = val
            await self.api.answer_callback(cb_id)
            await self._show_dep_numpad(chat_id, msg_id, val)
            return

        if data.startswith("dep:cancel:"):
            oid = data.split(":")[2]
            dep = self.db.get_deposit(oid)
            self.db.mark_deposit_status(oid, "cancelled")
            if dep and dep.get("status_msg_id"):
                await self.api.delete_message(chat_id, int(dep["status_msg_id"]))
            await self.api.answer_callback(cb_id, "Payment cancelled.")
            await self.show_main_menu(chat_id, user_id, msg_id)
            return

        if data == "menu:profile":
            await self.api.answer_callback(cb_id)
            await self.show_profile(chat_id, user_id, msg_id)
            return

        if data == "menu:orders":
            await self.api.answer_callback(cb_id)
            await self._show_user_orders(chat_id, user_id, msg_id)
            return

        if data == "menu:redeem":
            self.states[user_id] = {"step": "user_redeem"}
            await self.api.answer_callback(cb_id)
            await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "gift", "Redeem Promo / Gift Code", [f"Send your gift code below to claim instant {esc_html(self.db.get_coin_name())}."]), markup([[btn("Cancel", callback_data="menu:home", style="danger")]]))
            return

        if data == "menu:search":
            self.states[user_id] = {"step": "user_search"}
            await self.api.answer_callback(cb_id)
            await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "fire", "Search SMM Catalog", ["Send any keyword or Service ID (e.g. <code>Telegram Members</code> or <code>Instagram Reels</code>)."]), markup([[btn("Cancel", callback_data="menu:home", style="danger")]]))
            return

        if data == "menu:leaders":
            await self.api.answer_callback(cb_id)
            top = self.db.top_referrers(10)
            lines = [f"{i}. <b>{esc_html(r['full_name'])}</b> — <b>{r['referrals']}</b> Referrals" for i, r in enumerate(top, 1)] or ["Be the first to invite friends and claim the #1 VIP spot!"]
            await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "crown", "Top Referrers Leaderboard", lines), markup([[btn("My Referral Link", callback_data="menu:profile", style="success", emojis=emojis, icon_key="user"), btn("Main Menu", callback_data="menu:home", style="danger")]]))
            return

        if data == "menu:support":
            self.states[user_id] = {"step": "user_support"}
            sup_u = self.db.get_support_username()
            await self.api.answer_callback(cb_id)
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "support",
                    "Contact Support Desk",
                    [
                        f"Official Support ID: <b>@{esc_html(sup_u)}</b>",
                        "Tap the Direct DM button below OR send your message/screenshot right here in chat and our admin will reply inside this bot.",
                    ],
                ),
                markup([
                    [btn(f"Direct DM @{sup_u}", url=f"https://t.me/{sup_u}", style="success", emojis=emojis, icon_key="support")],
                    [btn("Cancel", callback_data="menu:home", style="danger", emojis=emojis, icon_key="arrow")],
                ]),
            )
            return

        await self.api.answer_callback(cb_id)

    # ==================== MESSAGE HANDLER ====================
    async def handle_message(self, message: dict[str, Any]) -> None:
        from_user = message.get("from")
        if not from_user or from_user.get("is_bot"):
            return
        user_id = int(from_user["id"])
        chat_id = int(message["chat"]["id"])
        if message["chat"].get("type") != "private":
            return
        text = (message.get("text") or "").strip()
        emojis = self.db.get_emojis()

        # Parse /start payloads (ref_<id> or redeem_<CODE>)
        referred_by: int | None = None
        redeem_arg = ""
        if text.startswith("/start"):
            arg = text.split(maxsplit=1)[1].strip() if " " in text else ""
            if arg.startswith("ref_") and arg[4:].isdigit() and int(arg[4:]) != user_id:
                referred_by = int(arg[4:])
            elif arg.startswith("redeem_"):
                redeem_arg = arg[7:].strip().upper()

        user, is_new = self.db.upsert_user(user_id, from_user.get("username", ""), f"{from_user.get('first_name', '')} {from_user.get('last_name', '')}".strip(), referred_by=referred_by)
        if is_new:
            await self.send_log("#NEW_USER_JOINED", "user", user, [("Referred By", str(referred_by or "Organic"))])

        if int(user.get("banned", 0)) == 1 and not self.db.is_super_owner(user_id):
            await self.api.send_message(chat_id, premium_card(emojis, "alert", "Account Restricted", [f"Contact @{esc_html(self.db.get_owner_username())} for assistance."]))
            return

        # /update — Super Owner DM auto git-pull & safe in-place restart
        if text.lower() in ("/update", "/update force") or text.lower().startswith("/update@"):
            parts_u = text.lower().split()
            if parts_u[0].split("@")[0] == "/update":
                force_flag = len(parts_u) > 1 and parts_u[1] == "force"
                self.states.pop(user_id, None)
                await self.run_self_update(chat_id, user_id, force=force_flag)
                return

        # /getemoji helper for extracting 3D Custom Emoji IDs (from text, reply, captions, or custom emoji stickers)
        if text.startswith("/getemoji"):
            found: list[str] = []
            for src in (message, message.get("reply_to_message") or {}):
                if not isinstance(src, dict):
                    continue
                st_obj = src.get("sticker") or {}
                if isinstance(st_obj, dict) and st_obj.get("custom_emoji_id"):
                    found.append(str(st_obj["custom_emoji_id"]))
                for ent in (src.get("entities") or []) + (src.get("caption_entities") or []):
                    if ent.get("type") == "custom_emoji" and ent.get("custom_emoji_id"):
                        found.append(str(ent["custom_emoji_id"]))
            # Deduplicate while preserving order
            unique_found = list(dict.fromkeys(found))
            if unique_found:
                lines = [f'<tg-emoji emoji-id="{eid}">✨</tg-emoji> <code>{eid}</code>' for eid in unique_found]
                await self.api.send_message(chat_id, premium_card(emojis, "star", "Extracted 3D Custom Emoji IDs", lines))
            else:
                await self.api.send_message(chat_id, quote("Reply to a Premium Emoji / Sticker with <code>/getemoji</code> or send <code>/getemoji [emoji]</code>."))
            return

        if text == "/admin" and self.db.is_admin(user_id):
            self.states.pop(user_id, None)
            await self.show_admin_home(chat_id, user_id)
            return

        if self.db.is_admin(user_id) and await self.handle_admin_input(message, user_id, chat_id):
            return

        if self.db.is_service_stopped() and not self.db.is_admin(user_id):
            await self.api.send_message(chat_id, premium_card(emojis, "alert", "Bot Under Maintenance", [f"Services are temporarily paused. Support: @{esc_html(self.db.get_owner_username())}"]))
            return

        if text.startswith("/start"):
            self.states.pop(user_id, None)
            if int(user.get("seen_intro", 0)) == 0:
                self.db.conn.execute("UPDATE users SET seen_intro = 1 WHERE user_id = ?", (user_id,))
                self.db.conn.commit()

            intro_cfg = self.db.get_start_intro_config()
            preloaded_dp_id: str | None = None
            pfp_checked = False
            missing: list[dict[str, Any]] = []

            if intro_cfg["enabled"]:
                st_id = intro_cfg["sticker_id"]
                em_txt = intro_cfg["emoji"] or tg_emoji(emojis, "welcome")
                dur_sec = intro_cfg["duration"]
                sent_intro: dict[str, Any] | None = None
                try:
                    sent_intro = await self.api.send_sticker(chat_id, st_id) if st_id else await self.api.send_message(chat_id, em_txt)
                except Exception:
                    sent_intro = None

                # While the intro emoji/sticker stays on screen, download user PFP & check F-Sub in background
                t_start = time.monotonic()
                pfp_task = asyncio.create_task(self._preload_user_pfp(user_id))
                fsub_task = asyncio.create_task(self.check_fsub(user_id))
                try:
                    preloaded_dp_id, _ = await pfp_task
                    pfp_checked = True
                except Exception:
                    preloaded_dp_id = None
                    pfp_checked = True
                try:
                    missing = await fsub_task
                except Exception:
                    missing = []

                if sent_intro and sent_intro.get("message_id"):
                    remaining = max(0.0, dur_sec - (time.monotonic() - t_start))
                    if remaining > 0:
                        await asyncio.sleep(remaining)
                    try:
                        await self.api.delete_message(chat_id, int(sent_intro["message_id"]))
                    except Exception:
                        pass
            else:
                missing = await self.check_fsub(user_id)

            if missing:
                await self.send_fsub_gate(chat_id, missing)
                return
            await self._post_verification_rewards(chat_id, user_id)

            if redeem_arg:
                await self._process_promo_claim(chat_id, user_id, redeem_arg)
            await self.show_main_menu(
                chat_id,
                user_id,
                with_splash=True,
                preloaded_dp_id=preloaded_dp_id,
                pfp_already_checked=pfp_checked,
            )
            return

        # User active states
        st = self.states.get(user_id)
        if not st:
            return
        step = st.get("step")

        if step == "order_link" and text:
            svc = self.db.get_service(int(st["service_id"]))
            if not svc:
                self.states.pop(user_id, None)
                return
            st["step"] = "order_qty"
            st["link"] = text
            rate_coins, _, _, disc = self._user_service_rate(user, svc)
            await self.api.send_message(
                chat_id,
                premium_card(
                    emojis,
                    "cart",
                    f"Step 2/2 — Send Quantity (#{svc['service_id']})",
                    [
                        f"Target: <code>{esc_html(text)}</code>",
                        f"Rate: <b>{self.db.fmt_coins(rate_coins)} / 1,000</b>" + (f" (-{disc['discount_pct']:g}% VIP)" if disc["discount_pct"] > 0 else ""),
                        f"Allowed Range: <b>{svc['min_qty']:,}</b> to <b>{svc['max_qty']:,}</b>",
                    ],
                ),
                reply_markup=markup([[btn("Cancel", callback_data="menu:home", style="danger")]]),
            )
            return

        if step == "order_qty":
            svc = self.db.get_service(int(st["service_id"]))
            if not svc:
                self.states.pop(user_id, None)
                return
            if not text.isdigit():
                await self.api.send_message(chat_id, quote("Enter a numeric quantity (e.g. <code>1000</code>)."))
                return
            qty = int(text)
            if qty < int(svc["min_qty"]) or qty > int(svc["max_qty"]):
                await self.api.send_message(chat_id, quote(f"Quantity must be between <b>{svc['min_qty']:,}</b> and <b>{svc['max_qty']:,}</b>."))
                return
            margin = self.db.get_effective_margin(svc.get("app_key"))
            disc = self.db.get_user_discount_info(user)
            cpr = self.db.get_coins_per_inr()
            _, _, charged_coins, _ = calculate_order_pricing_coins(
                float(svc["provider_rate"]), margin, qty, self.db.get_currency_multiplier(), disc["discount_pct"], cpr
            )
            bal = self.db.get_user(user_id)["balance"]
            if bal < charged_coins:
                short_coins = round(charged_coins - bal, 2)
                need_inr = max(config.MIN_DEPOSIT_INR, float(math.ceil(self.db.coins_to_inr(short_coins))))
                self.states.pop(user_id, None)
                await self.api.send_message(
                    chat_id,
                    premium_card(
                        emojis,
                        "cross",
                        f"Insufficient {self.db.get_coin_name()} Balance",
                        [
                            f"Order Total: <b>{self.db.fmt_coins(charged_coins)}</b>",
                            f"Your Balance: <b>{self.db.fmt_coins(bal)}</b>",
                            f"Need <b>{self.db.fmt_coins(short_coins)}</b> more (~₹{config.fmt_num(need_inr)} UPI).",
                        ],
                    ),
                    reply_markup=markup([
                        [btn(f"Pay ₹{config.fmt_num(need_inr)} -> +{self.db.fmt_coins(self.db.inr_to_coins(need_inr))}", callback_data=f"dep:amt:{config.fmt_num(need_inr)}", style="success", emojis=emojis, icon_key="wallet")],
                        [btn("All Deposit Packs", callback_data="menu:deposit", style="primary", emojis=emojis, icon_key="star"), btn("Main Menu", callback_data="menu:home", style="danger")],
                    ]),
                )
                return
            st["step"] = "order_confirm"
            st["quantity"] = qty
            confirm_lines = [
                f"Service: <b>#{svc['service_id']} — {esc_html(svc['name'])}</b>",
                f"Target: <code>{esc_html(st['link'])}</code>",
                f"Quantity: <b>{qty:,}</b>",
                f"Total Payable: <b>{self.db.fmt_coins(charged_coins)}</b>",
                f"Fulfillment Window: <b>{esc_html(self.db.get_waiting_period())}</b>",
            ]
            if disc["discount_pct"] > 0:
                confirm_lines.insert(3, f"VIP Discount Applied: <b>-{disc['discount_pct']:g}% OFF ({esc_html(disc['tier_label'])})</b>")
            await self.api.send_message(
                chat_id,
                premium_card(emojis, "fire", "Confirm Your Order", confirm_lines),
                reply_markup=markup([
                    [btn(f"Confirm & Pay {self.db.fmt_coins(charged_coins)}", callback_data="order:confirm", style="success", emojis=emojis, icon_key="check")],
                    [btn("Cancel", callback_data="menu:home", style="danger", emojis=emojis, icon_key="cross")],
                ]),
            )
            return

        if step == "user_redeem" and text:
            self.states.pop(user_id, None)
            await self._process_promo_claim(chat_id, user_id, text)
            return

        if step == "user_search" and text:
            self.states.pop(user_id, None)
            results = self.db.search_services(text, 8)
            if not results:
                await self.api.send_message(chat_id, quote("No matching services found."), reply_markup=markup([[btn("Browse Apps", callback_data="menu:apps", style="primary"), btn("Main Menu", callback_data="menu:home", style="danger")]]))
                return
            cn = self.db.get_coin_name()
            rows = []
            for s in results:
                rate_coins, _, _, _ = self._user_service_rate(user, s)
                rows.append([
                    btn(
                        f"#{s['service_id']} • {self.db.fmt_coins(rate_coins)}/1K — {s['name'][:22]}",
                        callback_data=f"svc:{s['service_id']}:{s['app_key']}:{s['sub_key']}",
                        style="primary",
                        emojis=emojis,
                        icon_key="bolt",
                    )
                ])
            rows.append([btn("Main Menu", callback_data="menu:home", style="danger")])
            await self.api.send_message(chat_id, premium_card(emojis, "fire", f"Search Results: {text}", [f"Found <b>{len(results)}</b> matching packages."]), reply_markup=markup(rows))
            return

        if step == "bulk_links" and text:
            svc = self.db.get_service(int(st["service_id"]))
            if not svc:
                self.states.pop(user_id, None)
                return
            links = [ln.strip() for ln in text.splitlines() if ln.strip()]
            if len(links) < 2 or len(links) > 20:
                await self.api.send_message(chat_id, quote("Please send between <b>2 and 20 links</b>, one per line."))
                return
            st["step"] = "bulk_qty"
            st["links"] = links
            rate_coins, _, _, disc = self._user_service_rate(user, svc)
            await self.api.send_message(
                chat_id,
                premium_card(
                    emojis,
                    "bolt",
                    f"Bulk Multi-Link — Step 2/2 ({len(links)} Links)",
                    [
                        f"Service: <b>#{svc['service_id']} — {esc_html(svc['name'])}</b>",
                        f"Links Detected: <b>{len(links)}</b>",
                        f"Rate: <b>{self.db.fmt_coins(rate_coins)} / 1,000</b>" + (f" (-{disc['discount_pct']:g}%)" if disc["discount_pct"] > 0 else ""),
                        f"Allowed Qty per Link: <b>{svc['min_qty']:,}</b> to <b>{svc['max_qty']:,}</b>",
                        "Send the quantity you want for <b>EACH link</b>:",
                    ],
                ),
                reply_markup=markup([[btn("Cancel", callback_data="menu:home", style="danger")]]),
            )
            return

        if step == "bulk_qty":
            svc = self.db.get_service(int(st["service_id"]))
            if not svc:
                self.states.pop(user_id, None)
                return
            if not text.isdigit():
                await self.api.send_message(chat_id, quote("Enter a numeric quantity per link (e.g. <code>500</code>)."))
                return
            qty = int(text)
            if qty < int(svc["min_qty"]) or qty > int(svc["max_qty"]):
                await self.api.send_message(chat_id, quote(f"Quantity per link must be between <b>{svc['min_qty']:,}</b> and <b>{svc['max_qty']:,}</b>."))
                return
            links = list(st.get("links") or [])
            margin = self.db.get_effective_margin(svc.get("app_key"))
            disc = self.db.get_user_discount_info(user)
            cpr = self.db.get_coins_per_inr()
            _, _, per_link_coins, _ = calculate_order_pricing_coins(
                float(svc["provider_rate"]), margin, qty, self.db.get_currency_multiplier(), disc["discount_pct"], cpr
            )
            total_coins = round(per_link_coins * len(links), 2)
            bal = float(self.db.get_user(user_id)["balance"])
            if bal + 1e-6 < total_coins:
                short = round(total_coins - bal, 2)
                need_inr = max(config.MIN_DEPOSIT_INR, float(math.ceil(self.db.coins_to_inr(short))))
                self.states.pop(user_id, None)
                await self.api.send_message(
                    chat_id,
                    premium_card(
                        emojis,
                        "cross",
                        f"Insufficient {self.db.get_coin_name()} Balance",
                        [
                            f"Bulk Total ({len(links)} × {qty:,}): <b>{self.db.fmt_coins(total_coins)}</b>",
                            f"Your Balance: <b>{self.db.fmt_coins(bal)}</b>",
                            f"Need <b>{self.db.fmt_coins(short)}</b> more (~₹{config.fmt_num(need_inr)} UPI).",
                        ],
                    ),
                    reply_markup=markup([[btn(f"Add {self.db.get_coin_name()} (UPI)", callback_data="menu:deposit", style="success"), btn("Main Menu", callback_data="menu:home", style="danger")]]),
                )
                return
            st["step"] = "bulk_confirm"
            st["quantity"] = qty
            await self.api.send_message(
                chat_id,
                premium_card(
                    emojis,
                    "fire",
                    f"Confirm Bulk Order ({len(links)} Links)",
                    [
                        f"Service: <b>#{svc['service_id']} — {esc_html(svc['name'])}</b>",
                        f"Total Links: <b>{len(links)}</b> | Qty per Link: <b>{qty:,}</b>",
                        f"Total Quantity: <b>{qty * len(links):,}</b>",
                        f"Cost per Link: <b>{self.db.fmt_coins(per_link_coins)}</b>",
                        f"Total Payable: <b>{self.db.fmt_coins(total_coins)}</b>",
                    ],
                ),
                reply_markup=markup([
                    [btn(f"Confirm & Pay {self.db.fmt_coins(total_coins)}", callback_data="bulk:confirm", style="success", emojis=emojis, icon_key="check")],
                    [btn("Cancel", callback_data="menu:home", style="danger")],
                ]),
            )
            return

        if step == "dstore_link" and text:
            item = self.db.get_diamond_service(int(st["ds_id"]))
            if not item:
                self.states.pop(user_id, None)
                return
            st["step"] = "dstore_confirm"
            st["link"] = text
            await self.api.send_message(
                chat_id,
                premium_card(
                    emojis,
                    "crown",
                    "Confirm 💎 Diamond Store Order",
                    [
                        f"Package: <b>{esc_html(item['title'])}</b>",
                        f"Quantity: <b>{item['quantity']:,}</b>",
                        f"Target: <code>{esc_html(text)}</code>",
                        f"Cost: <b>{self.db.fmt_diamonds(item['diamond_price'])}</b> (FREE Referral Diamonds)",
                    ],
                ),
                reply_markup=markup([
                    [btn(f"Confirm & Redeem {self.db.fmt_diamonds(item['diamond_price'])}", callback_data="dstore:confirm", style="success", emojis=emojis, icon_key="check")],
                    [btn("Cancel", callback_data="menu:dstore", style="danger")],
                ]),
            )
            return

        if step == "user_buygift_amt":
            try:
                per_u = round(float(text), 2)
                if per_u < 1:
                    raise ValueError()
            except ValueError:
                await self.api.send_message(chat_id, quote("Enter a valid positive Coins amount (e.g. <code>500</code>)."))
                return
            st["step"] = "user_buygift_uses"
            st["per_user"] = per_u
            await self.api.send_message(
                chat_id,
                premium_card(
                    emojis,
                    "gift",
                    "Buy Gift / Promo Code (Step 2/2)",
                    [
                        f"Reward per User: <b>{self.db.fmt_coins(per_u)}</b>",
                        "Send <b>Max Users</b> who can claim this code (1 to 500, e.g. <code>5</code>):",
                    ],
                ),
                reply_markup=markup([[btn("Cancel", callback_data="menu:tools", style="danger")]]),
            )
            return

        if step == "user_buygift_uses":
            if not text.isdigit() or not (1 <= int(text) <= 500):
                await self.api.send_message(chat_id, quote("Enter a valid user count between <b>1</b> and <b>500</b>."))
                return
            max_u = int(text)
            per_u = float(st["per_user"])
            total_coins = round(per_u * max_u, 2)
            inr_cost = round(self.db.coins_to_inr(total_coins), 2)
            bal = float(self.db.get_user(user_id)["balance"])
            st["step"] = "user_buygift_confirm"
            st["max_users"] = max_u
            st["inr_cost"] = inr_cost
            rows_bg: list[list[dict[str, Any]]] = []
            if bal + 1e-6 >= total_coins:
                rows_bg.append([btn(f"Pay from Wallet ({self.db.fmt_coins(total_coins)})", callback_data="buygift:wallet", style="success", emojis=emojis, icon_key="wallet")])
            if inr_cost >= config.MIN_DEPOSIT_INR:
                rows_bg.append([btn(f"Pay via Zero-Fee UPI (₹{config.fmt_num(inr_cost)})", callback_data="buygift:upi", style="primary", emojis=emojis, icon_key="bolt")])
            else:
                rows_bg.append([btn(f"Pay via UPI (Min ₹{config.MIN_DEPOSIT_INR:g})", callback_data="buygift:upi", style="primary", emojis=emojis, icon_key="bolt")])
            rows_bg.append([btn("Cancel", callback_data="menu:tools", style="danger")])
            await self.api.send_message(
                chat_id,
                premium_card(
                    emojis,
                    "gift",
                    "Confirm Gift / Promo Code Purchase",
                    [
                        f"Reward per User: <b>{self.db.fmt_coins(per_u)}</b>",
                        f"Max Claims: <b>{max_u} users</b>",
                        f"Total Value: <b>{self.db.fmt_coins(total_coins)}</b> (~₹{inr_cost:.2f})",
                        f"Your Wallet Balance: <b>{self.db.fmt_coins(bal)}</b>",
                        "Choose how you want to pay below:",
                    ],
                ),
                reply_markup=markup(rows_bg),
            )
            return

        if step == "transfer_target" and text:
            target = self.db.find_user_by_query(text)
            if not target:
                await self.api.send_message(chat_id, quote("User not found! Ask them to send <code>/start</code> to this bot first, then send their exact User ID or @username."))
                return
            if int(target["user_id"]) == user_id:
                await self.api.send_message(chat_id, quote("You cannot transfer Coins to yourself."))
                return
            t_cfg = self.db.get_transfer_config()
            st["step"] = "transfer_amount"
            st["target_id"] = int(target["user_id"])
            st["target_name"] = target["full_name"]
            await self.api.send_message(
                chat_id,
                premium_card(
                    emojis,
                    "wallet",
                    f"Transfer {self.db.get_coin_name()} (Step 2/2)",
                    [
                        f"Receiver: <b>{esc_html(target['full_name'])}</b> (<code>{target['user_id']}</code>)",
                        f"Your Balance: <b>{self.db.fmt_coins(user['balance'])}</b>",
                        f"Fee: <b>{t_cfg['fee_pct']:g}%</b> | Minimum: <b>{self.db.fmt_coins(t_cfg['min_coins'])}</b>",
                        f"Send the exact <b>{esc_html(self.db.get_coin_name())}</b> amount to transfer:",
                    ],
                ),
                reply_markup=markup([[btn("Cancel", callback_data="menu:tools", style="danger")]]),
            )
            return

        if step == "transfer_amount":
            t_cfg = self.db.get_transfer_config()
            try:
                amt = round(float(text), 2)
                if amt < t_cfg["min_coins"]:
                    raise ValueError()
            except ValueError:
                await self.api.send_message(chat_id, quote(f"Enter a valid amount >= <b>{self.db.fmt_coins(t_cfg['min_coins'])}</b>."))
                return
            fee = round(amt * (t_cfg["fee_pct"] / 100.0), 2)
            total = round(amt + fee, 2)
            bal = float(self.db.get_user(user_id)["balance"])
            if bal + 1e-6 < total:
                await self.api.send_message(chat_id, quote(f"Insufficient balance! Need <b>{self.db.fmt_coins(total)}</b> (includes {t_cfg['fee_pct']:g}% fee). Your balance: <b>{self.db.fmt_coins(bal)}</b>."))
                return
            st["step"] = "transfer_confirm"
            st["amount"] = amt
            await self.api.send_message(
                chat_id,
                premium_card(
                    emojis,
                    "wallet",
                    "Confirm Coin Transfer",
                    [
                        f"Receiver: <b>{esc_html(st['target_name'])}</b> (<code>{st['target_id']}</code>)",
                        f"Transfer Amount: <b>{self.db.fmt_coins(amt)}</b>",
                        f"Transfer Fee ({t_cfg['fee_pct']:g}%): <b>{self.db.fmt_coins(fee)}</b>",
                        f"Total Deducted: <b>{self.db.fmt_coins(total)}</b>",
                    ],
                ),
                reply_markup=markup([
                    [btn(f"Confirm & Send {self.db.fmt_coins(amt)}", callback_data="transfer:confirm", style="success", emojis=emojis, icon_key="check")],
                    [btn("Cancel", callback_data="menu:tools", style="danger")],
                ]),
            )
            return

        if step == "user_support":
            self.states.pop(user_id, None)
            owner_id = self.db.get_super_owner_id()
            ticket_body = text or (message.get("caption") or "[Photo Attachment]")
            card = premium_card(
                emojis,
                "support",
                "New Support Ticket",
                [
                    f"From: <b>{esc_html(user['full_name'])}</b> (@{esc_html(user['username'] or 'none')})",
                    f"User ID: <code>{user_id}</code>",
                    f"Message: {esc_html(ticket_body)}",
                ],
            )
            rkb = markup([[btn(f"Reply to {user_id}", callback_data=f"adm:reply_ticket:{user_id}", style="success", emojis=emojis, icon_key="support")]])
            try:
                if message.get("photo"):
                    await self.api.send_photo(owner_id, message["photo"][-1]["file_id"], card, reply_markup=rkb)
                else:
                    await self.api.send_message(owner_id, card, reply_markup=rkb)
            except Exception:
                pass
            await self.send_log("#SUPPORT_TICKET", "support", user, [("Message", ticket_body[:160])])
            await self.api.send_message(chat_id, premium_card(emojis, "check", "Ticket Submitted", ["Your support request has been sent to the Admin. You will receive a reply here shortly."]), reply_markup=markup([[btn("Main Menu", callback_data="menu:home", style="primary")]]))
            return

    async def _process_promo_claim(self, chat_id: int, user_id: int, code: str) -> None:
        emojis = self.db.get_emojis()
        ok, msg_or_code, amt = self.db.claim_promo(code, user_id)
        if not ok:
            await self.api.send_message(chat_id, premium_card(emojis, "cross", "Promo Failed", [esc_html(msg_or_code)]), reply_markup=markup([[btn("Main Menu", callback_data="menu:home", style="primary")]]))
            return
        bal = self.db.get_user(user_id)["balance"]
        await self.send_log("#PROMO_CLAIMED", "gift", self.db.get_user(user_id), [("Code", msg_or_code), ("Credited", f"+{self.db.fmt_coins(amt)}"), ("New Balance", self.db.fmt_coins(bal))])
        await self.api.send_message(chat_id, premium_card(emojis, "gift", "Gift Code Redeemed!", [f"Code: <code>{msg_or_code}</code>", f"Credited: <b>+{self.db.fmt_coins(amt)}</b>", f"New Wallet Balance: <b>{self.db.fmt_coins(bal)}</b>"]), reply_markup=markup([[btn("Order Services", callback_data="menu:apps", style="success", emojis=emojis, icon_key="cart"), btn("Main Menu", callback_data="menu:home", style="primary")]]))

    async def _show_dep_numpad(self, chat_id: int, msg_id: int | None, val: str) -> None:
        emojis = self.db.get_emojis()
        inr_val = float(val) if val else 0.0
        brk = self.db.calculate_deposit_coins_breakdown(inr_val) if inr_val > 0 else {"total_coins": 0.0, "total_bonus_coins": 0.0, "tier_pct": 0.0, "flash_pct": 0.0}
        b_pct = round(brk["tier_pct"] + brk["flash_pct"], 2)
        b_note = f" (Includes +{self.db.fmt_coins(brk['total_bonus_coins'])} / +{b_pct:g}% Bonus!)" if brk["total_bonus_coins"] > 0 else ""
        text = premium_card(
            emojis,
            "wallet",
            "Enter Custom Deposit Amount (₹)",
            [
                f"Pay Amount: <b>₹{val or '0'}</b>",
                f"You Receive: <b>+{self.db.fmt_coins(brk['total_coins'])}</b>{b_note}",
                f"Live Rate: <b>₹100 = {self.db.fmt_coins(self.db.inr_to_coins(100))}</b> | Min: <b>₹{config.MIN_DEPOSIT_INR:g}</b>",
            ],
        )
        await self._send_or_edit(chat_id, msg_id, text, build_numpad("dep_pad", emojis, back_cb="menu:deposit", back_label="Pack List"))

    async def _dispatch_order_to_log_channel(self, order: dict[str, Any]) -> None:
        """Send every new order + inline action buttons directly to the Log Channel (NO Admin/Owner DM spam!)."""
        card, kb = self._build_log_order_card(order)
        log_ch = self.db.get_int("log_channel_id", 0)
        if log_ch:
            try:
                res = await self.api.send_message(log_ch, card, reply_markup=kb)
                if res and res.get("message_id"):
                    self.db.set_order_log_msg_id(order["order_code"], int(res["message_id"]))
                return
            except Exception as exc:
                logger.warning("Log channel order dispatch failed: %s", exc)
        # Fallback to Super Owner DM ONLY when Log Channel is not configured yet
        owner_id = self.db.get_super_owner_id()
        if owner_id:
            try:
                await self.api.send_message(
                    owner_id,
                    card + "\n\n<i>Tip: Set a Log Channel in /admin -> Logs & Backup so orders go there instead of DM.</i>",
                    reply_markup=kb,
                )
            except Exception:
                pass

    async def _show_user_orders(self, chat_id: int, user_id: int, msg_id: int | None = None) -> None:
        emojis = self.db.get_emojis()
        orders = self.db.list_user_orders(user_id, 6)
        lines: list[str] = []
        rows: list[list[dict[str, Any]]] = []
        for o in orders:
            rf_tag = ""
            if o.get("refill_requested_at") == "DONE":
                rf_tag = " | Refill Sent"
            elif o.get("refill_requested_at"):
                rf_tag = " | Refill Queued"
            is_d = str(o.get("payment_currency") or "coins") == "diamonds"
            paid_txt = self.db.fmt_diamonds(o.get("charged_diamonds", 0.0)) if is_d else self.db.fmt_coins(float(o.get("charged_coins") or self.db.inr_to_coins(o["charged_amount"])))
            lines.append(
                f"• <b>#{o['order_code']}</b> [{o['status'].upper()}{rf_tag}] — {paid_txt}\n  {esc_html(o['service_name'][:44])} ({o['quantity']:,})"
            )
            btn_row: list[dict[str, Any]] = []
            if not is_d:
                btn_row.append(btn(f"Re-Order #{o['order_code']}", callback_data=f"reorder:{o['order_code']}", style="success", emojis=emojis, icon_key="fire"))
            if o["status"] == "completed" and int(o.get("refill_eligible", 0)) == 1 and not (o.get("refill_requested_at") and o.get("refill_requested_at") != "DONE"):
                btn_row.append(btn(f"Refill #{o['order_code']}", callback_data=f"refill:{o['order_code']}", style="primary", emojis=emojis, icon_key="bolt"))
            if btn_row:
                rows.append(btn_row)
        if not lines:
            lines = ["You have not placed any orders yet."]
        rows.append([
            btn("Order Services", callback_data="menu:apps", style="primary", emojis=emojis, icon_key="cart"),
            btn("Main Menu", callback_data="menu:home", style="danger", emojis=emojis, icon_key="crown"),
        ])
        await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "clock", "My Recent Orders", lines, footer="Tap Re-Order to repeat any order in 1 tap, or Refill on eligible completed orders."), markup(rows))

    async def _alert_admins_refill(self, order: dict[str, Any], user: dict[str, Any]) -> None:
        emojis = self.db.get_emojis()
        card = premium_card(
            emojis,
            "bolt",
            f"REFILL REQUEST — #{order['order_code']}",
            [
                f"Customer: <b>{esc_html(user['full_name'])}</b> (<code>{user['user_id']}</code>)",
                f"Service ID: <code>#{order['service_id']}</code> — {esc_html(order['service_name'])}",
                f"Target Link: <code>{esc_html(order['link'])}</code>",
                f"Original Quantity: <b>{order['quantity']:,}</b>",
            ],
            footer="Trigger refill on smmvault.in, then tap the button below to notify the customer:",
        )
        kb = markup([[btn(f"Mark Refill Sent (#{order['order_code']})", callback_data=f"adm:refill_done:{order['order_code']}", style="success", emojis=emojis, icon_key="check")]])
        log_ch = self.db.get_int("log_channel_id", 0)
        if log_ch:
            try:
                await self.api.send_message(log_ch, card, reply_markup=kb)
                return
            except Exception:
                pass
        owner_id = self.db.get_super_owner_id()
        if owner_id:
            try:
                await self.api.send_message(owner_id, card, reply_markup=kb)
            except Exception:
                pass

    async def send_daily_profit_report(self, force: bool = False) -> bool:
        log_ch = self.db.get_int("log_channel_id", 0)
        if not log_ch:
            return False
        today = config.today_ist()
        if not force and self.db.get_setting("last_daily_report_date", "") == today:
            return False
        emojis = self.db.get_emojis()
        d = self.db.get_daily_report_stats(today)
        card = premium_card(
            emojis,
            "chart",
            f"DAILY PROFIT REPORT ({d['date']} IST)",
            [
                f"New Users Joined Today: <b>{d['new_users']}</b>",
                f"Today UPI Deposits: <b>₹{d['deposits_inr']:.2f}</b> ({d['deposits_count']} txns)",
                f"Orders Placed Today: <b>{d['orders_total']}</b> (Completed: <b>{d['orders_completed']}</b>)",
                f"Today Order Revenue: <b>₹{d['revenue']:.2f}</b>",
                f"Today Provider Cost: <b>₹{d['provider_cost']:.2f}</b>",
                f"Today Net Profit: <b>₹{d['profit']:.2f}</b>",
                f"Pending Manual Queue: <b>{d['pending_queue']}</b>",
            ],
            footer=f"{config.BOT_NAME} Automated 11:59 PM IST Business Digest",
        )
        try:
            await self.api.send_message(log_ch, card)
            self.db.set_setting("last_daily_report_date", today)
            return True
        except Exception as exc:
            logger.warning("Daily profit report send failed: %s", exc)
            return False

    async def daily_report_loop(self) -> None:
        while True:
            await asyncio.sleep(45)
            try:
                now = config.now_ist()
                if now.hour == 23 and now.minute == 59:
                    await self.send_daily_profit_report(force=False)
            except Exception as exc:
                logger.warning("Daily report loop error: %s", exc)

    # ==================== AUTO-BACKUP BACKGROUND WORKER ====================
    async def auto_backup_loop(self) -> None:
        while True:
            mins = self.db.get_int("auto_backup_mins", 0)
            if mins <= 0:
                await asyncio.sleep(60)
                continue
            await asyncio.sleep(max(60, mins * 60))
            if self.db.get_int("auto_backup_mins", 0) <= 0:
                continue
            target_ch = self.db.get_int("backup_channel_id", 0) or self.db.get_int("log_channel_id", 0)
            if not target_ch:
                continue
            try:
                raw, counts = export_full_memory_json(self.db)
                fname = f"AUTO_BACKUP_{config.now_ist().strftime('%Y%m%d_%H%M')}.json"
                cap = quote(f"Auto Memory Backup — Users: <b>{counts.get('users', 0)}</b> | Orders: <b>{counts.get('orders', 0)}</b> | {config.full_date_ist()}")
                await self.api.send_document_bytes(target_ch, raw, fname, caption=cap, mime_type="application/json")
            except Exception as exc:
                logger.warning("Auto-backup failed: %s", exc)

    async def _notify_post_update_if_pending(self) -> None:
        pending_chat = self.db.get_int("pending_update_chat_id", 0)
        pending_msg = self.db.get_int("pending_update_msg_id", 0)
        if not pending_chat:
            return
        self.db.set_setting("pending_update_chat_id", "0")
        self.db.set_setting("pending_update_msg_id", "0")
        repo = self._find_git_repo()
        sha = "live"
        subject = "Updated successfully"
        if repo:
            _, sha_out, _ = await self._run_shell(["git", "rev-parse", "--short", "HEAD"], repo)
            _, subj_out, _ = await self._run_shell(["git", "log", "-1", "--pretty=format:%s"], repo)
            if sha_out:
                sha = sha_out
            if subj_out:
                subject = subj_out
        emojis = self.db.get_emojis()
        card = premium_card(
            emojis,
            "check",
            "Bot Updated & Back Online!",
            [
                f"Active Commit: <code>{esc_html(sha)}</code>",
                f"Latest Change: <b>{esc_html(subject[:140])}</b>",
                f"Live Rate: <b>₹100 = {self.db.fmt_coins(self.db.inr_to_coins(100))}</b>",
                f"Time: <code>{config.log_date_ist()} IST</code>",
            ],
        )
        try:
            await self._send_or_edit(
                pending_chat,
                pending_msg or None,
                card,
                markup([[btn("Admin Control Room", callback_data="adm:home", style="primary", emojis=emojis, icon_key="admin"), btn("Main Menu", callback_data="menu:home", style="success")]]),
            )
        except Exception:
            try:
                await self.api.send_message(pending_chat, card)
            except Exception:
                pass

    async def _safe_call(self, coro: Any) -> None:
        try:
            await coro
        except Exception:
            logger.exception("Update handler error")

    async def run(self) -> None:
        me = await self.api.get_me()
        logger.info("Started @%s (%s) — Enterprise SMMVault Coins Edition + FamGateway UPI", me.get("username", "bot"), config.BOT_NAME)

        if self.db.count_services() == 0:
            try:
                items = await fetch_smmvault_services()
                synced = self.db.replace_services(items)
                logger.info("Initial SMMVault read-only sync loaded %d services.", synced)
            except Exception as exc:
                logger.warning("Initial sync skipped: %s", exc)

        await self._notify_post_update_if_pending()

        asyncio.create_task(self.auto_backup_loop())
        asyncio.create_task(self.daily_report_loop())
        offset = self._last_offset
        try:
            while True:
                try:
                    updates = await self.api.get_updates(offset=offset, timeout=25)
                except Exception as exc:
                    logger.warning("Polling retry: %s", exc)
                    await asyncio.sleep(3)
                    continue
                if updates:
                    for upd in updates:
                        offset = max(offset, int(upd["update_id"]) + 1)
                        self._last_offset = offset
                        if "callback_query" in upd:
                            asyncio.create_task(self._safe_call(self.handle_callback(upd["callback_query"])))
                        elif "message" in upd:
                            asyncio.create_task(self._safe_call(self.handle_message(upd["message"])))
                        elif "chat_join_request" in upd:
                            asyncio.create_task(self._safe_call(self.handle_chat_join_request(upd["chat_join_request"])))
                        elif "chat_member" in upd:
                            asyncio.create_task(self._safe_call(self.handle_chat_member_update(upd["chat_member"])))
                    self.db.set_setting("last_update_id", str(self._last_offset))
        finally:
            await self.api.close()


if __name__ == "__main__":
    asyncio.run(SmmVaultEnterpriseBot().run())
