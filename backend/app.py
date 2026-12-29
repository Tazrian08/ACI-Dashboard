from __future__ import annotations

import json
import sqlite3
from contextlib import asynccontextmanager
from datetime import date
from typing import Any, Literal

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from backend.config import OPENING_DATE, OPENING_DATE_STR, SESSION_COOKIE_NAME, WEB_DIR
from backend.db import get_product_stock, init_db, read_db, write_db
from backend.importer import build_import_preview, commit_import_rows
from backend.security import (
    clear_session_cookie,
    create_session,
    get_current_user,
    hash_password,
    require_admin,
    require_approved,
    require_manager,
    revoke_session_token,
    serialize_user,
    set_session_cookie,
    verify_password,
)
from backend.timeutil import now_utc_iso, parse_iso_date, period_bounds, to_dhaka_date, today_dhaka, window_bounds

PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB


# ---------------------------------------------------------------------------
# Pydantic request schemas
# ---------------------------------------------------------------------------

class SignupRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    full_name: str = Field(min_length=1, max_length=120)
    designation: str = Field(default="", max_length=120)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class RoleUpdateRequest(BaseModel):
    role: Literal["employee", "manager", "admin"]


class TaskCreateRequest(BaseModel):
    description: str = Field(min_length=1, max_length=500)
    priority: Literal["high", "medium", "low"]
    deadline: str
    assigned_to: int | None = None


class TaskStatusRequest(BaseModel):
    status: Literal["assigned", "pending", "completed"]


class TaskUpdateRequest(BaseModel):
    description: str | None = Field(default=None, min_length=1, max_length=500)
    priority: Literal["high", "medium", "low"] | None = None
    deadline: str | None = None
    status: Literal["assigned", "pending", "completed"] | None = None
    assigned_to: int | None = None


class KpiCreateRequest(BaseModel):
    employee_id: int
    title: str = Field(min_length=1, max_length=200)
    period_type: Literal["week", "month"]
    anchor_date: str | None = None
    target: float = Field(gt=0)
    actual: float = Field(default=0, ge=0)


class KpiUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    target: float | None = Field(default=None, gt=0)
    actual: float | None = Field(default=None, ge=0)


class TransactionCreateRequest(BaseModel):
    product_code: str = Field(min_length=1, max_length=64)
    type: Literal["sale", "purchase"]
    units: int = Field(gt=0)
    amount: float = Field(ge=0)
    transaction_date: str


