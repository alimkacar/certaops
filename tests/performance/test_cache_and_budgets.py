"""Guvenli cache izolasyonu ve CI performans kapisi testleri.

Iki grup test:

  1. **Cache izolasyonu.** Cache bir performans detayi degil yetki yuzeyidir.
     Yanlis anahtarlanmis bir cache, alan bazli yetkiyi ve tenant sinirini tek
     hamlede etkisiz kilar. Kabul kriteri, cross-tenant cache/evidence
     sizintisinin sifir olmasidir.

  2. **Butce kapilari.** Sema tokeni, tool sonucu tokeni ve SAP cagri sayisi
     bildirilen sinirlarin altinda kalmali. Bu testlerin kirmizi olmasi
     release'i durdurur.
"""

from __future__ import annotations

import pytest

from robotics_agent.cache import (
    CachePolicy,
    DataClass,
    SecureCache,
    build_cache_key,
    entry_for,
)
from robotics_agent.contracts import ActorContext, estimate_tokens
from robotics_agent.core import AGENT_SPECS, domains_for_packs
from robotics_agent.sap import build_backend
from robotics_agent.tools import (
    ToolContext,
    anthropic_tool_definitions,
    execute_tool,
    load_all_tools,
    visible_tool_names,
)
from robotics_agent.tools.registry import REGISTRY

# Tek-runtime multi-domain union'lari ve explicit `additionalProperties=false`
# guvenlik semalari icin production/runtime kontrati 4.000 tokendir.
SCHEMA_BUDGET = 4000


@pytest.fixture(autouse=True)
def _tools():
    load_all_tools()


def _actor(*, tenant="100", subject="a@firma.test", roles=("PURCHASER",), plants=("1100",)):
    return ActorContext(
        subject=subject,
        tenant=tenant,
        roles=roles,
        company_codes=frozenset({"1000"}),
        plants=frozenset(plants),
        purchasing_orgs=frozenset({"1000"}),
        auth_method="test",
    )


_POLICY = CachePolicy(ttl_seconds=60, max_class=DataClass.D2)


def _key(
    actor, *, tool="sap_purchase_order_360", arguments=None, policy=_POLICY, detail="standard"
):
    return build_cache_key(
        tool=tool,
        tool_version="1.0.0",
        actor=actor,
        system_alias="S4-TEST",
        arguments=arguments or {"po_id": "4500019014"},
        detail=detail,
        policy=policy,
    )


# --- Cache izolasyonu ------------------------------------------------------


def test_cross_tenant_read_is_structurally_impossible():
    """Capraz-tenant cache sizintisi yapisal olarak sifir olmalidir."""
    cache = SecureCache()
    tenant_a, tenant_b = _actor(tenant="100"), _actor(tenant="200")
    cache.set(
        _key(tenant_a),
        entry_for({"secret": "A"}, tool="t", data_class=DataClass.D1, ttl_seconds=60),
    )
    assert cache.get(_key(tenant_b)) is None
    assert cache.get(_key(tenant_a)) is not None


















# --- Sinif kapisi ----------------------------------------------------------
def test_restricted_data_is_never_cached():
    """D3 veri hicbir kosulda cache'lenmez."""
    cache = SecureCache()
    key = _key(_actor())
    cache.set(key, entry_for({"iban": "x"}, tool="t", data_class=DataClass.D3, ttl_seconds=60))
    assert cache.get(key) is None
    assert cache.stats.rejected_by_class == 1






# --- TTL ve gecersiz kilma -------------------------------------------------


def test_write_invalidates_tagged_entries_within_tenant_only():
    cache = SecureCache()
    a, b = _actor(tenant="100"), _actor(tenant="200")
    tags = frozenset({"po_id:4500019014"})
    cache.set(
        _key(a), entry_for({"v": "a"}, tool="t", data_class=DataClass.D1, ttl_seconds=60, tags=tags)
    )
    cache.set(
        _key(b), entry_for({"v": "b"}, tool="t", data_class=DataClass.D1, ttl_seconds=60, tags=tags)
    )

    removed = cache.invalidate_tags("100", tags)
    assert removed == 1
    assert cache.get(_key(a)) is None
    assert cache.get(_key(b)) is not None  # baska tenant etkilenmez






# --- CI butce kapilari -----------------------------------------------------
def test_every_agent_stays_within_schema_token_budget():
    """Legacy profil gorunumleri de tek-runtime sema butcesini asamaz."""
    over: list[str] = []
    for spec in AGENT_SPECS.values():
        actor = _actor(roles=("BUYER_LEAD", "AUDITOR"))
        names = visible_tool_names(domains_for_packs(spec.packs), actor)
        tokens = sum(estimate_tokens(d) for d in anthropic_tool_definitions(names))
        if tokens > SCHEMA_BUDGET:
            over.append(f"{spec.key}: {tokens} > {SCHEMA_BUDGET}")
    assert not over, "Sema butcesi asildi: " + "; ".join(over)








@pytest.mark.parametrize(
    ("tool_name", "arguments"),
    [
        ("sap_document_flow", {"document_id": "5105600231"}),
        ("sap_purchase_order_360", {"po_id": "4500019014"}),
        ("sap_supplier_invoice_status", {"only_blocked": True}),
        ("sap_invoice_block_explain", {"invoice_id": "5105600231"}),
    ],
)
def test_p2p_tool_results_stay_within_token_budget(settings, purchaser, tool_name, arguments):
    """Varsayilan procure-to-pay sonucu en fazla 1.200 token olmalidir."""
    from robotics_agent.cache import reset_tool_cache

    reset_tool_cache()
    ctx = ToolContext(settings=settings, sap=build_backend(settings), actor=purchaser)
    payload, is_error = execute_tool(tool_name, arguments, ctx)
    assert not is_error, payload
    budget = REGISTRY[tool_name].result_token_budget
    assert estimate_tokens(payload) <= budget, f"{tool_name}: {estimate_tokens(payload)} > {budget}"
    reset_tool_cache()




def test_document_flow_does_not_issue_n_plus_one_queries(settings, purchaser, monkeypatch):
    """Document flow sorgusu N+1 SAP cagrisi uretmemelidir."""
    from robotics_agent.cache import reset_tool_cache

    reset_tool_cache()
    sap = build_backend(settings)
    calls: list[str] = []
    for method in (
        "get_document_flow",
        "get_purchase_order_items",
        "get_schedule_lines",
        "get_goods_receipts",
        "get_supplier_invoices",
    ):
        original = getattr(sap, method)

        def counted(*args, _m=method, _o=original, **kwargs):
            calls.append(_m)
            return _o(*args, **kwargs)

        monkeypatch.setattr(sap, method, counted)

    ctx = ToolContext(settings=settings, sap=sap, actor=purchaser)
    execute_tool("sap_document_flow", {"document_id": "5105600231"}, ctx)

    budget = REGISTRY["sap_document_flow"].performance_budget.max_sap_calls
    # Tool'un kendi cagrisi + adapter icinde zincir kurmak icin yapilanlar.
    assert len(calls) <= budget, f"{len(calls)} cagri > butce {budget}: {calls}"
    reset_tool_cache()
