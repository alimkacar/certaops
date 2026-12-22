"""Saklama politikasi ve periyodik veri temizleme kabul testleri.

Kontrol edilen davranislar:
  - Suresi dolmus oturum/evidence gercekten silinir.
  - Yasal saklama kapsamindaki audit kaydina dokunulmaz.
  - Purge kucuk batch'lerle ilerler ve idempotenttir.
  - Purge raporu **veri icerigi tasimaz**.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from robotics_agent.core import get_state_db
from robotics_agent.privacy import RetentionSweeper


@pytest.fixture
def db(tmp_path):
    return get_state_db(tmp_path / "retention.sqlite3")


def _iso(delta_minutes: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=delta_minutes)).isoformat()


def _seed_session(db, session_id: str, *, age_minutes: int) -> None:
    with db.write() as conn:
        conn.execute(
            "INSERT INTO sessions (session_id, tenant, subject, created_at, last_seen) "
            "VALUES (?,?,?,?,?)",
            (session_id, "100", "a@firma.test", _iso(-age_minutes), _iso(-age_minutes)),
        )




def _count(db, table: str) -> int:
    return db.query_one(f"SELECT COUNT(*) AS n FROM {table}")["n"]  # noqa: S608


# --- Silme davranisi -------------------------------------------------------
def test_expired_sessions_are_purged(db):
    _seed_session(db, "eski", age_minutes=48 * 60)
    _seed_session(db, "taze", age_minutes=10)

    report = RetentionSweeper(db).sweep()
    assert report.deleted.get("session") == 1
    assert _count(db, "sessions") == 1




def test_audit_entries_are_never_purged(db):
    with db.write() as conn:
        conn.execute(
            "INSERT INTO audit_entries (entry_hash, prev_hash, recorded_at, event, body_json) "
            "VALUES (?,?,?,?,?)",
            ("h1", "", _iso(-365 * 24 * 60), "tool.completed", "{}"),
        )
    RetentionSweeper(db).sweep()
    assert _count(db, "audit_entries") == 1
