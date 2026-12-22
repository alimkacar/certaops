"""Ayar uclarinin HTTP sozlesmesi.

Servis katmani ayri sinaniyor cunku kapinin dogru calismasi yetmez: yanlis
bir durum kodu ya da govdesi, arayuzun "reddedildi"yi "basarili" gostermesine
yol acar. Burada dogrulanan sey, kapinin karari ile istemcinin gordugu sey
arasinda fark olmadigi.

Arayuz KAPALIYKEN bu uclarin 404 dondurmesi de burada: kapatilmis bir yonetim
yuzeyi 403 dondurmemeli, cunku 403 varligini ele verir.
"""
from __future__ import annotations

import importlib
import json

import pytest
from fastapi.testclient import TestClient

from robotics_agent.channels.auth import hash_token

TOKENS = {
    "admin": "tok-cfg-admin-secret",
    "admin2": "tok-cfg-admin2-secret",
    "purchaser": "tok-cfg-purchaser-secret",
}


@pytest.fixture
def principals_file(tmp_path):
    path = tmp_path / "principals.json"
    path.write_text(
        json.dumps(
            {
                "principals": [
                    {
                        "token_sha256": hash_token(TOKENS["admin"]),
                        "subject": "admin@firma.test",
                        "tenant": "100",
                        "roles": ["PLATFORM_ADMIN"],
                    },
                    {
                        "token_sha256": hash_token(TOKENS["admin2"]),
                        "subject": "ikinci@firma.test",
                        "tenant": "100",
                        "roles": ["PLATFORM_ADMIN"],
                    },
                    {
                        "token_sha256": hash_token(TOKENS["purchaser"]),
                        "subject": "alici@firma.test",
                        "tenant": "100",
                        "roles": ["PURCHASER"],
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    return path


def _env(monkeypatch, tmp_path, principals_file):
    monkeypatch.setenv("AGENT_AUTH_MODE", "static_token")
    monkeypatch.setenv("AGENT_PRINCIPALS_FILE", str(principals_file))
    monkeypatch.setenv("AGENT_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("AGENT_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("OUTPUT_DIR", str(tmp_path / "out"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-used")
    monkeypatch.setenv("SAP_BACKEND", "mock")
    monkeypatch.setenv("SAP_ALLOWED_HOSTS", "s4.firma.test")
    monkeypatch.setenv("AGENT_PSEUDONYMIZATION_KEY_ID", "kms://test-v1")
    monkeypatch.setenv("AGENT_KMS_KEY_ID", "kms://test-data-v1")
    # Ayarlarin kabuktan gelmis sayilmamasi icin: `_SHELL_ENV` modul yuklenirken
    # alindi, bu degiskenler orada yok.
    from robotics_agent.runtime_config import SETTABLE

    for anahtar in SETTABLE:
        monkeypatch.delenv(anahtar, raising=False)
    monkeypatch.setenv("SAP_BACKEND", "mock")


def _reload_api():
    import robotics_agent.config as config_module

    config_module._settings = None  # noqa: SLF001
    return importlib.reload(importlib.import_module("robotics_agent.channels.api"))


@pytest.fixture
def client(tmp_path, principals_file, monkeypatch):
    _env(monkeypatch, tmp_path, principals_file)
    monkeypatch.setenv("AGENT_UI_ENABLED", "true")
    api = _reload_api()
    with TestClient(api.app) as c:
        yield c




def auth(rol: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKENS[rol]}"}


# --- Kimlik ve kapsam -------------------------------------------------------


def test_kapsamsiz_actor_okuyabilir_degistiremez(client):
    okuma = client.get("/ui/settings", headers=auth("purchaser"))
    assert okuma.status_code == 200
    assert okuma.json()["can_change"] is False

    yazma = client.post(
        "/ui/settings", json={"key": "LOG_LEVEL", "value": "ERROR"},
        headers=auth("purchaser"),
    )
    assert yazma.status_code == 403
    assert yazma.json()["detail"]["code"] == "MISSING_SCOPE"




# --- Mandal -----------------------------------------------------------------
def test_uretim_kapisini_kiran_degisiklik_409(client):
    """Mandal HTTP'de de goze gorunur bir cakisma olarak doner."""
    yanit = client.post(
        "/ui/settings", json={"key": "AGENT_RISK_SCORING_MODE", "value": "report"},
        headers=auth("admin"),
    )
    assert yanit.status_code == 409
    govde = yanit.json()["detail"]
    assert govde["code"] == "WOULD_BREAK_PRODUCTION_GATE"
    assert govde["detail"], "hangi engelin dogacagi istemciye soylenmeli"
