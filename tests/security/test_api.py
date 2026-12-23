"""REST kimlik dogrulama, kilit, oturum sahipligi ve akis."""

from __future__ import annotations

import asyncio
import importlib
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from certaops.channels import auth as auth_mod
from certaops.channels.auth import (
    hash_token,
)
from certaops.privacy import sanitize_for_client
from certaops.providers import ModelResponse

TOKENS = {
    "purchaser": "tok-purchaser-secret",
    "approver": "tok-approver-secret",
    "viewer": "tok-viewer-secret",
    "auditor": "tok-auditor-secret",
}


@pytest.fixture
def principals_file(tmp_path):
    path = tmp_path / "principals.json"
    path.write_text(
        json.dumps(
            {
                "principals": [
                    {
                        "token_sha256": hash_token(TOKENS["purchaser"]),
                        "subject": "ali@firma.test",
                        "tenant": "100",
                        "roles": ["PURCHASER"],
                        "plants": ["1100"],
                        "purchasing_orgs": ["1000"],
                    },
                    {
                        "token_sha256": hash_token(TOKENS["approver"]),
                        "subject": "mehmet@firma.test",
                        "tenant": "100",
                        "roles": ["APPROVER"],
                        "plants": ["1100"],
                    },
                    {
                        "token_sha256": hash_token(TOKENS["viewer"]),
                        "subject": "okur@firma.test",
                        "tenant": "100",
                        "roles": ["VIEWER"],
                        "plants": ["2200"],
                    },
                    {
                        "token_sha256": hash_token(TOKENS["auditor"]),
                        "subject": "denetci@firma.test",
                        "tenant": "100",
                        "roles": ["AUDITOR"],
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    return path


@pytest.fixture
def client(tmp_path, principals_file, monkeypatch):
    """Kimlik dogrulamasi acik bir API istemcisi."""
    monkeypatch.setenv("AGENT_AUTH_MODE", "static_token")
    monkeypatch.setenv("AGENT_PRINCIPALS_FILE", str(principals_file))
    monkeypatch.setenv("AGENT_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("OUTPUT_DIR", str(tmp_path / "out"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-used")
    monkeypatch.setenv("SAP_BACKEND", "mock")
    monkeypatch.setenv("SAP_ALLOWED_HOSTS", "s4.firma.test")
    monkeypatch.setenv("AGENT_SESSION_BACKEND", "sqlite")
    # Gizlilik ve risk kapilari da guvenli uretim degerleriyle yapilandirilmis
    # olmali; aksi halde posture "degraded" doner.
    monkeypatch.setenv("AGENT_DLP_MODE", "enforce")
    monkeypatch.setenv("AGENT_RISK_SCORING_MODE", "enforce")
    monkeypatch.setenv("AGENT_PSEUDONYMIZATION_KEY_ID", "kms://test-pseudonym-v1")
    monkeypatch.setenv("AGENT_KMS_KEY_ID", "kms://test-data-key-v1")
    monkeypatch.setenv("AGENT_D3_CACHE_ENABLED", "false")

    import certaops.config as config_module

    config_module._settings = None  # noqa: SLF001 - test icin singleton sifirlama
    api = importlib.reload(importlib.import_module("certaops.channels.api"))
    return TestClient(api.app)


def auth(role: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKENS[role]}"}


# --- Kimlik dogrulama ------------------------------------------------------
def test_request_without_token_is_rejected(client):
    assert client.get("/tools").status_code == 401


def test_valid_token_resolves_actor(client):
    body = client.get("/tools", headers=auth("purchaser")).json()
    assert body["actor"]["subject"] == "ali@firma.test"
    assert body["actor"]["auth_method"] == "static_token"
    assert "1100" in body["actor"]["org_scope"]["plants"]


def test_health_is_reachable_without_token_but_says_nothing(client):
    """Canlilik probe'u token tasiyamaz; ama duruş dokumu de herkese acilamaz.

    Onceki hali kimliksiz cagirana auth modunu, kapatilmis tool listesini, DLP
    modunu, saklama politikasini ve audit zincir durumunu veriyordu. Bunlarin
    toplami saldirgana, hicbir sey denemeden once HANGI KONTROLLERIN KAPALI
    oldugunu soyler.
    """
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body == {"status": "ok"}, f"kimliksiz /health fazla bilgi verdi: {body}"


# --- Yetkilendirme ---------------------------------------------------------
def test_tool_visibility_depends_on_role(client):
    purchaser = client.get("/tools", headers=auth("purchaser")).json()
    viewer = client.get("/tools", headers=auth("viewer")).json()
    assert purchaser["visible_to_actor"] > viewer["visible_to_actor"]
    viewer_tools = {t["tool"] for t in viewer["tools"]}
    # Yazma tool'u okuyucuya hic gorunmez (token + saldiri yuzeyi).
    assert "sap_pr_submit" not in viewer_tools
    assert "sap_pr_prepare" not in viewer_tools


def test_approver_can_grant_and_record_is_retrievable(client):
    response = client.post(
        "/approvals",
        headers=auth("approver"),
        json={
            "tool": "sap_pr_submit",
            "payload": {"items": [{"material_id": "X", "quantity": 1}]},
            "requested_by": "ali@firma.test",
            "max_value": 5000,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["approval_id"].startswith("apr_")
    assert body["payload_sha256"]
    fetched = client.get(f"/approvals/{body['approval_id']}", headers=auth("approver")).json()
    assert fetched["tool"] == "sap_pr_submit"
    assert fetched["consumed"] is False


def test_self_approval_is_blocked(client):
    response = client.post(
        "/approvals",
        headers=auth("approver"),
        json={
            "tool": "sap_pr_submit",
            "payload": {"items": []},
            "requested_by": "mehmet@firma.test",
        },
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "SOD_VIOLATION"


def test_chunked_oversized_body_is_rejected_by_middleware(client, monkeypatch):
    import certaops.channels.api as api

    original_limit = api._settings.security.max_request_bytes
    object.__setattr__(api._settings.security, "max_request_bytes", 32)
    try:
        response = client.post(
            "/chat",
            headers={**auth("purchaser"), "Transfer-Encoding": "chunked"},
            content=iter([b'{"message":"', b"x" * 64, b'"}']),
        )
    finally:
        object.__setattr__(api._settings.security, "max_request_bytes", original_limit)

    assert response.status_code == 413
    assert response.json()["code"] == "REQUEST_TOO_LARGE"


# --- Oturum sahipligi ve kullanici izolasyonu ------------------------------


def test_other_users_session_id_cannot_be_claimed(client, monkeypatch):
    """Baskasinin session ID'siyle sohbet baslatmak 403 doner, kayit acmaz."""
    import certaops.channels.api as api_module

    # Kullanici A icin bir oturum olustur.
    from certaops.contracts import ActorContext

    owner = ActorContext(subject="ali@firma.test", tenant="100", roles=("PURCHASER",))
    record = api_module._session_store.create(actor=owner)  # noqa: SLF001

    response = client.post(
        "/chat",
        headers=auth("viewer"),
        json={"message": "merhaba", "session_id": record.session_id},
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "SESSION_NOT_OWNED"


def test_parallel_api_turn_is_rejected_before_model_or_tool(client, monkeypatch):
    import certaops.channels.api as api_module

    actor = api_module._auth().resolve(  # noqa: SLF001
        f"Bearer {TOKENS['purchaser']}"
    )
    record = api_module._session_store.create(actor=actor)  # noqa: SLF001
    entered = Event()
    release = Event()

    class BlockingRuntime:
        call_count = 0

        def __init__(self, *args, **kwargs):
            self.messages = []
            self.active_packs = ["bootstrap"]

        def chat(self, message):
            type(self).call_count += 1
            entered.set()
            assert release.wait(timeout=5)
            self.messages.extend(
                [
                    {"role": "user", "content": message},
                    {"role": "assistant", "content": "tamam"},
                ]
            )
            return SimpleNamespace(
                text="tamam",
                tool_calls=[],
                iterations=1,
                input_tokens=1,
                output_tokens=1,
                direct_answer=False,
                direct_answer_reason="",
                model_calls=1,
                active_packs=list(self.active_packs),
                active_agents=[],
                agent_trace=[],
                policy_denials=0,
                needs_review=False,
                correlation_id="corr-blocking",
                artifacts=[],
            )

        def close(self):
            return None

    monkeypatch.setattr(api_module, "SAPAgentRuntime", BlockingRuntime)
    payload = {"message": "ilk", "session_id": record.session_id}
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(client.post, "/chat", headers=auth("purchaser"), json=payload)
        assert entered.wait(timeout=5)
        second = client.post(
            "/chat",
            headers=auth("purchaser"),
            json={"message": "ikinci", "session_id": record.session_id},
        )
        assert second.status_code == 409
        assert second.json()["detail"]["code"] == "SESSION_BUSY"
        assert BlockingRuntime.call_count == 1
        release.set()
        first = future.result(timeout=5)

    assert first.status_code == 200
    assert BlockingRuntime.call_count == 1


pytest.importorskip("fastapi")


TOKENS_api = {"buyer": "tok-buyer", "approver": "tok-approver", "outsider": "tok-outsider"}
_PRINCIPALS = [
    ("buyer", "buyer@firma.test", "PURCHASER", ["1010"]),
    ("approver", "onay@firma.test", "APPROVER", ["1010"]),
    ("outsider", "baska-tesis@firma.test", "APPROVER", ["9999"]),
]


def auth_api(who: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKENS_api[who]}"}


@pytest.fixture
def load_api(tmp_path, monkeypatch):
    """Verilen ortam degiskenleriyle API modulunu yeniden yukler."""
    principals = tmp_path / "principals.json"
    principals.write_text(
        json.dumps(
            {
                "principals": [
                    {
                        "token_sha256": hash_token(TOKENS_api[key]),
                        "subject": subject,
                        "tenant": "100",
                        "roles": [role],
                        "company_codes": ["1000"],
                        "plants": plants,
                        "purchasing_orgs": ["1000"],
                    }
                    for key, subject, role, plants in _PRINCIPALS
                ]
            }
        ),
        encoding="utf-8",
    )
    import certaops.config as config_module

    def _load(**overrides: str):
        values = {
            "APP_ENV": "development",
            "AGENT_AUTH_MODE": "static_token",
            "AGENT_PRINCIPALS_FILE": str(principals),
            "AGENT_STATE_DIR": str(tmp_path / "state"),
            "AGENT_CONFIG_DIR": str(tmp_path / "cfg"),
            "OUTPUT_DIR": str(tmp_path / "out"),
            "AGENT_SESSION_BACKEND": "sqlite",
            "SAP_BACKEND": "mock",
            "SAP_PLANT": "1010",
            "SAP_COMPANY_CODE": "1000",
            "SAP_PURCH_ORG": "1000",
            "MODEL_PROVIDER": "fake",
            "AGENT_RATE_LIMIT": "30",
            "AGENT_RETENTION_SWEEP_SECONDS": "0",
            "AGENT_UI_ENABLED": "false",
            "AGENT_UI_STREAM": "true",
            "AGENT_APPROVAL_GATEWAY": "local",
            "AGENT_TRUST_FORWARDED_FOR": "false",
            "AGENT_ALLOWED_HOSTS": "",
            "AGENT_DLP_MODE": "enforce",
            **overrides,
        }
        for key, value in values.items():
            monkeypatch.setenv(key, value)
        config_module._settings = None  # noqa: SLF001
        return importlib.reload(importlib.import_module("certaops.channels.api"))

    yield _load
    config_module._settings = None  # noqa: SLF001


@pytest.fixture
def frozen_clock(monkeypatch):
    """Limit penceresi test ortasinda degismesin."""
    monkeypatch.setattr(auth_mod, "time", SimpleNamespace(time=lambda: 1_000_020.0))


def _actor(api, who: str = "buyer"):
    return api._auth().resolve(f"Bearer {TOKENS_api[who]}")  # noqa: SLF001


def _assert_lease_free(api, session_id: str, *, wait_s: float = 0.0) -> None:
    store, actor = api._session_store, _actor(api)  # noqa: SLF001
    deadline = time.monotonic() + wait_s
    while True:
        try:
            lease = store._acquire_turn(session_id, actor=actor)  # noqa: SLF001
            break
        except api.SessionBusy:
            if time.monotonic() >= deadline:
                pytest.fail(f"{session_id}: tur lease'i birakilmamis")
            time.sleep(0.02)
    store._release_turn(lease)  # noqa: SLF001


# --- 1. Onay uc noktasi ----------------------------------------------------
def _approval(requested_by: str = "buyer@firma.test", plant: str = "1010") -> dict:
    return {
        "tool": "sap_pr_submit",
        "payload": {"items": [{"material_id": "X", "quantity": 1, "plant": plant}]},
        "requested_by": requested_by,
    }


def test_approver_outside_plant_cannot_approve(load_api):
    client = TestClient(load_api().app)
    response = client.post("/approvals", headers=auth_api("outsider"), json=_approval())
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "ORG_SCOPE"


@pytest.mark.parametrize("requested_by", ["", "   ", None])
def test_approval_requires_requester(load_api, requested_by):
    client = TestClient(load_api().app)
    body = _approval()
    if requested_by is None:
        del body["requested_by"]
    else:
        body["requested_by"] = requested_by
    response = client.post("/approvals", headers=auth_api("approver"), json=body)
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "REQUESTER_REQUIRED"


# --- 2. Kaba kuvvet kilidi -------------------------------------------------
def _guess(i: int) -> dict[str, str]:
    """Her denemede farkli tahmin: ayni hatali token bir kez sayilir."""
    return {"Authorization": f"Bearer yanlis-tahmin-{i}"}


def test_locked_bucket_rejects_valid_token(load_api, frozen_clock):
    client = TestClient(load_api().app)
    for i in range(10):
        assert client.get("/tools", headers=_guess(i)).status_code == 401
    response = client.get("/tools", headers=auth_api("buyer"))
    assert response.status_code == 429
    assert response.json()["detail"]["code"] == "AUTH_RATE_LIMITED"
    assert int(response.headers["Retry-After"]) > 0


def test_forwarded_for_uses_the_proxy_appended_address(load_api, frozen_clock):
    client = TestClient(load_api(AGENT_TRUST_FORWARDED_FOR="true").app)
    for i in range(10):
        client.get("/tools", headers={**_guess(i), "X-Forwarded-For": f"198.51.100.{i}, 10.0.0.1"})
    same_client = client.get(
        "/tools", headers={**auth_api("buyer"), "X-Forwarded-For": "203.0.113.5, 10.0.0.1"}
    )
    assert same_client.status_code == 429
    other_client = client.get(
        "/tools", headers={**auth_api("buyer"), "X-Forwarded-For": "10.0.0.1, 10.0.0.2"}
    )
    assert other_client.status_code == 200


def test_repeated_stale_token_does_not_lock_the_address(load_api, frozen_clock):
    client = TestClient(load_api().app)
    for _ in range(25):
        assert client.get("/tools", headers=_guess(0)).status_code == 401
    assert client.get("/tools", headers=auth_api("buyer")).status_code == 200


# --- 3. Host dogrulamasi ---------------------------------------------------
@pytest.mark.parametrize(
    "host",
    ["evil.example", "evil.example:8000", "localhost.evil.example", "evil.example@localhost"],
)
def test_unauthenticated_api_rejects_foreign_host(load_api, host):
    client = TestClient(load_api(AGENT_AUTH_MODE="none").app, base_url="http://127.0.0.1")
    response = client.get("/tools", headers={"Host": host})
    assert response.status_code == 421
    assert response.json()["code"] == "HOST_NOT_ALLOWED"


# --- 4. Tur lease'i ve runtime tablosu --------------------------------------
def _boom(*_args, **_kwargs):
    raise RuntimeError("patladi")


@pytest.mark.parametrize("path", ["/chat", "/chat/stream"])
@pytest.mark.parametrize("broken", ["SAPAgentRuntime", "messages_from_dicts"])
def test_setup_failure_releases_the_lease(load_api, monkeypatch, path, broken):
    api = load_api()
    client = TestClient(api.app, raise_server_exceptions=False)
    monkeypatch.setattr(api, broken, _boom)
    response = client.post(
        path, headers=auth_api("buyer"), json={"message": "a", "session_id": "s1"}
    )
    assert response.status_code >= 500
    _assert_lease_free(api, "s1")


# --- 5. Akisli yanit -------------------------------------------------------
class _StreamingProvider:
    name = "scripted"
    model = "scripted-1"

    def __init__(self, pieces, *, gate: threading.Event | None = None) -> None:
        self.pieces = list(pieces)
        self.gate = gate
        self.finished = False

    def generate(self, request, *, on_text=None):
        if request.stream and on_text is not None:
            on_text(self.pieces[0])
            if self.gate is not None:
                self.gate.wait(2)
            for piece in self.pieces[1:]:
                on_text(piece)
        self.finished = True
        return ModelResponse(
            text="".join(self.pieces).strip(), provider=self.name, model=self.model
        )

    def describe(self):
        return {"provider": self.name, "model": self.model}

    def close(self):
        return None


def _use_provider(monkeypatch, provider) -> None:
    monkeypatch.setattr("certaops.runtime.agent.build_provider", lambda *a, **k: provider)


def _start_stream(api, session_id: str = "s1"):
    request = api.ChatRequest(message="merhaba", session_id=session_id)
    return api.chat_stream(request, None, _actor(api))


def _parse(raw: str) -> tuple[str, dict]:
    event, data = raw.strip().split("\n", 1)
    return event.removeprefix("event: "), json.loads(data.removeprefix("data: "))


_LONG = "bu cumle akisin ilk parcasidir ve yeterince uzundur " * 5


def test_stream_sends_text_while_the_model_is_still_producing(load_api, monkeypatch):
    api = load_api()
    gate = threading.Event()
    provider = _StreamingProvider([_LONG, "son."], gate=gate)
    _use_provider(monkeypatch, provider)

    async def scenario():
        body = _start_stream(api).body_iterator
        first = await body.__anext__()
        still_running = not provider.finished
        gate.set()
        return still_running, [first] + [chunk async for chunk in body]

    still_running, chunks = asyncio.run(scenario())
    events = [_parse(c) for c in chunks]
    assert still_running, "ilk parca ancak model bittikten sonra yollandi"
    assert events[0][0] == "text"
    assert events[-1][0] == "done"
    deltas = "".join(d["delta"] for kind, d in events if kind == "text")
    assert deltas.strip() == events[-1][1]["reply"]
    _assert_lease_free(api, "s1")


def test_stream_masks_a_secret_split_across_pieces(load_api, monkeypatch):
    api = load_api()
    pieces = [
        _LONG + "IBAN TR33000610",
        "0519786457841326 ve Bearer eyJhbGciOiJSUzI1",
        "NiIsInR5cCI6 " + _LONG,
    ]
    _use_provider(monkeypatch, _StreamingProvider(pieces))
    client = TestClient(api.app)
    response = client.post("/chat/stream", headers=auth_api("buyer"), json={"message": "merhaba"})
    events = [_parse(c) for c in response.text.split("\n\n") if c]
    deltas = "".join(d["delta"] for kind, d in events if kind == "text")
    expected = sanitize_for_client("".join(pieces), actor=_actor(api), settings=api._settings)  # noqa: SLF001
    assert deltas == expected
    assert "0519786457841326" not in response.text
    assert "eyJhbGciOiJSUzI1NiIsInR5cCI6" not in response.text


@pytest.mark.parametrize("read_first", [False, True])
def test_abandoned_stream_releases_the_lease(load_api, monkeypatch, read_first):
    """Istemci koptugunda (govde hic/yarim okundugunda) tur biter ve kaydedilir."""
    api = load_api()
    gate = threading.Event()
    _use_provider(monkeypatch, _StreamingProvider([_LONG, "son."], gate=gate))

    async def scenario():
        body = _start_stream(api).body_iterator
        if read_first:
            await body.__anext__()
        gate.set()

    asyncio.run(scenario())
    _assert_lease_free(api, "s1", wait_s=5)
    record = api._session_store.load("s1", actor=_actor(api))  # noqa: SLF001
    assert record.turn_count == 1


def test_health_posture_requires_platform_read(client):
    """Ayrintili durus raporu `platform.read` kapsami ister."""
    body = client.get("/health", headers=auth("viewer")).json()
    assert body["auth_mode"] == "static_token"
    assert body["audit_head"]["valid"] is True
    assert body["status"] == "ok"
    assert body["runtime_scope"] == "per_authenticated_session_security_context"
    assert body["runtime_count"] == 1
    assert body["runtime_cache"]["cached"] >= 0
    assert "disabled_tools" in body
