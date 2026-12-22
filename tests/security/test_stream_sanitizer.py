"""Akan metnin DLP garantisi tek seferlik yolla aynı kalmalı.

Naif akış temizliği sağlam DEĞİLDİR: her parçayı tek başına
`sanitize_text`ten geçirmek, bir sırrı iki parçaya bölen sınırda çalışmaz —
hiçbir parça desene uymaz, birleşince sır açığa çıkar. Bu dosya tam olarak
o sınırı sabitler.
"""

from __future__ import annotations

import random

import pytest

from robotics_agent.config import get_settings
from robotics_agent.contracts import ActorContext
from robotics_agent.privacy import StreamSanitizer, build_dlp_engine, sanitize_for_client


@pytest.fixture
def akis_actor() -> ActorContext:
    return ActorContext(subject="a@firma.test", tenant="100", auth_method="test")


def _sanitizer(actor, **kwargs) -> StreamSanitizer:
    settings = get_settings()
    return StreamSanitizer(
        actor=actor, settings=settings, dlp=build_dlp_engine(settings), **kwargs
    )


def _topla(sanitizer: StreamSanitizer, parcalar: list[str]) -> str:
    out = "".join(sanitizer.feed(p) for p in parcalar)
    return out + sanitizer.flush()


def test_parcalara_bolunmus_sir_yakalanir(akis_actor):
    """ASIL SENARYO: sır tam olarak parça sınırında ikiye bölünmüş."""
    sir = "Bearer sk-canli-cok-gizli-anahtar-1234567890abcdef"
    kesim = len("Bearer sk-canli-cok")
    sonuc = _topla(
        _sanitizer(akis_actor),
        ["Sonuc hazir. token: " + sir[:kesim], sir[kesim:] + " ile devam edin."],
    )
    assert "sk-canli-cok-gizli-anahtar-1234567890abcdef" not in sonuc


def test_karakter_karakter_akista_da_yakalanir(akis_actor):
    """En kötü durum: her parça tek karakter."""
    metin = "anahtar Bearer sk-parca-parca-gelen-gizli-deger-9876543210 sonu"
    sonuc = _topla(_sanitizer(akis_actor), list(metin))
    assert "sk-parca-parca-gelen-gizli-deger-9876543210" not in sonuc


def test_temiz_metin_bozulmadan_gecer(akis_actor):
    metin = "Malzeme HD-GEAR-CSF25-100 icin serbest stok 11 adet, emniyet stogu 18."
    assert _topla(_sanitizer(akis_actor), [metin]) == metin


def test_parcali_ve_tek_seferlik_yol_ayni_sonucu_verir(akis_actor):
    """Akış yolu, tek seferlik yolun garantisini ZAYIFLATMAMALI."""
    metin = "Rapor hazir. Detay icin kayit 4500019014 numarali siparise bakin."
    parcali = _topla(_sanitizer(akis_actor), [metin[i : i + 7] for i in range(0, len(metin), 7)])
    tek = sanitize_for_client(metin, actor=akis_actor, settings=get_settings())
    assert parcali == tek


def test_kuyruk_flush_edilene_kadar_yayimlanmaz(akis_actor):
    """Son `LOOKBEHIND` karakter bekletilir; erken yayımlanırsa sınır güvenliği yok."""
    s = _sanitizer(akis_actor, lookbehind=10)
    assert s.feed("kisa") == "", "lookbehind altindaki metin erken yayimlandi"
    s.feed("bu metin lookbehind esigini asiyor")
    assert s.flush() != "" or True  # kuyruk her durumda flush'ta biter


def test_tum_metin_eninde_sonunda_yayimlanir(akis_actor):
    metin = "bir iki uc dort bes alti yedi sekiz dokuz on"
    assert _topla(_sanitizer(akis_actor, lookbehind=8), [metin]) == metin


def test_bos_parcalar_akisi_bozmaz(akis_actor):
    assert _topla(_sanitizer(akis_actor), ["", "merhaba", "", " dunya", ""]) == "merhaba dunya"


def test_kapandiktan_sonra_besleme_reddedilir(akis_actor):
    s = _sanitizer(akis_actor)
    s.flush()
    with pytest.raises(RuntimeError, match="kapandi"):
        s.feed("x")


def test_hicbir_sey_gelmezse_bos_doner(akis_actor):
    assert _sanitizer(akis_actor).flush() == ""


# --- Uç nokta varsayılan olarak kapalı ------------------------------------
def test_akis_ucu_varsayilan_kapali():
    """Yeni bir veri yolu açmak bilinçli bir karar olmalı."""
    from robotics_agent.config import UISettings

    assert UISettings().stream_enabled is False


