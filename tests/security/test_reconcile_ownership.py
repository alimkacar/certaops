"""`sap_reconcile_execution` baskasinin bekleyen yazmasini gostermemeli/kapatmamali."""

from __future__ import annotations

import pytest

from robotics_agent.contracts import ActorContext
from robotics_agent.sap import build_backend
from robotics_agent.tools import ToolContext, load_all_tools

KEY = "proje:pr:v1"


def _actor(subject: str, role: str) -> ActorContext:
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
        return ToolContext(settings=settings, sap=backend, actor=_actor(subject, role))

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


def test_sahibi_yeni_oturumda_mutabakat_yapabilir(make_ctx, pending, run_tool):
    again = make_ctx("ali", "PURCHASER")
    assert run_tool("sap_reconcile_execution", again, list_pending=True)["pending_count"] == 1
    result = run_tool("sap_reconcile_execution", again, idempotency_key=KEY)
    assert result["business_object_id"] == "PR1"
    assert _status(pending) == "completed"


def test_onay_yetkilisi_mutabakat_yapabilir(make_ctx, pending, run_tool):
    boss = make_ctx("amir", "APPROVER")
    assert run_tool("sap_reconcile_execution", boss, list_pending=True)["pending_count"] == 1
    run_tool("sap_reconcile_execution", boss, idempotency_key=KEY)
    assert _status(pending) == "completed"


def test_denetci_gorur_ama_durum_degistiremez(make_ctx, pending, run_tool):
    auditor = make_ctx("denetci", "AUDITOR")
    assert run_tool("sap_reconcile_execution", auditor, list_pending=True)["pending_count"] == 1
    result = run_tool("sap_reconcile_execution", auditor, idempotency_key=KEY)
    assert result["status"] == "unknown"
    assert "business_object_id" not in result or result["business_object_id"] is None
    assert _status(pending) == "unknown"


def test_sahibi_bilinmeyen_kayit_yalniz_yetkiliye_acik(make_ctx, run_tool):
    viewer = make_ctx("veli", "VIEWER")
    viewer.idempotency.begin(
        KEY, tenant="100", tool="t", payload_sha256="h", execution_id="iz-birakmamis"
    )
    assert run_tool("sap_reconcile_execution", viewer, list_pending=True)["pending_count"] == 0
    result = run_tool("sap_reconcile_execution", viewer, idempotency_key=KEY, expect_error=True)
    assert result["denial_code"] == "NOT_RECORD_OWNER"
