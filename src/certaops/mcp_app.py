"""MCP protokol katmani: low-level SDK v2 sunucusu (stdio ve HTTP ortak).

Yonetisim burada DEGIL, `mcp_server.run_isolated_tool` arkasindadir. Bu modul
protokolun eksik biraktiklarini tamamlar: v2 low-level sunucu girdi semasini
uygulamaz ve istisnayi `isError`a cevirmez; ikisi de burada yapilir.

Actor hicbir zaman modulde veya closure'da tutulmaz; her istekte
`actor_for(ctx)` ile alinir.
"""

from __future__ import annotations

import functools
import json
import logging
import re
from collections.abc import Callable
from importlib.metadata import PackageNotFoundError, version
from typing import Any

import anyio
import mcp_types as types
from jsonschema import Draft202012Validator
from mcp.server.lowlevel import Server
from mcp.shared.exceptions import MCPError

from robotics_agent.contracts import ActorContext
from robotics_agent.tools.registry import REGISTRY, ToolSpec

from . import mcp_prompts
from . import mcp_server as core

log = logging.getLogger(__name__)

CATALOG_URI = "certaops://catalog/tools"
GOVERNANCE_URI = "certaops://governance"
EVIDENCE_TEMPLATE = "certaops://evidence/{evidence_id}"
_EVIDENCE_URI = re.compile(r"certaops://evidence/([A-Za-z0-9_-]{1,128})")

#: R0/R1 olsa da yerel durum degistiren tool'lar "salt okunur" ilan edilmez.
_STATEFUL_TOOLS = frozenset({"sap_generate_report", "sap_reconcile_execution"})
_ACRONYMS = {"sap": "SAP", "pr": "PR", "mrp": "MRP"}

#: `execute_tool`in beklenmeyen istisna dali: {"error": "TipAdi: metin"}.
_RAW_EXCEPTION = re.compile(r"[A-Za-z_]\w*: ")

_NOT_PROTECTED = (
    "pack router: modele hangi tool'larin gosterilecegine istemci karar verir",
    "muhakeme kademesi: istemcinin model ayaridir",
    "konusma gecmisi uzerinde DLP: gecmis istemcide tutulur",
    "tur bazli sema/sonuc butceleri",
    "dolayli prompt injection: icerik isaretlenir ama modelin uymasi garanti edilemez",
)
_PROTECTED = (
    "RBAC/ABAC ve organizasyon kapsami",
    "risk kademesi ve onay zorunlulugu",
    "idempotency ve mutabakat",
    "alan politikasi ve DLP (sonuc govdesi)",
    "denetim defteri ve kanit",
    "operator kapatma anahtari",
)


def tool_title(name: str) -> str:
    return " ".join(_ACRONYMS.get(w, w.capitalize()) for w in name.split("_"))


def tool_input_schema(spec: ToolSpec) -> dict[str, Any]:
    """Ilan edilen ve dogrulanan sema aynidir; bildirilmeyen alan kabul edilmez."""
    schema = dict(spec.input_schema)
    schema.setdefault("additionalProperties", False)
    return schema


def tool_annotations(spec: ToolSpec) -> types.ToolAnnotations:
    read_only = spec.risk_tier.level <= 1 and spec.name not in _STATEFUL_TOOLS
    return types.ToolAnnotations(
        read_only_hint=read_only,
        destructive_hint=spec.risk_tier.is_mutating,
        idempotent_hint=read_only or spec.idempotent,
        # SAP kapali, kurumsal bir sistemdir; acik dunya (web vb.) etkilesimi yok.
        open_world_hint=False,
    )


def _field_path(schema: dict[str, Any], parts: Any) -> str:
    """Hatali alanin yolu. Istemcinin uydurdugu anahtarlar `*` olur."""
    out: list[str] = []
    node: Any = schema
    for part in parts:
        node = node if isinstance(node, dict) else {}
        if isinstance(part, int):
            out.append(f"[{part}]")
            node = node.get("items")
        elif part in node.get("properties", {}):
            out.append(f".{part}")
            node = node["properties"][part]
        else:
            out.append(".*")
            node = node.get("additionalProperties")
    return "".join(out).lstrip(".") or "arguments"


def argument_problems(schema: dict[str, Any], arguments: dict[str, Any]) -> list[str]:
    """Semaya uymayan alanlar. Mesajlar yalniz SEMADAN gelen metni tasir.

    `jsonschema`nin kendi mesajlari gelen degeri icerir (IBAN, parola vb.);
    bu yuzden kullanilmaz.
    """
    problems: list[str] = []
    for error in Draft202012Validator(schema).iter_errors(arguments):
        path = _field_path(schema, error.absolute_path)
        rule = error.validator
        if rule == "required":
            missing = [n for n in error.validator_value if n not in error.instance]
            text = f"zorunlu alan eksik: {', '.join(missing)}"
        elif rule == "additionalProperties":
            allowed = ", ".join(error.schema.get("properties", {})) or "(hicbiri)"
            text = f"bilinmeyen alan var; izinli alanlar: {allowed}"
        elif rule == "type":
            text = f"tip '{error.validator_value}' olmali"
        elif rule == "enum":
            text = f"izinli degerler: {', '.join(map(str, error.validator_value))}"
        else:
            text = f"'{rule}' kisiti: {error.validator_value}"
        problems.append(f"{path}: {text}")
    return sorted(set(problems))[:8]


