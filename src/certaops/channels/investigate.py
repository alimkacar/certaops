"""``POST /investigate``: istege bagli, durumsuz cok alanli inceleme.

Kapaliyken (varsayilan) router BOS doner: uc nokta kayitli olmaz (404).
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from certaops.multiagent import investigate

from ..config import Settings
from ..contracts import ActorContext
from ..observability import TelemetryCollector

__all__ = ["build_investigate_router"]

log = logging.getLogger(__name__)


class InvestigateRequest(BaseModel):
    message: str = Field(description="Incelenecek soru.", max_length=20_000)


def build_investigate_router(
    *,
    settings: Settings,
    actor_dependency: Callable[..., ActorContext],
    telemetry: TelemetryCollector | None = None,
) -> APIRouter:
    router = APIRouter()
    if not settings.multi_agent.enabled:
        return router

    # Actor basina ayni anda tek inceleme. Surec icidir: coklu worker'da
    # sinir worker basinadir.
    active: set[tuple[str, str]] = set()
    lock = threading.Lock()

    @router.post("/investigate", summary="Cok alanli salt-okunur inceleme")
    def post_investigate(
        request: InvestigateRequest,
        http_request: Request,
        actor: ActorContext = Depends(actor_dependency),  # noqa: B008 - FastAPI idiomu
    ) -> dict[str, Any]:
        if not request.message.strip():
            raise HTTPException(
                status_code=400,
                detail={"error": "message bos olamaz.", "code": "EMPTY_MESSAGE"},
            )
        key = (actor.tenant, actor.subject)
        with lock:
            if key in active:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "error": "Devam eden bir incelemeniz var.",
                        "code": "INVESTIGATION_BUSY",
                    },
                )
            active.add(key)
        try:
            return investigate(
                request.message,
                actor=actor,
                settings=settings,
                channel="api",
                telemetry=telemetry,
            ).to_dict()
        except Exception as exc:  # noqa: BLE001 - ham hata istemciye donmez
            log.error("inceleme hatasi | %s", type(exc).__name__)
            raise HTTPException(
                status_code=502,
                detail={
                    "error": "Inceleme tamamlanamadi.",
                    "code": type(exc).__name__,
                    "correlation_id": getattr(http_request.state, "correlation_id", ""),
                },
            ) from exc
        finally:
            with lock:
                active.discard(key)

    return router
