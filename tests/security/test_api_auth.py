"""API kimlik dogrulama, yetkilendirme ve hassas veri maskeleme testleri."""

from __future__ import annotations

import importlib
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from robotics_agent.channels.auth import (
    hash_token,
)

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

    import robotics_agent.config as config_module

    config_module._settings = None  # noqa: SLF001 - test icin singleton sifirlama
    api = importlib.reload(importlib.import_module("robotics_agent.channels.api"))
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
    import robotics_agent.channels.api as api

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
    import robotics_agent.channels.api as api_module

    # Kullanici A icin bir oturum olustur.
    from robotics_agent.contracts import ActorContext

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
    import robotics_agent.channels.api as api_module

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
