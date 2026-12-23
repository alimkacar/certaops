"""Belirsiz yazma sonuclari, mutabakat ve onay baglama."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx
import pytest

from certaops.adapters.sap import SAPNotSupported
from certaops.adapters.sap.errors import SAPError, parse_sap_error
from certaops.contracts import ActorContext, ExecutionContext, RiskTier
from certaops.core.approvals import (
    ApprovalError,
    ApprovalStore,
)
from certaops.core.audit import get_audit_ledger
from certaops.core.execution import Verification, WriteGuard
from certaops.core.idempotency import IdempotencyStore
from certaops.core.policy import (
    OBLIGATION_CONSUME_APPROVAL,
    PolicyDecision,
    PolicyOutcome,
)
from certaops.core.store import get_state_db
from certaops.sap import build_backend
from certaops.tools import ToolContext, load_all_tools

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


def test_504_sonrasi_belge_bulunursa_mutabakat_yapilir(h):
    sap = Sap(_fault(504))
    outcome = h.run(sap, "k1", h.approval())
    assert outcome.status == "reconciled"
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


PAYLOAD_approval = {"items": [{"material_id": "X", "quantity": 1, "plant": "1010"}]}


def _actor(subject: str, role: str, plants=("1010",), company=("1000",), porg=("1000",)):
    return ActorContext(
        subject=subject,
        tenant="100",
        roles=(role,),
        plants=frozenset(plants),
        company_codes=frozenset(company),
        purchasing_orgs=frozenset(porg),
    )


@pytest.fixture
def store(tmp_path) -> ApprovalStore:
    return ApprovalStore(get_state_db(tmp_path / "a.sqlite3"))


def _validate(store, actor, *, requested_by, approvers):
    record = store.issue(
        tool="sap_pr_submit",
        payload=PAYLOAD_approval,
        tenant="100",
        approvers=approvers,
        requested_by=requested_by,
    )
    return store.validate(
        record.approval_id,
        tool="sap_pr_submit",
        payload=PAYLOAD_approval,
        actor=actor,
        risk_tier=RiskTier.R3,
        approve_scope="sap.pr.approve",
    )


def test_baskasinin_talebi_icin_verilen_onay_kullanilamaz(store):
    with pytest.raises(ApprovalError) as exc:
        _validate(
            store,
            _actor("baskasi", "PURCHASER"),
            requested_by="ali",
            approvers=[_actor("amir", "APPROVER")],
        )
    assert exc.value.code == "REQUESTER_MISMATCH"


KEY = "proje:pr:v1"


def _actor_reconcile(subject: str, role: str) -> ActorContext:
    return ActorContext(
        subject=subject,
        tenant="100",
        roles=(role,),
        plants=frozenset({"1100"}),
        company_codes=frozenset({"1000"}),
        purchasing_orgs=frozenset({"1000"}),
    )


@pytest.fixture
def make_ctx(settings):
    load_all_tools()
    backend = build_backend(settings)
    backend.find_purchase_requisition_by_reference = lambda ref: ("PR1", {"found": ref})

    def _make(subject: str, role: str) -> ToolContext:
        return ToolContext(settings=settings, sap=backend, actor=_actor_reconcile(subject, role))

    return _make


@pytest.fixture
def pending(make_ctx) -> ToolContext:
    """Sahibinin yurutmesinde sonucu bilinmeyen bir yazma."""
    owner = make_ctx("ali", "PURCHASER")
    owner.idempotency.begin(
        KEY,
        tenant="100",
        tool="sap_pr_submit",
        payload_sha256="h",
        execution_id=owner.execution.execution_id,
    )
    owner.audit.append("tool.policy_decision", execution=owner.execution, tool="sap_pr_submit")
    owner.idempotency.mark_unknown(KEY, tenant="100", reason="timeout")
    return owner


def _status(ctx) -> str:
    return ctx.idempotency.get(KEY, tenant="100").status


@pytest.mark.parametrize("role", ["VIEWER", "PURCHASER"])
def test_baskasi_listeleyemez_ve_durum_degistiremez(make_ctx, pending, run_tool, role):
    other = make_ctx("veli", role)
    listed = run_tool("sap_reconcile_execution", other, list_pending=True)
    assert listed["pending_count"] == 0

    result = run_tool("sap_reconcile_execution", other, idempotency_key=KEY, expect_error=True)
    assert result["denial_code"] == "NOT_RECORD_OWNER"
    assert "business_object_id" not in result
    assert "sap_record" not in result
    assert _status(pending) == "unknown"


@pytest.mark.parametrize("finder", ["raises", "missing"])
def test_desteklenmeyen_mutabakat_belge_yok_sayilmaz(
    tmp_path, settings_factory, purchaser, run_tool, finder
):
    load_all_tools()
    settings = settings_factory(tmp_path, **{"sap.read_only": False, "sap.dry_run": False})
    ctx = ToolContext(settings=settings, sap=build_backend(settings), actor=purchaser)
    posts: list[str] = []

    def submit(*_args, **_kwargs):
        posts.append("post")
        raise httpx.ReadTimeout("yanit gelmedi")

    def unsupported(_key):
        raise SAPNotSupported("find_purchase_requisition_by_reference")

    ctx.sap.submit_purchase_requisition = submit
    ctx.sap.find_purchase_requisition_by_reference = unsupported if finder == "raises" else None

    def call():
        return run_tool(
            "sap_pr_submit",
            ctx,
            items=[{"material_id": "SFT-SCN-270", "quantity": 1}],
            idempotency_key="pr:desteksiz:v1",
        )

    assert call()["write_status"] == "needs_review"
    assert call()["write_status"] == "needs_review"
    assert posts == ["post"]


def test_talep_sahibi_onaylayanlar_arasinda_olamaz(store):
    with pytest.raises(ApprovalError) as exc:
        _validate(
            store,
            _actor("ali", "PURCHASER"),
            requested_by="ali",
            approvers=[_actor("ali", "APPROVER"), _actor("amir", "APPROVER")],
        )
    assert exc.value.code == "SOD_VIOLATION"
