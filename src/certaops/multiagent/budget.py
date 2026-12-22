"""Inceleme butcesi (token + duvar saati) ve sinirli thread calistirici.

Python thread'i zorla oldurulemez. Bu yuzden sinir iki yerde uygulanir:

  * ``BudgetedProvider`` butce/sure dolunca yeni model cagrisini reddeder ve
    gec gelen yaniti atar; model yaniti olmadan yeni tool da calismaz.
  * ``run_bounded`` sure dolunca beklemeyi birakir. Kaynaklari yalniz onlari
    kullanan thread kapatir (cagiran kapatsaydi calisan isle yarisirdi).
"""

from __future__ import annotations

import contextvars
import threading
import time
from collections.abc import Callable, Hashable, Mapping
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import replace
from typing import Any

from ..providers import ModelProvider, ModelProviderError, ModelRequest, ModelResponse

__all__ = ["Budget", "BudgetExceeded", "BudgetedProvider", "run_bounded"]


class BudgetExceeded(ModelProviderError):
    """Butce doldu. Runtime bunu saglayici hatasi gibi ele alip donguyu keser."""

    kind = "budget"


class Budget:
    """Bir incelemenin butun model cagrilarinin paylastigi sayac."""

    def __init__(self, *, tokens: int, timeout_s: float) -> None:
        self.token_budget = tokens
        self.timeout_s = timeout_s
        self.started = time.monotonic()
        self.used = 0
        self.exhausted: set[str] = set()
        self._closed = threading.Event()
        self._lock = threading.Lock()

    def deadline(self, share: float = 1.0) -> float:
        return self.started + self.timeout_s * share

    def elapsed_s(self) -> float:
        return round(time.monotonic() - self.started, 3)

    def mark(self, reason: str) -> None:
        with self._lock:
            self.exhausted.add(reason)

    def reasons(self) -> list[str]:
        with self._lock:
            return sorted(self.exhausted)

    def add(self, tokens: int) -> None:
        with self._lock:
            self.used += tokens

    def blocker(self, *, ceiling: int, deadline: float) -> str:
        """Yeni bir model cagrisi baslatilamiyorsa nedeni, aksi halde bos."""
        if self._closed.is_set() or time.monotonic() >= deadline:
            reason = "timeout"
        elif self.used >= ceiling:
            reason = "tokens"
        else:
            return ""
        self.mark(reason)
        return reason

    def close(self) -> None:
        """Inceleme bitti: geride kalan thread'ler yeni cagri yapamaz."""
        self._closed.set()


class BudgetedProvider:
    """Tek bir calisana ait saglayiciyi ortak butceye baglar.

    Tek thread tarafindan kullanilir. Streaming sunulmaz.
    """

    def __init__(
        self, inner: ModelProvider, budget: Budget, *, ceiling: int, deadline: float
    ) -> None:
        self.inner = inner
        self.name = inner.name
        self.model = inner.model
        self.tokens = 0
        #: "" | "timeout" | "tokens" - bu calisani butcenin kesip kesmedigi.
        self.stopped = ""
        self._budget = budget
        self._ceiling = ceiling
        self._deadline = deadline

    def generate(self, request: ModelRequest) -> ModelResponse:
        self._check(ceiling=self._ceiling)
        remaining = max(self._deadline - time.monotonic(), 1.0)
        response = self.inner.generate(
            replace(request, stream=False, timeout_s=min(request.timeout_s, remaining))
        )
        spent = response.usage.total_tokens
        self.tokens += spent
        self._budget.add(spent)
        # Sure dolduktan sonra gelen yaniti at: icindeki tool cagrilari calismasin.
        self._check(ceiling=self._budget.used + 1)
        return response

    def _check(self, *, ceiling: int) -> None:
        reason = self._budget.blocker(ceiling=ceiling, deadline=self._deadline)
        if reason:
            self.stopped = reason
            raise BudgetExceeded(f"inceleme butcesi doldu ({reason})", provider=self.name)

    def close(self) -> None:
        self.inner.close()


def run_bounded(
    jobs: Mapping[Hashable, Callable[[], Any]], *, deadline: float
) -> dict[Hashable, Any]:
    """Isleri paralel calistirir; suresinde bitmeyen isin anahtari sonucta yer almaz.

    Her is cagiranin ``contextvars`` baglaminin kopyasinda kosar (log
    correlation). Is kendi hatasini yakalamak ve kaynagini kapatmak zorundadir.
    """
    pool = ThreadPoolExecutor(max_workers=len(jobs), thread_name_prefix="certaops-investigate")
    futures = {
        pool.submit(contextvars.copy_context().run, job): key for key, job in jobs.items()
    }
    try:
        done, _ = wait(futures, timeout=max(deadline - time.monotonic(), 0.0))
        return {futures[f]: f.result() for f in done}
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
