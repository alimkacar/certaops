"""MCP Streamable HTTP tasimasi: kimlik, ag sinirlari ve limitler.

Stateless calisir; oturum yoktur, her istek kendi `Authorization` basligindan
actor uretir. Kapilarin sirasi:

    Host/Origin -> metadata/yol -> basarisiz deneme kilidi -> kimlik
    -> actor limiti -> (SDK) govde siniri -> MCP

Actor istegin ASGI scope'una yazilir (paylasilan durum yok) ve `Authorization`
basligi alt katmana gecirilmez: token ne loglanir ne SAP'a tasinir. SAP'a
erisim her zaman sunucunun kendi SAP kimligiyle yapilir.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import os
from typing import Any
from urllib.parse import urlsplit

import anyio
import uvicorn
from mcp.server.transport_security import TransportSecurityMiddleware, TransportSecuritySettings
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from robotics_agent.channels.auth import (
    AuthenticationError,
    Authenticator,
    SharedRateLimiter,
    client_bucket,
)
from robotics_agent.config import get_settings, setup_logging
from robotics_agent.core import get_state_db
from robotics_agent.tools import load_all_tools

from . import mcp_app

log = logging.getLogger(__name__)

MCP_PATH = "/mcp"
_METADATA_PREFIX = "/.well-known/oauth-protected-resource"
_ACTOR_KEY = "certaops.actor"
_LOOPBACK = ("127.0.0.1", "localhost", "[::1]")
DEFAULT_ALLOWED_HOSTS = [entry for h in _LOOPBACK for entry in (h, f"{h}:*")]
DEFAULT_ALLOWED_ORIGINS = [
    f"{scheme}://{entry}" for scheme in ("http", "https") for entry in DEFAULT_ALLOWED_HOSTS
]


class ConfigError(RuntimeError):
    """HTTP cephesi bu yapilandirmayla baslatilamaz."""


def _is_loopback(host: str) -> bool:
    host = host.strip("[]").lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _hostname(entry: str) -> str:
    """Allowlist girdisinden (`ad`, `ad:*`, `[::1]:8765`) makine adi."""
    return urlsplit(f"//{entry.removesuffix(':*')}").hostname or ""


def _env_list(name: str, default: list[str]) -> list[str]:
    values = [v.strip() for v in os.getenv(name, "").split(",") if v.strip()]
    return values or default


def _public_url(host: str, port: int) -> str:
    configured = os.getenv("CERTAOPS_MCP_PUBLIC_URL", "").strip()
    if not configured:
        if not _is_loopback(host):
            raise ConfigError(
                "Loopback disinda dinlerken CERTAOPS_MCP_PUBLIC_URL (https) zorunludur."
            )
        netloc = f"[{host}]" if ":" in host and not host.startswith("[") else host
        return f"http://{netloc}:{port}{MCP_PATH}"
    parts = urlsplit(configured)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise ConfigError("CERTAOPS_MCP_PUBLIC_URL mutlak bir http(s) adresi olmali.")
    if parts.scheme != "https" and not _is_loopback(parts.hostname):
        # Bearer token duz metin tasinamaz.
        raise ConfigError("CERTAOPS_MCP_PUBLIC_URL loopback disinda https olmali.")
    return configured if parts.path.strip("/") else configured.rstrip("/") + MCP_PATH


def _metadata_url(resource: str) -> str:
    """RFC 9728 3.1: well-known parcasi host ile kaynak yolu arasina girer."""
    parts = urlsplit(resource)
    return f"{parts.scheme}://{parts.netloc}{_METADATA_PREFIX}{parts.path.rstrip('/')}"


def _reject(status: int, code: str, message: str, headers: dict[str, str] | None = None):
    return JSONResponse({"error": message, "code": code}, status_code=status, headers=headers)


class _Gate:
    """MCP uygulamasinin onundeki ASGI kapisi."""

    def __init__(
        self,
        app: Any,
        *,
        settings: Any,
        authenticator: Authenticator,
        security: TransportSecuritySettings,
        public_url: str,
    ) -> None:
        self.app = app
        self.settings = settings
        self.auth = authenticator
        self.security = TransportSecurityMiddleware(security)
        db = get_state_db(settings.state.db_path)
        per_minute = settings.security.rate_limit_per_minute
        self.actor_limiter = SharedRateLimiter(per_minute, db)
        # api.py ile ayni anahtar ve esik: denemeler kanallar arasinda toplanir.
        self.failures = SharedRateLimiter(max(5, per_minute // 3), db)
        # OAuth metadata yalniz bir yetkilendirme sunucusu varsa anlamlidir.
        self.metadata: dict[str, Any] | None = None
        self.metadata_url = ""
        if authenticator.mode == "oidc":
            self.metadata_url = _metadata_url(public_url)
            self.metadata = {
                "resource": public_url,
                "authorization_servers": [settings.security.oidc_issuer],
                "bearer_methods_supported": ["header"],
            }
        self.metadata_paths = {
            _METADATA_PREFIX,
            _METADATA_PREFIX + MCP_PATH,
            urlsplit(_metadata_url(public_url)).path,
        }

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        if scope["type"] != "http":
            return
        request = Request(scope)
        response = await self.security.validate_request(request)
        if response is None:
            response = self._route(request)
        if response is None:
            actor, response = await self._authenticate(request)
        if response is not None:
            await response(scope, receive, send)
            return
        forwarded = dict(scope)
        forwarded[_ACTOR_KEY] = actor
        forwarded["headers"] = [
            (k, v) for k, v in scope["headers"] if k.lower() != b"authorization"
        ]
        await self.app(forwarded, receive, send)

    def _route(self, request: Request) -> Response | None:
        path = request.url.path
        if path in self.metadata_paths and self.metadata and request.method == "GET":
            return Response(json.dumps(self.metadata), media_type="application/json")
        if path != MCP_PATH:
            return _reject(404, "NOT_FOUND", "Bulunamadi.")
        return None

    async def _authenticate(self, request: Request):
        """(actor, None) ya da (None, hata yaniti)."""
        if not self.auth.enabled:
            if not (request.client and _is_loopback(request.client.host)):
                return None, _reject(403, "LOOPBACK_ONLY", "Yalniz loopback.")
            actor = self.auth.resolve(None)
        else:
            bucket = client_bucket(
                request, trust_forwarded_for=self.settings.security.trust_forwarded_for
            )
            # Kilit dogrulamadan ONCE: kilitliyken dogru token tahmini de ise yaramaz.
            if await anyio.to_thread.run_sync(self.failures.blocked, bucket):
                return None, _reject(
                    429,
                    "AUTH_RATE_LIMITED",
                    "Cok fazla basarisiz kimlik dogrulama denemesi.",
                    {"Retry-After": str(self.failures.retry_after())},
                )
            headers = request.headers.getlist("authorization")
            try:
                if len(headers) > 1:
                    raise AuthenticationError("Birden fazla Authorization basligi.")
                actor = await anyio.to_thread.run_sync(
                    self.auth.resolve, headers[0] if headers else None
                )
            except Exception as exc:  # noqa: BLE001 - fail-closed, metin sizmaz
                log.warning(
                    "MCP kimlik dogrulama basarisiz | %s",
                    getattr(exc, "code", type(exc).__name__),
                )
                # Belirtecsiz istek tahmin degildir (OAuth kesfinin ilk adimi).
                if headers:
                    await anyio.to_thread.run_sync(
                        self.failures.record_failure, bucket, "\n".join(headers)
                    )
                return None, self._unauthorized(bool(headers))

        allowed, _ = await anyio.to_thread.run_sync(
            self.actor_limiter.check, f"mcp:{actor.tenant}:{actor.subject}"
        )
        if not allowed:
            return None, _reject(
                429,
                "RATE_LIMITED",
                "Istek limiti asildi.",
                {"Retry-After": str(self.actor_limiter.retry_after())},
            )
        return actor, None

    def _unauthorized(self, token_sent: bool) -> Response:
        challenge = ['realm="certaops"']
        if token_sent:
            challenge.append('error="invalid_token"')
        if self.metadata_url:
            challenge.append(f'resource_metadata="{self.metadata_url}"')
        return _reject(
            401,
            "UNAUTHENTICATED",
            "Gecerli bir bearer token gerekli.",
            {"WWW-Authenticate": f"Bearer {', '.join(challenge)}"},
        )


def _actor_from_request(ctx: Any):
    actor = ctx.request.scope.get(_ACTOR_KEY) if ctx.request is not None else None
    if actor is None:  # pragma: no cover - kapi atlanirsa fail-closed
        raise PermissionError("Istekte dogrulanmis actor yok.")
    return actor


def build_http_app(
    settings: Any,
    *,
    host: str,
    port: int,
    allow_unauthenticated_loopback: bool = False,
) -> Any:
    """Yapilandirmayi denetler ve ASGI uygulamasini kurar (fail-closed)."""
    settings.enforce_production_profile()
    security = settings.security
    allowed_hosts = _env_list("CERTAOPS_MCP_ALLOWED_HOSTS", DEFAULT_ALLOWED_HOSTS)
    allowed_origins = _env_list("CERTAOPS_MCP_ALLOWED_ORIGINS", DEFAULT_ALLOWED_ORIGINS)

    if security.auth_mode == "none":
        if not allow_unauthenticated_loopback:
            raise ConfigError(
                "AGENT_AUTH_MODE=none ile HTTP baslatilmaz. static_token/oidc kullanin ya "
                "da yalniz yerel deneme icin --allow-unauthenticated-loopback verin."
            )
        if not _is_loopback(host) or not all(
            _is_loopback(_hostname(entry)) for entry in allowed_hosts
        ):
            raise ConfigError(
                "Kimliksiz mod yalniz loopback'te calisir: --host ve "
                "CERTAOPS_MCP_ALLOWED_HOSTS loopback olmali."
            )
    elif security.auth_mode == "oidc":
        missing = [
            name
            for name, value in (
                ("AGENT_OIDC_ISSUER", security.oidc_issuer),
                ("AGENT_OIDC_JWKS_URL", security.oidc_jwks_url),
                ("AGENT_OIDC_AUDIENCE", security.oidc_audience),
            )
            if not value
        ]
        if missing:
            # Audience'siz dogrulama, baska servise verilmis token'i kabul eder.
            raise ConfigError(f"OIDC modunda zorunlu ayar bos: {', '.join(missing)}")
    elif security.auth_mode != "static_token":
        raise ConfigError(f"AGENT_AUTH_MODE gecersiz: {security.auth_mode}")

    public_url = _public_url(host, port)
    try:
        authenticator = Authenticator(settings)
    except (AuthenticationError, OSError, ValueError, KeyError) as exc:
        raise ConfigError(f"Kimlik dogrulayici kurulamadi ({type(exc).__name__}).") from exc

    load_all_tools()
    settings.ensure_dirs()
    transport_security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=allowed_hosts,
        allowed_origins=allowed_origins,
    )
    server = mcp_app.build_server(
        settings, actor_for=_actor_from_request, allow_write=False, transport="http"
    )
    app = server.streamable_http_app(
        streamable_http_path=MCP_PATH,
        json_response=True,
        stateless_http=True,
        max_request_body_size=security.max_request_bytes,
        transport_security=transport_security,
        host=host,
    )
    return _Gate(
        app,
        settings=settings,
        authenticator=authenticator,
        security=transport_security,
        public_url=public_url,
    )


def uvicorn_config(app: Any, **kwargs: Any) -> uvicorn.Config:
    # proxy_headers: uvicorn varsayilan olarak loopback'ten gelen
    # X-Forwarded-For ile istemci adresini degistirir; kaba kuvvet kovasi
    # boylece atlatilirdi. Basligi yalniz `_client_bucket` yorumlar.
    return uvicorn.Config(
        app, proxy_headers=False, server_header=False, log_config=None, lifespan="on", **kwargs
    )


def serve_http(
    settings: Any | None = None,
    *,
    host: str,
    port: int,
    allow_unauthenticated_loopback: bool = False,
) -> None:  # pragma: no cover - tasima katmani (smoke_mcp.py sinar)
    setup_logging()
    settings = settings or get_settings()
    app = build_http_app(
        settings,
        host=host,
        port=port,
        allow_unauthenticated_loopback=allow_unauthenticated_loopback,
    )
    log.info(
        "CertaOps MCP HTTP | http://%s:%d%s | auth=%s | yazma=kapali",
        host, port, MCP_PATH, settings.security.auth_mode,
    )
    uvicorn.Server(uvicorn_config(app, host=host, port=port)).run()
