"""Deterministik kanit dogrulayici."""

from __future__ import annotations

import json

import pytest

from certaops.multiagent.verification import mark_unsupported, verify

EVIDENCE = json.dumps(
    {
        "orders": [
            {
                "po_id": "4500018821",
                "vendor": "0010002 Harmonic Precision KK",
                "material_id": "HD-GEAR-CSF25-100",
                "description": "Harmonik reduktor CSF-25 i=100",
                "quantity": 24.0,
                "confirmed_delivery": "2026-09-18",
                "open_value": 30360.0,
                "unit_price": 1265.0,
                "share_pct": 37.5,
                "currency": "EUR",
            }
        ]
    }
)


def _values(items):
    return [c.raw for c in items]


@pytest.mark.parametrize(
    "text",
    [
        "Acik deger 30.360,00 EUR",
        "Open value EUR 30,360.00",
        "Acik deger 30360 EUR",
        "Acik deger 30 360.00 EUR",  # projenin yerel yanit bicimi
        "Acik deger 30\u00a0360 EUR",
        "Birim fiyat 1.265 EUR",
        "Unit price 1,265 EUR",
        "Pay %37,5",
        "Share 37.5%",
        "Teyit 18.09.2026",
        "Teyit 18/09/2026",
        "Teyit 2026-09-18",
        "Teyit 18 Eylül 2026",
        "Confirmed September 18, 2026",
        "Teyit 18 Eylul",
        "Miktar 24 adet",
        "Belge 4500018821, satici 10002",
        "Malzeme HD-GEAR-CSF25-100 (CSF-25)",
    ],
)
def test_tr_and_en_forms_are_supported(text):
    report = verify(text, [EVIDENCE], question="")
    assert report.supported and not report.unsupported, (text, report)


@pytest.mark.parametrize(
    ("text", "claim"),
    [
        ("Siparis 4500099999 gecikti", "4500099999"),
        ("Malzeme HD-GEAR-CSF32-100", "HD-GEAR-CSF32-100"),
        ("Teyit 19.09.2026", "19.09.2026"),
        ("Acik deger 31.360,00 EUR", "31.360,00"),
        ("Miktar 25 adet", "25"),
    ],
)
def test_fabricated_values_are_unsupported(text, claim):
    report = verify(text, [EVIDENCE], question="")
    assert _values(report.unsupported) == [claim]


def test_list_markers_and_small_counts_are_ignored():
    report = verify("1. ilk\n2) ikinci\n### 3. baslik\n- 2 kalem", [EVIDENCE], question="")
    assert not report.unsupported and not report.supported


def test_question_is_not_evidence():
    report = verify("4500077777 icin kayit yok", [EVIDENCE], question="4500077777 ne durumda")
    assert _values(report.from_question) == ["4500077777"]
    assert not report.supported and not report.unsupported


def test_without_tool_results_nothing_is_grounded():
    report = verify("Her sey yolunda.", [], question="")
    assert report.grounded is False and report.coverage == 0.0


def test_coverage_ratio():
    report = verify("4500018821 ve 4500099999", [EVIDENCE], question="")
    assert report.grounded and report.coverage == 0.5


def test_marks_only_unsupported_spans():
    text = "4500018821 tamam, 4500099999 supheli."
    marked = mark_unsupported(text, verify(text, [EVIDENCE], question=""))
    assert "4500099999 [dogrulanmadi]" in marked
    assert "4500018821 [dogrulanmadi]" not in marked


@pytest.mark.parametrize("text", ["Belge no.4500099999", "Belge,4500099999"])
def test_punctuation_does_not_hide_a_fabricated_number(text):
    assert _values(verify(text, [EVIDENCE], question="").unsupported) == ["4500099999"]


def test_comma_joined_documents_are_checked_one_by_one():
    report = verify("4500018821,4500099999", [EVIDENCE], question="")
    assert _values(report.supported) == ["4500018821"]
    assert _values(report.unsupported) == ["4500099999"]
