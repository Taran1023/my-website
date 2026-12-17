"""FastAPI backend for INVENTRA 360 (StockPulse Inventory Intelligence Engine)."""

from __future__ import annotations

import csv
import io
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from analytics import compute_dashboard_summary, compute_sku_metrics, simulate_what_if
from auth import (
    SESSION_COOKIE_NAME,
    SESSION_TTL_DAYS,
    authenticate_user,
    create_session,
    get_user_by_token,
    register_user,
    revoke_session,
)
from database import (
    DEFAULT_ORDERING_COST_INR,
    USD_TO_INR_RATE,
    db_session,
    init_db,
    seed_demo_data,
)
from models import (
    AdvanceDayRequest,
    LoginRequest,
    MovementCreate,
    POCreate,
    RegisterRequest,
    SKUCreate,
    SKUUpdate,
    WhatIfRequest,
)

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db(seed=True)
    yield


app = FastAPI(
    title="INVENTRA 360",
    description="SaaS Inventory Intelligence, Replenishment & Capital Optimization Platform",
    version="2.4.0",
    lifespan=lifespan,
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _extract_token(request: Request) -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if token:
            return token
    return request.cookies.get(SESSION_COOKIE_NAME)


def get_current_user(request: Request) -> dict[str, Any]:
    token = _extract_token(request)
    with db_session() as conn:
        user = get_user_by_token(conn, token)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please sign in.",
        )
    return user


def require_roles(*allowed_roles: str) -> Callable[..., dict[str, Any]]:
    def _dep(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        if user["role"] not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permission denied. Required role: {', '.join(allowed_roles)}.",
            )
        return user

    return _dep


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_TTL_DAYS * 24 * 60 * 60,
        httponly=True,
        samesite="lax",
        path="/",
    )


def _fetch_state(conn: sqlite3.Connection) -> tuple[int, float]:
    rows = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM app_state").fetchall()}
    sim_day = int(rows.get("sim_day", "30"))
    ordering_cost = float(rows.get("ordering_cost_inr", str(DEFAULT_ORDERING_COST_INR)))
    return sim_day, ordering_cost


def _fetch_enriched_skus(conn: sqlite3.Connection) -> tuple[list[dict[str, Any]], int, float]:
    sim_day, ordering_cost = _fetch_state(conn)
    sku_rows = conn.execute(
        """
        SELECT s.*, sup.name AS supplier_name, sup.contact_email AS supplier_email,
               sup.min_order_value_inr AS supplier_min_order_inr
        FROM skus s
        JOIN suppliers sup ON sup.id = s.supplier_id
        ORDER BY s.sku_code ASC
        """
    ).fetchall()
    movement_rows = conn.execute("SELECT * FROM stock_movements").fetchall()
    skus = [dict(r) for r in sku_rows]
    movements = [dict(r) for r in movement_rows]
    enriched = compute_sku_metrics(skus, movements, sim_day, ordering_cost)
    return enriched, sim_day, ordering_cost


def _fetch_purchase_orders(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    po_rows = conn.execute(
        """
        SELECT po.*, sup.name AS supplier_name,
               u.name AS created_by_name, u.role AS created_by_role
        FROM purchase_orders po
        JOIN suppliers sup ON sup.id = po.supplier_id
        LEFT JOIN users u ON u.id = po.created_by
        ORDER BY po.id DESC
        """
    ).fetchall()

    result: list[dict[str, Any]] = []
    for po in po_rows:
        items = conn.execute(
            """
            SELECT pi.*, s.sku_code, s.name AS sku_name
            FROM po_items pi
            JOIN skus s ON s.id = pi.sku_id
            WHERE pi.po_id = ?
            """,
            (po["id"],),
        ).fetchall()
        po_dict = dict(po)
        po_dict["items"] = [dict(i) for i in items]
        result.append(po_dict)
    return result


def _fetch_movements(conn: sqlite3.Connection, limit: int = 80) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT m.*, s.sku_code, s.name AS sku_name,
               u.name AS performed_by, u.role AS performed_by_role
        FROM stock_movements m
        JOIN skus s ON s.id = m.sku_id
        LEFT JOIN users u ON u.id = m.created_by
        ORDER BY m.id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Root & Health
# ---------------------------------------------------------------------------


@app.get("/", include_in_schema=False)
def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health_check() -> dict[str, Any]:
    return {"status": "operational", "service": "INVENTRA 360", "currency_base": "INR"}


# ---------------------------------------------------------------------------
# Authentication Endpoints
# ---------------------------------------------------------------------------


@app.get("/api/auth/me")
def auth_me(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    return {"user": user}


@app.post("/api/auth/login")
def auth_login(payload: LoginRequest, response: Response) -> dict[str, Any]:
    with db_session() as conn:
        user = authenticate_user(conn, payload.email, payload.password)
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password.",
            )
        raw_token, _ = create_session(conn, user["id"])

    _set_session_cookie(response, raw_token)
    return {"user": user, "token": raw_token}


@app.post("/api/auth/register", status_code=status.HTTP_201_CREATED)
def auth_register(payload: RegisterRequest, response: Response) -> dict[str, Any]:
    with db_session() as conn:
        try:
            user = register_user(
                conn,
                name=payload.name,
                email=payload.email,
                password=payload.password,
                role=payload.role,
                business_name=payload.business_name,
            )
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        raw_token, _ = create_session(conn, user["id"])

    _set_session_cookie(response, raw_token)
    return {"user": user, "token": raw_token}


@app.post("/api/auth/logout")
def auth_logout(request: Request, response: Response) -> dict[str, bool]:
    token = _extract_token(request)
    with db_session() as conn:
        revoke_session(conn, token)
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"ok": True}


