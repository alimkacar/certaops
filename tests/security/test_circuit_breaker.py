"""Devre kesici davranisi.

Rehber Madde 11: "Devre kesici kosullari" tanimli olmali. Test edilen sozlesme:

  1. Ardisik altyapi hatasi esigi asinca devre acilir.
  2. Devre acikken istek SAP'a **gonderilmez** (yan etki yok).
  3. Is/yetki hatalari (401/403/404/409) devreyi ACMAZ.
  4. Bekleme suresi sonunda tek deneme cagrisi gecer; basarirsa devre kapanir.
  5. Deneme cagrisi da hata verirse devre yeniden acilir.
  6. Yazma yolunda kesici belirsizlik URETMEZ: istek gonderilmedigi icin
     mutabakat gerekmez.
"""

from __future__ import annotations

import httpx
import pytest

from robotics_agent.adapters.sap import CircuitBreaker, CircuitOpen, ODataHttpCore
from robotics_agent.adapters.sap.errors import SAPError


class FakeClock:
    """Testin ilerlettigi monotonic saat."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def make_breaker(clock: FakeClock, *, threshold: int = 3, reset: float = 30.0) -> CircuitBreaker:
    return CircuitBreaker(
        name="S4Q", failure_threshold=threshold, reset_seconds=reset, clock=clock
    )


def make_core(breaker: CircuitBreaker, handler) -> ODataHttpCore:
    transport = httpx.MockTransport(handler)
    client = httpx.Client(transport=transport, base_url="https://s4hana.example")
    return ODataHttpCore(
        client=client,
        odata_version="v4",
        allowed_hosts=("s4hana.example",),
        max_retries=1,
        csrf_enabled=False,
        read_only=False,
        breaker=breaker,
        sleep=lambda _s: None,
    )


# --- Birim davranisi --------------------------------------------------------


def test_breaker_opens_after_threshold():
    clock = FakeClock()
    breaker = make_breaker(clock, threshold=3)

    for _ in range(2):
        breaker.allow()
        breaker.record_failure()
    assert breaker.state == "closed", "esik altinda devre kapali kalmali"

    breaker.allow()
    breaker.record_failure()
    assert breaker.state == "open"

    with pytest.raises(CircuitOpen) as exc:
        breaker.allow()
    assert exc.value.request_sent is False
    assert exc.value.code == "CIRCUIT_OPEN"














# --- HTTP cekirdegiyle entegrasyon ------------------------------------------








def test_write_is_blocked_before_request_leaves():
    """Devre acikken yazma istegi gonderilmez; mutabakat gerekmez."""
    clock = FakeClock()
    breaker = make_breaker(clock, threshold=1)
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.method)
        return httpx.Response(503, json={"error": {"message": {"value": "kapali"}}})

    core = make_core(breaker, handler)
    with pytest.raises(SAPError):
        core.request("GET", "/svc/Entity")
    assert breaker.state == "open"

    with pytest.raises(CircuitOpen) as exc:
        core.request("POST", "/svc/Entity", json_body={"a": 1})

    assert "POST" not in seen, "yazma istegi devre acikken cikmamali"
    assert exc.value.request_sent is False
