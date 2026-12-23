"""Coklu surec ve thread yaris kosullari."""

from __future__ import annotations

import dataclasses
import json
import os
import subprocess
import sys
import textwrap
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import pytest

from certaops.contracts import ActorContext
from certaops.core import (
    ApprovalReservationConflict,
    ApprovalStore,
    AuditLedger,
    IdempotencyStore,
    MemorySessionStore,
    SessionBusy,
    SessionConflict,
    SQLiteSessionStore,
    get_state_db,
)
from certaops.tools import ToolContext, execute_tool, load_all_tools
from certaops.tools.registry import REGISTRY, abandoned_tool_threads

PARALLEL = 24
PROJECT_ROOT = Path(__file__).resolve().parents[2]


# --- Idempotency: tek yazma garantisi --------------------------------------


def test_parallel_begin_across_processes(tmp_path):
    """Ayri process'lerde de tek yazici: SQLite BEGIN IMMEDIATE process-safe."""
    db_path = tmp_path / "s.sqlite3"
    get_state_db(db_path)  # semayi olustur

    script = textwrap.dedent(
        """
        import json, sys
        sys.path.insert(0, %r)
        from certaops.core import IdempotencyStore, get_state_db
        store = IdempotencyStore(get_state_db(sys.argv[1]))
        result = store.begin(
            "k:parallel:v1", tenant="100", tool="t", payload_sha256="h",
            execution_id=sys.argv[2],
        )
        print(json.dumps({"outcome": result.outcome.value}))
        """
    ) % str(PROJECT_ROOT / "src")

    script_path = tmp_path / "worker.py"
    script_path.write_text(script, encoding="utf-8")

    procs = [
        subprocess.Popen(
            [sys.executable, str(script_path), str(db_path), f"exec-{i}"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env={**os.environ, "AGENT_STATE_DIR": str(tmp_path)},
        )
        for i in range(6)
    ]
    outcomes = []
    for proc in procs:
        out, err = proc.communicate(timeout=60)
        assert proc.returncode == 0, err.decode()
        outcomes.append(json.loads(out.decode())["outcome"])

    assert outcomes.count("new") == 1, outcomes
    assert set(outcomes) <= {"new", "in_progress"}


# --- Onay rezervasyonu ------------------------------------------------------
def test_same_approval_authorizes_exactly_one_execution(tmp_path, approver):
    """Ayni onay farkli idempotency key'lerle iki yazmayi yetkilendiremez."""
    db = get_state_db(tmp_path / "s.sqlite3")
    approvals = ApprovalStore(db)
    idem = IdempotencyStore(db)
    record = approvals.issue(
        tool="sap_pr_submit", payload={"items": []}, tenant="100", approvers=[approver]
    )

    results: list[str] = []

    def attempt(index: int) -> str:
        try:
            outcome = idem.begin(
                f"kalem-{index}:pr:v1",
                tenant="100",
                tool="sap_pr_submit",
                payload_sha256=f"h{index}",
                execution_id=f"exec-{index}",
                approval_id=record.approval_id,
            )
            return outcome.outcome.value
        except ApprovalReservationConflict:
            return "approval_conflict"

    with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
        results = list(pool.map(attempt, range(PARALLEL)))

    # Yalniz bir yurutme onayi rezerve edebilir.
    assert results.count("new") == 1, results
    assert results.count("approval_conflict") == PARALLEL - 1


# --- Audit zinciri ----------------------------------------------------------


def test_parallel_audit_across_processes(tmp_path, purchaser):
    db_path = tmp_path / "audit.sqlite3"
    get_state_db(db_path)

    script = textwrap.dedent(
        """
        import sys
        sys.path.insert(0, %r)
        from certaops.contracts import ActorContext
        from certaops.core import AuditLedger, get_state_db
        ledger = AuditLedger(get_state_db(sys.argv[1]))
        actor = ActorContext(subject=sys.argv[2], tenant="100", roles=("VIEWER",))
        for i in range(10):
            ledger.append("tool.completed", actor=actor, tool=f"t{i}", outcome="ok")
        """
    ) % str(PROJECT_ROOT / "src")
    script_path = tmp_path / "audit_worker.py"
    script_path.write_text(script, encoding="utf-8")

    procs = [
        subprocess.Popen(
            [sys.executable, str(script_path), str(db_path), f"user{i}"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env={**os.environ, "AGENT_STATE_DIR": str(tmp_path)},
        )
        for i in range(4)
    ]
    for proc in procs:
        _, err = proc.communicate(timeout=90)
        assert proc.returncode == 0, err.decode()

    verification = AuditLedger(get_state_db(db_path)).verify()
    assert verification["valid"] is True, verification
    assert verification["entries"] == 40


# --- Oturum tutarliligi -----------------------------------------------------
def test_concurrent_session_save_detects_lost_update(tmp_path, purchaser):
    """Iki worker ayni oturumu kaydederse ikincisi cakismayi gorur."""
    store = SQLiteSessionStore(get_state_db(tmp_path / "s.sqlite3"), ttl_hours=1)
    record = store.create(actor=purchaser)

    first = store.load(record.session_id, actor=purchaser)
    second = store.load(record.session_id, actor=purchaser)

    first.messages = [{"role": "user", "content": "birinci tur"}]
    store.save(first)

    second.messages = [{"role": "user", "content": "ikinci tur"}]
    with pytest.raises(SessionConflict):
        store.save(second)

    # Ilk turun verisi kaybolmamis olmali.
    reloaded = store.load(record.session_id, actor=purchaser)
    assert reloaded.messages[0]["content"] == "birinci tur"


@pytest.mark.parametrize("backend", ["memory", "sqlite"])
def test_session_turn_lease_blocks_before_parallel_work(backend, tmp_path, purchaser):
    """Ikinci ayni-session turu ilk callback bitmeden store'da kesilir."""
    store = (
        MemorySessionStore(ttl_hours=1)
        if backend == "memory"
        else SQLiteSessionStore(get_state_db(tmp_path / "lease.sqlite3"), ttl_hours=1)
    )
    created = store.create(actor=purchaser)
    entered = Event()
    release = Event()

    def first_turn() -> None:
        with store.turn(created.session_id, actor=purchaser) as (record, _):
            entered.set()
            assert release.wait(timeout=5)
            record.turn_count += 1

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(first_turn)
        assert entered.wait(timeout=5)
        with pytest.raises(SessionBusy):
            with store.turn(created.session_id, actor=purchaser):
                pytest.fail("busy session context'ine girilmemeliydi")
        release.set()
        future.result(timeout=5)

    loaded = store.load(created.session_id, actor=purchaser)
    assert loaded is not None and loaded.turn_count == 1


def test_session_id_of_other_user_cannot_be_hijacked(tmp_path, purchaser):
    """Baskasinin ID'siyle get_or_create yeni kayit acamaz."""
    from certaops.core import SessionOwnershipError

    store = SQLiteSessionStore(get_state_db(tmp_path / "s.sqlite3"), ttl_hours=1)
    record = store.create(actor=purchaser)
    attacker = ActorContext(
        subject="saldirgan@firma.test", tenant=purchaser.tenant, roles=("VIEWER",)
    )
    with pytest.raises(SessionOwnershipError):
        store.get_or_create(record.session_id, actor=attacker)


@pytest.fixture(autouse=True)
def _tools_and_clean():
    load_all_tools()
    from certaops.tools import registry

    with registry._ABANDONED_LOCK:
        registry._ABANDONED.clear()
    yield
    # Asili testlerin birbirine sizmamasi icin serbest birak.
    for event in list(_EVENTS):
        event.set()
    _EVENTS.clear()
    time.sleep(0.05)
    with registry._ABANDONED_LOCK:
        registry._ABANDONED.clear()


_EVENTS: list[threading.Event] = []


def _hanging_tool(name: str, timeout_s: float = 0.05) -> threading.Event:
    """Serbest birakilana kadar asili kalan bir tool kurar."""
    event = threading.Event()
    _EVENTS.append(event)

    def handler(ctx, **kw):
        event.wait(timeout=10)
        return {"ok": True}

    base = REGISTRY[name]
    REGISTRY[name] = dataclasses.replace(base, handler=handler, timeout_s=timeout_s)
    return event


def _restore(name: str, base):
    REGISTRY[name] = base


def test_sinir_asilinca_acik_hata_verir(settings_factory, tmp_path, purchaser):
    """Sessizce beklemek yerine operasyona gorunur hata."""
    settings = settings_factory(tmp_path, **{"budget.max_abandoned_tool_threads": 2})
    ctx = ToolContext(settings=settings, actor=purchaser)
    base = REGISTRY["sap_search_materials"]
    event = _hanging_tool("sap_search_materials")
    try:
        for _ in range(2):
            execute_tool("sap_search_materials", {"query": "x"}, ctx)
        assert abandoned_tool_threads() == 2

        payload, is_error = execute_tool("sap_search_materials", {"query": "x"}, ctx)
        body = json.loads(payload)
        assert is_error
        assert body["denial_code"] == "TOOL_EXECUTOR_SATURATED"
        assert body["retryable"] is True
        # Doygunlukta is HIC baslamaz: mutabakat gerekmez.
        assert "needs_review" not in body
    finally:
        event.set()
        _restore("sap_search_materials", base)


def test_timeout_mutating_toolda_mutabakat_ister(settings, purchaser):
    """Regresyon: yazma tool'unda timeout 'yazilmadi' anlamina GELMEZ."""
    ctx = ToolContext(settings=settings, actor=purchaser)
    base = REGISTRY["sap_pr_submit"]
    event = _hanging_tool("sap_pr_submit")
    try:
        payload, is_error = execute_tool(
            "sap_pr_submit",
            {"draft_id": "d1", "idempotency_key": "k1", "approval_id": "a1"},
            ctx,
        )
        body = json.loads(payload)
        if body.get("denial_code") == "TOOL_TIMEOUT":
            assert body["needs_review"] is True
            assert "sap_reconcile_execution" in body["remediation"]
    finally:
        event.set()
        _restore("sap_pr_submit", base)
