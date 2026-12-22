"""Tek runtime + saglayici-bagimsiz model katmaninin davranis testleri.

Hicbiri canli API anahtari istemez: ``FakeModelProvider`` gercek runtime'i
surer. Test edilen sey model kalitesi degil, **guvenlik ve maliyet
degismezleri**:

  * modelin onerdigi her cagri `execute_tool` uzerinden gecer,
  * yetkisiz/bilinmeyen tool fail-closed reddedilir,
  * cok domainli istek tek provider dongusu kullanir,
  * ayni call_id iki kez gelirse mutating tool bir kez calisir,
  * D2 maskelenmeden, D3 hicbir zaman saglayiciya gitmez.
"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from certaops.providers import (
    FakeModelProvider,
    ModelRequest,
    ModelTimeoutError,
)
from certaops.providers.fake import reply, tool_call
from certaops.runtime import SAPAgentRuntime


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("SAP_BACKEND", "mock")
    monkeypatch.setenv("MODEL_PROVIDER", "fake")
    monkeypatch.setenv("AGENT_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("AGENT_DIRECT_ANSWERS", "true")
    # Eski testlerin provider senaryolari yalniz ana yanit dongusunu surer.
    # Model-router davranisi asagidaki ozel testlerde acikca etkinlestirilir.
    monkeypatch.setenv("AGENT_ROUTER_MODEL_FALLBACK", "false")
    monkeypatch.setenv("SAP_DRY_RUN", "true")
    # Bu modul gelecek write paketinin tekrar/timeout degismezlerini de sinar.
    # Urun varsayilani baska testlerde read-only olarak dogrulanir.
    monkeypatch.setenv("SAP_READ_ONLY", "false")
    from robotics_agent.config import get_settings

    return get_settings(reload=True)


def build(env, script, *, roles=("VIEWER", "PURCHASER"), **kwargs):
    from robotics_agent.contracts import ActorContext

    provider = FakeModelProvider(script)
    actor = ActorContext.local_operator(
        subject="test-user", tenant=env.sap.tenant, roles=roles
    )
    runtime = SAPAgentRuntime(env, provider=provider, actor=actor, **kwargs)
    return runtime, provider


# --- 2. Cok domainli istek TEK provider dongusu kullanir --------------------






def test_guncel_sap_sorgusunda_aracsiz_model_metni_reddedilir(env):
    configured = replace(
        env, agent=replace(env.agent, direct_answers_enabled=False)
    )
    runtime, provider = build(
        configured, [reply("Yetkim yok; stok aracina erisimim yok.")]
    )

    turn = runtime.chat("4500000015 malzeme stoku ne durumda")

    assert provider.last_request.tool_choice == "required"
    assert not turn.tool_calls
    assert "Yetkim yok" not in turn.text
    assert "Veri dogrulanmadi" in turn.text
    assert turn.needs_review






# --- 3. Yetkisiz tool modele HIC gosterilmez --------------------------------
def test_yetkisiz_pr_submit_modele_gosterilmez(env):
    runtime, provider = build(env, [reply("ok")], roles=("VIEWER",))
    runtime.chat("HD-GEAR-CSF25-100 icin satinalma talebi olustur")
    offered = provider.offered_tools()
    assert "sap_pr_submit" not in offered
    assert "sap_pr_prepare" not in offered




# --- 4. Bilinmeyen tool fail-closed -----------------------------------------


def test_gorunmeyen_ama_kayitli_tool_da_reddedilir(env):
    """VIEWER icin gorunmeyen bir tool'u model onerirse calistirilmaz."""
    runtime, provider = build(
        env, [tool_call("sap_pr_submit", {"items": [], "idempotency_key": "k"}), reply("ok")],
        roles=("VIEWER",),
    )
    turn = runtime.chat("talep olustur ve gonder")
    assert turn.tool_calls[0].is_error is True
    assert json.loads(turn.tool_calls[0].result)["denial_code"] == "TOOL_NOT_AVAILABLE"


# --- 7/8. DLP: D2 maskelenir, D3 saglayiciya gitmez -------------------------


def test_d3_veri_saglayiciya_gonderilmez(env, monkeypatch):
    """DLP reddi tool seviyesinde olur; ham D3 hicbir kosulda modele gitmez."""
    import certaops.runtime.agent as runtime_module

    original = runtime_module.execute_tool
    leaked = {"iban": "TR330006100519786457841326", "tax_no": "1234567890"}

    def fake_execute(name, arguments, ctx):
        payload, is_error = original(name, arguments, ctx)
        body = json.loads(payload)
        assert "TR330006100519786457841326" not in json.dumps(body, ensure_ascii=False)
        return payload, is_error

    monkeypatch.setattr(runtime_module, "execute_tool", fake_execute)
    runtime, provider = build(
        env,
        [tool_call("sap_material_360", {"material_id": "HD-GEAR-CSF25-100"}), reply("ok")],
    )
    runtime.chat("malzeme detayi ve tedarikci skorlari")
    sent = "\n".join(provider.sent_function_results())
    assert leaked["iban"] not in sent


# --- 9. Ayni call_id iki kez -> tool bir kez calisir ------------------------


def test_mutating_tool_ayni_turda_iki_farkli_call_id_ile_de_tekrarlanmaz(env, monkeypatch):
    calls: list[str] = []
    import certaops.runtime.agent as runtime_module

    original = runtime_module.execute_tool

    def spy(name, arguments, ctx):
        calls.append(name)
        return original(name, arguments, ctx)

    monkeypatch.setattr(runtime_module, "execute_tool", spy)
    args = {
        "items": [{"material_id": "HD-GEAR-CSF25-100", "quantity": 1}],
        "idempotency_key": "test:dedup:v2",
    }

    def script(_request: ModelRequest):
        if len(calls) == 0:
            return tool_call("sap_pr_submit", args, call_id="c1")
        if len(calls) == 1:
            return tool_call("sap_pr_submit", args, call_id="c2")
        return reply("bitti")

    runtime, _ = build(env, script, roles=("PURCHASER",))
    runtime.chat("satinalma talebi olustur ve proje etkisini de yaz")
    assert calls.count("sap_pr_submit") == 1


# --- 10. Saglayici timeout'u SAP islemini tekrarlamaz -----------------------
def test_saglayici_timeouti_sap_yazmasini_tekrarlamaz(env, monkeypatch):
    calls: list[str] = []
    import certaops.runtime.agent as runtime_module

    original = runtime_module.execute_tool

    def spy(name, arguments, ctx):
        calls.append(name)
        return original(name, arguments, ctx)

    monkeypatch.setattr(runtime_module, "execute_tool", spy)

    args = {
        "items": [{"material_id": "HD-GEAR-CSF25-100", "quantity": 1}],
        "idempotency_key": "test:timeout:v1",
    }
    provider = FakeModelProvider(
        [tool_call("sap_pr_submit", args)],
        raise_on=ModelTimeoutError("gecikme", provider="fake"),
        raise_after=1,
    )
    from robotics_agent.contracts import ActorContext

    runtime = SAPAgentRuntime(
        env,
        provider=provider,
        actor=ActorContext.local_operator(
            subject="u", tenant=env.sap.tenant, roles=("PURCHASER",)
        ),
    )
    turn = runtime.chat("satinalma talebi olustur ve proje maliyet etkisini de yaz")
    assert calls.count("sap_pr_submit") == 1, "timeout tool'u tekrarlamamali"
    assert turn.needs_review is True
    assert turn.stop_reason == "provider_error"
