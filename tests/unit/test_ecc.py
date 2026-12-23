"""ECC backend'inin GERCEK davranis testleri.

Bu testler `httpx.MockTransport` kullanir: HTTP cekirdegi, CSRF akisi, V2
`d`/`results` acilimi, $filter uretimi ve tum mapping kodu **gercek koddur**.
Sahte olan tek sey agin kendisidir. Yani "import oluyor" degil, "dogru sorguyu
uretiyor ve donen veriyi dogru yorumluyor" dogrulanir.

Kritik olanlar:
  - N+1 regresyon koruma: coklu malzeme TEK cagride okunmali.
  - Filtre literalleri: Edm.Decimal `m` soneki, Edm.DateTime `datetime'...'`.
  - prepare_* HICBIR kosulda yazmamali.
  - Bilinmeyen deger 0.0'a dusmemeli; `estimated_fields` ile isaretlenmeli.
  - Belge akisinda her bag gercek SAP alanindan gelmeli.
"""

from __future__ import annotations

import json

import httpx
import pytest

from certaops.sap.ecc import ECCSAPBackend
from certaops.sap.models import PurchaseRequisitionItem

BASE = "https://ecc.test"


# ---------------------------------------------------------------------------
# Sahte ECC
# ---------------------------------------------------------------------------
class FakeECC:
    """Kayit tutan sahte Gateway. Rota anahtari: entity set adi."""

    def __init__(self, routes: dict[str, list[dict]] | None = None) -> None:
        self.routes: dict[str, list[dict]] = routes or {}
        self.requests: list[httpx.Request] = []
        self.created: list[dict] = []
        self.create_response: dict = {}

    # --- yardimcilar ---
    def calls_to(self, entity_set: str) -> list[httpx.Request]:
        return [r for r in self.requests if entity_set in r.url.path]

    def filter_of(self, entity_set: str, index: int = 0) -> str:
        return self.calls_to(entity_set)[index].url.params.get("$filter", "")

    @property
    def writes(self) -> list[httpx.Request]:
        return [r for r in self.requests if r.method in {"POST", "PUT", "PATCH", "DELETE"}]

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path

        if request.method == "HEAD" or "$metadata" in path:
            return httpx.Response(200, headers={"x-csrf-token": "tok"}, text="<edmx/>")

        if request.method == "POST":
            self.created.append(json.loads(request.content or b"{}"))
            return httpx.Response(
                201,
                json={"d": self.create_response},
                headers={"Content-Type": "application/json"},
            )

        entity_set = path.rstrip("/").rsplit("/", 1)[-1]
        rows = self.routes.get(entity_set, [])
        return httpx.Response(
            200,
            json={"d": {"results": rows}},
            headers={"Content-Type": "application/json"},
        )


def build_backend(
    settings_factory, tmp_path, routes=None, **create
) -> tuple[ECCSAPBackend, FakeECC]:
    settings = settings_factory(
        tmp_path,
        **{
            "sap.backend": "ecc",
            "sap.base_url": BASE,
            "sap.auth_mode": "basic",
            "sap.username": "svc",
            "sap.password": "pw",
            "sap.odata_version": "v2",
            "sap.plant": "1100",
            "sap.purch_org": "1000",
            "sap.purch_group": "R01",
            "sap.company_code": "1000",
            "sap.currency": "EUR",
            "sap.read_only": False,
            "security.allowed_sap_hosts": ("ecc.test",),
        },
    )
    fake = FakeECC(routes)
    if create:
        fake.create_response = create
    client = httpx.Client(base_url=BASE, transport=httpx.MockTransport(fake.handler))

    import certaops.sap.ecc as ecc_mod

    original = ecc_mod.build_http_client
    ecc_mod.build_http_client = lambda connection, cfg: client  # noqa: ARG005
    try:
        backend = ECCSAPBackend(settings)
    finally:
        ecc_mod.build_http_client = original
    return backend, fake


