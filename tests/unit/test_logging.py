"""Yapilandirilmis loglama: baglam, maskeleme ve dairesel tampon."""

from __future__ import annotations

import logging

import pytest

from robotics_agent.observability import context as log_ctx
from robotics_agent.observability.logging import (
    TextFormatter,
)


@pytest.fixture(autouse=True)
def _isolated_logging():
    """Her test kendi loglama kurulumuyla calisir ve arkasini toplar."""
    root = logging.getLogger()
    saved_handlers = list(root.handlers)
    saved_level = root.level
    log_ctx.clear()
    yield
    log_ctx.clear()
    for handler in list(root.handlers):
        root.removeHandler(handler)
    for handler in saved_handlers:
        root.addHandler(handler)
    root.setLevel(saved_level)


def _record(message: str, *args, level: int = logging.INFO, exc_info=None) -> logging.LogRecord:
    return logging.LogRecord(
        name="robotics_agent.test",
        level=level,
        pathname=__file__,
        lineno=1,
        msg=message,
        args=args,
        exc_info=exc_info,
    )


# --- Maskeleme -------------------------------------------------------------






def test_traceback_is_masked():
    try:
        raise ValueError("iletisim: ali@firma.test")
    except ValueError:
        import sys

        record = _record("patladi", level=logging.ERROR, exc_info=sys.exc_info())
    line = TextFormatter(mask=True).format(record)
    assert "ali@firma.test" not in line
    assert "ValueError" in line
