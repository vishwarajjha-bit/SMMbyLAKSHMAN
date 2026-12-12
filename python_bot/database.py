"""SQLite persistence for users, wallets, FamGateway deposits, cached SMMVault services, orders, and live settings."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any

import config


def _now_ist() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


class Database:
    def __init__(self, path: str = config.DB_PATH) -> None:
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL;")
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
                total_spent REAL DEFAULT 0.0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS services_cache (
                service_id INTEGER PRIMARY KEY,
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

        defaults = {
            "margin_percent": str(config.DEFAULT_MARGIN_PERCENT),
            "currency_multiplier": str(config.DEFAULT_CURRENCY_MULTIPLIER),
            "waiting_period": config.DEFAULT_WAITING_PERIOD,
            "emojis_json": json.dumps(
                {k: list(v) for k, v in config.DEFAULT_EMOJIS.items()}
            ),
        }
        for key, value in defaults.items():
            cur.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                (key, value),
            )
        self.conn.commit()

    # ---------- Settings ----------
    def get_setting(self, key: str, default: str = "") -> str:
        row = self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row else default

    def set_setting(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        self.conn.commit()

    def get_margin_percent(self) -> float:
        return max(0.0, float(self.get_setting("margin_percent", str(config.DEFAULT_MARGIN_PERCENT))))

    def get_currency_multiplier(self) -> float:
        return max(0.01, float(self.get_setting("currency_multiplier", str(config.DEFAULT_CURRENCY_MULTIPLIER))))

    def get_waiting_period(self) -> str:
        return self.get_setting("waiting_period", config.DEFAULT_WAITING_PERIOD)

    def get_emojis(self) -> dict[str, tuple[str, str]]:
        raw = self.get_setting("emojis_json", "{}")
        parsed = json.loads(raw)
        result = dict(config.DEFAULT_EMOJIS)
        for key, val in parsed.items():
            if isinstance(val, list) and len(val) == 2:
                result[key] = (str(val[0]), str(val[1]))
        return result

    def set_emoji_id(self, slot: str, emoji_id: str) -> None:
        emojis = self.get_emojis()
        _, fallback = emojis.get(slot, ("", "✨"))
        emojis[slot] = (emoji_id, fallback)
        self.set_setting("emojis_json", json.dumps({k: list(v) for k, v in emojis.items()}))

    # ---------- Users & Wallets ----------
    def upsert_user(self, user_id: int, username: str, full_name: str) -> dict[str, Any]:
        self.conn.execute(
            """
            INSERT INTO users (user_id, username, full_name, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username = excluded.username,
                full_name = excluded.full_name
            """,
            (user_id, username or "", full_name or "User", _now_ist()),
        )
        self.conn.commit()
        return self.get_user(user_id)

    def get_user(self, user_id: int) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        return dict(row) if row else {"user_id": user_id, "username": "", "full_name": "User", "balance": 0.0, "total_spent": 0.0}

    def list_all_user_ids(self) -> list[int]:
        rows = self.conn.execute("SELECT user_id FROM users").fetchall()
        return [int(r["user_id"]) for r in rows]

    def adjust_balance(self, user_id: int, delta: float) -> float:
        self.conn.execute(
            "UPDATE users SET balance = MAX(0.0, ROUND(balance + ?, 2)) WHERE user_id = ?",
            (delta, user_id),
        )
        self.conn.commit()
        return float(self.get_user(user_id)["balance"])

    # ---------- Services Cache (Read-Only from SMMVault) ----------
    def replace_services(self, items: list[dict[str, Any]]) -> int:
        now = _now_ist()
        cur = self.conn.cursor()
        cur.execute("DELETE FROM services_cache")
        count = 0
        for item in items:
            try:
                cur.execute(
                    """
                    INSERT OR REPLACE INTO services_cache
                    (service_id, category, name, provider_rate, min_qty, max_qty, refill, description, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        int(item["service"]),
                        str(item.get("category", "General")).strip(),
                        str(item.get("name", "Service")).strip(),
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

    def list_categories(self) -> list[str]:
        rows = self.conn.execute(
            "SELECT DISTINCT category FROM services_cache ORDER BY category ASC"
        ).fetchall()
        return [str(r["category"]) for r in rows]

    def list_services_by_category(self, category: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM services_cache WHERE category = ? ORDER BY provider_rate ASC",
            (category,),
        ).fetchall()
        return [dict(r) for r in rows]

    def search_services(self, query: str, limit: int = 12) -> list[dict[str, Any]]:
        q = f"%{query.strip()}%"
        rows = self.conn.execute(
            """
            SELECT * FROM services_cache
            WHERE name LIKE ? OR category LIKE ? OR CAST(service_id AS TEXT) = ?
            ORDER BY provider_rate ASC
            LIMIT ?
            """,
            (q, q, query.strip(), limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def get_service(self, service_id: int) -> dict[str, Any] | None:
        row = self.conn.execute(
            "SELECT * FROM services_cache WHERE service_id = ?", (service_id,)
        ).fetchone()
        return dict(row) if row else None

    def count_services(self) -> int:
        row = self.conn.execute("SELECT COUNT(*) AS c FROM services_cache").fetchone()
        return int(row["c"]) if row else 0

    # ---------- FamGateway Deposits ----------
    def create_deposit(self, order_id: str, user_id: int, amount: float) -> None:
        self.conn.execute(
            "INSERT OR IGNORE INTO deposits (order_id, user_id, amount, status, created_at) VALUES (?, ?, ?, 'pending', ?)",
            (order_id, user_id, round(amount, 2), _now_ist()),
        )
        self.conn.commit()

    def mark_deposit_paid(self, order_id: str, utr: str, sender_name: str) -> dict[str, Any] | None:
        """Atomically credit user wallet exactly once when FamGateway confirms UPI payment."""
        cur = self.conn.cursor()
        row = cur.execute(
            "SELECT * FROM deposits WHERE order_id = ? AND status = 'pending'",
            (order_id,),
        ).fetchone()
        if not row:
            return None

        amount = float(row["amount"])
        user_id = int(row["user_id"])
        cur.execute(
            "UPDATE deposits SET status = 'success', utr = ?, sender_name = ?, paid_at = ? WHERE order_id = ? AND status = 'pending'",
            (utr or "", sender_name or "", _now_ist(), order_id),
        )
        if cur.rowcount == 0:
            self.conn.rollback()
            return None

        cur.execute(
            "UPDATE users SET balance = ROUND(balance + ?, 2) WHERE user_id = ?",
            (amount, user_id),
        )
        self.conn.commit()
        return {"order_id": order_id, "user_id": user_id, "amount": amount, "utr": utr, "sender_name": sender_name}

    def mark_deposit_expired(self, order_id: str) -> None:
        self.conn.execute(
            "UPDATE deposits SET status = 'expired' WHERE order_id = ? AND status = 'pending'",
            (order_id,),
        )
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
    ) -> dict[str, Any] | None:
        """Atomically deduct wallet balance and insert order into Admin's Manual Queue."""
        cur = self.conn.cursor()
        user = cur.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if not user or float(user["balance"]) < charged_amount:
            return None

        now = _now_ist()
        profit = round(charged_amount - provider_cost, 2)
        cur.execute(
            "UPDATE users SET balance = ROUND(balance - ?, 2), total_spent = ROUND(total_spent + ?, 2) WHERE user_id = ?",
            (charged_amount, charged_amount, user_id),
        )
        temp_code = f"ORD-{int(datetime.now(timezone.utc).timestamp())}-{user_id % 1000}"
        cur.execute(
            """
            INSERT INTO orders
            (order_code, user_id, service_id, service_name, category, link, quantity,
             provider_cost, charged_amount, profit, status, waiting_period, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?)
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
                profit,
                waiting_period,
                now,
                now,
            ),
        )
        order_pk = cur.lastrowid
        order_code = f"SV{10000 + int(order_pk)}"
        cur.execute("UPDATE orders SET order_code = ? WHERE id = ?", (order_code, order_pk))
        self.conn.commit()
        return self.get_order_by_code(order_code)

    def get_order_by_code(self, order_code: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM orders WHERE order_code = ?", (order_code,)).fetchone()
        return dict(row) if row else None

    def list_user_orders(self, user_id: int, limit: int = 8) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def list_pending_orders(self, limit: int = 12) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM orders WHERE status IN ('pending', 'processing') ORDER BY id ASC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    def update_order_status(self, order_code: str, new_status: str) -> dict[str, Any] | None:
        order = self.get_order_by_code(order_code)
        if not order:
            return None
        if order["status"] in ("completed", "refunded"):
            return order

        cur = self.conn.cursor()
        cur.execute(
            "UPDATE orders SET status = ?, updated_at = ? WHERE order_code = ?",
            (new_status, _now_ist(), order_code),
        )
        if new_status == "refunded":
            cur.execute(
                "UPDATE users SET balance = ROUND(balance + ?, 2) WHERE user_id = ?",
                (float(order["charged_amount"]), int(order["user_id"])),
            )
        self.conn.commit()
        return self.get_order_by_code(order_code)

    def get_admin_stats(self) -> dict[str, Any]:
        users_count = self.conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
        pending_count = self.conn.execute(
            "SELECT COUNT(*) AS c FROM orders WHERE status IN ('pending', 'processing')"
        ).fetchone()["c"]
        completed_row = self.conn.execute(
            "SELECT COUNT(*) AS c, COALESCE(SUM(charged_amount), 0) AS rev, COALESCE(SUM(profit), 0) AS prof FROM orders WHERE status = 'completed'"
        ).fetchone()
        deposits_row = self.conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total FROM deposits WHERE status = 'success'"
        ).fetchone()
        return {
            "users": int(users_count),
            "pending_orders": int(pending_count),
            "completed_orders": int(completed_row["c"]),
            "revenue": round(float(completed_row["rev"]), 2),
            "profit": round(float(completed_row["prof"]), 2),
            "total_deposits": round(float(deposits_row["total"]), 2),
            "services": self.count_services(),
        }
