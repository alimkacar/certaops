"""API yuzeyinin sertlestirme testleri.

Onay uc noktasi, kaba kuvvet kilidi, Host dogrulamasi, tur lease'i, akisli
yanit, CLI arac listesi ve saglayici zaman asimi.
"""

from __future__ import annotations

import asyncio
import importlib
import json
import runpy
import threading
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient

from certaops.providers import ModelMessage, ModelRequest, ModelResponse, ModelTimeoutError
from certaops.providers.anthropic import AnthropicProvider
from certaops.providers.fake import FakeModelProvider, reply
from robotics_agent.channels import auth as auth_mod
from robotics_agent.channels.auth import RateLimiter, SharedRateLimiter, hash_token
from robotics_agent.core import get_state_db
from robotics_agent.privacy import sanitize_for_client

PROJECT_ROOT = Path(__file__).resolve().parents[2]

TOKENS = {"buyer": "tok-buyer", "approver": "tok-approver", "outsider": "tok-outsider"}
_PRINCIPALS = [
    ("buyer", "buyer@firma.test", "PURCHASER", ["1010"]),
    ("approver", "onay@firma.test", "APPROVER", ["1010"]),
    ("outsider", "baska-tesis@firma.test", "APPROVER", ["9999"]),
]


def auth(who: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKENS[who]}"}




