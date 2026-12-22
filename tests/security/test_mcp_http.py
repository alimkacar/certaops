"""MCP Streamable HTTP cephesinin guvenlik davranisi.

Gercek bir uvicorn sunucusu loopback'te ephemeral portta acilir: Host/Origin
kontrolu, govde siniri ve paralel kullanicilar ancak boyle gercekci sinanir.
"""

from __future__ import annotations

import contextlib
import json
import logging
import socket
import threading
import time
from types import SimpleNamespace

import pytest

pytest.importorskip("mcp_types", reason="MCP SDK v2 gerekli: pip install -e '.[mcp]'")

import anyio  # noqa: E402
import httpx  # noqa: E402
import httpx2  # noqa: E402
import uvicorn  # noqa: E402
from mcp import Client  # noqa: E402
from mcp.client.streamable_http import streamable_http_client  # noqa: E402

from certaops import mcp_http, mcp_server  # noqa: E402
from robotics_agent.channels.auth import hash_token  # noqa: E402
from robotics_agent.config import get_settings  # noqa: E402
from robotics_agent.contracts import Evidence  # noqa: E402
from robotics_agent.tools import load_all_tools  # noqa: E402

VIEWER_TOKEN = "viewer-token-7f3a9c"
BUYER_TOKEN = "buyer-token-b21e44"
BAD_TOKEN = "bilinmeyen-token-000"

PING = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-11-25",
        "capabilities": {},
        "clientInfo": {"name": "t", "version": "1"},
    },
}
ACCEPT = {"Accept": "application/json, text/event-stream"}


def bearer(token: str) -> dict[str, str]:
    return {**ACCEPT, "Authorization": f"Bearer {token}"}


