"""Tenant profili: sirkete ozgu SAP gerceklerinin KOD DEGIL VERI oldugu.

Ayni SAP modulu her sirkette ayni sozlesmeye sahiptir; degisen yapilandirmadir.
Bu dosya sunu sabitler: yeni bir sirkete uyum saglamak icin **kod degismez**,
profil degisir.
"""

from __future__ import annotations

import json

import pytest

from robotics_agent.config import get_settings
from robotics_agent.contracts import ActorContext
from robotics_agent.core.tenant_profile import SapTenantProfile
from robotics_agent.sap import build_backend
from robotics_agent.tools import ToolContext, execute_tool, load_all_tools


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("SAP_BACKEND", "mock")
    monkeypatch.setenv("MODEL_PROVIDER", "fake")
    monkeypatch.setenv("AGENT_STATE_DIR", str(tmp_path / "state"))
    load_all_tools()
    settings = get_settings(reload=True)
    settings.ensure_dirs()
    actor = ActorContext.local_operator(
        subject="ops@firma.test", tenant=settings.sap.tenant, roles=("PURCHASER", "APPROVER"),
        company_code=settings.sap.company_code, plant=settings.sap.plant,
        purchasing_org=settings.sap.purch_org,
    )
    yield settings, actor
    get_settings(reload=True)


# --- Uctan uca: kod degismeden davranis degisiyor -------------------------


def test_eksik_zorunlu_alan_yazmadan_once_engellenir(env):
    """SAP reddetmeden ONCE durdurmak, reddi guzel gostermekten iyidir."""
    settings, actor = env
    ctx = ToolContext(settings=settings, sap=build_backend(settings), actor=actor)
    ctx.profiles.save(
        SapTenantProfile(tenant=actor.tenant, required_fields=("AccountAssignmentCategory",))
    )

    raw, is_error = execute_tool(
        "sap_pr_prepare",
        {"items": [{"material_id": "SFT-SCN-270", "quantity": 1}]},
        ctx,
    )
    body = json.loads(raw)

    assert not is_error, "prepare bir teshis aracidir, patlamaz"
    assert body["submittable"] is False
    assert any("AccountAssignmentCategory" in m for m in body["blocking"])
