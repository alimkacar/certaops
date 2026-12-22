"""Maskeleme is verisini yutmamali: tarih ve SAP belge numarasi telefon degildir."""

from __future__ import annotations

import pytest

from robotics_agent.observability.masking import MASK, mask_payload, mask_text


def test_belge_kimligi_alanlari_maskelenmez():
    row = {"po_id": "4500019014", "element_id": "4500019014", "invoice_id": "5105600123"}
    assert mask_payload({"orders": [row]}) == {"orders": [row]}


@pytest.mark.parametrize("text", ["+90 532 123 45 67", "0212 555 12 34", "05321234567", "5321234567"])
def test_telefon_hala_maskelenir(text):
    assert mask_text(text) == MASK
    assert mask_payload({"note": text}) == {"note": MASK}
