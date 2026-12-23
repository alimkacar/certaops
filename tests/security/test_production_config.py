"""Uretim profili, salt okunur mod ve ayar mandallari."""

from __future__ import annotations

import json

import httpx
import pytest

from certaops.adapters.bpa import (
    ApprovalRequest,
    BPAApprovalGateway,
)
from certaops.adapters.sap.errors import SAPError
from certaops.config import UnsafeProductionConfig, get_settings
from certaops.contracts import ActorContext
from certaops.core import ApprovalStore, get_state_db
from certaops.core.router import PACKS, domains_for_packs
from certaops.runtime_config import (
    SETTABLE,
    ConfigRefused,
    ConfigService,
)
from certaops.sap import build_backend
from certaops.sap.models import PurchaseRequisitionItem
from certaops.tools import ToolContext, execute_tool, load_all_tools, visible_tool_names
from certaops.tools.registry import REGISTRY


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

    from certaops.config import get_settings
    from certaops.core.router import domains_for_packs
    from certaops.sap import build_backend
    from certaops.tools import (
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
        subject="ops@firma.test",
        tenant=settings.sap.tenant,
        roles=("PURCHASER", "APPROVER"),
        company_code=settings.sap.company_code,
        plant=settings.sap.plant,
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


@pytest.fixture(autouse=True)
def _tools_loaded():
    load_all_tools()


def _all_domains() -> frozenset[str]:
    return domains_for_packs(tuple(PACKS))


def test_read_only_catalog_never_exposes_mutating_tools(settings):
    actor = ActorContext.local_operator(
        subject="lead@firma.test",
        tenant=settings.sap.tenant,
        roles=("BUYER_LEAD", "AUDITOR"),
        company_code=settings.sap.company_code,
        plant=settings.sap.plant,
        purchasing_org=settings.sap.purch_org,
    )
    names = visible_tool_names(_all_domains(), actor, settings=settings)

    assert "sap_pr_submit" not in names
    assert "sap_pr_prepare" in names
    assert all(not REGISTRY[name].risk_tier.is_mutating for name in names)


def test_backend_direct_write_is_blocked_in_simulator_too(settings):
    sap = build_backend(settings)
    draft = sap.prepare_purchase_requisition(
        [PurchaseRequisitionItem(material_id="SFT-SCN-270", quantity=1)]
    )
    with pytest.raises(SAPError) as exc:
        sap.submit_purchase_requisition(draft, external_reference="readonly:direct:v1")
    assert exc.value.code == "READ_ONLY_MODE"


@pytest.fixture
def env(monkeypatch, tmp_path):
    # CI, gercek SAP'a yazmayi savunma katmani olarak ortamdan kilitler.
    # Bu dosyanin varsayilan vakalari ise kilitsiz runtime-config davranisini
    # sinar; ortam onceligi asagidaki ozel testlerde ayrica dogrulanir.
    from certaops.runtime_config import store

    monkeypatch.setattr(store, "_SHELL_ENV", frozenset())
    monkeypatch.setenv("AGENT_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("AGENT_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("SAP_BACKEND", "mock")
    monkeypatch.setenv("MODEL_PROVIDER", "fake")
    monkeypatch.delenv("APP_ENV", raising=False)
    # `apply_overrides()` degerleri `os.environ`e yaziyor ve orada kaliyor.
    # Uretimde surec temiz baslar; testte onceki bir vakanin birakti[gi]
    # deger bir sonrakini "zaten bu deger" diye sessizce gecirir.
    for anahtar in SETTABLE:
        monkeypatch.delenv(anahtar, raising=False)
    monkeypatch.setenv("SAP_BACKEND", "mock")
    settings = get_settings(reload=True)
    settings.ensure_dirs()
    yield settings
    get_settings(reload=True)


@pytest.fixture
def admin():
    return ActorContext(subject="admin@firma.test", tenant="100", roles=("PLATFORM_ADMIN",))


# --- 4. Mandal --------------------------------------------------------------
def test_mandal_yeni_uretim_engeli_doguran_degisikligi_reddeder(env, admin, monkeypatch):
    """`dry_run=false` + `approval_gateway=local` projenin kendi engeli.

    Mandal bu kombinasyonu, `APP_ENV` uretim olmasa bile reddeder: arayuz
    yapilandirmayi yalniz guvenli yonde degistirebilir.
    """
    monkeypatch.setenv("AGENT_APPROVAL_GATEWAY", "local")
    ayarlar = get_settings(reload=True)
    with pytest.raises(ConfigRefused) as exc:
        ConfigService(ayarlar).propose("SAP_DRY_RUN", False, actor=admin)
    assert exc.value.code == "WOULD_BREAK_PRODUCTION_GATE"
    assert exc.value.detail, "hangi engelin dogacagi soylenmeli"


# --- 5. Iki kisi kurali -----------------------------------------------------


def test_oneren_kendi_degisikligini_onaylayamaz(env, admin):
    svc = ConfigService(env)
    onerilen = svc.propose("AGENT_APPROVAL_GATEWAY", "bpa", actor=admin)
    with pytest.raises(ConfigRefused) as exc:
        svc.approve(onerilen.change_id, actor=admin)
    assert exc.value.code == "SOD_VIOLATION"


def test_policy_denies_guessed_write_tool_before_handler(settings, purchaser):
    sap = build_backend(settings)
    ctx = ToolContext(settings=settings, sap=sap, actor=purchaser)
    payload, is_error = execute_tool(
        "sap_pr_submit",
        {
            "items": [{"material_id": "SFT-SCN-270", "quantity": 1}],
            "idempotency_key": "readonly:guess:v1",
        },
        ctx,
    )

    assert is_error
    assert json.loads(payload)["denial_code"] == "READ_ONLY_MODE"
    assert sap.find_purchase_requisition_by_reference("readonly:guess:v1") is None
