"""Tests for db.py — SQLite cache operations with temporary databases."""

import pytest
import os
import sqlite3
from datetime import datetime, timedelta

import db


@pytest.fixture(autouse=True)
def _test_db(monkeypatch, tmp_path):
    """Redirect db.DB_PATH to a temp file and re-init schema for each test."""
    test_db = str(tmp_path / "test_cache.db")
    monkeypatch.setattr(db, "DB_PATH", test_db)
    # Re-init schema on the test database
    db.init_schema()
    yield
    # Best-effort cleanup
    try:
        conn = db.get_conn()
        conn.close()
    except Exception:
        pass


# ---------------------------------------------------------------------------
# get_conn & init_schema
# ---------------------------------------------------------------------------

class TestConnAndSchema:
    def test_get_conn_creates_directory(self, monkeypatch, tmp_path):
        nested = tmp_path / "a" / "b" / "c" / "test.db"
        monkeypatch.setattr(db, "DB_PATH", str(nested))
        conn = db.get_conn()
        assert os.path.exists(os.path.dirname(str(nested)))
        conn.close()

    def test_get_conn_returns_connection(self):
        conn = db.get_conn()
        assert isinstance(conn, sqlite3.Connection)
        conn.close()

    def test_init_schema_creates_table(self):
        conn = db.get_conn()
        cursor = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='emails'"
        )
        assert cursor.fetchone() is not None
        conn.close()

    def test_schema_columns(self):
        conn = db.get_conn()
        cursor = conn.execute("PRAGMA table_info(emails)")
        cols = {row[1] for row in cursor.fetchall()}
        expected = {"id", "folder", "subject", "sender", "date",
                    "body_length", "snippet", "fetched_at"}
        assert expected.issubset(cols)
        conn.close()

    def test_idempotent_init(self):
        """init_schema can be called multiple times without error."""
        db.init_schema()
        db.init_schema()
        conn = db.get_conn()
        cursor = conn.execute("SELECT COUNT(*) FROM emails")
        assert cursor.fetchone()[0] == 0
        conn.close()


# ---------------------------------------------------------------------------
# upsert_emails
# ---------------------------------------------------------------------------

class TestUpsertEmails:
    def test_insert(self):
        emails = [{"id": "1", "subject": "Hello", "from": "a@b.com",
                   "date": "21-May-2026", "snippet": "Hi"}]
        db.upsert_emails(emails, "INBOX")
        conn = db.get_conn()
        row = conn.execute("SELECT * FROM emails").fetchone()
        assert row is not None
        assert row[0] == "1"  # id
        assert row[1] == "INBOX"  # folder
        assert row[2] == "Hello"  # subject
        assert row[3] == "a@b.com"  # sender
        assert row[5] == 2  # body_length = len("Hi")
        conn.close()

    def test_empty_list(self):
        """Inserting empty list does nothing."""
        db.upsert_emails([], "INBOX")
        conn = db.get_conn()
        count = conn.execute("SELECT COUNT(*) FROM emails").fetchone()[0]
        assert count == 0
        conn.close()

    def test_replace_existing(self):
        emails = [{"id": "1", "subject": "Old", "from": "a@b.com",
                   "date": "20-May-2026", "snippet": "Old body"}]
        db.upsert_emails(emails, "INBOX")
        emails[0]["subject"] = "Updated"
        emails[0]["snippet"] = "New body"
        db.upsert_emails(emails, "INBOX")
        conn = db.get_conn()
        rows = conn.execute("SELECT * FROM emails").fetchall()
        assert len(rows) == 1
        assert rows[0][2] == "Updated"  # subject
        conn.close()

    def test_multiple_emails(self):
        emails = [
            {"id": "1", "subject": "A", "from": "a@b.com",
             "date": "21-May-2026", "snippet": "a"},
            {"id": "2", "subject": "B", "from": "b@c.com",
             "date": "22-May-2026", "snippet": "b"},
        ]
        db.upsert_emails(emails, "INBOX")
        conn = db.get_conn()
        count = conn.execute("SELECT COUNT(*) FROM emails").fetchone()[0]
        assert count == 2
        conn.close()

    def test_different_folders(self):
        db.upsert_emails([{"id": "1", "subject": "A", "from": "a@b.com",
                           "date": "21-May-2026", "snippet": "a"}], "INBOX")
        db.upsert_emails([{"id": "1", "subject": "A", "from": "a@b.com",
                           "date": "21-May-2026", "snippet": "a"}], "SENT")
        conn = db.get_conn()
        count = conn.execute("SELECT COUNT(*) FROM emails").fetchone()[0]
        assert count == 2
        conn.close()


