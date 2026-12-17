"""SQLite database connection, schema initialization, migrations, and INR seed data."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = BASE_DIR / "inventra360.db"

DEFAULT_ORDERING_COST_INR = 1500.0
USD_TO_INR_RATE = 85.0


def get_db_path() -> Path:
    """Return configured SQLite database path."""
    env_path = os.environ.get("INVENTRA_DB_PATH") or os.environ.get("STOCKPULSE_DB_PATH")
    if env_path:
        return Path(env_path)
    return DEFAULT_DB_PATH


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    """Create a configured SQLite connection with Row factory and foreign keys."""
    path = db_path or get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def db_session(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Context manager yielding a transactional SQLite connection."""
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _column_exists(conn: sqlite3.Connection, table: str, column: str) -> bool:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(r["name"] == column for r in rows)


def init_db(db_path: Path | None = None, seed: bool = True) -> None:
    """Initialize schema, run idempotent migrations, and optionally seed demo data."""
    with db_session(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS app_state (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('OWNER', 'MANAGER', 'STAFF')),
                business_name TEXT NOT NULL DEFAULT 'Harbor Goods India Pvt. Ltd.',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                token_hash TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS suppliers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                contact_email TEXT NOT NULL,
                lead_time_days INTEGER NOT NULL DEFAULT 7,
                min_order_value_inr REAL NOT NULL DEFAULT 15000.0
            );

            CREATE TABLE IF NOT EXISTS skus (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sku_code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
                unit_cost REAL NOT NULL,
                selling_price REAL NOT NULL,
                on_hand INTEGER NOT NULL DEFAULT 0,
                allocated INTEGER NOT NULL DEFAULT 0,
                lead_time_days INTEGER NOT NULL DEFAULT 7,
                safety_stock_days INTEGER NOT NULL DEFAULT 5,
                max_stock_days INTEGER NOT NULL DEFAULT 45,
                holding_cost_pct REAL NOT NULL DEFAULT 0.22,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS stock_movements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sku_id INTEGER NOT NULL REFERENCES skus(id) ON DELETE CASCADE,
                movement_type TEXT NOT NULL CHECK(movement_type IN ('sale', 'restock', 'adjustment')),
                quantity INTEGER NOT NULL,
                unit_price_inr REAL NOT NULL DEFAULT 0.0,
                note TEXT NOT NULL DEFAULT '',
                sim_day INTEGER NOT NULL DEFAULT 1,
                created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS purchase_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                po_number TEXT NOT NULL UNIQUE,
                supplier_id INTEGER NOT NULL REFERENCES suppliers(id),
                status TEXT NOT NULL CHECK(status IN ('PENDING', 'RECEIVED', 'CANCELLED')) DEFAULT 'PENDING',
                ordering_cost_inr REAL NOT NULL DEFAULT 1500.0,
                subtotal_inr REAL NOT NULL DEFAULT 0.0,
                total_inr REAL NOT NULL DEFAULT 0.0,
                expected_day INTEGER NOT NULL DEFAULT 8,
                notes TEXT NOT NULL DEFAULT '',
                created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
                created_at TEXT NOT NULL,
                received_at TEXT
            );

            CREATE TABLE IF NOT EXISTS po_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                po_id INTEGER NOT NULL REFERENCES purchase_orders(id) ON DELETE CASCADE,
                sku_id INTEGER NOT NULL REFERENCES skus(id) ON DELETE CASCADE,
                quantity INTEGER NOT NULL,
                unit_cost_inr REAL NOT NULL
            );
            """
        )

        # Idempotent column migrations for pre-existing databases
        if not _column_exists(conn, "stock_movements", "created_by"):
            conn.execute(
                "ALTER TABLE stock_movements ADD COLUMN created_by INTEGER REFERENCES users(id) ON DELETE SET NULL"
            )
        if not _column_exists(conn, "purchase_orders", "created_by"):
            conn.execute(
                "ALTER TABLE purchase_orders ADD COLUMN created_by INTEGER REFERENCES users(id) ON DELETE SET NULL"
            )

        if seed:
            seed_demo_data(conn)


def _now_iso(offset_days: int = 0) -> str:
    dt = datetime.now(timezone.utc) + timedelta(days=offset_days)
    return dt.replace(microsecond=0).isoformat()


def seed_demo_data(conn: sqlite3.Connection, force_reset: bool = False) -> None:
    """Populate realistic INR inventory, suppliers, users, movements, and POs."""
    from auth import hash_password

    if force_reset:
        conn.execute("DELETE FROM po_items")
        conn.execute("DELETE FROM purchase_orders")
        conn.execute("DELETE FROM stock_movements")
        conn.execute("DELETE FROM skus")
        conn.execute("DELETE FROM suppliers")
        conn.execute("DELETE FROM app_state")

    # Seed users if empty (never wipe users during inventory reset unless users table is empty)
    user_count = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
    if user_count == 0:
        now = _now_iso()
        demo_users = [
            ("Aarav Mehta", "owner@harborgoods.in", "StockPulse@2026", "OWNER", "Harbor Goods India Pvt. Ltd."),
            ("Priya Nair", "manager@harborgoods.in", "Manager@2026", "MANAGER", "Harbor Goods India Pvt. Ltd."),
            ("Rohan Kulkarni", "staff@harborgoods.in", "Staff@2026", "STAFF", "Harbor Goods India Pvt. Ltd."),
        ]
        for name, email, password, role, biz in demo_users:
            conn.execute(
                """
                INSERT INTO users (name, email, password_hash, role, business_name, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (name, email, hash_password(password), role, biz, now),
            )

    owner_row = conn.execute("SELECT id FROM users WHERE role = 'OWNER' ORDER BY id LIMIT 1").fetchone()
    manager_row = conn.execute("SELECT id FROM users WHERE role = 'MANAGER' ORDER BY id LIMIT 1").fetchone()
    staff_row = conn.execute("SELECT id FROM users WHERE role = 'STAFF' ORDER BY id LIMIT 1").fetchone()
    owner_id = owner_row["id"] if owner_row else None
    manager_id = manager_row["id"] if manager_row else owner_id
    staff_id = staff_row["id"] if staff_row else owner_id

    # Seed app_state
    conn.execute(
        "INSERT OR IGNORE INTO app_state (key, value) VALUES ('sim_day', '30')"
    )
    conn.execute(
        f"INSERT OR IGNORE INTO app_state (key, value) VALUES ('ordering_cost_inr', '{DEFAULT_ORDERING_COST_INR}')"
    )

    sku_count = conn.execute("SELECT COUNT(*) AS c FROM skus").fetchone()["c"]
    if sku_count > 0:
        return

    suppliers = [
        ("Deccan Precision Components", "orders@deccanprecision.in", 6, 25000.0),
        ("Sahyadri Packaging & Paper", "supply@sahyadripack.in", 4, 15000.0),
        ("Kaveri Textile Mills", "b2b@kaverimills.in", 9, 35000.0),
        ("Vindhya Smart Electronics", "fulfillment@vindhyatech.in", 10, 45000.0),
    ]
    supplier_ids: dict[str, int] = {}
    for name, email, lt, mov in suppliers:
        cur = conn.execute(
            """
            INSERT INTO suppliers (name, contact_email, lead_time_days, min_order_value_inr)
            VALUES (?, ?, ?, ?)
            """,
            (name, email, lt, mov),
        )
        supplier_ids[name] = cur.lastrowid

    # Realistic INR SKU catalog spanning Stockout Risk, Low Stock, Healthy, and Overstock
    skus = [
        # (code, name, category, supplier, unit_cost_inr, selling_price_inr, on_hand, allocated, lead_time, safety_days, max_days, daily_sales_pattern)
        ("INV-101", "Smart Barcode Scanner Pro", "Hardware", "Vindhya Smart Electronics", 3450.0, 5490.0, 14, 4, 10, 5, 45, 3),
        ("INV-102", "Thermal Shipping Label Roll (1000s)", "Packaging", "Sahyadri Packaging & Paper", 280.0, 495.0, 42, 8, 4, 5, 45, 11),
        ("INV-103", "Industrial Corrugated Box 18x14", "Packaging", "Sahyadri Packaging & Paper", 95.0, 165.0, 920, 40, 4, 5, 40, 10),
        ("INV-104", "Heavy-Duty Steel Shelf Bracket", "Warehouse", "Deccan Precision Components", 640.0, 1120.0, 185, 15, 6, 5, 45, 7),
        ("INV-105", "RFID Pallet Tag Pack (50-Pack)", "Hardware", "Vindhya Smart Electronics", 1850.0, 2990.0, 12, 2, 10, 6, 45, 3),
        ("INV-106", "Ergonomic Anti-Fatigue Mat", "Warehouse", "Kaveri Textile Mills", 1420.0, 2450.0, 260, 10, 9, 5, 40, 2),
        ("INV-107", "Brass Hydraulic Valve 3/4\"", "Industrial", "Deccan Precision Components", 1180.0, 1950.0, 96, 6, 6, 5, 45, 4),
        ("INV-108", "Canvas Utility Apron (Pack of 5)", "Apparel", "Kaveri Textile Mills", 920.0, 1590.0, 34, 4, 9, 5, 45, 3),
        ("INV-109", "IoT Cold-Chain Temp Sensor", "Hardware", "Vindhya Smart Electronics", 2750.0, 4490.0, 68, 8, 10, 6, 45, 2),
        ("INV-110", "Tamper-Evident Security Tape", "Packaging", "Sahyadri Packaging & Paper", 145.0, 260.0, 410, 20, 4, 5, 35, 4),
    ]

    sku_ids: dict[str, int] = {}
    for code, name, cat, sup_name, cost, price, on_hand, alloc, lt, sd, md, daily_avg in skus:
        created = _now_iso(-30)
        cur = conn.execute(
            """
            INSERT INTO skus (
                sku_code, name, category, supplier_id, unit_cost, selling_price,
                on_hand, allocated, lead_time_days, safety_stock_days, max_stock_days,
                holding_cost_pct, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.22, ?, ?)
            """,
            (code, name, cat, supplier_ids[sup_name], cost, price, on_hand, alloc, lt, sd, md, created, created),
        )
        sku_id = cur.lastrowid
        sku_ids[code] = sku_id

        # Seed realistic 30-day sales history across 6 checkpoints
        for day_offset, day_num in [(-28, 2), (-22, 8), (-16, 14), (-10, 20), (-5, 25), (-1, 29)]:
            qty = max(1, daily_avg * 5)
            actor = staff_id if day_num % 2 == 0 else manager_id
            conn.execute(
                """
                INSERT INTO stock_movements (sku_id, movement_type, quantity, unit_price_inr, note, sim_day, created_by, created_at)
                VALUES (?, 'sale', ?, ?, ?, ?, ?, ?)
                """,
                (
                    sku_id,
                    qty,
                    price,
                    f"Fulfilled customer dispatch batch (Day {day_num})",
                    day_num,
                    actor,
                    _now_iso(day_offset),
                ),
            )

        # Add an initial restock entry for some SKUs
        if code in {"INV-103", "INV-106", "INV-110"}:
            conn.execute(
                """
                INSERT INTO stock_movements (sku_id, movement_type, quantity, unit_price_inr, note, sim_day, created_by, created_at)
                VALUES (?, 'restock', ?, ?, ?, ?, ?, ?)
                """,
                (
                    sku_id,
                    120,
                    cost,
                    "Bulk quarterly replenishment intake",
                    12,
                    manager_id,
                    _now_iso(-18),
                ),
            )

    # Seed two purchase orders (1 PENDING, 1 RECEIVED) with created_by attribution
    po1_subtotal = round(3450.0 * 30 + 1850.0 * 25, 2)
    cur1 = conn.execute(
        """
        INSERT INTO purchase_orders (
            po_number, supplier_id, status, ordering_cost_inr, subtotal_inr, total_inr,
            expected_day, notes, created_by, created_at
        ) VALUES (?, ?, 'PENDING', ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "PO-2026-0104",
            supplier_ids["Vindhya Smart Electronics"],
            DEFAULT_ORDERING_COST_INR,
            po1_subtotal,
            po1_subtotal + DEFAULT_ORDERING_COST_INR,
            37,
            "Priority replenishment for hardware & RFID sensors",
            manager_id,
            _now_iso(-2),
        ),
    )
    po1_id = cur1.lastrowid
    conn.execute(
        "INSERT INTO po_items (po_id, sku_id, quantity, unit_cost_inr) VALUES (?, ?, ?, ?)",
        (po1_id, sku_ids["INV-101"], 30, 3450.0),
    )
    conn.execute(
        "INSERT INTO po_items (po_id, sku_id, quantity, unit_cost_inr) VALUES (?, ?, ?, ?)",
        (po1_id, sku_ids["INV-105"], 25, 1850.0),
    )

    po2_subtotal = round(640.0 * 80, 2)
    cur2 = conn.execute(
        """
        INSERT INTO purchase_orders (
            po_number, supplier_id, status, ordering_cost_inr, subtotal_inr, total_inr,
            expected_day, notes, created_by, created_at, received_at
        ) VALUES (?, ?, 'RECEIVED', ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "PO-2026-0098",
            supplier_ids["Deccan Precision Components"],
            DEFAULT_ORDERING_COST_INR,
            po2_subtotal,
            po2_subtotal + DEFAULT_ORDERING_COST_INR,
            24,
            "Monthly bracket restock received at Pune Hub",
            owner_id,
            _now_iso(-12),
            _now_iso(-6),
        ),
    )
    po2_id = cur2.lastrowid
    conn.execute(
        "INSERT INTO po_items (po_id, sku_id, quantity, unit_cost_inr) VALUES (?, ?, ?, ?)",
        (po2_id, sku_ids["INV-104"], 80, 640.0),
    )
