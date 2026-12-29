# ACI Motors Yamaha Music Dashboard — Zero-Cost Plan

> Scope: a web-based management dashboard for the Yamaha Music team at ACI Motors in Bangladesh, using only free software and free-tier services. No paid plans, no credit card, no custom domain and no paid email/SMS provider are required.

---

## 1. The stack, explained first

The dashboard is a **static browser app talking directly to a hosted free database**. There is no server of our own to run, patch or pay for.

```text
Phone / desktop browser
        │  static files over HTTPS
        ▼
Cloudflare Pages (free static hosting)
        │  HTML + CSS + JavaScript
        ▼
Supabase Free (hosted Postgres + login + database API)
        │  publishable key + signed-in user token
        ▼
Postgres tables, Row Level Security and database functions
```

### 1.1 What each piece is and why it is free

| Layer | Technology | Cost | What it does |
|---|---|---|---|
| Interface | Plain HTML5, CSS3 and modern JavaScript (ES modules) | Free, open standards | One-page dashboard, responsive layout, tabs, light/dark mode. No framework or build tool needed. |
| Supabase client library | `supabase-js` (MIT licence), saved/vendored in the project | Free | Browser library for login and database calls. No runtime CDN dependency. |
| Backend, database and login | Supabase Free plan | Free tier, no card required | Email/password authentication, hosted PostgreSQL database, automatic HTTPS database API, Row Level Security and server-side database functions. |
| Hosting | Cloudflare Pages Free | Free tier, no card required | Serves the static `web/` folder over HTTPS with a free `*.pages.dev` address. Works with a private Git repository. |
| Spreadsheet import in browser | SheetJS Community Edition (Apache-2.0), vendored locally | Free | Reads the supplied `.xlsx` or `.csv` stock/product files in the browser so managers can preview and import them. |
| Local tooling and tests | `uv` + Python 3.13 + pytest + httpx + Playwright + openpyxl | Free and open source | Creates the Python environment, serves the static site locally, runs security/API/concurrency tests and browser tests, and inspects spreadsheets if needed. |
| Version control / optional CI | Git + optional GitHub Actions | Free (public repositories) | Local tests are the baseline; CI is optional and not required for delivery. |

### 1.2 How the pieces fit together

- A manager or employee opens the site on a desktop or mobile browser.
- They sign in with email and password through **Supabase Auth**.
- The browser receives a user session token and sends database requests using that token plus the **publishable key**. The publishable key is designed to be public; it is safe in browser JavaScript because the database enforces permissions.
- **Postgres does the security and business checks.** Row Level Security decides which rows each user can read. Database functions (RPCs) perform writes such as assigning tasks and recording sales. The browser never contains the Supabase secret/service-role key.
- The whole app is static files, so hosting is simply file delivery; there is no application server or paid backend host.
- The same static files run on a laptop via `uv` and on Cloudflare Pages in production.

### 1.3 Free-tier limits and how the plan stays inside them

- **Supabase Free** provides a hosted Postgres database (small team usage will be far below the free storage/egress limits), up to the free monthly active-user allowance well beyond this team, email/password auth and the database API. Free projects may pause after a week of inactivity; restoring from the dashboard is free. Free projects do not include paid backups, so the README will explain manual export via the free Supabase dashboard (and no paid backup add-on is required).
- **Email confirmation is disabled** in Supabase Auth for this internal dashboard. That avoids paid SMTP services and avoids hitting the built-in email rate limit. New users can sign in immediately, but see only a “waiting for approval” screen and no business data until a manager approves them. Supabase’s built-in email remains available for occasional password resets within its free limits; an administrator can also reset a password from the free Supabase dashboard.
- **No custom domain**: the site uses Cloudflare Pages’ free subdomain. Buying a domain later is optional and outside this zero-cost scope.
- **No paid services at runtime**: no paid hosting, no paid API server, no paid analytics, no paid CDN, no paid spreadsheet API. JavaScript libraries are vendored in the repository with their licence notices.
- **No paid CI requirement**: all checks run locally through `uv`. GitHub Actions can be added only if the repository is public and within its free allowance.
- **No credit card needed** for Cloudflare Pages Free or Supabase Free.

### 1.4 Secret boundary

