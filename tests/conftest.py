from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.db import init_db, write_db
from backend.security import hash_password
from backend.timeutil import now_utc_iso


@pytest.fixture()
def db_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "test_app.db"
    monkeypatch.setenv("APP_DB_PATH", str(path))
    monkeypatch.delenv("APP_SECURE_COOKIES", raising=False)
    init_db(path)
    return path


@pytest.fixture()
def app(db_path: Path):
    return create_app()


def seed_user(
    db_path: Path,
    *,
    email: str,
    password: str = "Password123!",
    full_name: str,
    designation: str = "Staff",
    role: str = "employee",
    approved: bool = True,
) -> int:
    now = now_utc_iso()
    with write_db(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO users (email, password_hash, full_name, designation, role, approved, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                email.lower(),
                hash_password(password),
                full_name,
                designation,
                role,
                1 if approved else 0,
                now,
                now,
            ),
        )
        return int(cur.lastrowid)


def make_client(app, email: str | None = None, password: str = "Password123!") -> TestClient:
    client = TestClient(app)
    if email:
        res = client.post("/api/auth/login", json={"email": email, "password": password})
        assert res.status_code == 200, res.text
    return client
