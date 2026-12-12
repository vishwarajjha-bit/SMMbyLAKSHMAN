"""
SMMVault Prime — Premium Telegram SMM Reseller Bot
- Read-only SMMVault catalog sync (ZERO auto-order execution)
- Live Admin Profit Margin % & Currency Multiplier
- FamGateway 0%-fee automated UPI QR payments (official famgateway PyPI SDK)
- 4–5 Hour waiting queue with Admin Manual Fulfillment & Refund notifications
- Telegram Bot API 9.4 Colored Inline Buttons + 3D Custom Emoji Icons + Quoted Replies
"""

from __future__ import annotations

import asyncio
import logging
from html import escape
from typing import Any

import config
from database import Database
from payment import FamPaymentClient
from smm_sync import calculate_order_pricing, calculate_selling_rate, fetch_smmvault_services
from telegram_api import TelegramAPI
from ui_theme import btn, markup, premium_card, quote, tg_emoji

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("smmvault_bot")

CATS_PER_PAGE = 8
SERVICES_PER_PAGE = 6


class SMMResellerBot:
    def __init__(self) -> None:
        if not config.BOT_TOKEN or config.BOT_TOKEN == "YOUR_TELEGRAM_BOT_TOKEN":
            raise SystemExit("ERROR: Set BOT_TOKEN in .env before running bot.py")
        self.api = TelegramAPI(config.BOT_TOKEN)
        self.db = Database(config.DB_PATH)
        self.pay = FamPaymentClient(config.FAMGATEWAY_API_KEY)
        # Per-user interactive conversation state
        self.states: dict[int, dict[str, Any]] = {}
        self.active_polls: set[str] = set()

    def is_admin(self, user_id: int) -> bool:
        return user_id in config.ADMIN_IDS

    # ==========================================================
    # Main Menu & Keyboards (Colored Buttons + 3D Emoji Icons)
    # ==========================================================
    def main_menu_text(self, user: dict[str, Any]) -> str:
        emojis = self.db.get_emojis()
        waiting = self.db.get_waiting_period()
        svc_count = self.db.count_services()
        lines = [
            f"Welcome, <b>{escape(user['full_name'])}</b>!",
            f"{tg_emoji(emojis, 'wallet')} <b>Wallet Balance:</b> <code>₹{float(user['balance']):.2f}</code>",
            f"{tg_emoji(emojis, 'fire')} <b>Live Services:</b> <code>{svc_count}</code>",
            f"{tg_emoji(emojis, 'clock')} <b>Order Delivery Window:</b> <code>{escape(waiting)}</code>",
            "",
            f"{tg_emoji(emojis, 'bolt')} Instant UPI Deposits via FamGateway (0% Fee)",
        ]
        return premium_card(
            emojis,
            "crown",
            f"{config.BOT_NAME} • Premium SMM Hub",
            lines,
            footer=f"Tap any button below to get started • Support: @{config.SUPPORT_USERNAME}",
        )

    def main_menu_markup(self, user_id: int) -> dict[str, Any]:
        emojis = self.db.get_emojis()
        rows = [
            [
                btn("Order Services", callback_data="menu:cats:0", style="primary", emojis=emojis, icon_key="cart"),
                btn("Add Funds (UPI)", callback_data="menu:deposit", style="success", emojis=emojis, icon_key="wallet"),
            ],
            [
                btn("My Orders", callback_data="menu:orders", style="primary", emojis=emojis, icon_key="clock"),
                btn("Search Service", callback_data="menu:search", emojis=emojis, icon_key="fire"),
            ],
            [
                btn("Support Desk", url=f"https://t.me/{config.SUPPORT_USERNAME}", emojis=emojis, icon_key="support"),
            ],
        ]
        if self.is_admin(user_id):
            rows.append(
                [btn("Admin Control Panel", callback_data="admin:home", style="danger", emojis=emojis, icon_key="admin")]
            )
        return markup(rows)

    async def show_main_menu(self, chat_id: int, user_id: int, message_id: int | None = None) -> None:
        user = self.db.get_user(user_id)
        text = self.main_menu_text(user)
        kb = self.main_menu_markup(user_id)
        if message_id:
            await self.api.edit_message_text(chat_id, message_id, text, reply_markup=kb)
        else:
            await self.api.send_message(chat_id, text, reply_markup=kb)

    # ==========================================================
    # Services Catalog (Live Dynamic Margin Pricing)
    # ==========================================================
    async def show_categories(self, chat_id: int, message_id: int, page: int = 0) -> None:
        emojis = self.db.get_emojis()
        cats = self.db.list_categories()
        if not cats:
            text = premium_card(
                emojis,
                "fire",
                "Catalog Not Synced Yet",
                [
                    "No services have been synced from SMMVault yet.",
                    "Admin can open <b>Admin Panel → Sync SMMVault</b> to pull live services.",
                ],
            )
            kb = markup([[btn("Back to Menu", callback_data="menu:home", style="danger", emojis=emojis, icon_key="cross")]])
            await self.api.edit_message_text(chat_id, message_id, text, reply_markup=kb)
            return

        total_pages = max(1, (len(cats) + CATS_PER_PAGE - 1) // CATS_PER_PAGE)
        page = max(0, min(page, total_pages - 1))
        chunk = cats[page * CATS_PER_PAGE : (page + 1) * CATS_PER_PAGE]

        rows: list[list[dict[str, Any]]] = []
        for idx, cat in enumerate(chunk):
            global_idx = page * CATS_PER_PAGE + idx
            label = cat if len(cat) <= 38 else f"{cat[:35]}..."
            rows.append([btn(label, callback_data=f"cat:{global_idx}:0", style="primary", emojis=emojis, icon_key="star")])

        nav_row: list[dict[str, Any]] = []
        if page > 0:
            nav_row.append(btn("Prev", callback_data=f"menu:cats:{page - 1}", emojis=emojis, icon_key="bolt"))
        if page < total_pages - 1:
            nav_row.append(btn("Next", callback_data=f"menu:cats:{page + 1}", emojis=emojis, icon_key="bolt"))
        if nav_row:
            rows.append(nav_row)

        rows.append([btn("Main Menu", callback_data="menu:home", style="danger", emojis=emojis, icon_key="cross")])

        text = premium_card(
            emojis,
            "cart",
            f"Select Service Category ({page + 1}/{total_pages})",
            [
                f"Total Categories: <b>{len(cats)}</b>",
                f"Estimated Fulfillment: <b>{escape(self.db.get_waiting_period())}</b>",
                "Choose a category below to view live rates per 1,000.",
            ],
        )
        await self.api.edit_message_text(chat_id, message_id, text, reply_markup=markup(rows))

    async def show_category_services(self, chat_id: int, message_id: int, cat_idx: int, page: int = 0) -> None:
        emojis = self.db.get_emojis()
        cats = self.db.list_categories()
        if cat_idx < 0 or cat_idx >= len(cats):
            await self.show_categories(chat_id, message_id, 0)
            return

        category = cats[cat_idx]
        services = self.db.list_services_by_category(category)
        margin = self.db.get_margin_percent()
        mult = self.db.get_currency_multiplier()

        total_pages = max(1, (len(services) + SERVICES_PER_PAGE - 1) // SERVICES_PER_PAGE)
        page = max(0, min(page, total_pages - 1))
        chunk = services[page * SERVICES_PER_PAGE : (page + 1) * SERVICES_PER_PAGE]

        lines = [f"Category: <b>{escape(category)}</b>", ""]
        rows: list[list[dict[str, Any]]] = []
        for svc in chunk:
            sell_rate = calculate_selling_rate(float(svc["provider_rate"]), margin, mult)
            short_name = svc["name"] if len(svc["name"]) <= 34 else f"{svc['name'][:31]}..."
            lines.append(
                f"<b>#{svc['service_id']}</b> • {escape(short_name)}\n"
                f"   Rate: <code>₹{sell_rate:.2f}/1K</code> | Min: <code>{svc['min_qty']}</code>"
            )
            rows.append(
                [
                    btn(
                        f"#{svc['service_id']} • ₹{sell_rate:.2f}/1K",
                        callback_data=f"svc:{svc['service_id']}:{cat_idx}",
                        style="success",
                        emojis=emojis,
                        icon_key="bolt",
                    )
                ]
            )

        nav: list[dict[str, Any]] = []
        if page > 0:
            nav.append(btn("Prev", callback_data=f"cat:{cat_idx}:{page - 1}"))
        if page < total_pages - 1:
            nav.append(btn("Next", callback_data=f"cat:{cat_idx}:{page + 1}"))
        if nav:
            rows.append(nav)

        rows.append(
            [
                btn("Categories", callback_data="menu:cats:0", style="primary", emojis=emojis, icon_key="cart"),
                btn("Menu", callback_data="menu:home", style="danger", emojis=emojis, icon_key="cross"),
            ]
        )

        text = premium_card(emojis, "fire", f"Services ({page + 1}/{total_pages})", lines, expandable=True)
        await self.api.edit_message_text(chat_id, message_id, text, reply_markup=markup(rows))

    async def show_service_detail(self, chat_id: int, message_id: int, service_id: int, cat_idx: int) -> None:
        emojis = self.db.get_emojis()
        svc = self.db.get_service(service_id)
        if not svc:
            await self.show_categories(chat_id, message_id, 0)
            return

        margin = self.db.get_margin_percent()
        mult = self.db.get_currency_multiplier()
        sell_rate = calculate_selling_rate(float(svc["provider_rate"]), margin, mult)
        waiting = self.db.get_waiting_period()

        lines = [
            f"<b>Service ID:</b> <code>#{svc['service_id']}</code>",
            f"<b>Name:</b> {escape(svc['name'])}",
            f"<b>Category:</b> {escape(svc['category'])}",
            f"<b>Price per 1,000:</b> <code>₹{sell_rate:.2f}</code>",
            f"<b>Min / Max:</b> <code>{svc['min_qty']:,}</code> / <code>{svc['max_qty']:,}</code>",
            f"<b>Refill:</b> {'Yes' if svc['refill'] else 'No'}",
            f"<b>Waiting Period:</b> <code>{escape(waiting)}</code>",
        ]
        if svc.get("description"):
            lines.append(f"\n<b>Note:</b> {escape(svc['description'][:240])}")

        rows = [
            [btn("Order Now", callback_data=f"order_start:{service_id}", style="success", emojis=emojis, icon_key="check")],
            [
                btn("Back to List", callback_data=f"cat:{cat_idx}:0", style="primary", emojis=emojis, icon_key="cart"),
                btn("Main Menu", callback_data="menu:home", style="danger", emojis=emojis, icon_key="cross"),
            ],
        ]
        text = premium_card(emojis, "star", "Service Details", lines)
        await self.api.edit_message_text(chat_id, message_id, text, reply_markup=markup(rows))

    # ==========================================================
    # FamGateway Automated UPI Deposit Flow
    # ==========================================================
    async def show_deposit_menu(self, chat_id: int, user_id: int, message_id: int) -> None:
        emojis = self.db.get_emojis()
        user = self.db.get_user(user_id)
        lines = [
            f"{tg_emoji(emojis, 'wallet')} <b>Current Balance:</b> <code>₹{float(user['balance']):.2f}</code>",
            f"{tg_emoji(emojis, 'bolt')} <b>Gateway:</b> FamGateway Automated UPI (0% Fee)",
            f"{tg_emoji(emojis, 'check')} <b>Auto-Credit:</b> Instant verification within 3–5 seconds",
            f"Minimum Deposit: <code>₹{config.MIN_DEPOSIT_INR:.0f}</code>",
        ]

        rows: list[list[dict[str, Any]]] = []
        row: list[dict[str, Any]] = []
        for amt in config.QUICK_DEPOSIT_AMOUNTS:
            row.append(
                btn(f"Pay ₹{amt}", callback_data=f"pay_amt:{amt}", style="success", emojis=emojis, icon_key="wallet")
            )
            if len(row) == 2:
                rows.append(row)
                row = []
        if row:
            rows.append(row)

        rows.append([btn("Custom Amount", callback_data="pay_custom", style="primary", emojis=emojis, icon_key="bolt")])
        rows.append([btn("Main Menu", callback_data="menu:home", style="danger", emojis=emojis, icon_key="cross")])

        text = premium_card(emojis, "wallet", "Add Funds via UPI", lines)
        await self.api.edit_message_text(chat_id, message_id, text, reply_markup=markup(rows))

    async def start_famgateway_deposit(self, chat_id: int, user_id: int, amount: float) -> None:
        emojis = self.db.get_emojis()
        user = self.db.get_user(user_id)
        if amount < config.MIN_DEPOSIT_INR:
            await self.api.send_message(
                chat_id,
                premium_card(
                    emojis,
                    "cross",
                    "Amount Too Low",
                    [f"Minimum deposit amount is <code>₹{config.MIN_DEPOSIT_INR:.2f}</code>."],
                ),
            )
            return

        wait_msg = await self.api.send_message(
            chat_id,
            premium_card(emojis, "bolt", "Generating Dynamic UPI QR...", ["Connecting securely to FamGateway..."]),
        )

        try:
            order = await self.pay.create_upi_order(amount=amount, customer_name=user["full_name"])
        except Exception as exc:
            await self.api.edit_message_text(
                chat_id,
                int(wait_msg["message_id"]),
                premium_card(
                    emojis,
                    "cross",
                    "Payment Gateway Error",
                    [escape(str(exc)), "Please contact Admin if this persists."],
                ),
                reply_markup=markup([[btn("Main Menu", callback_data="menu:home", style="primary", emojis=emojis, icon_key="crown")]]),
            )
            return

        order_id = order["order_id"]
        self.db.create_deposit(order_id=order_id, user_id=user_id, amount=amount)

        caption = premium_card(
            emojis,
            "wallet",
            f"UPI Payment Session • {order_id}",
            [
                f"<b>Amount:</b> <code>₹{amount:.2f}</code>",
                f"<b>Expires In:</b> <code>10 Minutes</code>",
                f"<b>Status:</b> Waiting for UPI payment...",
                "",
                "Scan the QR code above or tap a button below to pay via GPay, PhonePe, Paytm, or FamPay.",
            ],
            footer="Your wallet credits automatically within 3–5 seconds after payment.",
        )
        kb = markup(
            [
                [btn("Pay via UPI App", url=order["upi_intent"], style="success", emojis=emojis, icon_key="bolt")],
                [btn("Open Web Checkout", url=order["checkout_url"], style="primary", emojis=emojis, icon_key="wallet")],
                [btn("Main Menu", callback_data="menu:home", style="danger", emojis=emojis, icon_key="cross")],
            ]
        )

        await self.api.delete_message(chat_id, int(wait_msg["message_id"]))
        sent = await self.api.send_photo(chat_id, photo=order["qr_url"], caption=caption, reply_markup=kb)
        photo_msg_id = int(sent["message_id"])

        if order_id not in self.active_polls:
            self.active_polls.add(order_id)
            asyncio.create_task(self._monitor_deposit(order_id, chat_id, photo_msg_id, user_id))

    async def _monitor_deposit(self, order_id: str, chat_id: int, photo_msg_id: int, user_id: int) -> None:
        emojis = self.db.get_emojis()

        async def on_paid(utr: str, sender_name: str, _paid_amount: float) -> None:
            settled = self.db.mark_deposit_paid(order_id, utr, sender_name)
            if not settled:
                return
            user = self.db.get_user(user_id)
            success_caption = premium_card(
                emojis,
                "check",
                "Payment Verified & Credited!",
                [
                    f"<b>Order ID:</b> <code>{escape(order_id)}</code>",
                    f"<b>Amount Added:</b> <code>₹{settled['amount']:.2f}</code>",
                    f"<b>Bank UTR:</b> <code>{escape(utr or 'Verified')}</code>",
                    f"<b>New Balance:</b> <code>₹{float(user['balance']):.2f}</code>",
                ],
                footer="Thank you! You can now place SMM orders instantly.",
            )
            await self.api.edit_message_caption(
                chat_id,
                photo_msg_id,
                success_caption,
                reply_markup=markup(
                    [
                        [btn("Order Services", callback_data="menu:cats:0", style="primary", emojis=emojis, icon_key="cart")],
                        [btn("Main Menu", callback_data="menu:home", style="success", emojis=emojis, icon_key="crown")],
                    ]
                ),
            )
            for admin_id in config.ADMIN_IDS:
                try:
                    await self.api.send_message(
                        admin_id,
                        premium_card(
                            emojis,
                            "wallet",
                            "New FamGateway UPI Deposit",
                            [
                                f"<b>User:</b> {escape(user['full_name'])} (<code>{user_id}</code>)",
                                f"<b>Amount:</b> <code>₹{settled['amount']:.2f}</code>",
                                f"<b>UTR:</b> <code>{escape(utr or 'N/A')}</code>",
                                f"<b>Order ID:</b> <code>{escape(order_id)}</code>",
                            ],
                        ),
                    )
                except Exception:
                    pass

        async def on_expired() -> None:
            self.db.mark_deposit_expired(order_id)
            expired_caption = premium_card(
                emojis,
                "cross",
                f"Payment Session Expired • {order_id}",
                ["This UPI QR code expired after 10 minutes without payment.", "Create a fresh deposit session whenever ready."],
            )
            try:
                await self.api.edit_message_caption(
                    chat_id,
                    photo_msg_id,
                    expired_caption,
                    reply_markup=markup([[btn("Try Again", callback_data="menu:deposit", style="success", emojis=emojis, icon_key="wallet")]]),
                )
            except Exception:
                pass

        try:
            await self.pay.poll_until_settled(order_id, on_paid=on_paid, on_expired=on_expired)
        finally:
            self.active_polls.discard(order_id)

    # ==========================================================
    # Order Placement -> Deduct Balance -> 4-5h Wait -> Admin Alert
    # ==========================================================
    async def finalize_user_order(self, chat_id: int, user_id: int, state: dict[str, Any]) -> None:
        emojis = self.db.get_emojis()
        svc = self.db.get_service(int(state["service_id"]))
        if not svc:
            await self.api.send_message(chat_id, premium_card(emojis, "cross", "Service Unavailable", ["Please pick another service."]))
            return

        quantity = int(state["quantity"])
        link = str(state["link"])
        margin = self.db.get_margin_percent()
        mult = self.db.get_currency_multiplier()
        waiting = self.db.get_waiting_period()
        provider_cost, charged_amount, _profit = calculate_order_pricing(
            float(svc["provider_rate"]), margin, quantity, mult
        )

        order = self.db.create_manual_order(
            user_id=user_id,
            service=svc,
            link=link,
            quantity=quantity,
            provider_cost=provider_cost,
            charged_amount=charged_amount,
            waiting_period=waiting,
        )
        if not order:
            user = self.db.get_user(user_id)
            shortfall = max(0.0, round(charged_amount - float(user["balance"]), 2))
            await self.api.send_message(
                chat_id,
                premium_card(
                    emojis,
                    "cross",
                    "Insufficient Wallet Balance",
                    [
                        f"<b>Order Total:</b> <code>₹{charged_amount:.2f}</code>",
                        f"<b>Your Balance:</b> <code>₹{float(user['balance']):.2f}</code>",
                        f"<b>Needed:</b> <code>₹{shortfall:.2f}</code>",
                    ],
                ),
                reply_markup=markup(
                    [
                        [btn("Add Funds via UPI", callback_data="menu:deposit", style="success", emojis=emojis, icon_key="wallet")],
                        [btn("Main Menu", callback_data="menu:home", style="primary", emojis=emojis, icon_key="crown")],
                    ]
                ),
            )
            return

        user = self.db.get_user(user_id)
        # 1. Premium Quoted Waiting Confirmation to User
        await self.api.send_message(
            chat_id,
            premium_card(
                emojis,
                "clock",
                f"Order Confirmed • {order['order_code']}",
                [
                    f"<b>Service:</b> {escape(order['service_name'])}",
                    f"<b>Link:</b> <code>{escape(order['link'])}</code>",
                    f"<b>Quantity:</b> <code>{order['quantity']:,}</code>",
                    f"<b>Paid:</b> <code>₹{order['charged_amount']:.2f}</code>",
                    f"<b>Remaining Balance:</b> <code>₹{float(user['balance']):.2f}</code>",
                    "",
                    f"{tg_emoji(emojis, 'clock')} <b>Estimated Waiting Period:</b> <code>{escape(waiting)}</code>",
                    "Your order is now queued for verified fulfillment. You will receive an automatic notification as soon as it is completed!",
                ],
            ),
            reply_markup=markup(
                [
                    [btn("My Orders", callback_data="menu:orders", style="primary", emojis=emojis, icon_key="clock")],
                    [btn("Main Menu", callback_data="menu:home", style="success", emojis=emojis, icon_key="crown")],
                ]
            ),
        )

        # 2. Instant Manual Fulfillment Alert to Admin(s) (NO API auto-execution!)
        admin_card = premium_card(
            emojis,
            "admin",
            f"New Manual Order • {order['order_code']}",
            [
                f"<b>Customer:</b> {escape(user['full_name'])} (<code>{user_id}</code>)",
                f"<b>SMMVault Service ID:</b> <code>#{order['service_id']}</code>",
                f"<b>Service:</b> {escape(order['service_name'])}",
                f"<b>Target Link:</b> <code>{escape(order['link'])}</code>",
                f"<b>Quantity:</b> <code>{order['quantity']:,}</code>",
                "",
                f"<b>Customer Paid:</b> <code>₹{order['charged_amount']:.2f}</code>",
                f"<b>SMMVault Cost:</b> <code>₹{order['provider_cost']:.2f}</code>",
                f"<b>Your Net Profit:</b> <code>₹{order['profit']:.2f}</code>",
            ],
            footer="Fulfill this order on smmvault.in, then tap Mark Completed below.",
        )
        admin_kb = markup(
            [
                [
                    btn("Mark Processing", callback_data=f"adm_ord:processing:{order['order_code']}", style="primary", emojis=emojis, icon_key="clock"),
                    btn("Mark Completed", callback_data=f"adm_ord:completed:{order['order_code']}", style="success", emojis=emojis, icon_key="check"),
                ],
                [
                    btn("Cancel & Refund", callback_data=f"adm_ord:refunded:{order['order_code']}", style="danger", emojis=emojis, icon_key="cross"),
                ],
            ]
        )
        for admin_id in config.ADMIN_IDS:
            try:
                await self.api.send_message(admin_id, admin_card, reply_markup=admin_kb)
            except Exception as exc:
                logger.error("Failed to alert admin %s: %s", admin_id, exc)

    async def show_user_orders(self, chat_id: int, user_id: int, message_id: int) -> None:
        emojis = self.db.get_emojis()
        orders = self.db.list_user_orders(user_id)
        if not orders:
            text = premium_card(emojis, "clock", "Your Orders", ["You have not placed any orders yet."])
        else:
            lines: list[str] = []
            for o in orders:
                status_icon = {
                    "pending": "⏳ Waiting",
                    "processing": "⚡ Processing",
                    "completed": "✅ Completed",
                    "refunded": "↩️ Refunded",
                }.get(o["status"], o["status"])
                lines.append(
                    f"<b>{o['order_code']}</b> • {status_icon}\n"
                    f"   {escape(o['service_name'][:38])} | Qty: <code>{o['quantity']:,}</code> | <code>₹{o['charged_amount']:.2f}</code>"
                )
            text = premium_card(emojis, "clock", "Recent Orders", lines, expandable=True)

        kb = markup(
            [
                [btn("New Order", callback_data="menu:cats:0", style="primary", emojis=emojis, icon_key="cart")],
                [btn("Main Menu", callback_data="menu:home", style="danger", emojis=emojis, icon_key="cross")],
            ]
        )
        await self.api.edit_message_text(chat_id, message_id, text, reply_markup=kb)

    # ==========================================================
    # Admin Control Panel (Margin, Sync, Pending Queue, Emoji IDs)
    # ==========================================================
    async def show_admin_panel(self, chat_id: int, message_id: int | None = None) -> None:
        emojis = self.db.get_emojis()
        stats = self.db.get_admin_stats()
        margin = self.db.get_margin_percent()
        mult = self.db.get_currency_multiplier()
        waiting = self.db.get_waiting_period()

        lines = [
            f"{tg_emoji(emojis, 'chart')} <b>Profit Margin:</b> <code>+{margin:.1f}%</code>",
            f"<b>Currency Multiplier:</b> <code>{mult}x</code>",
            f"{tg_emoji(emojis, 'clock')} <b>Waiting Period:</b> <code>{escape(waiting)}</code>",
            f"<b>Synced Services:</b> <code>{stats['services']}</code> (Read-Only)",
            "",
            f"<b>Total Users:</b> <code>{stats['users']}</code> | <b>UPI Deposits:</b> <code>₹{stats['total_deposits']:.2f}</code>",
            f"<b>Pending Orders:</b> <code>{stats['pending_orders']}</code> | <b>Completed:</b> <code>{stats['completed_orders']}</code>",
            f"<b>Completed Revenue:</b> <code>₹{stats['revenue']:.2f}</code> | <b>Net Profit:</b> <code>₹{stats['profit']:.2f}</code>",
        ]
        text = premium_card(emojis, "admin", "Admin Control Center", lines)
        kb = markup(
            [
                [
                    btn(f"Pending Orders ({stats['pending_orders']})", callback_data="admin:queue", style="primary", emojis=emojis, icon_key="clock"),
                    btn("Sync SMMVault", callback_data="admin:sync", style="success", emojis=emojis, icon_key="bolt"),
                ],
                [
                    btn("Set Margin %", callback_data="admin:set_margin", style="primary", emojis=emojis, icon_key="chart"),
                    btn("Waiting Time", callback_data="admin:set_wait", emojis=emojis, icon_key="clock"),
                ],
                [
                    btn("Currency Rate", callback_data="admin:set_mult", emojis=emojis, icon_key="wallet"),
                    btn("Broadcast", callback_data="admin:broadcast", style="danger", emojis=emojis, icon_key="fire"),
                ],
                [
                    btn("3D Emoji Guide (/getemoji)", callback_data="admin:emoji_help", style="primary", emojis=emojis, icon_key="star"),
                ],
                [btn("Back to User Menu", callback_data="menu:home", emojis=emojis, icon_key="crown")],
            ]
        )
        if message_id:
            await self.api.edit_message_text(chat_id, message_id, text, reply_markup=kb)
        else:
            await self.api.send_message(chat_id, text, reply_markup=kb)

    async def show_admin_queue(self, chat_id: int, message_id: int) -> None:
        emojis = self.db.get_emojis()
        pending = self.db.list_pending_orders()
        if not pending:
            text = premium_card(emojis, "check", "Manual Order Queue", ["All caught up! Zero pending orders right now."])
            kb = markup([[btn("Back to Admin", callback_data="admin:home", style="primary", emojis=emojis, icon_key="admin")]])
            await self.api.edit_message_text(chat_id, message_id, text, reply_markup=kb)
            return

        lines: list[str] = []
        rows: list[list[dict[str, Any]]] = []
        for o in pending:
            lines.append(
                f"<b>{o['order_code']}</b> (#{o['service_id']}) • <code>{o['status'].upper()}</code>\n"
                f"   Qty: <code>{o['quantity']:,}</code> | Paid: <code>₹{o['charged_amount']:.2f}</code> | Profit: <code>₹{o['profit']:.2f}</code>\n"
                f"   Link: <code>{escape(o['link'])}</code>"
            )
            rows.append(
                [
                    btn(f"Complete {o['order_code']}", callback_data=f"adm_ord:completed:{o['order_code']}", style="success", emojis=emojis, icon_key="check"),
                    btn(f"Refund {o['order_code']}", callback_data=f"adm_ord:refunded:{o['order_code']}", style="danger", emojis=emojis, icon_key="cross"),
                ]
            )

        rows.append([btn("Back to Admin", callback_data="admin:home", style="primary", emojis=emojis, icon_key="admin")])
        text = premium_card(emojis, "clock", f"Manual Fulfillment Queue ({len(pending)})", lines, expandable=True)
        await self.api.edit_message_text(chat_id, message_id, text, reply_markup=markup(rows))

    # ==========================================================
    # Update Routers (Callbacks + Messages)
    # ==========================================================
    async def handle_callback(self, cb: dict[str, Any]) -> None:
        cb_id = str(cb["id"])
        data = str(cb.get("data", ""))
        user_obj = cb["from"]
        user_id = int(user_obj["id"])
        chat_id = int(cb["message"]["chat"]["id"])
        msg_id = int(cb["message"]["message_id"])
        emojis = self.db.get_emojis()

        self.db.upsert_user(user_id, user_obj.get("username", ""), user_obj.get("first_name", "User"))
        await self.api.answer_callback(cb_id)

        if data == "menu:home":
            self.states.pop(user_id, None)
            await self.show_main_menu(chat_id, user_id, msg_id)
            return

        if data.startswith("menu:cats:"):
            page = int(data.split(":")[2])
            await self.show_categories(chat_id, msg_id, page)
            return

        if data.startswith("cat:"):
            _, cat_idx_s, page_s = data.split(":")
            await self.show_category_services(chat_id, msg_id, int(cat_idx_s), int(page_s))
            return

        if data.startswith("svc:"):
            _, svc_id_s, cat_idx_s = data.split(":")
            await self.show_service_detail(chat_id, msg_id, int(svc_id_s), int(cat_idx_s))
            return

        if data.startswith("order_start:"):
            svc_id = int(data.split(":")[1])
            svc = self.db.get_service(svc_id)
            if not svc:
                return
            self.states[user_id] = {"step": "order_link", "service_id": svc_id}
            await self.api.edit_message_text(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "cart",
                    f"Step 1/2 • Send Target Link",
                    [
                        f"<b>Service:</b> {escape(svc['name'])}",
                        "Reply now with the target URL (e.g., Instagram Reel/Profile, YouTube video, or Telegram channel link).",
                    ],
                ),
                reply_markup=markup([[btn("Cancel", callback_data="menu:home", style="danger", emojis=emojis, icon_key="cross")]]),
            )
            return

        if data == "order_confirm":
            st = self.states.pop(user_id, None)
            if st and st.get("step") == "order_confirm":
                await self.api.delete_message(chat_id, msg_id)
                await self.finalize_user_order(chat_id, user_id, st)
            return

        if data == "menu:deposit":
            await self.show_deposit_menu(chat_id, user_id, msg_id)
            return

        if data.startswith("pay_amt:"):
            amount = float(data.split(":")[1])
            await self.start_famgateway_deposit(chat_id, user_id, amount)
            return

        if data == "pay_custom":
            self.states[user_id] = {"step": "custom_deposit"}
            await self.api.edit_message_text(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "wallet",
                    "Enter Custom Deposit Amount",
                    [f"Send the amount in INR (Minimum <code>₹{config.MIN_DEPOSIT_INR:.0f}</code>). Example: <code>150</code>"],
                ),
                reply_markup=markup([[btn("Cancel", callback_data="menu:deposit", style="danger", emojis=emojis, icon_key="cross")]]),
            )
            return

        if data == "menu:orders":
            await self.show_user_orders(chat_id, user_id, msg_id)
            return

        if data == "menu:search":
            self.states[user_id] = {"step": "search_service"}
            await self.api.edit_message_text(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "fire",
                    "Search SMMVault Services",
                    ["Type a keyword (e.g., <code>Instagram Followers</code>, <code>Reel Views</code>, or a Service ID like <code>101</code>)."],
                ),
                reply_markup=markup([[btn("Cancel", callback_data="menu:home", style="danger", emojis=emojis, icon_key="cross")]]),
            )
            return

        # ---------- Admin Routes ----------
        if not self.is_admin(user_id):
            return

        if data == "admin:home":
            self.states.pop(user_id, None)
            await self.show_admin_panel(chat_id, msg_id)
            return

        if data == "admin:queue":
            await self.show_admin_queue(chat_id, msg_id)
            return

        if data == "admin:sync":
            await self.api.edit_message_text(
                chat_id,
                msg_id,
                premium_card(emojis, "bolt", "Syncing SMMVault Catalog...", ["Fetching read-only service list from smmvault.in/api/v2..."]),
            )
            try:
                items = await fetch_smmvault_services()
                saved = self.db.replace_services(items)
                await self.api.edit_message_text(
                    chat_id,
                    msg_id,
                    premium_card(
                        emojis,
                        "check",
                        "Catalog Synced Successfully",
                        [
                            f"Imported <b>{saved:,}</b> services from SMMVault (Read-Only).",
                            f"Current Margin Applied: <code>+{self.db.get_margin_percent():.1f}%</code>",
                        ],
                    ),
                    reply_markup=markup([[btn("Back to Admin", callback_data="admin:home", style="primary", emojis=emojis, icon_key="admin")]]),
                )
            except Exception as exc:
                await self.api.edit_message_text(
                    chat_id,
                    msg_id,
                    premium_card(emojis, "cross", "Sync Failed", [escape(str(exc))]),
                    reply_markup=markup([[btn("Back to Admin", callback_data="admin:home", style="primary", emojis=emojis, icon_key="admin")]]),
                )
            return

        if data == "admin:set_margin":
            self.states[user_id] = {"step": "admin_margin"}
            await self.api.edit_message_text(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "chart",
                    "Update Profit Margin %",
                    [
                        f"Current Margin: <code>+{self.db.get_margin_percent():.1f}%</code>",
                        "Reply with a new percentage number (example: <code>40</code> for +40%). All service prices update instantly.",
                    ],
                ),
                reply_markup=markup([[btn("Cancel", callback_data="admin:home", style="danger", emojis=emojis, icon_key="cross")]]),
            )
            return

        if data == "admin:set_wait":
            self.states[user_id] = {"step": "admin_wait"}
            await self.api.edit_message_text(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "clock",
                    "Update Waiting Period Label",
                    [f"Current: <code>{escape(self.db.get_waiting_period())}</code>", "Reply with new text (e.g., <code>4–5 Hours</code>)."],
                ),
                reply_markup=markup([[btn("Cancel", callback_data="admin:home", style="danger", emojis=emojis, icon_key="cross")]]),
            )
            return

        if data == "admin:set_mult":
            self.states[user_id] = {"step": "admin_mult"}
            await self.api.edit_message_text(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "wallet",
                    "Update Currency Multiplier",
                    [
                        f"Current: <code>{self.db.get_currency_multiplier()}x</code>",
                        "Use <code>1</code> if your SMMVault account is in INR, or <code>85</code> if it returns USD rates.",
                    ],
                ),
                reply_markup=markup([[btn("Cancel", callback_data="admin:home", style="danger", emojis=emojis, icon_key="cross")]]),
            )
            return

        if data == "admin:broadcast":
            self.states[user_id] = {"step": "admin_broadcast"}
            await self.api.edit_message_text(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "fire",
                    "Send Premium Quoted Broadcast",
                    ["Reply with the announcement text. It will be delivered as a premium quoted message to every user."],
                ),
                reply_markup=markup([[btn("Cancel", callback_data="admin:home", style="danger", emojis=emojis, icon_key="cross")]]),
            )
            return

        if data == "admin:emoji_help":
            await self.api.edit_message_text(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "star",
                    "3D Custom Emoji Setup",
                    [
                        "1. Send <code>/getemoji</code> followed by ANY Telegram Premium 3D animated emoji.",
                        "2. The bot automatically extracts its <code>custom_emoji_id</code>.",
                        "3. Tap a slot button (Crown, Wallet, Cart, Bolt, Check...) to apply it live across all messages & colored buttons!",
                    ],
                ),
                reply_markup=markup([[btn("Back to Admin", callback_data="admin:home", style="primary", emojis=emojis, icon_key="admin")]]),
            )
            return

        if data.startswith("set_emoji:"):
            _, slot, emoji_id = data.split(":")
            self.db.set_emoji_id(slot, emoji_id)
            updated_emojis = self.db.get_emojis()
            await self.api.edit_message_text(
                chat_id,
                msg_id,
                premium_card(
                    updated_emojis,
                    slot,
                    f"Updated '{slot}' 3D Emoji!",
                    [f"New Emoji ID: <code>{escape(emoji_id)}</code>", "Applied immediately to quoted replies & colored buttons."],
                ),
                reply_markup=markup([[btn("Back to Admin", callback_data="admin:home", style="success", emojis=updated_emojis, icon_key="check")]]),
            )
            return

        if data.startswith("adm_ord:"):
            _, new_status, order_code = data.split(":")
            order = self.db.update_order_status(order_code, new_status)
            if not order:
                return

            status_title = {
                "processing": f"Order {order_code} Marked Processing",
                "completed": f"Order {order_code} Completed!",
                "refunded": f"Order {order_code} Cancelled & Refunded",
            }.get(new_status, f"Order {order_code} Updated")

            user_lines = [
                f"<b>Service:</b> {escape(order['service_name'])}",
                f"<b>Quantity:</b> <code>{order['quantity']:,}</code>",
                f"<b>Status:</b> <code>{new_status.upper()}</code>",
            ]
            if new_status == "refunded":
                user_lines.append(f"<b>Refunded to Wallet:</b> <code>₹{order['charged_amount']:.2f}</code>")

            icon_for_status = "check" if new_status == "completed" else ("cross" if new_status == "refunded" else "bolt")
            try:
                await self.api.send_message(
                    int(order["user_id"]),
                    premium_card(emojis, icon_for_status, status_title, user_lines),
                )
            except Exception:
                pass

            await self.api.edit_message_text(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    icon_for_status,
                    status_title,
                    [
                        f"Customer <code>{order['user_id']}</code> has been notified automatically.",
                        f"Order: <code>{order_code}</code> • Amount: <code>₹{order['charged_amount']:.2f}</code>",
                    ],
                ),
                reply_markup=markup([[btn("Pending Queue", callback_data="admin:queue", style="primary", emojis=emojis, icon_key="clock")]]),
            )

    async def handle_message(self, msg: dict[str, Any]) -> None:
        chat_id = int(msg["chat"]["id"])
        user_obj = msg.get("from") or {}
        user_id = int(user_obj.get("id", 0))
        text = str(msg.get("text", "")).strip()
        emojis = self.db.get_emojis()

        if not user_id:
            return

        self.db.upsert_user(user_id, user_obj.get("username", ""), user_obj.get("first_name", "User"))

        # Commands
        if text.startswith("/start"):
            self.states.pop(user_id, None)
            await self.show_main_menu(chat_id, user_id)
            return

        if text.startswith("/admin") and self.is_admin(user_id):
            self.states.pop(user_id, None)
            await self.show_admin_panel(chat_id)
            return

        if text.startswith("/getemoji") and self.is_admin(user_id):
            entities = msg.get("entities", [])
            found = [e["custom_emoji_id"] for e in entities if e.get("type") == "custom_emoji" and e.get("custom_emoji_id")]
            if not found:
                await self.api.send_message(
                    chat_id,
                    premium_card(
                        emojis,
                        "star",
                        "How to Extract a 3D Emoji ID",
                        ["Send <code>/getemoji</code> followed by a Premium 3D animated emoji in the same message."],
                    ),
                )
                return
            emoji_id = str(found[0])
            slot_keys = list(config.DEFAULT_EMOJIS.keys())
            rows: list[list[dict[str, Any]]] = []
            row: list[dict[str, Any]] = []
            for slot in slot_keys:
                row.append(
                    {
                        "text": f"Set {slot}",
                        "callback_data": f"set_emoji:{slot}:{emoji_id}",
                        "style": "primary",
                        "icon_custom_emoji_id": emoji_id,
                    }
                )
                if len(row) == 3:
                    rows.append(row)
                    row = []
            if row:
                rows.append(row)
            await self.api.send_message(
                chat_id,
                premium_card(
                    emojis,
                    "star",
                    "3D Custom Emoji Detected!",
                    [
                        f'Preview: <tg-emoji emoji-id="{emoji_id}">✨</tg-emoji>',
                        f"<b>Emoji ID:</b> <code>{emoji_id}</code>",
                        "Tap a button below to assign this 3D emoji to your bot UI:",
                    ],
                ),
                reply_markup=markup(rows),
            )
            return

        # Conversation States
        state = self.states.get(user_id)
        if not state:
            await self.show_main_menu(chat_id, user_id)
            return

        step = state.get("step")

        if step == "custom_deposit":
            self.states.pop(user_id, None)
            try:
                amount = float(text)
            except ValueError:
                await self.api.send_message(chat_id, premium_card(emojis, "cross", "Invalid Amount", ["Send a valid number such as <code>150</code>."]))
                return
            await self.start_famgateway_deposit(chat_id, user_id, amount)
            return

        if step == "search_service":
            self.states.pop(user_id, None)
            results = self.db.search_services(text)
            if not results:
                await self.api.send_message(
                    chat_id,
                    premium_card(emojis, "cross", "No Matching Services", [f"No services matched <code>{escape(text)}</code>."]),
                    reply_markup=markup([[btn("Main Menu", callback_data="menu:home", style="primary", emojis=emojis, icon_key="crown")]]),
                )
                return
            margin = self.db.get_margin_percent()
            mult = self.db.get_currency_multiplier()
            lines = [f"Results for <b>{escape(text)}</b>:", ""]
            rows: list[list[dict[str, Any]]] = []
            for svc in results:
                rate = calculate_selling_rate(float(svc["provider_rate"]), margin, mult)
                lines.append(f"<b>#{svc['service_id']}</b> • {escape(svc['name'][:40])} — <code>₹{rate:.2f}/1K</code>")
                rows.append([btn(f"#{svc['service_id']} • ₹{rate:.2f}/1K", callback_data=f"svc:{svc['service_id']}:0", style="success", emojis=emojis, icon_key="bolt")])
            rows.append([btn("Main Menu", callback_data="menu:home", style="danger", emojis=emojis, icon_key="cross")])
            await self.api.send_message(chat_id, premium_card(emojis, "fire", "Search Results", lines, expandable=True), reply_markup=markup(rows))
            return

        if step == "order_link":
            if not (text.startswith("http://") or text.startswith("https://") or text.startswith("@")):
                await self.api.send_message(chat_id, premium_card(emojis, "cross", "Invalid Link", ["Please send a valid URL starting with <code>https://</code> or a <code>@username</code>."]))
                return
            svc = self.db.get_service(int(state["service_id"]))
            if not svc:
                self.states.pop(user_id, None)
                return
            state["link"] = text
            state["step"] = "order_qty"
            sell_rate = calculate_selling_rate(float(svc["provider_rate"]), self.db.get_margin_percent(), self.db.get_currency_multiplier())
            await self.api.send_message(
                chat_id,
                premium_card(
                    emojis,
                    "cart",
                    "Step 2/2 • Enter Quantity",
                    [
                        f"<b>Service:</b> {escape(svc['name'])}",
                        f"<b>Rate:</b> <code>₹{sell_rate:.2f} / 1,000</code>",
                        f"<b>Allowed Range:</b> <code>{svc['min_qty']:,}</code> to <code>{svc['max_qty']:,}</code>",
                        "Reply with the quantity you want to order.",
                    ],
                ),
                reply_markup=markup([[btn("Cancel", callback_data="menu:home", style="danger", emojis=emojis, icon_key="cross")]]),
            )
            return

        if step == "order_qty":
            svc = self.db.get_service(int(state["service_id"]))
            if not svc:
                self.states.pop(user_id, None)
                return
            try:
                qty = int(text.replace(",", ""))
            except ValueError:
                await self.api.send_message(chat_id, premium_card(emojis, "cross", "Invalid Quantity", ["Please enter a whole number (e.g., <code>1000</code>)."]))
                return
            if qty < int(svc["min_qty"]) or qty > int(svc["max_qty"]):
                await self.api.send_message(
                    chat_id,
                    premium_card(
                        emojis,
                        "cross",
                        "Out of Range",
                        [f"Quantity must be between <code>{svc['min_qty']:,}</code> and <code>{svc['max_qty']:,}</code>."],
                    ),
                )
                return

            _, charged, _ = calculate_order_pricing(
                float(svc["provider_rate"]),
                self.db.get_margin_percent(),
                qty,
                self.db.get_currency_multiplier(),
            )
            state["quantity"] = qty
            state["step"] = "order_confirm"
            user = self.db.get_user(user_id)
            await self.api.send_message(
                chat_id,
                premium_card(
                    emojis,
                    "star",
                    "Confirm Your Order",
                    [
                        f"<b>Service:</b> {escape(svc['name'])}",
                        f"<b>Link:</b> <code>{escape(state['link'])}</code>",
                        f"<b>Quantity:</b> <code>{qty:,}</code>",
                        f"<b>Total Payable:</b> <code>₹{charged:.2f}</code>",
                        f"<b>Wallet Balance:</b> <code>₹{float(user['balance']):.2f}</code>",
                        f"<b>Waiting Period:</b> <code>{escape(self.db.get_waiting_period())}</code>",
                    ],
                ),
                reply_markup=markup(
                    [
                        [
                            btn(f"Confirm & Pay ₹{charged:.2f}", callback_data="order_confirm", style="success", emojis=emojis, icon_key="check"),
                            btn("Cancel", callback_data="menu:home", style="danger", emojis=emojis, icon_key="cross"),
                        ]
                    ]
                ),
            )
            return

        # ---------- Admin State Inputs ----------
        if not self.is_admin(user_id):
            return

        if step == "admin_margin":
            self.states.pop(user_id, None)
            try:
                val = max(0.0, float(text.replace("%", "")))
            except ValueError:
                await self.api.send_message(chat_id, premium_card(emojis, "cross", "Invalid Number", ["Send a percentage such as <code>35</code>."]))
                return
            self.db.set_setting("margin_percent", str(round(val, 2)))
            await self.api.send_message(
                chat_id,
                premium_card(emojis, "check", "Margin Updated", [f"All SMMVault services now include a <code>+{val:.1f}%</code> profit margin."]),
                reply_markup=markup([[btn("Admin Panel", callback_data="admin:home", style="primary", emojis=emojis, icon_key="admin")]]),
            )
            return

        if step == "admin_wait":
            self.states.pop(user_id, None)
            self.db.set_setting("waiting_period", text[:60])
            await self.api.send_message(
                chat_id,
                premium_card(emojis, "check", "Waiting Period Updated", [f"New waiting label: <code>{escape(text[:60])}</code>"]),
                reply_markup=markup([[btn("Admin Panel", callback_data="admin:home", style="primary", emojis=emojis, icon_key="admin")]]),
            )
            return

        if step == "admin_mult":
            self.states.pop(user_id, None)
            try:
                val = max(0.01, float(text))
            except ValueError:
                await self.api.send_message(chat_id, premium_card(emojis, "cross", "Invalid Rate", ["Send a numeric multiplier such as <code>1</code> or <code>85</code>."]))
                return
            self.db.set_setting("currency_multiplier", str(round(val, 4)))
            await self.api.send_message(
                chat_id,
                premium_card(emojis, "check", "Currency Rate Updated", [f"Multiplier set to <code>{val}x</code>."]),
                reply_markup=markup([[btn("Admin Panel", callback_data="admin:home", style="primary", emojis=emojis, icon_key="admin")]]),
            )
            return

        if step == "admin_broadcast":
            self.states.pop(user_id, None)
            user_ids = self.db.list_all_user_ids()
            sent_count = 0
            broadcast_html = premium_card(emojis, "fire", f"{config.BOT_NAME} Announcement", [escape(text)])
            for uid in user_ids:
                try:
                    await self.api.send_message(uid, broadcast_html)
                    sent_count += 1
                    await asyncio.sleep(0.05)
                except Exception:
                    continue
            await self.api.send_message(
                chat_id,
                premium_card(emojis, "check", "Broadcast Delivered", [f"Delivered to <b>{sent_count}/{len(user_ids)}</b> users."]),
                reply_markup=markup([[btn("Admin Panel", callback_data="admin:home", style="primary", emojis=emojis, icon_key="admin")]]),
            )

    # ==========================================================
    # Main Long-Polling Loop
    # ==========================================================
    async def run(self) -> None:
        logger.info("Starting %s (Read-Only SMMVault + FamGateway UPI)...", config.BOT_NAME)
        offset = 0
        try:
            while True:
                try:
                    updates = await self.api.get_updates(offset=offset, timeout=25)
                    for upd in updates:
                        offset = max(offset, int(upd["update_id"]) + 1)
                        if "callback_query" in upd:
                            asyncio.create_task(self._safe_call(self.handle_callback(upd["callback_query"])))
                        elif "message" in upd:
                            asyncio.create_task(self._safe_call(self.handle_message(upd["message"])))
                except Exception as exc:
                    logger.error("Polling loop error: %s", exc)
                    await asyncio.sleep(3)
        finally:
            await self.api.close()

    async def _safe_call(self, coro: Any) -> None:
        try:
            await coro
        except Exception as exc:
            logger.exception("Handler error: %s", exc)


if __name__ == "__main__":
    asyncio.run(SMMResellerBot().run())
