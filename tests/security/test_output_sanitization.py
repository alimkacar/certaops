"""Cikti temizleme sozlesmesi (OWASP LLM02 / LLM05).

Basari yolunda DLP zaten calisiyordu. Bu testler **hata yolunu** ve **model
cevabini** kapsar; ikisi de eskiden filtresizdi:

  - LLM02 Sensitive Information Disclosure: hassas veri prompt'tan VE ciktidan
    temizlenmeli. Hata govdesi de bir ciktidir.
  - LLM05 Improper Output Handling: model bir kullanici gibi gorulmeli
    (zero-trust); cevabi dogrulanmadan asagi akise verilmemeli.

Bu dosyadaki her test, duzeltmeden ONCE kirmizi idi.
"""

from __future__ import annotations

import pytest

from robotics_agent.adapters.sap import SAPError
from robotics_agent.tools import ToolContext, execute_tool, load_all_tools
from robotics_agent.tools.registry import REGISTRY

# Gercek bir SAP hata govdesinde bulunabilecek degerler.
IBAN = "TR330006100519786457841326"
EPOSTA = "muhasebe@acme-robotik.com"
VKN = "1234567890"
HASSAS = (
    f"Tedarikci V-100 (iletisim: {EPOSTA}, IBAN {IBAN}) icin odeme blokaji var. "
    f"Vergi no: {VKN} (VKN). Fatura 5105551 tutari 1.190,00 EUR."
)


@pytest.fixture(autouse=True)
def _tools():
    load_all_tools()


@pytest.fixture
def ctx(settings, purchaser) -> ToolContext:
    return ToolContext(settings=settings, actor=purchaser)


def _patch_handler(name: str, handler):
    """Bir tool'un handler'ini gecici olarak degistirir."""
    import dataclasses

    base = REGISTRY[name]
    REGISTRY[name] = dataclasses.replace(base, handler=handler)
    return base


def _restore(name: str, base) -> None:
    REGISTRY[name] = base


def _run_failing(ctx: ToolContext, exc: Exception) -> str:
    def handler(ctx, **kw):
        raise exc

    base = _patch_handler("sap_supplier_score_360", handler)
    try:
        payload, is_error = execute_tool("sap_supplier_score_360", {"vendor_ids": ["V-100"]}, ctx)
    finally:
        _restore("sap_supplier_score_360", base)
    assert is_error
    return payload


def _leaks(text: str) -> list[str]:
    return [needle for needle in (IBAN, EPOSTA, VKN) if needle in text]


# ---------------------------------------------------------------------------
# LLM02 - hata govdesi modele ham gitmemeli
# ---------------------------------------------------------------------------
def test_sap_hatasi_modele_ham_gitmez(ctx):
    payload = _run_failing(ctx, SAPError(HASSAS, code="ME_SUPPLIER_BLOCKED"))
    assert _leaks(payload) == [], f"hassas deger DLP'siz modele ulasti: {_leaks(payload)}"












# ---------------------------------------------------------------------------
# LLM05 - model cevabi zero-trust ile ele alinmali
# ---------------------------------------------------------------------------
def test_model_cevabi_istemciye_verilmeden_once_temizlenir(settings, purchaser):
    """Model ciktisi bir kullanici girdisi gibi gorulmeli (zero-trust).

    Model normalde D3 gormez ama prompt injection veya model hatasi sonucu
    cevabina hassas veri yazabilir. Son kapi burasidir.

    Dikkat: `client` sink'i `model` sink'inden **bilerek daha gevsektir**.
    Veri minimizasyonu modele uygulanir (fiyati hesaplamak icin e-postaya
    ihtiyaci yok); yetkili insan operatore uygulanmaz. Bu yuzden burada
    beklenen sey "her sey maskelensin" degil, "D3 gecmesin"dir.
    """
    from robotics_agent.privacy import sanitize_for_client

    temiz = sanitize_for_client(
        f"Tedarikci IBAN'i {IBAN}, vergi no {VKN} (VKN).",
        actor=purchaser,
        settings=settings,
    )
    assert IBAN not in temiz, "D3 banka bilgisi istemciye ham gitmemeli"
    assert VKN not in temiz, "D3 vergi kimligi istemciye ham gitmemeli"
    assert "Tedarikci" in temiz, "is metni korunmali"


def test_yetkisiz_actor_icin_d3_tokenlestirilir(settings, purchaser):
    """PURCHASER `sap.data.restricted` tasimaz -> D3 tokenlestirilir."""
    from robotics_agent.contracts import SCOPE_DATA_RESTRICTED
    from robotics_agent.privacy import sanitize_for_client

    assert not purchaser.has_scope(SCOPE_DATA_RESTRICTED), "test on kosulu"
    temiz = sanitize_for_client(f"IBAN {IBAN}", actor=purchaser, settings=settings)
    assert IBAN not in temiz
