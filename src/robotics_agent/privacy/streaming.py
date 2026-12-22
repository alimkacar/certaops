"""Akan (streaming) metin icin sinir-guvenli DLP.

Sorun
-----
Model yaniti parca parca gelir. Her parcayi tek basina `sanitize_text`ten
gecirip yollamak **ses gibi gorunen ama saglam olmayan** bir cozumdur: bir
sirri iki parcaya bolen bir sinir, hicbir parcada desene uymaz.

    parca 1: "...token: Bearer sk-ab"
    parca 2: "cdef1234567890..."

Ikisi de ayri ayri temizdir; birlestirildiginde sir aciga cikmistir. Ayni
sey IBAN, kart numarasi ve e-posta icin de gecerlidir.

Cozum
-----
Metni sabit bir noktadan kesmek de saglam degildir: kesim bir IBAN'in veya
Bearer token'in ortasina denk gelirse iki yari AYRI temizlenir ve ikisi de
ham cikar. Bu yuzden `StreamSanitizer` yalnizca **guvenli sinirda** keser:

  1. Sinir bir bosluktan hemen sonradir.
  2. Bosluktan onceki son karakter hicbir desenin bosluk uzerinden devam
     edebilecegi bir karakter degildir (rakam, buyuk A-Z, `()+-`) ve son
     sozcuk `bearer`/`basic` degildir. E-posta ve token desenleri bosluk
     icermez; uzunluklari sinirsiz olsa da bolunmezler.
  3. On ekin sonunda, sonradan gelecek bir baglam sozcuguyle ("vergi")
     yeniden siniflanabilecek uzun sayi yoktur.

Guvenli sinir yoksa metin bekletilir; en kotu durumda her sey `flush`ta
cikar. Gecikme kabul edilebilir, sizinti edilemez.

Onceki parcalar temizlemeye **baglam** olarak geri verilir (vergi numarasi
karari cevredeki sozcuklere bakar); yayimlanan sey yalnizca yeni kisimdir.
Boylece parcalarin birlesimi tek seferlik `sanitize_text` ciktisina esittir.
"""

from __future__ import annotations

import re
from typing import Any

from ..contracts import ActorContext
from .dlp import _BEARER, _IBAN, _INVISIBLE
from .output import REDACTED, sanitize_text

#: Ek temkin payi: tamponun sonundaki bu kadar karakter her zaman bekletilir.
#: Guvenligi saglayan bu pay degil, `_sinir_guvenli` kuralidir.
LOOKBEHIND = 96

#: Baglam olarak saklanan temizlenmis metnin asgari uzunlugu. DLP'nin en genis
#: baglam penceresinden (vergi no: 32 karakter) rahatca buyuktur.
_BAGLAM_UZUNLUGU = 64

#: Bir adayin pahali (tam temizleme gerektiren) denetimi icin ust sinir.
_AZAMI_DENEME = 8

_BEARER_SOZCUGU = re.compile(r"(?i)\b(?:bearer|basic)$")
_UZUN_SAYI = re.compile(r"\d{10}")
#: Vergi baglami eslesmenin 16 karakter sonrasina bakar; bu pay ondan genistir.
_SAYI_PENCERESI = 96


def _desen_surebilir(metin: str, son: int) -> bool:
    """`metin[:son]` bosluk uzerinden devam edebilecek bir desenin ortasinda mi?

    Geriye dogru yurunur ve on ek kopyalanmaz: her bosluk bir aday oldugu icin
    kopyalamak uzun akislarda karesel maliyet uretirdi.
    """
    i = son - 1
    while i >= 0 and (metin[i].isspace() or _INVISIBLE.match(metin[i])):
        i -= 1
    if i < 0:
        return False
    karakter = metin[i]
    if karakter.isdigit() or "A" <= karakter <= "Z" or karakter in "()+-":
        return True
    sozcuk: list[str] = []
    while i >= 0 and len(sozcuk) < 7:
        if not _INVISIBLE.match(metin[i]):
            sozcuk.append(metin[i])
        i -= 1
    return _BEARER_SOZCUGU.search("".join(reversed(sozcuk))) is not None


