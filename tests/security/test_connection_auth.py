"""SAP baglanti kimlik dogrulama katmani.

`adapters/sap/destination.py` uretimdeki kimlik dogrulamanin tamamini tasir -
OAuth2 client credentials, BTP Destination cozumlemesi, principal propagation -
ve kapsami **%31** idi. Token suresi dolunca ne oldugu, yenilemenin gercekten
calisip calismadigi, secret'larin sizip sizmadigi hic dogrulanmamisti.

Sahte olan tek sey ag.
"""

from __future__ import annotations

import httpx
import pytest

from robotics_agent.adapters.sap import SAPError
from robotics_agent.adapters.sap.destination import (
    DestinationResolver,
    OAuth2TokenProvider,
)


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
        client_id="cid", client_secret="csec",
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
            {"URL": "https://s4.internal:44300/", "ProxyType": "OnPremise",
             "Authentication": "OAuth2SAMLBearerAssertion"},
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
