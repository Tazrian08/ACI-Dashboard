from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from backend.config import OPENING_DATE_STR
from tests.conftest import make_client, seed_user


def test_concurrent_sales_never_oversell(app, db_path: Path) -> None:
    seed_user(db_path, email="mgr@example.com", full_name="Mgr", role="manager")
    seed_user(db_path, email="emp1@example.com", full_name="Emp 1", role="employee")
    seed_user(db_path, email="emp2@example.com", full_name="Emp 2", role="employee")

    mgr = make_client(app, "mgr@example.com")

    for trial in range(5):
        code = f"CONC-{trial}"
        initial_stock = 3
        assert mgr.post(
            "/api/products",
            json={
                "code": code,
                "name": f"Limited Item {trial}",
                "category": "Piano",
                "opening_stock": initial_stock,
                "mrp": 50000,
            },
        ).status_code == 201

        def attempt_sale(email: str) -> int:
            client = make_client(app, email)
            res = client.post(
                "/api/transactions",
                json={
                    "product_code": code,
                    "type": "sale",
                    "units": 1,
                    "amount": 50000,
                    "transaction_date": OPENING_DATE_STR,
                },
            )
            return res.status_code

        emails = ["emp1@example.com", "emp2@example.com"] * 4  # 8 concurrent attempts for 3 units
        with ThreadPoolExecutor(max_workers=8) as pool:
            statuses = list(pool.map(attempt_sale, emails))

        succeeded = sum(1 for s in statuses if s == 201)
        conflicted = sum(1 for s in statuses if s == 409)
        assert succeeded == initial_stock, f"Trial {trial}: expected {initial_stock} successes, got {statuses}"
        assert conflicted == len(emails) - initial_stock

        products = mgr.get("/api/products").json()["products"]
        item = [p for p in products if p["code"] == code][0]
        assert item["current_stock"] == 0


def test_deleting_purchase_that_makes_stock_negative_fails(app, db_path: Path) -> None:
    seed_user(db_path, email="mgr@example.com", full_name="Mgr", role="manager")
    mgr = make_client(app, "mgr@example.com")

    assert mgr.post(
        "/api/products",
        json={"code": "DEL-CHK", "name": "Drum Kit", "category": "Drums", "opening_stock": 0, "mrp": 90000},
    ).status_code == 201

    pur = mgr.post(
        "/api/transactions",
        json={
            "product_code": "DEL-CHK",
            "type": "purchase",
            "units": 5,
            "amount": 350000,
            "transaction_date": OPENING_DATE_STR,
        },
    )
    assert pur.status_code == 201
    pur_id = pur.json()["transaction"]["id"]

    sale = mgr.post(
        "/api/transactions",
        json={
            "product_code": "DEL-CHK",
            "type": "sale",
            "units": 3,
            "amount": 270000,
            "transaction_date": OPENING_DATE_STR,
        },
    )
    assert sale.status_code == 201

    # Deleting the purchase of 5 would make stock = 0 - 3 = -3 -> must be rejected
    del_res = mgr.delete(f"/api/transactions/{pur_id}")
    assert del_res.status_code == 409

    products = mgr.get("/api/products").json()["products"]
    item = [p for p in products if p["code"] == "DEL-CHK"][0]
    assert item["current_stock"] == 2
