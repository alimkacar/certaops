"""Bulgu defteri: sorgunun SAP'a doğru gitmesiyle ilgili regresyonlar.

Ortak sınıf: **filtre SAP'a gönderilmiyor, sonuç Python'da eleniyor.** Bu,
performans sorunu gibi görünüp aslında bir doğruluk sorunudur — sayfa
penceresinin dışında kalan kayıtlar sessizce yok sayılır ve çağıran taraf
bu listeden sayı/ortalama hesaplar.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from robotics_agent.adapters.sap.errors import SAPError, SAPFault


# --- 1. Tedarikçi filtresi SAP'a gönderilmeli ------------------------------
class _FakeV4:
    """`read_collection` çağrılarını kaydeden minimal V4 istemcisi."""

    def __init__(self, rows=None, *, reject_filter: str = "") -> None:
        self.rows = rows or []
        self.reject_filter = reject_filter
        self.calls: list[dict] = []

    def read_collection(self, service, entity_set, **kwargs):
        self.calls.append({"entity_set": entity_set, **kwargs})
        expr = kwargs.get("filter_expr", "")
        if self.reject_filter and self.reject_filter in expr:
            raise SAPError(
                "Property 'Supplier' is not filterable",
                code="400",
                fault=SAPFault(
                    http_status=400, code="400", message="not filterable", target_api="po"
                ),
            )

        class _Page:
            pass

        page = _Page()
        page.rows = self.rows
        return page


def _po_row(po_id: str, supplier: str) -> dict:
    return {
        "PurchaseOrder": po_id,
        "PurchaseOrderItem": "00010",
        "Material": "M1",
        "OrderQuantity": 10,
        "NetPriceAmount": 100,
        "DocumentCurrency": "EUR",
        "IsCompletelyDelivered": False,
        "_PurchaseOrder": {"Supplier": supplier, "SupplierName": supplier},
        "_PurchaseOrderScheduleLineTP": [],
        "_PurOrdAccountAssignment": [],
    }


@pytest.fixture
def odata_backend(settings):
    """Ağ kurmadan `ODataBackend` örneği (yalnız saf metotlar sınanır)."""
    from robotics_agent.sap.odata import ODataSAPBackend

    return ODataSAPBackend.__new__(ODataSAPBackend)




def test_sunucu_filtreyi_reddederse_pencere_genisletilir(odata_backend, settings):
    """Nav-yolu filtresi kapalıysa geri düşülür ama kırpma riski azaltılır."""
    fake = _FakeV4([_po_row("4500001", "0010002")], reject_filter="Supplier")
    odata_backend.v4 = fake
    odata_backend.settings = settings

    with patch.object(type(odata_backend), "_alias_for", lambda self, a: "purchase_order"):
        odata_backend.get_purchase_orders(vendor_id="0010002", limit=50)

    assert len(fake.calls) == 2, "geri düşme denenmedi"
    assert "Supplier" not in fake.calls[1]["filter_expr"]
    assert fake.calls[1]["max_pages"] > 1, "eleme istemciye düştüyse pencere büyümeli"




# --- 5. Karışık para birimi tek toplama indirilmemeli ---------------------
def test_karisik_para_birimi_tek_toplam_uretmez(buyer_ctx, run_tool, monkeypatch):
    """EUR + USD siparişleri toplayıp sonuca sistem varsayılanını etiket
    olarak basmak, kur dönüşümü olmadan üretilmiş yanlış bir rakamdı."""
    from robotics_agent.sap.models import PurchaseOrder

    def fake_orders(**kwargs):
        return [
            PurchaseOrder(
                po_id="45001",
                vendor_id="V1",
                currency="EUR",
                net_value=1000.0,
                material_id="M1",
                quantity=10,
                delivered_qty=0,
                status="open",
            ),
            PurchaseOrder(
                po_id="45002",
                vendor_id="V2",
                currency="USD",
                net_value=500.0,
                material_id="M2",
                quantity=5,
                delivered_qty=0,
                status="open",
            ),
        ]

    monkeypatch.setattr(buyer_ctx.sap, "get_purchase_orders", fake_orders)
    result = run_tool("sap_track_purchase_orders", buyer_ctx, vendor_id="KARISIK")

    assert result["mixed_currency"] is True
    # Serileştirme `None` alanları düşürdüğü için tek toplam hiç yayınlanmaz;
    # korunan şey "yanlış bir tek rakam verilmemesi".
    assert "total_open_value" not in result, "kur dönüşümü olmadan tek toplam verilmemeli"
    assert "currency" not in result, "karışık para biriminde tek etiket basılmamalı"
    assert result["open_value_by_currency"] == {"EUR": 1000.0, "USD": 500.0}
    assert "kur donusumu yapilmadi" in result["note"].lower()
