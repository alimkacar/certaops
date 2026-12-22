"""Onay kaydinin talep sahibine ve onaylayanin organizasyon kapsamina baglanmasi."""

from __future__ import annotations

import pytest

from robotics_agent.contracts import ActorContext, RiskTier
from robotics_agent.core.approvals import (
    ApprovalError,
    ApprovalStore,
)
from robotics_agent.core.store import get_state_db

PAYLOAD = {"items": [{"material_id": "X", "quantity": 1, "plant": "1010"}]}


def _actor(subject: str, role: str, plants=("1010",), company=("1000",), porg=("1000",)):
    return ActorContext(
        subject=subject,
        tenant="100",
        roles=(role,),
        plants=frozenset(plants),
        company_codes=frozenset(company),
        purchasing_orgs=frozenset(porg),
    )


@pytest.fixture
def store(tmp_path) -> ApprovalStore:
    return ApprovalStore(get_state_db(tmp_path / "a.sqlite3"))


def _validate(store, actor, *, requested_by, approvers):
    record = store.issue(
        tool="sap_pr_submit",
        payload=PAYLOAD,
        tenant="100",
        approvers=approvers,
        requested_by=requested_by,
    )
    return store.validate(
        record.approval_id,
        tool="sap_pr_submit",
        payload=PAYLOAD,
        actor=actor,
        risk_tier=RiskTier.R3,
        approve_scope="sap.pr.approve",
    )


def test_baskasinin_talebi_icin_verilen_onay_kullanilamaz(store):
    with pytest.raises(ApprovalError) as exc:
        _validate(
            store,
            _actor("baskasi", "PURCHASER"),
            requested_by="ali",
            approvers=[_actor("amir", "APPROVER")],
        )
    assert exc.value.code == "REQUESTER_MISMATCH"
