"""S/4HANA read-only urun profilinin uctan uca guvenlik degismezleri."""

from __future__ import annotations

import pytest

from robotics_agent.adapters.sap import SAPError
from robotics_agent.contracts import ActorContext
from robotics_agent.core.router import PACKS, domains_for_packs
from robotics_agent.sap import build_backend
from robotics_agent.sap.models import PurchaseRequisitionItem
from robotics_agent.tools import load_all_tools, visible_tool_names
from robotics_agent.tools.registry import REGISTRY


@pytest.fixture(autouse=True)
def _tools_loaded():
    load_all_tools()


def _all_domains() -> frozenset[str]:
    return domains_for_packs(tuple(PACKS))




def test_read_only_catalog_never_exposes_mutating_tools(settings):
    actor = ActorContext.local_operator(
        subject="lead@firma.test",
        tenant=settings.sap.tenant,
        roles=("BUYER_LEAD", "AUDITOR"),
        company_code=settings.sap.company_code,
        plant=settings.sap.plant,
        purchasing_org=settings.sap.purch_org,
    )
    names = visible_tool_names(_all_domains(), actor, settings=settings)

    assert "sap_pr_submit" not in names
    assert "sap_pr_prepare" in names
    assert all(not REGISTRY[name].risk_tier.is_mutating for name in names)






def test_backend_direct_write_is_blocked_in_simulator_too(settings):
    sap = build_backend(settings)
    draft = sap.prepare_purchase_requisition(
        [PurchaseRequisitionItem(material_id="SFT-SCN-270", quantity=1)]
    )
    with pytest.raises(SAPError) as exc:
        sap.submit_purchase_requisition(draft, external_reference="readonly:direct:v1")
    assert exc.value.code == "READ_ONLY_MODE"