- Browser files contain only the Supabase project URL and **publishable key**.
- The Supabase **secret/service-role key is never placed in `web/`, the repository, browser storage or frontend config**.
- Database migrations are applied by the project owner through the free Supabase dashboard SQL editor (or any local tool the owner chooses). Test accounts can be created through the public sign-up flow and approved in the app; the first administrator is created by a one-time SQL statement in the dashboard.
- Test credentials/local environment values stay in an untracked local file or shell environment, never in the static site.

---

## 2. Proposed repository layout

```text
web/
  index.html
  styles.css
  js/
    config.js          # Supabase URL + publishable key only
    supabase.js
    auth.js
    app.js             # shell, hash-based tabs, theme, session
    employee.js
    manage.js
    performance.js
    sales.js
    products.js
    format.js
    import.js
  vendor/              # pinned supabase-js, SheetJS CE and licence files
supabase/
  migrations/
    001_schema.sql
    002_functions_and_rpcs.sql
    003_views_analytics.sql
    004_rls_and_grants.sql
scripts/
  inspect_workbook.py  # uv-run helper for the supplied spreadsheets
  bootstrap_first_admin.sql
tests/
  test_access_control.py
  test_stock_concurrency.py
  test_ui.py
pyproject.toml
uv.lock
README.md
```

The app stays a single-page site using hash routes (`#/employee`, `#/manage`, etc.), so static hosting needs no server-side rewrite rules. Splitting JavaScript into modules keeps it maintainable while still requiring no build step.

---

## 3. Database and access control

All access rules are enforced in Postgres, not only in the interface.

### 3.1 Tables

- **profiles** — `id` linked to `auth.users`, full name, designation, email, `role` (`employee`, `manager`, `admin`), `approved` boolean, timestamps. A trigger on new auth users creates an unapproved employee profile. Role and approval are never taken from signup metadata.
- **tasks** — description, priority (`high`, `medium`, `low`), deadline date, status (`assigned`, `pending`, `completed`), `assigned_to`, `created_by`, creator-role snapshot, timestamps and `completed_at`.
- **kpis** — employee, title, period type (`week`/`month`), period start/end, target, actual, timestamps. Week periods are Sunday–Saturday; month periods are calendar months.
- **products** — product code (primary key), name, category, opening stock, MRP. Opening date is fixed at **28-12-2026**.
- **transactions** — product code, type (`sale`/`purchase`), units, amount in BDT, transaction date, recorded-by user, timestamp. Amounts use numeric BDT fields; units and MRP are validated as non-negative/positive.

### 3.2 Role rules

- **Employee**: creates tasks for themselves, changes status on their own tasks, views own tasks and KPIs, views products and sales history, records sales and purchases. Cannot edit task details/deadlines, assign to others, delete records, change roles or approve accounts.
- **Manager**: assigns tasks to approved users, manages KPIs, approves new employees, views all work, views the team list, and deletes records. Cannot change roles.
- **Admin**: all manager rights plus changing any user’s role and approving accounts.
- **Pending/unapproved account**: sees only its own pending profile and an approval-waiting screen; can read or write no business data.

### 3.3 Enforcement design

- Enable RLS on every table with default deny.
- **Revoke direct table writes from `anon` and `authenticated`.** All mutations go through carefully validated `SECURITY DEFINER` database functions with an empty/locked `search_path`, explicit caller approval/role checks and execute permission granted only to `authenticated`.
- This matters because plain RLS cannot stop an employee changing a task’s deadline or promoting themselves via a direct REST request. Column-level rights alone are awkward with dynamic app roles, so controlled RPCs are the reliable option.
- Read access remains through RLS-protected selects/views:
  - Employees read only their own tasks and KPIs, plus products and transactions.
  - Managers/admins read all work and the team list.
  - A minimal directory view exposes approved colleagues’ names/designations/roles as needed for task labels such as “added by”, without exposing private profile fields.
- Mutation functions:
  - `create_task`: employee can create only for themselves; manager/admin can assign to any approved user.
  - `update_task_status`: employee can change only status on their own task; status transitions set/clear `completed_at`.
  - Manager/admin-only functions for task detail edits and deletion, KPI management, transaction deletion and product import/update.
  - `approve_employee`: manager or admin; approval grants no elevated role.
  - `set_user_role`: admin only.
  - `record_transaction`: any approved user can record sales and purchases.