def _error(message: str, code: str, **extra: Any) -> tuple[str, bool]:
    return json.dumps({"error": message, "denial_code": code, **extra}, ensure_ascii=False), True


def _internal_error() -> tuple[str, bool]:
    return _error("Tool beklenmeyen bir hata verdi. Detay sunucu loglarinda.", "INTERNAL_ERROR")


def invoke_tool(
    settings: Any,
    actor: ActorContext,
    name: str,
    arguments: dict[str, Any],
    *,
    allow_write: bool | None,
) -> tuple[str, bool]:
    """Sema dogrulamasi + yonetisim kapilari + istisna metni temizligi (senkron)."""
    try:
        spec = REGISTRY.get(name)
        if spec is not None and not core.write_blocked(name, allow_write):
            problems = argument_problems(tool_input_schema(spec), arguments)
            if problems:
                log.warning("MCP gecersiz arguman | %s", name)
                return _error(
                    "Gecersiz arguman. Alanlari duzeltip tekrar deneyin.",
                    "INVALID_ARGUMENTS",
                    problems=problems,
                )
        payload, is_error = core.run_isolated_tool(
            settings, actor, name, arguments, allow_write=allow_write
        )
        if is_error:
            body = json.loads(payload)
            raw = set(body) == {"error"} and _RAW_EXCEPTION.match(str(body["error"]))
            if raw or "expected_schema" in body:
                return _internal_error()
        return payload, is_error
    except Exception as exc:  # noqa: BLE001 - metin istemciye gitmemeli
        log.error("MCP tool hatasi | %s | %s", name, type(exc).__name__)
        return _internal_error()


def _guarded(handler: Callable) -> Callable:
    """Beklenmeyen istisna metni protokol hatasina sizmasin.

    SDK'nin el sikismali (legacy) yolu bazi durumlarda `str(exc)` gonderebilir.
    """

    @functools.wraps(handler)
    async def wrapper(*args: Any) -> Any:
        try:
            return await handler(*args)
        except MCPError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.error("MCP istek hatasi | %s | %s", handler.__name__, type(exc).__name__)
            raise MCPError(
                code=types.INTERNAL_ERROR, message="Sunucu hatasi. Detay sunucu loglarinda."
            ) from None

    return wrapper


def _package_version() -> str:
    try:
        return version("certaops")
    except PackageNotFoundError:  # pragma: no cover - kaynak agacindan calisma
        return "0.0.0"


