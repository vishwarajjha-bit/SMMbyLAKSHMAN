import type { BotConfig, GeneratedFile } from '../types/bot';

export function buildHandlerPythonFiles(config: BotConfig): GeneratedFile[] {
  const adminHandlersPy = `"""Enterprise Categorized Admin Control Room Mixin for ${config.botName}.

Includes:
- Stop / Restart Bot Services (Maintenance Mode + Broadcast)
- Pending Manual Orders Fulfillment (Processing / Completed / Refund)
- Read-Only SMMVault Catalog Sync, Dynamic Margin %, Currency Multiplier & Waiting Period
- Split-Power Admin Manager (12 granular powers + Transfer Super Ownership)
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
from typing import Any

import config
from catalog_tree import get_app_meta, ordered_app_keys
from memory_backup import export_full_memory_json, restore_full_memory_json
from smm_sync import fetch_smmvault_services
from ui_theme import btn, build_numpad, esc_html, make_progress_bar, markup, premium_card, quote, tg_emoji

logger = logging.getLogger("smmvault_bot")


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
                f"Synced Services: <b>{stats['services']}</b> | Wait: <b>{esc_html(self.db.get_waiting_period())}</b>",
            ],
            footer="Tip: Send /update anytime to auto git-pull & restart the bot.",
        )

        rows: list[list[dict[str, Any]]] = []
        if self._can(user_id, "service_control"):
            if stopped:
                rows.append([btn("RESTART BOT SERVICES (GO LIVE)", callback_data="adm:svc_restart", style="success", emojis=emojis, icon_key="check")])
            else:
                rows.append([btn("STOP BOT SERVICES (MAINTENANCE)", callback_data="adm:svc_stop_menu", style="danger", emojis=emojis, icon_key="alert")])

        row1 = []
        if self._can(user_id, "orders") or self._can(user_id, "catalog"):
            row1.append(btn("Orders & Catalog", callback_data="adm:cat:orders", style="primary", emojis=emojis, icon_key="cart"))
        if self._can(user_id, "wallet") or self._can(user_id, "promos") or self._can(user_id, "referral"):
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
            ref_bonus = self.db.get_float("ref_bonus", config.DEFAULT_REFERRAL_COINS)
            vip_target = self.db.get_int("vip_ref_target", 10)
            vip_disc = self.db.get_float("vip_ref_discount_pct", 5.0)
            dep_target = self.db.get_float("vip_deposit_target", 1000.0)
            dep_disc = self.db.get_float("vip_deposit_discount_pct", 8.0)
            packs_txt = ", ".join(f"₹{p}" for p in self.db.get_deposit_packs())
            text = premium_card(
                emojis,
                "wallet",
                "Economy, Credits, UPI & Promos",
                [
                    f"Credit Rate: <b>₹100 = {self.db.fmt_coins(self.db.inr_to_coins(100))}</b> ({config.fmt_num(self.db.get_coins_per_inr())}/₹)",
                    f"Deposit Packs: <b>{packs_txt}</b>",
                    f"Today UPI Deposits: <b>₹{stats['deposits_today']:.2f}</b> ({stats['deposits_today_count']})",
                    f"All-Time UPI Deposits: <b>₹{stats['deposits_all']:.2f}</b> ({stats['deposits_all_count']})",
                    f"Users Wallet Total: <b>{self.db.fmt_coins(stats['wallets_total'])}</b> (~₹{stats['wallets_total_inr']:.2f})",
                    f"Pending UPI Requests: <b>{stats['pending_upi']}</b>",
                    f"Referral: <b>{ref_on}</b> ({self.db.fmt_coins(ref_bonus)}/ref | {vip_target} refs -> -{vip_disc:g}% OFF)",
                    f"Reseller Deposit Tier: <b>₹{config.fmt_num(dep_target)}</b> -> <b>-{dep_disc:g}% OFF</b>",
                    f"Welcome Gift: <b>{wel_on}</b> ({self.db.fmt_coins(self.db.get_float('welcome_bonus', 0.0))})",
                ],
            )
            if self._can(user_id, "wallet"):
                rows.append([btn("Credit Rate & Deposit Packs", callback_data="adm:coin_settings", style="success", emojis=emojis, icon_key="fire")])
                rows.append([
                    btn(f"Add / Cut {self.db.get_coin_name()}", callback_data="adm:credit_menu", style="success", emojis=emojis, icon_key="wallet"),
                    btn(f"Pending UPI ({stats['pending_upi']})", callback_data="adm:pending_upi", style="primary", emojis=emojis, icon_key="clock"),
                ])
                rows.append([btn("Detailed Revenue & Daily Report", callback_data="adm:stats", style="primary", emojis=emojis, icon_key="chart")])
            if self._can(user_id, "promos"):
                rows.append([btn("Promo / Gift Codes", callback_data="adm:promos", style="success", emojis=emojis, icon_key="gift")])
            if self._can(user_id, "referral"):
                rows.append([
                    btn("Referral & VIP Discounts", callback_data="adm:ref_settings", style="primary", emojis=emojis, icon_key="crown"),
                    btn("Welcome Gift Settings", callback_data="adm:welcome_settings", style="primary", emojis=emojis, icon_key="star"),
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
            intro_on = "ON" if self.db.get_int("start_intro_enabled", 1) == 1 else "OFF"
            text = premium_card(
                emojis,
                "star",
                "Broadcast & 3D Premium UI",
                [
                    f"Configured 3D Emoji Slots: <b>{len(emojis)}</b>",
                    f"First-Time /start Intro Effect: <b>{intro_on}</b>",
                ],
                footer="Send any custom emoji with /getemoji to extract its numeric ID.",
            )
            if self._can(user_id, "broadcast"):
                rows.append([btn("Targeted Broadcast", callback_data="adm:broadcast_menu", style="success", emojis=emojis, icon_key="fire")])
            if self._can(user_id, "emojis"):
                rows.append([btn("Edit 3D Custom Emojis", callback_data="adm:emojis:0", style="primary", emojis=emojis, icon_key="star")])
                rows.append([btn("First-Time /start Intro Settings", callback_data="adm:intro_menu", style="primary", emojis=emojis, icon_key="crown")])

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
            text = premium_card(
                emojis,
                "crown",
                "Super Owner & Security",
                [
                    f"Super Owner ID: <code>{self.db.get_super_owner_id()}</code>",
                    f"Total Configured Admins: <b>{len(admins)}</b>",
                ],
                footer="You can also send /update directly in DM to pull GitHub updates & auto-restart.",
            )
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

        # ---- Orders Queue & Status Actions ----
        if action == "orders" and self._can(user_id, "orders"):
            await self.api.answer_callback(cb_id)
            await self._show_pending_orders(chat_id, msg_id)
            return True

        if action == "ord" and len(parts) == 4 and self._can(user_id, "orders"):
            order_code, new_status = parts[2], parts[3]
            if new_status not in ("processing", "completed", "refunded"):
                await self.api.answer_callback(cb_id, "Invalid status.")
                return True
            order = self.db.update_order_status(order_code, new_status)
            if not order:
                await self.api.answer_callback(cb_id, "Order not found.", show_alert=True)
                return True
            await self.api.answer_callback(cb_id, f"Order {order_code} -> {new_status.upper()}")
            await self._notify_order_status(order, user_id)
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
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(emojis, "check", f"Refill Completed — #{order_code}", [f"Customer <code>{order['user_id']}</code> has been notified."]),
                markup([[btn("Admin Room", callback_data="adm:home", style="primary")]]),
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

        if action in ("pin_prompt", "hide_prompt") and self._can(user_id, "catalog"):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": f"adm_{action}"}
            is_pin = action == "pin_prompt"
            title = "Pin / Unpin Best Seller" if is_pin else "Hide / Unhide Service"
            desc = (
                "Send a numeric <b>Service ID</b> (e.g. <code>1042</code>) to toggle it in the <b>Best Sellers</b> menu."
                if is_pin
                else "Send a numeric <b>Service ID</b> (e.g. <code>1042</code>) to hide/unhide it from users."
            )
            await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "star", title, [desc]), markup([[btn("Cancel", callback_data="adm:pin_hide", style="danger")]]))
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
        if action == "coin_settings" and self._can(user_id, "wallet"):
            await self.api.answer_callback(cb_id)
            await self._show_coin_settings(chat_id, msg_id)
            return True

        if action == "toggle_fair_reval" and self._can(user_id, "wallet"):
            new_val = "0" if self.db.is_fair_revalue_enabled() else "1"
            self.db.set_setting("fair_revalue_wallets", new_val)
            await self.api.answer_callback(cb_id, f"Fair Wallet Auto-Revalue {'ENABLED' if new_val == '1' else 'DISABLED'}")
            await self._show_coin_settings(chat_id, msg_id)
            return True

        if action == "notify_reval" and self._can(user_id, "wallet"):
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

        if action == "set_coin_rate" and self._can(user_id, "wallet"):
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

        if action == "set_dep_packs" and self._can(user_id, "wallet"):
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

        if action == "set_coin_name" and self._can(user_id, "wallet"):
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

        # ---- Referral & Welcome Gift Settings ----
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

        if action in ("ref_bonus", "ref_vip", "ref_disc", "dep_target", "dep_disc") and self._can(user_id, "referral"):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": f"adm_{action}"}
            cn = self.db.get_coin_name()
            prompts = {
                "ref_bonus": (f"Set {cn} Per Verified Referral", f"Send exact <b>{cn}</b> rewarded per verified referral — decimals supported!\\nExamples: <code>25</code>, <code>50</code>, <code>100</code>, <code>130</code>"),
                "ref_vip": ("Set VIP Referral Limit", "How many verified referrals unlock the VIP Referral Discount?\\nExample: <code>10</code>"),
                "ref_disc": ("Set VIP Referral Discount %", "Enter automatic order discount % unlocked once a user hits the VIP Referral Limit (0 to 50).\\nExample: <code>5</code> for 5% OFF."),
                "dep_target": ("Set Reseller Deposit Target ₹", "Total UPI deposits (₹) needed to unlock the Reseller Deposit Discount.\\nExample: <code>1000</code>"),
                "dep_disc": ("Set Reseller Deposit Discount %", "Enter automatic order discount % unlocked at the Reseller Deposit Target (0 to 50).\\nExample: <code>8</code> for 8% OFF."),
            }
            title, lbl = prompts[action]
            await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "crown", title, [lbl]), markup([[btn("Cancel", callback_data="adm:ref_settings", style="danger")]]))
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
                "\\n".join(lines).encode("utf-8"),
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
                    "Make sure this bot is an <b>Admin</b> in the Channel/Group first!",
                    "Then either:",
                    "1. <b>Forward a message</b> from the channel here, OR",
                    "2. Send <code>@username</code>, OR",
                    "3. Send <code>-1001234567890 https://t.me/+inviteLink</code>",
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
            await self.api.answer_callback(cb_id)
            await self._show_emoji_editor(chat_id, msg_id, int(parts[2]))
            return True

        if action == "emoji_set" and len(parts) >= 3 and self._can(user_id, "emojis"):
            slot = parts[2]
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_emoji_set", "slot": slot}
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(
                    emojis,
                    "star",
                    f"Set 3D Emoji: {slot}",
                    [
                        "Send a <b>Telegram Premium Custom Emoji</b> directly in chat, OR paste its numeric <code>custom_emoji_id</code>.",
                        "Send <code>clear</code> to reset this slot to standard emoji.",
                    ],
                ),
                markup([[btn("Cancel", callback_data="adm:emojis:0", style="danger")]]),
            )
            return True

        if action == "emoji_reset_all" and self._can(user_id, "emojis"):
            self.db.set_setting("emojis_json", json.dumps({k: list(v) for k, v in config.DEFAULT_EMOJIS.items()}))
            await self.api.answer_callback(cb_id, "Reset all emoji slots to default.")
            await self._show_emoji_editor(chat_id, msg_id, 0)
            return True

        if action == "intro_menu" and self._can(user_id, "emojis"):
            await self.api.answer_callback(cb_id)
            await self._show_intro_menu(chat_id, msg_id)
            return True

        if action == "intro_toggle" and self._can(user_id, "emojis"):
            cur = self.db.get_int("start_intro_enabled", 1)
            self.db.set_setting("start_intro_enabled", "0" if cur == 1 else "1")
            await self.api.answer_callback(cb_id, "Toggled /start intro effect.")
            await self._show_intro_menu(chat_id, msg_id)
            return True

        if action == "intro_set" and self._can(user_id, "emojis"):
            await self.api.answer_callback(cb_id)
            self.states[user_id] = {"step": "adm_intro_set"}
            await self._send_or_edit(
                chat_id,
                msg_id,
                premium_card(emojis, "crown", "Set /start Intro Effect", ["Send a <b>Sticker</b> or a <b>Custom Animated Emoji</b> to play for 2s on a user's first /start."]),
                markup([[btn("Cancel", callback_data="adm:intro_menu", style="danger")]]),
            )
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
                premium_card(emojis, "star", "Upload Receipt Brand Logo", ["Send a square Photo now. It will be cropped into a crisp circle on every PNG/PDF payment receipt."]),
                markup([[btn("Cancel", callback_data="adm:logo_menu", style="danger")]]),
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
                for tbl in ("users", "fsub_targets", "promo_codes", "promo_claims", "deposits", "orders"):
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

        if step in ("adm_pin_prompt", "adm_hide_prompt"):
            if not text.isdigit():
                await self.api.send_message(chat_id, quote("Send a valid numeric Service ID (e.g. <code>1042</code>)."))
                return True
            sid = int(text)
            svc = self.db.get_service(sid)
            if not svc:
                await self.api.send_message(chat_id, quote(f"Service <code>#{sid}</code> not found in synced catalog."))
                return True
            self.states.pop(user_id, None)
            if step == "adm_pin_prompt":
                added = self.db.toggle_pinned_service(sid)
                await self.send_log("#BEST_SELLER_UPDATED", "star", self.db.get_user(user_id), [("Service", f"#{sid} {svc['name'][:40]}"), ("Action", "Pinned" if added else "Unpinned")])
            else:
                hidden = self.db.toggle_hidden_service(sid)
                await self.send_log("#SERVICE_VISIBILITY", "alert", self.db.get_user(user_id), [("Service", f"#{sid} {svc['name'][:40]}"), ("Action", "Hidden" if hidden else "Unhidden")])
            await self._show_pin_hide_menu(chat_id, None)
            return True

        if step in ("adm_ref_bonus", "adm_ref_vip", "adm_ref_disc", "adm_dep_target", "adm_dep_disc", "adm_welcome_amt"):
            try:
                val = round(float(text), 4)
                assert val >= 0
            except Exception:
                await self.api.send_message(chat_id, quote("Enter a valid non-negative number (e.g. <code>0.3</code> or <code>5</code>)."))
                return True
            if step in ("adm_ref_disc", "adm_dep_disc") and val > 50:
                await self.api.send_message(chat_id, quote("Discount percentage must be between <code>0</code> and <code>50</code>."))
                return True
            self.states.pop(user_id, None)
            if step == "adm_ref_bonus":
                self.db.set_setting("ref_bonus", round(val, 2))
                await self.send_log("#REF_BONUS_UPDATED", "crown", self.db.get_user(user_id), [("Per Referral", self.db.fmt_coins(round(val, 2)))])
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
                    title = str(info.get("title") or chat_ident)
                    target_type = "group" if info.get("type") in ("group", "supergroup") else "channel"
                    if info.get("username"):
                        invite_url = invite_url or f"https://t.me/{info['username']}"
                    else:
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
            self.states.pop(user_id, None)
            if text.lower() == "clear":
                self.db.set_emoji_id(slot, "")
            else:
                custom_id = ""
                for ent in message.get("entities", []):
                    if ent.get("type") == "custom_emoji" and ent.get("custom_emoji_id"):
                        custom_id = str(ent["custom_emoji_id"])
                        break
                if not custom_id and text.isdigit():
                    custom_id = text
                if not custom_id:
                    await self.api.send_message(chat_id, quote("No custom emoji ID detected. Send a Premium Emoji or numeric ID."))
                    return True
                self.db.set_emoji_id(slot, custom_id)
            await self._show_emoji_editor(chat_id, None, 0)
            return True

        if step == "adm_intro_set":
            self.states.pop(user_id, None)
            if message.get("sticker"):
                self.db.set_setting("start_intro_sticker_id", message["sticker"]["file_id"])
                self.db.set_setting("start_intro_emoji", "")
            else:
                cid = ""
                for ent in message.get("entities", []):
                    if ent.get("type") == "custom_emoji" and ent.get("custom_emoji_id"):
                        cid = str(ent["custom_emoji_id"])
                        break
                if cid:
                    self.db.set_setting("start_intro_emoji", f'<tg-emoji emoji-id="{cid}">✨</tg-emoji>')
                    self.db.set_setting("start_intro_sticker_id", "")
                elif text:
                    self.db.set_setting("start_intro_emoji", esc_html(text[:8]))
                    self.db.set_setting("start_intro_sticker_id", "")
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
                    f"Telegram does not let bots look up <b>{esc_html(text)}</b> until they press <code>/start</code> once.\\n\\n"
                    "Do any ONE of these instead:\\n"
                    "• Ask them to send <code>/start</code> to this bot once, then send their @username again\\n"
                    "• <b>Forward any message</b> from them here (or share their Contact)\\n"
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

    async def _show_pending_orders(self, chat_id: int, msg_id: int | None) -> None:
        emojis = self.db.get_emojis()
        orders = self.db.list_pending_orders(6)
        if not orders:
            text = premium_card(emojis, "check", "Pending Manual Queue", ["All manual orders are cleared!"])
            await self._send_or_edit(chat_id, msg_id, text, markup([[btn("Back", callback_data="adm:cat:orders", style="primary")]]))
            return
        lines: list[str] = []
        rows: list[list[dict[str, Any]]] = []
        for o in orders:
            o_coins = float(o.get("charged_coins") or self.db.inr_to_coins(float(o["charged_amount"])))
            lines.append(
                f"<b>#{o['order_code']}</b> [{o['status'].upper()}] | Svc <code>#{o['service_id']}</code>\\n"
                f"{esc_html(o['service_name'][:48])}\\n"
                f"Qty: <b>{o['quantity']:,}</b> | Paid: <b>{self.db.fmt_coins(o_coins)}</b> (₹{o['charged_amount']:.2f}) | Profit: <b>₹{o['profit']:.2f}</b>\\n"
                f"Link: <code>{esc_html(o['link'])}</code>"
            )
            rows.append([
                btn(f"{o['order_code']} Process", callback_data=f"adm:ord:{o['order_code']}:processing", style="primary", emojis=emojis, icon_key="clock"),
                btn("Done", callback_data=f"adm:ord:{o['order_code']}:completed", style="success", emojis=emojis, icon_key="check"),
                btn("Refund", callback_data=f"adm:ord:{o['order_code']}:refunded", style="danger", emojis=emojis, icon_key="cross"),
            ])
        rows.append([btn("Back", callback_data="adm:cat:orders", style="danger")])
        await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "clock", f"Pending Orders ({len(orders)})", ["\\n\\n".join(lines)]), markup(rows))

    async def _notify_order_status(self, order: dict[str, Any], admin_id: int) -> None:
        emojis = self.db.get_emojis()
        st = order["status"]
        tag = f"#ORDER_{st.upper()}"
        o_coins = float(order.get("charged_coins") or self.db.inr_to_coins(float(order["charged_amount"])))
        await self.send_log(
            tag,
            "check" if st == "completed" else ("cross" if st == "refunded" else "clock"),
            self.db.get_user(admin_id),
            [
                ("Order Code", order["order_code"]),
                ("Customer ID", str(order["user_id"])),
                ("Service", f"#{order['service_id']} {order['service_name'][:45]}"),
                ("Qty / Paid", f"{order['quantity']:,} / {self.db.fmt_coins(o_coins)} (₹{order['charged_amount']:.2f})"),
            ],
        )
        if st == "processing":
            msg = premium_card(emojis, "bolt", f"Order #{order['order_code']} Processing", [f"Service: <b>{esc_html(order['service_name'])}</b>", f"Quantity: <b>{order['quantity']:,}</b>", "Your order is now actively being fulfilled by our team."])
        elif st == "completed":
            msg = premium_card(emojis, "check", f"Order #{order['order_code']} Completed!", [f"Service: <b>{esc_html(order['service_name'])}</b>", f"Quantity: <b>{order['quantity']:,}</b>", "Delivery is complete. Thank you for ordering with us!"])
        else:
            bal = self.db.get_user(int(order["user_id"]))["balance"]
            ref_coins = float(order.get("refunded_coins") or o_coins)
            msg = premium_card(
                emojis,
                "cross",
                f"Order #{order['order_code']} Refunded",
                [
                    f"Refunded: <b>+{self.db.fmt_coins(ref_coins)}</b> (₹{order['charged_amount']:.2f} fair value at current rate).",
                    f"Updated Balance: <b>{self.db.fmt_coins(bal)}</b>",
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
            "<b>Live Deposit Pack List:</b>",
        ]
        for p in packs:
            lines.append(f"• ₹{p:,} → <b>{self.db.fmt_coins(self.db.inr_to_coins(p))}</b>")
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

    async def _show_promos_menu(self, chat_id: int, msg_id: int | None, notice: str = "") -> None:
        emojis = self.db.get_emojis()
        promos = self.db.list_promos(8)
        lines = [f"<b>{esc_html(notice)}</b>"] if notice else []
        rows: list[list[dict[str, Any]]] = [[btn("Create New Promo Code", callback_data="adm:promo_new", style="success", emojis=emojis, icon_key="gift")]]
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
        await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "gift", "Promo / Gift Codes", lines), markup(rows))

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
        hidden = self.db.get_hidden_services()
        pin_txt = ", ".join(f"#{i}" for i in pinned) if pinned else "None (auto-picks top services)"
        hid_txt = ", ".join(f"#{i}" for i in hidden) if hidden else "None"
        text = premium_card(
            emojis,
            "star",
            "Best Sellers & Hidden Services",
            [
                f"Pinned Best Sellers ({len(pinned)}): <code>{pin_txt}</code>",
                f"Hidden Services ({len(hidden)}): <code>{hid_txt}</code>",
            ],
            footer="Pinned services show at the top of Best Sellers. Hidden services are invisible to customers.",
        )
        kb = markup([
            [btn("Pin / Unpin Service ID", callback_data="adm:pin_prompt", style="success", emojis=emojis, icon_key="fire")],
            [btn("Hide / Unhide Service ID", callback_data="adm:hide_prompt", style="danger", emojis=emojis, icon_key="alert")],
            [btn("Back", callback_data="adm:cat:orders", style="primary")],
        ])
        await self._send_or_edit(chat_id, msg_id, text, kb)

    async def _show_ref_settings(self, chat_id: int, msg_id: int | None) -> None:
        emojis = self.db.get_emojis()
        on = self.db.get_int("referral_enabled", 1) == 1
        ref_bonus = self.db.get_float("ref_bonus", config.DEFAULT_REFERRAL_COINS)
        vip_target = self.db.get_int("vip_ref_target", 10)
        vip_disc = self.db.get_float("vip_ref_discount_pct", 5.0)
        dep_target = self.db.get_float("vip_deposit_target", 1000.0)
        dep_disc = self.db.get_float("vip_deposit_discount_pct", 8.0)
        cn = self.db.get_coin_name()
        text = premium_card(
            emojis,
            "crown",
            "Referral Rewards & Auto VIP Discounts",
            [
                f"Referral System: <b>{'ENABLED' if on else 'DISABLED'}</b>",
                f"Reward per Verified Referral: <b>{self.db.fmt_coins(ref_bonus)}</b>",
                f"VIP Referral Limit: <b>{vip_target} Referrals</b> -> Unlocks <b>-{vip_disc:g}% OFF</b>",
                f"Reseller Deposit Tier: <b>₹{config.fmt_num(dep_target)}</b> UPI -> Unlocks <b>-{dep_disc:g}% OFF</b>",
            ],
            footer="Users automatically receive the highest discount tier they unlock on all SMM packages!",
        )
        kb = markup([
            [btn("Disable Referral" if on else "Enable Referral", callback_data="adm:ref_toggle", style="danger" if on else "success")],
            [
                btn(f"Set {cn} Per Ref", callback_data="adm:ref_bonus", style="success", emojis=emojis, icon_key="wallet"),
                btn("Set VIP Ref Limit", callback_data="adm:ref_vip", style="primary", emojis=emojis, icon_key="crown"),
            ],
            [btn(f"Set VIP Ref Discount ({vip_disc:g}%)", callback_data="adm:ref_disc", style="primary", emojis=emojis, icon_key="fire")],
            [
                btn("Deposit Target ₹", callback_data="adm:dep_target", style="primary", emojis=emojis, icon_key="chart"),
                btn(f"Deposit Disc ({dep_disc:g}%)", callback_data="adm:dep_disc", style="primary", emojis=emojis, icon_key="star"),
            ],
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
        keys = list(emojis.keys())
        per_page = 8
        total_pages = max(1, (len(keys) + per_page - 1) // per_page)
        page = max(0, min(page, total_pages - 1))
        chunk = keys[page * per_page : (page + 1) * per_page]
        lines = [f"• <b>{k}</b>: {tg_emoji(emojis, k)} <code>{emojis[k][0] or 'fallback'}</code>" for k in chunk]
        rows: list[list[dict[str, Any]]] = []
        for i in range(0, len(chunk), 2):
            row = [btn(f"Edit {chunk[i]}", callback_data=f"adm:emoji_set:{chunk[i]}", style="primary", emojis=emojis, icon_key=chunk[i])]
            if i + 1 < len(chunk):
                row.append(btn(f"Edit {chunk[i+1]}", callback_data=f"adm:emoji_set:{chunk[i+1]}", style="primary", emojis=emojis, icon_key=chunk[i+1]))
            rows.append(row)
        nav = []
        if page > 0:
            nav.append(btn("Prev", callback_data=f"adm:emojis:{page - 1}", style="primary"))
        if page + 1 < total_pages:
            nav.append(btn("Next", callback_data=f"adm:emojis:{page + 1}", style="primary"))
        if nav:
            rows.append(nav)
        rows.append([
            btn("Reset All Defaults", callback_data="adm:emoji_reset_all", style="danger"),
            btn("Back", callback_data="adm:cat:ui", style="danger"),
        ])
        await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "star", f"3D Custom Emoji Editor ({page + 1}/{total_pages})", lines), markup(rows))

    async def _show_intro_menu(self, chat_id: int, msg_id: int | None) -> None:
        emojis = self.db.get_emojis()
        on = self.db.get_int("start_intro_enabled", 1) == 1
        st_id = self.db.get_setting("start_intro_sticker_id", "")
        em = self.db.get_setting("start_intro_emoji", "")
        cur_txt = "Custom Sticker" if st_id else (em or "Not Set")
        text = premium_card(emojis, "crown", "First-Time /start Intro Effect", [f"Status: <b>{'ENABLED' if on else 'DISABLED'}</b>", f"Active Media: {cur_txt}"])
        kb = markup([
            [btn("Disable Intro" if on else "Enable Intro", callback_data="adm:intro_toggle", style="danger" if on else "success")],
            [btn("Set Custom Emoji / Sticker", callback_data="adm:intro_set", style="primary", emojis=emojis, icon_key="star")],
            [btn("Back", callback_data="adm:cat:ui", style="danger")],
        ])
        await self._send_or_edit(chat_id, msg_id, text, kb)

    async def _show_logo_menu(self, chat_id: int, msg_id: int | None) -> None:
        emojis = self.db.get_emojis()
        on = self.db.get_int("brand_logo_enabled", 1) == 1
        exists = os.path.exists(config.BRAND_LOGO_PATH)
        text = premium_card(emojis, "star", "Receipt Brand Logo", [f"Logo Uploaded: <b>{'YES' if exists else 'NO'}</b>", f"Show on Receipts: <b>{'ON' if on else 'OFF'}</b>"])
        kb = markup([
            [btn("Upload / Replace Logo", callback_data="adm:logo_upload", style="success", emojis=emojis, icon_key="star")],
            [btn("Disable Logo" if on else "Enable Logo", callback_data="adm:logo_toggle", style="danger" if on else "primary")],
            [btn("Back", callback_data="adm:cat:logs", style="danger")],
        ])
        await self._send_or_edit(chat_id, msg_id, text, kb)

    async def _show_admins_manager(self, chat_id: int, msg_id: int | None) -> None:
        emojis = self.db.get_emojis()
        owner_id = self.db.get_super_owner_id()
        admins = self.db.list_admins()
        lines = [f"• <code>{owner_id}</code> — <b>SUPER OWNER</b> (All 12 Powers)"]
        rows: list[list[dict[str, Any]]] = [[btn("Add New Admin", callback_data="adm:admin_add", style="success", emojis=emojis, icon_key="admin")]]
        for a in admins:
            aid = int(a["user_id"])
            if aid == owner_id:
                continue
            p_cnt = len(self.db.get_admin_powers(aid))
            lines.append(f"• <code>{aid}</code> — <b>{p_cnt}/12 Powers</b>")
            rows.append([
                btn(f"Edit {aid} ({p_cnt}p)", callback_data=f"adm:admin_edit:{aid}", style="primary", emojis=emojis, icon_key="admin"),
                btn("Remove", callback_data=f"adm:admin_del:{aid}", style="danger", emojis=emojis, icon_key="cross"),
            ])
        rows.append([btn("Back", callback_data="adm:cat:owner", style="danger")])
        await self._send_or_edit(chat_id, msg_id, premium_card(emojis, "admin", "Manage Admins & Split Powers", lines), markup(rows))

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
`;

  const botPy = `"""Main Enterprise Telegram SMM Reseller Bot runner for ${config.botName}.

Features:
- Dynamic Coins/Credits Economy (Default: ₹100 = 13,000 Coins, Admin-editable rate, packs & currency label)
- Live Margin + Live Credit Rate Dynamic Order Pricing (auto-adjusts instantly when Admin edits rate or margin)
- App-First 3-Level Service Browser (Telegram / Instagram / YouTube / Facebook / TikTok / WhatsApp / X / Snapchat -> Sub-Services -> Packages)
- Strictly Read-Only SMMVault catalog sync (action=services ONLY — ZERO automated order execution)
- FamGateway Zero-Fee Automated UPI with Local PNG QR, Live Animated Payment Detection Progress Bar & Official PNG + A4 PDF Verified Receipts
- Bot DM /update Self-Updater (git pull + pip install + syntax check + safe anti-loop restart via os.execv)
- Full Action Log Channel, Dedicated Auto-Backup Channel, Full Memory Export/Revive (.json)
- Split-Power Admin Control Room, Force-Subscribe Gate, Promo Codes, Coins Referral + VIP Progress & Support Tickets
- Telegram Bot API 9.4 Colored Buttons + 3D Animated Custom Emojis + Premium HTML Quoted Replies
"""

from __future__ import annotations

import asyncio
import logging
import math
import os
import sys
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
        self._last_offset: int = self.db.get_int("last_update_id", 0)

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
            lines = [
                f"Bonus Earned: <b>+{self.db.fmt_coins(ref_info['bonus'])}</b>",
                f"Updated Wallet: <b>{self.db.fmt_coins(ref_info['new_balance'])}</b>",
                f"VIP Progress: <code>{bar}</code> <b>{pct}%</b> ({ref_info['referrals']}/{vip_goal})",
            ]
            if ref_info.get("just_unlocked_vip") and float(ref_info.get("vip_discount_pct", 0.0)) > 0:
                lines.append(
                    f"{tg_emoji(emojis, 'fire')} <b>VIP DISCOUNT UNLOCKED!</b> You now get <b>-{ref_info['vip_discount_pct']:g}% OFF</b> automatically on every order!"
                )
            try:
                await self.api.send_message(rid, premium_card(emojis, "crown", "Referral Reward Credited!", lines))
            except Exception:
                pass

    # ==================== MAIN MENU, BEST SELLERS, HELP & PROFILE ====================
    async def show_main_menu(
        self,
        chat_id: int,
        user_id: int,
        message_id: int | None = None,
        with_splash: bool = False,
    ) -> None:
        emojis = self.db.get_emojis()
        user = self.db.get_user(user_id)
        disc = self.db.get_user_discount_info(user)
        svc_count = self.db.count_services()
        wait_txt = self.db.get_waiting_period()
        cn = self.db.get_coin_name()
        coins_100 = self.db.inr_to_coins(100)

        lines = [
            f"Welcome, <b>{esc_html(user['full_name'])}</b>!",
            f"{tg_emoji(emojis, 'wallet')} Wallet Balance: <b>{self.db.fmt_coins(user['balance'])}</b>",
            f"{tg_emoji(emojis, 'star')} Live Rate: <b>₹100 = {self.db.fmt_coins(coins_100)}</b>",
            f"{tg_emoji(emojis, 'cart')} Live Services: <b>{svc_count}</b> across all social apps",
            f"{tg_emoji(emojis, 'clock')} Fulfillment Window: <b>{esc_html(wait_txt)}</b>",
            f"{tg_emoji(emojis, 'bolt')} Zero-Fee UPI + Instant PNG/PDF Invoice",
        ]
        if disc["discount_pct"] > 0:
            lines.append(f"{tg_emoji(emojis, 'crown')} Active Tier: <b>{esc_html(disc['tier_label'])} (-{disc['discount_pct']:g}% OFF)</b>")

        text = premium_card(
            emojis,
            "crown",
            f"{config.BOT_NAME} — Premium SMM Panel",
            lines,
            footer=f"Tap Order Services to pick your Social App, or Add {cn} (UPI) to top up your wallet.",
        )

        rows: list[list[dict[str, Any]]] = [
            [
                btn("Order Services", callback_data="menu:apps", style="primary", emojis=emojis, icon_key="cart"),
                btn("Best Sellers", callback_data="menu:bestsellers", style="success", emojis=emojis, icon_key="fire"),
            ],
            [
                btn(f"Add {cn} (UPI)", callback_data="menu:deposit", style="success", emojis=emojis, icon_key="wallet"),
                btn("My Orders", callback_data="menu:orders", style="primary", emojis=emojis, icon_key="clock"),
            ],
            [
                btn("My Profile & VIP", callback_data="menu:profile", style="primary", emojis=emojis, icon_key="user"),
                btn("Search Service", callback_data="menu:search", style="primary", emojis=emojis, icon_key="bolt"),
            ],
            [
                btn("Redeem Code", callback_data="menu:redeem", style="success", emojis=emojis, icon_key="gift"),
                btn("Top Referrers", callback_data="menu:leaders", style="primary", emojis=emojis, icon_key="crown"),
            ],
            [
                btn("Help & Guide", callback_data="menu:help", style="primary", emojis=emojis, icon_key="star"),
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
            lines.append(f"• <b>#{svc['service_id']}</b> — {config.fmt_coins(rate_coins)} {esc_html(cn)}/1K{refill_txt}\\n  {esc_html(svc['name'][:54])}")
            rows.append([
                btn(
                    f"#{svc['service_id']} • {config.fmt_coins(rate_coins)} {cn}/1K — {svc['name'][:22]}",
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
        ref_bonus = self.db.get_float("ref_bonus", config.DEFAULT_REFERRAL_COINS)
        wait_txt = self.db.get_waiting_period()
        owner_u = self.db.get_owner_username()

        if section == "upi":
            text = premium_card(
                emojis,
                "wallet",
                f"Guide: Buy {cn} via Zero-Fee UPI",
                [
                    f"{tg_emoji(emojis, 'star')} <b>Live Exchange Rate:</b> <b>₹100 = {self.db.fmt_coins(coins_100)}</b> (calculated automatically on every pack).",
                    f"{tg_emoji(emojis, 'bolt')} <b>Step 1:</b> Tap <b>Add {esc_html(cn)} (UPI)</b> and pick any pack from the list or enter a custom ₹ amount (Min ₹{config.MIN_DEPOSIT_INR:g}).",
                    f"{tg_emoji(emojis, 'fire')} <b>Step 2:</b> Scan the crisp QR in GPay, PhonePe, Paytm, or BHIM — or tap the green Checkout button.",
                    f"{tg_emoji(emojis, 'clock')} <b>Step 3:</b> Watch the live animated progress bar detect your settlement automatically (0% gateway fee).",
                    f"{tg_emoji(emojis, 'check')} <b>Step 4:</b> {esc_html(cn)} credit instantly along with your official <b>PNG Receipt + A4 PDF Invoice</b>.",
                ],
                footer="Need help with a pending UTR? Tap Contact Support and share your Order ID.",
            )
        elif section == "order":
            text = premium_card(
                emojis,
                "cart",
                "Guide: How to Place & Re-Order",
                [
                    f"{tg_emoji(emojis, 'star')} <b>Step 1:</b> Open <b>Order Services</b> (or <b>Best Sellers</b>) and pick your Social App -> Sub-Service -> Package.",
                    f"{tg_emoji(emojis, 'bolt')} <b>Step 2:</b> Send the exact public post/channel/profile link or <code>@username</code> (keep account Public!).",
                    f"{tg_emoji(emojis, 'chart')} <b>Step 3:</b> Enter Quantity within the Min–Max limits — total {esc_html(cn)} is computed live from our current rate & margin.",
                    f"{tg_emoji(emojis, 'clock')} <b>Fulfillment:</b> Orders are fulfilled within <b>{esc_html(wait_txt)}</b> with live status alerts.",
                    f"{tg_emoji(emojis, 'fire')} <b>1-Tap Re-Order:</b> Inside <b>My Orders</b>, tap <b>Re-Order</b> on any past order to repeat it in 2 seconds!",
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
                "Guide: Refer & Earn + VIP Auto-Discounts",
                [
                    f"{tg_emoji(emojis, 'gift')} <b>Per-Referral Reward:</b> Earn <b>+{self.db.fmt_coins(ref_bonus)}</b> for every verified friend who joins via your invite link.",
                    f"{tg_emoji(emojis, 'crown')} <b>VIP Referral Tier:</b> Hit <b>{disc['ref_target']} Referrals</b> to automatically unlock <b>-{disc['ref_disc']:g}% OFF</b> on EVERY order!",
                    f"{tg_emoji(emojis, 'wallet')} <b>Reseller Deposit Tier:</b> Reach <b>₹{config.fmt_num(disc['dep_target'])}</b> total UPI deposits to unlock <b>-{disc['dep_disc']:g}% OFF</b> forever!",
                    f"{tg_emoji(emojis, 'check')} <b>Your Current Tier:</b> <b>{esc_html(disc['tier_label'])}</b> ({tier_status_txt})",
                ],
                footer=f"Discounts apply automatically on every {cn} catalog price & checkout!",
            )
        elif section == "refill":
            text = premium_card(
                emojis,
                "check",
                "Guide: Refill & Refund Policy",
                [
                    f"{tg_emoji(emojis, 'bolt')} <b>1-Tap Refill:</b> If a completed package has <b>Refill Support: Yes</b> and drops occur, open <b>My Orders</b> and tap <b>Refill #Order</b>.",
                    f"{tg_emoji(emojis, 'clock')} <b>Instant Team Alert:</b> Our fulfillment team receives your exact Service ID & Link and initiates refill promptly.",
                    f"{tg_emoji(emojis, 'wallet')} <b>Instant {esc_html(cn)} Refund:</b> If any order cannot be fulfilled (private/invalid link), 100% of the deducted {esc_html(cn)} are refunded right back to your wallet.",
                    f"{tg_emoji(emojis, 'support')} <b>Direct Escalation:</b> Reach @{esc_html(owner_u)} anytime via Contact Support.",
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
                    f"{tg_emoji(emojis, 'wallet')} <b>Live Rate:</b> <b>₹100 = {self.db.fmt_coins(coins_100)}</b> (0% UPI gateway fee).",
                    f"{tg_emoji(emojis, 'bolt')} <b>Fast Setup:</b> Buy {esc_html(cn)} -> Pick App & Package -> Paste Link -> Relax.",
                    f"{tg_emoji(emojis, 'gift')} <b>Earn Free {esc_html(cn)}:</b> Get <b>+{self.db.fmt_coins(ref_bonus)}/ref</b> + unlock up to <b>-{max(disc['ref_disc'], disc['dep_disc']):g}% OFF</b> VIP discounts.",
                    f"{tg_emoji(emojis, 'support')} <b>Official Desk:</b> @{esc_html(owner_u)}",
                ],
                footer="Tap any guide topic below for detailed step-by-step instructions:",
            )

        rows: list[list[dict[str, Any]]] = [
            [
                btn(f"Buy {cn} (UPI)", callback_data="help:upi", style="success" if section == "upi" else "primary", emojis=emojis, icon_key="wallet"),
                btn("How to Order", callback_data="help:order", style="success" if section == "order" else "primary", emojis=emojis, icon_key="cart"),
            ],
            [
                btn("Refer & VIP Discounts", callback_data="help:vip", style="success" if section == "vip" else "primary", emojis=emojis, icon_key="crown"),
                btn("Refill & Refunds", callback_data="help:refill", style="success" if section == "refill" else "primary", emojis=emojis, icon_key="check"),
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
        ref_bonus = self.db.get_float("ref_bonus", config.DEFAULT_REFERRAL_COINS)
        disc_badge = f" (-{disc['discount_pct']:g}% OFF Active)" if disc["discount_pct"] > 0 else ""

        text = premium_card(
            emojis,
            "user",
            "My Profile & VIP Card",
            [
                f"Name: <b>{esc_html(u['full_name'])}</b> (<code>{user_id}</code>)",
                f"Active Tier: <b>{esc_html(disc['tier_label'])}{disc_badge}</b>",
                f"Wallet Balance: <b>{self.db.fmt_coins(u['balance'])}</b>",
                f"Total Deposited: <b>₹{u['total_paid_inr']:.2f}</b> | Spent: <b>{self.db.fmt_coins(u['total_spent'])}</b>",
                f"Total Orders: <b>{u['orders_count']}</b>",
                f"VIP Ref Tier (-{disc['ref_disc']:g}%): <code>{ref_bar}</code> <b>{ref_pct}%</b> ({u['referrals']}/{disc['ref_target']})",
                f"Reseller Tier (-{disc['dep_disc']:g}%): <code>{dep_bar}</code> <b>{dep_pct}%</b> (₹{u['total_paid_inr']:.0f}/₹{config.fmt_num(disc['dep_target'])})",
                f"Invite Link (Earn +{self.db.fmt_coins(ref_bonus)}/ref):\\n<code>{ref_link}</code>",
            ],
        )
        kb = markup([
            [btn(f"Add {cn} (UPI)", callback_data="menu:deposit", style="success", emojis=emojis, icon_key="wallet")],
            [btn("VIP & Referral Guide", callback_data="help:vip", style="primary", emojis=emojis, icon_key="crown")],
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
            lines.append(f"• <b>#{svc['service_id']}</b> — {config.fmt_coins(rate_coins)} {esc_html(cn)}/1K{refill_txt}\\n  {esc_html(svc['name'][:58])}")
            rows.append([
                btn(
                    f"#{svc['service_id']} • {config.fmt_coins(rate_coins)} {cn}/1K — {svc['name'][:22]}",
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
        if disc["discount_pct"] > 0:
            lines.insert(3, f"VIP Discount: <b>-{disc['discount_pct']:g}% OFF ({esc_html(disc['tier_label'])})</b>")
        text = premium_card(emojis, "fire", f"Service #{svc['service_id']}", lines)
        kb = markup([
            [btn("Place Order Now", callback_data=f"buy:{svc['service_id']}", style="success", emojis=emojis, icon_key="check")],
            [
                btn("Back to Packages", callback_data=f"sub:{app_key}:{sub_key}:0", style="primary", emojis=emojis, icon_key="cart"),
                btn("Main Menu", callback_data="menu:home", style="danger", emojis=emojis, icon_key="crown"),
            ],
        ])
        await self._send_or_edit(chat_id, message_id, text, kb)

    # ==================== ENTERPRISE FAMGATEWAY UPI + COINS PACK LIST + PNG/PDF RECEIPT ====================
    async def show_deposit_menu(self, chat_id: int, user_id: int, message_id: int | None = None) -> None:
        emojis = self.db.get_emojis()
        bal = self.db.get_user(user_id)["balance"]
        cn = self.db.get_coin_name()
        packs = self.db.get_deposit_packs()
        coins_100 = self.db.inr_to_coins(100)

        rows: list[list[dict[str, Any]]] = []
        pack_lines: list[str] = [
            f"Current Balance: <b>{self.db.fmt_coins(bal)}</b>",
            f"Live Exchange Rate: <b>₹100 = {self.db.fmt_coins(coins_100)}</b>",
            f"Minimum Deposit: <b>₹{config.MIN_DEPOSIT_INR:g}</b> (0% UPI Fee)",
            "Choose a pack below for instant credit + official PNG & PDF invoice:",
        ]
        for amt in packs:
            pack_coins = self.db.inr_to_coins(amt)
            rows.append([
                btn(
                    f"₹{config.fmt_num(amt)}  ->  {config.fmt_coins(pack_coins)} {cn}",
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

    async def start_upi_payment(self, chat_id: int, user_id: int, amount: float, message_id: int | None = None) -> None:
        emojis = self.db.get_emojis()
        if amount < config.MIN_DEPOSIT_INR:
            await self._send_or_edit(chat_id, message_id, quote(f"Minimum deposit is <b>₹{config.MIN_DEPOSIT_INR:g}</b>."), markup([[btn("Back", callback_data="menu:deposit", style="primary")]]))
            return

        user = self.db.get_user(user_id)
        coins_expected = self.db.inr_to_coins(amount)
        cn = self.db.get_coin_name()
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
                f"You Receive: <b>+{self.db.fmt_coins(coins_expected)}</b>",
                f"Order ID: <code>{order_id}</code>",
                "Scan this QR in GPay, PhonePe, Paytm or BHIM, OR tap the green button below.",
                f"Do not close — {esc_html(cn)} credit automatically the second bank settles!",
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
                f"Order: <code>{order_id}</code> | Credit: <b>+{self.db.fmt_coins(coins_expected)}</b>",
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
        )
        await self.send_log(
            "#PAYMENT_QR_CREATED",
            "wallet",
            user,
            [
                ("Order ID", order_id),
                ("Amount (INR)", f"₹{amount:.2f}"),
                ("Coins Locked", self.db.fmt_coins(coins_expected)),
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
        cn = self.db.get_coin_name()
        cpr = self.db.get_coins_per_inr()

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
            coins_credited=coins_added,
            coin_name=cn,
            coins_per_inr=cpr,
        )

        caption = premium_card(
            emojis,
            "check",
            "Payment Verified & Credited!",
            [
                f"Credits Added: <b>+{self.db.fmt_coins(coins_added)}</b>",
                f"Amount Paid: <b>₹{credited['amount']:.2f}</b>",
                f"Updated Wallet: <b>{self.db.fmt_coins(credited['new_balance'])}</b>",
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
                ("Credits Added", f"+{self.db.fmt_coins(coins_added)}"),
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

        if data.startswith("reorder:"):
            code = data.split(":", 1)[1]
            prev = self.db.get_order(code)
            if not prev or int(prev["user_id"]) != user_id:
                await self.api.answer_callback(cb_id, "Order not found.", show_alert=True)
                return
            svc = self.db.get_service(int(prev["service_id"]))
            if not svc:
                await self.api.answer_callback(cb_id, "This service is no longer in the catalog.", show_alert=True)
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
                    ("User Paid", f"{self.db.fmt_coins(order['charged_coins'])} (~₹{order['charged_amount']:.2f})"),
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

        # /update — Super Owner DM auto git-pull & safe in-place restart
        if text.lower() in ("/update", "/update force") or text.lower().startswith("/update@"):
            parts_u = text.lower().split()
            if parts_u[0].split("@")[0] == "/update":
                force_flag = len(parts_u) > 1 and parts_u[1] == "force"
                self.states.pop(user_id, None)
                await self.run_self_update(chat_id, user_id, force=force_flag)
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
                        [btn(f"Pay ₹{config.fmt_num(need_inr)} -> +{config.fmt_coins(self.db.inr_to_coins(need_inr))} {self.db.get_coin_name()}", callback_data=f"dep:amt:{config.fmt_num(need_inr)}", style="success", emojis=emojis, icon_key="wallet")],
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
                        f"#{s['service_id']} • {config.fmt_coins(rate_coins)} {cn}/1K — {s['name'][:22]}",
                        callback_data=f"svc:{s['service_id']}:{s['app_key']}:{s['sub_key']}",
                        style="primary",
                        emojis=emojis,
                        icon_key="bolt",
                    )
                ])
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
        await self.send_log("#PROMO_CLAIMED", "gift", self.db.get_user(user_id), [("Code", msg_or_code), ("Credited", f"+{self.db.fmt_coins(amt)}"), ("New Balance", self.db.fmt_coins(bal))])
        await self.api.send_message(chat_id, premium_card(emojis, "gift", "Gift Code Redeemed!", [f"Code: <code>{msg_or_code}</code>", f"Credited: <b>+{self.db.fmt_coins(amt)}</b>", f"New Wallet Balance: <b>{self.db.fmt_coins(bal)}</b>"]), reply_markup=markup([[btn("Order Services", callback_data="menu:apps", style="success", emojis=emojis, icon_key="cart"), btn("Main Menu", callback_data="menu:home", style="primary")]]))

    async def _show_dep_numpad(self, chat_id: int, msg_id: int | None, val: str) -> None:
        emojis = self.db.get_emojis()
        inr_val = float(val) if val else 0.0
        coins_preview = self.db.inr_to_coins(inr_val) if inr_val > 0 else 0.0
        text = premium_card(
            emojis,
            "wallet",
            "Enter Custom Deposit Amount (₹)",
            [
                f"Pay Amount: <b>₹{val or '0'}</b>",
                f"You Receive: <b>+{self.db.fmt_coins(coins_preview)}</b>",
                f"Live Rate: <b>₹100 = {self.db.fmt_coins(self.db.inr_to_coins(100))}</b> | Min: <b>₹{config.MIN_DEPOSIT_INR:g}</b>",
            ],
        )
        await self._send_or_edit(chat_id, msg_id, text, build_numpad("dep_pad", emojis, back_cb="menu:deposit", back_label="Pack List"))

    async def _alert_admins_new_order(self, order: dict[str, Any], user: dict[str, Any]) -> None:
        emojis = self.db.get_emojis()
        o_coins = float(order.get("charged_coins") or self.db.inr_to_coins(order["charged_amount"]))
        card = premium_card(
            emojis,
            "clock",
            f"NEW MANUAL ORDER #{order['order_code']}",
            [
                f"Customer: <b>{esc_html(user['full_name'])}</b> (<code>{user['user_id']}</code>)",
                f"Service ID: <code>#{order['service_id']}</code> — {esc_html(order['service_name'])}",
                f"Target Link: <code>{esc_html(order['link'])}</code>",
                f"Quantity: <b>{order['quantity']:,}</b>",
                f"User Paid: <b>{self.db.fmt_coins(o_coins)}</b> (~₹{order['charged_amount']:.2f})",
                f"Cost: <b>₹{order['provider_cost']:.2f}</b> | Profit: <b>₹{order['profit']:.2f}</b>",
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
            o_coins = float(o.get("charged_coins") or self.db.inr_to_coins(o["charged_amount"]))
            lines.append(
                f"• <b>#{o['order_code']}</b> [{o['status'].upper()}{rf_tag}] — {self.db.fmt_coins(o_coins)}\\n  {esc_html(o['service_name'][:44])} ({o['quantity']:,})"
            )
            btn_row = [btn(f"Re-Order #{o['order_code']}", callback_data=f"reorder:{o['order_code']}", style="success", emojis=emojis, icon_key="fire")]
            if o["status"] == "completed" and int(o.get("refill_eligible", 0)) == 1 and not (o.get("refill_requested_at") and o.get("refill_requested_at") != "DONE"):
                btn_row.append(btn(f"Refill #{o['order_code']}", callback_data=f"refill:{o['order_code']}", style="primary", emojis=emojis, icon_key="bolt"))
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
        for aid in self.db.list_admin_ids("orders"):
            try:
                await self.api.send_message(aid, card, reply_markup=kb)
            except Exception:
                continue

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
                    self.db.set_setting("last_update_id", str(self._last_offset))
        finally:
            await self.api.close()


if __name__ == "__main__":
    asyncio.run(SmmVaultEnterpriseBot().run())
`;

  const readmeMd = `# ${config.botName} — Enterprise Telegram SMM Reseller Bot

Production-ready Python Telegram Bot featuring:
- **Dynamic Coins/Credits Economy (Default: ₹100 = 13,000 Coins)**: Live deposit pack list (\`₹50 → 6,500 Coins\`, \`₹100 → 13,000 Coins\`, etc.) + Custom Numpad with live preview. Admin edits credit rate, deposit packs, and currency name anytime in \`/admin\`, and every service price adjusts automatically based on live **Credit Rate + Margin % + VIP Discount**.
- **Bot DM \`/update\` Self-Updater**: After pushing new code to GitHub, simply send \`/update\` (or \`/update force\`) in the bot's DM (Super Owner only) — the bot pulls from GitHub, updates packages, verifies Python syntax, and restarts cleanly in place!
- **App-First 3-Level Service Menu + Best Sellers**: Social App (Telegram, Instagram, YouTube, Facebook, TikTok, WhatsApp, Twitter/X, Snapchat, Threads, Spotify, Discord, LinkedIn, More Apps) -> Sub-Service Type -> Synced SMMVault Packages, plus Admin-pinned **Best Sellers** & **Hide Services**.
- **Strictly Read-Only SMMVault Integration + Per-App Margins**: Only calls \`action=services\` to sync catalog & base prices. Zero automated order execution — customize Global Margin % or set custom **Per-App Margins** per social platform.
- **FamGateway Zero-Fee Automated UPI**: Local crisp QR PNG, HTTPS Checkout button, **Live Animated Payment Detection Progress Bar**, and automatic **Official PNG Photo Receipt + A4 PDF Invoice** showing both **+Coins Credited** and **₹ Paid**.
- **Coins Referral + VIP Auto-Discount Tiers**: Admin sets exact Coins per referral (default \`50\` Coins), VIP Referral Limit + unlocked Discount %, AND Reseller Deposit Target + Discount %.
- **1-Tap Re-Order & 1-Tap Refill Request**: Customers repeat any past order in 1 tap and submit refill requests on completed refill-eligible orders directly to Admins.
- **Daily Auto Profit Report (11:59 PM IST) + Logs + Memory Revive (\`.json\`)**: Automated daily IST profit summary posted to your Log Channel + manual 1-tap trigger + full database export/revive.
- **24/7 EC2 Auto-Restart (\`systemd\`)**: Included \`install_service.sh\` keeps the bot online 24/7 even after closing SSH or EC2 reboot!

## Quick Setup / First EC2 Update

\`\`\`bash
cd ~/SMMbyLAKSHMAN
git pull
source venv/bin/activate
pip install -r python_bot/requirements.txt
cd python_bot
cp -n .env.example .env
nano .env
python bot.py
\`\`\`

> **From the next GitHub push onward**, you don't even need SSH — just send \`/update\` in your bot's DM!

## Run 24/7 Forever on EC2 (Auto-Restart on Reboot/Crash)

\`\`\`bash
cd ~/SMMbyLAKSHMAN/python_bot
bash install_service.sh
\`\`\`

Check live logs anytime: \`sudo journalctl -u smmvault-bot -f\`

## Post-Start Admin Setup Checklist
1. Open your bot and send \`/admin\`.
2. Go to **Economy & Promos -> Credit Rate & Deposit Packs** to customize your Coins rate (e.g. \`100 13000\`), quick packs, or currency label.
3. Go to **Orders & Catalog -> Sync SMMVault Catalog Now**, set **Per-App Margins**, and pin top packages in **Pin / Hide Services**.
4. Go to **Economy & Promos -> Referral & VIP Discounts** to configure Coins per referral, VIP Referral Limit, VIP Discount %, and Reseller Deposit Tier %.
5. Go to **Logs & Backup -> Set Log Channel** to enable live action logs and the **11:59 PM IST Daily Profit Report**.
`;

  return [
    { path: 'admin_handlers.py', language: 'python', description: 'Categorized Admin Control Room with 12 Split Powers, Credit Rate/Packs Editor, DM /update Trigger, Per-App Margins, Pin/Hide, Coins Ref/VIP Tiers & Memory Revive', content: adminHandlersPy },
    { path: 'bot.py', language: 'python', description: 'Main async bot runner with Dynamic Coins Economy, Deposit Pack List, DM /update Self-Updater, App-First Services Tree, Best Sellers, VIP Discounts & Daily Profit Report', content: botPy },
    { path: 'README.md', language: 'markdown', description: 'EC2 deployment, DM /update auto-pull, 24/7 systemd service & post-start admin setup guide', content: readmeMd },
  ];
}
