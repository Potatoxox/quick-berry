"""Quick Berry accounts, plans and daily usage limits. No extra packages needed."""
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel

import db

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Placeholder limits: change freely once you know your real Groq cost per hour.
FREE_DAILY_SECONDS = 30 * 60
PREMIUM_DAILY_SECONDS = 8 * 3600
COOKIE = "qb_session"
# Only these files are public. Everything else (quickberry.db, *.py) stays private.
PUBLIC_FILES = {"style.css", "logo.png", "logo.svg", "recorder-worklet.js", "account.js"}
router = APIRouter()


def _now():
    return datetime.now().isoformat(timespec="seconds")


# ---------- passwords and sessions ----------
def hash_pw(pw):
    salt = os.urandom(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2 ** 14, r=8, p=1)
    return salt.hex() + "$" + h.hex()


def check_pw(pw, stored):
    try:
        salt, h = stored.split("$")
        test = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1)
        return hmac.compare_digest(test.hex(), h)
    except Exception:
        return False


def _start_session(response, user_id):
    token = secrets.token_urlsafe(32)
    expires = (datetime.now() + timedelta(days=30)).isoformat(timespec="seconds")
    db._run("INSERT INTO auth_sessions (token, user_id, expires_at) VALUES (?, ?, ?)",
            (token, user_id, expires))
    response.set_cookie(COOKIE, token, httponly=True, samesite="lax", max_age=30 * 86400)


def _user_by_token(token):
    if not token:
        return None
    rows = db._rows("""SELECT u.* FROM auth_sessions a JOIN users u ON u.id = a.user_id
                       WHERE a.token = ? AND a.expires_at > ?""", (token, _now()))
    return rows[0] if rows else None


def current(request):
    return _user_by_token(request.cookies.get(COOKIE))


def ws_user(websocket):
    return _user_by_token(websocket.cookies.get(COOKIE))


def uid(request):
    user = current(request)
    if not user:
        raise HTTPException(status_code=401, detail="Please log in.")
    return user["id"]


# ---------- per-user sessions (helpers used by main.py) ----------
def claim(session_id, user_id):
    db._run("UPDATE sessions SET user_id = ? WHERE id = ?", (user_id, session_id))


def owns(session_id, user_id):
    return bool(db._rows("SELECT 1 FROM sessions WHERE id = ? AND user_id = ?", (session_id, user_id)))


def list_for(user_id):
    return db._rows("""SELECT s.id, s.created_at, s.title, substr(s.transcript, 1, 90) AS preview,
            (SELECT COUNT(*) FROM notes n WHERE n.session_id = s.id) AS has_notes,
            (SELECT COUNT(*) FROM quizzes q WHERE q.session_id = s.id) AS has_quiz
            FROM sessions s WHERE s.user_id = ? ORDER BY s.id DESC""", (user_id,))


# ---------- plans and daily usage ----------
def limit_for(user):
    if user["role"] == "admin":
        return 0  # admins have no daily recording limit
    return PREMIUM_DAILY_SECONDS if user["plan"] == "premium" else FREE_DAILY_SECONDS


def used_today(user_id):
    rows = db._rows("SELECT seconds FROM usage WHERE user_id = ? AND day = ?",
                    (user_id, date.today().isoformat()))
    return rows[0]["seconds"] if rows else 0


def over_limit(user):
    if user["role"] == "admin":
        return False
    return used_today(user["id"]) >= limit_for(user)


def add_usage(user_id, seconds):
    day = date.today().isoformat()
    db._run("""INSERT INTO usage (user_id, day, seconds) VALUES (?, ?, ?)
               ON CONFLICT(user_id, day) DO UPDATE SET seconds = seconds + excluded.seconds""",
            (user_id, day, max(0.0, float(seconds))))


def _public(user):
    n = db._rows("SELECT COUNT(*) AS c FROM sessions WHERE user_id = ?", (user["id"],))[0]["c"]
    is_admin = user["role"] == "admin"
    return {"id": user["id"], "name": user["name"], "email": user["email"], "role": user["role"],
            "plan": "admin" if is_admin else user["plan"], "created_at": user["created_at"], "lectures": n,
            "used_seconds": round(used_today(user["id"])), "limit_seconds": limit_for(user),
            "unlimited": is_admin}


# ---------- routes ----------
class SignupReq(BaseModel):
    name: str
    email: str
    password: str


class LoginReq(BaseModel):
    email: str
    password: str


def _err(msg, code=400):
    return JSONResponse({"error": msg}, status_code=code)


@router.post("/api/auth/signup")
def signup(req: SignupReq):
    name, email = req.name.strip()[:80], req.email.strip().lower()
    if not name:
        return _err("Please enter your name.")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return _err("Please enter a valid email address.")
    if len(req.password) < 8 or not re.search(r"[^A-Za-z0-9\s]", req.password):
        return _err("Your password needs at least 8 characters and one special character, such as ! @ # $ %.")
    admin_email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
    role = "admin" if admin_email and email == admin_email else "student"
    try:
        new_id = db._run("INSERT INTO users (name, email, pw_hash, role, plan, created_at) VALUES (?, ?, ?, ?, 'free', ?)",
                         (name, email, hash_pw(req.password), role, _now()))
    except sqlite3.IntegrityError:
        return _err("An account with this email already exists. Try logging in.", 409)
    if db._rows("SELECT COUNT(*) AS c FROM users")[0]["c"] == 1:
        db._run("UPDATE sessions SET user_id = ? WHERE user_id IS NULL", (new_id,))  # keep your old lectures
    resp = JSONResponse({"ok": True})
    _start_session(resp, new_id)
    return resp