def build_server(
    settings: Any,
    *,
    actor_for: Callable[[Any], ActorContext],
    allow_write: bool | None,
    transport: str,
) -> Server:
    """MCP sunucusunu kurar. `actor_for(ctx)` istegin kimligini dondurur."""

    def visible(actor: ActorContext) -> list[str]:
        return core.exposed_tool_names(settings, actor, allow_write=allow_write)

    def catalog(actor: ActorContext) -> dict[str, Any]:
        return {
            "tools": [
                {
                    "name": name,
                    "title": tool_title(name),
                    "risk_tier": REGISTRY[name].risk_tier.value,
                    "domain": REGISTRY[name].domain,
                    "read_only": tool_annotations(REGISTRY[name]).read_only_hint,
                    "description": REGISTRY[name].description,
                }
                for name in visible(actor)
            ]
        }

    def governance(actor: ActorContext) -> dict[str, Any]:
        return {
            "transport": transport,
            "actor": {"subject": actor.subject, "roles": list(actor.roles)},
            "write_tools_enabled": core.write_enabled() if allow_write is None else allow_write,
            "sap": {"read_only": settings.sap.read_only, "dry_run": settings.sap.dry_run},
            "protected": list(_PROTECTED),
            "not_protected": list(_NOT_PROTECTED),
            "content_trust": {core.TRUST_META_KEY: core.TRUST_META_VALUE},
        }

    @_guarded
    async def list_tools(ctx, params):
        return types.ListToolsResult(
            tools=[
                types.Tool(
                    name=name,
                    title=tool_title(name),
                    description=REGISTRY[name].description,
                    input_schema=tool_input_schema(REGISTRY[name]),
                    annotations=tool_annotations(REGISTRY[name]),
                )
                for name in visible(actor_for(ctx))
            ]
        )

    @_guarded
    async def call_tool(ctx, params):
        # `execute_tool` senkron ve SAP cagrisinda bloklar; event loop'u
        # tikamamak icin ayri bir is parcaciginda calistirilir.
        payload, is_error = await anyio.to_thread.run_sync(
            functools.partial(
                invoke_tool,
                settings,
                actor_for(ctx),
                params.name,
                dict(params.arguments or {}),
                allow_write=allow_write,
            )
        )
        body = json.loads(payload)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=payload)],
            structured_content=body if isinstance(body, dict) else {"result": body},
            is_error=is_error,
            _meta={core.TRUST_META_KEY: core.TRUST_META_VALUE},
        )

    @_guarded
    async def list_resources(ctx, params):
        actor_for(ctx)
        return types.ListResourcesResult(
            resources=[
                types.Resource(
                    uri=CATALOG_URI,
                    name="tool-catalog",
                    title="Arac katalogu",
                    description="Bu kimligin gorebildigi tool'lar ve risk kademeleri.",
                    mime_type="application/json",
                ),
                types.Resource(
                    uri=GOVERNANCE_URI,
                    name="governance",
                    title="Yonetisim siniri",
                    description="Bu cephede neyin korundugu, neyin korunamadigi.",
                    mime_type="application/json",
                ),
            ]
        )

    @_guarded
    async def list_resource_templates(ctx, params):
        templates = []
        if "get_evidence" in visible(actor_for(ctx)):
            templates.append(
                types.ResourceTemplate(
                    uri_template=EVIDENCE_TEMPLATE,
                    name="evidence",
                    title="Kanit kaydi",
                    description="Bir tool sonucunun tam kaydi (get_evidence kapilariyla).",
                    mime_type="application/json",
                )
            )
        return types.ListResourceTemplatesResult(resource_templates=templates)

    @_guarded
    async def read_resource(ctx, params):
        actor = actor_for(ctx)
        uri = str(params.uri)
        meta = None
        if uri == CATALOG_URI:
            text = json.dumps(catalog(actor), ensure_ascii=False)
        elif uri == GOVERNANCE_URI:
            text = json.dumps(governance(actor), ensure_ascii=False)
        elif match := _EVIDENCE_URI.fullmatch(uri):
            # Depoya dogrudan erisilmez: policy, sahiplik, DLP ve audit
            # `get_evidence` tool yolunda isler.
            text, is_error = await anyio.to_thread.run_sync(
                functools.partial(
                    invoke_tool,
                    settings,
                    actor,
                    "get_evidence",
                    {"evidence_id": match[1]},
                    allow_write=False,
                )
            )
            if is_error or "denial_code" in json.loads(text):
                # "Yok" ile "senin degil" ayirt edilmez (varlik sizdirmama).
                raise MCPError(
                    code=types.INVALID_PARAMS,
                    message="Kaynak bulunamadi veya erisim yetkiniz yok.",
                )
            meta = {core.TRUST_META_KEY: core.TRUST_META_VALUE}
        else:
            raise MCPError(code=types.INVALID_PARAMS, message="Bilinmeyen kaynak.")
        return types.ReadResourceResult(
            contents=[
                types.TextResourceContents(
                    uri=uri, mime_type="application/json", text=text, _meta=meta
                )
            ]
        )

    @_guarded
    async def list_prompts(ctx, params):
        return types.ListPromptsResult(
            prompts=[
                types.Prompt(
                    name=spec.name,
                    title=spec.title,
                    description=spec.description,
                    arguments=[
                        types.PromptArgument(
                            name=a.name, description=a.description, required=a.required
                        )
                        for a in spec.arguments
                    ],
                )
                for spec in mcp_prompts.visible_prompts(visible(actor_for(ctx)))
            ]
        )

    @_guarded
    async def get_prompt(ctx, params):
        tools = visible(actor_for(ctx))
        spec = mcp_prompts.PROMPTS.get(params.name)
        if spec is None or spec.requires not in tools:
            raise MCPError(code=types.INVALID_PARAMS, message="Bilinmeyen prompt.")
        try:
            text = mcp_prompts.render(spec, dict(params.arguments or {}), tools)
        except ValueError as exc:
            raise MCPError(code=types.INVALID_PARAMS, message=str(exc)) from None
        return types.GetPromptResult(
            description=spec.description,
            messages=[
                types.PromptMessage(role="user", content=types.TextContent(type="text", text=text))
            ],
        )

    def input_schema_for(name: str) -> dict[str, Any] | None:
        spec = REGISTRY.get(name)
        return tool_input_schema(spec) if spec else None

    return Server(
        core.SERVER_NAME,
        version=_package_version(),
        title="CertaOps",
        instructions=core.INSTRUCTIONS,
        # SDK her tool cagrisinda sema icin tools/list calistirmasin.
        get_tool_input_schema=input_schema_for,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
        on_list_resources=list_resources,
        on_list_resource_templates=list_resource_templates,
        on_read_resource=read_resource,
        on_list_prompts=list_prompts,
        on_get_prompt=get_prompt,
    )
