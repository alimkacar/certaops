"""MCP sunucu cephesinin yonetisim davranisi.

Bu testler MCP TASIMASINI kurmaz. Cephenin degeri tasimada degil, tasimanin
arkasindaki kapilarda: hangi tool bildiriliyor, adiyla cagrilirsa ne oluyor,
policy hala isliyor mu. `run_tool` ve `exposed_tool_names` bu yuzden tasima
katmanindan ayri tutulmustur.
"""

from __future__ import annotations

import json

import pytest

from certaops.mcp_server import build_context, run_tool
from robotics_agent.config import get_settings
from robotics_agent.contracts import ActorContext
from robotics_agent.tools import load_all_tools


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
        subject="mcp@firma.test", tenant=settings.sap.tenant,
        roles=("PURCHASER", "APPROVER", "AUDITOR"),
        company_code=settings.sap.company_code, plant=settings.sap.plant,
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
        {"items": [{"material_id": "SFT-SCN-270", "quantity": 500}],
         "idempotency_key": "mcp:onaysiz:v1"},
        ctx,
    )

    assert is_error, "esigin ustunde onaysiz yazma gecmemeli"
    code = json.loads(payload).get("denial_code", "")
    assert code != "WRITE_DISABLED_ON_MCP", "bu sefer MCP bayragi degil, ONAY kapisi tutmali"
    assert code, f"reddin gerekcesi bildirilmeli, gelen: {payload[:200]}"
