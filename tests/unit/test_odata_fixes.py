"""Gercek SAP'a baglanmadan once duzeltilen somut hatalarin regresyon testleri.

Her test bir arizayi temsil eder; hepsi gercek bir S/4HANA sisteminde
gozlenecek davranislari sahte transport uzerinden dogrular.
"""

from __future__ import annotations

import json
from datetime import date, timedelta

import httpx
import pytest

from robotics_agent.adapters.sap import SAPError
from robotics_agent.sap.models import PurchaseRequisitionItem
from robotics_agent.sap.odata import ODataSAPBackend

BASE = "https://s4.test"


class FakeS4:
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
            f'<EntitySet Name="{name}" EntityType="x.{name}Type"/>'
            for name in self.metadata_sets
        )
        types = "".join(
            f'<EntityType Name="{name}Type"><Property Name="Id"/></EntityType>'
            for name in self.metadata_sets
        )
        return (
            '<?xml version="1.0"?><edmx:Edmx '
            'xmlns:edmx="http://docs.oasis-open.org/odata/ns/edmx" Version="4.0">'
            '<edmx:DataServices><Schema '
            'xmlns="http://docs.oasis-open.org/odata/ns/edm" Namespace="x">'
            f"{types}<EntityContainer Name=\"c\">{sets}</EntityContainer>"
            "</Schema></edmx:DataServices></edmx:Edmx>"
        )

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if "$metadata" in path:
            for needle in self.not_found:
                if needle in path:
                    return httpx.Response(404, json={"error": {"message": "yok"}})
            return httpx.Response(
                200, headers={"x-csrf-token": "tok"}, text=self._metadata()
            )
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


def build(settings_factory, tmp_path, routes=None, create=None, metadata_sets=None,
          not_found=(), **overrides):
    base = {
        "sap.backend": "odata", "sap.base_url": BASE, "sap.auth_mode": "basic",
        "sap.username": "svc", "sap.password": "pw", "sap.plant": "1100",
        "sap.purch_org": "1000", "sap.purch_group": "R01",
        "sap.company_code": "1000", "sap.currency": "EUR",
        # Bu modul OData write protokolu regresyonlarini da sinar; urun
        # varsayilani olan read-only ayri guvenlik testlerindedir.
        "sap.read_only": False,
        "security.allowed_sap_hosts": ("s4.test",),
    }
    base.update(overrides)
    settings = settings_factory(tmp_path, **base)
    fake = FakeS4(routes, metadata_sets)
    fake.not_found = set(not_found)
    fake.create_response = create or {}
    client = httpx.Client(base_url=BASE, transport=httpx.MockTransport(fake.handler))

    import robotics_agent.sap.odata as mod

    original = mod.build_http_client
    mod.build_http_client = lambda connection, cfg: client  # noqa: ARG005
    try:
        backend = ODataSAPBackend(settings)
    finally:
        mod.build_http_client = original
    return backend, fake


PRODUCT_ROW = {
    "Product": "MAT-1", "ProductType": "ROH", "ProductGroup": "G1", "BaseUnit": "ST",
    "to_Description": {"results": [{"Language": "TR", "ProductDescription": "Test"}]},
    "to_Plant": {"results": [{"Plant": "1100", "PlndDelryDurnInDays": "10",
                              "MinimumLotSizeQuantity": "1"}]},
}
INFO_ROW = {
    "PurchasingInfoRecord": "IR1", "Material": "MAT-1", "Supplier": "V-1", "IsDeleted": False,
    "to_PurgInfoRecdOrgPlantData": {"results": [{
        "PurchasingOrganization": "1000", "NetPriceAmount": "100.00", "Currency": "EUR",
        "MinimumPurchaseOrderQuantity": "1", "MaterialPlannedDeliveryDurn": "5"}]},
}
BASE_ROUTES = {
    "A_Product": [PRODUCT_ROW],
    "A_PurchasingInfoRecord": [INFO_ROW],
    "A_ProductValuation": [{"Product": "MAT-1", "MovingAveragePrice": "90",
                            "Currency": "EUR", "PriceUnitQty": "1"}],
    "A_Supplier": [{"Supplier": "V-1", "SupplierName": "Test Tedarikci"}],
}


# --- 1. PR hesap atamasi ----------------------------------------------------
def test_wbs_hesap_atamasi_alt_entitye_yazilir(settings_factory, tmp_path):
    """WBS kalemin uzerine degil, `_PurchaseReqnAcctAssgmt` icine gider.

    Eski surum `WBSElement` alanini dogrudan kaleme yaziyordu; gercek sistemde
    bu ya 400 doner ya da alan yok sayilip hesap atamasi OLMAYAN bir talep
    olusur - ikincisi sessiz ve daha tehlikelidir.
    """
    backend, _ = build(settings_factory, tmp_path, routes=BASE_ROUTES)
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
    backend, fake = build(
        settings_factory, tmp_path, routes=BASE_ROUTES,
        create={"PurchaseRequisition": "10000001"},
        not_found=("api_purchaserequisition_2",),
    )
    draft = backend.prepare_purchase_requisition(
        [
            PurchaseRequisitionItem(
                material_id="MAT-1", quantity=2, wbs_element="P-1",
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


class MetaS4(FakeS4):
    """Belirtilen EDMX'i dondurup gerisini FakeS4 gibi davranan sahte sistem."""

    edmx = ""

    def _metadata(self) -> str:
        return self.edmx or super()._metadata()


def _build_with_metadata(settings_factory, tmp_path, edmx):
    import robotics_agent.sap.odata as mod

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
    fake = MetaS4(BASE_ROUTES)
    fake.edmx = edmx
    client = httpx.Client(base_url=BASE, transport=httpx.MockTransport(fake.handler))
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
