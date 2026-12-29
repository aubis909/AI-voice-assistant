import json
import re
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from config import DATABASE_PATH, DEFAULT_VOICE_SETTINGS, SEED_ORDERS, SEED_PRODUCTS


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DATABASE_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    conn = get_conn()
    cur = conn.cursor()

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS orders (
            order_id TEXT PRIMARY KEY,
            customer_name TEXT NOT NULL,
            phone_last4 TEXT NOT NULL,
            item TEXT NOT NULL,
            value TEXT NOT NULL,
            status TEXT NOT NULL,
            notes TEXT NOT NULL
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS voice_settings (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            settings_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS products (
            product_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            price REAL NOT NULL,
            discounted_price REAL,
            shipping_note TEXT NOT NULL
        )
        """
    )

    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS calls (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            call_id TEXT UNIQUE NOT NULL,
            started_at TEXT NOT NULL,
            ended_at TEXT NOT NULL,
            duration_sec REAL NOT NULL,
            avg_latency_ms REAL,
            transcript_json TEXT NOT NULL,
            tool_events_json TEXT NOT NULL,
            record_json TEXT NOT NULL,
            handoff_json TEXT
        )
        """
    )

    # Seed orders only if empty
    cur.execute("SELECT COUNT(*) as cnt FROM orders")
    if cur.fetchone()["cnt"] == 0:
        for order in SEED_ORDERS:
            cur.execute(
                """
                INSERT INTO orders (order_id, customer_name, phone_last4, item, value, status, notes)
                VALUES (:order_id, :customer_name, :phone_last4, :item, :value, :status, :notes)
                """,
                order,
            )

    # Seed products only if empty
    cur.execute("SELECT COUNT(*) as cnt FROM products")
    if cur.fetchone()["cnt"] == 0:
        for prod in SEED_PRODUCTS:
            cur.execute(
                """
                INSERT INTO products (product_id, name, price, discounted_price, shipping_note)
                VALUES (:product_id, :name, :price, :discounted_price, :shipping_note)
                """,
                prod,
            )

    # Seed default voice settings only if empty
    cur.execute("SELECT COUNT(*) as cnt FROM voice_settings")
    if cur.fetchone()["cnt"] == 0:
        cur.execute(
            """
            INSERT INTO voice_settings (id, settings_json, updated_at)
            VALUES (1, ?, ?)
            """,
            (json.dumps(DEFAULT_VOICE_SETTINGS), datetime.now(timezone.utc).isoformat()),
        )

    conn.commit()
    conn.close()
    # Keep product discounted_price column synced with any active manager discount
    sync_product_discounts_from_instructions(get_voice_settings().get("custom_instructions", ""))


# ---- Products ----

def list_products() -> List[Dict[str, Any]]:
    conn = get_conn()
    rows = conn.execute("SELECT * FROM products ORDER BY product_id ASC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def sync_product_discounts_from_instructions(custom_instructions: str) -> List[Dict[str, Any]]:
    """
    Parses any percentage discount in Manager Custom Instructions (e.g. '50% off' or
    '10% off orders above ₹999') and updates the `discounted_price` column in `products`.
    Clears `discounted_price` (NULL) when no percentage discount is active.
    """
    text = (custom_instructions or "").strip()
    pct_match = re.search(r"(\d+(?:\.\d+)?)\s*%", text)
    min_match = re.search(r"(?:above|over|min(?:imum)?(?:\s+order)?\s*(?:of)?)\s*(?:₹|rs\.?|inr)?\s*([\d,]+)", text, re.I)

    pct = float(pct_match.group(1)) if pct_match else None
    if pct is not None and not (0 < pct < 100):
        pct = None
    min_order = float(min_match.group(1).replace(",", "")) if min_match else 0.0

    conn = get_conn()
    rows = conn.execute("SELECT product_id, price FROM products").fetchall()
    for r in rows:
        price = float(r["price"])
        if pct is not None and price >= min_order:
            disc = round(price * (1.0 - pct / 100.0), 2)
        else:
            disc = None
        conn.execute(
            "UPDATE products SET discounted_price = ? WHERE product_id = ?",
            (disc, r["product_id"]),
        )
    conn.commit()
    conn.close()
    return list_products()


# ---- Orders ----

def list_orders() -> List[Dict[str, Any]]:
    conn = get_conn()
    rows = conn.execute("SELECT * FROM orders ORDER BY order_id ASC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_order(order_id: str) -> Optional[Dict[str, Any]]:
    conn = get_conn()
    row = conn.execute(
        "SELECT * FROM orders WHERE UPPER(order_id) = UPPER(?)", (order_id.strip(),)
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def update_order_status(order_id: str, new_status: str, note_append: Optional[str] = None) -> Optional[Dict[str, Any]]:
    conn = get_conn()
    order = conn.execute(
        "SELECT * FROM orders WHERE UPPER(order_id) = UPPER(?)", (order_id.strip(),)
    ).fetchone()
    if not order:
        conn.close()
        return None
    notes = order["notes"]
    if note_append:
        notes = f"{notes} {note_append}".strip()
    conn.execute(
        "UPDATE orders SET status = ?, notes = ? WHERE UPPER(order_id) = UPPER(?)",
        (new_status, notes, order_id.strip()),
    )
    conn.commit()
    updated = conn.execute(
        "SELECT * FROM orders WHERE UPPER(order_id) = UPPER(?)", (order_id.strip(),)
    ).fetchone()
    conn.close()
    return dict(updated) if updated else None


def reset_demo_orders() -> List[Dict[str, Any]]:
    conn = get_conn()
    conn.execute("DELETE FROM orders")
    for order in SEED_ORDERS:
        conn.execute(
            """
            INSERT INTO orders (order_id, customer_name, phone_last4, item, value, status, notes)
            VALUES (:order_id, :customer_name, :phone_last4, :item, :value, :status, :notes)
            """,
            order,
        )
    conn.commit()
    conn.close()
    return list_orders()


# ---- Voice Settings ----

def get_voice_settings() -> Dict[str, Any]:
    conn = get_conn()
    row = conn.execute("SELECT settings_json FROM voice_settings WHERE id = 1").fetchone()
    conn.close()
    if not row:
        return dict(DEFAULT_VOICE_SETTINGS)
    saved = json.loads(row["settings_json"])
    merged = dict(DEFAULT_VOICE_SETTINGS)
    merged.update(saved)
    return merged


def save_voice_settings(settings: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(DEFAULT_VOICE_SETTINGS)
    merged.update(settings)
    # Clamp speed safely
    speed = float(merged.get("speed", 1.0))
    merged["speed"] = round(max(0.7, min(1.3, speed)), 2)

    conn = get_conn()
    conn.execute(
        """
        INSERT INTO voice_settings (id, settings_json, updated_at)
        VALUES (1, ?, ?)
        ON CONFLICT(id) DO UPDATE SET settings_json = excluded.settings_json, updated_at = excluded.updated_at
        """,
        (json.dumps(merged), datetime.now(timezone.utc).isoformat()),
    )
    conn.commit()
    conn.close()
    sync_product_discounts_from_instructions(merged.get("custom_instructions", ""))
    return merged


def reset_voice_settings() -> Dict[str, Any]:
    return save_voice_settings(dict(DEFAULT_VOICE_SETTINGS))


# ---- Calls ----

def next_call_id() -> str:
    conn = get_conn()
    row = conn.execute("SELECT MAX(id) as max_id FROM calls").fetchone()
    conn.close()
    nxt = (row["max_id"] or 0) + 1
    return f"CALL-{nxt:04d}"


def save_call(
    call_id: str,
    started_at: str,
    ended_at: str,
    duration_sec: float,
    avg_latency_ms: Optional[float],
    transcript: List[Dict[str, Any]],
    tool_events: List[Dict[str, Any]],
    record: Dict[str, Any],
    handoff: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    conn = get_conn()
    conn.execute(
        """
        INSERT INTO calls (
            call_id, started_at, ended_at, duration_sec, avg_latency_ms,
            transcript_json, tool_events_json, record_json, handoff_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            call_id,
            started_at,
            ended_at,
            round(duration_sec, 1),
            round(avg_latency_ms, 0) if avg_latency_ms is not None else None,
            json.dumps(transcript),
            json.dumps(tool_events),
            json.dumps(record),
            json.dumps(handoff) if handoff else None,
        ),
    )
    conn.commit()
    conn.close()
    return get_call(call_id)


def _deserialize_call(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "call_id": row["call_id"],
        "started_at": row["started_at"],
        "ended_at": row["ended_at"],
        "duration_sec": row["duration_sec"],
        "avg_latency_ms": row["avg_latency_ms"],
        "transcript": json.loads(row["transcript_json"]),
        "tool_events": json.loads(row["tool_events_json"]),
        "record": json.loads(row["record_json"]),
        "handoff": json.loads(row["handoff_json"]) if row["handoff_json"] else None,
    }


def list_calls() -> List[Dict[str, Any]]:
    conn = get_conn()
    rows = conn.execute("SELECT * FROM calls ORDER BY id DESC").fetchall()
    conn.close()
    return [_deserialize_call(r) for r in rows]


def get_call(call_id: str) -> Optional[Dict[str, Any]]:
    conn = get_conn()
    row = conn.execute("SELECT * FROM calls WHERE call_id = ?", (call_id,)).fetchone()
    conn.close()
    return _deserialize_call(row) if row else None