- Bootstrap the first administrator with a one-time SQL statement in the Supabase dashboard, because no account exists yet to approve anyone. Document this in the README.

### 3.4 Concurrency-safe stock

Current stock is derived as:

`opening stock + purchase units − sale units`

`record_transaction` locks the product row (`SELECT ... FOR UPDATE`) before recalculating available stock. For a sale, if the requested units exceed available stock, it raises an error and inserts nothing. Every stock-changing operation uses the same product lock, so two simultaneous sales cannot both pass validation. Deleting a purchase that would make stock negative is also rejected under the same lock. Direct inserts into transactions are revoked, so the check cannot be bypassed through the API.

---

## 4. Feature behaviour and definitions

All date and “today” calculations use **Asia/Dhaka** time.

### 4.1 Employee tab

- Add an own task with description, priority and deadline; it starts as Assigned and shows “Self” as added by.
- List own tasks with description, priority, deadline, status control and an added-by label (Self, Manager or Admin).
- No edit-details, assign, delete, approval or role controls.

### 4.2 Manage tab (managers and admins)

- Assign tasks to any approved user.
- Summary counts for Assigned, Pending, Completed and Overdue. A task is overdue when it is not Completed and the Dhaka date is after its deadline, so it remains due through the end of its deadline day.
- Sort by priority (High → Medium → Low) then earliest deadline; filter by employee and status.
- Team list with pending approvals; the role selector is visible and usable only for admins.

### 4.3 Performance tab

- Managers select an employee and week or month, create/update KPIs with title, target and actual, and delete KPIs.
- Employees see only their own performance and KPIs.
- Weekly periods run Sunday–Saturday; monthly periods are calendar months.
- For the selected period:
  - **Tasks due** = tasks assigned to the employee with deadline inside the period.
  - **Completed** = those tasks currently Completed.
  - **Completion %** = completed ÷ due (show “—” if no tasks are due).
  - **On-time %** = completed tasks whose `completed_at` is on or before the end of the deadline day ÷ completed tasks (show “—” if none are completed).
  - **KPI score per KPI** = `min(actual / target, 1) × 100`.
  - **Overall KPI score** = equal-weight average of the capped per-KPI scores; “—” if no KPIs exist.
- The capped score for each KPI is displayed alongside the overall score.

### 4.4 Sales tab

- Form for a sale or purchase: product, units, amount and date.
- Sale amount defaults to `MRP × units` and recalculates as product/units change, while remaining editable. Purchase amount is entered manually.
- Sales above available stock are rejected by the database with a clear message; the UI refreshes stock and totals after success.
- Totals for sales order amount, units sold and units purchased (and purchase value if useful).
- Product performance table showing sold/purchased units and values, and current stock.
- Searchable transaction history with product, type, units, amount, date and recorder; delete action for managers/admins.
- Transactions dated before 28-12-2026 are rejected so the opening-stock formula remains meaningful.

### 4.5 Products tab

- A manager/admin import screen accepts the stock file and product list (`.xlsx` or `.csv`), previews the merged result by product code, flags unmatched/invalid rows, and imports atomically through an RPC. The stock file supplies opening stock; the product list supplies MRP. Exact columns will be mapped once the files are attached.
- Current stock = opening stock + purchases − sales, displayed per product.
- Default rules:
  - Fast-moving: ≥ 10 units sold in the selected window.
  - Slow-moving: 1 to fast-threshold − 1 units (default 1–9).
  - Non-moving: 0 units.
  - Low stock: current stock ≤ 3 units.
- Users can change the fast threshold, low-stock threshold and window (30, 90 or 365 days; default 90). These preferences are stored in the browser’s `localStorage` per device/user and passed to the analytics query.
- The window means the last N calendar days in Dhaka, inclusive of today.
- Show the most popular product in each category by units sold in the window, with deterministic tie-breaking.
- Search by code/name and filter by category, movement and low stock.
- Empty states for no products and for categories with no sales.

---

## 5. Interface and design

- Single-page shell with a deep violet header, tabbed navigation, signed-in user/role indicator, logout and light/dark theme toggle.
- Theme follows system preference initially and remembers the manual choice.
- Responsive layout: scrollable or card-style tables on mobile, usable forms and filters on both desktop and mobile.
- Clear loading, saving, validation and error states, plus empty states for every table/list.
- British English throughout; all monetary values formatted in BDT.
- Role-aware tabs: Employee, Manage (managers/admins only), Performance, Sales and Products.

