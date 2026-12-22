"""Salt-okunur procure-to-pay gorunurluk tool'larinin kabul testleri.

Kontrol edilen kabul kriterleri:
  - Tek bir business object ID ile iliskili belgeler bulunabilir.
  - Belge baglari uydurulmaz; her bag SAP referansi/evidence tasir.
  - Yetkisiz sirket kodu, tesis veya satinalma organizasyonu sonucu donmez.
  - Varsayilan sonuc summary ve en fazla 1.200 token'dir.
  - Document flow sorgusu N+1 uretmez.
"""

from __future__ import annotations

import pytest

from robotics_agent.sap import build_backend
from robotics_agent.tools import ToolContext, load_all_tools


@pytest.fixture(autouse=True)
def _clean_cache():
    from robotics_agent.cache import reset_tool_cache

    reset_tool_cache()
    yield
    reset_tool_cache()


@pytest.fixture
def p2p_ctx(settings, purchaser) -> ToolContext:
    load_all_tools()
    return ToolContext(settings=settings, sap=build_backend(settings), actor=purchaser)




# --- Belge akisi -----------------------------------------------------------
def test_document_flow_resolves_chain_from_any_document(p2p_ctx, run_tool):
    """Ayni zincir hem PR hem PO hem fatura numarasindan bulunabilir."""
    from_pr = run_tool("sap_document_flow", p2p_ctx, document_id="0010004690")
    from_po = run_tool("sap_document_flow", p2p_ctx, document_id="4500019014")
    from_invoice = run_tool("sap_document_flow", p2p_ctx, document_id="5105600231")

    for result in (from_pr, from_po, from_invoice):
        stages = {s["type"] for s in result["stages"]}
        assert {"purchase_requisition", "purchase_order", "goods_receipt", "supplier_invoice"} <= stages












# --- PO 360 ----------------------------------------------------------------
def test_purchase_order_360_computes_open_and_gr_ir_gap(p2p_ctx, run_tool):
    """Acik miktar ve GR/IR farki kodda hesaplanir, modele birakilmaz."""
    result = run_tool("sap_purchase_order_360", p2p_ctx, po_id="4500019014")
    # 20 siparis - 12 teslim = 8 acik; 12 teslim - 8 fatura = 4 GR/IR farki.
    assert result["open_item_count"] == 1
    assert result["gr_ir_gap_qty"] == 4.0
    assert result["gr_ir_gap_value"] == pytest.approx(9920.0)
    assert result["open_value"] == pytest.approx(19840.0)
    assert result["delivered_pct"] == pytest.approx(60.0)












# --- Onay is akisi ---------------------------------------------------------




def test_invoice_totals_are_never_summed_across_currencies(
    p2p_ctx, run_tool, monkeypatch
):
    """Kur yoksa EUR + USD diye tek bir parasal toplam uretilemez."""
    from robotics_agent.sap.models import SupplierInvoice

    invoices = [
        SupplierInvoice(
            invoice_id="5100000001",
            company_code="1000",
            gross_amount=100.0,
            currency="EUR",
            status="blocked",
        ),
        SupplierInvoice(
            invoice_id="5100000002",
            company_code="1000",
            gross_amount=250.0,
            currency="USD",
            status="blocked",
        ),
    ]
    monkeypatch.setattr(
        p2p_ctx.sap, "get_supplier_invoices", lambda **_: invoices
    )

    result = run_tool("sap_supplier_invoice_status", p2p_ctx, only_blocked=True)

    assert result["total_gross_by_currency"] == {"EUR": 100.0, "USD": 250.0}
    assert result["blocked_gross_by_currency"] == {"EUR": 100.0, "USD": 250.0}
    assert result["currencies"] == ["EUR", "USD"]
    assert "total_gross" not in result
    assert "blocked_gross" not in result
    assert "currency" not in result
    assert "100.00 EUR; 250.00 USD" in result["interpretation"]










# --- Blokaj aciklamasi -----------------------------------------------------
def test_invoice_block_explain_computes_variance_and_limits(p2p_ctx, run_tool):
    """Sapma ve tolerans karsilastirmasi deterministik kodda yapilir."""
    result = run_tool("sap_invoice_block_explain", p2p_ctx, invoice_id="5105600231")
    price = next(f for f in result["findings"] if f["reason"] == "price")
    assert price["variance_abs"] == pytest.approx(155.0)
    assert price["variance_pct"] == pytest.approx(6.25)
    assert price["tolerance_key"] == "PP"
    # Hem mutlak hem yuzde sinir asilmis.
    assert len(price["exceeded_limits"]) == 2
