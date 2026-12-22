"""Uretim profili kapisi ve dogrulanmis onay gecidi testleri.

Kural: `APP_ENV=production` iken guvensiz bir yapilandirma kombinasyonu servisi
**baslatmaz**. Yanlis bir deployment ayarinin sessizce gercek SAP yazmasi
yapmasindansa uygulamanin acilmamasi tercih edilir.
"""

from __future__ import annotations

import httpx
import pytest

from robotics_agent.adapters.bpa import (
    ApprovalRequest,
    BPAApprovalGateway,
)
from robotics_agent.adapters.sap.errors import SAPError
from robotics_agent.config import UnsafeProductionConfig
from robotics_agent.contracts import ActorContext
from robotics_agent.core import ApprovalStore, get_state_db


def _prod(settings_factory, tmp_path, **overrides):
    base = {"app_env": "production"}
    base.update(overrides)
    return settings_factory(tmp_path, **base)


# --- Uretim kapisi ----------------------------------------------------------
def test_auth_none_blocks_production_start(settings_factory, tmp_path):
    settings = _prod(settings_factory, tmp_path, **{"security.auth_mode": "none"})
    with pytest.raises(UnsafeProductionConfig) as exc:
        settings.enforce_production_profile()
    assert any("AGENT_AUTH_MODE=none" in p for p in exc.value.problems)








def test_real_write_with_local_gateway_blocks_production(settings_factory, tmp_path):
    """Gercek yazma yalniz dogrulanmis onay gecidiyle acilabilir."""
    settings = _prod(
        settings_factory,
        tmp_path,
        **{
            "security.auth_mode": "static_token",
            "sap.dry_run": False,
            "security.approval_gateway": "local",
        },
    )
    assert any("AGENT_APPROVAL_GATEWAY=local" in b for b in settings.production_blockers())






_SAFE_PRODUCTION = {
    "security.auth_mode": "static_token",
    "security.principals_file": "principals.json",
    "sap.backend": "odata",
    "sap.auth_mode": "destination",
    "sap.dry_run": True,
    "security.allowed_sap_hosts": ("s4.firma.test",),
    "state.session_backend": "sqlite",
    # Gizlilik ve risk kapilarinin guvenli uretim degerleri.
    "privacy.dlp_mode": "enforce",
    "privacy.pseudonymization_key_id": "kms://tenant-pseudonym-v1",
    "privacy.kms_key_id": "kms://agent-data-key-v1",
    "privacy.audit_encryption": True,
    "privacy.retention_sweep_seconds": 900,
    "cache.d3_enabled": False,
    "risk.scoring_mode": "enforce",
    # Model saglayicisinin uretim degerleri: Vertex backend'i (kurumsal veri
    # isleme sozlesmesi) ve saglayici tarafinda saklama KAPALI.
    "model.provider": "gemini",
    "model.gemini_backend": "vertex",
    "model.google_cloud_project": "certaops-prod",
    "model.google_cloud_location": "europe-west4",
    "model.store_interactions": False,
}


def test_safe_production_config_starts(settings_factory, tmp_path):
    settings = _prod(settings_factory, tmp_path, **_SAFE_PRODUCTION)
    settings.enforce_production_profile()  # exception atmamali
    assert settings.posture()["production_ready"] is True




# --- BPA dogrulamasi --------------------------------------------------------
def _bpa_gateway(tmp_path, handler) -> BPAApprovalGateway:
    store = ApprovalStore(get_state_db(tmp_path / "s.sqlite3"))
    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="https://bpa.test")
    return BPAApprovalGateway(
        store,
        base_url="https://bpa.test",
        token_provider=lambda: "token",
        definition_id="pr-approval",
        client=client,
    )


def _request() -> ApprovalRequest:
    return ApprovalRequest(
        tool="sap_pr_submit",
        payload={"items": [{"material_id": "X", "quantity": 1}]},
        tenant="100",
        requested_by="ali@firma.test",
        subject_line="PR onayi",
        diff=[],
        max_value=50_000,
    )






def test_bpa_rejects_payload_mismatch(tmp_path):
    def handler(http_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "id": "wf-1",
                "status": "COMPLETED",
                "context": {"payloadSha256": "baska-bir-hash"},
            },
        )

    gateway = _bpa_gateway(tmp_path, handler)
    with pytest.raises(SAPError) as exc:
        gateway.complete(task_id="wf-1", request=_request())
    assert exc.value.code == "BPA_PAYLOAD_MISMATCH"








# --- Operator kapatma anahtari ---------------------------------------------
def test_disabled_tool_is_hidden_from_model_and_denied_when_called(monkeypatch):
    """Kapatma anahtari iki katmanli olmali.

    Modele gostermemek yetmez: model tool adini tahmin edip cagirabilir.
    Policy kapisi da reddetmelidir. Ve bu red, yetki/risk/onay
    degerlendirmesinden ONCE gelmelidir - olay sirasinda "kapali" karari
    tartisilmaz.
    """
    import json

    from robotics_agent.config import get_settings
    from robotics_agent.core.router import domains_for_packs
    from robotics_agent.sap import build_backend
    from robotics_agent.tools import (
        ToolContext,
        execute_tool,
        load_all_tools,
        visible_tool_names,
    )

    monkeypatch.setenv("AGENT_DISABLED_TOOLS", "sap_pr_submit")
    monkeypatch.setenv("SAP_BACKEND", "mock")
    settings = get_settings(reload=True)
    settings.ensure_dirs()
    load_all_tools()

    actor = ActorContext.local_operator(
        subject="ops@firma.test", tenant=settings.sap.tenant,
        roles=("PURCHASER", "APPROVER"),
        company_code=settings.sap.company_code, plant=settings.sap.plant,
        purchasing_org=settings.sap.purch_org,
    )

    visible = visible_tool_names(domains_for_packs(("bootstrap", "procurement_write")), actor)
    assert "sap_pr_submit" not in visible, "kapatilan tool modele gosterilmemeli"
    assert "sap_pr_prepare" in visible, "digerleri etkilenmemeli"

    ctx = ToolContext(settings=settings, sap=build_backend(settings), actor=actor)
    payload, is_error = execute_tool(
        "sap_pr_submit",
        {"items": [{"material_id": "X", "quantity": 1}], "idempotency_key": "k:v1"},
        ctx,
    )
    body = json.loads(payload)
    assert is_error
    assert body["denial_code"] == "TOOL_DISABLED"

    get_settings(reload=True)  # sonraki testler icin ortami geri al
