# ACI Motors Yamaha Music Dashboard

A self-hosted management dashboard for the Yamaha Music team at ACI Motors in Bangladesh, built with **FastAPI**, **SQLite** and a plain **HTML5 / CSS3 / ES modules** frontend. No paid services, external CDNs or build tools are required.

> Note: This project switched from the original Supabase static plan in `plan.md` to a local SQLite database with a custom Python backend.

## Architecture

- **Backend (`backend/`)**: FastAPI + Uvicorn + Python `sqlite3` (WAL mode, foreign keys enabled, `BEGIN IMMEDIATE` transactions for concurrency-safe stock checks).
- **Authentication**: Email/password login with `hashlib.scrypt` password hashes and opaque random session tokens stored hashed (SHA-256) in SQLite and delivered via `HttpOnly`, `SameSite=Lax` cookies.
- **Database (`data/app.db`)**: Automatically initialised on startup. Configurable via `APP_DB_PATH`.
- **Frontend (`web/`)**: Plain HTML5, CSS3 and ES modules served directly by FastAPI using hash routes (`#/employee`, `#/manage`, `#/performance`, `#/sales`, `#/products`).
- **Spreadsheet Import**: `.xlsx` and `.csv` stock/product files are parsed server-side with `openpyxl` / stdlib `csv`, previewed with column-mapping overrides and committed atomically.
- **Time & Currency**: All date/today calculations use **Asia/Dhaka** time. Monetary values are formatted in **BDT**. Opening stock date is fixed at **28-12-2026**.

## First-Time Setup

Requires [uv](https://docs.astral.sh/uv/) (Python 3.13 is pinned in `.python-version`).

```bash
uv sync
```

### Bootstrap the first administrator

All sign-ups through the web UI start as **unapproved employees** regardless of submitted fields. Create (or promote) the first administrator once using the helper script:

```bash
uv run python scripts/bootstrap_admin.py \
  --email admin@aci-motors.example \
  --password "ChangeMe123!" \
  --name "System Admin" \
  --designation "Head of Yamaha Music"
```

Or promote an account that has already registered via the browser:

```bash
uv run python scripts/bootstrap_admin.py --email admin@aci-motors.example --promote-only
```

Equivalent one-time SQLite statement (if promoting directly via `sqlite3 data/app.db`):

```sql
UPDATE users SET role = 'admin', approved = 1, updated_at = datetime('now') WHERE email = 'admin@aci-motors.example';
```

## Running Locally

```bash
uv run python main.py
```

Open `http://127.0.0.1:8000` in your browser.

### Optional environment variables

| Variable | Default | Purpose |
|---|---|---|
| `APP_HOST` | `127.0.0.1` | Bind host for Uvicorn |
| `APP_PORT` | `8000` | Bind port for Uvicorn |
| `APP_DB_PATH` | `data/app.db` | Path to the SQLite database file |
| `APP_SECURE_COOKIES` | `false` | Set to `true` when serving over HTTPS |
| `APP_RELOAD` | `false` | Set to `true` for development auto-reload |

## Backups

Because all state lives in a single SQLite file (`data/app.db`), you can take a consistent live backup safely with:

```bash
sqlite3 data/app.db ".backup 'backup-YYYY-MM-DD.db'"
```

## Running Tests

```bash
uv run pytest
```

For the optional Playwright browser smoke test:

```bash
uv run playwright install chromium
uv run pytest tests/test_ui.py
```