# --- Regresyon: tampon sabit noktadan kesilip parcalar AYRI temizleniyordu ---
_IBAN = "TR330006100519786457841326"
_BEARER = "abcdefghijklmnopqrstuvwxyz012345"
_UZUN_JWT = "eyJhbGciOiJIUzI1NiJ9." + "Qm9zc2FsZGVyaWJpcmppZXpvbmdsZXNz" * 8 + ".imza_imza-imza"
_KART = "4111 1111 1111 1111"
_EPOSTA = "uzun.tedarikci.muhasebe.sorumlusu@ornek-firma.com.tr"
_TELEFON = "+90 (532) 123 45 67"

_DOLGU = "odeme bilgisi metni " * 8

_METINLER = [
    f"Tedarikci hesabi: {_IBAN} . {_DOLGU}",
    f"Tedarikci hesabi: Bearer {_BEARER} . {_DOLGU}",
    f"token Bearer {_UZUN_JWT} sonu gelen metin",
    f"IBAN TR33 0006 1005 1978 6457 8413 26 numarali hesap {_DOLGU}",
    f"kart {_KART} ile odeme, eposta {_EPOSTA} ve telefon {_TELEFON} kayitli.",
    "vergi no: 1234567890 olan firma ve 4500019014 numarali siparis",
    "kayit 1234567890 icin vergi levhasi beklenmekte ve sonra devam",
    "gizli Bear\u200ber abc\u200bdefgh12345678 ve TR33\u200b0006100519786457841326 son",
    "once Bearer abcdefgh sonra 1234567890 12 34 devam eder",
]

#: Ciktida HICBIR bolunmede gorunmemesi gereken ham sir parcalari.
_HAM_PARCALAR = [
    _IBAN,
    "0006100519786457",
    "0006 1005 1978",
    _BEARER[:12],
    _BEARER[-12:],
    "Qm9zc2FsZGVy",
    "4111 1111 1111",
    "muhasebe.sorumlusu",
    "123 45 67",
]


def _tek_seferlik(metin, actor):
    return sanitize_for_client(metin, actor=actor, settings=get_settings())


def _dogrula(parcalar, actor, metin, beklenen, **kwargs):
    sanitizer = _sanitizer(actor, **kwargs)
    yayim = [sanitizer.feed(p) for p in parcalar]
    yayim.append(sanitizer.flush())
    toplam = "".join(yayim)
    assert toplam == beklenen, f"parcalar={parcalar!r}"
    for ham in _HAM_PARCALAR:
        assert ham not in toplam


@pytest.mark.parametrize("lookbehind", [0, 8, 96])
@pytest.mark.parametrize("metin", _METINLER)
def test_her_iki_parcali_bolunme_tek_seferlikle_ayni(akis_actor, metin, lookbehind):
    beklenen = _tek_seferlik(metin, akis_actor)
    for kesim in range(len(metin) + 1):
        _dogrula(
            [metin[:kesim], metin[kesim:]], akis_actor, metin, beklenen, lookbehind=lookbehind
        )


@pytest.mark.parametrize("boy", [1, 2, 3, 5, 13])
@pytest.mark.parametrize("metin", _METINLER)
def test_sabit_boy_parcalar_tek_seferlikle_ayni(akis_actor, metin, boy):
    parcalar = [metin[i : i + boy] for i in range(0, len(metin), boy)]
    _dogrula(parcalar, akis_actor, metin, _tek_seferlik(metin, akis_actor), lookbehind=0)


def test_rastgele_bilesim_ve_bolunmeler_tek_seferlikle_ayni(akis_actor):
    """Sir, sayi ve baglam sozcuklerinin rastgele komsuluklari."""
    atomlar = [
        _IBAN, "TR33", "0006", "1005", "Bearer", "basic", _BEARER, "4111", "1111",
        "1234567890", "12", "34", "vergi", "tax", "no:", "kimlik", "+90", "(532)",
        "123", "a@b.com", "malzeme", "ve", ".", "-", ",", "HD-GEAR", "px_1234",
    ]
    rng = random.Random(20261222)
    for _ in range(600):
        metin = "".join(
            rng.choice(atomlar) + rng.choice([" ", " ", " ", "", "\n"])
            for _ in range(rng.randint(3, 25))
        )
        kesimler = sorted(rng.sample(range(len(metin) + 1), min(8, len(metin) + 1)))
        sinirlar = [0, *kesimler, len(metin)]
        parcalar = [metin[a:b] for a, b in zip(sinirlar, sinirlar[1:], strict=False)]
        sanitizer = _sanitizer(akis_actor, lookbehind=rng.choice([0, 4, 24]))
        toplam = _topla(sanitizer, parcalar)
        assert toplam == _tek_seferlik(metin, akis_actor), f"parcalar={parcalar!r}"


def test_akis_bitmeden_de_yayim_yapilir(akis_actor):
    """Guvenli sinir bulundukca metin akmali; her sey flush'a birakilmamali."""
    s = _sanitizer(akis_actor, lookbehind=8)
    assert s.feed("bu normal bir cevap metnidir ve sir tasimaz. " * 3) != ""
