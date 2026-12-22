"""`cancel` oku-degistir-yaz dongusunu kilit disinda bitirmemeli."""

from __future__ import annotations

import threading

import pytest

from robotics_agent.config import get_settings
from robotics_agent.contracts import ActorContext
from robotics_agent.runtime_config import SETTABLE, ConfigService, read_overrides
from robotics_agent.runtime_config import store as config_store


@pytest.fixture
def service(monkeypatch, tmp_path):
    monkeypatch.setattr(config_store, "_SHELL_ENV", frozenset())
    monkeypatch.setenv("AGENT_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("AGENT_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.delenv("APP_ENV", raising=False)
    # Onaylanan ayar `os.environ`e canli uygulanir. Once setenv: olmayan bir
    # anahtarda delenv geri alma kaydi tutmaz ve deger diger testlere sizar.
    for key in SETTABLE:
        monkeypatch.setenv(key, "")
        monkeypatch.delenv(key)
    monkeypatch.setenv("SAP_BACKEND", "mock")
    monkeypatch.setenv("MODEL_PROVIDER", "fake")
    settings = get_settings(reload=True)
    settings.ensure_dirs()
    yield ConfigService(settings)
    get_settings(reload=True)


def _admin(subject: str) -> ActorContext:
    return ActorContext(subject=subject, tenant="100", roles=("PLATFORM_ADMIN",))


def test_cancel_sirasindaki_onay_ezilmez(service, monkeypatch):
    # Konu kilitleme; uretim mandali baska testlerde sinanir.
    monkeypatch.setattr(service, "_ratchet", lambda key, value: None)
    first, second = "AGENT_APPROVAL_GATEWAY", "AGENT_RISK_SCORING_MODE"
    a = service.propose(first, "bpa", actor=_admin("oneren"))
    b = service.propose(second, "report", actor=_admin("oneren"))
    assert a.status == b.status == "pending_approval"

    original = service._save
    saving, approved = threading.Event(), threading.Event()

    def slow_save(*args):
        if threading.current_thread().name == "cancel":
            saving.set()
            # Kilit dogruysa onay bu sure icinde tamamlanamaz.
            approved.wait(0.5)
        original(*args)

    monkeypatch.setattr(service, "_save", slow_save)

    canceller = threading.Thread(
        name="cancel", target=lambda: service.cancel(a.change_id, actor=_admin("oneren"))
    )

    def approve():
        service.approve(b.change_id, actor=_admin("onaylayan"))
        approved.set()

    approver = threading.Thread(name="approve", target=approve)
    canceller.start()
    assert saving.wait(5)
    approver.start()
    canceller.join(5)
    approver.join(5)

    assert approved.is_set()
    assert second in read_overrides(), "onaylanan ayar cancel tarafindan ezildi"
    assert not service._pending()
