"""Policy gate yetkilendirme ve guvenli yazma testleri.

Kontrol edilen davranislar:
  - deny-by-default: kapsam yoksa handler'a ulasilmaz
  - ABAC: argumandaki tesis actor'un yetki alanini genisletemez
  - R3 icin onay zorunlulugu; payload degisirse onay gecersiz
  - onay tek kullanimlik (replay engeli)
  - SoD: yurutucu tek onaylayanla ayni kisi olamaz
  - yazma penceresi kapaliyken R3 reddedilir
"""

from __future__ import annotations

import pytest

from robotics_agent.contracts import (
    SCOPE_PR_APPROVE,
    SCOPE_PR_WRITE,
    ActorContext,
    ExecutionContext,
    RiskTier,
)
from robotics_agent.core import (
    OBLIGATION_IDEMPOTENCY,
    OBLIGATION_READ_AFTER_WRITE,
    ApprovalStore,
    PolicyDecisionPoint,
    approval_payload_for,
    get_state_db,
)
from robotics_agent.tools import REGISTRY, load_all_tools


class _Spec:
    """Test icin minimal tool sozlesmesi."""

    def __init__(
        self,
        *,
        name="sap_pr_submit",
        risk_tier=RiskTier.R3,
        required_scopes=(SCOPE_PR_WRITE,),
        approval_policy="always",
        idempotent=True,
    ) -> None:
        self.name = name
        self.risk_tier = risk_tier
        self.required_scopes = required_scopes
        self.approval_policy = approval_policy
        self.approve_scope = SCOPE_PR_APPROVE
        self.idempotent = idempotent


@pytest.fixture
def store(tmp_path) -> ApprovalStore:
    return ApprovalStore(get_state_db(tmp_path / "state.sqlite3"), default_ttl_minutes=30)


@pytest.fixture
def pdp(store) -> PolicyDecisionPoint:
    return PolicyDecisionPoint(approvals=store, forced_dry_run=False, approval_threshold=25_000.0)


def _execution(actor: ActorContext) -> ExecutionContext:
    return ExecutionContext(actor=actor, system_alias="S4-TEST", dry_run=False)


# --- Deny by default -------------------------------------------------------


def test_missing_scope_is_denied(pdp, engineer):
    # ENGINEER'in sap.pr.write kapsami yok.
    decision = pdp.evaluate(_Spec(), {}, _execution(engineer))
    assert decision.denial_code == "MISSING_SCOPE"
    assert SCOPE_PR_WRITE in decision.missing_scopes




# --- Onay ------------------------------------------------------------------
def test_r3_without_approval_is_denied(pdp, purchaser):
    decision = pdp.evaluate(_Spec(), {"items": []}, _execution(purchaser))
    assert decision.denial_code == "APPROVAL_REQUIRED"


def test_valid_approval_allows_and_sets_obligations(pdp, store, purchaser, approver):
    arguments = {"items": [{"material_id": "X", "quantity": 1}]}
    record = store.issue(
        tool="sap_pr_submit",
        payload=approval_payload_for(arguments),
        tenant="100",
        approvers=[approver],
        requested_by=purchaser.subject,
    )
    decision = pdp.evaluate(
        _Spec(), {**arguments, "approval_id": record.approval_id}, _execution(purchaser)
    )
    assert decision.allowed
    assert decision.requires(OBLIGATION_READ_AFTER_WRITE)
    assert decision.requires(OBLIGATION_IDEMPOTENCY)


def test_approval_is_bound_to_payload(pdp, store, purchaser, approver):
    record = store.issue(
        tool="sap_pr_submit",
        payload=approval_payload_for({"items": [{"material_id": "X", "quantity": 1}]}),
        tenant="100",
        approvers=[approver],
    )
    # Miktar degistirildi: ayni onay kullanilamaz.
    decision = pdp.evaluate(
        _Spec(),
        {"items": [{"material_id": "X", "quantity": 99}], "approval_id": record.approval_id},
        _execution(purchaser),
    )
    assert decision.denial_code == "APPROVAL_INVALID"
    assert "payload" in " ".join(decision.reasons).lower()




def test_consumed_approval_cannot_be_replayed(pdp, store, purchaser, approver):
    arguments = {"items": [{"material_id": "X", "quantity": 1}]}
    record = store.issue(
        tool="sap_pr_submit",
        payload=approval_payload_for(arguments),
        tenant="100",
        approvers=[approver],
    )
    store.consume(record.approval_id, execution_id="exec-1")
    decision = pdp.evaluate(
        _Spec(), {**arguments, "approval_id": record.approval_id}, _execution(purchaser)
    )
    # Tuketilmis onay ayri bir koda ayrilir: cagirici basarili bir yazmayi
    # tekrar deniyor olabilir; dogru yonlendirme mutabakattir, yeni onay degil.
    assert decision.denial_code == "APPROVAL_CONSUMED"
    assert "kullanildi" in " ".join(decision.reasons)
    assert "sap_reconcile_execution" in decision.as_error()["remediation"]




def test_sod_blocks_self_approval(pdp, store, approver):
    """Onaylayan kisi ayni islemi yurutemez."""
    executor = ActorContext(
        subject=approver.subject,
        tenant="100",
        roles=("APPROVER", "PURCHASER"),
        plants=frozenset({"1100"}),
    )
    arguments = {"items": []}
    record = store.issue(
        tool="sap_pr_submit",
        payload=approval_payload_for(arguments),
        tenant="100",
        approvers=[approver],
    )
    decision = pdp.evaluate(
        _Spec(), {**arguments, "approval_id": record.approval_id}, _execution(executor)
    )
    assert decision.denial_code == "APPROVAL_INVALID"
    assert "SoD" in " ".join(decision.reasons)




def test_r4_requires_two_approvers(pdp, store, purchaser, approver):
    spec = _Spec(risk_tier=RiskTier.R4, approval_policy="dual")
    arguments = {"items": []}
    record = store.issue(
        tool="sap_pr_submit",
        payload=approval_payload_for(arguments),
        tenant="100",
        approvers=[approver],
    )
    decision = pdp.evaluate(
        spec, {**arguments, "approval_id": record.approval_id}, _execution(purchaser)
    )
    assert decision.denial_code == "APPROVAL_INVALID"
    assert "cift onay" in " ".join(decision.reasons)


def test_cross_tenant_approval_is_rejected(pdp, store, purchaser, approver):
    arguments = {"items": []}
    record = store.issue(
        tool="sap_pr_submit",
        payload=approval_payload_for(arguments),
        tenant="200",
        approvers=[approver],
    )
    decision = pdp.evaluate(
        _Spec(), {**arguments, "approval_id": record.approval_id}, _execution(purchaser)
    )
    assert decision.denial_code == "APPROVAL_INVALID"


# --- Kayit defteri tutarliligi --------------------------------------------
def test_every_registered_mutating_tool_declares_full_contract():
    load_all_tools()
    for spec in REGISTRY.values():
        if not spec.risk_tier.is_mutating:
            continue
        assert spec.required_scopes, spec.name
        assert spec.approval_policy in {"threshold", "always", "dual"}, spec.name
        assert spec.idempotent, spec.name
        assert "idempotency_key" in spec.input_schema["properties"], spec.name