@router.post("/api/auth/login")
def login(req: LoginReq):
    email = req.email.strip().lower()
    rows = db._rows("SELECT * FROM users WHERE email = ?", (email,))
    if not rows or not check_pw(req.password, rows[0]["pw_hash"]):
        return _err("Wrong email or password.", 401)
    admin_email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
    if admin_email and email == admin_email and rows[0]["role"] != "admin":
        db._run("UPDATE users SET role = 'admin' WHERE id = ?", (rows[0]["id"],))
    resp = JSONResponse({"ok": True})
    _start_session(resp, rows[0]["id"])
    return resp


@router.post("/api/auth/logout")
def logout(request: Request):
    token = request.cookies.get(COOKIE)
    if token:
        db._run("DELETE FROM auth_sessions WHERE token = ?", (token,))
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(COOKIE)
    return resp


@router.get("/api/auth/me")
def me(request: Request):
    user = current(request)
    return _public(user) if user else _err("Please log in.", 401)


@router.post("/api/billing/upgrade")
def upgrade(request: Request):
    """DEMO checkout: switches the plan with no payment. Replace with a real provider later."""
    user = current(request)
    if not user:
        raise HTTPException(status_code=401, detail="Please log in.")
    if user["role"] == "admin":
        return {"ok": True, "plan": "admin"}
    db._run("UPDATE users SET plan = 'premium' WHERE id = ?", (user["id"],))
    return {"ok": True, "plan": "premium"}


# ---------- admin routes ----------
class AdminUserUpdateReq(BaseModel):
    plan: Optional[str] = None
    role: Optional[str] = None


def require_admin(request: Request):
    user = current(request)
    if not user:
        raise HTTPException(status_code=401, detail="Please log in.")
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Admin access required.")
    return user


@router.get("/api/admin/overview")
def admin_overview(request: Request):
    require_admin(request)
    today = date.today().isoformat()
    users = db._rows("""
        SELECT u.id, u.name, u.email, u.role, u.plan, u.created_at,
               (SELECT COUNT(*) FROM sessions s WHERE s.user_id = u.id) AS lectures,
               COALESCE((SELECT g.seconds FROM usage g WHERE g.user_id = u.id AND g.day = ?), 0) AS used_today
        FROM users u
        ORDER BY CASE WHEN u.role = 'admin' THEN 0 ELSE 1 END, u.id DESC
    """, (today,))
    for u in users:
        is_adm = u["role"] == "admin"
        u["effective_plan"] = "admin" if is_adm else u["plan"]
        u["used_today"] = round(u["used_today"])
        u["limit_seconds"] = 0 if is_adm else (PREMIUM_DAILY_SECONDS if u["plan"] == "premium" else FREE_DAILY_SECONDS)

    total_sessions = db._rows("SELECT COUNT(*) AS c FROM sessions")[0]["c"]
    sessions_today = db._rows("SELECT COUNT(*) AS c FROM sessions WHERE substr(created_at, 1, 10) = ?", (today,))[0]["c"]
    total_notes = db._rows("SELECT COUNT(*) AS c FROM notes")[0]["c"]
    total_quizzes = db._rows("SELECT COUNT(*) AS c FROM quizzes")[0]["c"]
    total_suggestions = db._rows("SELECT COUNT(*) AS c FROM suggestions")[0]["c"]
    used_today_total = round(db._rows("SELECT COALESCE(SUM(seconds), 0) AS s FROM usage WHERE day = ?", (today,))[0]["s"])
    used_all_time = round(db._rows("SELECT COALESCE(SUM(seconds), 0) AS s FROM usage")[0]["s"])

    days = [(date.today() - timedelta(days=i)).isoformat() for i in range(6, -1, -1)]
    usage_rows = db._rows("SELECT day, COALESCE(SUM(seconds), 0) AS s FROM usage WHERE day >= ? GROUP BY day", (days[0],))
    usage_map = {r["day"]: round(r["s"]) for r in usage_rows}
    daily_usage = [{"day": d, "seconds": usage_map.get(d, 0)} for d in days]

    recent_sessions = db._rows("""
        SELECT s.id, s.created_at, s.title, substr(s.transcript, 1, 90) AS preview,
               u.id AS user_id, COALESCE(u.name, 'Unassigned') AS user_name, COALESCE(u.email, '') AS user_email,
               (SELECT COUNT(*) FROM notes n WHERE n.session_id = s.id) AS has_notes,
               (SELECT COUNT(*) FROM quizzes q WHERE q.session_id = s.id) AS has_quiz
        FROM sessions s
        LEFT JOIN users u ON u.id = s.user_id
        ORDER BY s.id DESC
        LIMIT 10
    """)

    return {
        "stats": {
            "total_users": len(users),
            "admin_users": sum(1 for u in users if u["effective_plan"] == "admin"),
            "premium_users": sum(1 for u in users if u["effective_plan"] == "premium"),
            "free_users": sum(1 for u in users if u["effective_plan"] == "free"),
            "total_sessions": total_sessions,
            "sessions_today": sessions_today,
            "total_notes": total_notes,
            "total_quizzes": total_quizzes,
            "total_suggestions": total_suggestions,
            "used_today_seconds": used_today_total,
            "total_used_seconds": used_all_time,
        },
        "daily_usage": daily_usage,
        "users": users,
        "recent_sessions": recent_sessions,
        "system": {
            "groq_configured": bool(os.environ.get("GROQ_API_KEY", "").strip()),
            "admin_email_configured": bool(os.environ.get("ADMIN_EMAIL", "").strip()),
            "free_daily_minutes": FREE_DAILY_SECONDS // 60,
            "premium_daily_minutes": PREMIUM_DAILY_SECONDS // 60,
            "whisper_local": "small.en",
            "llm_model": "openai/gpt-oss-120b",
        },
    }


