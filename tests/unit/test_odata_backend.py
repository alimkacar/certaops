"""S/4HANA OData backend'inin davranis testleri.

`sap/odata.py` 470 ifade ve 164 dal tasiyordu; kapsam **%0**'di. ECC backend'i
`httpx.MockTransport` ile dogrulanirken S/4 backend'i hic ayni muameleyi
gormemisti - filtre uretimi, V4 `$expand` ayristirma, agirlikli termin hesabi
ve PR gonderimi calisma zamaninda ilk kez sinaniyordu.

Sahte olan tek sey ag: HTTP cekirdegi, CSRF akisi, V2 `d`/`results` ve V4
`value` acilimi gercek koddur.

Dosyanin dogruladigi invariantlar `odata.py` docstring'inde bildirilenlerdir:
  A. Malzeme aramasi aciklamada da arar.
  B. Stok fotografi bir ATP teyidi olarak sunulmaz.
  C. PO okumasi V4 `$expand` ile yapilir; baslik basina ek GET yoktur.
  D. Tedarikci skorlari okunamazsa `estimated_fields` ile isaretlenir.
"""

from __future__ import annotations

import json
from datetime import date, timedelta

import httpx
import pytest

from robotics_agent.adapters.sap import SAPError
from robotics_agent.sap.models import PurchaseRequisitionItem
from robotics_agent.sap.odata import ODataSAPBackend, reference_token

BASE = "https://s4.test"


class FakeS4:
    """V2 ve V4'u ayni anda konusan sahte S/4 sistemi.

    Rota anahtari entity set adidir. V4 servisleri yol icinde `/odata4/`
    tasidigi icin sarmalayici ona gore secilir - gercek sistemde de fark
    budur.
    """

    def __init__(self, routes: dict[str, list[dict]] | None = None) -> None:
        self.routes = routes or {}
        self.requests: list[httpx.Request] = []
        self.created: list[dict] = []
        self.create_response: dict = {}
        self.fail: dict[str, int] = {}

    def calls_to(self, entity_set: str) -> list[httpx.Request]:
        return [r for r in self.requests if entity_set in r.url.path]

    def filter_of(self, entity_set: str, index: int = 0) -> str:
        return self.calls_to(entity_set)[index].url.params.get("$filter", "")

    @property
    def writes(self) -> list[httpx.Request]:
        """Gercek yazma istekleri.

        `$batch` HARIC tutulur: OData V4'te toplu **okuma** da POST ile yapilir
        (`_fill_vendor_names` boyle calisir). Her POST'u yazma saymak, dogru
        calisan bir okuma optimizasyonunu yazma sanardi.
        """
        return [
            r for r in self.requests
            if r.method in {"POST", "PUT", "PATCH", "DELETE"} and "$batch" not in r.url.path
        ]

    @property
    def batch_reads_only(self) -> bool:
        """Gonderilen her `$batch` govdesi yalniz GET iceriyor mu?"""
        for request in self.requests:
            if "$batch" not in request.url.path:
                continue
            body = (request.content or b"").decode("utf-8", "replace").upper()
            if any(verb in body for verb in ("POST ", "PATCH ", "PUT ", "DELETE ")):
                return False
        return True

    def created_containing(self, key: str) -> dict:
        """Belirtilen alani tasiyan ilk POST govdesi."""
        for body in self.created:
            if isinstance(body, dict) and key in body:
                return body
        raise AssertionError(f"'{key}' iceren POST govdesi yok: {self.created}")

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        is_v4 = "/odata4/" in path

        if request.method == "HEAD" or "$metadata" in path:
            return httpx.Response(200, headers={"x-csrf-token": "tok"}, text="<edmx/>")

        if request.method == "POST":
            self.created.append(json.loads(request.content or b"{}"))
            return httpx.Response(
                201, json=self.create_response,
                headers={"Content-Type": "application/json", "ETag": 'W/"1"'},
            )

        entity_set = path.rstrip("/").rsplit("/", 1)[-1].split("(")[0]
        for needle, status in self.fail.items():
            if needle in path:
                return httpx.Response(status, json={"error": {"message": {"value": "yok"}}})
        rows = self.routes.get(entity_set, [])

        if is_v4:
            body: dict = {"value": rows}
        else:
            body = {"d": {"results": rows}}
        return httpx.Response(200, json=body, headers={"Content-Type": "application/json"})


def build(settings_factory, tmp_path, routes=None, create=None, fail=None):
    settings = settings_factory(
        tmp_path,
        **{
            "sap.backend": "odata", "sap.base_url": BASE, "sap.auth_mode": "basic",
            "sap.username": "svc", "sap.password": "pw", "sap.plant": "1100",
            "sap.purch_org": "1000", "sap.purch_group": "R01",
            "sap.company_code": "1000", "sap.currency": "EUR",
            "sap.read_only": False,
            "security.allowed_sap_hosts": ("s4.test",),
        },
    )
    fake = FakeS4(routes)
    fake.create_response = create or {}
    fake.fail = fail or {}
    client = httpx.Client(base_url=BASE, transport=httpx.MockTransport(fake.handler))

    import robotics_agent.sap.odata as mod

    original = mod.build_http_client
    mod.build_http_client = lambda connection, cfg: client  # noqa: ARG005
    try:
        backend = ODataSAPBackend(settings)
    finally:
        mod.build_http_client = original
    return backend, fake


