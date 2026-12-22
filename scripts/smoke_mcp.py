#!/usr/bin/env python3
"""MCP stdio ve Streamable HTTP tasimalarini gercek bir istemciyle uctan uca dogrula.

Sunucuyu alt surec olarak baslatir; tools, resources ve prompts yuzeylerini
dolasir. Varsayilan cagri salt-okunur ``sap_connection_health`` tool'udur; aktif
`.env` profili mock, API Hub veya QAS olabilir.

HTTP modu gecici bir principals dosyasi ve durum diziniyle static_token
sunucusu acar, belirtecsiz ve gecersiz token'li isteklerin 401 aldigini da sinar.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
INSTALL_HINT = "MCP SDK v2 gerekli (Python >= 3.11): pip install -e '.[mcp]'"


class SmokeFailure(RuntimeError):
    pass


def check(condition: object, message: str) -> None:
    if not condition:
        raise SmokeFailure(message)


def server_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(PROJECT_ROOT / "src")
    env["CERTAOPS_MCP_ALLOW_WRITE"] = "0"
    return env


async def exercise(client, tool_name: str, arguments: dict, transport: str) -> str:
    """Iki tasimada ayni sozlesme."""
    from mcp import MCPError

    names = sorted(tool.name for tool in (await client.list_tools()).tools)
    check(tool_name in names, f"'{tool_name}' MCP tarafindan bildirilmiyor.")
    forbidden = {"sap_pr_submit", "sap_generate_report"}.intersection(names)
    check(not forbidden, f"salt-okunur profilde yan etkili tool acik: {sorted(forbidden)}")

    result = await client.call_tool(tool_name, arguments)
    detail = " ".join(getattr(item, "text", "") for item in result.content)
    check(not result.is_error, f"{tool_name}: {detail[:500]}")
    check(result.structured_content, "structuredContent yok.")
    check(
        (result.meta or {}).get("certaops/content-trust") == "untrusted-data",
        "guvenilmeyen veri isareti yok.",
    )

    invalid = await client.call_tool(tool_name, {"olmayan_alan": 1})
    check(invalid.is_error, "semaya uymayan arguman reddedilmedi.")

    resources = [str(r.uri) for r in (await client.list_resources()).resources]
    check("certaops://governance" in resources, "yonetisim resource'u yok.")
    catalog = json.loads(
        (await client.read_resource("certaops://catalog/tools")).contents[0].text
    )
    check([t["name"] for t in catalog["tools"]] == names, "katalog tools/list ile uyusmuyor.")
    governance = json.loads(
        (await client.read_resource("certaops://governance")).contents[0].text
    )
    check(governance["transport"] == transport, "yonetisim ozeti yanlis tasima bildiriyor.")

    templates = (await client.list_resource_templates()).resource_templates
    if templates:
        try:
            await client.read_resource("certaops://evidence/ev_olmayan")
        except MCPError:
            pass
        else:
            raise SmokeFailure("olmayan evidence okunabildi.")

    prompts = (await client.list_prompts()).prompts
    if prompts:
        prompt = prompts[0]
        values = {a.name: "1000" for a in prompt.arguments or [] if a.required}
        rendered = await client.get_prompt(prompt.name, values)
        check(rendered.messages, "prompt bos dondu.")

    info = client.server_info
    return (
        f"GECTI [{transport}]: server={info.name if info else '?'} "
        f"protocol={client.protocol_version} tools={len(names)} "
        f"resources={len(resources)}+{len(templates)} prompts={len(prompts)} call={tool_name}"
    )


async def smoke_stdio(tool_name: str, arguments: dict, timeout_s: int) -> str:
    from mcp import Client, StdioServerParameters

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "certaops.mcp_server"],
        cwd=PROJECT_ROOT,
        env=server_env(),
    )
    async with Client(params, read_timeout_seconds=timeout_s) as client:
        return await exercise(client, tool_name, arguments, "stdio")


@contextlib.contextmanager
def http_server(timeout_s: int):
    """static_token modunda alt surec; (url, token) verir, PID'i ile kapatir."""
    token = secrets.token_urlsafe(32)
    with tempfile.TemporaryDirectory(prefix="certaops-smoke-") as tmp:
        from certaops.auth import hash_token

        principals = Path(tmp) / "principals.json"
        principals.write_text(
            json.dumps(
                {
                    "principals": [
                        {
                            "token_sha256": hash_token(token),
                            "subject": "smoke@certaops.test",
                            "tenant": os.getenv("SAP_TENANT", "100"),
                            "roles": ["ENGINEER"],
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        env = server_env()
        env.update(
            AGENT_AUTH_MODE="static_token",
            AGENT_PRINCIPALS_FILE=str(principals),
            AGENT_STATE_DIR=str(Path(tmp) / "state"),
            CERTAOPS_MCP_PUBLIC_URL="",
            CERTAOPS_MCP_ALLOWED_HOSTS="",
            CERTAOPS_MCP_ALLOWED_ORIGINS="",
        )
        process = subprocess.Popen(
            [sys.executable, "-m", "certaops.mcp_server", "--transport", "http",
             "--host", "127.0.0.1", "--port", str(port)],
            cwd=PROJECT_ROOT,
            env=env,
        )
        try:
            deadline = time.monotonic() + timeout_s
            while True:
                check(process.poll() is None, f"HTTP sunucusu cikti (kod {process.returncode}).")
                with contextlib.suppress(OSError):
                    socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
                    break
                check(time.monotonic() < deadline, "HTTP sunucusu zamaninda acilmadi.")
                time.sleep(0.1)
            yield f"http://127.0.0.1:{port}/mcp", token
        finally:
            process.terminate()
            try:
                process.wait(10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(10)


async def smoke_http(url: str, token: str, tool_name: str, arguments: dict, timeout_s: int) -> str:
    import httpx2
    from mcp import Client
    from mcp.client.streamable_http import streamable_http_client

    async with httpx2.AsyncClient(timeout=timeout_s) as anonymous:
        for headers in ({}, {"Authorization": "Bearer gecersiz-token"}):
            response = await anonymous.post(url, json={}, headers=headers)
            check(response.status_code == 401, f"yetkisiz istek {response.status_code} aldi.")
            check("www-authenticate" in response.headers, "WWW-Authenticate basligi yok.")

    async with (
        httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=timeout_s) as http,
        Client(streamable_http_client(url, http_client=http)) as client,
    ):
        return await exercise(client, tool_name, arguments, "http")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--transport", choices=("stdio", "http"), default="stdio")
    parser.add_argument("--tool", default="sap_connection_health")
    parser.add_argument("--arguments", default="{}", help="Tool argumanlari (JSON nesnesi).")
    parser.add_argument("--timeout", type=int, default=60)
    args = parser.parse_args(argv)

    try:
        arguments = json.loads(args.arguments)
    except json.JSONDecodeError as exc:
        print(f"Gecersiz --arguments JSON: {exc}", file=sys.stderr)
        return 2
    if not isinstance(arguments, dict):
        print("--arguments bir JSON nesnesi olmali.", file=sys.stderr)
        return 2

    try:
        import anyio
        import mcp_types  # noqa: F401 -- yalniz SDK v2'de vardir
    except ImportError:
        print(INSTALL_HINT, file=sys.stderr)
        return 2
    sys.path.insert(0, str(PROJECT_ROOT / "src"))

    try:
        if args.transport == "http":
            with http_server(args.timeout) as (url, token):
                line = anyio.run(smoke_http, url, token, args.tool, arguments, args.timeout)
        else:
            line = anyio.run(smoke_stdio, args.tool, arguments, args.timeout)
    except SmokeFailure as exc:
        print(f"KALDI: {exc}", file=sys.stderr)
        return 1
    except BaseException as exc:  # ExceptionGroup dahil
        inner = exc
        while getattr(inner, "exceptions", None):
            inner = inner.exceptions[0]
        if isinstance(inner, KeyboardInterrupt):
            raise
        print(f"KALDI: {type(inner).__name__}: {inner}", file=sys.stderr)
        return 1
    print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
