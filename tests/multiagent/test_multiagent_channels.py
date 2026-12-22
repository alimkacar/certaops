"""POST /investigate, CLI /investigate ve ayarlar."""

from __future__ import annotations

import importlib
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from robotics_agent.channels.auth import hash_token

TOKEN = "tok-multi-secret"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def make_client(tmp_path, monkeypatch):
    principals = tmp_path / "principals.json"
    principals.write_text(
        json.dumps(
            {
                "principals": [
                    {
                        "token_sha256": hash_token(TOKEN),
                        "subject": "ali@firma.test",
                        "tenant": "100",
                        "roles": ["PURCHASER"],
                        "company_codes": ["1000"],
                        "plants": ["1100"],
                        "purchasing_orgs": ["1000"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    def _make(enabled: bool | None):
        values = {
            "AGENT_AUTH_MODE": "static_token",
            "AGENT_PRINCIPALS_FILE": str(principals),
            "AGENT_STATE_DIR": str(tmp_path / "state"),
            "OUTPUT_DIR": str(tmp_path / "out"),
            "SAP_BACKEND": "mock",
            "MODEL_PROVIDER": "fake",
            "AGENT_MULTI_AGENT_ENABLED": "" if enabled is None else str(enabled).lower(),
        }
        for key, value in values.items():
            monkeypatch.setenv(key, value)
        if enabled is None:
            monkeypatch.delenv("AGENT_MULTI_AGENT_ENABLED")
        import robotics_agent.config as config_module

        config_module._settings = None  # noqa: SLF001
        api = importlib.reload(importlib.import_module("robotics_agent.channels.api"))
        return TestClient(api.app)

    yield _make
    import robotics_agent.config as config_module

    config_module._settings = None  # noqa: SLF001


@pytest.mark.parametrize("enabled", [None, False])
def test_route_is_absent_unless_enabled(make_client, enabled):
    client = make_client(enabled)
    response = client.post("/investigate", json={"message": "stok"}, headers=AUTH)
    assert response.status_code == 404
    assert "/investigate" not in client.get("/openapi.json").json()["paths"]


def test_enabled_route_investigates(make_client, monkeypatch, script_cls, question):
    script = script_cls()
    monkeypatch.setattr(
        "certaops.multiagent.orchestrator.build_provider", lambda settings: script.factory()
    )
    client = make_client(True)
    assert client.post("/investigate", json={"message": question}).status_code == 401
    body = client.post("/investigate", json={"message": question}, headers=AUTH).json()
    assert body["mode"] == "multi" and body["investigation_id"].startswith("inv-")
    assert {s["domain"] for s in body["specialists"]} == {"supply_chain", "finance"}
    empty = client.post("/investigate", json={"message": "   "}, headers=AUTH)
    assert empty.status_code == 400
    long = client.post("/investigate", json={"message": "x" * 20_001}, headers=AUTH)
    assert long.status_code == 422


def test_second_concurrent_investigation_gets_409(make_client, monkeypatch):
    client = make_client(True)
    entered, release = threading.Event(), threading.Event()

    def slow(message, **kwargs):
        entered.set()
        release.wait(10)
        return SimpleNamespace(to_dict=lambda: {"ok": True})

    monkeypatch.setattr("robotics_agent.channels.investigate.investigate", slow)

    def post():
        return client.post("/investigate", json={"message": "stok"}, headers=AUTH)

    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(post)
        assert entered.wait(10)
        second = post()
        release.set()
        assert second.status_code == 409
        assert second.json()["detail"]["code"] == "INVESTIGATION_BUSY"
        assert first.result(10).status_code == 200
    assert post().status_code == 200  # slot geri birakildi
