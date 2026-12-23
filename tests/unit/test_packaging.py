"""Paket import'u ve baslatici."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import baslat

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "statement",
    [
        "from certaops.runtime import AgentTurn, SAPAgentRuntime, ToolCall",
        "from certaops import SAPAgentRuntime, Settings, get_settings",
    ],
)
def test_public_import_clean_process(statement):
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "src")
    completed = subprocess.run(
        [sys.executable, "-c", statement],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr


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
