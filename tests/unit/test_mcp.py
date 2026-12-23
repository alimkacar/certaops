"""MCP protokol yuzeyi ve yazma siniri."""

from __future__ import annotations

import pytest

pytest.importorskip("mcp_types", reason="MCP SDK v2 gerekli: pip install -e '.[mcp]'")

import dataclasses
import json

import anyio  # noqa: E402
import mcp_types as types  # noqa: E402
import pytest
from mcp import Client, MCPError  # noqa: E402

from certaops import mcp_app  # noqa: E402
from certaops.config import get_settings  # noqa: E402
from certaops.contracts import ActorContext, Evidence  # noqa: E402
from certaops.mcp_server import build_context, exposed_tool_names, run_tool  # noqa: E402
from certaops.tools import load_all_tools  # noqa: E402
from certaops.tools.registry import REGISTRY  # noqa: E402

TRUST_KEY = "certaops/content-trust"
SECRET = "TR330006100519786457841326"


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("SAP_BACKEND", "mock")
    monkeypatch.setenv("MODEL_PROVIDER", "fake")
    monkeypatch.setenv("AGENT_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("AGENT_SESSION_BACKEND", "sqlite")
    monkeypatch.delenv("CERTAOPS_MCP_ALLOW_WRITE", raising=False)
    monkeypatch.setenv("AGENT_DISABLED_TOOLS", "")
    load_all_tools()
    settings = get_settings(reload=True)
    settings.ensure_dirs()
    yield settings
    get_settings(reload=True)


def make_actor(settings, subject="mcp@firma.test", roles=("ENGINEER",)) -> ActorContext:
    return ActorContext.local_operator(
        subject=subject,
        tenant=settings.sap.tenant,
        roles=roles,
        company_code=settings.sap.company_code,
        plant=settings.sap.plant,
        purchasing_org=settings.sap.purch_org,
    )


def with_client(settings, actor, scenario, *, allow_write=False):
    server = mcp_app.build_server(
        settings, actor_for=lambda _ctx: actor, allow_write=allow_write, transport="stdio"
    )

    async def main():
        async with Client(server) as client:
            return await scenario(client)

    return anyio.run(main)


def call(settings, actor, name, arguments, **kwargs):
    async def scenario(client):
        return await client.call_tool(name, arguments)

    return with_client(settings, actor, scenario, **kwargs)


def body_of(result) -> dict:
    return json.loads(result.content[0].text)


# --- tools ------------------------------------------------------------------
def test_tool_listesi_title_annotation_ve_kapali_sema_tasir(env):
    async def scenario(client):
        return (await client.list_tools()).tools

    tools = {t.name: t for t in with_client(env, make_actor(env), scenario)}

    assert sorted(tools) == exposed_tool_names(env, make_actor(env), allow_write=False)
    spec_tool = tools["sap_material_360"]
    assert spec_tool.title == "SAP Material 360"
    assert spec_tool.annotations.read_only_hint is True
    assert spec_tool.annotations.destructive_hint is False
    assert spec_tool.annotations.idempotent_hint is True
    assert spec_tool.annotations.open_world_hint is False
    assert spec_tool.input_schema["additionalProperties"] is False
    assert spec_tool.output_schema is None
    # R2 taslak: SAP'a yazmaz ama salt okunur diye de ilan edilmez.
    assert tools["sap_pr_prepare"].annotations.read_only_hint is False
    assert tools["sap_pr_prepare"].annotations.destructive_hint is False
    # Kayit defterindeki sema degismez (kopya uzerinde calisilir).
    assert "additionalProperties" not in REGISTRY["sap_material_360"].input_schema


def test_sonuc_metin_ve_structured_content_olarak_doner_ve_isaretlidir(env):
    result = call(env, make_actor(env), "sap_search_materials", {"limit": 2})

    assert not result.is_error
    assert result.structured_content == body_of(result)
    assert result.meta[TRUST_KEY] == "untrusted-data"
    # Isaret protokol zarfindadir; JSON govdesine alan EKLENMEZ.
    assert TRUST_KEY not in result.content[0].text


@pytest.mark.parametrize(
    "arguments, expected_field",
    [
        ({}, "material_id"),
        ({"material_id": 5}, "material_id"),
        ({"material_id": "X", "detail": SECRET}, "detail"),
        ({"material_id": "X", "iban": SECRET}, "plant"),
        ({"material_id": "X", SECRET: 1}, "plant"),
    ],
)
def test_sema_disi_arguman_duzeltici_hata_alir_ve_deger_yankilanmaz(
    env, monkeypatch, arguments, expected_field
):
    executed = []
    monkeypatch.setattr(
        "certaops.mcp_server.execute_tool", lambda *a, **k: executed.append(a) or ("{}", False)
    )

    result = call(env, make_actor(env), "sap_material_360", arguments)

    assert result.is_error
    body = body_of(result)
    assert body["denial_code"] == "INVALID_ARGUMENTS"
    assert expected_field in result.content[0].text
    assert SECRET not in result.content[0].text
    assert not executed, "gecersiz arguman tool'a ulasmamali"


def test_handler_istisnasinin_metni_istemciye_sizmaz(env, monkeypatch):
    def boom(**_kwargs):
        raise RuntimeError("db parolasi: hunter2-cok-gizli")

    spec = REGISTRY["sap_connection_health"]
    monkeypatch.setitem(REGISTRY, spec.name, dataclasses.replace(spec, handler=boom))

    result = call(env, make_actor(env), spec.name, {})

    assert result.is_error
    assert body_of(result)["denial_code"] == "INTERNAL_ERROR"
    assert "hunter2" not in result.content[0].text
    assert "hunter2" not in json.dumps(result.structured_content)


# --- resources --------------------------------------------------------------


def _store_evidence(settings, actor, payload) -> str:
    ctx = build_context(settings, actor)
    return ctx.store_evidence(
        payload, tool="sap_search_materials", evidence=Evidence(source_system="T", source_api="t")
    )


def test_baskasinin_evidence_kaydi_okunamaz_ve_yoklugundan_ayirt_edilmez(env):
    evidence_id = _store_evidence(env, make_actor(env, "a@firma.test"), {"x": "A-nin-verisi"})

    def read(uri):
        async def scenario(client):
            with pytest.raises(MCPError) as info:
                await client.read_resource(uri)
            return info.value

        return with_client(env, make_actor(env, "b@firma.test"), scenario)

    foreign = read(f"certaops://evidence/{evidence_id}")
    missing = read("certaops://evidence/ev_yok")

    assert foreign.code == missing.code == types.INVALID_PARAMS
    assert foreign.message == missing.message
    assert "A-nin-verisi" not in foreign.message


# --- prompts ----------------------------------------------------------------


def test_promptlar_actorun_yetkisine_gore_suzulur(env):
    async def scenario(client):
        listed = [p.name for p in (await client.list_prompts()).prompts]
        text = (
            (await client.get_prompt("material_shortage_review", {"material_id": "M1"}))
            .messages[0]
            .content.text
        )
        return listed, text

    _, text = with_client(env, make_actor(env, roles=("VIEWER",)), scenario)
    assert "sap_pr_prepare" not in text

    async def empty(client):
        listed = (await client.list_prompts()).prompts
        with pytest.raises(MCPError):
            await client.get_prompt("supplier_risk_assessment", {"vendor_id": "1"})
        return listed

    assert with_client(env, make_actor(env, roles=("PLATFORM_ADMIN",)), empty) == []


# --- stdio teshisi ----------------------------------------------------------
def test_stdio_teshisi_v2_istemcisiyle_el_sikisir(env):
    from certaops.mcp_diagnostics import probe_stdio

    result = anyio.run(lambda: probe_stdio(env, timeout_seconds=60))

    assert result["ok"] is True
    assert result["server_name"] == "certaops"
    assert result["protocol_version"] == "2026-07-28"
    assert result["tool_count"] > 0
    assert result["write_tools_exposed"] is False


@pytest.fixture
def mcp_env(monkeypatch, tmp_path):
    monkeypatch.setenv("SAP_BACKEND", "mock")
    monkeypatch.setenv("MODEL_PROVIDER", "fake")
    monkeypatch.setenv("AGENT_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.delenv("CERTAOPS_MCP_ALLOW_WRITE", raising=False)
    monkeypatch.setenv("AGENT_DISABLED_TOOLS", "")
    load_all_tools()
    settings = get_settings(reload=True)
    settings.ensure_dirs()
    actor = ActorContext.local_operator(
        subject="mcp@firma.test",
        tenant=settings.sap.tenant,
        roles=("PURCHASER", "APPROVER", "AUDITOR"),
        company_code=settings.sap.company_code,
        plant=settings.sap.plant,
        purchasing_org=settings.sap.purch_org,
    )
    yield settings, actor
    get_settings(reload=True)


def test_bildirilmeyen_yazma_toolu_adiyla_cagrilinca_da_reddedilir(mcp_env):
    """Gorunurluk filtresi tek basina yeterli degildir.

    Istemci tool adini tahmin edip dogrudan cagirabilir; kapi cagri aninda da
    tutmalidir.
    """
    settings, actor = mcp_env
    ctx = build_context(settings, actor)

    payload, is_error = run_tool(
        "sap_pr_submit",
        {"items": [{"material_id": "X", "quantity": 1}], "idempotency_key": "mcp:test:v1"},
        ctx,
    )

    assert is_error
    assert json.loads(payload)["denial_code"] == "WRITE_DISABLED_ON_MCP"


def test_bayrak_acik_olsa_bile_onay_kapisi_calisir(mcp_env, monkeypatch):
    """Yazma bayragi tool'u GORUNUR kilar; yazma iznini VERMEZ.

    Onay tutar esigine baglidir (`SAP_APPROVAL_THRESHOLD`): esigin ustundeki
    bir talep dogrulanmis onay kaydi olmadan gecmemelidir. MCP cephesi bu
    kapiyi zayiflatmaz.
    """
    settings, actor = mcp_env
    monkeypatch.setenv("CERTAOPS_MCP_ALLOW_WRITE", "1")
    monkeypatch.setenv("SAP_READ_ONLY", "false")
    monkeypatch.setenv("SAP_DRY_RUN", "false")
    settings = get_settings(reload=True)
    settings.ensure_dirs()
    ctx = build_context(settings, actor)

    # Esigi asacak kadar buyuk bir talep: onay kaydi zorunlu hale gelir.
    payload, is_error = run_tool(
        "sap_pr_submit",
        {
            "items": [{"material_id": "SFT-SCN-270", "quantity": 500}],
            "idempotency_key": "mcp:onaysiz:v1",
        },
        ctx,
    )

    assert is_error, "esigin ustunde onaysiz yazma gecmemeli"
    code = json.loads(payload).get("denial_code", "")
    assert code != "WRITE_DISABLED_ON_MCP", "bu sefer MCP bayragi degil, ONAY kapisi tutmali"
    assert code, f"reddin gerekcesi bildirilmeli, gelen: {payload[:200]}"
