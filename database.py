"""SQLite storage for past reviews (history tab)."""
import json
import sqlite3
from contextlib import closing

import config


def _connect():
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(str(config.DB_PATH))


def init_db():
    with closing(_connect()) as conn, conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            filename TEXT, language TEXT, score INTEGER,
            errors INTEGER, quality INTEGER, security INTEGER,
            tests_passed INTEGER, tests_total INTEGER,
            report_json TEXT NOT NULL)""")


def save_review(report):
    """Store a report and return its row id."""
    init_db()
    s = report["summary"]
    with closing(_connect()) as conn, conn:
        cursor = conn.execute(
            "INSERT INTO reviews (created_at, filename, language, score, errors, quality, security,"
            " tests_passed, tests_total, report_json) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (report["generated_at"], report["filename"], report["language"], s["score"], s["errors"],
             s["quality"], s["security"], s["tests_passed"], s["tests_total"],
             json.dumps(report, default=str)))
        return cursor.lastrowid


def list_reviews(limit=50):
    init_db()
    with closing(_connect()) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT id, created_at, filename, language, score, errors, quality, security, tests_passed,"
            " tests_total FROM reviews ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(row) for row in rows]


def get_review(review_id):
    init_db()
    with closing(_connect()) as conn:
        row = conn.execute("SELECT report_json FROM reviews WHERE id = ?", (review_id,)).fetchone()
    return json.loads(row[0]) if row else None


def delete_review(review_id):
    init_db()
    with closing(_connect()) as conn, conn:
        conn.execute("DELETE FROM reviews WHERE id = ?", (review_id,))
