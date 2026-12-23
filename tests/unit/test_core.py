"""Idempotency, audit, evidence, router ve kiraci profili."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from certaops.config import get_settings
from certaops.contracts import (
    ActorContext,
    Evidence,
    EvidenceAccessDenied,
    EvidenceStore,
    enforce_result_budget,
)
from certaops.core import (
    AuditLedger,
    BeginOutcome,
    IdempotencyConflict,
    IdempotencyStore,
    get_state_db,
    route,
)
from certaops.core.tenant_profile import SapTenantProfile
from certaops.sap import build_backend
from certaops.tools import ToolContext, execute_tool, load_all_tools


# --- Idempotency -----------------------------------------------------------
@pytest.fixture
def idem(tmp_path) -> IdempotencyStore:
    return IdempotencyStore(get_state_db(tmp_path / "state.sqlite3"))


def test_expired_lease_is_taken_over_as_recovered(tmp_path):
    """Lease suresi gectiyse sahiplik devralinir ama once mutabakat gerekir."""
    store = IdempotencyStore(get_state_db(tmp_path / "s.sqlite3"), lease_seconds=30)
    store.begin("k1", tenant="100", tool="t", payload_sha256="h", execution_id="e1")
    past = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
    with store._db.write() as conn:  # noqa: SLF001 - testte durum kurgusu
        conn.execute("UPDATE idempotency SET lease_expires_at = ? WHERE key = 'k1'", (past,))
    result = store.begin("k1", tenant="100", tool="t", payload_sha256="h", execution_id="e2")
    assert result.outcome is BeginOutcome.RECOVERED
    assert result.may_execute is False or result.record.needs_reconciliation


def test_same_key_with_different_payload_conflicts(idem):
    """Ayni anahtarla farkli is icerigi yazmak sessizce kabul edilmemeli."""
    idem.begin("k1", tenant="100", tool="t", payload_sha256="h1", execution_id="e1")
    with pytest.raises(IdempotencyConflict):
        idem.begin("k1", tenant="100", tool="t", payload_sha256="h2", execution_id="e2")


# --- Audit defteri ---------------------------------------------------------
@pytest.fixture
def ledger(tmp_path) -> AuditLedger:
    return AuditLedger(get_state_db(tmp_path / "audit.sqlite3"))


def test_tampered_audit_entry_is_detected(tmp_path, purchaser):
    db = get_state_db(tmp_path / "audit.sqlite3")
    ledger = AuditLedger(db)
    ledger.append("tool.completed", actor=purchaser, tool="t1", outcome="ok")
    ledger.append("tool.completed", actor=purchaser, tool="t2", outcome="ok")

    # Kaydi dogrudan veritabaninda degistir.
    with db.write() as conn:
        conn.execute("UPDATE audit_entries SET outcome = 'denied' WHERE seq = 1")
        row = conn.execute("SELECT body_json FROM audit_entries WHERE seq = 1").fetchone()
        body = json.loads(row["body_json"])
        body["outcome"] = "denied"
        conn.execute(
            "UPDATE audit_entries SET body_json = ? WHERE seq = 1",
            (json.dumps(body, ensure_ascii=False),),
        )

    result = AuditLedger(db).verify()
    assert result["valid"] is False
    assert result["broken_at"] == 1


# --- Evidence store --------------------------------------------------------


def test_evidence_is_tenant_bound(purchaser):
    store = EvidenceStore()
    handle = store.put({"x": 1}, actor=purchaser, tool="t", evidence=Evidence("S4", "t"))
    other = ActorContext(subject="baska", tenant="999", roles=("VIEWER",))
    with pytest.raises(EvidenceAccessDenied):
        store.get(handle, actor=other)


# --- Token butcesi ---------------------------------------------------------


def test_protected_keys_survive_trimming():
    payload = {
        "requisition_id": "10000431",
        "total_value": 43600.0,
        "currency": "EUR",
        "warnings": ["onay gerekli"],
        "rows": [{"x": "y" * 100} for _ in range(300)],
    }
    outcome = enforce_result_budget(payload, max_tokens=200)
    assert outcome.trimmed
    for key in ("requisition_id", "total_value", "currency", "warnings"):
        assert key in outcome.payload, key
    assert outcome.payload["total_value"] == 43600.0


# --- Router: Turkce cekim ekleri dogru pack'i kapatmamali -------------------
# Regresyon: tetikleyiciler duz alt-dize ile aranıyordu. "siparis durumu"
# tetikleyicisi "siparisinin durumu" icinde GECMEDIGI icin `p2p_visibility`
# acilmiyor, `sap_purchase_order_360` modele hic gosterilmiyor ve model
# elindeki tek arac olan `sap_track_purchase_orders` ile ALAKASIZ bir acik
# siparis listesi donduruyordu.
def test_router_turkce_cekim_ekiyle_dogru_packi_acar():
    from certaops.contracts import ActorContext

    actor = ActorContext.local_operator(subject="t", tenant="100", roles=("AUDITOR",))
    for soru in (
        "4500000012 numarali satinalma siparisinin durumu ne?",
        "4500000012 siparisinin belge akisini goster",
        "bu siparisin durumu nedir",
    ):
        decision = route(soru, actor)
        assert "p2p_visibility" in decision.packs, soru


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("SAP_BACKEND", "mock")
    monkeypatch.setenv("MODEL_PROVIDER", "fake")
    monkeypatch.setenv("AGENT_STATE_DIR", str(tmp_path / "state"))
    load_all_tools()
    settings = get_settings(reload=True)
    settings.ensure_dirs()
    actor = ActorContext.local_operator(
        subject="ops@firma.test",
        tenant=settings.sap.tenant,
        roles=("PURCHASER", "APPROVER"),
        company_code=settings.sap.company_code,
        plant=settings.sap.plant,
        purchasing_org=settings.sap.purch_org,
    )
    yield settings, actor
    get_settings(reload=True)


# --- Uctan uca: kod degismeden davranis degisiyor -------------------------


def test_eksik_zorunlu_alan_yazmadan_once_engellenir(env):
    """SAP reddetmeden ONCE durdurmak, reddi guzel gostermekten iyidir."""
    settings, actor = env
    ctx = ToolContext(settings=settings, sap=build_backend(settings), actor=actor)
    ctx.profiles.save(
        SapTenantProfile(tenant=actor.tenant, required_fields=("AccountAssignmentCategory",))
    )

    raw, is_error = execute_tool(
        "sap_pr_prepare",
        {"items": [{"material_id": "SFT-SCN-270", "quantity": 1}]},
        ctx,
    )
    body = json.loads(raw)

    assert not is_error, "prepare bir teshis aracidir, patlamaz"
    assert body["submittable"] is False
    assert any("AccountAssignmentCategory" in m for m in body["blocking"])
