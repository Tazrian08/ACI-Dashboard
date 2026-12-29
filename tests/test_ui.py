from __future__ import annotations

import os
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn

from backend.app import create_app
from backend.db import init_db
from tests.conftest import seed_user


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_browser_smoke_flow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pw = pytest.importorskip("playwright.sync_api")

    db_path = tmp_path / "ui_test.db"
    monkeypatch.setenv("APP_DB_PATH", str(db_path))
    monkeypatch.delenv("APP_SECURE_COOKIES", raising=False)
    init_db(db_path)

    seed_user(db_path, email="admin@example.com", full_name="Admin User", designation="Head", role="admin")

    app = create_app()
    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    for _ in range(50):
        if server.started:
            break
        time.sleep(0.05)
    assert server.started, "Test server failed to start"

    base_url = f"http://127.0.0.1:{port}"
    try:
        with pw.sync_playwright() as p:
            try:
                browser = p.chromium.launch()
            except Exception as exc:  # pragma: no cover - environment dependent
                pytest.skip(f"Playwright Chromium binary not available: {exc}")

            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.goto(base_url, wait_until="networkidle")

            # Sign up as a new employee -> pending screen
            page.get_by_role("button", name="Create account").click()
            page.fill("#auth-name", "Rafiq Hasan")
            page.fill("#auth-designation", "Sales Executive")
            page.fill("#auth-email", "rafiq@example.com")
            page.fill("#auth-password", "Password123!")
            page.get_by_role("button", name="Register account").click()
            page.get_by_text("Account awaiting approval").wait_for()

            # Sign out and sign in as admin
            page.get_by_role("button", name="Sign out").click()
            page.fill("#auth-email", "admin@example.com")
            page.fill("#auth-password", "Password123!")
            page.get_by_role("button", name="Sign in").click()
            page.get_by_text("My Tasks").wait_for()

            # Approve pending employee in Manage tab
            page.get_by_role("link", name="Manage").click()
            page.get_by_text("Rafiq Hasan").wait_for()
            page.get_by_role("button", name="Approve").click()
            page.get_by_text("Account approved.").wait_for()

            # Add product in Products tab
            page.get_by_role("link", name="Products").click()
            page.get_by_role("button", name="Add product").click()
            page.fill("#prod-code", "YAM-F310")
            page.fill("#prod-cat", "Acoustic Guitar")
            page.fill("#prod-name", "Yamaha F310")
            page.fill("#prod-stock", "10")
            page.fill("#prod-mrp", "16500")
            page.locator("#product-form button[type='submit']").click()
            page.get_by_text("YAM-F310").wait_for()

            # Record sale in Sales tab
            page.get_by_role("link", name="Sales").click()
            page.get_by_text("Record transaction").wait_for()
            page.fill("#tx-units", "2")
            assert page.input_value("#tx-amount") == "33000.00"
            page.get_by_role("button", name="Record sale").click()
            page.get_by_text("Sale recorded successfully.").wait_for()

            # Toggle theme and verify mobile viewport
            page.get_by_role("button", name="Dark mode").click()
            assert page.get_attribute("html", "data-theme") == "dark"
            page.set_viewport_size({"width": 390, "height": 844})
            page.get_by_role("link", name="Performance").click()
            page.get_by_text("Performance & KPIs").wait_for()

            browser.close()
    finally:
        server.should_exit = True
        thread.join(timeout=5)
