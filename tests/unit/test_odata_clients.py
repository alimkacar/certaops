"""OData V2/V4 istemci protokol ve hata-isleme testleri.

Gercek ag kullanilmaz: `httpx.MockTransport` ile ETag, If-Match, nextLink
sayfalamasi, $batch, CSRF yenileme, Retry-After ve host allowlist davranisi
dogrulanir.
"""

from __future__ import annotations

import httpx
import pytest

from robotics_agent.adapters.sap import (
    HostNotAllowed,
    ODataHttpCore,
    ODataV4Client,
    SAPError,
    parse_sap_error,
)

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
        client=httpx.Client(base_url="https://s4.firma.test", transport=httpx.MockTransport(handler)),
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
        client=httpx.Client(base_url="https://s4.firma.test", transport=httpx.MockTransport(handler)),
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
                "requests": [
                    {"id": "1", "method": "PATCH", "url": "Items('1')", "body": {"x": 1}}
                ]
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
        client=httpx.Client(base_url="https://evil.example", transport=httpx.MockTransport(handler)),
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