# ---------------------------------------------------------------------------
# remove_from_cache
# ---------------------------------------------------------------------------

class TestRemoveFromCache:
    def test_remove_single(self):
        db.upsert_emails([{"id": "1", "subject": "A", "from": "a@b.com",
                           "date": "21-May-2026", "snippet": "a"}], "INBOX")
        db.remove_from_cache(["1"], "INBOX")
        conn = db.get_conn()
        count = conn.execute("SELECT COUNT(*) FROM emails").fetchone()[0]
        assert count == 0
        conn.close()

    def test_remove_multiple(self):
        db.upsert_emails([
            {"id": "1", "subject": "A", "from": "a@b.com",
             "date": "21-May-2026", "snippet": "a"},
            {"id": "2", "subject": "B", "from": "b@c.com",
             "date": "22-May-2026", "snippet": "b"},
        ], "INBOX")
        db.remove_from_cache(["1", "2"], "INBOX")
        conn = db.get_conn()
        count = conn.execute("SELECT COUNT(*) FROM emails").fetchone()[0]
        assert count == 0
        conn.close()

    def test_empty_ids_noop(self):
        db.remove_from_cache([], "INBOX")
        conn = db.get_conn()
        # Just verify no exception
        conn.close()

    def test_remove_only_target_folder(self):
        db.upsert_emails([{"id": "1", "subject": "A", "from": "a@b.com",
                           "date": "21-May-2026", "snippet": "a"}], "INBOX")
        db.upsert_emails([{"id": "1", "subject": "A", "from": "a@b.com",
                           "date": "21-May-2026", "snippet": "a"}], "SENT")
        db.remove_from_cache(["1"], "INBOX")
        conn = db.get_conn()
        count = conn.execute("SELECT COUNT(*) FROM emails").fetchone()[0]
        assert count == 1
        conn.close()


# ---------------------------------------------------------------------------
# prune_stale
# ---------------------------------------------------------------------------

class TestPruneStale:
    def test_remove_stale(self):
        db.upsert_emails([
            {"id": "1", "subject": "A", "from": "a@b.com",
             "date": "21-May-2026", "snippet": "a"},
            {"id": "2", "subject": "B", "from": "b@c.com",
             "date": "22-May-2026", "snippet": "b"},
        ], "INBOX")
        db.prune_stale("INBOX", ["1"])
        conn = db.get_conn()
        rows = conn.execute("SELECT id FROM emails").fetchall()
        ids = {r[0] for r in rows}
        assert ids == {"1"}
        conn.close()

    def test_empty_current_ids_removes_all(self):
        db.upsert_emails([{"id": "1", "subject": "A", "from": "a@b.com",
                           "date": "21-May-2026", "snippet": "a"}], "INBOX")
        db.prune_stale("INBOX", [])
        conn = db.get_conn()
        count = conn.execute("SELECT COUNT(*) FROM emails").fetchone()[0]
        assert count == 0
        conn.close()

    def test_prune_preserves_other_folders(self):
        db.upsert_emails([{"id": "1", "subject": "A", "from": "a@b.com",
                           "date": "21-May-2026", "snippet": "a"}], "INBOX")
        db.upsert_emails([{"id": "1", "subject": "A", "from": "a@b.com",
                           "date": "21-May-2026", "snippet": "a"}], "SENT")
        db.prune_stale("INBOX", [])
        conn = db.get_conn()
        rows = conn.execute("SELECT folder FROM emails").fetchall()
        folders = [r[0] for r in rows]
        assert folders == ["SENT"]
        conn.close()


# ---------------------------------------------------------------------------
# count_by_date_range
# ---------------------------------------------------------------------------

class TestCountByDateRange:
    def test_count_in_range(self):
        db.upsert_emails([{"id": "1", "subject": "A", "from": "a@b.com",
                           "date": "20-May-2026", "snippet": "a"}], "INBOX")
        db.upsert_emails([{"id": "2", "subject": "B", "from": "b@c.com",
                           "date": "25-May-2026", "snippet": "b"}], "INBOX")
        count = db.count_by_date_range("INBOX", "19-May-2026", "22-May-2026")
        assert count == 1

    def test_empty_range(self):
        count = db.count_by_date_range("INBOX", "01-Jan-2000", "31-Dec-2000")
        assert count == 0

    def test_all_in_range(self):
        db.upsert_emails([{"id": "1", "subject": "A", "from": "a@b.com",
                           "date": "20-May-2026", "snippet": "a"}], "INBOX")
        count = db.count_by_date_range("INBOX", "01-May-2026", "31-May-2026")
        assert count == 1


