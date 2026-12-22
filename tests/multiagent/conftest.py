"""Multi-agent testlerinin ortak senaryolu saglayicisi (ag yok, mock SAP)."""

from __future__ import annotations

import threading

import pytest

from certaops.providers import FakeModelProvider
from certaops.providers.fake import reply, tool_call
from robotics_agent.cache import get_tool_cache
from robotics_agent.contracts import ActorContext

QUESTION = "4500019014 siparisi icin stok ve fatura odeme durumu nedir?"

_SPECIALIST_CALLS = {
    "supply_chain": ("sap_track_purchase_orders", {"material_id": "HD-GEAR-CSF25-100"}),
    "finance": ("sap_supplier_invoice_status", {"po_id": "4500019014"}),
    "master_data": ("sap_material_360", {"material_id": "HD-GEAR-CSF25-100"}),
}
_SPECIALIST_TEXT = {
    "supply_chain": "Siparis 4500018821 acik; teyit 18.09.2026, deger 30.360,00 EUR.",
    "finance": "4500019014 siparisinin fatura kaydi incelendi.",
    "master_data": "HD-GEAR-CSF25-100 ana verisi incelendi.",
}
SYNTHESIS_TEXT = "Siparis 4500018821: teyit tarihi 2026-09-18, acik deger 30,360.00 EUR."


def _kind(request) -> str:
    names = [f.name for f in request.functions]
    if "submit_investigation_plan" in names:
        return "plan"
    if "guvenilmez" in request.system:
        return "synthesis"
    if "sap_supplier_invoice_status" in names:
        return "finance"
    if "sap_stock_overview" in names:
        return "supply_chain"
    if "sap_material_360" in names:
        return "master_data"
    return "other"


class Script:
    """Her cagiriya AYRI saglayici ornegi veren senaryo.

    `handlers[kind]` verilirse varsayilan davranisin yerine gecer.
    kind: plan | synthesis | supply_chain | finance | master_data | other
    """

    def __init__(self, handlers=None):
        self.handlers = handlers or {}
        self.providers: list[FakeModelProvider] = []
        self.requests: list[tuple[str, object]] = []
        self._lock = threading.Lock()

    def factory(self):
        provider = FakeModelProvider(self._respond)
        with self._lock:
            self.providers.append(provider)
        return provider

    def of(self, kind):
        return [r for k, r in self.requests if k == kind]

    def _respond(self, request):
        kind = _kind(request)
        with self._lock:
            self.requests.append((kind, request))
        if kind in self.handlers:
            return self.handlers[kind](request)
        return self.default(kind, request)

    @staticmethod
    def default(kind, request):
        if kind == "plan":
            return tool_call(
                "submit_investigation_plan",
                {
                    "tasks": [
                        {"domain": "supply_chain", "task": "4500018821 siparis durumunu incele"},
                        {"domain": "finance", "task": "4500019014 fatura durumunu incele"},
                    ]
                },
            )
        if kind == "synthesis":
            return reply(SYNTHESIS_TEXT)
        if kind == "other" or request.messages[-1].role == "tool":
            return reply(_SPECIALIST_TEXT.get(kind, "Tamam."))
        name, args = _SPECIALIST_CALLS[kind]
        return tool_call(name, args)


@pytest.fixture
def question():
    return QUESTION


@pytest.fixture
def script_cls():
    return Script


@pytest.fixture
def multi_settings(tmp_path, settings_factory):
    def _make(**overrides):
        values = {"model.provider": "fake", "multi_agent.enabled": True}
        values.update(overrides)
        settings = settings_factory(tmp_path, **values)
        # Surec geneli okuma cache'i onceki testin sonucunu dondurmesin.
        get_tool_cache(settings).clear()
        return settings

    return _make


@pytest.fixture
def analyst() -> ActorContext:
    """Okuma yaninda yazma/rapor/D3 kapsami da olan actor: daraltma sinanir."""
    return ActorContext(
        subject="analist@firma.test",
        tenant="100",
        roles=("BUYER_LEAD",),
        explicit_scopes=frozenset({"sap.data.restricted", "audit.read", "platform.read"}),
        company_codes=frozenset({"1000"}),
        plants=frozenset({"1100"}),
        purchasing_orgs=frozenset({"1000"}),
        auth_method="test",
    )