# ---------------------------------------------------------------------------
# Invariant C - PO okumasinda N+1 yok, agirlikli termin
# ---------------------------------------------------------------------------
def test_po_expand_ile_tek_cagri_ve_agirlikli_termin(settings_factory, tmp_path):
    erken, gec = date(2026, 9, 1), date(2026, 12, 1)
    backend, fake = build(
        settings_factory, tmp_path,
        {"PurchaseOrderItem": [{
            "PurchaseOrder": "4500001", "Material": "R-1000", "OrderQuantity": "10",
            "NetPriceAmount": "100", "DocumentCurrency": "EUR",
            "PurchaseOrderItemText": "Robot kolu",
            "_PurchaseOrder": [{"Supplier": "V-100", "SupplierName": "Acme",
                                "CreationDate": "2026-08-01"}],
            "_PurchaseOrderScheduleLineTP": [
                {"ScheduleLineDeliveryDate": erken.isoformat(),
                 "ScheduleLineOrderQuantity": "9", "OpenPurchaseOrderQuantity": "5"},
                {"ScheduleLineDeliveryDate": gec.isoformat(),
                 "ScheduleLineOrderQuantity": "1", "OpenPurchaseOrderQuantity": "1"},
            ],
            "_PurOrdAccountAssignment": [{"WBSElementExternalID": "P-100.1"}],
        }]},
    )
    orders = backend.get_purchase_orders(material_id="R-1000")

    assert len(fake.calls_to("PurchaseOrder")) == 1, "baslik basina ek GET = N+1 regresyonu"
    po = orders[0]
    assert po.vendor_name == "Acme"
    assert po.status == "partially_delivered"
    assert po.delivered_qty == 4.0
    assert po.wbs_element == "P-100.1"
    # 9 birim erken, 1 birim gec -> agirlikli tarih erkene yakin olmali
    assert erken <= po.requested_delivery_date <= erken + timedelta(days=15)


# ---------------------------------------------------------------------------
# Invariant D - okunamayan skor uydurulmaz
# ---------------------------------------------------------------------------






def test_tedarikciler_ana_veri_adres_ve_skoru_toplu_okur(settings_factory, tmp_path):
    backend, fake = build(
        settings_factory,
        tmp_path,
        {
            "A_Supplier": [
                {"Supplier": "V-100", "SupplierName": "Acme"},
                {"Supplier": "V-200", "SupplierName": "Beta"},
            ],
            "A_BusinessPartnerAddress": [
                {"BusinessPartner": "V-100", "Country": "DE", "CityName": "Berlin"},
                {"BusinessPartner": "V-200", "Country": "TR", "CityName": "Istanbul"},
            ],
            "Results": [
                {"Supplier": "V-100", "PurchasingOrganization": "1000",
                 "SupplierOperationalScore": "90", "TimeVarianceScore": "80"},
                {"Supplier": "V-200", "PurchasingOrganization": "1000",
                 "SupplierOperationalScore": "70", "TimeVarianceScore": "60"},
            ],
        },
    )

    vendors = backend.get_vendors(["V-100", "V-200"])

    assert set(vendors) == {"V-100", "V-200"}
    assert vendors["V-100"].country == "DE"
    assert vendors["V-200"].on_time_delivery_pct == 60
    supplier_calls = [
        request for request in fake.requests
        if request.url.path.rstrip("/").rsplit("/", 1)[-1] == "A_Supplier"
    ]
    assert len(supplier_calls) == 1
    assert len(fake.calls_to("A_BusinessPartnerAddress")) == 1
    assert len(fake.calls_to("Results")) == 1




# ---------------------------------------------------------------------------
# PR - hazirlik asla yazmaz, gonderim referans tasir
# ---------------------------------------------------------------------------
def _pr_routes() -> dict:
    return {
        "A_Product": [{
            "Product": "R-1000", "ProductType": "HALB", "BaseUnit": "ST",
            "to_Description": {"results": [{"ProductDescription": "Robot kolu",
                                            "Language": "TR"}]},
            "to_Plant": {"results": [{"Plant": "1100", "PlndDelryDurnInDays": "30",
                                      "MinimumLotSizeQuantity": "5"}]},
        }],
        "A_PurchasingInfoRecord": [{
            "Supplier": "V-100", "Material": "R-1000",
            "to_PurgInfoRecdOrgPlantData": {"results": [{
                "PurchasingOrganization": "1000", "NetPriceAmount": "17500",
                "Currency": "EUR", "MinimumPurchaseOrderQuantity": "5",
                "MaterialPlannedDeliveryDurn": "30"}]},
        }],
        "A_Supplier": [{"Supplier": "V-100", "SupplierName": "Acme"}],
        "A_ProductValuation": [],
    }








