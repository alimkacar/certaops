"""Yetki daraltma ve deterministik dogrulama."""

from __future__ import annotations

import json

import pytest

from certaops.multiagent.planner import (
    narrow_actor,
)
from certaops.multiagent.verification import verify

READ_ONLY = {"platform.read", "sap.read", "sap.simulate", "sap.data.confidential"}


def test_narrowed_actor_drops_write_approve_report_and_d3(analyst):
    narrowed = narrow_actor(analyst)
    assert narrowed.scopes == frozenset(READ_ONLY)
    assert narrowed.roles == ()
    assert (narrowed.subject, narrowed.tenant) == (analyst.subject, analyst.tenant)
    assert (narrowed.plants, narrowed.company_codes, narrowed.purchasing_orgs) == (
        analyst.plants,
        analyst.company_codes,
        analyst.purchasing_orgs,
    )


def test_narrowing_never_adds_a_scope(viewer):
    assert narrow_actor(viewer).scopes == frozenset({"platform.read", "sap.read"})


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


def test_question_is_not_evidence():
    report = verify("4500077777 icin kayit yok", [EVIDENCE], question="4500077777 ne durumda")
    assert _values(report.from_question) == ["4500077777"]
    assert not report.supported and not report.unsupported
