"""OData istemcileri, alan esleme ve servis kontratlari."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from certaops.adapters.sap import (
    CAPABILITY_MANIFEST,
    HostNotAllowed,
    ODataHttpCore,
    ODataV4Client,
    parse_metadata,
    parse_sap_error,
    preferred_alias,
    verify_contract,
)
from certaops.adapters.sap.errors import SAPError, SAPFault
from certaops.sap.models import PurchaseRequisitionItem
from certaops.sap.odata import ODataSAPBackend, reference_token

METADATA_XML = (
    '<edmx:Edmx Version="4.0" xmlns:edmx="http://docs.oasis-open.org/odata/ns/edmx">'
    "<edmx:DataServices/></edmx:Edmx>"
)


def build_client(handler, **kwargs) -> ODataV4Client:
    # Yazma protokolu testleri gelecekteki opt-in paketi sinar; urun
    # varsayilaninin read-only oldugu asagidaki guvenlik testlerinde ayrica
    # dogrulanir.
    kwargs.setdefault("read_only", False)
    core = ODataHttpCore(
        client=httpx.Client(
            base_url="https://s4.firma.test", transport=httpx.MockTransport(handler)
        ),
        sap_client="100",
        sleep=lambda _: None,
        **kwargs,
    )
    return ODataV4Client(core, page_size=2, max_pages=5)


# --- Okuma ve sayfalama ----------------------------------------------------
def test_read_collection_follows_next_link():
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if "skiptoken" in str(request.url):
            return httpx.Response(200, json={"value": [{"id": 3}]})
        return httpx.Response(
            200,
            json={
                "value": [{"id": 1}, {"id": 2}],
                "@odata.nextLink": "srv/Items?$skiptoken=abc",
                "@odata.count": 3,
            },
        )

    page = build_client(handler).read_collection("srv", "Items", count=True)
    assert [row["id"] for row in page.rows] == [1, 2, 3]
    assert page.total_count == 3
    assert page.has_more is False
    # sap-client her sayfada korunmali, skiptoken kaybolmamali.
    assert "skiptoken=abc" in calls[1].replace("%24", "$")
    assert "sap-client=100" in calls[1]


# --- Yazma ve optimistic locking -------------------------------------------
def test_create_fetches_csrf_token_and_posts():
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/$metadata"):
            return httpx.Response(200, text=METADATA_XML, headers={"x-csrf-token": "TOK"})
        seen["csrf"] = request.headers.get("x-csrf-token", "")
        seen["prefer"] = request.headers.get("prefer", "")
        return httpx.Response(201, json={"PurchaseRequisition": "10000001"})

    client = build_client(handler)
    created, _ = client.create("srv", "PurchaseRequisition", {"a": 1})
    assert created["PurchaseRequisition"] == "10000001"
    assert seen["csrf"] == "TOK"
    assert "representation" in seen["prefer"]
    assert client.core.call_count == 2  # metadata + POST


def test_write_is_not_blindly_retried_on_server_error():
    """Idempotent olmayan yazma 500 alinca korlemesine tekrarlanmamali."""
    state = {"posts": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/$metadata"):
            return httpx.Response(200, text=METADATA_XML, headers={"x-csrf-token": "TOK"})
        state["posts"] += 1
        return httpx.Response(500, json={"error": {"code": "X", "message": "patladi"}})

    with pytest.raises(SAPError):
        build_client(handler).create("srv", "Items", {"a": 1})
    assert state["posts"] == 1


# --- Retry ve Retry-After --------------------------------------------------
def test_read_retries_on_429_and_honours_retry_after():
    delays: list[float] = []
    state = {"calls": 0}

    def handler(_: httpx.Request) -> httpx.Response:
        state["calls"] += 1
        if state["calls"] == 1:
            return httpx.Response(429, headers={"Retry-After": "2"}, json={"error": {}})
        return httpx.Response(200, json={"value": [{"id": 1}]})

    core = ODataHttpCore(
        client=httpx.Client(
            base_url="https://s4.firma.test", transport=httpx.MockTransport(handler)
        ),
        sleep=delays.append,
    )
    page = ODataV4Client(core).read_collection("srv", "Items")
    assert page.rows == [{"id": 1}]
    assert delays == [2.0]
    assert core.call_count == 2


# --- $batch ----------------------------------------------------------------


def test_read_only_rejects_mutation_hidden_inside_batch():
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        calls.append(request.method)
        return httpx.Response(200, json={"responses": []})

    core = ODataHttpCore(
        client=httpx.Client(
            base_url="https://s4.firma.test", transport=httpx.MockTransport(handler)
        )
    )
    with pytest.raises(SAPError) as exc:
        core.request(
            "POST",
            "srv/$batch",
            json_body={
                "requests": [{"id": "1", "method": "PATCH", "url": "Items('1')", "body": {"x": 1}}]
            },
            service_root="srv",
        )

    assert exc.value.code == "READ_ONLY_MODE"
    assert calls == []


# --- Guvenlik --------------------------------------------------------------
def test_host_allowlist_blocks_unknown_host():
    def handler(_: httpx.Request) -> httpx.Response:  # pragma: no cover
        return httpx.Response(200, json={})

    core = ODataHttpCore(
        client=httpx.Client(
            base_url="https://evil.example", transport=httpx.MockTransport(handler)
        ),
        allowed_hosts=("s4.firma.test",),
    )
    with pytest.raises(HostNotAllowed) as exc:
        ODataV4Client(core).read_collection("srv", "Items")
    assert exc.value.code == "EGRESS_BLOCKED"


# --- Hata cozumleme -------------------------------------------------------


def test_authorization_fault_is_classified():
    fault = parse_sap_error(status_code=403, body="", headers={}, target_api="x")
    assert fault.is_authorization
    assert "yetki" in fault.to_dict()["authorization"].lower()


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
            r
            for r in self.requests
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
                201,
                json=self.create_response,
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
            "sap.backend": "odata",
            "sap.base_url": BASE,
            "sap.auth_mode": "basic",
            "sap.username": "svc",
            "sap.password": "pw",
            "sap.plant": "1100",
            "sap.purch_org": "1000",
            "sap.purch_group": "R01",
            "sap.company_code": "1000",
            "sap.currency": "EUR",
            "sap.read_only": False,
            "security.allowed_sap_hosts": ("s4.test",),
        },
    )
    fake = FakeS4(routes)
    fake.create_response = create or {}
    fake.fail = fail or {}
    client = httpx.Client(base_url=BASE, transport=httpx.MockTransport(fake.handler))

    import certaops.sap.odata as mod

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
        settings_factory,
        tmp_path,
        {
            "PurchaseOrderItem": [
                {
                    "PurchaseOrder": "4500001",
                    "Material": "R-1000",
                    "OrderQuantity": "10",
                    "NetPriceAmount": "100",
                    "DocumentCurrency": "EUR",
                    "PurchaseOrderItemText": "Robot kolu",
                    "_PurchaseOrder": [
                        {"Supplier": "V-100", "SupplierName": "Acme", "CreationDate": "2026-08-01"}
                    ],
                    "_PurchaseOrderScheduleLineTP": [
                        {
                            "ScheduleLineDeliveryDate": erken.isoformat(),
                            "ScheduleLineOrderQuantity": "9",
                            "OpenPurchaseOrderQuantity": "5",
                        },
                        {
                            "ScheduleLineDeliveryDate": gec.isoformat(),
                            "ScheduleLineOrderQuantity": "1",
                            "OpenPurchaseOrderQuantity": "1",
                        },
                    ],
                    "_PurOrdAccountAssignment": [{"WBSElementExternalID": "P-100.1"}],
                }
            ]
        },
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
                {
                    "Supplier": "V-100",
                    "PurchasingOrganization": "1000",
                    "SupplierOperationalScore": "90",
                    "TimeVarianceScore": "80",
                },
                {
                    "Supplier": "V-200",
                    "PurchasingOrganization": "1000",
                    "SupplierOperationalScore": "70",
                    "TimeVarianceScore": "60",
                },
            ],
        },
    )

    vendors = backend.get_vendors(["V-100", "V-200"])

    assert set(vendors) == {"V-100", "V-200"}
    assert vendors["V-100"].country == "DE"
    assert vendors["V-200"].on_time_delivery_pct == 60
    supplier_calls = [
        request
        for request in fake.requests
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
        "A_Product": [
            {
                "Product": "R-1000",
                "ProductType": "HALB",
                "BaseUnit": "ST",
                "to_Description": {
                    "results": [{"ProductDescription": "Robot kolu", "Language": "TR"}]
                },
                "to_Plant": {
                    "results": [
                        {
                            "Plant": "1100",
                            "PlndDelryDurnInDays": "30",
                            "MinimumLotSizeQuantity": "5",
                        }
                    ]
                },
            }
        ],
        "A_PurchasingInfoRecord": [
            {
                "Supplier": "V-100",
                "Material": "R-1000",
                "to_PurgInfoRecdOrgPlantData": {
                    "results": [
                        {
                            "PurchasingOrganization": "1000",
                            "NetPriceAmount": "17500",
                            "Currency": "EUR",
                            "MinimumPurchaseOrderQuantity": "5",
                            "MaterialPlannedDeliveryDurn": "30",
                        }
                    ]
                },
            }
        ],
        "A_Supplier": [{"Supplier": "V-100", "SupplierName": "Acme"}],
        "A_ProductValuation": [],
    }


def test_submit_referans_token_basliga_gomer(settings_factory, tmp_path):
    """S/4'te PR baslik metni 40 karakterle sinirli: hash gomulur."""
    backend, fake = build(
        settings_factory,
        tmp_path,
        _pr_routes(),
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
    from certaops.sap.models import PurchaseRequisitionDraft, ValidationFinding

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


def test_p2p_miktarlari_gr_ve_fatura_referansindan_netlesir(settings_factory, tmp_path):
    """PO complete bayragi yerine gercek 101/102 ve RSEG miktarlari kullanilir."""
    backend, _ = build(
        settings_factory,
        tmp_path,
        {
            "A_PurchaseOrderItem": [
                {
                    "PurchaseOrder": "4500001",
                    "PurchaseOrderItem": "00010",
                    "Material": "R-1000",
                    "OrderQuantity": "10",
                    "PurchaseOrderQuantityUnit": "ST",
                    "DocumentCurrency": "EUR",
                    "NetPriceAmount": "100",
                    "NetPriceQuantity": "1",
                }
            ],
            "A_PurchaseOrderScheduleLine": [],
            "A_MaterialDocumentItem": [
                {
                    "MaterialDocument": "5001",
                    "MaterialDocumentYear": "2026",
                    "MaterialDocumentItem": "0001",
                    "GoodsMovementType": "101",
                    "PurchaseOrder": "4500001",
                    "PurchaseOrderItem": "00010",
                    "QuantityInEntryUnit": "8",
                    "EntryUnit": "ST",
                },
                {
                    "MaterialDocument": "5002",
                    "MaterialDocumentYear": "2026",
                    "MaterialDocumentItem": "0001",
                    "GoodsMovementType": "102",
                    "PurchaseOrder": "4500001",
                    "PurchaseOrderItem": "00010",
                    "QuantityInEntryUnit": "2",
                    "EntryUnit": "ST",
                },
            ],
            "A_SuplrInvcItemPurOrdRef": [
                {
                    "SupplierInvoice": "5101",
                    "FiscalYear": "2026",
                    "SupplierInvoiceItem": "0001",
                    "PurchaseOrder": "4500001",
                    "PurchaseOrderItem": "00010",
                    "QuantityInPurchaseOrderUnit": "4",
                }
            ],
            "A_SupplierInvoice": [
                {
                    "SupplierInvoice": "5101",
                    "FiscalYear": "2026",
                    "DocumentCurrency": "EUR",
                    "InvoiceGrossAmount": "400",
                }
            ],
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
        settings_factory,
        tmp_path,
        routes={"A_ProductDescription": [], "A_Product": []},
    )

    assert backend.search_materials("kalorifer kazani", limit=5) == []
    unfiltered = [r for r in fake.calls_to("A_Product") if not r.url.params.get("$filter")]
    assert not unfiltered


BASE_odata = "https://s4.test"


class FakeS4_odata:
    """Entity set adina gore yanit veren sahte S/4 sistemi."""

    def __init__(self, routes=None, metadata_sets=None):
        self.routes = routes or {}
        self.requests: list[httpx.Request] = []
        self.created: list[dict] = []
        self.create_response: dict = {}
        self.metadata_sets = metadata_sets
        self.not_found: set[str] = set()

    def paths(self, needle: str) -> list[httpx.Request]:
        return [r for r in self.requests if needle in r.url.path]

    def _metadata(self) -> str:
        if self.metadata_sets is None:
            return "<edmx/>"
        sets = "".join(
            f'<EntitySet Name="{name}" EntityType="x.{name}Type"/>' for name in self.metadata_sets
        )
        types = "".join(
            f'<EntityType Name="{name}Type"><Property Name="Id"/></EntityType>'
            for name in self.metadata_sets
        )
        return (
            '<?xml version="1.0"?><edmx:Edmx '
            'xmlns:edmx="http://docs.oasis-open.org/odata/ns/edmx" Version="4.0">'
            "<edmx:DataServices><Schema "
            'xmlns="http://docs.oasis-open.org/odata/ns/edm" Namespace="x">'
            f'{types}<EntityContainer Name="c">{sets}</EntityContainer>'
            "</Schema></edmx:DataServices></edmx:Edmx>"
        )

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if "$metadata" in path:
            for needle in self.not_found:
                if needle in path:
                    return httpx.Response(404, json={"error": {"message": "yok"}})
            return httpx.Response(200, headers={"x-csrf-token": "tok"}, text=self._metadata())
        if request.method == "POST":
            self.created.append(json.loads(request.content or b"{}"))
            return httpx.Response(
                201,
                json=self.create_response,
                headers={"Content-Type": "application/json", "ETag": 'W/"1"'},
            )
        entity_set = path.rstrip("/").rsplit("/", 1)[-1].split("(")[0]
        rows = self.routes.get(entity_set, [])
        body = {"value": rows} if "/odata4/" in path else {"d": {"results": rows}}
        return httpx.Response(200, json=body, headers={"Content-Type": "application/json"})


def build_odata(
    settings_factory,
    tmp_path,
    routes=None,
    create=None,
    metadata_sets=None,
    not_found=(),
    **overrides,
):
    base = {
        "sap.backend": "odata",
        "sap.base_url": BASE_odata,
        "sap.auth_mode": "basic",
        "sap.username": "svc",
        "sap.password": "pw",
        "sap.plant": "1100",
        "sap.purch_org": "1000",
        "sap.purch_group": "R01",
        "sap.company_code": "1000",
        "sap.currency": "EUR",
        # Bu modul OData write protokolu regresyonlarini da sinar; urun
        # varsayilani olan read-only ayri guvenlik testlerindedir.
        "sap.read_only": False,
        "security.allowed_sap_hosts": ("s4.test",),
    }
    base.update(overrides)
    settings = settings_factory(tmp_path, **base)
    fake = FakeS4_odata(routes, metadata_sets)
    fake.not_found = set(not_found)
    fake.create_response = create or {}
    client = httpx.Client(base_url=BASE_odata, transport=httpx.MockTransport(fake.handler))

    import certaops.sap.odata as mod

    original = mod.build_http_client
    mod.build_http_client = lambda connection, cfg: client  # noqa: ARG005
    try:
        backend = ODataSAPBackend(settings)
    finally:
        mod.build_http_client = original
    return backend, fake


PRODUCT_ROW = {
    "Product": "MAT-1",
    "ProductType": "ROH",
    "ProductGroup": "G1",
    "BaseUnit": "ST",
    "to_Description": {"results": [{"Language": "TR", "ProductDescription": "Test"}]},
    "to_Plant": {
        "results": [{"Plant": "1100", "PlndDelryDurnInDays": "10", "MinimumLotSizeQuantity": "1"}]
    },
}
INFO_ROW = {
    "PurchasingInfoRecord": "IR1",
    "Material": "MAT-1",
    "Supplier": "V-1",
    "IsDeleted": False,
    "to_PurgInfoRecdOrgPlantData": {
        "results": [
            {
                "PurchasingOrganization": "1000",
                "NetPriceAmount": "100.00",
                "Currency": "EUR",
                "MinimumPurchaseOrderQuantity": "1",
                "MaterialPlannedDeliveryDurn": "5",
            }
        ]
    },
}
BASE_ROUTES = {
    "A_Product": [PRODUCT_ROW],
    "A_PurchasingInfoRecord": [INFO_ROW],
    "A_ProductValuation": [
        {"Product": "MAT-1", "MovingAveragePrice": "90", "Currency": "EUR", "PriceUnitQty": "1"}
    ],
    "A_Supplier": [{"Supplier": "V-1", "SupplierName": "Test Tedarikci"}],
}


# --- 1. PR hesap atamasi ----------------------------------------------------
def test_wbs_hesap_atamasi_alt_entitye_yazilir(settings_factory, tmp_path):
    """WBS kalemin uzerine degil, `_PurchaseReqnAcctAssgmt` icine gider.

    Eski surum `WBSElement` alanini dogrudan kaleme yaziyordu; gercek sistemde
    bu ya 400 doner ya da alan yok sayilip hesap atamasi OLMAYAN bir talep
    olusur - ikincisi sessiz ve daha tehlikelidir.
    """
    backend, _ = build_odata(settings_factory, tmp_path, routes=BASE_ROUTES)
    draft = backend.prepare_purchase_requisition(
        [PurchaseRequisitionItem(material_id="MAT-1", quantity=2, wbs_element="P-1-2")]
    )
    item = draft.payload["items"][0]
    assert item["AccountAssignmentCategory"] == "P"
    assert item["_PurchaseReqnAcctAssgmt"] == [
        {"WBSElement": "P-1-2", "PurchaseRequisitionAcctAssgmt": "01"}
    ]
    assert "WBSElement" not in item, "WBS kalemin uzerinde kalmamali"


# --- 5. V4 -> V2 fallback ---------------------------------------------------


def test_v2_fallbackte_pr_deep_insert_v2_bicimindedir(settings_factory, tmp_path):
    backend, fake = build_odata(
        settings_factory,
        tmp_path,
        routes=BASE_ROUTES,
        create={"PurchaseRequisition": "10000001"},
        not_found=("api_purchaserequisition_2",),
    )
    draft = backend.prepare_purchase_requisition(
        [
            PurchaseRequisitionItem(
                material_id="MAT-1",
                quantity=2,
                wbs_element="P-1",
                delivery_date=date.today() + timedelta(days=30),
            )
        ]
    )
    result = backend.submit_purchase_requisition(draft, external_reference="k:1")
    assert result.requisition_id == "10000001"
    body = fake.created[-1]
    assert "to_PurchaseReqnItem" in body
    item = body["to_PurchaseReqnItem"][0]
    assert isinstance(item["RequestedQuantity"], str), "V2 sayilari string tasir"
    assert item["DeliveryDate"].startswith("/Date("), "V2 tarih literali"
    assert item["to_PurchaseReqnAcctAssgmt"][0]["WBSElement"] == "P-1"


# --- 7. Sayisal filtre enjeksiyonu -----------------------------------------
def _edmx(spec: str, navigations: dict[str, list[tuple[str, str]]] | None = None) -> str:
    """`Set:alan,alan|Set:alan` bicimini EDMX'e cevirir."""
    navigations = navigations or {}
    types, sets = [], []
    for block in spec.split("|"):
        name, fields = block.split(":")
        props = "".join(f'<Property Name="{f}"/>' for f in fields.split(","))
        navs = "".join(
            f'<NavigationProperty Name="{n}" Type="Collection(x.{t})"/>'
            for n, t in navigations.get(name, [])
        )
        types.append(f'<EntityType Name="{name}Type">{props}{navs}</EntityType>')
        sets.append(f'<EntitySet Name="{name}" EntityType="x.{name}Type"/>')
    return (
        '<?xml version="1.0"?><edmx:Edmx Version="4.0" '
        'xmlns:edmx="http://docs.oasis-open.org/odata/ns/edmx"><edmx:DataServices>'
        '<Schema xmlns="http://docs.oasis-open.org/odata/ns/edm" Namespace="x">'
        + "".join(types)
        + f'<EntityContainer Name="c">{"".join(sets)}</EntityContainer>'
        "</Schema></edmx:DataServices></edmx:Edmx>"
    )


class MetaS4(FakeS4_odata):
    """Belirtilen EDMX'i dondurup gerisini FakeS4_odata gibi davranan sahte sistem."""

    edmx = ""

    def _metadata(self) -> str:
        return self.edmx or super()._metadata()


def _build_with_metadata(settings_factory, tmp_path, edmx):
    import certaops.sap.odata as mod

    settings = settings_factory(
        tmp_path,
        **{
            "sap.backend": "odata",
            "sap.base_url": BASE_odata,
            "sap.auth_mode": "basic",
            "sap.username": "svc",
            "sap.password": "pw",
            "sap.plant": "1100",
            "sap.purch_org": "1000",
            "sap.purch_group": "R01",
            "sap.company_code": "1000",
            "sap.currency": "EUR",
            "sap.read_only": False,
            "security.allowed_sap_hosts": ("s4.test",),
        },
    )
    fake = MetaS4(BASE_ROUTES)
    fake.edmx = edmx
    client = httpx.Client(base_url=BASE_odata, transport=httpx.MockTransport(fake.handler))
    original = mod.build_http_client
    mod.build_http_client = lambda connection, cfg: client  # noqa: ARG005
    try:
        backend = ODataSAPBackend(settings)
    finally:
        mod.build_http_client = original
    return backend, fake


# --- 8. Yazma sekli okumadan turetilir --------------------------------------


def test_uyumsuz_govde_sapa_gonderilmeden_reddedilir(settings_factory, tmp_path):
    """Yanlis alan adi, Gateway 400'u yerine acik bir mesaja donusur."""
    edmx = _edmx(
        "PurchaseRequisition:PurchaseRequisition,PurchaseRequisitionType|"
        "PurchaseRequisitionItem:PurchaseRequisition,Material",
        navigations={
            "PurchaseRequisition": [("_PurchaseRequisitionItem", "PurchaseRequisitionItemType")]
        },
    )
    backend, fake = _build_with_metadata(settings_factory, tmp_path, edmx)
    draft = backend.prepare_purchase_requisition(
        [PurchaseRequisitionItem(material_id="MAT-1", quantity=1)]
    )
    with pytest.raises(SAPError) as exc:
        backend.submit_purchase_requisition(draft, external_reference="k:1")
    assert exc.value.code == "WRITE_SHAPE_MISMATCH"
    assert not [r for r in fake.requests if r.method == "POST"], "SAP'a POST gitti"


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
    from certaops.sap.odata import ODataSAPBackend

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
    from certaops.sap.models import PurchaseOrder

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
        preferred_alias("purchase_requisition_v2", "purchase_requisition") == "purchase_requisition"
    )
    assert preferred_alias("purchase_order_v2", "purchase_order") == "purchase_order"


def test_referans_aramasi_contains_kullanir(settings_factory, tmp_path):
    backend, fake = build(
        settings_factory,
        tmp_path,
        {
            "PurchaseRequisition": [
                {
                    "PurchaseRequisition": "0010004711",
                    "PurchaseRequisitionHeaderText": "REF#abc Hat 3",
                    "_PurchaseRequisitionItem": [],
                }
            ]
        },
    )
    found = backend.find_purchase_requisition_by_reference("turn-42")
    assert found is not None
    assert "contains(PurchaseRequisitionHeaderText" in fake.filter_of("PurchaseRequisition")
