from __future__ import annotations

import io
from datetime import date, timedelta
from pathlib import Path

from openpyxl import Workbook

from backend.config import OPENING_DATE_STR
from backend.timeutil import period_bounds, today_dhaka
from tests.conftest import make_client, seed_user


def test_signup_ignores_role_and_pending_user_blocked(app, db_path: Path) -> None:
    anon = make_client(app)
    # Try privilege escalation on signup
    res = anon.post(
        "/api/auth/signup",
        json={
            "full_name": "New Person",
            "designation": "Sales Exec",
            "email": "new@example.com",
            "password": "Password123!",
            "role": "admin",
            "approved": True,
        },
    )
    assert res.status_code == 201
    user = res.json()["user"]
    assert user["role"] == "employee"
    assert user["approved"] is False

    # Pending user can check /me but cannot read or write any business data
    assert anon.get("/api/auth/me").status_code == 200
    assert anon.get("/api/tasks/mine").status_code == 403
    assert anon.get("/api/tasks").status_code == 403
    assert anon.get("/api/directory").status_code == 403
    assert anon.get("/api/performance").status_code == 403
    assert anon.get("/api/products").status_code == 403
    assert anon.get("/api/transactions").status_code == 403
    assert anon.post(
        "/api/tasks",
        json={"description": "Blocked", "priority": "high", "deadline": "2026-12-30"},
    ).status_code == 403
    assert anon.post(
        "/api/transactions",
        json={
            "product_code": "X",
            "type": "sale",
            "units": 1,
            "amount": 100,
            "transaction_date": OPENING_DATE_STR,
        },
    ).status_code == 403


def test_role_based_task_and_team_permissions(app, db_path: Path) -> None:
    admin_id = seed_user(db_path, email="admin@example.com", full_name="Admin User", role="admin")
    mgr_id = seed_user(db_path, email="mgr@example.com", full_name="Manager User", role="manager")
    emp1_id = seed_user(db_path, email="emp1@example.com", full_name="Emp One", role="employee")
    emp2_id = seed_user(db_path, email="emp2@example.com", full_name="Emp Two", role="employee")
    pending_id = seed_user(db_path, email="pend@example.com", full_name="Pending User", approved=False)

    admin = make_client(app, "admin@example.com")
    mgr = make_client(app, "mgr@example.com")
    emp1 = make_client(app, "emp1@example.com")
    emp2 = make_client(app, "emp2@example.com")

    # Employee creates task for self
    res = emp1.post(
        "/api/tasks",
        json={"description": "Own task", "priority": "medium", "deadline": "2026-12-30"},
    )
    assert res.status_code == 201
    own_task = res.json()["task"]
    assert own_task["added_by_label"] == "Self"
    assert own_task["assigned_to"] == emp1_id

    # Employee cannot assign task to someone else
    assert emp1.post(
        "/api/tasks",
        json={"description": "Sneaky", "priority": "high", "deadline": "2026-12-30", "assigned_to": emp2_id},
    ).status_code == 403

    # Manager cannot assign to pending user
    assert mgr.post(
        "/api/tasks",
        json={"description": "Pending", "priority": "low", "deadline": "2026-12-30", "assigned_to": pending_id},
    ).status_code == 400

    # Manager assigns task to emp1
    res = mgr.post(
        "/api/tasks",
        json={"description": "Assigned by manager", "priority": "high", "deadline": "2026-12-28", "assigned_to": emp1_id},
    )
    assert res.status_code == 201
    mgr_task = res.json()["task"]
    assert mgr_task["added_by_label"] == "Manager"

    # Emp2 cannot see emp1 tasks or change their status
    assert emp2.get("/api/tasks/mine").json()["tasks"] == []
    assert emp2.patch(f"/api/tasks/{own_task['id']}/status", json={"status": "completed"}).status_code == 403

    # Employee cannot edit details/deadline, delete, list all tasks, approve, or change roles
    assert emp1.get("/api/tasks").status_code == 403
    assert emp1.patch(f"/api/tasks/{mgr_task['id']}", json={"deadline": "2027-05-01"}).status_code == 403
    assert emp1.delete(f"/api/tasks/{own_task['id']}").status_code == 403
    assert emp1.get("/api/team").status_code == 403
    assert emp1.post(f"/api/team/{pending_id}/approve").status_code == 403
    assert emp1.patch(f"/api/team/{emp1_id}/role", json={"role": "admin"}).status_code == 403

    # Employee CAN update own task status; completed_at set and cleared
    r_done = emp1.patch(f"/api/tasks/{own_task['id']}/status", json={"status": "completed"})
    assert r_done.status_code == 200
    assert r_done.json()["task"]["completed_at"] is not None
    r_pend = emp1.patch(f"/api/tasks/{own_task['id']}/status", json={"status": "pending"})
    assert r_pend.status_code == 200
    assert r_pend.json()["task"]["completed_at"] is None

    # Manager approves pending user (role remains employee)
    r_app = mgr.post(f"/api/team/{pending_id}/approve")
    assert r_app.status_code == 200
    assert r_app.json()["user"]["approved"] is True
    assert r_app.json()["user"]["role"] == "employee"

    # Manager CANNOT change roles
    assert mgr.patch(f"/api/team/{emp1_id}/role", json={"role": "manager"}).status_code == 403

    # Admin CAN change roles, and cannot demote last approved admin
    r_role = admin.patch(f"/api/team/{emp1_id}/role", json={"role": "manager"})
    assert r_role.status_code == 200
    assert r_role.json()["user"]["role"] == "manager"
    assert admin.patch(f"/api/team/{admin_id}/role", json={"role": "employee"}).status_code == 409

    # Overdue check & sorting on manager view
    yesterday = (today_dhaka() - timedelta(days=1)).isoformat()
    today_s = today_dhaka().isoformat()
    mgr.post("/api/tasks", json={"description": "Overdue item", "priority": "low", "deadline": yesterday, "assigned_to": emp2_id})
    mgr.post("/api/tasks", json={"description": "Due today", "priority": "high", "deadline": today_s, "assigned_to": emp2_id})

    listed = mgr.get("/api/tasks").json()
    assert listed["summary"]["overdue"] >= 1
    due_today_item = [t for t in listed["tasks"] if t["description"] == "Due today"][0]
    overdue_item = [t for t in listed["tasks"] if t["description"] == "Overdue item"][0]
    assert due_today_item["is_overdue"] is False
    assert overdue_item["is_overdue"] is True
    # High priority comes before low priority
    priorities = [t["priority"] for t in listed["tasks"]]
    order = {"high": 0, "medium": 1, "low": 2}
    assert [order[p] for p in priorities] == sorted(order[p] for p in priorities)