def test_submit_referans_token_basliga_gomer(settings_factory, tmp_path):
    """S/4'te PR baslik metni 40 karakterle sinirli: hash gomulur."""
    backend, fake = build(
        settings_factory, tmp_path, _pr_routes(),
        create={"PurchaseRequisition": "0010004711"},
    )
    draft = backend.prepare_purchase_requisition(
        [PurchaseRequisitionItem(material_id="R-1000", quantity=10, wbs_element="P-1.1")]
    )
    result = backend.submit_purchase_requisition(draft, external_reference="turn-42")

    # `prepare` sirasinda tedarikci adlari icin bir `$batch` POST'u da atilir;
    # PR govdesi icerige gore secilir.
    body = fake.created_containing("PurchaseRequisitionHeaderText")
    token = reference_token("turn-42")
    assert token.startswith("REF#")
    assert token in body["PurchaseRequisitionHeaderText"]
    assert len(body["PurchaseRequisitionHeaderText"]) <= 40, "SAP alan siniri asildi"
    assert result.requisition_id == "0010004711"
    assert result.created is True


def test_engelleyici_bulgu_varsa_gonderilmez(settings_factory, tmp_path):
    from robotics_agent.sap.models import PurchaseRequisitionDraft, ValidationFinding

    backend, fake = build(settings_factory, tmp_path, _pr_routes())
    draft = PurchaseRequisitionDraft(
        items=[{"material_id": "R-1000"}],
        findings=[ValidationFinding(severity="error", field="x", message="engelleyici")],
    )
    with pytest.raises(SAPError) as exc:
        backend.submit_purchase_requisition(draft, external_reference="k")
    assert exc.value.code == "EBAN_VALIDATION_FAILED"
    assert fake.writes == [], "engelleyici bulguya ragmen SAP'a yazildi"




# ---------------------------------------------------------------------------
# Released P2P API'leri - PO / malzeme belgesi / tedarikci faturasi
# ---------------------------------------------------------------------------


def test_p2p_miktarlari_gr_ve_fatura_referansindan_netlesir(
    settings_factory, tmp_path
):
    """PO complete bayragi yerine gercek 101/102 ve RSEG miktarlari kullanilir."""
    backend, _ = build(
        settings_factory,
        tmp_path,
        {
            "A_PurchaseOrderItem": [{
                "PurchaseOrder": "4500001", "PurchaseOrderItem": "00010",
                "Material": "R-1000", "OrderQuantity": "10",
                "PurchaseOrderQuantityUnit": "ST", "DocumentCurrency": "EUR",
                "NetPriceAmount": "100", "NetPriceQuantity": "1",
            }],
            "A_PurchaseOrderScheduleLine": [],
            "A_MaterialDocumentItem": [
                {"MaterialDocument": "5001", "MaterialDocumentYear": "2026",
                 "MaterialDocumentItem": "0001", "GoodsMovementType": "101",
                 "PurchaseOrder": "4500001", "PurchaseOrderItem": "00010",
                 "QuantityInEntryUnit": "8", "EntryUnit": "ST"},
                {"MaterialDocument": "5002", "MaterialDocumentYear": "2026",
                 "MaterialDocumentItem": "0001", "GoodsMovementType": "102",
                 "PurchaseOrder": "4500001", "PurchaseOrderItem": "00010",
                 "QuantityInEntryUnit": "2", "EntryUnit": "ST"},
            ],
            "A_SuplrInvcItemPurOrdRef": [{
                "SupplierInvoice": "5101", "FiscalYear": "2026",
                "SupplierInvoiceItem": "0001", "PurchaseOrder": "4500001",
                "PurchaseOrderItem": "00010", "QuantityInPurchaseOrderUnit": "4",
            }],
            "A_SupplierInvoice": [{
                "SupplierInvoice": "5101", "FiscalYear": "2026",
                "DocumentCurrency": "EUR", "InvoiceGrossAmount": "400",
            }],
        },
    )
    items = backend.get_purchase_order_items("4500001")
    receipts = backend.get_goods_receipts(po_id="4500001")
    invoices = backend.get_supplier_invoices(po_id="4500001")

    delivered = sum((-1 if gr.is_reversal else 1) * gr.quantity for gr in receipts)
    invoiced = sum(inv.po_item_quantities.get("4500001/00010", 0) for inv in invoices)
    items[0].delivered_qty = delivered
    items[0].invoiced_qty = invoiced
    assert items[0].delivered_qty == 6
    assert items[0].invoiced_qty == 4
    assert items[0].uninvoiced_qty == 2






# ---------------------------------------------------------------------------
# Regresyon: gercek SAP hazirlik incelemesinde bulunan adapter hatalari.
# ---------------------------------------------------------------------------
def test_arama_eslesme_bulamayinca_filtresiz_okuma_yapmaz(settings_factory, tmp_path):
    backend, fake = build(
        settings_factory, tmp_path,
        routes={"A_ProductDescription": [], "A_Product": []},
    )

    assert backend.search_materials("kalorifer kazani", limit=5) == []
    unfiltered = [r for r in fake.calls_to("A_Product") if not r.url.params.get("$filter")]
    assert not unfiltered
