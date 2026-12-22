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






def test_temiz_metin_bozulmadan_gecer(akis_actor):
    metin = "Malzeme HD-GEAR-CSF25-100 icin serbest stok 11 adet, emniyet stogu 18."
    assert _topla(_sanitizer(akis_actor), [metin]) == metin














# --- Regresyon: tampon sabit noktadan kesilip parcalar AYRI temizleniyordu ---
_IBAN = "TR330006100519786457841326"
_BEARER = "abcdefghijklmnopqrstuvwxyz012345"





def _tek_seferlik(metin, actor):
    return sanitize_for_client(metin, actor=actor, settings=get_settings())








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