def test_directory_hides_emails(app, db_path: Path) -> None:
    seed_user(db_path, email="secret@example.com", full_name="Alice", role="employee")
    client = make_client(app, "secret@example.com")
    users = client.get("/api/directory").json()["users"]
    assert len(users) == 1
    assert "email" not in users[0]
    assert "password_hash" not in users[0]


def test_performance_periods_and_capped_kpi_scores(app, db_path: Path) -> None:
    seed_user(db_path, email="mgr@example.com", full_name="Mgr", role="manager")
    emp1_id = seed_user(db_path, email="emp1@example.com", full_name="Emp 1", role="employee")
    emp2_id = seed_user(db_path, email="emp2@example.com", full_name="Emp 2", role="employee")

    mgr = make_client(app, "mgr@example.com")
    emp1 = make_client(app, "emp1@example.com")

    # Employee cannot view another employee's performance
    assert emp1.get(f"/api/performance?employee_id={emp2_id}").status_code == 403
    # Employee cannot create KPIs
    assert emp1.post(
        "/api/kpis",
        json={"employee_id": emp1_id, "title": "Hack", "period_type": "week", "target": 10, "actual": 10},
    ).status_code == 403

    # Verify Sunday-Saturday week bounds
    anchor = date(2026, 12, 29)  # Tuesday
    ws, we = period_bounds("week", anchor)
    assert ws == date(2026, 12, 27)  # Sunday
    assert we == date(2027, 1, 2)    # Saturday

    # Add two KPIs: one over-achieved (150% -> capped at 100%), one at 50%
    r1 = mgr.post(
        "/api/kpis",
        json={"employee_id": emp1_id, "title": "Units", "period_type": "week", "anchor_date": "2026-12-29", "target": 10, "actual": 15},
    )
    assert r1.status_code == 201
    assert r1.json()["kpi"]["score"] == 100.0

    r2 = mgr.post(
        "/api/kpis",
        json={"employee_id": emp1_id, "title": "Calls", "period_type": "week", "anchor_date": "2026-12-29", "target": 20, "actual": 10},
    )
    assert r2.status_code == 201
    assert r2.json()["kpi"]["score"] == 50.0

    perf = emp1.get("/api/performance?period_type=week&anchor_date=2026-12-29").json()
    assert perf["period"]["period_start"] == "2026-12-27"
    assert perf["period"]["period_end"] == "2027-01-02"
    assert perf["metrics"]["overall_kpi_score"] == 75.0
    assert perf["metrics"]["completion_pct"] is None
    assert perf["metrics"]["on_time_pct"] is None


