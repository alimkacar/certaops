"""baslat.command'in mod/rol secim sozlesmesi."""

from __future__ import annotations

import sys

import pytest

import baslat


@pytest.fixture(autouse=True)
def _temiz_baslat_ortami(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["baslat.py"])
    monkeypatch.delenv("SAP", raising=False)
    monkeypatch.delenv("CERTAOPS_ROLE", raising=False)














def test_simulasyon_secimi_miras_kalan_canli_backend_degerini_ezer(monkeypatch):
    monkeypatch.setenv("SAP_BACKEND", "odata")
    monkeypatch.setenv("SAP_ALLOWED_HOSTS", "gercek-sap.example")
    monkeypatch.setenv("SAP_READ_ONLY", "false")
    monkeypatch.setenv("SAP_DRY_RUN", "false")

    env, _sohbet = baslat.ayarlari_hazirla(canli=False)

    assert env["SAP_BACKEND"] == "mock"
    assert env["SAP_ALLOWED_HOSTS"] == "localhost"
    assert env["SAP_READ_ONLY"] == "true"
    assert env["SAP_DRY_RUN"] == "true"
