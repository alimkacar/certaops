"""Uzman yurutmesi: her uzman ayri runtime, backend, mesaj ve saglayici."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from typing import Any

from robotics_agent.config import Settings
from robotics_agent.contracts import ActorContext
from robotics_agent.observability import TelemetryCollector

from ..providers import ModelProvider
from ..runtime.agent import AgentTurn, SAPAgentRuntime
from .budget import Budget, BudgetedProvider

__all__ = ["SpecialistResult", "run_specialist"]

log = logging.getLogger(__name__)

#: Bulgusu senteze girebilecek durumlar.
USABLE_STATUSES = frozenset({"ok", "needs_review"})


@dataclass
class SpecialistResult:
    """Bir uzmanin sonucu. ``text``/``payloads`` istemciye donmez."""

    domain: str
    #: ok | needs_review | error | timeout | budget | skipped
    status: str
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    evidence_ids: list[str] = field(default_factory=list)
    tokens: int = 0
    error: str = ""
    text: str = field(default="", repr=False)
    payloads: list[str] = field(default_factory=list, repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "domain": self.domain,
            "status": self.status,
            "tool_calls": self.tool_calls,
            "evidence_ids": self.evidence_ids,
            "tokens": self.tokens,
            "error": self.error,
        }


def _json_dict(payload: str) -> dict[str, Any]:
    try:
        body = json.loads(payload)
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _evidence_ids(value: Any) -> list[str]:
    if isinstance(value, dict):
        own = [value["evidence_id"]] if isinstance(value.get("evidence_id"), str) else []
        return own + [i for item in value.values() for i in _evidence_ids(item)]
    if isinstance(value, list):
        return [i for item in value for i in _evidence_ids(item)]
    return []


def _from_turn(domain: str, turn: AgentTurn, provider: BudgetedProvider) -> SpecialistResult:
    result = SpecialistResult(domain=domain, status="ok", tokens=provider.tokens)
    for call in turn.tool_calls:
        body = _json_dict(call.result)
        result.tool_calls.append(
            {
                "name": call.name[:80],
                "is_error": call.is_error,
                "denial_code": str(body.get("denial_code") or "") if call.is_error else "",
            }
        )
        result.evidence_ids.extend(_evidence_ids(body))
        if not call.is_error:
            result.payloads.append(call.result)
    result.evidence_ids = list(dict.fromkeys(result.evidence_ids))
    if provider.stopped:
        # Runtime'in "saglayiciya ulasilamadi" metni burada yaniltici olur.
        result.status = "budget" if provider.stopped == "tokens" else "timeout"
        return result
    result.text = turn.text
    if turn.stop_reason == "provider_error":
        result.status = "error"
        result.error = "ModelProviderError"
    elif turn.needs_review:
        result.status = "needs_review"
    return result


def run_specialist(
    domain: str,
    message: str,
    *,
    settings: Settings,
    actor: ActorContext,
    provider_factory: Callable[[], ModelProvider],
    budget: Budget,
    ceiling: int,
    deadline: float,
    channel: str,
    telemetry: TelemetryCollector,
    correlation_id: str,
    fixed_packs: tuple[str, ...] | None,
) -> SpecialistResult:
    """Tek uzmani calistirir. Hata firlatmaz; kaynaklarini kendisi kapatir."""
    provider: BudgetedProvider | None = None
    runtime: SAPAgentRuntime | None = None
    try:
        provider = BudgetedProvider(
            provider_factory(), budget, ceiling=ceiling, deadline=deadline
        )
        runtime = SAPAgentRuntime(
            settings,
            provider=provider,
            actor=actor,
            channel=channel,
            telemetry=telemetry,
            fixed_packs=fixed_packs,
            correlation_id=correlation_id,
        )
        return _from_turn(domain, runtime.chat(message), provider)
    except Exception as exc:  # noqa: BLE001 - bir uzman digerlerini dusurmemeli
        log.error("uzman hatasi | %s | %s", domain, type(exc).__name__)
        return SpecialistResult(
            domain=domain,
            status="error",
            error=type(exc).__name__,
            tokens=provider.tokens if provider else 0,
        )
    finally:
        closeable = runtime or provider
        if closeable is not None:
            with suppress(Exception):
                closeable.close()
