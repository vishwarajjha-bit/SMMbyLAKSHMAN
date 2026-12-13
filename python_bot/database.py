"""SQLite WAL database: Users, Split-Power Admins, F-Sub, Promos, FamGateway Deposits, Services Tree, Orders & Settings."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

import config
from catalog_tree import classify_service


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
            """
        )

        # Safe column migrations for upgrades from v1 databases
        migrations = [
            "ALTER TABLE users ADD COLUMN total_paid_inr REAL DEFAULT 0.0",
            "ALTER TABLE users ADD COLUMN orders_count INTEGER DEFAULT 0",
            "ALTER TABLE users ADD COLUMN referrals INTEGER DEFAULT 0",
            "ALTER TABLE users ADD COLUMN referred_by INTEGER DEFAULT NULL",
            "ALTER TABLE users ADD COLUMN verified INTEGER DEFAULT 0",
            "ALTER TABLE users ADD COLUMN ref_rewarded INTEGER DEFAULT 0",
            "ALTER TABLE users ADD COLUMN banned INTEGER DEFAULT 0",
            "ALTER TABLE users ADD COLUMN seen_intro INTEGER DEFAULT 0",
            "ALTER TABLE services_cache ADD COLUMN app_key TEXT NOT NULL DEFAULT 'other'",
            "ALTER TABLE services_cache ADD COLUMN sub_key TEXT NOT NULL DEFAULT 'general'",
            "ALTER TABLE deposits ADD COLUMN chat_id INTEGER DEFAULT 0",
            "ALTER TABLE deposits ADD COLUMN qr_msg_id INTEGER DEFAULT 0",
            "ALTER TABLE deposits ADD COLUMN status_msg_id INTEGER DEFAULT 0",
            "ALTER TABLE deposits ADD COLUMN coins_credited REAL DEFAULT 0.0",
            "ALTER TABLE orders ADD COLUMN refill_requested_at TEXT DEFAULT ''",
            "ALTER TABLE orders ADD COLUMN refill_eligible INTEGER DEFAULT 0",
            "ALTER TABLE orders ADD COLUMN charged_coins REAL DEFAULT 0.0",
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
            "waiting_period": config.DEFAULT_WAITING_PERIOD,
            "welcome_bonus": "0.0",
            "bonus_enabled": "0",
            "referral_enabled": "1",
            "ref_bonus": str(config.DEFAULT_REFERRAL_COINS),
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
        self.reclassify_cached_services()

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

        return {
            "discount_pct": round(min(50.0, active_disc), 2),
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
        cur.execute(
            "UPDATE deposits SET coins_credited = ROUND(amount * ?, 2) WHERE status = 'pending'",
            (clean_rate,),
        )
        pending_deps_updated = int(cur.rowcount or 0)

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

    def inr_to_coins(self, amount_inr: float) -> float:
        return round(max(0.0, float(amount_inr)) * self.get_coins_per_inr(), 2)

    def coins_to_inr(self, coins: float) -> float:
        return round(max(0.0, float(coins)) / self.get_coins_per_inr(), 2)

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
        return result

    def set_emoji_id(self, slot: str, emoji_id: str, fallback: str | None = None) -> None:
        emojis = self.get_emojis()
        _, cur_fb = emojis.get(slot, ("", "✨"))
        emojis[slot] = (emoji_id, fallback or cur_fb)
        self.set_setting("emojis_json", json.dumps({k: list(v) for k, v in emojis.items()}))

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
        if self.get_int("referral_enabled", 1) != 1:
            return None
        u = self.get_user(user_id)
        ref_id = u.get("referred_by")
        if not ref_id or int(ref_id) == user_id or int(u.get("ref_rewarded", 0)) == 1:
            return None
        bonus = round(max(0.0, self.get_float("ref_bonus", config.DEFAULT_REFERRAL_COINS)), 2)
        self.conn.execute("UPDATE users SET ref_rewarded = 1 WHERE user_id = ?", (user_id,))
        self.conn.execute(
            "UPDATE users SET balance = ROUND(balance + ?, 2), referrals = referrals + 1 WHERE user_id = ?",
            (bonus, int(ref_id)),
        )
        self.conn.commit()
        ref_u = self.get_user(int(ref_id))
        vip_target = max(1, self.get_int("vip_ref_target", 10))
        vip_disc = max(0.0, self.get_float("vip_ref_discount_pct", 5.0))
        just_unlocked = int(ref_u["referrals"]) == vip_target and vip_disc > 0
        return {
            "referrer_id": int(ref_id),
            "bonus": bonus,
            "referrals": int(ref_u["referrals"]),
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

    # ---------- FamGateway Deposits ----------
    def create_deposit(
        self,
        order_id: str,
        user_id: int,
        amount: float,
        chat_id: int = 0,
        qr_msg_id: int = 0,
        status_msg_id: int = 0,
        coins_credited: float | None = None,
    ) -> float:
        coins = round(float(coins_credited), 2) if coins_credited is not None else self.inr_to_coins(amount)
        self.conn.execute(
            """
            INSERT OR REPLACE INTO deposits
            (order_id, user_id, amount, coins_credited, status, chat_id, qr_msg_id, status_msg_id, created_at)
            VALUES (?, ?, ?, ?, 'pending', ?, ?, ?, ?)
            """,
            (order_id, user_id, round(amount, 2), coins, chat_id, qr_msg_id, status_msg_id, config.full_date_ist()),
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
        coins = float(row["coins_credited"] or 0.0)
        if coins <= 0:
            coins = self.inr_to_coins(amount)
        user_id = int(row["user_id"])
        cur.execute(
            "UPDATE deposits SET status = 'success', coins_credited = ?, utr = ?, sender_name = ?, paid_at = ? WHERE order_id = ? AND status = 'pending'",
            (coins, utr or "", sender_name or "", config.full_date_ist(), order_id),
        )
        if cur.rowcount == 0:
            self.conn.rollback()
            return None
        cur.execute(
            "UPDATE users SET balance = ROUND(balance + ?, 2), total_paid_inr = ROUND(total_paid_inr + ?, 2) WHERE user_id = ?",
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
        if new_status == "refunded":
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
