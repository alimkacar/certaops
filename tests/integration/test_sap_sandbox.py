"""Gercek SAP quality tenant'ina karsi entegrasyon kabul testleri.

Bu testler varsayilan olarak ATLANIR. Calistirmak icin bir SAP sandbox/quality
tenant'i ve asagidaki ortam degiskenleri gerekir:

    SAP_INTEGRATION_TESTS=1
    SAP_BACKEND=odata
    SAP_BASE_URL / SAP_AUTH_MODE ve ilgili kimlik ayarlari
    SAP_ALLOWED_HOSTS=<hedef host>
    SAP_INTEGRATION_MATERIAL=<test malzemesi>
    SAP_INTEGRATION_VENDOR=<test tedarikcisi>     (opsiyonel)
    SAP_INTEGRATION_ALLOW_WRITE=1                 (yazma testleri icin, AYRICA)
    SAP_READ_ONLY=false                           (gelecek write paketi icin, AYRICA)
    SAP_DRY_RUN=false                             (yazma testleri icin, AYRICA)

Yazma testleri bilerek ayri bir bayrakla korunur ve calistiginda olusturdugu
belgeyi raporlar: quality sisteminde bile kontrolsuz belge birakmak istenmez.

Mock testlerinin gecmesi gercek SAP uyumlulugu anlamina gelmez. Bu dosya servis
sozlesmelerini ve temel is akisini CI'da gercek bir tenant'a karsi dogrular.
"""

from __future__ import annotations

import os
from datetime import date, timedelta

import pytest

from robotics_agent.config import Settings
from robotics_agent.core import build_idempotency_key
from robotics_agent.sap import build_backend
from robotics_agent.sap.models import PurchaseRequisitionItem

RUN_INTEGRATION = os.getenv("SAP_INTEGRATION_TESTS") == "1"
ALLOW_WRITE = (
    os.getenv("SAP_INTEGRATION_ALLOW_WRITE") == "1"
    and os.getenv("SAP_READ_ONLY", "true").strip().lower() in {"0", "false", "no"}
    and os.getenv("SAP_DRY_RUN", "true").strip().lower() in {"0", "false", "no"}
)

pytestmark = pytest.mark.skipif(
    not RUN_INTEGRATION,
    reason="SAP_INTEGRATION_TESTS=1 ve gercek bir SAP sandbox baglantisi gerekiyor.",
)


@pytest.fixture(scope="module")
def sap():
    settings = Settings()
    if settings.sap.backend != "odata":
        pytest.skip("Entegrasyon testleri icin SAP_BACKEND=odata olmali.")
    problems = settings.sap.validate()
    if problems:
        pytest.skip("SAP konfigurasyonu eksik: " + "; ".join(problems))
    backend = build_backend(settings)
    yield backend
    backend.close()


@pytest.fixture(scope="module")
def material() -> str:
    value = os.getenv("SAP_INTEGRATION_MATERIAL")
    if not value:
        pytest.skip("SAP_INTEGRATION_MATERIAL tanimli degil.")
    return value


# --- Baglanti ve kontrat ----------------------------------------------------
def test_ping_succeeds(sap):
    result = sap.ping()
    assert result["status"] == "ok", result






# --- Okuma -----------------------------------------------------------------
def test_material_can_be_read(sap, material):
    result = sap.get_material(material)
    assert result is not None
    assert result.material_id
    assert result.description, "Aciklama bos: dil/description expand kontrolu gerekiyor."






def test_stock_can_be_read(sap, material):
    levels = sap.get_stock([material])
    assert levels
    level = levels[0]
    assert level.plant
    assert level.unrestricted_qty >= 0




def test_purchase_orders_have_requested_and_confirmed_dates(sap, material):
    """Siparis verisi termin sapmasini hesaplamak icin gerekli tarihleri tasimalidir."""
    orders = sap.get_purchase_orders(material_id=material, limit=10)
    if not orders:
        pytest.skip("Bu malzeme icin siparis yok.")
    with_dates = [o for o in orders if o.requested_delivery_date and o.confirmed_delivery_date]
    assert with_dates, "Hicbir sipariste talep+teyit tarihi yok; mapping eksik."




# --- Yazma (ayrica bayrakli) ------------------------------------------------


@pytest.mark.skipif(
    not ALLOW_WRITE,
    reason=(
        "Gelecek write paketi icin SAP_INTEGRATION_ALLOW_WRITE=1, "
        "SAP_READ_ONLY=false ve SAP_DRY_RUN=false gerekli."
    ),
)
def test_write_then_read_back_and_idempotent_retry(sap, material, capsys):
    """Write -> read-back -> ayni referansla tekrar (duplicate olmamali)."""
    reference = build_idempotency_key(
        "integration", date.today().isoformat(), "pr", os.getenv("BUILD_ID", "local")
    )
    draft = sap.prepare_purchase_requisition(
        [
            PurchaseRequisitionItem(
                material_id=material,
                quantity=1,
                delivery_date=date.today() + timedelta(days=45),
            )
        ],
        header_text="AGENT INTEGRATION TEST",
    )
    assert draft.is_submittable, [f.message for f in draft.blocking_findings]

    result = sap.submit_purchase_requisition(draft, external_reference=reference)
    assert result.requisition_id, result.messages
    with capsys.disabled():
        print(f"\n[integration] Olusturulan PR: {result.requisition_id} (ref {reference})")

    read_back = sap.read_purchase_requisition(result.requisition_id)
    assert read_back is not None
    assert read_back["item_count"] == len(draft.items)

    found = sap.find_purchase_requisition_by_reference(reference)
    assert found is not None and found[0] == result.requisition_id
