"""End-to-end API, RBAC authentication, currency CSV export, and UI tests."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient


class TestInventraAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_inventra.db"
        os.environ["INVENTRA_DB_PATH"] = str(self.db_path)

        from database import init_db
        from main import app

        init_db(self.db_path, seed=True)
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()
        os.environ.pop("INVENTRA_DB_PATH", None)
        self.tmp_dir.cleanup()

    def _login(self, email: str, password: str) -> dict:
        resp = self.client.post("/api/auth/login", json={"email": email, "password": password})
        self.assertEqual(resp.status_code, 200, resp.text)
        return resp.json()

    def test_unauthenticated_401_and_invalid_login(self) -> None:
        for endpoint in ("/api/auth/me", "/api/dashboard", "/api/skus", "/api/export/inventory.csv"):
            r = self.client.get(endpoint)
            self.assertEqual(r.status_code, 401, f"Expected 401 on {endpoint}")

        bad = self.client.post(
            "/api/auth/login",
            json={"email": "owner@harborgoods.in", "password": "WrongPassword!"},
        )
        self.assertEqual(bad.status_code, 401)

    def test_staff_403_vs_allowed_sales_logging_and_attribution(self) -> None:
        login_data = self._login("staff@harborgoods.in", "Staff@2026")
        self.assertEqual(login_data["user"]["role"], "STAFF")

        # Forbidden manager-only mutations
        r_create_sku = self.client.post(
            "/api/skus",
            json={
                "sku_code": "INV-999",
                "name": "Forbidden Item",
                "category": "Hardware",
                "supplier_id": 1,
                "unit_cost": 500,
                "selling_price": 900,
                "on_hand": 10,
            },
        )
        self.assertEqual(r_create_sku.status_code, 403)

        r_po = self.client.post(
            "/api/purchase-orders",
            json={"supplier_id": 1, "items": [{"sku_id": 1, "quantity": 5}]},
        )
        self.assertEqual(r_po.status_code, 403)

        r_adv = self.client.post("/api/sim/advance", json={"days": 1})
        self.assertEqual(r_adv.status_code, 403)

        # Allowed: view dashboard, run what-if, log a sale with created_by attribution
        dash = self.client.get("/api/dashboard")
        self.assertEqual(dash.status_code, 200)
        first_sku = dash.json()["skus"][0]

        mv_resp = self.client.post(
            "/api/movements",
            json={
                "sku_id": first_sku["id"],
                "movement_type": "sale",
                "quantity": 1,
                "note": "Counter dispatch by staff",
            },
        )
        self.assertEqual(mv_resp.status_code, 201, mv_resp.text)
        mv = mv_resp.json()["movement"]
        self.assertEqual(mv["performed_by"], "Rohan Kulkarni")
        self.assertEqual(mv["performed_by_role"], "STAFF")

    def test_logout_revokes_session(self) -> None:
        self._login("owner@harborgoods.in", "StockPulse@2026")
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)

        out = self.client.post("/api/auth/logout")
        self.assertEqual(out.status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

    def test_registration_creates_user_and_session(self) -> None:
        reg = self.client.post(
            "/api/auth/register",
            json={
                "name": "Ananya Iyer",
                "email": "ananya@harborgoods.in",
                "password": "StrongPass@123",
                "role": "MANAGER",
                "business_name": "Harbor Goods India Pvt. Ltd.",
            },
        )
        self.assertEqual(reg.status_code, 201, reg.text)
        self.assertEqual(reg.json()["user"]["role"], "MANAGER")
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)

    def test_sku_crud_and_po_lifecycle_with_attribution(self) -> None:
        self._login("manager@harborgoods.in", "Manager@2026")

        # Create SKU
        created = self.client.post(
            "/api/skus",
            json={
                "sku_code": "INV-777",
                "name": "Precision Digital Scale",
                "category": "Hardware",
                "supplier_id": 1,
                "unit_cost": 1700.0,
                "selling_price": 2950.0,
                "on_hand": 20,
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        sku = created.json()["sku"]
        sku_id = sku["id"]

        # Update SKU
        updated = self.client.put(f"/api/skus/{sku_id}", json={"on_hand": 25})
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["sku"]["on_hand"], 25)

        # Create PO (defaults to ₹1,500 ordering cost)
        po_resp = self.client.post(
            "/api/purchase-orders",
            json={"supplier_id": 1, "items": [{"sku_id": sku_id, "quantity": 10}], "notes": "Test PO"},
        )
        self.assertEqual(po_resp.status_code, 201, po_resp.text)
        po = po_resp.json()["purchase_order"]
        self.assertEqual(po["ordering_cost_inr"], 1500.0)
        self.assertEqual(po["total_inr"], 1700.0 * 10 + 1500.0)
        self.assertEqual(po["created_by_name"], "Priya Nair")

        # Receive PO -> increments stock
        recv = self.client.post(f"/api/purchase-orders/{po['id']}/receive")
        self.assertEqual(recv.status_code, 200)
        self.assertEqual(recv.json()["purchase_order"]["status"], "RECEIVED")

        skus_after = self.client.get("/api/skus", params={"search": "INV-777"}).json()["skus"]
        self.assertEqual(skus_after[0]["on_hand"], 35)

        # Delete SKU
        deleted = self.client.delete(f"/api/skus/{sku_id}")
        self.assertEqual(deleted.status_code, 200)

    def test_what_if_and_inr_usd_csv_export(self) -> None:
        self._login("owner@harborgoods.in", "StockPulse@2026")

        sim = self.client.post(
            "/api/what-if",
            json={"discount_pct": 15, "demand_lift_pct": 30, "horizon_days": 30},
        )
        self.assertEqual(sim.status_code, 200)
        self.assertIn("capital_freed_inr", sim.json())

        csv_inr = self.client.get("/api/export/inventory.csv?currency=INR")
        self.assertEqual(csv_inr.status_code, 200)
        self.assertIn("Inventory Value (INR)", csv_inr.text)
        self.assertIn("Excess Capital (INR)", csv_inr.text)

        csv_usd = self.client.get("/api/export/inventory.csv?currency=USD")
        self.assertEqual(csv_usd.status_code, 200)
        self.assertIn("Inventory Value (USD)", csv_usd.text)
        self.assertIn("Excess Capital (USD)", csv_usd.text)

    def test_frontend_serves_inventra360_ui_and_footer(self) -> None:
        html = self.client.get("/").text
        self.assertIn("INVENTRA", html)
        self.assertIn("btn-currency-toggle", html)
        self.assertIn("inventra-footer", html)
        self.assertIn("auth-screen", html)

    def test_bearer_token_auth_and_sim_advance_reset(self) -> None:
        login = self._login("owner@harborgoods.in", "StockPulse@2026")
        token = login["token"]
        self.client.cookies.clear()

        me = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["user"]["email"], "owner@harborgoods.in")

        adv = self.client.post(
            "/api/sim/advance",
            json={"days": 2},
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(adv.status_code, 200)
        self.assertEqual(adv.json()["sim_day"], 32)

        rst = self.client.post("/api/sim/reset", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(rst.status_code, 200)
        self.assertEqual(rst.json()["sim_day"], 30)

    def test_zero_quantity_movement_rejected(self) -> None:
        self._login("staff@harborgoods.in", "Staff@2026")
        bad = self.client.post(
            "/api/movements",
            json={"sku_id": 1, "movement_type": "adjustment", "quantity": 0},
        )
        self.assertEqual(bad.status_code, 422)


if __name__ == "__main__":
    unittest.main()
