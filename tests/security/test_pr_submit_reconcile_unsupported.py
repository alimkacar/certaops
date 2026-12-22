"""Mutabakat desteklenmiyorsa belirsiz yazma tekrar edilmez."""

from __future__ import annotations

import httpx
import pytest

from robotics_agent.adapters.sap import SAPNotSupported
from robotics_agent.sap import build_backend
from robotics_agent.tools import ToolContext, load_all_tools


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