class ProductCreateRequest(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    category: str = Field(min_length=1, max_length=100)
    opening_stock: int = Field(ge=0)
    mrp: float = Field(ge=0)


class ProductUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    category: str | None = Field(default=None, min_length=1, max_length=100)
    opening_stock: int | None = Field(default=None, ge=0)
    mrp: float | None = Field(default=None, ge=0)


class ImportCommitRequest(BaseModel):
    rows: list[dict[str, Any]]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _normalise_email(email: str) -> str:
    cleaned = email.strip().lower()
    if "@" not in cleaned or "." not in cleaned.split("@", 1)[-1]:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    return cleaned


def _added_by_label(created_by: int, assigned_to: int, creator_role: str) -> str:
    if created_by == assigned_to:
        return "Self"
    if creator_role == "admin":
        return "Admin"
    return "Manager"


def _serialise_task(row: sqlite3.Row, today: date) -> dict[str, Any]:
    deadline_date = date.fromisoformat(row["deadline"])
    is_overdue = row["status"] != "completed" and today > deadline_date
    on_time: bool | None = None
    if row["status"] == "completed" and row["completed_at"]:
        on_time = to_dhaka_date(row["completed_at"]) <= deadline_date
    return {
        "id": int(row["id"]),
        "description": row["description"],
        "priority": row["priority"],
        "deadline": row["deadline"],
        "status": row["status"],
        "assigned_to": int(row["assigned_to"]),
        "assigned_to_name": row["assigned_to_name"],
        "assigned_to_designation": row["assigned_to_designation"],
        "created_by": int(row["created_by"]),
        "created_by_name": row["created_by_name"],
        "creator_role": row["creator_role"],
        "added_by_label": _added_by_label(int(row["created_by"]), int(row["assigned_to"]), row["creator_role"]),
        "completed_at": row["completed_at"],
        "is_overdue": is_overdue,
        "on_time": on_time,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _task_select_sql() -> str:
    return """
        SELECT t.id, t.description, t.priority, t.deadline, t.status,
               t.assigned_to, t.created_by, t.creator_role, t.completed_at,
               t.created_at, t.updated_at,
               assignee.full_name AS assigned_to_name,
               assignee.designation AS assigned_to_designation,
               creator.full_name AS created_by_name
        FROM tasks t
        JOIN users assignee ON assignee.id = t.assigned_to
        JOIN users creator ON creator.id = t.created_by
    """


def _sort_tasks(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(
        tasks,
        key=lambda t: (
            PRIORITY_ORDER.get(t["priority"], 99),
            t["deadline"],
            t["id"],
        ),
    )


def _compute_task_summary(tasks: list[dict[str, Any]]) -> dict[str, int]:
    return {
        "total": len(tasks),
        "assigned": sum(1 for t in tasks if t["status"] == "assigned"),
        "pending": sum(1 for t in tasks if t["status"] == "pending"),
        "completed": sum(1 for t in tasks if t["status"] == "completed"),
        "overdue": sum(1 for t in tasks if t["is_overdue"]),
    }


def _parse_json_dict(raw: str | None) -> dict[str, str] | None:
    if not raw or not raw.strip():
        return None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Invalid column mapping JSON.") from exc
    if not isinstance(parsed, dict):
        raise HTTPException(status_code=400, detail="Column mapping must be an object.")
    return {str(k): str(v) for k, v in parsed.items() if v}


# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="ACI Motors Yamaha Music Dashboard",
        version="1.0.0",
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        return response

    # ------------------------------------------------------------------
    # Health
    # ------------------------------------------------------------------
    @app.get("/api/health")
    def health() -> dict[str, Any]:
        today = today_dhaka()
        return {
            "status": "ok",
            "today_dhaka": today.isoformat(),
            "opening_date": OPENING_DATE_STR,
            "timezone": "Asia/Dhaka",
        }

    # ------------------------------------------------------------------
    # Auth
    # ------------------------------------------------------------------
    @app.post("/api/auth/signup", status_code=status.HTTP_201_CREATED)
    def signup(payload: SignupRequest, response: Response) -> dict[str, Any]:
        email = _normalise_email(payload.email)
        full_name = payload.full_name.strip()
        designation = payload.designation.strip()
        if not full_name:
            raise HTTPException(status_code=400, detail="Full name is required.")

        now = now_utc_iso()
        pw_hash = hash_password(payload.password)
        try:
            with write_db() as conn:
                cursor = conn.execute(
                    """
                    INSERT INTO users (email, password_hash, full_name, designation, role, approved, created_at, updated_at)
                    VALUES (?, ?, ?, ?, 'employee', 0, ?, ?)
                    """,
                    (email, pw_hash, full_name, designation, now, now),
                )
                user_id = int(cursor.lastrowid)
                row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email address already exists.",
            ) from exc

        token, _expires = create_session(user_id)
        set_session_cookie(response, token)
        return {"user": serialize_user(row, include_email=True)}

    @app.post("/api/auth/login")
    def login(payload: LoginRequest, response: Response) -> dict[str, Any]:
        email = payload.email.strip().lower()
        with read_db() as conn:
            row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if row is None or not verify_password(payload.password, row["password_hash"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email address or password.",
            )
        token, _expires = create_session(int(row["id"]))
        set_session_cookie(response, token)
        return {"user": serialize_user(row, include_email=True)}

    @app.post("/api/auth/logout")
    def logout(request: Request, response: Response) -> dict[str, str]:
        token = request.cookies.get(SESSION_COOKIE_NAME)
        revoke_session_token(token)
        clear_session_cookie(response)
        return {"status": "signed_out"}

    @app.get("/api/auth/me")
    def me(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        return {"user": user, "today_dhaka": today_dhaka().isoformat(), "opening_date": OPENING_DATE_STR}

    # ------------------------------------------------------------------
    # Directory & Team
    # ------------------------------------------------------------------
    @app.get("/api/directory")
    def directory(_user: dict[str, Any] = Depends(require_approved)) -> dict[str, Any]:
        with read_db() as conn:
            rows = conn.execute(
                """
                SELECT id, full_name, designation, role, approved
                FROM users
                WHERE approved = 1
                ORDER BY full_name COLLATE NOCASE ASC
                """
            ).fetchall()
        return {"users": [serialize_user(r, include_email=False) for r in rows]}

    @app.get("/api/team")
    def list_team(_user: dict[str, Any] = Depends(require_manager)) -> dict[str, Any]:
        with read_db() as conn:
            rows = conn.execute(
                """
                SELECT id, email, full_name, designation, role, approved, created_at, updated_at
                FROM users
                ORDER BY approved ASC, full_name COLLATE NOCASE ASC
                """
            ).fetchall()
        users = [serialize_user(r, include_email=True) for r in rows]
        pending_count = sum(1 for u in users if not u["approved"])
        return {"users": users, "pending_count": pending_count}

    @app.post("/api/team/{user_id}/approve")
    def approve_user(user_id: int, _actor: dict[str, Any] = Depends(require_manager)) -> dict[str, Any]:
        now = now_utc_iso()
        with write_db() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="User not found.")
            conn.execute(
                "UPDATE users SET approved = 1, updated_at = ? WHERE id = ?",
                (now, user_id),
            )
            updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return {"user": serialize_user(updated, include_email=True)}

    @app.patch("/api/team/{user_id}/role")
    def update_user_role(
        user_id: int,
        payload: RoleUpdateRequest,
        _actor: dict[str, Any] = Depends(require_admin),
    ) -> dict[str, Any]:
        now = now_utc_iso()
        with write_db() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if row is None:
                raise HTTPException(status_code=404, detail="User not found.")
            if row["role"] == "admin" and row["approved"] == 1 and payload.role != "admin":
                other_admins = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM users WHERE role = 'admin' AND approved = 1 AND id != ?",
                    (user_id,),
                ).fetchone()
                if int(other_admins["cnt"]) == 0:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Cannot demote the last approved administrator.",
                    )
            conn.execute(
                "UPDATE users SET role = ?, updated_at = ? WHERE id = ?",
                (payload.role, now, user_id),
            )
            updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return {"user": serialize_user(updated, include_email=True)}

    # ------------------------------------------------------------------
    # Tasks
    # ------------------------------------------------------------------
    @app.get("/api/tasks/mine")
    def list_my_tasks(user: dict[str, Any] = Depends(require_approved)) -> dict[str, Any]:
        today = today_dhaka()
        with read_db() as conn:
            rows = conn.execute(
                _task_select_sql() + " WHERE t.assigned_to = ?",
                (user["id"],),
            ).fetchall()
        tasks = _sort_tasks([_serialise_task(r, today) for r in rows])
        return {"tasks": tasks, "today_dhaka": today.isoformat(), "summary": _compute_task_summary(tasks)}

    @app.get("/api/tasks")
    def list_all_tasks(
        employee_id: int | None = Query(default=None),
        status_filter: str | None = Query(default=None, alias="status"),
        _actor: dict[str, Any] = Depends(require_manager),
    ) -> dict[str, Any]:
        today = today_dhaka()
        with read_db() as conn:
            rows = conn.execute(_task_select_sql()).fetchall()
        all_tasks = _sort_tasks([_serialise_task(r, today) for r in rows])
        summary = _compute_task_summary(all_tasks)

        filtered = all_tasks
        if employee_id is not None:
            filtered = [t for t in filtered if t["assigned_to"] == employee_id]
        if status_filter:
            sf = status_filter.strip().lower()
            if sf == "overdue":
                filtered = [t for t in filtered if t["is_overdue"]]
            elif sf in ("assigned", "pending", "completed"):
                filtered = [t for t in filtered if t["status"] == sf]
            else:
                raise HTTPException(status_code=400, detail="Invalid status filter.")

        return {"tasks": filtered, "summary": summary, "today_dhaka": today.isoformat()}

    @app.post("/api/tasks", status_code=status.HTTP_201_CREATED)
    def create_task(payload: TaskCreateRequest, user: dict[str, Any] = Depends(require_approved)) -> dict[str, Any]:
        description = payload.description.strip()
        if not description:
            raise HTTPException(status_code=400, detail="Task description is required.")
        try:
            deadline = parse_iso_date(payload.deadline, "deadline")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        is_manager = user["role"] in ("manager", "admin")
        if not is_manager:
            if payload.assigned_to is not None and payload.assigned_to != user["id"]:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Employees can only create tasks for themselves.",
                )
            assigned_to = user["id"]
        else:
            assigned_to = payload.assigned_to if payload.assigned_to is not None else user["id"]

        now = now_utc_iso()
        with write_db() as conn:
            assignee = conn.execute(
                "SELECT id, approved FROM users WHERE id = ?",
                (assigned_to,),
            ).fetchone()
            if assignee is None or assignee["approved"] != 1:
                raise HTTPException(
                    status_code=400,
                    detail="Tasks can only be assigned to an approved user.",
                )
            cursor = conn.execute(
                """
                INSERT INTO tasks (
                    description, priority, deadline, status,
                    assigned_to, created_by, creator_role, completed_at,
                    created_at, updated_at
                )
                VALUES (?, ?, ?, 'assigned', ?, ?, ?, NULL, ?, ?)
                """,
                (
                    description,
                    payload.priority,
                    deadline.isoformat(),
                    assigned_to,
                    user["id"],
                    user["role"],
                    now,
                    now,
                ),
            )
            task_id = int(cursor.lastrowid)
            row = conn.execute(_task_select_sql() + " WHERE t.id = ?", (task_id,)).fetchone()
        return {"task": _serialise_task(row, today_dhaka())}

    @app.patch("/api/tasks/{task_id}/status")
    def update_task_status(
        task_id: int,
        payload: TaskStatusRequest,
        user: dict[str, Any] = Depends(require_approved),
    ) -> dict[str, Any]:
        now = now_utc_iso()
        with write_db() as conn:
            existing = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if existing is None:
                raise HTTPException(status_code=404, detail="Task not found.")
            is_manager = user["role"] in ("manager", "admin")
            if not is_manager and int(existing["assigned_to"]) != user["id"]:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="You can only update the status of your own tasks.",
                )
            if payload.status == "completed":
                completed_at = existing["completed_at"] or now
            else:
                completed_at = None
            conn.execute(
                "UPDATE tasks SET status = ?, completed_at = ?, updated_at = ? WHERE id = ?",
                (payload.status, completed_at, now, task_id),
            )
            row = conn.execute(_task_select_sql() + " WHERE t.id = ?", (task_id,)).fetchone()
        return {"task": _serialise_task(row, today_dhaka())}

    @app.patch("/api/tasks/{task_id}")
    def update_task_details(
        task_id: int,
        payload: TaskUpdateRequest,
        _actor: dict[str, Any] = Depends(require_manager),
    ) -> dict[str, Any]:
        now = now_utc_iso()
        with write_db() as conn:
            existing = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if existing is None:
                raise HTTPException(status_code=404, detail="Task not found.")

            description = existing["description"]
            if payload.description is not None:
                description = payload.description.strip()
                if not description:
                    raise HTTPException(status_code=400, detail="Task description cannot be empty.")

            priority = payload.priority or existing["priority"]
            deadline_str = existing["deadline"]
            if payload.deadline is not None:
                try:
                    deadline_str = parse_iso_date(payload.deadline, "deadline").isoformat()
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc

            assigned_to = int(existing["assigned_to"])
            if payload.assigned_to is not None:
                assignee = conn.execute(
                    "SELECT id, approved FROM users WHERE id = ?",
                    (payload.assigned_to,),
                ).fetchone()
                if assignee is None or assignee["approved"] != 1:
                    raise HTTPException(status_code=400, detail="Assignee must be an approved user.")
                assigned_to = int(assignee["id"])

            new_status = payload.status or existing["status"]
            if new_status == "completed":
                completed_at = existing["completed_at"] or now
            else:
                completed_at = None

            conn.execute(
                """
                UPDATE tasks
                SET description = ?, priority = ?, deadline = ?, status = ?,
                    assigned_to = ?, completed_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (description, priority, deadline_str, new_status, assigned_to, completed_at, now, task_id),
            )
            row = conn.execute(_task_select_sql() + " WHERE t.id = ?", (task_id,)).fetchone()
        return {"task": _serialise_task(row, today_dhaka())}

    @app.delete("/api/tasks/{task_id}")
    def delete_task(task_id: int, _actor: dict[str, Any] = Depends(require_manager)) -> dict[str, Any]:
        with write_db() as conn:
            cursor = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Task not found.")
        return {"deleted": True, "id": task_id}

    # ------------------------------------------------------------------
    # Performance & KPIs
    # ------------------------------------------------------------------
    @app.get("/api/performance")
    def get_performance(
        employee_id: int | None = Query(default=None),
        period_type: Literal["week", "month"] = Query(default="month"),
        anchor_date: str | None = Query(default=None),
        user: dict[str, Any] = Depends(require_approved),
    ) -> dict[str, Any]:
        is_manager = user["role"] in ("manager", "admin")
        target_id = user["id"] if employee_id is None else employee_id
        if not is_manager and target_id != user["id"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Employees can only view their own performance.",
            )

        try:
            anchor = parse_iso_date(anchor_date, "anchor_date") if anchor_date else today_dhaka()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        p_start, p_end = period_bounds(period_type, anchor)
        start_s, end_s = p_start.isoformat(), p_end.isoformat()

        with read_db() as conn:
            emp = conn.execute(
                "SELECT id, full_name, designation, role, approved FROM users WHERE id = ?",
                (target_id,),
            ).fetchone()
            if emp is None:
                raise HTTPException(status_code=404, detail="Employee not found.")

            task_rows = conn.execute(
                """
                SELECT id, description, priority, deadline, status, completed_at
                FROM tasks
                WHERE assigned_to = ? AND deadline >= ? AND deadline <= ?
                ORDER BY deadline ASC, id ASC
                """,
                (target_id, start_s, end_s),
            ).fetchall()

            kpi_rows = conn.execute(
                """
                SELECT id, employee_id, title, period_type, period_start, period_end,
                       target, actual, created_at, updated_at
                FROM kpis
                WHERE employee_id = ? AND period_type = ? AND period_start = ? AND period_end = ?
                ORDER BY id ASC
                """,
                (target_id, period_type, start_s, end_s),
            ).fetchall()

        tasks_due = len(task_rows)
        completed_tasks = [r for r in task_rows if r["status"] == "completed"]
        completed_count = len(completed_tasks)
        on_time_count = sum(
            1
            for r in completed_tasks
            if r["completed_at"] and to_dhaka_date(r["completed_at"]) <= date.fromisoformat(r["deadline"])
        )

        completion_pct = round((completed_count / tasks_due) * 100, 2) if tasks_due > 0 else None
        on_time_pct = round((on_time_count / completed_count) * 100, 2) if completed_count > 0 else None

        kpis: list[dict[str, Any]] = []
        raw_scores: list[float] = []
        for r in kpi_rows:
            target = float(r["target"])
            actual = float(r["actual"])
            score_raw = min(actual / target, 1.0) * 100.0 if target > 0 else 0.0
            raw_scores.append(score_raw)
            kpis.append(
                {
                    "id": int(r["id"]),
                    "employee_id": int(r["employee_id"]),
                    "title": r["title"],
                    "period_type": r["period_type"],
                    "period_start": r["period_start"],
                    "period_end": r["period_end"],
                    "target": target,
                    "actual": actual,
                    "score": round(score_raw, 2),
                    "created_at": r["created_at"],
                    "updated_at": r["updated_at"],
                }
            )
        overall_kpi_score = round(sum(raw_scores) / len(raw_scores), 2) if raw_scores else None

        return {
            "employee": serialize_user(emp, include_email=False),
            "period": {
                "period_type": period_type,
                "anchor_date": anchor.isoformat(),
                "period_start": start_s,
                "period_end": end_s,
            },
            "metrics": {
                "tasks_due": tasks_due,
                "completed": completed_count,
                "on_time_completed": on_time_count,
                "completion_pct": completion_pct,
                "on_time_pct": on_time_pct,
                "overall_kpi_score": overall_kpi_score,
            },
            "kpis": kpis,
            "tasks": [
                {
                    "id": int(r["id"]),
                    "description": r["description"],
                    "priority": r["priority"],
                    "deadline": r["deadline"],
                    "status": r["status"],
                    "completed_at": r["completed_at"],
                    "on_time": (
                        to_dhaka_date(r["completed_at"]) <= date.fromisoformat(r["deadline"])
                        if r["status"] == "completed" and r["completed_at"]
                        else None
                    ),
                }
                for r in task_rows
            ],
        }

    @app.post("/api/kpis", status_code=status.HTTP_201_CREATED)
    def create_kpi(payload: KpiCreateRequest, actor: dict[str, Any] = Depends(require_manager)) -> dict[str, Any]:
        title = payload.title.strip()
        if not title:
            raise HTTPException(status_code=400, detail="KPI title is required.")
        try:
            anchor = parse_iso_date(payload.anchor_date, "anchor_date") if payload.anchor_date else today_dhaka()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        p_start, p_end = period_bounds(payload.period_type, anchor)
        now = now_utc_iso()

        with write_db() as conn:
            emp = conn.execute("SELECT id, approved FROM users WHERE id = ?", (payload.employee_id,)).fetchone()
            if emp is None or emp["approved"] != 1:
                raise HTTPException(status_code=400, detail="KPIs can only be added for an approved employee.")
            cursor = conn.execute(
                """
                INSERT INTO kpis (
                    employee_id, title, period_type, period_start, period_end,
                    target, actual, created_by, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload.employee_id,
                    title,
                    payload.period_type,
                    p_start.isoformat(),
                    p_end.isoformat(),
                    float(payload.target),
                    float(payload.actual),
                    actor["id"],
                    now,
                    now,
                ),
            )
            kpi_id = int(cursor.lastrowid)
            row = conn.execute("SELECT * FROM kpis WHERE id = ?", (kpi_id,)).fetchone()

        score = round(min(float(row["actual"]) / float(row["target"]), 1.0) * 100.0, 2)
        return {
            "kpi": {
                "id": int(row["id"]),
                "employee_id": int(row["employee_id"]),
                "title": row["title"],
                "period_type": row["period_type"],
                "period_start": row["period_start"],
                "period_end": row["period_end"],
                "target": float(row["target"]),
                "actual": float(row["actual"]),
                "score": score,
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
        }

    @app.patch("/api/kpis/{kpi_id}")
    def update_kpi(
        kpi_id: int,
        payload: KpiUpdateRequest,
        _actor: dict[str, Any] = Depends(require_manager),
    ) -> dict[str, Any]:
        now = now_utc_iso()
        with write_db() as conn:
            existing = conn.execute("SELECT * FROM kpis WHERE id = ?", (kpi_id,)).fetchone()
            if existing is None:
                raise HTTPException(status_code=404, detail="KPI not found.")
            title = payload.title.strip() if payload.title is not None else existing["title"]
            if not title:
                raise HTTPException(status_code=400, detail="KPI title cannot be empty.")
            target = float(payload.target) if payload.target is not None else float(existing["target"])
            actual = float(payload.actual) if payload.actual is not None else float(existing["actual"])
            conn.execute(
                "UPDATE kpis SET title = ?, target = ?, actual = ?, updated_at = ? WHERE id = ?",
                (title, target, actual, now, kpi_id),
            )
            row = conn.execute("SELECT * FROM kpis WHERE id = ?", (kpi_id,)).fetchone()
        score = round(min(float(row["actual"]) / float(row["target"]), 1.0) * 100.0, 2)
        return {
            "kpi": {
                "id": int(row["id"]),
                "employee_id": int(row["employee_id"]),
                "title": row["title"],
                "period_type": row["period_type"],
                "period_start": row["period_start"],
                "period_end": row["period_end"],
                "target": float(row["target"]),
                "actual": float(row["actual"]),
                "score": score,
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
        }

    @app.delete("/api/kpis/{kpi_id}")
    def delete_kpi(kpi_id: int, _actor: dict[str, Any] = Depends(require_manager)) -> dict[str, Any]:
        with write_db() as conn:
            cursor = conn.execute("DELETE FROM kpis WHERE id = ?", (kpi_id,))
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="KPI not found.")
        return {"deleted": True, "id": kpi_id}

    # ------------------------------------------------------------------
    # Transactions & Sales
    # ------------------------------------------------------------------
    @app.get("/api/transactions")
    def list_transactions(
        search: str = Query(default=""),
        type_filter: str = Query(default="", alias="type"),
        product_code: str = Query(default=""),
        _user: dict[str, Any] = Depends(require_approved),
    ) -> dict[str, Any]:
        q = search.strip().lower()
        tf = type_filter.strip().lower()
        pc = product_code.strip().upper()

        with read_db() as conn:
            tx_rows = conn.execute(
                """
                SELECT tr.id, tr.product_code, tr.type, tr.units, tr.amount,
                       tr.transaction_date, tr.recorded_by, tr.created_at,
                       p.name AS product_name, p.category AS product_category,
                       u.full_name AS recorded_by_name, u.role AS recorded_by_role
                FROM transactions tr
                JOIN products p ON p.code = tr.product_code
                JOIN users u ON u.id = tr.recorded_by
                ORDER BY tr.transaction_date DESC, tr.id DESC
                """
            ).fetchall()
            perf_rows = conn.execute(
                """
                SELECT p.code, p.name, p.category, p.opening_stock, p.mrp,
                       COALESCE(SUM(CASE WHEN tr.type = 'sale' THEN tr.units ELSE 0 END), 0) AS sold_units,
                       COALESCE(SUM(CASE WHEN tr.type = 'sale' THEN tr.amount ELSE 0 END), 0) AS sold_value,
                       COALESCE(SUM(CASE WHEN tr.type = 'purchase' THEN tr.units ELSE 0 END), 0) AS purchased_units,
                       COALESCE(SUM(CASE WHEN tr.type = 'purchase' THEN tr.amount ELSE 0 END), 0) AS purchased_value
                FROM products p
                LEFT JOIN transactions tr ON tr.product_code = p.code
                GROUP BY p.code
                ORDER BY p.code ASC
                """
            ).fetchall()

        filtered: list[dict[str, Any]] = []
        for r in tx_rows:
            if tf in ("sale", "purchase") and r["type"] != tf:
                continue
            if pc and r["product_code"] != pc:
                continue
            if q:
                haystack = f"{r['product_code']} {r['product_name']} {r['product_category']} {r['recorded_by_name']} {r['type']} {r['transaction_date']}".lower()
                if q not in haystack:
                    continue
            filtered.append(
                {
                    "id": int(r["id"]),
                    "product_code": r["product_code"],
                    "product_name": r["product_name"],
                    "product_category": r["product_category"],
                    "type": r["type"],
                    "units": int(r["units"]),
                    "amount": round(float(r["amount"]), 2),
                    "transaction_date": r["transaction_date"],
                    "recorded_by": int(r["recorded_by"]),
                    "recorded_by_name": r["recorded_by_name"],
                    "recorded_by_role": r["recorded_by_role"],
                    "created_at": r["created_at"],
                }
            )

        totals = {
            "sales_amount": round(sum(t["amount"] for t in filtered if t["type"] == "sale"), 2),
            "units_sold": sum(t["units"] for t in filtered if t["type"] == "sale"),
            "purchase_amount": round(sum(t["amount"] for t in filtered if t["type"] == "purchase"), 2),
            "units_purchased": sum(t["units"] for t in filtered if t["type"] == "purchase"),
        }

        product_performance = [
            {
                "code": r["code"],
                "name": r["name"],
                "category": r["category"],
                "mrp": round(float(r["mrp"]), 2),
                "opening_stock": int(r["opening_stock"]),
                "sold_units": int(r["sold_units"]),
                "sold_value": round(float(r["sold_value"]), 2),
                "purchased_units": int(r["purchased_units"]),
                "purchased_value": round(float(r["purchased_value"]), 2),
                "current_stock": int(r["opening_stock"]) + int(r["purchased_units"]) - int(r["sold_units"]),
            }
            for r in perf_rows
        ]

        return {
            "transactions": filtered,
            "totals": totals,
            "product_performance": product_performance,
            "opening_date": OPENING_DATE_STR,
            "today_dhaka": today_dhaka().isoformat(),
        }

    @app.post("/api/transactions", status_code=status.HTTP_201_CREATED)
    def record_transaction(
        payload: TransactionCreateRequest,
        user: dict[str, Any] = Depends(require_approved),
    ) -> dict[str, Any]:
        code = payload.product_code.strip().upper()
        try:
            tx_date = parse_iso_date(payload.transaction_date, "transaction_date")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        if tx_date < OPENING_DATE:
            raise HTTPException(
                status_code=400,
                detail=f"Transactions dated before {OPENING_DATE.strftime('%d-%m-%Y')} are not allowed.",
            )

        amount = round(float(payload.amount), 2)
        now = now_utc_iso()

        with write_db() as conn:
            product, current_stock = get_product_stock(conn, code)
            if product is None:
                raise HTTPException(status_code=404, detail=f"Product '{code}' not found.")
            if payload.type == "sale" and payload.units > current_stock:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Insufficient stock for {code} ({product['name']}): {current_stock} available, {payload.units} requested.",
                )
            cursor = conn.execute(
                """
                INSERT INTO transactions (product_code, type, units, amount, transaction_date, recorded_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (code, payload.type, payload.units, amount, tx_date.isoformat(), user["id"], now),
            )
            tx_id = int(cursor.lastrowid)
            new_stock = current_stock - payload.units if payload.type == "sale" else current_stock + payload.units
            row = conn.execute(
                """
                SELECT tr.id, tr.product_code, tr.type, tr.units, tr.amount,
                       tr.transaction_date, tr.recorded_by, tr.created_at,
                       p.name AS product_name, p.category AS product_category,
                       u.full_name AS recorded_by_name, u.role AS recorded_by_role
                FROM transactions tr
                JOIN products p ON p.code = tr.product_code
                JOIN users u ON u.id = tr.recorded_by
                WHERE tr.id = ?
                """,
                (tx_id,),
            ).fetchone()

        return {
            "transaction": {
                "id": int(row["id"]),
                "product_code": row["product_code"],
                "product_name": row["product_name"],
                "product_category": row["product_category"],
                "type": row["type"],
                "units": int(row["units"]),
                "amount": round(float(row["amount"]), 2),
                "transaction_date": row["transaction_date"],
                "recorded_by": int(row["recorded_by"]),
                "recorded_by_name": row["recorded_by_name"],
                "recorded_by_role": row["recorded_by_role"],
                "created_at": row["created_at"],
            },
            "current_stock": new_stock,
        }

    @app.delete("/api/transactions/{tx_id}")
    def delete_transaction(tx_id: int, _actor: dict[str, Any] = Depends(require_manager)) -> dict[str, Any]:
        with write_db() as conn:
            tx = conn.execute("SELECT * FROM transactions WHERE id = ?", (tx_id,)).fetchone()
            if tx is None:
                raise HTTPException(status_code=404, detail="Transaction not found.")
            product, current_stock = get_product_stock(conn, tx["product_code"])
            if tx["type"] == "purchase":
                projected = current_stock - int(tx["units"])
                if projected < 0:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            f"Cannot delete purchase for {tx['product_code']}: "
                            f"doing so would reduce stock below zero ({projected})."
                        ),
                    )
            else:
                projected = current_stock + int(tx["units"])
            conn.execute("DELETE FROM transactions WHERE id = ?", (tx_id,))
        return {
            "deleted": True,
            "id": tx_id,
            "product_code": tx["product_code"],
            "product_name": product["name"] if product else tx["product_code"],
            "current_stock": projected,
        }

    # ------------------------------------------------------------------
    # Products & Analytics
    # ------------------------------------------------------------------
    @app.get("/api/products")
    def list_products(
        window_days: int = Query(default=90, ge=1, le=3650),
        fast_threshold: int = Query(default=10, ge=1, le=100000),
        low_stock_threshold: int = Query(default=3, ge=0, le=100000),
        search: str = Query(default=""),
        category: str = Query(default=""),
        movement: str = Query(default=""),
        low_stock: bool = Query(default=False),
        _user: dict[str, Any] = Depends(require_approved),
    ) -> dict[str, Any]:
        today = today_dhaka()
        w_start, w_end = window_bounds(window_days, today)
        w_start_s, w_end_s = w_start.isoformat(), w_end.isoformat()

        with read_db() as conn:
            rows = conn.execute(
                """
                SELECT
                    p.code, p.name, p.category, p.opening_stock, p.mrp, p.created_at, p.updated_at,
                    COALESCE(SUM(CASE WHEN tr.type = 'purchase' THEN tr.units ELSE 0 END), 0) AS total_purchased,
                    COALESCE(SUM(CASE WHEN tr.type = 'sale' THEN tr.units ELSE 0 END), 0) AS total_sold,
                    COALESCE(SUM(CASE WHEN tr.type = 'sale' AND tr.transaction_date >= ? AND tr.transaction_date <= ? THEN tr.units ELSE 0 END), 0) AS window_sold_units,
                    COALESCE(SUM(CASE WHEN tr.type = 'sale' AND tr.transaction_date >= ? AND tr.transaction_date <= ? THEN tr.amount ELSE 0 END), 0) AS window_sold_value
                FROM products p
                LEFT JOIN transactions tr ON tr.product_code = p.code
                GROUP BY p.code
                ORDER BY p.code ASC
                """,
                (w_start_s, w_end_s, w_start_s, w_end_s),
            ).fetchall()

        all_products: list[dict[str, Any]] = []
        categories_set: set[str] = set()
        by_category: dict[str, list[dict[str, Any]]] = {}

        for r in rows:
            opening = int(r["opening_stock"])
            purchased = int(r["total_purchased"])
            sold = int(r["total_sold"])
            current_stock = opening + purchased - sold
            w_units = int(r["window_sold_units"])
            w_value = round(float(r["window_sold_value"]), 2)

            if w_units >= fast_threshold:
                mv = "fast"
            elif w_units >= 1:
                mv = "slow"
            else:
                mv = "non_moving"

            is_low = current_stock <= low_stock_threshold
            cat = r["category"]
            categories_set.add(cat)
            item = {
                "code": r["code"],
                "name": r["name"],
                "category": cat,
                "opening_stock": opening,
                "total_purchased": purchased,
                "total_sold": sold,
                "current_stock": current_stock,
                "mrp": round(float(r["mrp"]), 2),
                "window_sold_units": w_units,
                "window_sold_value": w_value,
                "movement": mv,
                "is_low_stock": is_low,
                "updated_at": r["updated_at"],
            }
            all_products.append(item)
            by_category.setdefault(cat, []).append(item)

        popular_by_category: list[dict[str, Any]] = []
        for cat in sorted(categories_set, key=lambda s: s.lower()):
            candidates = [p for p in by_category[cat] if p["window_sold_units"] > 0]
            if not candidates:
                popular_by_category.append({"category": cat, "product": None})
            else:
                # Deterministic tie-breaking: highest units, then highest sales value, then code ASC
                best = sorted(
                    candidates,
                    key=lambda p: (-p["window_sold_units"], -p["window_sold_value"], p["code"]),
                )[0]
                popular_by_category.append(
                    {
                        "category": cat,
                        "product": {
                            "code": best["code"],
                            "name": best["name"],
                            "window_sold_units": best["window_sold_units"],
                            "window_sold_value": best["window_sold_value"],
                            "current_stock": best["current_stock"],
                        },
                    }
                )

        # Apply display filters
        q = search.strip().lower()
        cat_filter = category.strip()
        mv_filter = movement.strip().lower()
        filtered = all_products
        if q:
            filtered = [p for p in filtered if q in p["code"].lower() or q in p["name"].lower()]
        if cat_filter:
            filtered = [p for p in filtered if p["category"] == cat_filter]
        if mv_filter in ("fast", "slow", "non_moving"):
            filtered = [p for p in filtered if p["movement"] == mv_filter]
        if low_stock:
            filtered = [p for p in filtered if p["is_low_stock"]]

        summary = {
            "total_products": len(all_products),
            "fast_moving": sum(1 for p in all_products if p["movement"] == "fast"),
            "slow_moving": sum(1 for p in all_products if p["movement"] == "slow"),
            "non_moving": sum(1 for p in all_products if p["movement"] == "non_moving"),
            "low_stock": sum(1 for p in all_products if p["is_low_stock"]),
        }

        return {
            "products": filtered,
            "categories": sorted(categories_set, key=lambda s: s.lower()),
            "popular_by_category": popular_by_category,
            "summary": summary,
            "config": {
                "window_days": window_days,
                "window_start": w_start_s,
                "window_end": w_end_s,
                "fast_threshold": fast_threshold,
                "low_stock_threshold": low_stock_threshold,
            },
            "opening_date": OPENING_DATE_STR,
        }

    @app.post("/api/products", status_code=status.HTTP_201_CREATED)
    def create_product(
        payload: ProductCreateRequest,
        _actor: dict[str, Any] = Depends(require_manager),
    ) -> dict[str, Any]:
        code = payload.code.strip().upper()
        name = payload.name.strip()
        category = payload.category.strip()
        if not code or not name or not category:
            raise HTTPException(status_code=400, detail="Code, name and category are required.")
        now = now_utc_iso()
        try:
            with write_db() as conn:
                conn.execute(
                    """
                    INSERT INTO products (code, name, category, opening_stock, mrp, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (code, name, category, payload.opening_stock, round(float(payload.mrp), 2), now, now),
                )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Product code '{code}' already exists.",
            ) from exc
        return {
            "product": {
                "code": code,
                "name": name,
                "category": category,
                "opening_stock": payload.opening_stock,
                "mrp": round(float(payload.mrp), 2),
                "current_stock": payload.opening_stock,
            }
        }

    @app.patch("/api/products/{code}")
    def update_product(
        code: str,
        payload: ProductUpdateRequest,
        _actor: dict[str, Any] = Depends(require_manager),
    ) -> dict[str, Any]:
        norm_code = code.strip().upper()
        now = now_utc_iso()
        with write_db() as conn:
            existing, current_stock = get_product_stock(conn, norm_code)
            if existing is None:
                raise HTTPException(status_code=404, detail=f"Product '{norm_code}' not found.")
            name = payload.name.strip() if payload.name is not None else existing["name"]
            category = payload.category.strip() if payload.category is not None else existing["category"]
            if not name or not category:
                raise HTTPException(status_code=400, detail="Name and category cannot be empty.")
            opening_stock = payload.opening_stock if payload.opening_stock is not None else int(existing["opening_stock"])
            mrp = round(float(payload.mrp), 2) if payload.mrp is not None else round(float(existing["mrp"]), 2)
            projected = current_stock + (opening_stock - int(existing["opening_stock"]))
            if projected < 0:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Cannot set opening stock to {opening_stock}: existing transactions would result in negative stock ({projected}).",
                )
            conn.execute(
                "UPDATE products SET name = ?, category = ?, opening_stock = ?, mrp = ?, updated_at = ? WHERE code = ?",
                (name, category, opening_stock, mrp, now, norm_code),
            )
        return {
            "product": {
                "code": norm_code,
                "name": name,
                "category": category,
                "opening_stock": opening_stock,
                "mrp": mrp,
                "current_stock": projected,
            }
        }

    @app.post("/api/products/import/preview")
    async def import_preview(
        stock_file: UploadFile | None = File(default=None),
        product_file: UploadFile | None = File(default=None),
        stock_mapping: str | None = Form(default=None),
        product_mapping: str | None = Form(default=None),
        _actor: dict[str, Any] = Depends(require_manager),
    ) -> dict[str, Any]:
        sf: tuple[str, bytes] | None = None
        pf: tuple[str, bytes] | None = None
        if stock_file is not None and stock_file.filename:
            data = await stock_file.read(MAX_UPLOAD_BYTES + 1)
            if len(data) > MAX_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="Stock file exceeds the 10 MB limit.")
            sf = (stock_file.filename, data)
        if product_file is not None and product_file.filename:
            data = await product_file.read(MAX_UPLOAD_BYTES + 1)
            if len(data) > MAX_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="Product file exceeds the 10 MB limit.")
            pf = (product_file.filename, data)

        s_map = _parse_json_dict(stock_mapping)
        p_map = _parse_json_dict(product_mapping)
        try:
            return build_import_preview(
                stock_file=sf,
                product_file=pf,
                stock_mapping_override=s_map,
                product_mapping_override=p_map,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/products/import/commit")
    def import_commit(
        payload: ImportCommitRequest,
        _actor: dict[str, Any] = Depends(require_manager),
    ) -> dict[str, Any]:
        try:
            return commit_import_rows(payload.rows)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # Catch-all for unknown /api paths so they return JSON 404 instead of SPA HTML
    @app.api_route("/api/{full_path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    def api_not_found(full_path: str) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": f"API endpoint not found: /api/{full_path}"})

    # ------------------------------------------------------------------
    # Static frontend
    # ------------------------------------------------------------------
    if (WEB_DIR / "js").exists():
        app.mount("/js", StaticFiles(directory=str(WEB_DIR / "js")), name="js")

    @app.get("/styles.css")
    def serve_styles() -> FileResponse:
        return FileResponse(WEB_DIR / "styles.css", media_type="text/css")

    @app.get("/")
    def serve_index() -> FileResponse:
        return FileResponse(WEB_DIR / "index.html", media_type="text/html")

    return app


app = create_app()
