"""Bootstrap or promote the first administrator account in SQLite.

Usage:
  Create a new admin account:
    uv run python scripts/bootstrap_admin.py --email admin@aci-motors.example --password "YourStrongPassword" --name "System Admin" --designation "Head of Music"

  Promote an existing signed-up account:
    uv run python scripts/bootstrap_admin.py --email admin@aci-motors.example --promote-only
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.db import init_db, write_db
from backend.security import hash_password
from backend.timeutil import now_utc_iso


def main() -> int:
    parser = argparse.ArgumentParser(description="Bootstrap or promote the first administrator account.")
    parser.add_argument("--email", required=True, help="Administrator email address.")
    parser.add_argument("--password", help="Password for a new admin account (min 8 characters).")
    parser.add_argument("--name", default="Administrator", help="Full name for a new admin account.")
    parser.add_argument("--designation", default="Administrator", help="Designation for a new admin account.")
    parser.add_argument("--promote-only", action="store_true", help="Promote an existing user by email.")
    args = parser.parse_args()

    email = args.email.strip().lower()
    if "@" not in email:
        print("Error: please supply a valid email address.", file=sys.stderr)
        return 1

    db_path = init_db()
    now = now_utc_iso()

    with write_db(db_path) as conn:
        existing = conn.execute("SELECT id, email, role, approved FROM users WHERE email = ?", (email,)).fetchone()
        if existing is not None:
            conn.execute(
                "UPDATE users SET role = 'admin', approved = 1, updated_at = ? WHERE id = ?",
                (now, existing["id"]),
            )
            print(f"Promoted existing user '{email}' (id={existing['id']}) to approved admin in {db_path}.")
            return 0

        if args.promote_only:
            print(f"Error: no user found with email '{email}'.", file=sys.stderr)
            return 1

        if not args.password or len(args.password) < 8:
            print("Error: --password (minimum 8 characters) is required when creating a new admin.", file=sys.stderr)
            return 1

        pw_hash = hash_password(args.password)
        cursor = conn.execute(
            """
            INSERT INTO users (email, password_hash, full_name, designation, role, approved, created_at, updated_at)
            VALUES (?, ?, ?, ?, 'admin', 1, ?, ?)
            """,
            (email, pw_hash, args.name.strip() or "Administrator", args.designation.strip(), now, now),
        )
        print(f"Created approved admin '{email}' (id={cursor.lastrowid}) in {db_path}.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
