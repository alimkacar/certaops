"""Model tarafindan bildirilen fiyat onay esigini asagi cekemez.

## Bulunan acik

`approval_policy="threshold"` onay ihtiyacini hazirlanan taslagin tutarindan
turetir. Uc backend de (mock, odata, ecc) modelin bildirdigi `net_price`
degerini SAP bilgi kaydinin/degerlemenin YERINE kosulsuz kullaniyordu.

Sonuc: 50 adetlik 59.000 EUR'luk bir talep, `net_price: 1.0` bildirilerek
50 EUR'a iner, 25.000 EUR'luk onay esigini gecer ve **hicbir onay olmadan**
SAP'a yazilirdi. `core/policy.py` bu senaryoya karsi `require_approval_for_value`
ikinci kapisini tasiyor, ama kapiya verilen "dogrulanmis tutar" modelin kendi
fiyatindan hesaplandigi icin kapi bos calisiyordu.

## Kural

`effective_unit_price` risk skorlamasindaki `max(bildirilen, runtime)` ilkesini
fiyata uygular: bildirilen fiyat yalniz YUKARI calisir. Alicinin bildigi ve
SAP'tekinden yuksek pazarlik fiyati aynen gecerlidir; esigi asagi cekme yolu
kapalidir.
"""

from __future__ import annotations

import json

import pytest

from robotics_agent.tools import execute_tool, load_all_tools

MATERIAL = "HD-GEAR-CSF25-100"


def pr_items(quantity: float, net_price: float | None = None) -> list[dict]:
    item: dict = {"material_id": MATERIAL, "quantity": quantity, "plant": "1100"}
    if net_price is not None:
        item["net_price"] = net_price
    return [item]


# --- Uctan uca --------------------------------------------------------------


@pytest.fixture(autouse=True)
def _tools(settings):
    # Bu modul gelecek write paketinin fiyat/onay degismezini sinar.
    object.__setattr__(settings.sap, "read_only", False)
    load_all_tools()


def test_underdeclared_price_still_requires_approval(settings, purchaser):
    """Esigi asan talep, dusuk fiyat bildirilerek onaysiz gecemez."""
    from robotics_agent.sap import build_backend
    from robotics_agent.tools import ToolContext

    object.__setattr__(settings.sap, "dry_run", False)
    ctx = ToolContext(settings=settings, sap=build_backend(settings), actor=purchaser)

    payload, is_error = execute_tool(
        "sap_pr_submit",
        {
            "items": pr_items(50, net_price=1.0),
            "header_text": "Dusuk beyan denemesi",
            "idempotency_key": "guard-underdeclared",
        },
        ctx,
    )
    body = json.loads(payload)

    assert is_error, f"dusuk fiyat beyani esigi atlatti: {payload[:300]}"
    assert body["denial_code"] in {
        "APPROVAL_REQUIRED",
        "APPROVAL_SCOPE_EXCEEDED",
        "APPROVAL_INVALID",
        # SAP fiyatlandirmasi tutari R4'e cikardiginda yukseltme kapisi onay
        # kapisindan once devreye girer; korunan ozellik ayni: yazma olmaz.
        "RISK_ESCALATED",
    }
    assert not body.get("business_object_id"), "SAP'a belge yazilmis olmamali"
