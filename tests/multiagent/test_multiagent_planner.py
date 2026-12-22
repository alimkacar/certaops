"""Plan dogrulama ve yetki daraltma (modelsiz, saf fonksiyonlar)."""

from __future__ import annotations

from certaops.multiagent.planner import (
    narrow_actor,
)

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
