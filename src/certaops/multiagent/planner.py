"""Alan secimi, actor daraltma ve dogrulanmis alt gorev plani.

Planner modeli yalniz DLP'den gecmis soruyu ve alan katalogunu gorur; SAP
verisi gormez. Urettigi plan bir oneridir, kod dogrulamadan kullanilmaz.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

from robotics_agent.config import Settings
from robotics_agent.contracts import ActorContext
from robotics_agent.core import PACKS, domains_for_packs, route
from robotics_agent.tools import visible_tool_names

from ..providers import FunctionDeclaration, ModelMessage, ModelProvider, ModelRequest
from ..runtime.profiles import PACK_OWNER

__all__ = [
    "INVESTIGATION_DOMAINS",
    "MAX_TASK_CHARS",
    "PLAN_TOOL",
    "InvestigationTask",
    "narrow_actor",
    "open_domains",
    "plan_with_model",
    "rule_domains",
    "rule_plan",
    "validate_tasks",
]

#: Inceleme yapilabilen (salt okunur) alanlar. `procurement_write` ve
#: `reporting` pack'leri bilerek hicbir alanda yoktur.
INVESTIGATION_DOMAINS: dict[str, tuple[tuple[str, ...], str]] = {
    "master_data": (("master_data",), "Malzeme ana verisi ve arama."),
    "supply_chain": (
        ("procurement_read", "p2p_visibility"),
        "Stok, MRP, tedarikci, siparis takibi ve belge akisi.",
    ),
    "finance": (("p2p_finance",), "Tedarikci faturasi, odeme ve blokaj durumu."),
    "platform": (("diagnostics",), "SAP baglanti ve yetki hatasi teshisi."),
}

#: Uzmana gecebilecek kapsamlar. Yazma, onay, rapor ve D3 listede YOKTUR.
READ_SCOPES: frozenset[str] = frozenset(
    {"platform.read", "sap.read", "sap.simulate", "sap.data.confidential"}
)

MAX_TASK_CHARS = 500
PLAN_TOOL = "submit_investigation_plan"

_PLAN_SYSTEM = """\
Sen yalnizca bir inceleme planlayicisisin. Kullanicinin sorusunu asagidaki
alanlar icin kisa, salt-okunur alt gorevlere bol. Soruyu cevaplama, veri
uydurma, yazma veya onay gorevi verme. Yalniz gereken alanlari sec, her alani
en fazla bir kez kullan ve sonucu submit_investigation_plan ile bildir.
"""


@dataclass(frozen=True)
class InvestigationTask:
    domain: str
    task: str


def narrow_actor(actor: ActorContext) -> ActorContext:
    """Ayni kimlik ve organizasyon kapsami, yalniz okuma kapsamlari.

    Roller bosaltilir; kapsamlar actor'un zaten sahip olduklariyla kesisimdir.
    """
    return replace(actor, roles=(), explicit_scopes=actor.scopes & READ_SCOPES)


def open_domains(actor: ActorContext, settings: Settings) -> tuple[str, ...]:
    """Actor'un en az bir tool gorebildigi alanlar."""
    return tuple(
        domain
        for domain, (packs, _) in INVESTIGATION_DOMAINS.items()
        if visible_tool_names(domains_for_packs(packs), actor, settings=settings)
    )


def rule_domains(
    question: str, actor: ActorContext, allowed: Sequence[str]
) -> tuple[str, ...]:
    """Kural tabanli router'in eslestirdigi, incelemeye acik alanlar."""
    decision = route(question, actor, max_packs=len(PACKS))
    if decision.fallback:
        return ()
    owners = (PACK_OWNER.get(pack) for pack in decision.matched_triggers)
    return tuple(dict.fromkeys(o for o in owners if o in allowed))


def rule_plan(domains: Sequence[str], *, limit: int) -> list[InvestigationTask]:
    return [
        InvestigationTask(d, f"Soruyu yalniz su alan icin incele: {INVESTIGATION_DOMAINS[d][1]}")
        for d in domains[:limit]
    ]


def validate_tasks(
    raw: Any, *, allowed: Sequence[str], limit: int
) -> list[InvestigationTask] | None:
    """Model planini dogrular; tek bir ihlal butun plani gecersiz kilar."""
    if not isinstance(raw, list | tuple) or not 1 <= len(raw) <= limit:
        return None
    tasks: dict[str, InvestigationTask] = {}
    for item in raw:
        if not isinstance(item, dict):
            return None
        domain, task = item.get("domain"), item.get("task")
        if not isinstance(domain, str) or not isinstance(task, str):
            return None
        task = task.strip()
        if domain not in allowed or domain in tasks or not 0 < len(task) <= MAX_TASK_CHARS:
            return None
        tasks[domain] = InvestigationTask(domain, task)
    return list(tasks.values())


def plan_with_model(
    provider: ModelProvider,
    safe_question: str,
    *,
    allowed: Sequence[str],
    limit: int,
    timeout_s: float,
) -> list[InvestigationTask] | None:
    catalogue = "\n".join(f"- {d}: {INVESTIGATION_DOMAINS[d][1]}" for d in allowed)
    declaration = FunctionDeclaration(
        name=PLAN_TOOL,
        description="Alan basina en fazla bir salt-okunur alt gorev bildir.",
        parameters={
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "tasks": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": limit,
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "domain": {"type": "string", "enum": list(allowed)},
                            "task": {"type": "string", "maxLength": MAX_TASK_CHARS},
                        },
                        "required": ["domain", "task"],
                    },
                }
            },
            "required": ["tasks"],
        },
    )
    response = provider.generate(
        ModelRequest(
            system=f"{_PLAN_SYSTEM}\n# Alanlar\n{catalogue}",
            messages=(ModelMessage(role="user", text=safe_question),),
            functions=(declaration,),
            tool_choice="required",
            max_output_tokens=1024,
            thinking_level="low",
            timeout_s=timeout_s,
            store=False,
        )
    )
    if response.status not in {"", "completed", "requires_action"}:
        return None
    if response.stop_reason == "max_tokens":
        return None
    call = next((c for c in response.function_calls if c.name == PLAN_TOOL), None)
    if call is None:
        return None
    return validate_tasks(call.arguments.get("tasks"), allowed=allowed, limit=limit)
