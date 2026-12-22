"""Arayuzden ayar degistirme yuzeyinin guvenlik sozlesmesi.

Bu dosyanin sabitledigi sey su: bir tarayici ucu, deployment'i guvensiz hale
GETIREMEZ. Uc bagimsiz savunma var ve her biri tek basina yeterli olmali:

  1. izin listesi   -- kimlik, SAP kimlik bilgisi, egress ve maskeleme
                       anahtarlari bu ucdan hic gorunmez
  2. mandal         -- yeni bir uretim engeli doguran degisiklik reddedilir
  3. iki kisi       -- sonuc doguran ayar ikinci bir kimligin onayini ister

Bir savunmayi kaldiran bir degisiklik bu dosyayi kirmali.
"""
from __future__ import annotations

import pytest

from robotics_agent.config import get_settings
from robotics_agent.contracts import ActorContext
from robotics_agent.runtime_config import (
    SETTABLE,
    ConfigRefused,
    ConfigService,
)


@pytest.fixture
def env(monkeypatch, tmp_path):
    # CI, gercek SAP'a yazmayi savunma katmani olarak ortamdan kilitler.
    # Bu dosyanin varsayilan vakalari ise kilitsiz runtime-config davranisini
    # sinar; ortam onceligi asagidaki ozel testlerde ayrica dogrulanir.
    from robotics_agent.runtime_config import store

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