def test_sales_validation_and_product_analytics(app, db_path: Path) -> None:
    seed_user(db_path, email="mgr@example.com", full_name="Mgr", role="manager")
    seed_user(db_path, email="emp@example.com", full_name="Emp", role="employee")
    mgr = make_client(app, "mgr@example.com")
    emp = make_client(app, "emp@example.com")

    # Manager creates products
    assert mgr.post(
        "/api/products",
        json={"code": "G-01", "name": "Guitar A", "category": "Guitar", "opening_stock": 15, "mrp": 12000},
    ).status_code == 201
    assert mgr.post(
        "/api/products",
        json={"code": "G-02", "name": "Guitar B", "category": "Guitar", "opening_stock": 3, "mrp": 15000},
    ).status_code == 201
    assert mgr.post(
        "/api/products",
        json={"code": "K-01", "name": "Keyboard", "category": "Keyboard", "opening_stock": 5, "mrp": 25000},
    ).status_code == 201

    # Reject pre-opening-date transaction
    assert emp.post(
        "/api/transactions",
        json={"product_code": "G-01", "type": "sale", "units": 1, "amount": 12000, "transaction_date": "2026-12-27"},
    ).status_code == 400

    # Reject invalid/negative units or amounts
    assert emp.post(
        "/api/transactions",
        json={"product_code": "G-01", "type": "sale", "units": 0, "amount": 0, "transaction_date": OPENING_DATE_STR},
    ).status_code == 422
    assert emp.post(
        "/api/transactions",
        json={"product_code": "G-01", "type": "sale", "units": 1, "amount": -5, "transaction_date": OPENING_DATE_STR},
    ).status_code == 422

    # Record sale exceeding stock fails
    assert emp.post(
        "/api/transactions",
        json={"product_code": "G-02", "type": "sale", "units": 4, "amount": 60000, "transaction_date": OPENING_DATE_STR},
    ).status_code == 409

    # Valid sales & purchase
    assert emp.post(
        "/api/transactions",
        json={"product_code": "G-01", "type": "sale", "units": 10, "amount": 120000, "transaction_date": OPENING_DATE_STR},
    ).status_code == 201
    r_pur = emp.post(
        "/api/transactions",
        json={"product_code": "G-02", "type": "purchase", "units": 2, "amount": 20000, "transaction_date": OPENING_DATE_STR},
    )
    assert r_pur.status_code == 201
    pur_id = r_pur.json()["transaction"]["id"]

    # Employee cannot delete transactions
    assert emp.delete(f"/api/transactions/{pur_id}").status_code == 403

    # Analytics: G-01 fast (10 sold), G-02 non-moving (0 sold), K-01 non-moving (0 sold)
    analytics = emp.get("/api/products?window_days=90&fast_threshold=10&low_stock_threshold=3").json()
    by_code = {p["code"]: p for p in analytics["products"]}
    assert by_code["G-01"]["movement"] == "fast"
    assert by_code["G-01"]["current_stock"] == 5
    assert by_code["G-02"]["movement"] == "non_moving"
    assert by_code["G-02"]["current_stock"] == 5

    # Popular product per category
    leaders = {entry["category"]: entry["product"] for entry in analytics["popular_by_category"]}
    assert leaders["Guitar"]["code"] == "G-01"
    assert leaders["Keyboard"] is None


def test_import_preview_and_atomic_commit_xlsx_and_csv(app, db_path: Path) -> None:
    seed_user(db_path, email="mgr@example.com", full_name="Mgr", role="manager")
    seed_user(db_path, email="emp@example.com", full_name="Emp", role="employee")
    mgr = make_client(app, "mgr@example.com")
    emp = make_client(app, "emp@example.com")

    # Build in-memory XLSX stock file
    wb = Workbook()
    ws = wb.active
    ws.append(["Product Code", "Opening Stock"])
    ws.append(["YAM-1", 12])
    ws.append(["YAM-2", 4])
    ws.append(["ONLY-STOCK", 2])
    buf = io.BytesIO()
    wb.save(buf)
    xlsx_bytes = buf.getvalue()

    # CSV product list
    csv_bytes = (
        "SKU,Product Name,Category,MRP\n"
        "YAM-1,Yamaha P-45,Digital Piano,58000\n"
        "YAM-2,Yamaha F310,Acoustic Guitar,16500\n"
        "ONLY-LIST,Yamaha C40,Classical Guitar,14000\n"
    ).encode("utf-8")

    # Employee cannot import
    assert emp.post(
        "/api/products/import/preview",
        files={"product_file": ("products.csv", csv_bytes, "text/csv")},
    ).status_code == 403

    preview = mgr.post(
        "/api/products/import/preview",
        files={
            "stock_file": ("stock.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            "product_file": ("products.csv", csv_bytes, "text/csv"),
        },
    )
    assert preview.status_code == 200, preview.text
    payload = preview.json()
    assert payload["summary"]["total"] == 4
    rows_by_code = {r["code"]: r for r in payload["rows"]}
    assert rows_by_code["YAM-1"]["status"] == "valid"
    assert rows_by_code["YAM-1"]["opening_stock"] == 12
    assert rows_by_code["YAM-1"]["mrp"] == 58000.0
    assert rows_by_code["ONLY-STOCK"]["status"] == "error"  # missing name & MRP
    assert rows_by_code["ONLY-LIST"]["status"] == "warning"  # missing stock -> defaulted 0

    importable = [
        {k: r[k] for k in ("code", "name", "category", "opening_stock", "mrp")}
        for r in payload["rows"]
        if r["status"] != "error"
    ]
    commit = mgr.post("/api/products/import/commit", json={"rows": importable})
    assert commit.status_code == 200
    assert commit.json()["created"] == 3