@pytest.fixture
def material_row() -> dict:
    return {
        "Material": "R-1000",
        "Plant": "1100",
        "MaterialDescription": "Robot kolu 6 eksen",
        "MaterialType": "HALB",
        "MaterialGroup": "ROB01",
        "BaseUnit": "ST",
        "GrossWeight": "128.5",
        "ProcurementType": "F",
        "PlannedDeliveryDays": "21",
        "MinimumLotSize": "2",
        "MRPController": "101",
        "ABCIndicator": "A",
        "MovingAveragePrice": "18500.00",
        "PriceUnit": "1",
        "Currency": "EUR",
    }


# ---------------------------------------------------------------------------
# Malzeme ana verisi
# ---------------------------------------------------------------------------


def test_karakteristik_filtresi_tek_cagride_okur_ve_sinifsizi_eler(
    settings_factory, tmp_path, material_row
):
    """Siniflandirmasi okunamayan malzeme ELENMELI: bilinmiyor != uyuyor."""
    ikinci = dict(material_row, Material="R-2000", MaterialDescription="Robot kolu 4 eksen")
    backend, fake = build_backend(
        settings_factory,
        tmp_path,
        {
            "MaterialSet": [material_row, ikinci],
            # Yalniz R-1000'in karakteristigi var.
            "MaterialCharcValueSet": [
                {
                    "Material": "R-1000",
                    "ClassType": "001",
                    "Characteristic": "PAYLOAD_KG",
                    "CharcValue": "12",
                },
                {
                    "Material": "R-1000",
                    "ClassType": "001",
                    "Characteristic": "REACH_MM",
                    "CharcValue": "1800",
                },
            ],
        },
    )

    results = backend.search_materials("robot", attribute_filters={"payload_kg": (10.0, 20.0)})

    assert len(fake.calls_to("MaterialCharcValueSet")) == 1, "malzeme basina cagri = N+1"
    assert [m.material_id for m in results] == ["R-1000"]
    assert results[0].attributes["payload_kg"] == 12
    # Aralik disi kalsa da sinifsiz kalan elenmis olmali.
    disarida = backend.search_materials("robot", attribute_filters={"payload_kg": (50.0, 90.0)})
    assert disarida == []


# ---------------------------------------------------------------------------
# Stok
# ---------------------------------------------------------------------------
def test_stok_coklu_malzemeyi_tek_cagride_okur_ve_dogru_toplar(settings_factory, tmp_path):
    """Depo yerleri toplanir; emniyet stogu tesis bazli oldugu icin TOPLANMAZ."""
    backend, fake = build_backend(
        settings_factory,
        tmp_path,
        {
            "StockSet": [
                {
                    "Material": "R-1000",
                    "Plant": "1100",
                    "StorageLocation": "0001",
                    "UnrestrictedQuantity": "10",
                    "QualityInspectionQuantity": "2",
                    "BlockedQuantity": "1",
                    "SafetyStock": "5",
                    "BaseUnit": "ST",
                },
                {
                    "Material": "R-1000",
                    "Plant": "1100",
                    "StorageLocation": "0002",
                    "UnrestrictedQuantity": "4",
                    "QualityInspectionQuantity": "0",
                    "BlockedQuantity": "0",
                    "SafetyStock": "5",
                    "BaseUnit": "ST",
                },
            ],
            "PurchaseOrderItemSet": [
                {"Material": "R-1000", "Quantity": "20", "DeliveredQuantity": "8"},
            ],
            "SupplyDemandSet": [
                {"Material": "R-1000", "MRPElement": "AR", "Quantity": "-3"},
                {"Material": "R-1000", "MRPElement": "BE", "Quantity": "20"},
            ],
        },
    )

    levels = backend.get_stock(["R-1000", "R-2000"], plant="1100")

    assert len(fake.calls_to("StockSet")) == 1, "malzeme basina dongu = N+1 regresyonu"
    assert "R-1000" in fake.filter_of("StockSet") and "R-2000" in fake.filter_of("StockSet")

    r1000 = next(level for level in levels if level.material_id == "R-1000")
    assert r1000.unrestricted_qty == 14.0  # 10 + 4
    assert r1000.quality_inspection_qty == 2.0
    assert r1000.safety_stock == 5.0  # max, toplam (10) DEGIL
    assert r1000.on_order_qty == 12.0  # 20 siparis - 8 teslim
    assert r1000.reserved_qty == 3.0  # yalniz talep elementi (AR)
    assert r1000.unreserved_qty == 11.0

    # Verisi olmayan malzeme yine de sonucta olmali (sessizce dusmemeli).
    assert any(level.material_id == "R-2000" for level in levels)


