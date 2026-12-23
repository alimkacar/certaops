"""CertaOps genel API'si.

Adlar tembel yuklenir: ``certaops.runtime`` ve ``certaops.config`` bu paketin
icindedir, burada eager import dairesel bir baglanti olustururdu.
"""

from __future__ import annotations

from typing import Any

__version__ = "0.1.0"

__all__ = [
    "SAPAgentRuntime",
    "Settings",
    "build_provider",
    "get_settings",
    "setup_logging",
    "__version__",
]

_LAZY = {
    "Settings": ("certaops.config", "Settings"),
    "get_settings": ("certaops.config", "get_settings"),
    "setup_logging": ("certaops.config", "setup_logging"),
    "SAPAgentRuntime": ("certaops.runtime", "SAPAgentRuntime"),
    "build_provider": ("certaops.providers", "build_provider"),
}


def __getattr__(name: str) -> Any:
    target = _LAZY.get(name)
    if target is None:
        raise AttributeError(f"module 'certaops' has no attribute {name!r}")
    from importlib import import_module

    return getattr(import_module(target[0]), target[1])


def __dir__() -> list[str]:
    return sorted(__all__)
