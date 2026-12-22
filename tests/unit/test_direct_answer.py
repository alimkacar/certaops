"""Modeli atlayan dogrudan yanit yolunun davranis testleri.

Test edilen sey "metin guzel mi" degil, **sinirlar**:
  - kisayol tetiklendiginde LLM'e HIC istek gitmemeli,
  - allowlist disindaki hicbir tool modeli atlayamamali,
  - belirsiz/karmasik sorularda normal LLM akisina dusulmeli,
  - policy reddi veya hata dogrudan yanit olarak sunulmamali.
"""

from __future__ import annotations

import pytest

from robotics_agent.core.direct import (
    DIRECT_ANSWER_TOOLS,
    match_shortcut,
)


class ModelForbidden:
    """Cagrilirsa testi dusuren saglayici.

    Kisayol yolunun **hicbir** saglayici istegi uretmedigini kanitlar:
    SAP verisi surecin disina cikmaz.
    """

    name = "forbidden"
    model = "none"

    def generate(self, _request):
        raise AssertionError(
            "Model cagrildi: dogrudan yanit yolu calismadi, veri saglayiciya cikti."
        )

    def close(self):
        return None


@pytest.fixture
def agent(monkeypatch, tmp_path):
    monkeypatch.setenv("SAP_BACKEND", "mock")
    monkeypatch.setenv("MODEL_PROVIDER", "fake")
    monkeypatch.setenv("AGENT_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("AGENT_DIRECT_ANSWERS", "true")

    from certaops.runtime import SAPAgentRuntime
    from robotics_agent.config import get_settings

    return SAPAgentRuntime(get_settings(reload=True), provider=ModelForbidden())


# --- Kisayol: model hic cagrilmaz -------------------------------------------
@pytest.mark.parametrize(
    "message",
    [
        "HD-GEAR-CSF25-100 stok durumu",
        "stok: HD-GEAR-CSF25-100",
        "malzeme bilgisi HD-GEAR-CSF25-100",
        "4500019014 numarali siparisin faturasi kesildi mi?",
        "baglanti durumu",
        "sap yetenekler",
        "SAP bağlantısı sağlıklı mı?",
        "SAP sisteminin desteklediği servisleri ve yetenekleri listele.",
        "HD-GEAR-CSF25-100 numaralı malzemenin detaylarını göster.",
        "4500019014 numaralı siparişin durumu",
        "TG ile başlayan malzemeleri ara.",
        "1. HD-GEAR-CSF25-100 numaralı malzemenin stok durumunu göster.",
        "4500000015 malzeme stoku ne durumda",
        "4500000015 malzeme stoğu ne durumda",
        "4500000015 malzeme soku ne durumda",
        "5105600118 numaralı tedarikçi faturasının durumunu göster.",
    ],
)
def test_kisayol_modeli_hic_cagirmaz(agent, message):
    turn = agent.chat(message)
    assert turn.direct_answer is True
    assert turn.direct_answer_reason == "shortcut"
    assert turn.model_calls == 0, "SAP verisi LLM API'sine gitmemeliydi"
    assert turn.text.strip()
    assert turn.input_tokens == 0 and turn.output_tokens == 0




@pytest.mark.parametrize(
    ("message", "tool", "arguments"),
    [
        ("SAP bağlantısı sağlıklı mı?", "sap_connection_health", {}),
        (
            "SAP sisteminin desteklediği servisleri ve yetenekleri listele.",
            "sap_discover_capabilities",
            {},
        ),
        (
            "21 numaralı malzemenin detaylarını göster.",
            "sap_material_360",
            {"material_id": "21"},
        ),
        (
            "4500000012 numaralı siparişin durumu",
            "sap_purchase_order_360",
            {"po_id": "4500000012"},
        ),
        (
            "TG ile başlayan malzemeleri ara.",
            "sap_search_materials",
            {"query": "TG"},
        ),
        (
            "1. 21 numaralı malzemenin stok durumunu göster.",
            "sap_stock_overview",
            {"material_ids": ["21"]},
        ),
        (
            "4500000015 malzeme stoku ne durumda",
            "sap_stock_overview",
            {"material_ids": ["4500000015"]},
        ),
        (
            "4500000015 malzeme soku ne durumda",
            "sap_stock_overview",
            {"material_ids": ["4500000015"]},
        ),
        (
            "5100000001 numaralı tedarikçi faturasının durumunu göster.",
            "sap_supplier_invoice_status",
            {"invoice_id": "5100000001"},
        ),
    ],
)
def test_canli_test_sorulari_modele_dusmeden_eslenir(message, tool, arguments):
    match = match_shortcut(message)

    assert match is not None
    assert match.tool == tool
    assert match.arguments == arguments








# --- Fail-open: belirsizlikte model devreye girer ---------------------------
@pytest.mark.parametrize(
    "message",
    [
        "stok durumunu getir ve alternatif tedarikci oner",
        "HD-GEAR-CSF25-100 icin talep olustur",
        "merhaba",
        "bu malzemenin stogu nedir? ayrica projeye etkisini de yaz",
    ],
)
def test_belirsiz_soru_modele_duser(agent, message):
    with pytest.raises(AssertionError, match="Model cagrildi"):
        agent.chat(message)








# --- Allowlist bir guvenlik kontroludur -------------------------------------


def test_mutating_tool_allowliste_eklenemez():
    from robotics_agent.contracts import RiskTier
    from robotics_agent.tools.registry import tool

    DIRECT_ANSWER_TOOLS["gecici_yazma_toolu"] = DIRECT_ANSWER_TOOLS["sap_stock_overview"]
    try:
        with pytest.raises(ValueError, match="DIRECT_ANSWER_TOOLS"):

            @tool(
                "gecici_yazma_toolu",
                "test",
                {"type": "object", "properties": {}},
                risk_tier=RiskTier.R3,
                required_scopes=("sap.pr.write",),
                approval_policy="threshold",
                idempotent=True,
            )
            def _handler(ctx):  # pragma: no cover - kayit basarisiz olmali
                return {}
    finally:
        DIRECT_ANSWER_TOOLS.pop("gecici_yazma_toolu", None)
