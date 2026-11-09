import json
import sqlite3
from contextlib import closing
from datetime import datetime

DB_PATH = "quickberry.db"


def _run(sql, params=()):
    with closing(sqlite3.connect(DB_PATH)) as conn, conn:
        return conn.execute(sql, params).lastrowid


def _rows(sql, params=()):
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(r) for r in conn.execute(sql, params)]


def _now():
    return datetime.now().isoformat(timespec="seconds")


def init_db():
    _run("""CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL,
            language TEXT NOT NULL, transcript TEXT NOT NULL)""")
    try:
        _run("ALTER TABLE sessions ADD COLUMN title TEXT")
    except sqlite3.OperationalError:
        pass  # column already exists
    _run("""CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER NOT NULL REFERENCES sessions(id),
            created_at TEXT NOT NULL, summary TEXT NOT NULL, key_points TEXT NOT NULL)""")
    _run("""CREATE TABLE IF NOT EXISTS quizzes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER NOT NULL REFERENCES sessions(id),
            created_at TEXT NOT NULL, data TEXT NOT NULL)""")
    _run("""CREATE TABLE IF NOT EXISTS suggestions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER NOT NULL REFERENCES sessions(id),
            created_at TEXT NOT NULL, data TEXT NOT NULL)""")


def save_session(language, transcript):
    return _run("INSERT INTO sessions (created_at, language, transcript) VALUES (?, ?, ?)",
                (_now(), language, transcript))


def update_session_transcript(session_id, transcript):
    _run("UPDATE sessions SET transcript = ? WHERE id = ?", (transcript, session_id))


def save_notes(session_id, summary, key_points):
    return _run("INSERT INTO notes (session_id, created_at, summary, key_points) VALUES (?, ?, ?, ?)",
                (session_id, _now(), summary, json.dumps(key_points, ensure_ascii=False)))


def save_quiz(session_id, data):
    return _run("INSERT INTO quizzes (session_id, created_at, data) VALUES (?, ?, ?)",
                (session_id, _now(), json.dumps(data, ensure_ascii=False)))
def save_suggestions(session_id, data):
    return _run("INSERT INTO suggestions (session_id, created_at, data) VALUES (?, ?, ?)",
                (session_id, _now(), json.dumps(data, ensure_ascii=False)))


def list_sessions():
    return _rows("""SELECT s.id, s.created_at, s.title, substr(s.transcript, 1, 90) AS preview,
            (SELECT COUNT(*) FROM notes n WHERE n.session_id = s.id) AS has_notes,
            (SELECT COUNT(*) FROM quizzes q WHERE q.session_id = s.id) AS has_quiz
            FROM sessions s ORDER BY s.id DESC""")


def get_session(session_id):
    rows = _rows("SELECT * FROM sessions WHERE id = ?", (session_id,))
    if not rows:
        return None
    s = rows[0]
    n = _rows("SELECT summary, key_points FROM notes WHERE session_id = ? ORDER BY id DESC LIMIT 1", (session_id,))
    q = _rows("SELECT data FROM quizzes WHERE session_id = ? ORDER BY id DESC LIMIT 1", (session_id,))
    s["notes"] = {"summary": n[0]["summary"], "key_points": json.loads(n[0]["key_points"])} if n else None
    s["quiz"] = json.loads(q[0]["data"]) if q else None
    g = _rows("SELECT data FROM suggestions WHERE session_id = ? ORDER BY id DESC LIMIT 1", (session_id,))
    s["suggestions"] = json.loads(g[0]["data"]) if g else None
    return s


def rename_session(session_id, title):
    _run("UPDATE sessions SET title = ? WHERE id = ?", (title or None, session_id))


def delete_session(session_id):
    for table in ("notes", "quizzes","suggestions"):
        _run(f"DELETE FROM {table} WHERE session_id = ?", (session_id,))
    _run("DELETE FROM sessions WHERE id = ?", (session_id,))