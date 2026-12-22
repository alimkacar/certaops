"""SAP operasyon tool'larinin davranis ve sozlesme testleri.

Odak: ATP ile stok fotografinin ayrimi, MRP shortage aciklamasi, tedarikci
skorunda tahmin isaretleri, malzeme 360 veri bosluklari ve platform tool'lari.
"""

from __future__ import annotations

import pytest

from robotics_agent.tools import load_all_tools


@pytest.fixture(autouse=True)
def _tools_loaded():
    load_all_tools()


# --- MRP arz/talep aciklamasi ----------------------------------------------
def test_mrp_explains_shortage_source(ctx, run_tool):
    result = run_tool("sap_mrp_shortage_explain", ctx, material_id="HD-GEAR-CSF25-100")
    assert result["has_shortage"] is True
    assert result["shortage_date"]
    assert result["max_shortage_qty"] > 0
    # Talep suruculeri gorunmeli: neden eksik sorusunun cevabi bu.
    assert result["top_demand_drivers"]
    elements = {row["element"] for row in result["timeline"]}
    assert "BE" in elements  # acik satinalma siparisi arz elementi
    assert {"SH", "VC"} & elements  # emniyet stogu / rezervasyon talebi












# --- Malzeme 360 -----------------------------------------------------------
def test_material_360_aggregates_views(ctx, run_tool):
    result = run_tool("sap_material_360", ctx, material_id="ROB-6AX-20-1800")
    assert result["description"]
    assert result["price"] > 0
    assert result["stock"]["unreserved"] is not None
    assert result["classification"]["characteristics"]["payload_kg"] == 20
    assert result["sources"]
    assert result["source_count"] >= 1
    assert "note" in result["stock"]  # ATP olmadigi hatirlatilmali










# --- Tedarikci skoru -------------------------------------------------------


def test_supplier_score_360_is_ranked(ctx, run_tool):
    result = run_tool(
        "sap_supplier_score_360", ctx, vendor_ids=["0010005", "0010004", "0010002"]
    )
    scores = [v["scores"]["overall_score"] for v in result["vendors"]]
    assert scores == sorted(scores, reverse=True)




# --- Platform tool'lari ----------------------------------------------------






def test_reconcile_reports_not_found_for_unused_key(ctx, run_tool):
    result = run_tool("sap_reconcile_execution", ctx, idempotency_key="hic:kullanilmadi:v1")
    assert result["status"] == "not_found"
    assert "hic denenmemis" in result["conclusion"]
