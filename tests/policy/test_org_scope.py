"""Organizasyon kapsami (ABAC) guvenlik testleri.

Kontrol edilen iki kritik davranis:
  1. Ic ice alanlar (`items[*].plant`) artik taraniyor.
  2. Tesis/sirket kodu argumanda verilmediginde handler'in kullanacagi sistem
     varsayilani da actor kapsamina karsi denetleniyor.

Ozet kural: alani bos birakmak kapsam kontrolunu atlatmanin yolu degildir.
"""

from __future__ import annotations

import pytest

from robotics_agent.contracts import (
    ORG_WILDCARD,
    SCOPE_SAP_PREPARE,
    SCOPE_SAP_READ,
    ActorContext,
    ExecutionContext,
    RiskTier,
)
from robotics_agent.core import OrgDefaults, PolicyDecisionPoint
from robotics_agent.core.approvals import ApprovalError, require_approver_org_scope
from robotics_agent.tools import load_all_tools


class _Spec:
    def __init__(
        self,
        *,
        name="sap_stock_overview",
        risk_tier=RiskTier.R0,
        required_scopes=(SCOPE_SAP_READ,),
        applies_org_defaults=True,
    ) -> None:
        self.name = name
        self.risk_tier = risk_tier
        self.required_scopes = required_scopes
        self.approval_policy = "none"
        self.approve_scope = "sap.pr.approve"
        self.idempotent = False
        self.applies_org_defaults = applies_org_defaults


@pytest.fixture
def pdp() -> PolicyDecisionPoint:
    return PolicyDecisionPoint(
        forced_dry_run=True,
        org_defaults=OrgDefaults(plant="1100", company_code="1000", purchasing_org="1000"),
    )


def _execution(actor: ActorContext) -> ExecutionContext:
    return ExecutionContext(actor=actor, system_alias="S4-TEST", dry_run=True)


@pytest.fixture
def restricted() -> ActorContext:
    """Yalniz 2200 tesisine yetkili actor.

    Sirket kodu / satinalma organizasyonu bilerek serbest birakildi; boylece
    testler tek bir degiskeni (tesis) izole eder. Sirket kodu kisiti ayri bir
    testte dogrulanir.
    """
    return ActorContext(
        subject="kisitli@firma.test",
        tenant="100",
        roles=("PURCHASER",),
        plants=frozenset({"2200"}),
        company_codes=frozenset({ORG_WILDCARD}),
        purchasing_orgs=frozenset({ORG_WILDCARD}),
        auth_method="test",
    )


# --- Ic ice alanlar ---------------------------------------------------------






def test_mixed_plants_deny_if_any_is_unauthorized(pdp, restricted):
    decision = pdp.evaluate(
        _Spec(name="sap_pr_prepare", required_scopes=(SCOPE_SAP_PREPARE,), risk_tier=RiskTier.R2),
        {
            "items": [
                {"material_id": "A", "quantity": 1, "plant": "2200"},
                {"material_id": "B", "quantity": 1, "plant": "1100"},
            ]
        },
        _execution(restricted),
    )
    assert decision.denial_code == "ORG_SCOPE"








def test_actor_without_org_scope_is_denied_for_sap_tools(pdp):
    """Bos kapsam 'her sey serbest' degil, 'hicbir sey' demektir."""
    actor = ActorContext(subject="bos@firma.test", tenant="100", roles=("PURCHASER",))
    assert not actor.has_any_org_scope
    decision = pdp.evaluate(_Spec(), {"material_ids": ["X"]}, _execution(actor))
    assert decision.denial_code == "ORG_SCOPE"


# --- Uctan uca: gercek tool cagrisi -----------------------------------------




@pytest.mark.parametrize(
    "bare",
    [
        {"material_id": "SFT-SCN-270", "quantity": 1},
        {"material_id": "SFT-SCN-270", "quantity": 1, "plant": ""},
        # Handler yalniz `plant` anahtarini okur; `PLANT` varsayilana duser.
        {"material_id": "SFT-SCN-270", "quantity": 1, "PLANT": "2200"},
    ],
)
def test_sibling_item_plant_does_not_hide_default_plant(pdp, settings, restricted, bare):
    """Bir kalemin tesis vermesi, digerinin varsayilan tesisini gizleyemez.

    Sonuc kapisi (`result_org_violations`) yazmada gec kalir: karar handler'dan
    ONCE verilmelidir. Onaylayan icin de ayni kural gecerlidir.
    """
    payload = {"items": [{"material_id": "SFT-SCN-270", "quantity": 1, "plant": "2200"}, bare]}
    decision = pdp.evaluate(_Spec(), payload, _execution(restricted))
    assert decision.denial_code == "ORG_SCOPE"
    with pytest.raises(ApprovalError) as exc:
        require_approver_org_scope(restricted, payload, settings=settings)
    assert exc.value.code == "ORG_SCOPE"


def test_registered_sap_tools_declare_org_scope():
    """SAP verisine dokunan her tool org-scoped olmali (fail-closed varsayilan)."""
    from robotics_agent.tools import REGISTRY

    load_all_tools()
    for spec in REGISTRY.values():
        touches_sap = SCOPE_SAP_READ in spec.required_scopes or spec.risk_tier.is_mutating
        if touches_sap:
            assert spec.applies_org_defaults, spec.name
