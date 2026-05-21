"""SQLite metadata cache for email statistics and fast queries."""

import sqlite3
import os
from datetime import datetime

DB_PATH = os.path.join(os.path.expanduser("~"), ".emailclient", "cache.db")


def _ensure_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)


def get_conn() -> sqlite3.Connection:
    _ensure_db()
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_schema():
    conn = get_conn()
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS emails (
            id TEXT NOT NULL,
            folder TEXT NOT NULL,
            subject TEXT,
            sender TEXT,
            date TEXT,
            body_length INTEGER DEFAULT 0,
            snippet TEXT,
            fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (id, folder)
        )
    """
    )
    conn.commit()
    conn.close()


def upsert_emails(emails: list[dict], folder: str):
    """Insert or update email metadata in cache."""
    conn = get_conn()
    now = datetime.now().isoformat()
    for em in emails:
        conn.execute(
            """
            INSERT OR REPLACE INTO emails (id, folder, subject, sender, date, body_length, snippet, fetched_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
            (
                em["id"],
                folder,
                em.get("subject", ""),
                em.get("from", ""),
                em.get("date", ""),
                len(em.get("snippet", "")),
                em.get("snippet", ""),
                now,
            ),
        )
    conn.commit()
    conn.close()


def remove_from_cache(email_ids: list[str], folder: str):
    """Remove deleted emails from cache."""
    if not email_ids:
        return
    conn = get_conn()
    placeholders = ",".join("?" for _ in email_ids)
    conn.execute(
        f"DELETE FROM emails WHERE folder = ? AND id IN ({placeholders})",
        [folder] + email_ids,
    )
    conn.commit()
    conn.close()


def prune_stale(folder: str, current_ids: list[str]):
    """Remove cache entries for emails no longer in the folder."""
    conn = get_conn()
    placeholders = ",".join("?" for _ in current_ids)
    if current_ids:
        conn.execute(
            f"DELETE FROM emails WHERE folder = ? AND id NOT IN ({placeholders})",
            [folder] + current_ids,
        )
    else:
        conn.execute("DELETE FROM emails WHERE folder = ?", [folder])
    conn.commit()
    conn.close()


def count_by_date_range(folder: str, start_date: str, end_date: str) -> int:
    conn = get_conn()
    cursor = conn.execute(
        "SELECT COUNT(*) FROM emails WHERE folder = ? AND date >= ? AND date <= ?",
        (folder, start_date, end_date),
    )
    result = cursor.fetchone()[0]
    conn.close()
    return result


def top_senders(folder: str, limit: int = 10) -> list[tuple[str, int]]:
    conn = get_conn()
    cursor = conn.execute(
        """
        SELECT sender, COUNT(*) as cnt FROM emails
        WHERE folder = ?
        GROUP BY sender ORDER BY cnt DESC LIMIT ?
    """,
        (folder, limit),
    )
    results = cursor.fetchall()
    conn.close()
    return results


def emails_per_day(folder: str, days: int = 30) -> list[tuple[str, int]]:
    conn = get_conn()
    cursor = conn.execute(
        """
        SELECT date, COUNT(*) as cnt FROM emails
        WHERE folder = ? AND fetched_at > datetime('now', ? || ' days')
        GROUP BY date ORDER BY date
    """,
        (folder, f"-{days}"),
    )
    results = cursor.fetchall()
    conn.close()
    return results


def get_cached_ids(folder: str) -> set[str]:
    conn = get_conn()
    cursor = conn.execute("SELECT id FROM emails WHERE folder = ?", [folder])
    results = {row[0] for row in cursor.fetchall()}
    conn.close()
    return results


def cache_age(folder: str) -> float | None:
    """Return the age of the newest cache entry in hours, or None if empty."""
    conn = get_conn()
    cursor = conn.execute(
        "SELECT MAX(fetched_at) FROM emails WHERE folder = ?", [folder]
    )
    row = cursor.fetchone()
    conn.close()
    if not row or not row[0]:
        return None
    try:
        newest = datetime.fromisoformat(row[0])
        return (datetime.now() - newest).total_seconds() / 3600
    except (ValueError, TypeError):
        return None


# Initialize schema on import
init_schema()
