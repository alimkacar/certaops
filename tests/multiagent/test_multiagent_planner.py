"""Plan dogrulama ve yetki daraltma (modelsiz, saf fonksiyonlar)."""

from __future__ import annotations

import pytest

from certaops.multiagent.planner import (
    MAX_TASK_CHARS,
    narrow_actor,
    open_domains,
    rule_domains,
    validate_tasks,
)
from robotics_agent.tools import REGISTRY, load_all_tools, visible_tool_names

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


def test_narrowed_actor_sees_no_tool_above_r1(analyst, multi_settings):
    load_all_tools()
    settings = multi_settings(**{"sap.read_only": False})
    domains = frozenset(spec.domain for spec in REGISTRY.values())
    names = visible_tool_names(domains, narrow_actor(analyst), settings=settings)
    assert names
    assert max(REGISTRY[n].risk_tier.level for n in names) <= 1


def test_open_domains_never_include_write(analyst, multi_settings):
    domains = open_domains(narrow_actor(analyst), multi_settings())
    assert "procurement" not in domains
    assert {"supply_chain", "finance", "master_data"} <= set(domains)


def test_rule_domains_for_multi_domain_question(analyst, multi_settings, question):
    actor = narrow_actor(analyst)
    open_ = open_domains(actor, multi_settings())
    assert set(rule_domains(question, actor, open_)) == {"supply_chain", "finance"}


@pytest.mark.parametrize(
    "tasks",
    [
        None,
        [],
        "supply_chain",
        [{"domain": "procurement", "task": "talep ac"}],
        [{"domain": "uydurma", "task": "x"}],
        [{"domain": "finance", "task": ""}],
        [{"domain": "finance", "task": "x" * (MAX_TASK_CHARS + 1)}],
        [{"domain": "finance", "task": "a"}, {"domain": "finance", "task": "b"}],
        [
            {"domain": "finance", "task": "a"},
            {"domain": "supply_chain", "task": "b"},
            {"domain": "master_data", "task": "c"},
        ],
    ],
)
def test_invalid_plans_are_rejected(tasks):
    allowed = ("finance", "supply_chain", "master_data")
    assert validate_tasks(tasks, allowed=allowed, limit=2) is None


def test_valid_plan_is_accepted():
    plan = validate_tasks(
        [{"domain": "finance", "task": " a "}], allowed=("finance",), limit=2
    )
    assert [(t.domain, t.task) for t in plan] == [("finance", "a")]