@router.patch("/api/admin/users/{target_id}")
def admin_update_user(target_id: int, req: AdminUserUpdateReq, request: Request):
    admin = require_admin(request)
    rows = db._rows("SELECT * FROM users WHERE id = ?", (target_id,))
    if not rows:
        return _err("User not found.", 404)
    if req.role is not None:
        if req.role not in ("student", "admin"):
            return _err("Invalid role.")
        if target_id == admin["id"] and req.role != "admin":
            return _err("You cannot remove your own admin role.")
        db._run("UPDATE users SET role = ? WHERE id = ?", (req.role, target_id))
    if req.plan is not None:
        if req.plan not in ("free", "premium"):
            return _err("Invalid plan.")
        db._run("UPDATE users SET plan = ? WHERE id = ?", (req.plan, target_id))
    return {"ok": True}


@router.post("/api/admin/users/{target_id}/reset-usage")
def admin_reset_usage(target_id: int, request: Request):
    require_admin(request)
    if not db._rows("SELECT id FROM users WHERE id = ?", (target_id,)):
        return _err("User not found.", 404)
    db._run("DELETE FROM usage WHERE user_id = ? AND day = ?", (target_id, date.today().isoformat()))
    return {"ok": True}


@router.delete("/api/admin/users/{target_id}")
def admin_delete_user(target_id: int, request: Request):
    admin = require_admin(request)
    if target_id == admin["id"]:
        return _err("You cannot delete your own admin account.")
    if not db._rows("SELECT id FROM users WHERE id = ?", (target_id,)):
        return _err("User not found.", 404)
    for s in db._rows("SELECT id FROM sessions WHERE user_id = ?", (target_id,)):
        db.delete_session(s["id"])
    db._run("DELETE FROM auth_sessions WHERE user_id = ?", (target_id,))
    db._run("DELETE FROM usage WHERE user_id = ?", (target_id,))
    db._run("DELETE FROM users WHERE id = ?", (target_id,))
    return {"ok": True}


@router.delete("/api/admin/sessions/{session_id}")
def admin_delete_session(session_id: int, request: Request):
    require_admin(request)
    if not db._rows("SELECT id FROM sessions WHERE id = ?", (session_id,)):
        return _err("Session not found.", 404)
    db.delete_session(session_id)
    return {"ok": True}


# ---------- setup ----------
def init(app):
    db._run("""CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
            pw_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'student',
            plan TEXT NOT NULL DEFAULT 'free', created_at TEXT NOT NULL)""")
    db._run("""CREATE TABLE IF NOT EXISTS auth_sessions (
            token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires_at TEXT NOT NULL)""")
    db._run("""CREATE TABLE IF NOT EXISTS usage (
            user_id INTEGER NOT NULL, day TEXT NOT NULL, seconds REAL NOT NULL DEFAULT 0,
            PRIMARY KEY (user_id, day))""")
    try:
        db._run("ALTER TABLE sessions ADD COLUMN user_id INTEGER")
    except sqlite3.OperationalError:
        pass
    app.include_router(router)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        p = request.url.path
        if p.startswith("/api/") and not p.startswith("/api/auth/") and not current(request):
            return _err("Please log in.", 401)
        return await call_next(request)

    NO_CACHE = {"Cache-Control": "no-store"}

    @app.get("/")
    def home(request: Request):
        page = "index.html" if current(request) else "landing.html"
        return FileResponse(page, headers=NO_CACHE)

    @app.get("/login")
    @app.get("/signup")
    def auth_page(request: Request):
        if current(request):
            return RedirectResponse("/", headers=NO_CACHE)
        return FileResponse("auth.html", headers=NO_CACHE)

    @app.get("/static/{name}")
    def static_file(name: str):
        if name in PUBLIC_FILES and os.path.exists(name):
            return FileResponse(name)
        raise HTTPException(status_code=404)