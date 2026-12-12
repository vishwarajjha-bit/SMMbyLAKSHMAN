"""Main Enterprise Telegram SMM Reseller Bot runner for SMMVault Prime.

Features:
- App-First 3-Level Service Browser (Telegram / Instagram / YouTube / Facebook / TikTok / WhatsApp / X / Snapchat -> Sub-Services -> Packages)
- Strictly Read-Only SMMVault catalog sync (action=services ONLY — ZERO automated order execution)
- FamGateway Zero-Fee Automated UPI with Local PNG QR, Live Animated Payment Detection Progress Bar & Official PNG + A4 PDF Verified Receipts
- Full Action Log Channel, Dedicated Auto-Backup Channel, Full Memory Export/Revive (.json)
- Split-Power Admin Control Room, Force-Subscribe Gate, Promo Codes, Referral + VIP Progress & Support Tickets
- Telegram Bot API 9.4 Colored Buttons + 3D Animated Custom Emojis + Premium HTML Quoted Replies
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

import config
from admin_handlers import AdminHandlersMixin
from catalog_tree import get_app_meta, get_subservice_label, ordered_app_keys, ordered_sub_keys
from database import Database
from memory_backup import export_full_memory_json
from payment import FamPaymentClient
from receipt_gen import generate_receipt_files
from smm_sync import calculate_order_pricing, calculate_selling_rate, fetch_smmvault_services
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
    async def check_fsub(self, user_id: int) -> list[dict[str, Any]]:
        if self.db.is_admin(user_id):
            return []
        targets = self.db.list_fsub_targets()
        missing: list[dict[str, Any]] = []
        for t in targets:
            try:
                member = await self.api.get_chat_member(t["chat_identifier"], user_id)
                if member.get("status") not in ("member", "administrator", "creator", "restricted"):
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
                "To unlock wholesale SMM pricing & instant UPI wallet deposits, please join our official channels below.",
                "After joining, tap <b>Verify Membership</b>.",
            ],
        )
        await self._send_or_edit(chat_id, message_id, text, markup(rows))

    async def _post_verification_rewards(self, chat_id: int, user_id: int) -> None:
        emojis = self.db.get_emojis()
        verified_now, w_bonus = self.db.mark_user_verified_and_welcome(user_id)
        if verified_now and w_bonus > 0:
            try:
                await self.api.send_message(chat_id, premium_card(emojis, "gift", "Welcome Bonus Credited!", [f"You received <b>₹{w_bonus:.2f}</b> free starter wallet credit!"]))
            except Exception:
                pass
        ref_info = self.db.grant_referral_if_eligible(user_id)
        if ref_info:
            rid = ref_info["referrer_id"]
            vip_goal = self.db.get_int("vip_ref_target", 10)
            bar, pct = make_progress_bar(ref_info["referrals"], vip_goal)
            try:
                await self.api.send_message(
                    rid,
                    premium_card(
                        emojis,
                        "crown",
                        "Referral Reward Credited!",
                        [
                            f"Bonus Earned: <b>+₹{ref_info['bonus']:.2f}</b>",
                            f"Updated Wallet: <b>₹{ref_info['new_balance']:.2f}</b>",
                            f"VIP Progress: <code>{bar}</code> <b>{pct}%</b> ({ref_info['referrals']}/{vip_goal})",
                        ],
                    ),
                )
            except Exception:
                pass

    # ==================== MAIN MENU & PROFILE ====================
    async def show_main_menu(
        self,
        chat_id: int,
        user_id: int,
        message_id: int | None = None,
        with_splash: bool = False,
    ) -> None:
        emojis = self.db.get_emojis()
        user = self.db.get_user(user_id)
        svc_count = self.db.count_services()
        wait_txt = self.db.get_waiting_period()

        text = premium_card(
            emojis,
            "crown",
            f"{config.BOT_NAME} — Premium SMM Panel",
            [
                f"Welcome, <b>{esc_html(user['full_name'])}</b>!",
                f"{tg_emoji(emojis, 'wallet')} Wallet Balance: <b>₹{user['balance']:.2f}</b>",
                f"{tg_emoji(emojis, 'cart')} Live Services: <b>{svc_count}</b> across all social apps",
                f"{tg_emoji(emojis, 'clock')} Fulfillment Window: <b>{esc_html(wait_txt)}</b>",
                f"{tg_emoji(emojis, 'bolt')} Zero-Fee UPI + Instant PNG/PDF Invoice",
            ],
            footer="Tap Order Services to pick your Social App -> Service Type.",
        )

        rows: list[list[dict[str, Any]]] = [
            [
                btn("Order Services", callback_data="menu:apps", style="primary", emojis=emojis, icon_key="cart"),
                btn("Add Funds (UPI)", callback_data="menu:deposit", style="success", emojis=emojis, icon_key="wallet"),
            ],
            [
                btn("My Profile & VIP", callback_data="menu:profile", style="primary", emojis=emojis, icon_key="user"),
                btn("My Orders", callback_data="menu:orders", style="primary", emojis=emojis, icon_key="clock"),
            ],
            [
                btn("Redeem Code", callback_data="menu:redeem", style="success", emojis=emojis, icon_key="gift"),
                btn("Search Service", callback_data="menu:search", style="primary", emojis=emojis, icon_key="fire"),
            ],
            [
                btn("Top Referrers", callback_data="menu:leaders", style="primary", emojis=emojis, icon_key="crown"),
                btn("Contact Support", callback_data="menu:support", style="primary", emojis=emojis, icon_key="support"),
            ],
        ]
        if self.db.is_admin(user_id):
            rows.append([btn("Admin Control Room", callback_data="adm:home", style="danger", emojis=emojis, icon_key="admin")])
        kb = markup(rows)

        if with_splash and message_id is None:
            dp_id = await self.api.get_user_profile_photo_id(user_id)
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

    async def show_profile(self, chat_id: int, user_id: int, message_id: int | None = None) -> None:
        emojis = self.db.get_emojis()
        u = self.db.get_user(user_id)
        vip_goal = self.db.get_int("vip_ref_target", 10)
        bar, pct = make_progress_bar(int(u["referrals"]), vip_goal)
        bot_uname = await self.api.get_bot_username()
        ref_link = f"https://t.me/{bot_uname}?start=ref_{user_id}" if bot_uname else f"/start ref_{user_id}"
        ref_bonus = self.db.get_float("ref_bonus", 5.0)
        vip_status = "VIP MEMBER" if int(u["referrals"]) >= vip_goal else "Standard Member"

        text = premium_card(
            emojis,
            "user",
            "My Profile & VIP Card",
            [
                f"Name: <b>{esc_html(u['full_name'])}</b> (<code>{user_id}</code>)",
                f"Tier: <b>{vip_status}</b>",
                f"Wallet Balance: <b>₹{u['balance']:.2f}</b>",
                f"Total Deposited: <b>₹{u['total_paid_inr']:.2f}</b> | Spent: <b>₹{u['total_spent']:.2f}</b>",
                f"Total Orders: <b>{u['orders_count']}</b>",
                f"VIP Referral Bar: <code>{bar}</code> <b>{pct}%</b> ({u['referrals']}/{vip_goal})",
                f"Invite Link (Earn ₹{ref_bonus:g}/ref):\n<code>{ref_link}</code>",
            ],
        )
        kb = markup([
            [btn("Add Funds (UPI)", callback_data="menu:deposit", style="success", emojis=emojis, icon_key="wallet")],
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
            btn("Search Service", callback_data="menu:search", style="success", emojis=emojis, icon_key="fire"),
            btn("Main Menu", callback_data="menu:home", style="danger", emojis=emojis, icon_key="crown"),
        ])

        text = premium_card(
            emojis,
            "cart",
            "Choose Social App",
            [
                f"Select a platform below to explore its sub-services (Members, Views, Reactions, Followers, Likes & more).",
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
        self, chat_id: int, app_key: str, sub_key: str, page: int, message_id: int | None = None
    ) -> None:
        emojis = self.db.get_emojis()
        margin = self.db.get_margin_percent()
        mult = self.db.get_currency_multiplier()
        app_label, app_icon = get_app_meta(app_key)
        sub_label = get_subservice_label(app_key, sub_key)
        items = self.db.list_services_by_app_sub(app_key, sub_key)

        total_pages = max(1, (len(items) + ITEMS_PER_PAGE - 1) // ITEMS_PER_PAGE)
        page = max(0, min(page, total_pages - 1))
        chunk = items[page * ITEMS_PER_PAGE : (page + 1) * ITEMS_PER_PAGE]

        lines: list[str] = []
        rows: list[list[dict[str, Any]]] = []
        for svc in chunk:
            rate = calculate_selling_rate(float(svc["provider_rate"]), margin, mult)
            refill_txt = " | Refill" if svc["refill"] else ""
            lines.append(f"• <b>#{svc['service_id']}</b> — ₹{rate:.2f}/1K{refill_txt}\n  {esc_html(svc['name'][:58])}")
            rows.append([
                btn(
                    f"#{svc['service_id']} • ₹{rate:.2f}/1K — {svc['name'][:26]}",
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
        if not svc:
            await self.show_apps_menu(chat_id, message_id)
            return
        rate = calculate_selling_rate(float(svc["provider_rate"]), self.db.get_margin_percent(), self.db.get_currency_multiplier())
        bal = self.db.get_user(user_id)["balance"]
        wait_txt = self.db.get_waiting_period()
        text = premium_card(
            emojis,
            "fire",
            f"Service #{svc['service_id']}",
            [
                f"Package: <b>{esc_html(svc['name'])}</b>",
                f"Category: <code>{esc_html(svc['category'])}</code>",
                f"Rate: <b>₹{rate:.2f} / 1,000</b>",
                f"Min / Max: <b>{svc['min_qty']:,}</b> – <b>{svc['max_qty']:,}</b>",
                f"Refill Support: <b>{'Yes' if svc['refill'] else 'No'}</b>",
                f"Estimated Wait: <b>{esc_html(wait_txt)}</b>",
                f"Your Wallet: <b>₹{bal:.2f}</b>",
            ],
        )
        kb = markup([
            [btn("Place Order Now", callback_data=f"buy:{svc['service_id']}", style="success", emojis=emojis, icon_key="check")],
            [
                btn("Back to Packages", callback_data=f"sub:{app_key}:{sub_key}:0", style="primary", emojis=emojis, icon_key="cart"),
                btn("Main Menu", callback_data="menu:home", style="danger", emojis=emojis, icon_key="crown"),
            ],
        ])
        await self._send_or_edit(chat_id, message_id, text, kb)

    # ==================== ENTERPRISE FAMGATEWAY UPI + PROGRESS BAR + PNG/PDF RECEIPT ====================
    async def show_deposit_menu(self, chat_id: int, user_id: int, message_id: int | None = None) -> None:
        emojis = self.db.get_emojis()
        bal = self.db.get_user(user_id)["balance"]
        rows: list[list[dict[str, Any]]] = []
        packs = config.QUICK_DEPOSIT_AMOUNTS
        for i in range(0, len(packs), 2):
            row = [btn(f"Pay ₹{packs[i]}", callback_data=f"dep:amt:{packs[i]}", style="success", emojis=emojis, icon_key="wallet")]
            if i + 1 < len(packs):
                row.append(btn(f"Pay ₹{packs[i+1]}", callback_data=f"dep:amt:{packs[i+1]}", style="success", emojis=emojis, icon_key="wallet"))
            rows.append(row)
        rows.append([btn("Custom Amount (Numpad)", callback_data="dep:custom", style="primary", emojis=emojis, icon_key="bolt")])
        rows.append([btn("Main Menu", callback_data="menu:home", style="danger", emojis=emojis, icon_key="crown")])

        text = premium_card(
            emojis,
            "wallet",
            "Instant Zero-Fee UPI Deposit",
            [
                f"Current Balance: <b>₹{bal:.2f}</b>",
                f"Minimum Deposit: <b>₹{config.MIN_DEPOSIT_INR:g}</b>",
                "• Automatic QR + Live Payment Progress Bar",
                "• Instant Wallet Credit + Official PNG & PDF Invoice",
            ],
        )
        await self._send_or_edit(chat_id, message_id, text, markup(rows))

    async def start_upi_payment(self, chat_id: int, user_id: int, amount: float, message_id: int | None = None) -> None:
        emojis = self.db.get_emojis()
        if amount < config.MIN_DEPOSIT_INR:
            await self._send_or_edit(chat_id, message_id, quote(f"Minimum deposit is <b>₹{config.MIN_DEPOSIT_INR:g}</b>."), markup([[btn("Back", callback_data="menu:deposit", style="primary")]]))
            return

        user = self.db.get_user(user_id)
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
            "wallet",
            f"Scan & Pay ₹{config.fmt_num(amount)}/- (0% Fee)",
            [
                f"Order ID: <code>{order_id}</code>",
                "Scan this QR in GPay, PhonePe, Paytm or BHIM, OR tap the green button below.",
                "Do not close — wallet credits automatically the second bank settles!",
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
                f"Order: <code>{order_id}</code> | Time Left: <b>10m 00s</b>",
            ],
        )
        prog_msg = await self.api.send_message(chat_id, prog_txt)
        status_msg_id = int(prog_msg.get("message_id", 0))

        self.db.create_deposit(order_id, user_id, amount, chat_id=chat_id, qr_msg_id=qr_msg_id, status_msg_id=status_msg_id)
        await self.send_log("#PAYMENT_QR_CREATED", "wallet", user, [("Order ID", order_id), ("Amount", f"₹{amount:.2f}")])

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

        png_bytes, pdf_bytes = await asyncio.to_thread(
            generate_receipt_files,
            order_id=order_id,
            user_id=credited["user_id"],
            user_name=credited["user_name"],
            amount_inr=credited["amount"],
            utr=utr or "VERIFIED_INSTANT",
            new_balance=credited["new_balance"],
            owner_username=self.db.get_owner_username(),
            super_owner_id=self.db.get_super_owner_id(),
            logo_enabled=self.db.get_int("brand_logo_enabled", 1) == 1,
            bot_title=config.BOT_NAME,
        )

        caption = premium_card(
            emojis,
            "check",
            "Payment Verified & Wallet Credited!",
            [
                f"Amount Added: <b>₹{credited['amount']:.2f}</b>",
                f"Updated Wallet: <b>₹{credited['new_balance']:.2f}</b>",
                f"Bank UTR: <code>{esc_html(utr or 'VERIFIED')}</code>",
                f"Order ID: <code>{order_id}</code>",
            ],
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
                ("UTR", utr or "VERIFIED"),
                ("Sender", sender_name or "UPI User"),
                ("New Balance", f"₹{credited['new_balance']:.2f}"),
            ],
            photo_bytes=png_bytes,
            photo_name=f"LogReceipt_{order_id}.png",
        )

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

        if data.startswith("app:"):
            await self.api.answer_callback(cb_id)
            await self.show_subservices_menu(chat_id, data.split(":", 1)[1], msg_id)
            return

        if data.startswith("sub:"):
            _, app_key, sub_key, page_s = data.split(":")
            await self.api.answer_callback(cb_id)
            await self.show_packages_page(chat_id, app_key, sub_key, int(page_s), msg_id)
            return

        if data.startswith("svc:"):
            parts = data.split(":")
            await self.api.answer_callback(cb_id)
            await self.show_service_detail(chat_id, user_id, int(parts[1]), parts[2], parts[3], msg_id)
            return

        if data.startswith("buy:"):
            sid = int(data.split(":")[1])
            svc = self.db.get_service(sid)
            if not svc:
                await self.api.answer_callback(cb_id, "Service unavailable.")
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
            p_cost, charged, _ = calculate_order_pricing(float(svc["provider_rate"]), self.db.get_margin_percent(), qty, self.db.get_currency_multiplier())
            order = self.db.create_manual_order(user_id, svc, link, qty, p_cost, charged, self.db.get_waiting_period())
            if not order:
                await self.api.answer_callback(cb_id, "Insufficient wallet balance!", show_alert=True)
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
                    f"Amount Deducted: <b>₹{order['charged_amount']:.2f}</b>",
                    f"Remaining Wallet: <b>₹{rem_bal:.2f}</b>",
                    f"Estimated Fulfillment: <b>{esc_html(order['waiting_period'])}</b>",
                ],
                footer="Our fulfillment team has received your order. You will get an instant alert upon completion.",
            )
            await self._send_or_edit(chat_id, msg_id, confirm_txt, markup([[btn("My Orders", callback_data="menu:orders", style="primary", emojis=emojis, icon_key="clock"), btn("Main Menu", callback_data="menu:home", style="success", emojis=emojis, icon_key="crown")]]))
            await self._alert_admins_new_order(order, user)
            await self.send_log(
                "#NEW_MANUAL_ORDER",
                "cart",
                user,
                [
                    ("Order Code", order["order_code"]),
                    ("Service ID", f"#{order['service_id']} — {order['service_name'][:48]}"),
                    ("Target Link", order["link"]),
                    ("Quantity", f"{order['quantity']:,}"),
                    ("User Paid", f"₹{order['charged_amount']:.2f}"),
                    ("Provider Cost", f"₹{order['provider_cost']:.2f}"),
                    ("Net Profit", f"₹{order['profit']:.2f}"),
                ],
            )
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
            orders = self.db.list_user_orders(user_id, 8)
            lines = [
                f"• <b>#{o['order_code']}</b> [{o['status'].upper()}] — ₹{o['charged_amount']:.2f}\n  {esc_html(o['service_name'][:48])} ({o['quantity']:,})"
                for o in orders
            ] or ["You have not placed any orders yet."]
            await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "clock", "My Recent Orders", lines), markup([[btn("Order Services", callback_data="menu:apps", style="primary", emojis=emojis, icon_key="cart"), btn("Main Menu", callback_data="menu:home", style="danger")]]))
            return

        if data == "menu:redeem":
            self.states[user_id] = {"step": "user_redeem"}
            await self.api.answer_callback(cb_id)
            await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "gift", "Redeem Promo / Gift Code", ["Send your gift code below to claim instant wallet credit."]), markup([[btn("Cancel", callback_data="menu:home", style="danger")]]))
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
            await self.api.answer_callback(cb_id)
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(emojis, "support", "Contact Support Desk", [f"Direct Owner: @{esc_html(self.db.get_owner_username())}", "Send your issue or screenshot below and our admin will reply right inside this bot."]),
                markup([[btn("Cancel", callback_data="menu:home", style="danger")]]),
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

        # /getemoji helper for extracting 3D Custom Emoji IDs
        if text.startswith("/getemoji"):
            found: list[str] = []
            for src in (message, message.get("reply_to_message") or {}):
                for ent in src.get("entities", []):
                    if ent.get("type") == "custom_emoji" and ent.get("custom_emoji_id"):
                        found.append(str(ent["custom_emoji_id"]))
            if found:
                lines = [f"• <code>{eid}</code>" for eid in found]
                await self.api.send_message(chat_id, premium_card(emojis, "star", "Extracted 3D Custom Emoji IDs", lines))
            else:
                await self.api.send_message(chat_id, quote("Reply to a Premium Emoji message with <code>/getemoji</code> or send <code>/getemoji [emoji]</code>."))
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
            # First-time intro sticker/emoji splash (2s auto-delete)
            if int(user.get("seen_intro", 0)) == 0 and self.db.get_int("start_intro_enabled", 1) == 1:
                self.db.conn.execute("UPDATE users SET seen_intro = 1 WHERE user_id = ?", (user_id,))
                self.db.conn.commit()
                st_id = self.db.get_setting("start_intro_sticker_id", "")
                em_txt = self.db.get_setting("start_intro_emoji", "")
                try:
                    sent_intro = await self.api.send_sticker(chat_id, st_id) if st_id else (await self.api.send_message(chat_id, em_txt) if em_txt else None)
                    if sent_intro and sent_intro.get("message_id"):
                        await asyncio.sleep(2.0)
                        await self.api.delete_message(chat_id, int(sent_intro["message_id"]))
                except Exception:
                    pass

            missing = await self.check_fsub(user_id)
            if missing:
                await self.send_fsub_gate(chat_id, missing)
                return
            await self._post_verification_rewards(chat_id, user_id)

            if redeem_arg:
                await self._process_promo_claim(chat_id, user_id, redeem_arg)
            await self.show_main_menu(chat_id, user_id, with_splash=True)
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
            rate = calculate_selling_rate(float(svc["provider_rate"]), self.db.get_margin_percent(), self.db.get_currency_multiplier())
            await self.api.send_message(
                chat_id,
                premium_card(
                    emojis,
                    "cart",
                    f"Step 2/2 — Send Quantity (#{svc['service_id']})",
                    [
                        f"Target: <code>{esc_html(text)}</code>",
                        f"Rate: <b>₹{rate:.2f} / 1,000</b>",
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
            _, charged, _ = calculate_order_pricing(float(svc["provider_rate"]), self.db.get_margin_percent(), qty, self.db.get_currency_multiplier())
            bal = self.db.get_user(user_id)["balance"]
            if bal < charged:
                short = round(charged - bal, 2)
                self.states.pop(user_id, None)
                await self.api.send_message(
                    chat_id,
                    premium_card(emojis, "cross", "Insufficient Wallet Balance", [f"Order Total: <b>₹{charged:.2f}</b>", f"Your Balance: <b>₹{bal:.2f}</b>", f"Need <b>₹{short:.2f}</b> more."]),
                    reply_markup=markup([[btn(f"Add ₹{config.fmt_num(max(config.MIN_DEPOSIT_INR, short))} Now", callback_data=f"dep:amt:{max(config.MIN_DEPOSIT_INR, short)}", style="success", emojis=emojis, icon_key="wallet")], [btn("Main Menu", callback_data="menu:home", style="danger")]]),
                )
                return
            st["step"] = "order_confirm"
            st["quantity"] = qty
            await self.api.send_message(
                chat_id,
                premium_card(
                    emojis,
                    "fire",
                    "Confirm Your Order",
                    [
                        f"Service: <b>#{svc['service_id']} — {esc_html(svc['name'])}</b>",
                        f"Target: <code>{esc_html(st['link'])}</code>",
                        f"Quantity: <b>{qty:,}</b>",
                        f"Total Payable: <b>₹{charged:.2f}</b>",
                        f"Fulfillment Window: <b>{esc_html(self.db.get_waiting_period())}</b>",
                    ],
                ),
                reply_markup=markup([
                    [btn(f"Confirm & Pay ₹{charged:.2f}", callback_data="order:confirm", style="success", emojis=emojis, icon_key="check")],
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
            margin = self.db.get_margin_percent()
            mult = self.db.get_currency_multiplier()
            if not results:
                await self.api.send_message(chat_id, quote("No matching services found."), reply_markup=markup([[btn("Browse Apps", callback_data="menu:apps", style="primary"), btn("Main Menu", callback_data="menu:home", style="danger")]]))
                return
            rows = [
                [btn(f"#{s['service_id']} • ₹{calculate_selling_rate(float(s['provider_rate']), margin, mult):.2f}/1K — {s['name'][:26]}", callback_data=f"svc:{s['service_id']}:{s['app_key']}:{s['sub_key']}", style="primary", emojis=emojis, icon_key="bolt")]
                for s in results
            ]
            rows.append([btn("Main Menu", callback_data="menu:home", style="danger")])
            await self.api.send_message(chat_id, premium_card(emojis, "fire", f"Search Results: {text}", [f"Found <b>{len(results)}</b> matching packages."]), reply_markup=markup(rows))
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
        await self.send_log("#PROMO_CLAIMED", "gift", self.db.get_user(user_id), [("Code", msg_or_code), ("Credited", f"₹{amt:.2f}"), ("New Balance", f"₹{bal:.2f}")])
        await self.api.send_message(chat_id, premium_card(emojis, "gift", "Gift Code Redeemed!", [f"Code: <code>{msg_or_code}</code>", f"Credited: <b>+₹{amt:.2f}</b>", f"New Wallet Balance: <b>₹{bal:.2f}</b>"]), reply_markup=markup([[btn("Order Services", callback_data="menu:apps", style="success", emojis=emojis, icon_key="cart"), btn("Main Menu", callback_data="menu:home", style="primary")]]))

    async def _show_dep_numpad(self, chat_id: int, msg_id: int | None, val: str) -> None:
        emojis = self.db.get_emojis()
        text = premium_card(emojis, "wallet", "Enter Custom Deposit Amount", [f"Amount: <b>₹{val or '0'}</b>", f"Minimum Deposit: <b>₹{config.MIN_DEPOSIT_INR:g}</b>"])
        await self._send_or_edit(chat_id, msg_id, text, build_numpad("dep_pad", emojis, back_cb="menu:deposit", back_label="Quick Packs"))

    async def _alert_admins_new_order(self, order: dict[str, Any], user: dict[str, Any]) -> None:
        emojis = self.db.get_emojis()
        card = premium_card(
            emojis,
            "clock",
            f"NEW MANUAL ORDER #{order['order_code']}",
            [
                f"Customer: <b>{esc_html(user['full_name'])}</b> (<code>{user['user_id']}</code>)",
                f"Service ID: <code>#{order['service_id']}</code> — {esc_html(order['service_name'])}",
                f"Target Link: <code>{esc_html(order['link'])}</code>",
                f"Quantity: <b>{order['quantity']:,}</b>",
                f"User Paid: <b>₹{order['charged_amount']:.2f}</b> | Cost: <b>₹{order['provider_cost']:.2f}</b> | Profit: <b>₹{order['profit']:.2f}</b>",
            ],
            footer="Fulfill manually on smmvault.in, then update status below:",
        )
        kb = markup([
            [
                btn("Mark Processing", callback_data=f"adm:ord:{order['order_code']}:processing", style="primary", emojis=emojis, icon_key="clock"),
                btn("Mark Completed", callback_data=f"adm:ord:{order['order_code']}:completed", style="success", emojis=emojis, icon_key="check"),
            ],
            [btn("Cancel & Refund Wallet", callback_data=f"adm:ord:{order['order_code']}:refunded", style="danger", emojis=emojis, icon_key="cross")],
        ])
        for aid in self.db.list_admin_ids("orders"):
            try:
                await self.api.send_message(aid, card, reply_markup=kb)
            except Exception:
                continue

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

    async def _safe_call(self, coro: Any) -> None:
        try:
            await coro
        except Exception:
            logger.exception("Update handler error")

    async def run(self) -> None:
        me = await self.api.get_me()
        logger.info("Started @%s (%s) — Enterprise SMMVault Read-Only + FamGateway UPI", me.get("username", "bot"), config.BOT_NAME)

        if self.db.count_services() == 0:
            try:
                items = await fetch_smmvault_services()
                synced = self.db.replace_services(items)
                logger.info("Initial SMMVault read-only sync loaded %d services.", synced)
            except Exception as exc:
                logger.warning("Initial sync skipped: %s", exc)

        asyncio.create_task(self.auto_backup_loop())
        offset = 0
        try:
            while True:
                try:
                    updates = await self.api.get_updates(offset=offset, timeout=25)
                except Exception as exc:
                    logger.warning("Polling retry: %s", exc)
                    await asyncio.sleep(3)
                    continue
                for upd in updates:
                    offset = max(offset, int(upd["update_id"]) + 1)
                    if "callback_query" in upd:
                        asyncio.create_task(self._safe_call(self.handle_callback(upd["callback_query"])))
                    elif "message" in upd:
                        asyncio.create_task(self._safe_call(self.handle_message(upd["message"])))
        finally:
            await self.api.close()


if __name__ == "__main__":
    asyncio.run(SmmVaultEnterpriseBot().run())
