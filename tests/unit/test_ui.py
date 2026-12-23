"""Operator konsolu ve calisma zamani ayarlari."""

from __future__ import annotations

import importlib
import json
import re

import pytest
from fastapi.testclient import TestClient

from certaops.channels.auth import hash_token

TOKENS = {
    "auditor": "tok-ui-auditor-secret",
    "viewer": "tok-ui-viewer-secret",
}


@pytest.fixture
def principals_file(tmp_path):
    path = tmp_path / "principals.json"
    path.write_text(
        json.dumps(
            {
                "principals": [
                    {
                        "token_sha256": hash_token(TOKENS["auditor"]),
                        "subject": "denetci@firma.test",
                        "tenant": "100",
                        "roles": ["AUDITOR"],
                    },
                    {
                        "token_sha256": hash_token(TOKENS["viewer"]),
                        "subject": "okur@firma.test",
                        "tenant": "100",
                        "roles": ["VIEWER"],
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    return path


def _base_env(monkeypatch, tmp_path, principals_file):
    monkeypatch.setenv("AGENT_AUTH_MODE", "static_token")
    monkeypatch.setenv("AGENT_PRINCIPALS_FILE", str(principals_file))
    monkeypatch.setenv("AGENT_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("OUTPUT_DIR", str(tmp_path / "out"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-used")
    monkeypatch.setenv("SAP_BACKEND", "mock")
    monkeypatch.setenv("SAP_ALLOWED_HOSTS", "s4.firma.test")
    monkeypatch.setenv("AGENT_SESSION_BACKEND", "sqlite")
    monkeypatch.setenv("AGENT_DLP_MODE", "enforce")
    monkeypatch.setenv("AGENT_RISK_SCORING_MODE", "enforce")
    monkeypatch.setenv("AGENT_PSEUDONYMIZATION_KEY_ID", "kms://test-pseudonym-v1")
    monkeypatch.setenv("AGENT_KMS_KEY_ID", "kms://test-data-key-v1")
    monkeypatch.setenv("AGENT_D3_CACHE_ENABLED", "false")


def _reload_api():
    import certaops.config as config_module

    config_module._settings = None  # noqa: SLF001 - test icin singleton sifirlama
    return importlib.reload(importlib.import_module("certaops.channels.api"))


@pytest.fixture
def client(tmp_path, principals_file, monkeypatch):
    """Arayuzu acik bir servis. `with` kullanilir: lifespan loglamayi kurar."""
    _base_env(monkeypatch, tmp_path, principals_file)
    monkeypatch.setenv("AGENT_UI_ENABLED", "true")
    api = _reload_api()
    with TestClient(api.app) as test_client:
        yield test_client


def auth(role: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKENS[role]}"}


# --- Statik kabuk ----------------------------------------------------------


def test_ui_responses_carry_a_strict_csp(client):
    for path in ("/ui", "/ui/assets/app.js"):
        headers = client.get(path).headers
        csp = headers["content-security-policy"]
        assert "default-src 'self'" in csp
        assert "connect-src 'self'" in csp
        assert "frame-ancestors 'none'" in csp
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["cache-control"] == "no-store"


def test_ui_uses_only_same_origin_assets(client):
    """CSP `'self'`: kabugun ve stilin istedigi her dosya bu servisten gelmeli."""
    shell = client.get("/ui").text
    css = client.get("/ui/assets/styles.css").text
    paths = re.findall(r'(?:href|src)="([^"]+)"', shell)
    paths += [f"/ui/assets/{name}" for name in re.findall(r'url\("([^"]+)"\)', css)]
    assert any(path.endswith(".woff2") for path in paths)
    for path in paths:
        assert path.startswith("/ui/assets/"), path
        assert client.get(path).status_code == 200, path


def test_ui_script_never_parses_html():
    """SAP metni DOM'a yalniz metin olarak girer."""
    from certaops.channels.ui import ASSETS_DIR

    script = (ASSETS_DIR / "app.js").read_text(encoding="utf-8")
    assert not re.search(r"\.(innerHTML|outerHTML)\s*=|insertAdjacentHTML|document\.write", script)


def test_ui_names_every_registered_tool_in_both_languages():
    """Yeni bir arac arayuzde ham koduyla gorunmemeli."""
    from certaops.channels.ui import ASSETS_DIR
    from certaops.tools import REGISTRY, load_all_tools

    load_all_tools()
    script = (ASSETS_DIR / "app.js").read_text(encoding="utf-8")
    for table in ("TOOL_NAME", "TOOL_DESC"):
        block = script.split(f"var {table} = {{", 1)[1].split("\n};", 1)[0]
        for name in REGISTRY:
            assert len(re.findall(rf"\b{name}:", block)) == 2, (table, name)


# --- MCP baglanti teshisi --------------------------------------------------


def test_mcp_status_is_read_only_and_contains_no_secrets(client):
    response = client.get("/ui/mcp", headers=auth("viewer"))
    assert response.status_code == 200
    body = response.json()

    assert body["server_name"] == "certaops"
    assert body["transport"] == "stdio"
    assert body["ui_channel"] == "http_api"
    assert body["ui_uses_mcp"] is False
    assert body["security"]["write_tools_exposed"] is False
    assert body["security"]["secrets_in_response"] is False
    assert body["client_config"]["mcpServers"]["certaops"]["env"]["SAP_READ_ONLY"] == "true"
    assert "sap_pr_submit" not in body["tools"]["names"]

    serialized = json.dumps(body)
    assert "sk-test-not-used" not in serialized
    for forbidden in ("SAP_PASSWORD", "SAP_API_KEY", "SAP_OAUTH_CLIENT_SECRET"):
        assert forbidden not in serialized


# --- Denetim ---------------------------------------------------------------


def test_audit_recent_is_scoped_to_the_actor_tenant(client):
    body = client.get("/audit/recent", headers=auth("auditor")).json()
    assert body["tenant"] == "100"
    assert body["chain"]["valid"] is True
    assert all(entry.get("tenant", "100") == "100" for entry in body["entries"])


TOKENS_ui = {
    "admin": "tok-cfg-admin-secret",
    "admin2": "tok-cfg-admin2-secret",
    "purchaser": "tok-cfg-purchaser-secret",
}


@pytest.fixture
def principals_file_ui(tmp_path):
    path = tmp_path / "principals.json"
    path.write_text(
        json.dumps(
            {
                "principals": [
                    {
                        "token_sha256": hash_token(TOKENS_ui["admin"]),
                        "subject": "admin@firma.test",
                        "tenant": "100",
                        "roles": ["PLATFORM_ADMIN"],
                    },
                    {
                        "token_sha256": hash_token(TOKENS_ui["admin2"]),
                        "subject": "ikinci@firma.test",
                        "tenant": "100",
                        "roles": ["PLATFORM_ADMIN"],
                    },
                    {
                        "token_sha256": hash_token(TOKENS_ui["purchaser"]),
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


def _env(monkeypatch, tmp_path, principals_file_ui):
    monkeypatch.setenv("AGENT_AUTH_MODE", "static_token")
    monkeypatch.setenv("AGENT_PRINCIPALS_FILE", str(principals_file_ui))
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
    from certaops.runtime_config import SETTABLE

    for anahtar in SETTABLE:
        monkeypatch.delenv(anahtar, raising=False)
    monkeypatch.setenv("SAP_BACKEND", "mock")


def _reload_api_ui():
    import certaops.config as config_module

    config_module._settings = None  # noqa: SLF001
    return importlib.reload(importlib.import_module("certaops.channels.api"))


@pytest.fixture
def client_ui(tmp_path, principals_file_ui, monkeypatch):
    _env(monkeypatch, tmp_path, principals_file_ui)
    monkeypatch.setenv("AGENT_UI_ENABLED", "true")
    api = _reload_api_ui()
    with TestClient(api.app) as c:
        yield c


def auth_ui(rol: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKENS_ui[rol]}"}


# --- Kimlik ve kapsam -------------------------------------------------------


def test_kapsamsiz_actor_okuyabilir_degistiremez(client_ui):
    okuma = client_ui.get("/ui/settings", headers=auth_ui("purchaser"))
    assert okuma.status_code == 200
    assert okuma.json()["can_change"] is False

    yazma = client_ui.post(
        "/ui/settings",
        json={"key": "LOG_LEVEL", "value": "ERROR"},
        headers=auth_ui("purchaser"),
    )
    assert yazma.status_code == 403
    assert yazma.json()["detail"]["code"] == "MISSING_SCOPE"


# --- Mandal -----------------------------------------------------------------
def test_uretim_kapisini_kiran_degisiklik_409(client_ui):
    """Mandal HTTP'de de goze gorunur bir cakisma olarak doner."""
    yanit = client_ui.post(
        "/ui/settings",
        json={"key": "AGENT_RISK_SCORING_MODE", "value": "report"},
        headers=auth_ui("admin"),
    )
    assert yanit.status_code == 409
    govde = yanit.json()["detail"]
    assert govde["code"] == "WOULD_BREAK_PRODUCTION_GATE"
    assert govde["detail"], "hangi engelin dogacagi istemciye soylenmeli"
