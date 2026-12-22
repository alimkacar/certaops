"""Sonucu bilinmeyen yazma: mutabakatsiz tekrar ve onayin ikinci belgeye donusmesi.

Gateway 5xx, kesinti veya cokme "yazilmadi" demek degildir. Bu dosya iki seyi
sabitler: boyle bir sonuc `failed` sayilmaz, ve o yurutmenin onayi baska bir
idempotency anahtariyla ikinci bir belge uretemez.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx
import pytest

from robotics_agent.adapters.sap.errors import SAPError, parse_sap_error
from robotics_agent.contracts import ActorContext, ExecutionContext, RiskTier
from robotics_agent.core.approvals import ApprovalStore
from robotics_agent.core.audit import get_audit_ledger
from robotics_agent.core.execution import Verification, WriteGuard
from robotics_agent.core.idempotency import IdempotencyStore
from robotics_agent.core.policy import (
    OBLIGATION_CONSUME_APPROVAL,
    PolicyDecision,
    PolicyOutcome,
)
from robotics_agent.core.store import get_state_db

PAYLOAD = {"a": 1}
BUYER = ActorContext(subject="buyer", tenant="100", roles=("PURCHASER",))
BOSS = ActorContext(subject="boss", tenant="100", roles=("APPROVER",))


def _fault(status: int) -> SAPError:
    return parse_sap_error(
        status_code=status, body="", headers={}, target_api="purchaserequisition"
    ).to_error()


class Sap:
    """Sahte hedef sistem: belgeyi yaratir, ardindan istenen hatayi firlatir."""

    def __init__(self, *errors: BaseException | None, visible: bool = True) -> None:
        self.errors = list(errors)
        self.documents: list[str] = []
        self.visible = visible

    def execute(self):
        error = self.errors.pop(0) if self.errors else None
        if error is not None and getattr(error, "rejected", False):
            raise error
        self.documents.append(f"PR{len(self.documents) + 1}")
        if error is not None:
            raise error
        return self.documents[-1], {}

    def reconcile(self):
        if self.visible and self.documents:
            return self.documents[0], {"found": True}
        return None


class Harness:
    def __init__(self, tmp_path) -> None:
        self.db = get_state_db(tmp_path / "w.sqlite3")
        self.audit = get_audit_ledger(tmp_path / "w.sqlite3")
        self.approvals = ApprovalStore(self.db)
        self.idem = IdempotencyStore(self.db)

    def approval(self) -> str:
        return self.approvals.issue(
            tool="sap_pr_submit", payload=PAYLOAD, tenant="100", approvers=[BOSS]
        ).approval_id

    def run(self, sap: Sap, key: str, approval_id: str, **kwargs):
        guard = WriteGuard(
            audit=self.audit,
            idempotency=self.idem,
            approvals=self.approvals,
            execution=ExecutionContext(actor=BUYER, system_alias="X", dry_run=False),
        )
        decision = PolicyDecision(
            outcome=PolicyOutcome.ALLOW,
            tool="sap_pr_submit",
            risk_tier=RiskTier.R3,
            approval_id=approval_id,
            obligations=(OBLIGATION_CONSUME_APPROVAL,),
        )
        kwargs.setdefault("verify", lambda _id: Verification(verified=True))
        kwargs.setdefault("reconcile", sap.reconcile)
        return guard.run(
            tool="sap_pr_submit",
            decision=decision,
            payload=PAYLOAD,
            idempotency_key=key,
            execute=sap.execute,
            **kwargs,
        )

    def status(self, key: str) -> str:
        return self.idem.get(key, tenant="100").status

    def expire_reservations(self) -> None:
        past = (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat()
        with self.db.write() as conn:
            conn.execute("UPDATE approvals SET reservation_expires_at = ?", (past,))
            conn.execute(
                "UPDATE idempotency SET lease_expires_at = ? WHERE lease_expires_at IS NOT NULL",
                (past,),
            )


@pytest.fixture
def h(tmp_path) -> Harness:
    return Harness(tmp_path)


@pytest.mark.parametrize(
    "error",
    [
        _fault(500),
        _fault(502),
        _fault(503),
        _fault(504),
        SAPError("SAP 504: gateway timeout", code="504"),
        SAPError("numara donmedi", code="EBAN_NO_DOCUMENT_NUMBER"),
        ValueError("yanit cozumlenemedi"),
    ],
    ids=["500", "502", "503", "504", "504-faultsiz", "numarasiz", "ayristirma"],
)
def test_belirsiz_hata_failed_sayilmaz(h, error):
    sap = Sap(error, visible=False)
    try:
        outcome = h.run(sap, "k1", h.approval())
    except ValueError:
        pass
    else:
        assert outcome.status == "needs_review"
    assert h.status("k1") == "unknown"


def test_504_sonrasi_belge_bulunursa_mutabakat_yapilir(h):
    sap = Sap(_fault(504))
    outcome = h.run(sap, "k1", h.approval())
    assert outcome.status == "reconciled"
    assert sap.documents == ["PR1"]


def test_504_sonrasi_ayni_anahtar_once_mutabakat_yapar(h):
    sap = Sap(_fault(504), visible=False)
    approval = h.approval()
    assert h.run(sap, "k1", approval).status == "needs_review"
    sap.visible = True  # belge gecikmeli gorunur oldu
    assert h.run(sap, "k1", approval).status == "reconciled"
    assert sap.documents == ["PR1"]


@pytest.mark.parametrize("status", [400, 403, 404, 409, 422, 429])
def test_kesin_red_failed_kalir_ve_onay_serbest_kalir(h, status):
    error = _fault(status)
    error.rejected = True
    sap = Sap(error)
    approval = h.approval()
    with pytest.raises(SAPError):
        h.run(sap, "k1", approval)
    assert h.status("k1") == "failed"
    assert h.run(sap, "k2", approval).status == "created"


@pytest.mark.parametrize("suresi_dolsun", [False, True])
def test_sonuc_bilinmiyorken_onay_yeni_anahtarla_kullanilamaz(h, suresi_dolsun):
    sap = Sap(httpx.ReadTimeout("t"), visible=False)
    approval = h.approval()
    assert h.run(sap, "k1", approval).status == "needs_review"
    if suresi_dolsun:
        h.expire_reservations()
    second = h.run(sap, "k2", approval)
    assert second.status == "in_progress"
    assert "k1" in " ".join(second.messages)
    assert sap.documents == ["PR1"]
    assert h.idem.get("k2", tenant="100") is None


def test_cokme_sonrasi_da_onay_ilk_anahtara_bagli(h):
    sap = Sap(KeyboardInterrupt(), visible=False)
    approval = h.approval()
    with pytest.raises(KeyboardInterrupt):
        h.run(sap, "k1", approval)
    h.expire_reservations()
    assert h.run(sap, "k2", approval).status == "in_progress"
    assert sap.documents == ["PR1"]


def test_cikis_yolu_ayni_anahtarla_kontrollu_tekrar(h):
    """Belge gercekten olusmadiysa ayni anahtar + ayni onay calisir."""
    sap = Sap(httpx.ReadTimeout("t"), visible=False)
    approval = h.approval()
    h.run(sap, "k1", approval)
    sap.documents.clear()  # hedefte belge yok
    outcome = h.run(sap, "k1", approval)
    assert outcome.status == "created"
    assert h.status("k1") == "completed"
    assert h.approvals.get(approval).consumed


def test_cikis_yolu_yeni_onay_yeni_anahtar(h):
    """Insan karari: yeni onay, takili kalan eski anahtardan bagimsizdir."""
    sap = Sap(httpx.ReadTimeout("t"), visible=False)
    h.run(sap, "k1", h.approval())
    assert h.run(sap, "k2", h.approval()).status == "created"


@pytest.mark.parametrize("reconcile", ["yok", "hata"])
def test_mutabakat_yapilamiyorsa_tekrar_yazilmaz(h, reconcile):
    def bozuk():
        raise _fault(503)

    sap = Sap(httpx.ReadTimeout("t"), visible=False)
    approval = h.approval()
    kwargs = {"reconcile": None if reconcile == "yok" else bozuk}
    assert h.run(sap, "k1", approval, **kwargs).status == "needs_review"
    assert h.run(sap, "k1", approval, **kwargs).status == "needs_review"
    assert sap.documents == ["PR1"]
    assert h.status("k1") == "unknown"


def test_dogrulama_hatasi_olusan_belgeyi_kaybettirmez(h):
    def verify(_id):
        raise _fault(503)

    sap = Sap()
    approval = h.approval()
    outcome = h.run(sap, "k1", approval, verify=verify)
    assert outcome.status == "needs_review"
    assert outcome.business_object_id == "PR1"
    assert h.status("k1") == "completed"
    assert h.approvals.get(approval).consumed


def test_numarasiz_basari_completed_sayilmaz(h):
    class Numarasiz(Sap):
        def execute(self):
            super().execute()
            return "", {}

    sap = Numarasiz(visible=False)
    approval = h.approval()
    assert h.run(sap, "k1", approval).status == "needs_review"
    assert h.status("k1") == "unknown"
    assert h.run(sap, "k2", approval).status == "in_progress"
