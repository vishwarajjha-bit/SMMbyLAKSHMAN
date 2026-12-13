"""Full JSON Memory Backup & Backward-Compatible Revive Engine (DB + Settings + Brand Logo)."""

from __future__ import annotations

import base64
import json
import os
from typing import Any

import config
from database import Database

BACKUP_TABLES = [
    "users",
    "settings",
    "admins",
    "fsub_targets",
    "fsub_join_requests",
    "promo_codes",
    "promo_claims",
    "services_cache",
    "deposits",
    "orders",
    "diamond_services",
    "user_favorites",
]


def export_full_memory_json(db: Database) -> tuple[bytes, dict[str, int]]:
    logo_b64 = None
    if os.path.exists(config.BRAND_LOGO_PATH):
        try:
            with open(config.BRAND_LOGO_PATH, "rb") as lf:
                logo_b64 = base64.b64encode(lf.read()).decode("utf-8")
        except Exception:
            pass

    dump: dict[str, Any] = {
        "meta": {
            "bot": config.BOT_NAME,
            "version": "v2.0-Enterprise",
            "owner_id": db.get_super_owner_id(),
            "exported_at_ist": config.full_date_ist(),
        },
        "brand_logo_b64": logo_b64,
        "tables": {},
    }
    stats: dict[str, int] = {}
    for tbl in BACKUP_TABLES:
        rows = [dict(r) for r in db.conn.execute(f"SELECT * FROM {tbl}").fetchall()]
        dump["tables"][tbl] = rows
        stats[tbl] = len(rows)

    return json.dumps(dump, indent=2, ensure_ascii=False).encode("utf-8"), stats


def restore_full_memory_json(db: Database, raw_bytes: bytes) -> dict[str, int]:
    """Restore every table + brand logo safely (schema-aware column filtering)."""
    payload = json.loads(raw_bytes.decode("utf-8"))
    tables_data = payload.get("tables", payload)

    if payload.get("brand_logo_b64"):
        try:
            with open(config.BRAND_LOGO_PATH, "wb") as lf:
                lf.write(base64.b64decode(payload["brand_logo_b64"]))
        except Exception:
            pass

    restored_counts: dict[str, int] = {}
    cur = db.conn.cursor()

    for tbl in BACKUP_TABLES:
        rows = tables_data.get(tbl)
        if not isinstance(rows, list):
            continue
        valid_cols = {r["name"] for r in cur.execute(f"PRAGMA table_info({tbl})").fetchall()}
        if not valid_cols:
            continue
        if tbl != "settings":
            cur.execute(f"DELETE FROM {tbl}")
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
                cur.execute(f"INSERT OR REPLACE INTO {tbl} ({cols}) VALUES ({placeholders})", tuple(filtered.values()))
                inserted += 1
            except Exception:
                continue
        restored_counts[tbl] = inserted

    # Guarantee Super Owner retains all powers after revive
    owner_id = db.get_super_owner_id()
    all_p = json.dumps([p[0] for p in config.ALL_ADMIN_POWERS])
    cur.execute(
        "INSERT OR REPLACE INTO admins (user_id, powers, added_by, added_at) VALUES (?, ?, ?, ?)",
        (owner_id, all_p, owner_id, config.full_date_ist()),
    )
    db.conn.commit()
    return restored_counts
