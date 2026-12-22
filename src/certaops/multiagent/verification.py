"""Deterministik kanit dogrulayici (modelsiz).

Yanit metnindeki belge no, malzeme kodu, tarih ve sayilar, basarili tool
sonuclarinin JSON yapraklariyla karsilastirilir. Iki taraf ayni ayristiriciyla
normalize edilir (TR/EN sayi ve tarih bicimleri).

Sinir: bu bir **varlik** kontroludur. Degerin sonuclarda gectigini soyler,
dogru nesneyle eslestirildigini ya da cumlenin dogru oldugunu degil.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

__all__ = ["Claim", "Verification", "mark_unsupported", "verify"]

UNVERIFIED_MARK = " [dogrulanmadi]"

_MONTHS = {
    name: number
    for number, names in enumerate(
        (
            "january ocak",
            "february şubat subat",
            "march mart",
            "april nisan",
            "may mayıs mayis",
            "june haziran",
            "july temmuz",
            "august ağustos agustos",
            "september eylül eylul",
            "october ekim",
            "november kasım kasim",
            "december aralık aralik",
        ),
        start=1,
    )
    for name in names.split()
}
_MONTH = "(?P<month>" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + ")"
_SUFFIX = r"(?:['’]\w+|de|da|te|ta|den|dan|ten|tan|ye|ya)?\b"

#: Iddia tasimayan parcalar: liste/baslik numarasi, saat, ic kimlikler, urun adi.
_NOISE_RE = re.compile(
    r"^[ \t]*(?:#{1,6}[ \t]*)?\d{1,3}[.)](?=[ \t])"
    r"|(?:\b|(?<=\dT))\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?"
    r"|\b(?:ev_|px_)[\w-]+|\b(?:inv|corr|exec)-[\w.-]+"
    r"|S/4HANA",
    re.MULTILINE,
)
_DATE_RES = (
    re.compile(r"(?<![\d-])(?P<y>\d{4})-(?P<m>\d{2})-(?P<d>\d{2})(?![\d-])"),
    re.compile(r"(?<![\d.,/])(?P<d>\d{1,2})([./])(?P<m>\d{1,2})\2(?P<y>\d{4})(?!\d)"),
    re.compile(rf"(?<!\d)(?P<d>\d{{1,2}})\s+{_MONTH}{_SUFFIX}(?:\s+(?P<y>\d{{4}}))?", re.I),
    re.compile(rf"\b{_MONTH}\s+(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(?P<y>\d{{4}}))?", re.I),
)
_CODE_RE = re.compile(
    r"(?<![\w-])(?:"
    r"(?=[A-Z0-9_/-]*[A-Z])(?=[A-Z0-9_/-]*\d)[A-Z0-9]+(?:[-_/][A-Z0-9]+)+"
    r"|[A-Z]{1,5}\d{4,}[A-Z0-9]*"
    r")(?!\w)"
)
_NUMBER_RE = re.compile(
    r"(?<!\w)(?<!\d[.,])(?:\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?!\d)(?:[.,]\d+)?|\d+(?:[.,]\d+)*)(?!\d)"
)
#: "4500018821,4500018903" tek bir ondalik sayi degil, iki belge numarasidir.
_JOINED_DOCS_RE = re.compile(r"(?<=\d{8}),(?=\d{8})")
_UNIT_AFTER_RE = re.compile(
    r"\s*(?:%|€|\$|₺|(?:adet|st|ea|pcs|kg|m|gun|gün|days?|hafta|weeks?|eur|usd|try|tl|gbp|chf)\b)",
    re.I,
)
_UNIT_BEFORE_RE = re.compile(r"(?:%|€|\$|₺|\b(?:eur|usd|try|yüzde))\s*$", re.I)


@dataclass(frozen=True)
class Claim:
    kind: str  # document | code | date | number
    raw: str
    start: int
    values: tuple[Any, ...] = field(default=(), repr=False)

    def to_dict(self) -> dict[str, str]:
        return {"kind": self.kind, "value": self.raw}


def _doc_key(digits: str) -> str:
    return digits.lstrip("0") or "0"


def _number_values(raw: str) -> tuple[tuple[Decimal, int], ...]:
    """(deger, ondalik hane) adaylari. ``1.265`` hem 1265 hem 1,265 olabilir."""
    raw = re.sub(r"\s", "", raw)  # "49 600.00" binlik boslugu
    separators = [c for c in raw if c in ".,"]
    out: list[tuple[str, int]] = []
    if len(set(separators)) == 2:
        whole, _, fraction = raw.rpartition(separators[-1])
        out.append((f"{whole.replace('.', '').replace(',', '')}.{fraction}", len(fraction)))
    elif separators:
        parts = raw.split(separators[0])
        if parts[0] != "0" and len(parts[0]) <= 3 and all(len(p) == 3 for p in parts[1:]):
            out.append(("".join(parts), 0))
        if len(parts) == 2:
            out.append((f"{parts[0]}.{parts[1]}", len(parts[1])))
    else:
        out.append((raw, 0))
    return tuple((Decimal(value), places) for value, places in out)


def _date_values(match: re.Match[str]) -> tuple[str, ...]:
    groups = match.groupdict()
    day = int(groups["d"])
    month = _MONTHS.get(groups["month"].lower(), 0) if "month" in groups else int(groups["m"])
    year = int(groups["y"]) if groups["y"] else None
    pairs = [(month, day)]
    if "month" not in groups and match.re is _DATE_RES[1]:
        pairs.append((day, month))  # ABD bicimi ay/gun/yil
    out = []
    for m, d in pairs:
        try:
            parsed = date(year or 2000, m, d)
        except ValueError:
            continue
        out.append(parsed.isoformat() if year else f"--{parsed:%m-%d}")
    return tuple(out)


def _claims(text: str, *, skip_trivial: bool) -> list[Claim]:
    claims: list[Claim] = []

    def blank(match: re.Match[str]) -> str:
        return " " * len(match.group(0))  # konumlar korunur

    work = _NOISE_RE.sub(blank, text)

    for pattern in _DATE_RES:
        for match in pattern.finditer(work):
            values = _date_values(match)
            if values:
                claims.append(Claim("date", match.group(0), match.start(), values))
                work = work[: match.start()] + blank(match) + work[match.end() :]

    for match in _CODE_RE.finditer(work):
        claims.append(Claim("code", match.group(0), match.start(), (match.group(0),)))
    work = _JOINED_DOCS_RE.sub(" ", _CODE_RE.sub(blank, work))

    for match in _NUMBER_RE.finditer(work):
        raw = match.group(0)
        plain = raw.isdigit()
        if plain and len(raw) >= 5 and (len(raw) >= 8 or raw.startswith("0")):
            claims.append(Claim("document", raw, match.start(), _number_values(raw)))
            continue
        try:
            values = _number_values(raw)
        except InvalidOperation:  # pragma: no cover - regex yalniz rakam verir
            continue
        if not values:
            continue  # "1.2.3" gibi surum/bolum numarasi
        if skip_trivial and plain and (int(raw) < 10 or (len(raw) == 4 and 1900 <= int(raw) <= 2100)):
            has_unit = _UNIT_AFTER_RE.match(work, match.end()) or _UNIT_BEFORE_RE.search(
                work[max(0, match.start() - 8) : match.start()]
            )
            if not has_unit:
                continue
        claims.append(Claim("number", raw, match.start(), values))
    return sorted(claims, key=lambda c: c.start)


class _Facts:
    """Kaynak metin/JSON icinde gecen normalize degerler."""

    def __init__(self) -> None:
        self.ids: set[str] = set()
        self.dates: set[str] = set()
        self.numbers: set[Decimal] = set()

    def add_text(self, text: str) -> None:
        if len(text) == 8 and text.isdigit():  # SAP YYYYMMDD
            with suppress(ValueError):
                self._add_date(date(int(text[:4]), int(text[4:6]), int(text[6:])).isoformat())
        for claim in _claims(text, skip_trivial=False):
            if claim.kind == "date":
                for value in claim.values:
                    self._add_date(value)
            elif claim.kind == "code":
                self.ids.add(claim.values[0])
            else:
                if claim.raw.isdigit():
                    self.ids.add(_doc_key(claim.raw))
                self.numbers.update(value for value, _ in claim.values)

    def _add_date(self, value: str) -> None:
        self.dates.add(value)
        self.dates.add(f"--{value[-5:]}")

    def add_json(self, value: Any) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                self.add_text(str(key))
                self.add_json(item)
        elif isinstance(value, list):
            self.numbers.add(Decimal(len(value)))  # "3 siparis" gibi sayimlar
            for item in value:
                self.add_json(item)
        elif isinstance(value, str):
            self.add_text(value)
        elif isinstance(value, int | float) and not isinstance(value, bool):
            number = Decimal(str(value))
            if number.is_finite():
                self.numbers.add(abs(number))

    def supports(self, claim: Claim) -> bool:
        if claim.kind == "date":
            return any(value in self.dates for value in claim.values)
        if claim.kind == "code":
            return claim.values[0] in self.ids
        if claim.raw.isdigit() and _doc_key(claim.raw) in self.ids:
            return True
        return any(
            _rounds_to(number, value, places)
            for value, places in claim.values
            for number in self.numbers
        )


def _rounds_to(number: Decimal, value: Decimal, places: int) -> bool:
    try:
        return number.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP) == value
    except InvalidOperation:  # asiri buyuk deger
        return number == value


@dataclass
class Verification:
    supported: list[Claim] = field(default_factory=list)
    unsupported: list[Claim] = field(default_factory=list)
    #: Arac sonucunda yok ama kullanicinin sorusunda var. Kanit SAYILMAZ.
    from_question: list[Claim] = field(default_factory=list)
    #: En az bir basarili tool sonucu var mi?
    grounded: bool = False

    @property
    def coverage(self) -> float:
        if not self.grounded:
            return 0.0
        total = len(self.supported) + len(self.unsupported)
        return round(len(self.supported) / total, 3) if total else 1.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "supported": [c.to_dict() for c in self.supported],
            "unsupported": [c.to_dict() for c in self.unsupported],
            "from_question": [c.to_dict() for c in self.from_question],
            "coverage": self.coverage,
            "grounded": self.grounded,
        }


def verify(text: str, tool_payloads: Iterable[str], *, question: str) -> Verification:
    """``tool_payloads``: yalniz BASARILI tool sonuclarinin JSON govdeleri."""
    evidence, asked = _Facts(), _Facts()
    report = Verification()
    for payload in tool_payloads:
        report.grounded = True
        try:
            evidence.add_json(json.loads(payload))
        except ValueError:
            evidence.add_text(payload)
    asked.add_text(question)
    for claim in _claims(text, skip_trivial=True):
        if evidence.supports(claim):
            report.supported.append(claim)
        elif asked.supports(claim):
            report.from_question.append(claim)
        else:
            report.unsupported.append(claim)
    return report


def mark_unsupported(text: str, report: Verification) -> str:
    """Desteksiz her ifadenin hemen arkasina isaret koyar."""
    for claim in sorted(report.unsupported, key=lambda c: -c.start):
        end = claim.start + len(claim.raw)
        text = text[:end] + UNVERIFIED_MARK + text[end:]
    return text