---

## 6. Local tooling with uv

`pyproject.toml` and `.python-version` already exist. uv replaces global Python/pip usage and creates a project-local environment from them.

```bash
uv sync                              # create/refresh .venv for Python 3.13
uv add --dev pytest httpx playwright # add free test tooling to pyproject
uv run playwright install chromium   # free browser binary for UI tests
uv run python -m http.server 8000 --directory web   # serve the static app locally
uv run pytest                        # run API/security/concurrency tests
```

- Add `openpyxl` via uv only if needed by `scripts/inspect_workbook.py`.
- `pyproject.toml` and `uv.lock` are committed; `.venv/` is already git-ignored.
- The deployed site is only the files in `web/`; Python and uv are never needed in production.
- The README will list the exact uv commands for first-time setup and for running each check.

---

## 7. Zero-cost deployment

1. Create a free Supabase project (no card).
2. Apply the SQL migration files in order using the Supabase SQL editor and run the one-time first-admin bootstrap after creating the first account.
3. Configure Auth: email/password enabled, email confirmation disabled, Site URL and redirect URLs set to the free hosting address.
4. Push the repository to a private or public Git repository.
5. Create a free Cloudflare Pages project connected to the repository:
   - No build command.
   - Output directory: `web`.
   - Free HTTPS and a free `*.pages.dev` address.
6. Add the Supabase URL and publishable key to `web/js/config.js` (the publishable key is safe to be public here).
7. Verify the deployed site with the role tests and browser smoke tests.

Alternative free static hosts (Netlify Free, GitHub Pages for public repositories) also work because there is no server component; Cloudflare Pages is the primary recommendation because it supports private repositories without a paid plan.

---

## 8. Testing and quality checks with uv

- **Database/API tests** (`uv run pytest` with `httpx` against Supabase REST/RPC using test user credentials and the publishable key):
  - Employee cannot view another employee’s tasks or KPIs.
  - Employee cannot change a deadline, edit task details, assign to someone else, delete, promote themselves, approve themselves or call manager/admin functions through direct REST requests.
  - Manager cannot change roles; admin can.
  - Pending accounts cannot read or write business data.
  - Sale above stock fails; invalid/negative units and amounts fail.
  - A manager deletion that would make stock negative fails.
- **Concurrency test:** two authenticated employees submit sales for the same product concurrently; assert exactly the allowed number succeed and final derived stock is never negative, repeated several times.
- **Browser smoke tests** with Playwright: sign-up/pending screen, manager approval, employee task flow, manager assignment/counts, KPI entry and view, sale/purchase flow, product filters, theme and mobile viewport.
- **Secret check:** scan `web/` and deployed files for secret-key patterns and confirm only the publishable key is present.
- All test tooling is free and runs locally with uv; no paid test infrastructure or paid CI plan is required.

---

## 9. Delivery order

1. Add uv tooling config and test dependencies; create the static app skeleton and config example.
2. Write schema, constraints, trigger, helpers, RPCs, views, RLS and grants; document migration application and first-admin bootstrap.
3. Build auth, pending-account screen, session handling, role-aware shell, theme and responsive styling.
4. Implement Employee and Manage tabs.
5. Implement Performance tab and time-period calculations.
6. Implement Sales and Products tabs, atomic stock RPC, import preview/upsert and analytics.
7. Run role/API/security/concurrency/UI checks, fix findings, and write README deployment/setup instructions.

---

## 10. Assumptions and missing inputs

1. **Stock file and product list:** not present in the repository. Attach them before the import step so the exact sheet names/columns and whether the stock quantity is already the 28-12-2026 opening figure can be confirmed.
2. **Free Supabase project access:** a project URL and publishable key are needed for frontend config, and the project owner must apply the SQL migrations through the free dashboard.
3. **Business definitions to confirm:** overall KPI score is the equal-weight average of capped KPI scores; on-time % uses completed tasks as its denominator; managers can edit task details while employees can change only status; thresholds/window preferences are stored per browser rather than shared team-wide.
4. **Custom domain:** not included because it is not free. The free hosting address is used unless a domain is purchased separately later.