# ---------------------------------------------------------------------------
# Dashboard & SKU Endpoints
# ---------------------------------------------------------------------------


@app.get("/api/dashboard")
def get_dashboard(_: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    with db_session() as conn:
        skus, sim_day, ordering_cost = _fetch_enriched_skus(conn)
        suppliers = [dict(r) for r in conn.execute("SELECT * FROM suppliers ORDER BY name").fetchall()]
        purchase_orders = _fetch_purchase_orders(conn)
        movements = _fetch_movements(conn, limit=60)

    summary = compute_dashboard_summary(skus, suppliers, purchase_orders, sim_day, ordering_cost)
    return {
        "summary": summary,
        "skus": skus,
        "purchase_orders": purchase_orders,
        "movements": movements,
        "suppliers": suppliers,
    }


@app.get("/api/skus")
def list_skus(
    search: str = Query(default=""),
    status_filter: str = Query(default="", alias="status"),
    category: str = Query(default=""),
    _: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    with db_session() as conn:
        skus, sim_day, _ = _fetch_enriched_skus(conn)

    q = search.strip().lower()
    if q:
        skus = [
            s
            for s in skus
            if q in s["sku_code"].lower() or q in s["name"].lower() or q in s["category"].lower()
        ]
    if status_filter:
        skus = [s for s in skus if s["status"].lower() == status_filter.strip().lower()]
    if category:
        skus = [s for s in skus if s["category"].lower() == category.strip().lower()]

    return {"sim_day": sim_day, "skus": skus}


@app.post("/api/skus", status_code=status.HTTP_201_CREATED)
def create_sku(
    payload: SKUCreate,
    user: dict[str, Any] = Depends(require_roles("OWNER", "MANAGER")),
) -> dict[str, Any]:
    now = _now_iso()
    with db_session() as conn:
        sup = conn.execute("SELECT id FROM suppliers WHERE id = ?", (payload.supplier_id,)).fetchone()
        if sup is None:
            raise HTTPException(status_code=404, detail="Supplier not found.")
        try:
            cur = conn.execute(
                """
                INSERT INTO skus (
                    sku_code, name, category, supplier_id, unit_cost, selling_price,
                    on_hand, allocated, lead_time_days, safety_stock_days, max_stock_days,
                    holding_cost_pct, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.22, ?, ?)
                """,
                (
                    payload.sku_code.strip().upper(),
                    payload.name.strip(),
                    payload.category.strip(),
                    payload.supplier_id,
                    round(payload.unit_cost, 2),
                    round(payload.selling_price, 2),
                    payload.on_hand,
                    payload.allocated,
                    payload.lead_time_days,
                    payload.safety_stock_days,
                    payload.max_stock_days,
                    now,
                    now,
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail="SKU code already exists.") from exc

        sku_id = cur.lastrowid
        if payload.on_hand > 0:
            sim_day, _ = _fetch_state(conn)
            conn.execute(
                """
                INSERT INTO stock_movements (sku_id, movement_type, quantity, unit_price_inr, note, sim_day, created_by, created_at)
                VALUES (?, 'restock', ?, ?, ?, ?, ?, ?)
                """,
                (
                    sku_id,
                    payload.on_hand,
                    round(payload.unit_cost, 2),
                    "Initial SKU opening stock",
                    sim_day,
                    user["id"],
                    now,
                ),
            )

        skus, _, _ = _fetch_enriched_skus(conn)
        created = next(s for s in skus if s["id"] == sku_id)
    return {"sku": created}


@app.put("/api/skus/{sku_id}")
def update_sku(
    sku_id: int,
    payload: SKUUpdate,
    _: dict[str, Any] = Depends(require_roles("OWNER", "MANAGER")),
) -> dict[str, Any]:
    updates = payload.model_dump(exclude_unset=True)
    if not updates:
        raise HTTPException(status_code=400, detail="No fields supplied for update.")

    with db_session() as conn:
        existing = conn.execute("SELECT * FROM skus WHERE id = ?", (sku_id,)).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="SKU not found.")

        if "supplier_id" in updates:
            sup = conn.execute("SELECT id FROM suppliers WHERE id = ?", (updates["supplier_id"],)).fetchone()
            if sup is None:
                raise HTTPException(status_code=404, detail="Supplier not found.")

        updates["updated_at"] = _now_iso()
        set_clause = ", ".join(f"{col} = ?" for col in updates.keys())
        values = list(updates.values()) + [sku_id]
        conn.execute(f"UPDATE skus SET {set_clause} WHERE id = ?", values)

        skus, _, _ = _fetch_enriched_skus(conn)
        updated = next(s for s in skus if s["id"] == sku_id)
    return {"sku": updated}


@app.delete("/api/skus/{sku_id}")
def delete_sku(
    sku_id: int,
    _: dict[str, Any] = Depends(require_roles("OWNER", "MANAGER")),
) -> dict[str, bool]:
    with db_session() as conn:
        cur = conn.execute("DELETE FROM skus WHERE id = ?", (sku_id,))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="SKU not found.")
    return {"ok": True}


# ---------------------------------------------------------------------------
# Stock Movements & Activity Log
# ---------------------------------------------------------------------------


@app.get("/api/movements")
def list_movements(
    limit: int = Query(default=60, ge=1, le=250),
    _: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    with db_session() as conn:
        movements = _fetch_movements(conn, limit=limit)
    return {"movements": movements}


@app.post("/api/movements", status_code=status.HTTP_201_CREATED)
def record_movement(
    payload: MovementCreate,
    user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    with db_session() as conn:
        sku = conn.execute("SELECT * FROM skus WHERE id = ?", (payload.sku_id,)).fetchone()
        if sku is None:
            raise HTTPException(status_code=404, detail="SKU not found.")

        on_hand = int(sku["on_hand"])
        qty = payload.quantity
        if payload.movement_type == "sale":
            if qty <= 0:
                raise HTTPException(status_code=400, detail="Sale quantity must be positive.")
            if qty > on_hand:
                raise HTTPException(
                    status_code=400,
                    detail=f"Insufficient stock on hand ({on_hand} available).",
                )
            new_on_hand = on_hand - qty
            unit_price_inr = float(sku["selling_price"])
        elif payload.movement_type == "restock":
            if qty <= 0:
                raise HTTPException(status_code=400, detail="Restock quantity must be positive.")
            new_on_hand = on_hand + qty
            unit_price_inr = float(sku["unit_cost"])
        else:
            new_on_hand = on_hand + qty
            if new_on_hand < 0:
                raise HTTPException(status_code=400, detail="Adjustment cannot reduce stock below 0.")
            unit_price_inr = float(sku["unit_cost"])

        now = _now_iso()
        sim_day, _ = _fetch_state(conn)
        conn.execute(
            "UPDATE skus SET on_hand = ?, updated_at = ? WHERE id = ?",
            (new_on_hand, now, payload.sku_id),
        )
        cur = conn.execute(
            """
            INSERT INTO stock_movements (
                sku_id, movement_type, quantity, unit_price_inr, note, sim_day, created_by, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.sku_id,
                payload.movement_type,
                abs(qty) if payload.movement_type != "adjustment" else qty,
                unit_price_inr,
                payload.note.strip() or f"{payload.movement_type.title()} recorded",
                sim_day,
                user["id"],
                now,
            ),
        )
        mv = conn.execute(
            """
            SELECT m.*, s.sku_code, s.name AS sku_name,
                   u.name AS performed_by, u.role AS performed_by_role
            FROM stock_movements m
            JOIN skus s ON s.id = m.sku_id
            LEFT JOIN users u ON u.id = m.created_by
            WHERE m.id = ?
            """,
            (cur.lastrowid,),
        ).fetchone()
    return {"movement": dict(mv), "on_hand": new_on_hand}


# ---------------------------------------------------------------------------
# Purchase Orders
# ---------------------------------------------------------------------------


@app.get("/api/purchase-orders")
def list_purchase_orders(_: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    with db_session() as conn:
        pos = _fetch_purchase_orders(conn)
    return {"purchase_orders": pos}


@app.post("/api/purchase-orders", status_code=status.HTTP_201_CREATED)
def create_purchase_order(
    payload: POCreate,
    user: dict[str, Any] = Depends(require_roles("OWNER", "MANAGER")),
) -> dict[str, Any]:
    with db_session() as conn:
        sup = conn.execute("SELECT * FROM suppliers WHERE id = ?", (payload.supplier_id,)).fetchone()
        if sup is None:
            raise HTTPException(status_code=404, detail="Supplier not found.")

        sim_day, default_ordering = _fetch_state(conn)
        ordering_cost = payload.ordering_cost_inr if payload.ordering_cost_inr is not None else default_ordering

        line_items: list[tuple[int, int, float]] = []
        subtotal = 0.0
        for item in payload.items:
            sku = conn.execute("SELECT * FROM skus WHERE id = ?", (item.sku_id,)).fetchone()
            if sku is None:
                raise HTTPException(status_code=404, detail=f"SKU id {item.sku_id} not found.")
            unit_cost = float(sku["unit_cost"])
            subtotal += unit_cost * item.quantity
            line_items.append((item.sku_id, item.quantity, unit_cost))

        subtotal = round(subtotal, 2)
        total = round(subtotal + ordering_cost, 2)
        next_seq = conn.execute("SELECT COALESCE(MAX(id), 0) + 105 AS seq FROM purchase_orders").fetchone()["seq"]
        po_number = f"PO-2026-{next_seq:04d}"
        expected_day = sim_day + int(sup["lead_time_days"])
        now = _now_iso()

        cur = conn.execute(
            """
            INSERT INTO purchase_orders (
                po_number, supplier_id, status, ordering_cost_inr, subtotal_inr, total_inr,
                expected_day, notes, created_by, created_at
            ) VALUES (?, ?, 'PENDING', ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                po_number,
                payload.supplier_id,
                round(ordering_cost, 2),
                subtotal,
                total,
                expected_day,
                payload.notes.strip() or f"Replenishment order to {sup['name']}",
                user["id"],
                now,
            ),
        )
        po_id = cur.lastrowid
        for sku_id, qty, unit_cost in line_items:
            conn.execute(
                "INSERT INTO po_items (po_id, sku_id, quantity, unit_cost_inr) VALUES (?, ?, ?, ?)",
                (po_id, sku_id, qty, unit_cost),
            )

        pos = _fetch_purchase_orders(conn)
        created_po = next(p for p in pos if p["id"] == po_id)
    return {"purchase_order": created_po}


@app.post("/api/purchase-orders/{po_id}/receive")
def receive_purchase_order(
    po_id: int,
    user: dict[str, Any] = Depends(require_roles("OWNER", "MANAGER")),
) -> dict[str, Any]:
    with db_session() as conn:
        po = conn.execute("SELECT * FROM purchase_orders WHERE id = ?", (po_id,)).fetchone()
        if po is None:
            raise HTTPException(status_code=404, detail="Purchase order not found.")
        if po["status"] != "PENDING":
            raise HTTPException(status_code=400, detail=f"PO is already {po['status']}.")

        items = conn.execute("SELECT * FROM po_items WHERE po_id = ?", (po_id,)).fetchall()
        now = _now_iso()
        sim_day, _ = _fetch_state(conn)

        for item in items:
            conn.execute(
                "UPDATE skus SET on_hand = on_hand + ?, updated_at = ? WHERE id = ?",
                (item["quantity"], now, item["sku_id"]),
            )
            conn.execute(
                """
                INSERT INTO stock_movements (
                    sku_id, movement_type, quantity, unit_price_inr, note, sim_day, created_by, created_at
                ) VALUES (?, 'restock', ?, ?, ?, ?, ?, ?)
                """,
                (
                    item["sku_id"],
                    item["quantity"],
                    item["unit_cost_inr"],
                    f"Received {po['po_number']}",
                    sim_day,
                    user["id"],
                    now,
                ),
            )

        conn.execute(
            "UPDATE purchase_orders SET status = 'RECEIVED', received_at = ? WHERE id = ?",
            (now, po_id),
        )
        pos = _fetch_purchase_orders(conn)
        updated_po = next(p for p in pos if p["id"] == po_id)
    return {"purchase_order": updated_po}


@app.post("/api/purchase-orders/{po_id}/cancel")
def cancel_purchase_order(
    po_id: int,
    _: dict[str, Any] = Depends(require_roles("OWNER", "MANAGER")),
) -> dict[str, Any]:
    with db_session() as conn:
        po = conn.execute("SELECT * FROM purchase_orders WHERE id = ?", (po_id,)).fetchone()
        if po is None:
            raise HTTPException(status_code=404, detail="Purchase order not found.")
        if po["status"] != "PENDING":
            raise HTTPException(status_code=400, detail=f"Cannot cancel a {po['status']} purchase order.")
        conn.execute("UPDATE purchase_orders SET status = 'CANCELLED' WHERE id = ?", (po_id,))
        pos = _fetch_purchase_orders(conn)
        updated_po = next(p for p in pos if p["id"] == po_id)
    return {"purchase_order": updated_po}


# ---------------------------------------------------------------------------
# What-If Simulation, Day Advance, Reset & CSV Export
# ---------------------------------------------------------------------------


@app.post("/api/what-if")
def run_what_if(
    payload: WhatIfRequest,
    _: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    with db_session() as conn:
        skus, _, _ = _fetch_enriched_skus(conn)
    result = simulate_what_if(
        skus,
        discount_pct=payload.discount_pct,
        demand_lift_pct=payload.demand_lift_pct,
        horizon_days=payload.horizon_days,
        sku_id=payload.sku_id,
    )
    return result


@app.post("/api/sim/advance")
def advance_simulated_day(
    payload: AdvanceDayRequest,
    user: dict[str, Any] = Depends(require_roles("OWNER", "MANAGER")),
) -> dict[str, Any]:
    with db_session() as conn:
        skus, sim_day, _ = _fetch_enriched_skus(conn)
        new_day = sim_day + payload.days
        now = _now_iso()

        # Simulate realistic demand consumption across active SKUs
        for s in skus:
            daily = max(0, round(float(s["avg_daily_demand"])))
            if daily <= 0:
                continue
            consume = min(int(s["on_hand"]), daily * payload.days)
            if consume > 0:
                conn.execute(
                    "UPDATE skus SET on_hand = on_hand - ?, updated_at = ? WHERE id = ?",
                    (consume, now, s["id"]),
                )
                conn.execute(
                    """
                    INSERT INTO stock_movements (
                        sku_id, movement_type, quantity, unit_price_inr, note, sim_day, created_by, created_at
                    ) VALUES (?, 'sale', ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        s["id"],
                        consume,
                        s["selling_price"],
                        f"Simulated daily demand (Day {new_day})",
                        new_day,
                        user["id"],
                        now,
                    ),
                )

        conn.execute("UPDATE app_state SET value = ? WHERE key = 'sim_day'", (str(new_day),))
    return {"sim_day": new_day}


@app.post("/api/sim/reset")
def reset_demo_data(
    _: dict[str, Any] = Depends(require_roles("OWNER", "MANAGER")),
) -> dict[str, Any]:
    with db_session() as conn:
        seed_demo_data(conn, force_reset=True)
        sim_day, _ = _fetch_state(conn)
    return {"ok": True, "sim_day": sim_day}


@app.get("/api/export/inventory.csv")
def export_inventory_csv(
    currency: str = Query(default="INR"),
    _: dict[str, Any] = Depends(get_current_user),
) -> StreamingResponse:
    active_currency = currency.strip().upper()
    if active_currency not in {"INR", "USD"}:
        raise HTTPException(status_code=400, detail="Unsupported currency. Use INR or USD.")

    divisor = USD_TO_INR_RATE if active_currency == "USD" else 1.0

    with db_session() as conn:
        skus, _, _ = _fetch_enriched_skus(conn)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "SKU Code",
            "Name",
            "Category",
            "Supplier",
            "ABC Class",
            "Status",
            "On Hand",
            "Available",
            "Avg Daily Demand",
            "Days of Supply",
            f"Unit Cost ({active_currency})",
            f"Selling Price ({active_currency})",
            f"Inventory Value ({active_currency})",
            f"Excess Capital ({active_currency})",
            "Suggested Reorder Qty",
        ]
    )

    for s in skus:
        writer.writerow(
            [
                s["sku_code"],
                s["name"],
                s["category"],
                s["supplier_name"],
                s["abc_class"],
                s["status"],
                s["on_hand"],
                s["available"],
                s["avg_daily_demand"],
                s["days_of_supply"],
                f"{float(s['unit_cost']) / divisor:.2f}",
                f"{float(s['selling_price']) / divisor:.2f}",
                f"{float(s['inventory_value_inr']) / divisor:.2f}",
                f"{float(s['excess_capital_inr']) / divisor:.2f}",
                s["suggested_reorder_qty"],
            ]
        )

    output.seek(0)
    headers = {
        "Content-Disposition": f'attachment; filename="inventra360_inventory_{active_currency.lower()}.csv"'
    }
    return StreamingResponse(iter([output.getvalue()]), media_type="text/csv", headers=headers)