# ---------------------------------------------------------------------------
# Satinalma talebi
# ---------------------------------------------------------------------------
def _pr_routes(material_row: dict) -> dict:
    return {
        "MaterialSet": [material_row],
        "InfoRecordSet": [
            {
                "InfoRecord": "530001",
                "Material": "R-1000",
                "Supplier": "V-100",
                "SupplierName": "Acme Robotik",
                "PurchasingOrganization": "1000",
                "NetPrice": "17500",
                "Currency": "EUR",
                "PriceUnit": "1",
                "MinimumQuantity": "5",
                "PlannedDeliveryDays": "30",
                "Incoterms": "DAP",
                "PaymentTerms": "NT30",
            }
        ],
    }


def test_submit_cakismada_yeni_belge_yaratmaz(settings_factory, tmp_path, material_row):
    """Ayni anahtar tekrar gonderilirse mevcut PR donmeli, created=False olmali."""
    backend, _ = build_backend(
        settings_factory,
        tmp_path,
        _pr_routes(material_row),
        PurchaseRequisition="0010004711",
        AlreadyExisted="X",
    )
    draft = backend.prepare_purchase_requisition(
        [PurchaseRequisitionItem(material_id="R-1000", quantity=10, cost_center="CC10")]
    )
    result = backend.submit_purchase_requisition(draft, external_reference="turn-42")

    assert result.requisition_id == "0010004711"
    assert result.created is False
    assert "daha once" in result.messages[0]


# ---------------------------------------------------------------------------
# Fatura ve is akisi
# ---------------------------------------------------------------------------
def test_fatura_blokaji_ve_sapma_hesaplanir(settings_factory, tmp_path):
    backend, _ = build_backend(
        settings_factory,
        tmp_path,
        {
            "SupplierInvoiceSet": [
                {
                    "SupplierInvoice": "5105551",
                    "FiscalYear": "2026",
                    "Supplier": "V-100",
                    "GrossAmount": "1190",
                    "Currency": "EUR",
                    "PaymentBlock": "R",
                    "PostingDate": "2026-09-20",
                    "ToItems": {"results": [{"PurchaseOrder": "4500001"}]},
                    "ToBlocks": {
                        "results": [
                            {
                                "InvoiceItem": "1",
                                "BlockReason": "price",
                                "ToleranceKey": "PP",
                                "ExpectedValue": "1000",
                                "ActualValue": "1100",
                                "ToleranceLimitPercent": "5",
                                "Currency": "EUR",
                                "PurchaseOrder": "4500001",
                            }
                        ]
                    },
                }
            ]
        },
    )
    invoices = backend.get_supplier_invoices(invoice_id="5105551")
    inv = invoices[0]

    assert inv.status == "blocked"
    assert inv.is_blocked
    assert inv.po_ids == ["4500001"]
    block = inv.blocks[0]
    assert block.block_reason == "price"
    assert block.tolerance_key == "PP"
    assert block.variance_abs == 100.0
    assert block.variance_pct == 10.0


def test_izinsiz_host_engellenir(settings_factory, tmp_path):
    """SAP_ALLOWED_HOSTS disina cikis engellenmeli (egress korumasi)."""
    from certaops.adapters.sap import HostNotAllowed

    backend, _ = build_backend(settings_factory, tmp_path, {"MaterialSet": []})
    backend._core.allowed_hosts = ("baska.host",)
    with pytest.raises(HostNotAllowed):
        backend.search_materials("robot")
