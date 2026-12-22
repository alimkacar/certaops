"""`fixed_packs`: router/kisayol atlanir; None iken davranis degismez."""

from __future__ import annotations

import pytest

from certaops.providers import FakeModelProvider
from certaops.providers.fake import reply
from certaops.runtime import SAPAgentRuntime

SHORTCUT = "HD-GEAR-CSF25-100 stok durumu"


def test_none_keeps_shortcut_behaviour(multi_settings, analyst):
    provider = FakeModelProvider([])
    agent = SAPAgentRuntime(
        multi_settings(), provider=provider, actor=analyst, fixed_packs=None
    )
    turn = agent.chat(SHORTCUT)
    assert turn.direct_answer and provider.call_count == 0


def test_fixed_packs_skip_shortcut_and_router(multi_settings, analyst):
    provider = FakeModelProvider([reply("ok")])
    agent = SAPAgentRuntime(
        multi_settings(), provider=provider, actor=analyst, fixed_packs=("p2p_finance",)
    )
    turn = agent.chat(SHORTCUT)
    assert provider.call_count == 1
    assert turn.active_packs == ["bootstrap", "p2p_finance"]
    assert "sap_supplier_invoice_status" in provider.offered_tools()
    assert "sap_stock_overview" not in provider.offered_tools()


def test_unknown_fixed_pack_is_rejected(multi_settings, analyst):
    with pytest.raises(ValueError):
        SAPAgentRuntime(
            multi_settings(),
            provider=FakeModelProvider([]),
            actor=analyst,
            fixed_packs=("yok_boyle_pack",),
        )


def test_correlation_id_override_reaches_turn(multi_settings, analyst):
    agent = SAPAgentRuntime(
        multi_settings(),
        provider=FakeModelProvider([reply("ok")]),
        actor=analyst,
        fixed_packs=("master_data",),
        correlation_id="inv-abc.master_data",
    )
    assert agent.chat("merhaba").correlation_id == "inv-abc.master_data"
