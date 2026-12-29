# Plan: Running & Showcasing the ACI Motors Yamaha Music Dashboard

## Goal Description

Prepare a smooth, repeatable way to **run and showcase** the SQLite-backed ACI Motors Yamaha Music Dashboard (`backend/` + `web/`) without showing empty tables. Right now `data/` is empty and only `scripts/bootstrap_admin.py` exists, so launching the app gives a blank database.

This plan covers:
1. How to launch the app **immediately** as-is (local or on your local network).
2. Optional demo tooling (`scripts/seed_demo.py` + sample `.xlsx`/`.csv` import files) so every tab—tasks, overdue alerts, team approvals, capped KPIs, fast/slow/non-moving analytics, low stock, and spreadsheet import—has realistic Yamaha Music Bangladesh data out of the box.
3. A **5–7 minute live showcase script** walking stakeholders through each feature and role-based security rule.

---

## User Review Required

> [!IMPORTANT]
> No project files will be modified until you approve this plan. If you only want to run the app with an empty database and add records manually, you can skip the proposed changes and use the **Run It Right Now** commands below.

> [!NOTE]
> Demo accounts and sample spreadsheets should live under an isolated database (`data/demo.db`) and `data/demo_import/` (already git-ignored via `data/` in [.gitignore](file:///home/abir/Desktop/Tazrian/ACI-2/.gitignore)) so they never pollute a real `data/app.db` or get committed accidentally.

---

## Open Questions

> [!WARNING]
> Please confirm before I create any files:
> 1. **Demo seed data**: Should I create `scripts/seed_demo.py` to populate `data/demo.db` with realistic Yamaha Music products, tasks, KPIs, transactions, and role accounts?
> 2. **Spreadsheet import demo**: Should the seed script also generate sample `data/demo_import/stock.xlsx` and `data/demo_import/products.csv` (including valid, warning, and error rows) to showcase the preview/commit import flow?
> 3. **Browser smoke test & screenshots**: Do you want me to install Playwright Chromium (`uv run playwright install chromium`) so we can run [test_ui.py](file:///home/abir/Desktop/Tazrian/ACI-2/tests/test_ui.py) as well?
> 4. **Audience & hosting**: Will you showcase from your laptop (`http://127.0.0.1:8000`) or let others open it from phones/laptops on the same Wi-Fi (`APP_HOST=0.0.0.0`)?

---

## Run It Right Now (No Code Changes)

From `/home/abir/Desktop/Tazrian/ACI-2`:

```bash
# 1. Create the first administrator (required once per database)
uv run python scripts/bootstrap_admin.py \
  --email admin@aci-motors.example \
  --password "ChangeMe123!" \
  --name "System Admin" \
  --designation "Head of Yamaha Music"

# 2. Start the server (http://127.0.0.1:8000)
uv run python main.py
```

To show it to phones/laptops on the same Wi-Fi network:

```bash
APP_HOST=0.0.0.0 APP_PORT=8000 uv run python main.py
```

Then open `http://<your-laptop-ip>:8000` (find your IP with `hostname -I`).

---

## Proposed Changes (Optional Demo Pack)

### Demo Seeding & Sample Import Files

#### [NEW] [seed_demo.py](file:///home/abir/Desktop/Tazrian/ACI-2/scripts/seed_demo.py)
Idempotent script targeting `APP_DB_PATH` (defaulting to `data/demo.db` when run with `--reset` or as a dedicated demo DB) that seeds:
- **5 accounts** across every state/role (using clear showcase credentials printed at the end):
  - Admin (`admin@demo.aci`), Manager (`manager@demo.aci`), Employee 1 (`rafiq@demo.aci`), Employee 2 (`nadia@demo.aci`), and 1 Pending account (`tariq@demo.aci`).
- **8–10 Yamaha Music products** across categories (*Acoustic Guitar*, *Classical Guitar*, *Digital Piano*, *Keyboard*, *Drums*) with opening stock dated `2026-12-28` and realistic BDT MRPs.
- **Tasks** spanning *Assigned*, *Pending*, *Completed (on time)*, *Completed (late)*, and *Overdue* (deadlines before `2026-12-29` Dhaka time), created by Self, Manager, and Admin.
- **KPIs** for both the current week (`2026-12-27`–`2027-01-02`) and month (`2026-12`), including one over-achieved KPI (>100%) to demonstrate the 100% cap formula.
- **Transactions** (dated `2026-12-28` and `2026-12-29`) engineered so the Products tab displays:
  - Fast-moving items (≥10 sold), Slow-moving items (1–9 sold), Non-moving items (0 sold),
  - At least 2 Low-stock items (≤3 units remaining),
  - Clear category leaders and at least 1 category with no sales (showing the empty state).
- **Sample import files** written to `data/demo_import/` (via `openpyxl` + `csv`):
  - `stock_sample.xlsx` (code + opening stock, including 1 unmatched code and 1 update)
  - `products_sample.csv` (SKU, name, category, MRP, including 1 row missing stock to show warning handling and 1 row missing MRP to show error blocking)

```bash
# Usage once created
uv run python scripts/seed_demo.py --reset
APP_DB_PATH=data/demo.db uv run python main.py
```

---

### Documentation

#### [MODIFY] [README.md](file:///home/abir/Desktop/Tazrian/ACI-2/README.md)
Add a short **Showcase / Demo Mode** section documenting `scripts/seed_demo.py`, demo login credentials, LAN sharing (`APP_HOST=0.0.0.0`), and the 5-minute walkthrough outline.

---

## Live Showcase Flow (5–7 Minutes)

```mermaid
flowchart LR
    A["1. Pending Screen<br/>(tariq@demo.aci)"] --> B["2. Admin Approval & Roles<br/>(Manage Tab)"]
    B --> C["3. Employee View<br/>(Restricted Access)"]
    C --> D["4. Performance & KPIs<br/>(Capped Scores)"]
    D --> E["5. Sales & Stock Lock<br/>(Oversell Rejected)"]
    E --> F["6. Products Analytics<br/>& .xlsx/.csv Import"]
    F --> G["7. Dark Mode &<br/>Mobile Viewport"]
```

| Step | What to do | Talking point |
|---|---|---|
| **1. Security Gate** | Sign in as pending user (`tariq@demo.aci`) | New sign-ups never gain access or elevated roles automatically; they see only the approval-waiting screen. |
| **2. Manage Tab** | Sign in as Admin (`admin@demo.aci`) → open `#/manage` | Show summary counts (*Assigned*, *Pending*, *Completed*, *Overdue* in Asia/Dhaka time), priority+deadline sorting, approve `Tariq`, and point out the admin-only role dropdown. |
| **3. Employee Tab** | Switch to Employee (`rafiq@demo.aci`, e.g. in an incognito window) | Notice **Manage** tab is hidden; employee can only add own tasks ("Self") and update their own task status—cannot change deadlines, delete records, or view others' work. |
| **4. Performance Tab** | Open `#/performance` (toggle *Weekly Sun–Sat* and *Monthly*) | Highlight `Completion %`, `On-time %`, the `min(actual/target, 1) × 100` cap, equal-weight overall KPI score, and `"—"` when denominators are zero. |
| **5. Sales Tab** | Open `#/sales` → select a product → change units | Show auto-calculated editable `MRP × units` default, BDT totals, and trigger an intentional oversell (units > stock) to show the server rejecting it with a clear conflict error. Try a date before `28-12-2026` to show opening-date protection. |
| **6. Products Tab** | Open `#/products` → adjust *Window / Fast / Low-stock* rules → open **Import .xlsx / .csv** | Show category leaders, movement badges, `localStorage` rules, and upload `data/demo_import/stock_sample.xlsx` + `products_sample.csv` to preview valid/warning/error rows before committing atomically. |
| **7. Polish** | Toggle **Dark mode** and resize browser to mobile width (~390px) | Show system-aware theme persistence, responsive tables/forms, British English, and zero external CDN dependencies. |

---

## Verification Plan

### Automated Tests
Once approved and implemented:
```bash
uv run python scripts/seed_demo.py --reset
APP_DB_PATH=data/demo.db uv run python -c "
from fastapi.testclient import TestClient
from backend.app import create_app
c = TestClient(create_app())
assert c.get('/api/health').status_code == 200
r = c.post('/api/auth/login', json={'email': 'admin@demo.aci', 'password': 'Password123!'})
assert r.status_code == 200
assert len(c.get('/api/products').json()['products']) >= 8
assert c.get('/api/team').json()['pending_count'] == 1
print('Demo DB verified!')
"
uv run pytest -v
```
*(If you approve installing Chromium, also run `uv run playwright install chromium && uv run pytest tests/test_ui.py`.)*

### Manual Verification
1. Run `APP_DB_PATH=data/demo.db uv run python main.py` and open `http://127.0.0.1:8000`.
2. Walk through Steps 1–7 in the table above to confirm zero console errors, clean empty/error states, working import preview, and responsive mobile layout.