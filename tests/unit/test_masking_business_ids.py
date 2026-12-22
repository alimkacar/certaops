"""Maskeleme is verisini yutmamali: tarih ve SAP belge numarasi telefon degildir."""

from __future__ import annotations

import pytest

from robotics_agent.observability.masking import MASK, mask_payload, mask_text


@pytest.mark.parametrize(
    "text",
    [
        "2026-12-22",
        "2026-12-22T20:26:40.890330+00:00",
        "Teyitli tarih 2026-08-10 gecti",
        "2026-12-22 20:26",
        "24 2026-12-22",
    ],
)
def test_iso_tarih_maskelenmez(text):
    assert mask_text(text) == text


def test_belge_kimligi_alanlari_maskelenmez():
    row = {"po_id": "4500019014", "element_id": "4500019014", "invoice_id": "5105600123"}
    assert mask_payload({"orders": [row]}) == {"orders": [row]}


@pytest.mark.parametrize("text", ["+90 532 123 45 67", "0212 555 12 34", "05321234567", "5321234567"])
def test_telefon_hala_maskelenir(text):
    assert mask_text(text) == MASK
    assert mask_payload({"note": text}) == {"note": MASK}


def test_kimlik_alanindaki_telefon_ve_eposta_gecmez():
    """Alan adi tek basina serbest gecis degildir: deger belge numarasi biciminde olmali."""
    assert mask_payload({"po_id": "+90 532 123 45 67"}) == {"po_id": MASK}
    assert mask_payload({"po_id": "05321234567"}) == {"po_id": MASK}
    assert mask_payload({"po_id": "ali@firma.test"}) != {"po_id": "ali@firma.test"}


def test_tarihe_bitisik_telefon_maskelenir():
    assert "532" not in mask_text("2026-12-22 +90 532 123 45 67")


def test_belge_listeleri_ve_wbs_maskelenmez():
    payload = {
        "blocked_invoices": ["5105600123"],
        "documents": ["4500019014"],
        "predecessor": "4500019014",
        "wbs_element": "R-2026-021-1",
    }
    assert mask_payload(payload) == payload
    assert mask_payload({"documents": ["05321234567"]}) == {"documents": [MASK]}
