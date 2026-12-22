"""Onay kaydinin talep sahibine ve onaylayanin organizasyon kapsamina baglanmasi."""

from __future__ import annotations

import pytest

from robotics_agent.contracts import ActorContext, RiskTier
from robotics_agent.core.approvals import (
    ApprovalError,
    ApprovalStore,
    require_approver_org_scope,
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


def test_talep_sahibi_onaylayanlar_arasinda_olamaz(store):
    with pytest.raises(ApprovalError) as exc:
        _validate(
            store,
            _actor("ali", "PURCHASER"),
            requested_by="ali",
            approvers=[_actor("ali", "APPROVER"), _actor("amir", "APPROVER")],
        )
    assert exc.value.code == "SOD_VIOLATION"


@pytest.mark.parametrize("requested_by", ["ali", ""])
def test_talep_sahibi_eslesirse_veya_bossa_gecer(store, requested_by):
    _validate(
        store,
        _actor("ali", "PURCHASER"),
        requested_by=requested_by,
        approvers=[_actor("amir", "APPROVER")],
    )


def test_kapsam_disi_tesisi_onaylayamaz(settings):
    with pytest.raises(ApprovalError) as exc:
        require_approver_org_scope(
            _actor("amir", "APPROVER", plants=("9999",)), PAYLOAD, settings=settings
        )
    assert exc.value.code == "ORG_SCOPE"
    assert "1010" in str(exc.value)


@pytest.mark.parametrize(
    ("eksik", "beklenen"),
    [({"plants": ("9999",)}, "1100"), ({"company": ()}, "1000"), ({"porg": ()}, "1000")],
)
def test_payloadda_yoksa_sistem_varsayilani_denetlenir(settings, eksik, beklenen):
    kwargs = {"plants": ("1100",), **eksik}
    with pytest.raises(ApprovalError) as exc:
        require_approver_org_scope(
            _actor("amir", "APPROVER", **kwargs), {"items": []}, settings=settings
        )
    assert beklenen in str(exc.value)


def test_kapsam_icindeki_onaylayan_gecer(settings):
    require_approver_org_scope(_actor("amir", "APPROVER"), PAYLOAD, settings=settings)
    require_approver_org_scope(
        _actor("amir", "APPROVER", plants=("*",), company=("*",), porg=("*",)),
        {},
        settings=settings,
    )
