"""Devre kesici ve baglanti kimligi."""

from __future__ import annotations

import httpx
import pytest

from certaops.adapters.sap import CircuitBreaker, CircuitOpen, ODataHttpCore
from certaops.adapters.sap.destination import (
    DestinationResolver,
    OAuth2TokenProvider,
)
from certaops.adapters.sap.errors import SAPError


class FakeClock:
    """Testin ilerlettigi monotonic saat."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def make_breaker(clock: FakeClock, *, threshold: int = 3, reset: float = 30.0) -> CircuitBreaker:
    return CircuitBreaker(name="S4Q", failure_threshold=threshold, reset_seconds=reset, clock=clock)


def make_core(breaker: CircuitBreaker, handler) -> ODataHttpCore:
    transport = httpx.MockTransport(handler)
    client = httpx.Client(transport=transport, base_url="https://s4hana.example")
    return ODataHttpCore(
        client=client,
        odata_version="v4",
        allowed_hosts=("s4hana.example",),
        max_retries=1,
        csrf_enabled=False,
        read_only=False,
        breaker=breaker,
        sleep=lambda _s: None,
    )


# --- Birim davranisi --------------------------------------------------------


def test_breaker_opens_after_threshold():
    clock = FakeClock()
    breaker = make_breaker(clock, threshold=3)

    for _ in range(2):
        breaker.allow()
        breaker.record_failure()
    assert breaker.state == "closed", "esik altinda devre kapali kalmali"

    breaker.allow()
    breaker.record_failure()
    assert breaker.state == "open"

    with pytest.raises(CircuitOpen) as exc:
        breaker.allow()
    assert exc.value.request_sent is False
    assert exc.value.code == "CIRCUIT_OPEN"


# --- HTTP cekirdegiyle entegrasyon ------------------------------------------


def test_write_is_blocked_before_request_leaves():
    """Devre acikken yazma istegi gonderilmez; mutabakat gerekmez."""
    clock = FakeClock()
    breaker = make_breaker(clock, threshold=1)
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.method)
        return httpx.Response(503, json={"error": {"message": {"value": "kapali"}}})

    core = make_core(breaker, handler)
    with pytest.raises(SAPError):
        core.request("GET", "/svc/Entity")
    assert breaker.state == "open"

    with pytest.raises(CircuitOpen) as exc:
        core.request("POST", "/svc/Entity", json_body={"a": 1})

    assert "POST" not in seen, "yazma istegi devre acikken cikmamali"
    assert exc.value.request_sent is False


class FakeIdP:
    """Token endpoint'i taklit eder; cagri sayar."""

    def __init__(self, expires_in: int = 3600, status: int = 200, payload=None) -> None:
        self.calls: list[httpx.Request] = []
        self.expires_in = expires_in
        self.status = status
        self.payload = payload
        self.token_seq = 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        if self.status != 200:
            return httpx.Response(self.status, json={"error": "invalid_client"})
        if self.payload is not None:
            return httpx.Response(200, json=self.payload)
        self.token_seq += 1
        return httpx.Response(
            200,
            json={"access_token": f"tok-{self.token_seq}", "expires_in": self.expires_in},
        )


def _provider(idp: FakeIdP, **kw) -> OAuth2TokenProvider:
    return OAuth2TokenProvider(
        token_url="https://idp.test/oauth/token",
        client_id="cid",
        client_secret="csec",
        client=httpx.Client(transport=httpx.MockTransport(idp.handler)),
        **kw,
    )


# ---------------------------------------------------------------------------
# OAuth2 token yasam dongusu
# ---------------------------------------------------------------------------


def test_token_saglayici_hata_mesajinda_secret_sizdirmaz():
    """Hata metni log/audit'e gider; client_secret oraya gitmemeli."""
    provider = _provider(FakeIdP(status=500))
    with pytest.raises(SAPError) as exc:
        provider()
    metin = str(exc.value) + str(getattr(exc.value, "detail", ""))
    assert "csec" not in metin
    assert "cid" not in metin


# ---------------------------------------------------------------------------
# BTP Destination cozumlemesi
# ---------------------------------------------------------------------------
def _destination_response(config: dict, auth_tokens=None) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "destinationConfiguration": config,
            "authTokens": auth_tokens or [],
        },
    )


def test_destination_url_ve_proxy_tipini_cozer():
    idp = FakeIdP()
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return _destination_response(
            {
                "URL": "https://s4.internal:44300/",
                "ProxyType": "OnPremise",
                "Authentication": "OAuth2SAMLBearerAssertion",
            },
            [{"type": "Bearer", "value": "dest-token"}],
        )

    resolver = DestinationResolver(
        service_url="https://dest.test/",
        token_provider=_provider(idp),
        client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    connection = resolver.resolve("S4-PRD")

    assert connection.base_url == "https://s4.internal:44300"
    assert connection.proxy_type == "OnPremise"
    assert captured[0].headers["Authorization"].startswith("Bearer tok-")