@pytest.fixture
def load_api(tmp_path, monkeypatch):
    """Verilen ortam degiskenleriyle API modulunu yeniden yukler."""
    principals = tmp_path / "principals.json"
    principals.write_text(
        json.dumps(
            {
                "principals": [
                    {
                        "token_sha256": hash_token(TOKENS[key]),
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
    import robotics_agent.config as config_module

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
        return importlib.reload(importlib.import_module("robotics_agent.channels.api"))

    yield _load
    config_module._settings = None  # noqa: SLF001


@pytest.fixture
def frozen_clock(monkeypatch):
    """Limit penceresi test ortasinda degismesin."""
    monkeypatch.setattr(auth_mod, "time", SimpleNamespace(time=lambda: 1_000_020.0))


def _actor(api, who: str = "buyer"):
    return api._auth().resolve(f"Bearer {TOKENS[who]}")  # noqa: SLF001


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
    response = client.post("/approvals", headers=auth("outsider"), json=_approval())
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "ORG_SCOPE"


def test_approver_inside_plant_can_approve(load_api):
    client = TestClient(load_api().app)
    response = client.post("/approvals", headers=auth("approver"), json=_approval())
    assert response.status_code == 200


@pytest.mark.parametrize("requested_by", ["", "   ", None])
def test_approval_requires_requester(load_api, requested_by):
    client = TestClient(load_api().app)
    body = _approval()
    if requested_by is None:
        del body["requested_by"]
    else:
        body["requested_by"] = requested_by
    response = client.post("/approvals", headers=auth("approver"), json=body)
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "REQUESTER_REQUIRED"


def test_padded_requester_does_not_bypass_sod(load_api):
    client = TestClient(load_api().app)
    response = client.post(
        "/approvals", headers=auth("approver"), json=_approval(" onay@firma.test ")
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "SOD_VIOLATION"


# --- 2. Kaba kuvvet kilidi -------------------------------------------------
def _guess(i: int) -> dict[str, str]:
    """Her denemede farkli tahmin: ayni hatali token bir kez sayilir."""
    return {"Authorization": f"Bearer yanlis-tahmin-{i}"}


@pytest.mark.parametrize("shared", [False, True])
def test_blocked_reports_lock_without_counting(tmp_path, frozen_clock, shared):
    limiter = (
        SharedRateLimiter(2, get_state_db(tmp_path / "rl.sqlite3")) if shared else RateLimiter(2)
    )
    assert not limiter.blocked("k")
    assert limiter.check("k")[0]
    for _ in range(5):
        assert not limiter.blocked("k"), "blocked sayaci artirmamali"
    assert limiter.check("k")[0]
    assert limiter.blocked("k")


def test_locked_bucket_rejects_valid_token(load_api, frozen_clock):
    client = TestClient(load_api().app)
    for i in range(10):
        assert client.get("/tools", headers=_guess(i)).status_code == 401
    response = client.get("/tools", headers=auth("buyer"))
    assert response.status_code == 429
    assert response.json()["detail"]["code"] == "AUTH_RATE_LIMITED"
    assert int(response.headers["Retry-After"]) > 0


def test_health_respects_lockout_only_when_a_token_is_sent(load_api, frozen_clock):
    client = TestClient(load_api().app)
    for i in range(10):
        assert client.get("/health", headers=_guess(i)).status_code == 200
    locked = client.get("/health", headers=auth("buyer"))
    assert locked.status_code == 429
    assert "Retry-After" in locked.headers
    # Canlilik probe'u token tasimaz; tahmin yapamadigi icin kilitlenmez.
    assert client.get("/health").json() == {"status": "ok"}


def test_tokenless_requests_are_not_counted_as_guesses(load_api, frozen_clock):
    client = TestClient(load_api().app)
    for _ in range(25):
        assert client.get("/tools").status_code == 401
    assert client.get("/tools", headers=auth("buyer")).status_code == 200


def test_forwarded_for_uses_the_proxy_appended_address(load_api, frozen_clock):
    client = TestClient(load_api(AGENT_TRUST_FORWARDED_FOR="true").app)
    for i in range(10):
        client.get("/tools", headers={**_guess(i), "X-Forwarded-For": f"198.51.100.{i}, 10.0.0.1"})
    same_client = client.get(
        "/tools", headers={**auth("buyer"), "X-Forwarded-For": "203.0.113.5, 10.0.0.1"}
    )
    assert same_client.status_code == 429
    other_client = client.get(
        "/tools", headers={**auth("buyer"), "X-Forwarded-For": "10.0.0.1, 10.0.0.2"}
    )
    assert other_client.status_code == 200


def test_run_api_server_does_not_let_xff_rotate_the_bucket(load_api, frozen_clock, monkeypatch):
    """uvicorn'un proxy_headers varsayilani loopback'te istemci adresini yazdirir."""
    import uvicorn

    api = load_api()
    captured: dict = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, **kwargs: captured.update(kwargs))
    runpy.run_path(str(PROJECT_ROOT / "run_api.py"), run_name="__main__")
    captured.pop("reload", None)
    captured.pop("workers", None)
    config = uvicorn.Config(api.app, log_config=None, **captured)
    config.load()

    client = TestClient(config.loaded_app, client=("127.0.0.1", 50000))
    codes = [
        client.get("/tools", headers={**_guess(i), "X-Forwarded-For": f"198.51.100.{i}"}).status_code
        for i in range(14)
    ]
    assert 429 in codes, codes


def test_repeated_stale_token_does_not_lock_the_address(load_api, frozen_clock):
    client = TestClient(load_api().app)
    for _ in range(25):
        assert client.get("/tools", headers=_guess(0)).status_code == 401
    assert client.get("/tools", headers=auth("buyer")).status_code == 200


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


@pytest.mark.parametrize(
    "host", ["127.0.0.1", "127.0.0.1:8000", "localhost:8000", "LocalHost", "[::1]:8000"]
)
def test_unauthenticated_api_accepts_loopback_host(load_api, host):
    client = TestClient(load_api(AGENT_AUTH_MODE="none").app, base_url="http://127.0.0.1")
    assert client.get("/tools", headers={"Host": host}).status_code == 200


def test_allowlist_does_not_widen_unauthenticated_mode(load_api):
    api = load_api(AGENT_AUTH_MODE="none", AGENT_ALLOWED_HOSTS="evil.example")
    client = TestClient(api.app, base_url="http://127.0.0.1")
    assert client.get("/tools", headers={"Host": "evil.example"}).status_code == 421


def test_authenticated_api_enforces_configured_allowlist(load_api):
    api = load_api(AGENT_ALLOWED_HOSTS="agent.firma.test, 10.1.2.3:8000")
    client = TestClient(api.app, base_url="http://agent.firma.test")
    assert client.get("/tools", headers=auth("buyer")).status_code == 200
    for host in ("AGENT.firma.test:443", "10.1.2.3"):
        assert client.get("/tools", headers={**auth("buyer"), "Host": host}).status_code == 200
    denied = client.get("/tools", headers={**auth("buyer"), "Host": "evil.example"})
    assert denied.status_code == 421


def test_authenticated_api_without_allowlist_accepts_any_host(load_api):
    client = TestClient(load_api().app, base_url="http://herhangi.ad")
    assert client.get("/tools", headers=auth("buyer")).status_code == 200


# --- 4. Tur lease'i ve runtime tablosu --------------------------------------
def _boom(*_args, **_kwargs):
    raise RuntimeError("patladi")


@pytest.mark.parametrize("path", ["/chat", "/chat/stream"])
@pytest.mark.parametrize("broken", ["SAPAgentRuntime", "messages_from_dicts"])
def test_setup_failure_releases_the_lease(load_api, monkeypatch, path, broken):
    api = load_api()
    client = TestClient(api.app, raise_server_exceptions=False)
    monkeypatch.setattr(api, broken, _boom)
    response = client.post(path, headers=auth("buyer"), json={"message": "a", "session_id": "s1"})
    assert response.status_code >= 500
    _assert_lease_free(api, "s1")


def test_failure_after_the_turn_releases_the_lease(load_api, monkeypatch):
    api = load_api()
    client = TestClient(api.app, raise_server_exceptions=False)
    monkeypatch.setattr(api, "messages_to_dicts", _boom)
    response = client.post(
        "/chat", headers=auth("buyer"), json={"message": "merhaba", "session_id": "s1"}
    )
    assert response.status_code >= 500
    _assert_lease_free(api, "s1")


def test_delete_session_closes_the_cached_runtime(load_api):
    api = load_api()
    client = TestClient(api.app)
    client.post("/chat", headers=auth("buyer"), json={"message": "merhaba", "session_id": "s1"})
    ((key, runtime),) = api._agents.items()  # noqa: SLF001
    closed = []
    runtime.close = lambda: closed.append(True)

    assert client.delete("/sessions/s1", headers=auth("buyer")).status_code == 200
    assert closed == [True]
    assert key not in api._agents and key not in api._agent_fingerprints  # noqa: SLF001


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
    pieces = [_LONG + "IBAN TR33000610", "0519786457841326 ve Bearer eyJhbGciOiJSUzI1", "NiIsInR5cCI6 " + _LONG]
    _use_provider(monkeypatch, _StreamingProvider(pieces))
    client = TestClient(api.app)
    response = client.post("/chat/stream", headers=auth("buyer"), json={"message": "merhaba"})
    events = [_parse(c) for c in response.text.split("\n\n") if c]
    deltas = "".join(d["delta"] for kind, d in events if kind == "text")
    expected = sanitize_for_client("".join(pieces), actor=_actor(api), settings=api._settings)  # noqa: SLF001
    assert deltas == expected
    assert "0519786457841326" not in response.text
    assert "eyJhbGciOiJSUzI1NiIsInR5cCI6" not in response.text


def test_stream_still_sends_text_when_provider_cannot_stream(load_api, monkeypatch):
    api = load_api()
    _use_provider(monkeypatch, FakeModelProvider([reply("akis desteklemeyen yanit")]))
    client = TestClient(api.app)
    response = client.post("/chat/stream", headers=auth("buyer"), json={"message": "merhaba"})
    events = [_parse(c) for c in response.text.split("\n\n") if c]
    assert [k for k, _ in events] == ["text", "done"]
    assert events[0][1]["delta"] == "akis desteklemeyen yanit"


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


def test_stream_failure_reports_error_and_releases_the_lease(load_api, monkeypatch):
    api = load_api()
    _use_provider(monkeypatch, FakeModelProvider(_boom))
    client = TestClient(api.app)
    response = client.post(
        "/chat/stream", headers=auth("buyer"), json={"message": "merhaba", "session_id": "s1"}
    )
    kind, data = _parse(response.text)
    assert kind == "error" and data["code"] == "RuntimeError"
    assert "patladi" not in response.text
    _assert_lease_free(api, "s1")


def test_concurrent_stream_workers_are_bounded(load_api, monkeypatch):
    api = load_api()
    monkeypatch.setattr(api, "_stream_slots", threading.BoundedSemaphore(1))
    gate = threading.Event()
    _use_provider(monkeypatch, _StreamingProvider([_LONG, "son."], gate=gate))
    first = _start_stream(api, "s1")
    with pytest.raises(api.HTTPException) as refused:
        _start_stream(api, "s2")
    assert refused.value.status_code == 503
    _assert_lease_free(api, "s2")
    gate.set()
    _assert_lease_free(api, "s1", wait_s=5)
    del first
    deadline = time.monotonic() + 5
    while not api._stream_slots.acquire(blocking=False):  # noqa: SLF001
        assert time.monotonic() < deadline, "isci yuvasi birakilmadi"
        time.sleep(0.02)


# --- 6. CLI ----------------------------------------------------------------
def test_cli_tool_list_marks_visible_tools(settings, engineer):
    from certaops.runtime import SAPAgentRuntime
    from robotics_agent import cli

    agent = SAPAgentRuntime(settings, actor=engineer, provider=FakeModelProvider())
    with cli.console.capture() as captured:
        cli._print_tools(agent)  # noqa: SLF001
    total = len(agent.describe_tools())
    assert f"{len(set(agent.visible_tools()))}/{total}" in captured.get()


# --- 7. Saglayici zaman asimi ------------------------------------------------
class _Messages:
    def __init__(self, error: Exception | None = None) -> None:
        self.calls: list[dict] = []
        self.error = error

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return SimpleNamespace(content=[], usage=None, stop_reason="end_turn")


_REQUEST = ModelRequest(system="s", messages=(ModelMessage(role="user", text="a"),))


def test_anthropic_request_timeout_is_applied():
    messages = _Messages()
    provider = AnthropicProvider(client=SimpleNamespace(messages=messages))
    provider.generate(replace(_REQUEST, timeout_s=12.5))
    assert messages.calls[0]["timeout"] == 12.5


def test_anthropic_sdk_timeout_is_classified_as_timeout():
    class APITimeoutError(Exception):
        """SDK'nin mesaji 'Request timed out.' seklindedir."""

    messages = _Messages(APITimeoutError("Request timed out."))
    provider = AnthropicProvider(client=SimpleNamespace(messages=messages), max_retries=1)
    with pytest.raises(ModelTimeoutError):
        provider.generate(_REQUEST)