@pytest.fixture
def env(monkeypatch, tmp_path):
    principals = tmp_path / "principals.json"
    principals.write_text(
        json.dumps(
            {
                "principals": [
                    {
                        "token_sha256": hash_token(VIEWER_TOKEN),
                        "subject": "viewer@firma.test",
                        "roles": ["VIEWER"],
                    },
                    {
                        "token_sha256": hash_token(BUYER_TOKEN),
                        "subject": "buyer@firma.test",
                        "roles": ["PURCHASER"],
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    for key, value in {
        "APP_ENV": "development",
        "SAP_BACKEND": "mock",
        "MODEL_PROVIDER": "fake",
        "AGENT_STATE_DIR": str(tmp_path / "state"),
        "AGENT_SESSION_BACKEND": "sqlite",
        "AGENT_AUTH_MODE": "static_token",
        "AGENT_PRINCIPALS_FILE": str(principals),
        "AGENT_DISABLED_TOOLS": "",
        "AGENT_RATE_LIMIT": "100",
        "AGENT_MAX_REQUEST_BYTES": "65536",
        "AGENT_TRUST_FORWARDED_FOR": "false",
        "AGENT_OIDC_ISSUER": "",
        "AGENT_OIDC_AUDIENCE": "",
        "AGENT_OIDC_JWKS_URL": "",
    }.items():
        monkeypatch.setenv(key, value)
    for key in (
        "CERTAOPS_MCP_ALLOW_WRITE",
        "CERTAOPS_MCP_PUBLIC_URL",
        "CERTAOPS_MCP_ALLOWED_HOSTS",
        "CERTAOPS_MCP_ALLOWED_ORIGINS",
    ):
        monkeypatch.delenv(key, raising=False)
    # Sabit pencere: test dakika sinirina denk gelirse sayaclar sifirlanmasin.
    clock = SimpleNamespace(time=lambda: 1_800_000_010.0, monotonic=time.monotonic)
    monkeypatch.setattr("robotics_agent.channels.auth.time", clock)
    load_all_tools()
    yield monkeypatch
    get_settings(reload=True)


def load():
    settings = get_settings(reload=True)
    settings.ensure_dirs()
    return settings


@contextlib.contextmanager
def running(settings=None, **kwargs):
    settings = settings or load()
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    app = mcp_http.build_http_app(settings, host="127.0.0.1", port=port, **kwargs)
    # Uretimdeki uvicorn ayarlari (proxy basligi davranisi dahil) sinanir.
    server = uvicorn.Server(mcp_http.uvicorn_config(app))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 15
        while not server.started:
            assert thread.is_alive() and time.monotonic() < deadline, "sunucu baslamadi"
            time.sleep(0.02)
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(15)
        sock.close()


def post(base, headers=None, body=PING, **kwargs):
    return httpx.post(f"{base}/mcp", json=body, headers=headers or ACCEPT, **kwargs)


@contextlib.asynccontextmanager
async def mcp_client(base, token=None, mode="auto"):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    async with (
        httpx2.AsyncClient(headers=headers, timeout=30) as http,
        Client(streamable_http_client(f"{base}/mcp", http_client=http), mode=mode) as client,
    ):
        yield client


# --- baslatma kapilari ------------------------------------------------------
def test_kimliksiz_mod_acik_bayrak_olmadan_baslamaz(env):
    env.setenv("AGENT_AUTH_MODE", "none")

    with pytest.raises(mcp_http.ConfigError, match="allow-unauthenticated-loopback"):
        mcp_http.build_http_app(load(), host="127.0.0.1", port=8765)


def test_kimliksiz_mod_bayrakla_bile_loopback_disinda_baslamaz(env):
    env.setenv("AGENT_AUTH_MODE", "none")

    with pytest.raises(mcp_http.ConfigError, match="loopback"):
        mcp_http.build_http_app(
            load(), host="0.0.0.0", port=8765, allow_unauthenticated_loopback=True
        )


def test_kimliksiz_modda_loopback_disi_host_allowlisti_reddedilir(env):
    env.setenv("AGENT_AUTH_MODE", "none")
    env.setenv("CERTAOPS_MCP_ALLOWED_HOSTS", "mcp.firma.test")

    with pytest.raises(mcp_http.ConfigError, match="loopback"):
        mcp_http.build_http_app(
            load(), host="127.0.0.1", port=8765, allow_unauthenticated_loopback=True
        )


def test_oidc_audience_bossa_baslamaz(env):
    env.setenv("AGENT_AUTH_MODE", "oidc")
    env.setenv("AGENT_OIDC_ISSUER", "https://idp.firma.test")
    env.setenv("AGENT_OIDC_JWKS_URL", "https://idp.firma.test/jwks")

    with pytest.raises(mcp_http.ConfigError, match="AGENT_OIDC_AUDIENCE"):
        mcp_http.build_http_app(load(), host="127.0.0.1", port=8765)


@pytest.mark.parametrize("public_url", [None, "http://mcp.firma.test/mcp"])
def test_disa_acik_baglanti_https_public_url_ister(env, public_url):
    if public_url:
        env.setenv("CERTAOPS_MCP_PUBLIC_URL", public_url)

    with pytest.raises(mcp_http.ConfigError, match="CERTAOPS_MCP_PUBLIC_URL"):
        mcp_http.build_http_app(load(), host="0.0.0.0", port=8765)


def test_cli_guvensiz_yapilandirmada_2_ile_cikar(env, capsys):
    env.setenv("AGENT_AUTH_MODE", "none")
    load()

    assert mcp_server.main(["--transport", "http"]) == 2
    assert "allow-unauthenticated-loopback" in capsys.readouterr().err


# --- kimlik -----------------------------------------------------------------
@pytest.mark.parametrize(
    "headers", [ACCEPT, bearer(BAD_TOKEN), {**ACCEPT, "Authorization": "Basic Zm9v"}]
)
def test_yetkisiz_istek_401_ve_www_authenticate(env, headers):
    with running() as base:
        response = post(base, headers)

    assert response.status_code == 401
    assert response.headers["www-authenticate"].startswith("Bearer")
    assert BAD_TOKEN not in response.text


def test_static_token_modunda_oauth_metadata_ilan_edilmez(env):
    with running() as base:
        challenge = post(base).headers["www-authenticate"]
        metadata = httpx.get(f"{base}/.well-known/oauth-protected-resource/mcp")

    assert "resource_metadata" not in challenge
    assert metadata.status_code == 404


def _oidc(env, monkeypatch):
    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    env.setenv("AGENT_AUTH_MODE", "oidc")
    env.setenv("AGENT_OIDC_ISSUER", "https://idp.firma.test")
    env.setenv("AGENT_OIDC_JWKS_URL", "https://idp.firma.test/jwks")
    env.setenv("AGENT_OIDC_AUDIENCE", "certaops-mcp")
    env.setenv("CERTAOPS_MCP_PUBLIC_URL", "https://mcp.firma.test/mcp")
    monkeypatch.setattr(
        jwt.PyJWKClient,
        "get_signing_key_from_jwt",
        lambda self, token: SimpleNamespace(key=key.public_key()),
    )

    def token(audience):
        claims = {
            "iss": "https://idp.firma.test",
            "aud": audience,
            "exp": int(time.time()) + 300,
            "sub": "oidc@firma.test",
            "groups": ["VIEWER"],
        }
        return jwt.encode(claims, key, algorithm="RS256")

    return token


def test_oidc_rfc9728_metadata_ve_audience_zorunlulugu(env, monkeypatch):
    token = _oidc(env, monkeypatch)
    with running() as base:
        challenge = post(base)
        metadata = httpx.get(f"{base}/.well-known/oauth-protected-resource/mcp")
        wrong = post(base, bearer(token("baska-servis")))
        right = post(base, bearer(token("certaops-mcp")))

    assert challenge.status_code == 401
    assert (
        'resource_metadata="https://mcp.firma.test/.well-known/oauth-protected-resource/mcp"'
        in challenge.headers["www-authenticate"]
    )
    body = metadata.json()
    assert body["resource"] == "https://mcp.firma.test/mcp"
    assert body["authorization_servers"] == ["https://idp.firma.test"]
    assert wrong.status_code == 401
    assert "audience" not in wrong.text.lower(), "JWT hata ayrintisi sizmamali"
    assert right.status_code == 200


def test_token_loglanmaz_ve_alt_katmana_tasinmaz(env, caplog, monkeypatch):
    seen_headers = []
    from certaops import mcp_app

    original = mcp_app.build_server

    def spying(*args, actor_for, **kwargs):
        def spy(ctx):
            seen_headers.append(dict(ctx.request.headers))
            return actor_for(ctx)

        return original(*args, actor_for=spy, **kwargs)

    monkeypatch.setattr("certaops.mcp_app.build_server", spying)
    caplog.set_level(logging.DEBUG)

    with running() as base:

        async def scenario():
            async with mcp_client(base, BUYER_TOKEN) as client:
                await client.call_tool("sap_connection_health", {})

        anyio.run(scenario)

    assert seen_headers
    assert all("authorization" not in h for h in seen_headers)
    assert BUYER_TOKEN not in caplog.text


# --- ag sinirlari -----------------------------------------------------------
@pytest.mark.parametrize(
    "extra, status",
    [({"Host": "evil.example"}, 421), ({"Origin": "https://evil.example"}, 403)],
)
def test_host_ve_origin_allowlisti(env, extra, status):
    with running() as base:
        response = post(base, {**bearer(BUYER_TOKEN), **extra})
        ok = post(base, {**bearer(BUYER_TOKEN), "Origin": "http://localhost:3000"})

    assert response.status_code == status
    assert ok.status_code == 200


def test_yapilandirilan_host_ve_origin_kabul_edilir(env):
    env.setenv("CERTAOPS_MCP_ALLOWED_HOSTS", "mcp.firma.test")
    env.setenv("CERTAOPS_MCP_ALLOWED_ORIGINS", "https://app.firma.test")
    with running() as base:
        response = post(
            base,
            {**bearer(BUYER_TOKEN), "Host": "mcp.firma.test", "Origin": "https://app.firma.test"},
        )

    assert response.status_code == 200


def test_govde_siniri_413(env):
    env.setenv("AGENT_MAX_REQUEST_BYTES", "2048")
    with running() as base:
        big = {**PING, "params": {**PING["params"], "pad": "x" * 4096}}
        response = post(base, bearer(BUYER_TOKEN), body=big)
        chunked = httpx.post(
            f"{base}/mcp",
            content=iter([b"x" * 4096]),
            headers={**bearer(BUYER_TOKEN), "Content-Type": "application/json"},
        )

    assert response.status_code == 413
    assert chunked.status_code == 413


def test_actor_bazli_rate_limit(env):
    env.setenv("AGENT_RATE_LIMIT", "3")
    with running() as base:
        statuses = [post(base, bearer(BUYER_TOKEN)).status_code for _ in range(4)]
        limited = post(base, bearer(BUYER_TOKEN))
        other = post(base, bearer(VIEWER_TOKEN))

    assert statuses == [200, 200, 200, 429]
    assert int(limited.headers["retry-after"]) >= 1
    assert other.status_code == 200


def test_kaba_kuvvet_kilidi_dogrulamadan_once_uygulanir(env, monkeypatch):
    """Kilitli IP'den gelen GECERLI token da 429 alir; aksi halde limit bosunadir."""
    env.setenv("AGENT_RATE_LIMIT", "15")  # basarisiz deneme limiti: 5
    from robotics_agent.channels.auth import Authenticator

    resolved = []
    original = Authenticator.resolve
    monkeypatch.setattr(
        Authenticator, "resolve", lambda self, h: resolved.append(1) or original(self, h)
    )
    with running() as base:
        # Gecerli istekler ve belirtecsiz kesif istekleri kovayi artirmaz.
        assert all(post(base, bearer(BUYER_TOKEN)).status_code == 200 for _ in range(7))
        assert all(post(base).status_code == 401 for _ in range(7))
        assert [post(base, bearer(f"{BAD_TOKEN}-{i}")).status_code for i in range(5)] == [401] * 5
        before = len(resolved)
        locked_bad = post(base, bearer(BAD_TOKEN))
        locked_good = post(base, bearer(BUYER_TOKEN))
        # Sahte X-Forwarded-For kilidi atlatamaz (guvenilir proxy yok).
        spoofed = post(base, {**bearer(BUYER_TOKEN), "X-Forwarded-For": "203.0.113.9"})

    assert locked_bad.status_code == locked_good.status_code == spoofed.status_code == 429
    assert int(locked_good.headers["retry-after"]) >= 1
    assert len(resolved) == before, "kilitliyken token dogrulanmamali"


def test_guvenilir_proxy_arkasinda_kova_proxynin_ekledigi_adrese_gore(env):
    env.setenv("AGENT_RATE_LIMIT", "15")
    env.setenv("AGENT_TRUST_FORWARDED_FOR", "true")

    def via(ip, token):
        # Sol taraf istemcinin uydurdugu, en sag proxy'nin ekledigi adres.
        return {**bearer(token), "X-Forwarded-For": f"1.2.3.4, {ip}"}

    with running() as base:
        for i in range(5):
            post(base, via("198.51.100.7", f"{BAD_TOKEN}-{i}"))
        attacker = post(base, via("198.51.100.7", BUYER_TOKEN))
        neighbour = post(base, via("198.51.100.8", BUYER_TOKEN))

    assert attacker.status_code == 429
    assert neighbour.status_code == 200


# --- yetki ------------------------------------------------------------------
@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_listeleme_ve_cagri_istek_actorune_gore_suzulur(env, mode):
    with running() as base:

        async def scenario(token):
            async with mcp_client(base, token, mode) as client:
                names = {t.name for t in (await client.list_tools()).tools}
                denied = await client.call_tool("sap_pr_prepare", {"items": []})
                return names, denied

        viewer_names, _ = anyio.run(scenario, VIEWER_TOKEN)
        buyer_names, _ = anyio.run(scenario, BUYER_TOKEN)

    assert "sap_pr_prepare" in buyer_names
    assert "sap_pr_prepare" not in viewer_names


def test_paralel_iki_kullanici_birbirinin_kimligini_gormez(env, monkeypatch):
    settings = load()
    original = mcp_server.run_isolated_tool
    barrier = threading.Barrier(2, timeout=15)
    seen: list[tuple[str, str]] = []

    def overlapping(settings_, actor, name, arguments, **kwargs):
        # Iki istek ayni anda icerideyken devam et: paylasilan actor burada patlar.
        barrier.wait()
        seen.append((actor.subject, arguments["evidence_id"]))
        return original(settings_, actor, name, arguments, **kwargs)

    monkeypatch.setattr("certaops.mcp_server.run_isolated_tool", overlapping)

    def stored(subject, roles):
        from robotics_agent.contracts import ActorContext

        actor = ActorContext(subject=subject, tenant=settings.sap.tenant, roles=roles)
        ctx = mcp_server.build_context(settings, actor)
        return ctx.store_evidence(
            {"owner": subject.split("@")[0]}, tool="t", evidence=Evidence(source_system="T", source_api="t")
        )

    ids = {
        VIEWER_TOKEN: stored("viewer@firma.test", ("VIEWER",)),
        BUYER_TOKEN: stored("buyer@firma.test", ("PURCHASER",)),
    }
    results: dict[str, str] = {}

    with running(settings) as base:

        async def read_own(token):
            async with mcp_client(base, token) as client:
                for _ in range(3):
                    read = await client.read_resource(f"certaops://evidence/{ids[token]}")
                    results[token] = json.loads(read.contents[0].text)["payload"]["owner"]

        async def scenario():
            async with anyio.create_task_group() as tg:
                tg.start_soon(read_own, VIEWER_TOKEN)
                tg.start_soon(read_own, BUYER_TOKEN)

        anyio.run(scenario)

    assert results == {VIEWER_TOKEN: "viewer", BUYER_TOKEN: "buyer"}
    assert len(seen) == 6
    assert set(seen) == {
        ("viewer@firma.test", ids[VIEWER_TOKEN]),
        ("buyer@firma.test", ids[BUYER_TOKEN]),
    }


def test_httpde_yazma_bayrakla_bile_kapali(env):
    env.setenv("CERTAOPS_MCP_ALLOW_WRITE", "1")
    env.setenv("SAP_READ_ONLY", "false")
    with running() as base:

        async def scenario():
            async with mcp_client(base, BUYER_TOKEN) as client:
                names = {t.name for t in (await client.list_tools()).tools}
                result = await client.call_tool(
                    "sap_pr_submit",
                    {"items": [{"material_id": "X", "quantity": 1}], "idempotency_key": "k:v1"},
                )
                return names, result

        names, result = anyio.run(scenario)

    assert "sap_pr_submit" not in names and "sap_generate_report" not in names
    assert result.is_error
    assert result.structured_content["denial_code"] == "WRITE_DISABLED_ON_MCP"


def test_kimliksiz_loopback_bayrakla_calisir(env):
    env.setenv("AGENT_AUTH_MODE", "none")
    with running(allow_unauthenticated_loopback=True) as base:

        async def scenario():
            async with mcp_client(base) as client:
                return (await client.list_tools()).tools

        assert anyio.run(scenario)
        assert post(base, {**ACCEPT, "Host": "evil.example"}).status_code == 421
