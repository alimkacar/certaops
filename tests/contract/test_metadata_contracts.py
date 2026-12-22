"""Kaydedilmis SAP OData metadata'sina karsi kontrat testleri.

Kaydedilmis `$metadata` anlik goruntulerine karsi calisir; gercek SAP sistemi
gerektirmez. Amac: kodun bekledigi entity set ve alan adlari servis sozlesmesiyle
uyusuyor mu? Uyusmuyorsa bunu CI'da gormek, uretimde sessiz bos veri almaktan
iyidir.

Fixture'lar kirpilmistir (yalniz kullanilan alanlar). Gercek bir sisteme baglanan
kurulumda `sap_discover_capabilities` ayni dogrulamayi canli metadata uzerinde yapar.
"""

from __future__ import annotations

from pathlib import Path

from robotics_agent.adapters.sap import (
    CAPABILITY_MANIFEST,
    parse_metadata,
    preferred_alias,
    verify_contract,
)

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


# --- Manifest dogrulamasi ---------------------------------------------------
def test_purchase_requisition_contract_matches_manifest():
    """Kodun PR icin bekledigi tum kritik alanlar servis sozlesmesinde var mi?"""
    contract = parse_metadata(load("API_PURCHASEREQUISITION_2_metadata.xml"))
    check = verify_contract(CAPABILITY_MANIFEST["purchase_requisition"], contract)
    assert check.contract_ok, check.to_dict()
    assert check.missing_entity_sets == ()
    assert check.missing_properties == {}




def test_broken_contract_is_detected():
    """Eksik alan/entity set sessizce gecmemeli."""
    contract = parse_metadata(load("API_PURCHASEREQUISITION_2_metadata_broken.xml"))
    check = verify_contract(CAPABILITY_MANIFEST["purchase_requisition"], contract)
    assert not check.contract_ok
    assert "PurchaseRequisition" in check.missing_entity_sets
    missing_item_props = check.missing_properties.get("PurchaseRequisitionItem", ())
    assert "PurchaseRequisitionPrice" in missing_item_props


# --- Tercih sirasi ---------------------------------------------------------
def test_released_v4_is_preferred_over_deprecated_v2():
    assert (
        preferred_alias("purchase_requisition_v2", "purchase_requisition")
        == "purchase_requisition"
    )
    assert preferred_alias("purchase_order_v2", "purchase_order") == "purchase_order"
