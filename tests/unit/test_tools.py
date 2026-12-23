"""SAP okuma ve hazirlama tool'lari."""

from __future__ import annotations

import json
import zipfile

import pytest

from certaops.sap import build_backend
from certaops.sap.models import GoodsReceipt, Vendor
from certaops.tools import ToolContext, execute_tool, load_all_tools
from certaops.tools.registry import REGISTRY


@pytest.fixture(autouse=True)
def _tools_loaded():
    load_all_tools()


def run(name: str, ctx, **kwargs) -> dict:
    payload, is_error = execute_tool(name, kwargs, ctx)
    assert not is_error, f"{name} hata dondurdu: {payload}"
    return json.loads(payload)


def test_every_tool_schema_and_risk_contract_is_valid():
    for spec in REGISTRY.values():
        schema = spec.input_schema
        assert schema["type"] == "object", spec.name
        assert "properties" in schema, spec.name
        for required in schema.get("required", []):
            assert required in schema["properties"], f"{spec.name}: {required}"
        assert len(spec.description) > 60
        assert spec.result_token_budget > 0
        if spec.risk_tier.is_mutating:
            assert spec.required_scopes
            assert spec.approval_policy != "none"
            assert spec.idempotent


def test_vendor_comparison_is_tco_ranked(ctx):
    result = run("sap_compare_vendors", ctx, material_id="ROB-6AX-20-1800", quantity=5)
    tcos = [row["total_cost_of_ownership"] for row in result["candidates"]]
    assert tcos == sorted(tcos)
    assert any(row["quality_cost"] > 0 for row in result["candidates"])


def test_pr_prepare_validates_without_writing(ctx):
    result = run(
        "sap_pr_prepare",
        ctx,
        items=[{"material_id": "SFT-SCN-270", "quantity": 1, "delivery_date": "2026-08-05"}],
        header_text="Test talebi",
    )
    assert result["written_to_sap"] is False
    assert result["payload_sha256"]
    assert result["diff"]
    assert result["findings"]


def test_sap_report_metni_excel_formulu_veya_url_yapmaz(ctx):
    result = run(
        "sap_generate_report",
        ctx,
        title="Guvenli Excel",
        format="xlsx",
        tables=[
            {
                "name": "Veri",
                "columns": ["Deger"],
                "rows": [["=1+1"], ["https://example.invalid/click"]],
            }
        ],
        filename="sap_safe_strings",
    )

    with zipfile.ZipFile(result["created_files"][0]) as archive:
        worksheets = "".join(
            archive.read(name).decode("utf-8")
            for name in archive.namelist()
            if name.startswith("xl/worksheets/sheet") and name.endswith(".xml")
        )
        assert "<f>" not in worksheets
        assert "<hyperlink" not in worksheets


@pytest.fixture(autouse=True)
def _tools_loaded_new():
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
    result = run_tool("sap_supplier_score_360", ctx, vendor_ids=["0010005", "0010004", "0010002"])
    scores = [v["scores"]["overall_score"] for v in result["vendors"]]
    assert scores == sorted(scores, reverse=True)


# --- Platform tool'lari ----------------------------------------------------


def test_reconcile_reports_not_found_for_unused_key(ctx, run_tool):
    result = run_tool("sap_reconcile_execution", ctx, idempotency_key="hic:kullanilmadi:v1")
    assert result["status"] == "not_found"
    assert "hic denenmemis" in result["conclusion"]


@pytest.fixture(autouse=True)
def _clean_cache():
    from certaops.cache import reset_tool_cache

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
        assert {
            "purchase_requisition",
            "purchase_order",
            "goods_receipt",
            "supplier_invoice",
        } <= stages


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


def test_invoice_totals_are_never_summed_across_currencies(p2p_ctx, run_tool, monkeypatch):
    """Kur yoksa EUR + USD diye tek bir parasal toplam uretilemez."""
    from certaops.sap.models import SupplierInvoice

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
    monkeypatch.setattr(p2p_ctx.sap, "get_supplier_invoices", lambda **_: invoices)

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


# --- 1. İptal edilen mal kabulü iki kez düşülmemeli ------------------------
def _gr(movement: str, qty: float, *, cancelled: bool = False, reverses: str = "") -> GoodsReceipt:
    return GoodsReceipt(
        material_document="49" + movement,
        movement_type=movement,
        quantity=qty,
        po_id="4500001",
        po_item="00010",
        reversed=bool(reverses) or movement in {"102", "122", "162"},
        cancelled=cancelled,
        reverses_document=reverses,
    )


def test_iptal_edilen_mal_kabulu_iki_kez_dusulmez():
    """SAP iptalde iki satır bırakır: işaretlenmiş asıl + ters kayıt.

    Önceki sürüm ikisini de `reversed` sayıp eksi yazıyordu; kısmen teslim
    edilmiş bir sipariş "hiç teslim edilmedi" görünüyordu.
    """
    rows = [
        _gr("101", 10),  # canlı mal kabulü
        _gr("101", 5, cancelled=True),  # iptal EDİLMİŞ asıl
        _gr("102", 5, reverses="49101"),  # onu iptal eden ters kayıt
    ]
    assert sum(r.signed_quantity for r in rows) == 10.0


# --- 2. Ölçülmemiş tedarikçi performansı uydurulmamalı --------------------
def test_olculmemis_tedarikci_skoru_uretilmez():
    """Eksik kriteri sıfır sayıp skor üretmek, ölçülmemişi kötü gösterirdi."""
    v = Vendor(vendor_id="V1", name="Ölçülmemiş")
    assert v.score() is None
    assert "on_time_delivery_pct" in v.unmeasured_fields
    assert "quality_ppm" in v.unmeasured_fields