def _sayi_bekliyor(onek: str) -> bool:
    """Arkadan gelecek "vergi" gibi bir sozcuk on ekteki bir sayiyi D3 yapabilir mi?

    Denetim HAM metinde yapilir: temizlenmis on ekte sayiyi telefon/e-posta
    kurali yutmus olabilir, oysa tam metinde vergi kurali onlardan once
    calisir. Vergi kuralindan once metni kisaltan uzun desenler (token, IBAN)
    burada da kisaltilir ki pencere gercek mesafeyi olcsun.
    """
    govde = _IBAN.sub("*", _BEARER.sub("*", _INVISIBLE.sub("", onek)))
    return _UZUN_SAYI.search(govde[-_SAYI_PENCERESI:]) is not None


class StreamSanitizer:
    """Parca parca gelen metni sinir-guvenli sekilde temizleyip yayimlar.

    Kullanim::

        s = StreamSanitizer(actor=actor, settings=settings, dlp=dlp)
        for chunk in provider_stream:
            out = s.feed(chunk)
            if out:
                yield out
        yield s.flush()
    """

    def __init__(
        self,
        *,
        actor: ActorContext,
        settings: Any = None,
        dlp: Any = None,
        sink: str = "client",
        purpose: str = "",
        lookbehind: int = LOOKBEHIND,
    ) -> None:
        self._actor = actor
        self._settings = settings
        self._dlp = dlp
        self._sink = sink
        self._purpose = purpose
        self._lookbehind = max(0, lookbehind)
        self._buffer = ""
        # Yayimlanmis son ham parcalar; yalniz temizleme baglami olarak kullanilir.
        self._context: list[str] = []
        self._closed = False

    def feed(self, chunk: str) -> str:
        """Yeni parcayi alir; yayimlanabilir temiz metni dondurur (bos olabilir)."""
        if self._closed:
            raise RuntimeError("Akis kapandi; feed cagrilamaz.")
        if not chunk:
            return ""
        self._buffer += chunk
        context = "".join(self._context)
        context_out = self._clean(context)
        pencere = context + self._buffer
        denemeler = 0
        for cut in range(len(self._buffer) - self._lookbehind, 0, -1):
            if not self._buffer[cut - 1].isspace():
                continue
            if _desen_surebilir(pencere, len(context) + cut):
                continue
            onek = pencere[: len(context) + cut]
            if _sayi_bekliyor(onek):
                continue
            temiz = self._clean(onek)
            denemeler += 1
            if self._sinir_guvenli(temiz, context_out):
                self._remember(self._buffer[:cut])
                self._buffer = self._buffer[cut:]
                return temiz[len(context_out) :]
            if denemeler >= _AZAMI_DENEME:
                break
        return ""

    def flush(self) -> str:
        """Akis bitti: bekletilen kuyrugu temizleyip dondurur."""
        self._closed = True
        tail, self._buffer = self._buffer, ""
        if not tail:
            return ""
        context = "".join(self._context)
        context_out = self._clean(context)
        temiz = self._clean(context + tail)
        if not temiz.startswith(context_out):
            # Olmamasi gereken durum: fail-closed, ham kuyruk disariya cikmaz.
            return REDACTED
        return temiz[len(context_out) :]

    @staticmethod
    def _sinir_guvenli(temiz: str, context_out: str) -> bool:
        if not temiz.startswith(context_out) or temiz == REDACTED:
            return False
        # Temizleme onceki kurallarin ciktisi uzerinde de calisir: maskeleme
        # sonrasi son karakter yeniden denetlenir. Uretilen takma kimlikler de
        # rakam dizisi tasiyabilir ve vergi kuralina yeniden takilabilir.
        if _desen_surebilir(temiz, len(temiz)):
            return False
        return _UZUN_SAYI.search(temiz[-_SAYI_PENCERESI:]) is None

    def _remember(self, segment: str) -> None:
        self._context.append(segment)
        while (
            len(self._context) > 1
            and len(self._clean("".join(self._context[1:]))) >= _BAGLAM_UZUNLUGU
        ):
            self._context.pop(0)

    def _clean(self, text: str) -> str:
        if not text:
            return ""
        return sanitize_text(
            text,
            actor=self._actor,
            sink=self._sink,  # type: ignore[arg-type]
            settings=self._settings,
            dlp=self._dlp,
            purpose=self._purpose,
        )