# ---------------------------------------------------------------------------
# top_senders
# ---------------------------------------------------------------------------

class TestTopSenders:
    def test_top_senders(self):
        db.upsert_emails([
            {"id": "1", "subject": "A", "from": "x@y.com",
             "date": "21-May-2026", "snippet": "a"},
            {"id": "2", "subject": "B", "from": "x@y.com",
             "date": "22-May-2026", "snippet": "b"},
            {"id": "3", "subject": "C", "from": "z@w.com",
             "date": "23-May-2026", "snippet": "c"},
        ], "INBOX")
        senders = db.top_senders("INBOX", limit=5)
        assert len(senders) == 2
        # x@y.com has 2, z@w.com has 1
        assert senders[0] == ("x@y.com", 2)
        assert senders[1] == ("z@w.com", 1)

    def test_empty_db(self):
        senders = db.top_senders("INBOX")
        assert senders == []

    def test_limit(self):
        db.upsert_emails([
            {"id": str(i), "subject": "S", "from": f"s{i}@t.com",
             "date": "21-May-2026", "snippet": "x"}
            for i in range(5)
        ], "INBOX")
        senders = db.top_senders("INBOX", limit=2)
        assert len(senders) == 2


# ---------------------------------------------------------------------------
# emails_per_day
# ---------------------------------------------------------------------------

class TestEmailsPerDay:
    def test_per_day(self):
        db.upsert_emails([
            {"id": "1", "subject": "A", "from": "a@b.com",
             "date": "21-May-2026", "snippet": "a"},
            {"id": "2", "subject": "B", "from": "b@c.com",
             "date": "21-May-2026", "snippet": "b"},
            {"id": "3", "subject": "C", "from": "c@d.com",
             "date": "22-May-2026", "snippet": "c"},
        ], "INBOX")
        per_day = db.emails_per_day("INBOX", days=30)
        assert len(per_day) >= 1
        day_counts = dict(per_day)
        assert day_counts.get("21-May-2026", 0) >= 1

    def test_empty(self):
        per_day = db.emails_per_day("INBOX", days=30)
        assert per_day == []


# ---------------------------------------------------------------------------
# get_cached_ids
# ---------------------------------------------------------------------------

class TestGetCachedIds:
    def test_returns_ids(self):
        db.upsert_emails([
            {"id": "1", "subject": "A", "from": "a@b.com",
             "date": "21-May-2026", "snippet": "a"},
            {"id": "2", "subject": "B", "from": "b@c.com",
             "date": "22-May-2026", "snippet": "b"},
        ], "INBOX")
        ids = db.get_cached_ids("INBOX")
        assert ids == {"1", "2"}

    def test_empty(self):
        ids = db.get_cached_ids("INBOX")
        assert ids == set()

    def test_folder_isolation(self):
        db.upsert_emails([{"id": "1", "subject": "A", "from": "a@b.com",
                           "date": "21-May-2026", "snippet": "a"}], "INBOX")
        ids = db.get_cached_ids("SENT")
        assert ids == set()


# ---------------------------------------------------------------------------
# cache_age
# ---------------------------------------------------------------------------

class TestCacheAge:
    def test_empty_cache_returns_none(self):
        age = db.cache_age("INBOX")
        assert age is None

    def test_recent_cache(self):
        db.upsert_emails([{"id": "1", "subject": "A", "from": "a@b.com",
                           "date": "21-May-2026", "snippet": "a"}], "INBOX")
        age = db.cache_age("INBOX")
        assert age is not None
        assert age < 1  # Less than 1 hour old

    def test_invalid_timestamp_returns_none(self):
        """If fetched_at is garbage, cache_age returns None."""
        conn = db.get_conn()
        conn.execute(
            "INSERT INTO emails (id, folder, fetched_at) VALUES (?, ?, ?)",
            ("1", "INBOX", "not-a-timestamp"),
        )
        conn.commit()
        conn.close()
        age = db.cache_age("INBOX")
        assert age is None

    def test_null_timestamp_returns_none(self):
        conn = db.get_conn()
        conn.execute(
            "INSERT INTO emails (id, folder, fetched_at) VALUES (?, ?, NULL)",
            ("1", "INBOX"),
        )
        conn.commit()
        conn.close()
        age = db.cache_age("INBOX")
        assert age is None
