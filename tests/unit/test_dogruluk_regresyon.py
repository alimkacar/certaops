"""Bulgu defterindeki doğruluk regresyonları.

Üçü de aynı sınıfta hata: SAP'ta OLMAYAN bir veri, varmış gibi üretilip
sonuca yazılıyordu. Bu projenin satış argümanı "uydurmaz" olduğu için bu
testler sözleşmeyi sabitler.
"""

from __future__ import annotations

from robotics_agent.sap.models import GoodsReceipt, Vendor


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
        _gr("101", 10),                              # canlı mal kabulü
        _gr("101", 5, cancelled=True),               # iptal EDİLMİŞ asıl
        _gr("102", 5, reverses="49101"),             # onu iptal eden ters kayıt
    ]
    assert sum(r.signed_quantity for r in rows) == 10.0






# --- 2. Ölçülmemiş tedarikçi performansı uydurulmamalı --------------------
def test_olculmemis_tedarikci_skoru_uretilmez():
    """Eksik kriteri sıfır sayıp skor üretmek, ölçülmemişi kötü gösterirdi."""
    v = Vendor(vendor_id="V1", name="Ölçülmemiş")
    assert v.score() is None
    assert "on_time_delivery_pct" in v.unmeasured_fields
    assert "quality_ppm" in v.unmeasured_fields
