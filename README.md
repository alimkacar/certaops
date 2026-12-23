<div align="center">
  <img src="assets/certaops-mark.svg" width="108" alt="CertaOps mark">
  <h1>CertaOps</h1>
  <p><strong>Policy-governed, read-only procurement intelligence for SAP S/4HANA</strong></p>
  <p>Ask operational questions in natural language while deterministic controls govern every SAP call.</p>
  <p>
    <img alt="Release 0.1.0" src="https://img.shields.io/badge/release-0.1.0-6D5DFB">
    <img alt="Python 3.10–3.13" src="https://img.shields.io/badge/Python-3.10%E2%80%933.13-3776AB?logo=python&logoColor=white">
    <img alt="21 SAP tools" src="https://img.shields.io/badge/SAP_tools-21-0FAAFF">
    <img alt="MIT License" src="https://img.shields.io/badge/license-MIT-0B2239">
  </p>
</div>

English | [Türkçe](README.tr.md)

> [!IMPORTANT]
> CertaOps is an independent open-source project. It is not affiliated with, sponsored by,
> certified by, or endorsed by SAP SE.

## What CertaOps is

CertaOps is a Python toolkit and operator console for AI-assisted SAP procurement analysis. A
buyer or auditor asks a question such as "why is this material short?" or "where is this
invoice stuck?", a language model picks from 21 bounded SAP tools, and the answer comes back
with SAP references attached.

The model may suggest a tool call. It cannot grant itself permissions, widen organizational
scope, disable DLP, lower a risk tier, approve an operation, or suppress the audit trail. Those
decisions stay in deterministic Python code, and that one rule shaped most of the design below.

The current release is deliberately **read-only**. Mutating tools are absent from the model,
HTTP API, and MCP catalogs when `SAP_READ_ONLY=true`, and the OData client independently rejects
`POST`, `PATCH`, `PUT`, `DELETE`, and `MERGE` before a request can leave the process. The
model-backed runtime has completed more than 20 hours of continuous read-only testing against
the SAP API Business Hub sandbox with both write locks enabled.

### What it answers

- material search and material context;
- stock, MRP shortages, and supplier comparisons;
- purchase orders, goods receipts, invoices, and document flow;
- supplier delivery, quality, and financial-risk views;
- connection, capability, authorization, audit, and reconciliation diagnostics;
- structured reports generated from SAP-sourced results.

## Architecture

```mermaid
flowchart LR
    U[Operator / API client] --> A[Authenticated HTTP API]
    U2[MCP client] --> M[MCP server: stdio / HTTP]
    A -. optional .-> I[Investigation: planner, specialists, verifier]
    A --> R[Pack router]
    R --> L[Model runtime]
    L -. proposes .-> T[Bounded tool registry]
    M --> T
    I --> T
    T --> P[RBAC / ABAC / risk / approval]
    P --> S[SAP adapter]
    S --> O[OData V4 / V2]
    S --> X[S/4HANA simulator]
    S --> D[DLP / output policy]
    D --> E[Audit / evidence / telemetry]
```

One `/chat` turn is one model loop: the channel resolves the caller into an `ActorContext`, a
rule-based router chooses which tool packs the model may see, the model proposes calls, and
every call passes the policy gate, the SAP adapter, DLP, and the audit ledger in that order.

All code lives in one package, `src/certaops`; the layout is described under
[Repository layout](#repository-layout).

## What we built and why

| Part | Why it exists |
|---|---|
| Single agent runtime with domain profiles | A domain (procurement, planning, P2P, platform) is a prompt fragment, a tool pack, an iteration budget, and access scopes. All four are data, so one runtime reads them and runs one model loop instead of one agent per domain. |
| Two-stage, rule-based tool routing | Only a small bootstrap pack is visible at first; the router then opens the domain packs the actor is authorized for. A mutating tool the actor may not use is never shown to the model. Routing is rule-based (Turkish inflection and common typos included) and spends no model tokens. |
| `ToolSpec` contract | Every tool declares its risk tier, required scopes, approval policy, idempotency behaviour, timeout, and result token budget. `execute_tool` refuses to run a handler without a policy decision. |
| Policy decision point, deny by default | Unknown tool, missing scope, out-of-scope plant or company code, closed write window: each is checked before the handler runs, and the decision is written to the audit ledger. |
| Three-axis risk model | A static R0–R4 tier, a D0–D3 data class, and a 0–100 impact score computed at call time from SAP-verified values. A 500 EUR request and a 2 million EUR request no longer share one label, and runtime scoring can raise a tier but never lower it. |
| Approval records | "The user said yes in chat" is not evidence. An approval is bound to the SHA-256 of the payload, expires, is single-use, and enforces separation of duties. SAP Build Process Automation can supply it; a local gateway implements the same contract. |
| Provider-neutral model contracts | The runtime never sees a provider SDK type. Gemini (Developer API or Vertex AI) is the default; Anthropic is optional and exists to prove the contract really is provider-neutral. Security logic therefore lives in one code path. |
| Direct-answer path | When a question maps deterministically to one read-only tool, the model is not called at all and SAP data never leaves the process. If the model already called the tool and the result is self-contained, it is not sent back for rephrasing. Only allowlisted read tools qualify, and the policy gate, DLP, and audit still run. |
| Evidence handles and result budgets | The model sees a summary; the full SAP record is stored behind an unguessable handle bound to tenant and user. Trimming never drops business IDs, amounts, ETags, approvals, or policy decisions. |
| Field policy, DLP, and pseudonyms | Tool access and field access are separate decisions. DLP classifies by field name as well as by pattern. Depending on where data is going, D3 values are masked, dropped, denied, or replaced with per-tenant HMAC pseudonyms, so "is this the same supplier?" stays answerable without exposing the raw value. |
| Tenant-scoped cache | A badly keyed cache gives the right answer to the wrong person. Keys include tenant, scope hash, organization, and tool version; D3 data is never cached. |
| Tamper-evident audit ledger | Each call records actor, policy decision, before/after, SAP message, and correlation ID in a hash chain that `verify()` checks. Checkpoints can be exported to an external append-only store. |
| SQLite with WAL and `BEGIN IMMEDIATE` | Approvals, idempotency, sessions, audit, and evidence must survive restarts and be consistent across uvicorn workers. Moving to PostgreSQL or HANA changes one module. |
| OData V4 first, V2 as fallback | V4 gives ETags, server-driven paging, JSON `$batch`, and a structured error model. V2 fills gaps where no released V4 service exists. Service contracts are verified against `$metadata`, and CI checks them against recorded EDMX files. |
| HTTP core | Host allowlist against SSRF, CSRF fetch with one refresh, retries only where safe and respecting `Retry-After`, and a circuit breaker so an SAP outage fails fast instead of filling the thread pool. |
| Bounded read concurrency | Measured: a sandbox OData call takes about 150–360 ms while the Python side spends 1–31 ms, and `sap_material_360` makes six independent reads. Running them together cuts turn time by about 60%. |
| S/4HANA simulator | The whole flow, including MRP supply and demand, runs without SAP access. It implements the same backend ports, so the tool layer cannot tell the difference. |
| Same-origin operator console | Vanilla HTML, CSS, and JavaScript served from the API origin under a strict CSP. No CORS, no token sent to another origin, no CDN, and no Node build step. Answers are shown next to the SAP records they were read from, in Turkish and English, with task names instead of tool codes. The bundled font is Atkinson Hyperlegible Next (OFL). |
| Runtime settings allowlist | The console can change only listed settings, within bounds, and consequential changes need a second person. Authentication, SAP credentials, and the egress allowlist are deployment decisions and cannot be changed from a browser. |
| Optional MCP server | For Claude Desktop, VS Code, or Cursor, over stdio or authenticated Streamable HTTP. Tools, resources, and prompts are filtered by the caller's permissions, and every call still goes through `execute_tool`, so authorization, risk, approval, idempotency, DLP, and audit apply. |
| Optional multi-agent investigation | For questions that span SAP domains. A planner that never sees SAP data splits the question, read-only specialists with reduced permissions run in parallel, a synthesizer with no tools writes the answer, and deterministic code checks the document numbers, dates, and amounts in it against the tool results. |
| Eval gate in CI | Separate from unit tests, it measures the behaviour of the system including the model. Security categories must pass at 100%. |

### SAP ECC 6.0 EHP8 path

ECC reuses the same HTTP, authentication, error, and contract layer, but not the S/4 query
patterns. EHP8 has no released public OData API and no OData V4 without RAP, so the ECC adapter
targets custom Z-Gateway OData V2 services that wrap BAPIs: joins happen in CDS rather than in
Python, document flow is built from EKBE, and idempotency is kept in an SAP-side table instead of
a header-text search. Every ECC service is reported as custom, never as released. The required
ABAP objects are listed in [docs/ECC_ABAP_REQUIREMENTS.md](docs/ECC_ABAP_REQUIREMENTS.md).

## What we deliberately did not use

| Alternative | Why not | Used instead |
|---|---|---|
| One agent per SAP domain with handoffs | A multi-domain question cost one model turn per domain, results were merged outside the model, and the handoff envelope was an extra security surface. | Single runtime by default; domains are data. The multi-agent path is opt-in, runs only for multi-domain questions, and passes structured findings to a tool-less synthesizer instead of handing control between agents. |
| An agent framework (LangChain, LangGraph, and similar) | The policy gate, DLP, and budgets had to sit in one code path that we control. | Our own loop in `certaops/runtime/agent.py`. |
| Showing every tool schema on every turn | Token cost and attack surface. | Bootstrap pack plus routed, authorized domain packs within a 3,000-token schema budget per agent. |
| Model-based intent routing | Spends tokens and is not deterministic. | Rule-based router. |
| Sending full SAP payloads back to the model | Data egress and token cost. | Evidence handles, field projection, and the direct-answer path. |
| Regex-only masking | A value that does not match a pattern slips through. | Classification by field name plus patterns in one DLP engine. |
| `***` masking | Destroys the ability to compare records. | Per-tenant HMAC pseudonyms: deterministic, not reversible without the key, not correlatable across tenants. |
| Sanitizing streamed text chunk by chunk | A secret split across two chunks matches in neither. | Boundary-safe streaming DLP. |
| Caching by tool name and arguments | Field-level authorization and tenant isolation break in one move. | Keys that include every authorization and isolation dimension. |
| Direct table reads and GUI automation (RPA) | They sit outside released, versioned API contracts. | Released OData V4, then V2 or SOAP, then a controlled custom API; table reads and RPA are documented exceptions only. |
| RFC via PyRFC for ECC | Needs the NetWeaver RFC SDK binary, which pip cannot install, and would bypass the HTTP, authentication, retry, and allowlist layer. | Z-Gateway OData V2 services wrapping BAPIs. |
| An async rewrite for parallel reads | Same gain, but the whole tool layer would be rewritten. | Threads inside a single tool call; `httpx.Client` is thread-safe and the breaker is lock-protected. |
| Calling the audit log immutable | Anyone with write access to the database could rebuild the chain. | A tamper-evident chain plus exportable checkpoints, with the limit stated in code. |
| A separate-origin frontend with a build step | Requires CORS and sending the token to another origin, and adds a supply chain. | Same-origin vanilla console. |
| MCP as the primary interface | In MCP the loop belongs to the client, so pack routing, reasoning tier, history DLP, per-turn budgets, and the direct-answer path cannot be enforced. | Our own agent loop; MCP is an optional facade. |

## How the design changed

Several parts exist because an earlier version got something wrong. The code keeps these notes
next to the fix:

| Earlier approach | Problem | Now |
|---|---|---|
| One `SAPDomainAgent` per domain | N times the model cost, plus a handoff path to secure | One runtime with domain profiles |
| Masking by regex at one point (tool results) | Missed values that did not match; error paths never reached DLP | Field-aware DLP and a separate output gate for errors and model text |
| A single risk label per tool | Small and very large requests looked the same | Static impact profile plus runtime score |
| Retention cleanup at startup and on access | Expired sessions and evidence stayed on disk in long-running processes | Periodic purge job with a declared period per data type |
| Encryption settings declared but never read | `.env.example` promised encryption that did not happen | AES-256-GCM for evidence, sessions, and audit; encryption without a key refuses to start |
| A fresh `$metadata` fetch for every new session | Repeated contract calls | Process-wide schema cache |

Commit history: first public toolkit on 1 August 2026; provider-layer migration (Gemini default,
Anthropic optional) and removal of redundant tools on 17 August; read-only release and CI
stabilization on 2 September; security, concurrency, and correctness fixes on 7 September;
sandbox `401` diagnostics on 13 September.

## Safety boundary

| Control | Enforcement |
|---|---|
| Identity | Static-token or OIDC authentication; role and scope checks on every request |
| SAP scope | Tenant, company code, plant, and purchasing-organization ABAC |
| Read-only mode | Catalog filter, policy denial, backend denial, and HTTP-method denial |
| Risk | R0–R4 tool tier plus runtime impact scoring |
| Privacy | Field projection, D0–D3 classification, DLP, masking, and pseudonymization |
| Network | SAP host allowlist, TLS verification, bounded timeout/retry, and circuit breaker |
| Audit | Correlation metadata, evidence handles, and a tamper-evident hash chain |
| Cost/performance | Schema, result, SAP-call, iteration, and concurrency budgets |

## Requirements

- Python 3.10–3.13
- macOS, Linux, or Windows
- a Gemini or Anthropic API key for conversational answers
- optional: an authorized SAP S/4HANA OData endpoint for live reads

The simulator, deterministic tools, tests, and acceptance checks need neither a model key nor an
SAP tenant.

## Quick start

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"

python scripts/demo.py
python scripts/verify.py
pytest -q
```

On Windows PowerShell, activate the environment with `.venv\Scripts\Activate.ps1`.

Explore the deterministic tool layer without a model:

```bash
python scripts/demo.py --list
python scripts/demo.py --tokens
python scripts/demo.py --tool sap_material_360 --args '{"material_id":"SFT-SCN-270"}'
```

## Configure a model provider

Real values belong only in `.env`, never in an example file, shell history, or source code.

```bash
cp .env.example .env
chmod 600 .env
```

Gemini Developer API:

```ini
MODEL_PROVIDER=gemini
MODEL_NAME=gemini-3.7-flash
GEMINI_BACKEND=developer
GEMINI_API_KEY=<your-gemini-key>
GEMINI_STORE_INTERACTIONS=false
```

Gemini on Vertex AI:

```ini
MODEL_PROVIDER=gemini
MODEL_NAME=gemini-3.7-flash
GEMINI_BACKEND=vertex
GOOGLE_CLOUD_PROJECT=<project-id>
GOOGLE_CLOUD_LOCATION=europe-west4
```

Anthropic:

```ini
MODEL_PROVIDER=anthropic
MODEL_NAME=claude-sonnet-5
ANTHROPIC_API_KEY=<your-anthropic-key>
```

```bash
python -m pip install -e ".[anthropic]"
```

`MODEL_PROVIDER` is authoritative. If keys for more than one provider exist, the launcher uses the
explicit provider and validates that provider's credential.

## Start the operator console

![CertaOps console: questions grouped by purchasing, planning and finance](assets/console-en.png)

*Simulation mode with sample data.*

On macOS, double-click `baslat.command` or run it in Terminal. The menu asks for the data source
and role, then opens the console in the browser.

```bash
./baslat.command
./baslat.command --sim --rol denetci
./baslat.command --sap --rol satinalmaci
PORT=8123 ./baslat.command --sap --rol denetci
```

| Role | Intended use |
|---|---|
| `denetci` | Health, logs, audit, and read-only operational review |
| `satinalmaci` | Procurement analysis and no-write request drafts |
| `onaylayici` | Approval-flow visibility for future-write regression work |

The launcher creates local role tokens once in `.env.local`, stores only their hashes in
`config/principals.json`, keeps both SAP write locks enabled, copies the selected token to the
clipboard, and binds the service to `127.0.0.1`.

On any platform:

```bash
python scripts/run_api.py
```

Then open `http://127.0.0.1:8000/ui`. API documentation is at `http://127.0.0.1:8000/docs`.

## Connect to live SAP

Keep both read-only locks enabled:

```ini
SAP_BACKEND=odata
SAP_SYSTEM_ALIAS=S4Q
SAP_BASE_URL=https://s4hana.example
SAP_ALLOWED_HOSTS=s4hana.example
SAP_AUTH_MODE=oauth2
SAP_OAUTH_TOKEN_URL=https://identity.example/oauth/token
SAP_OAUTH_CLIENT_ID=<client-id>
SAP_OAUTH_CLIENT_SECRET=<client-secret>
SAP_CLIENT=100
SAP_COMPANY_CODE=1000
SAP_PLANT=1100
SAP_PURCH_ORG=1000
SAP_READ_ONLY=true
SAP_DRY_RUN=true
```

Supported connection paths are OAuth 2.0 client credentials, SAP BTP Destination, the SAP API
Business Hub sandbox, and development-only Basic authentication. Production profiles refuse to
start when TLS verification, authentication, state encryption, host restrictions, or read-only
controls are unsafe.

Run live integration tests only against an authorized quality tenant:

```bash
SAP_INTEGRATION_TESTS=1 SAP_INTEGRATION_MATERIAL=<material-id> pytest tests/integration -v
```

> [!CAUTION]
> `--sap` performs real reads against the endpoint configured in `.env`. It does not enable SAP
> writes. Validate service paths, custom fields, authorization roles, and business semantics in a
> quality tenant before production use.

## Data sent to the model provider

Conversational mode sends the user's prompt and the minimum tool context needed for synthesis to
the configured provider. Tool results pass through field policy and DLP before they leave the
process; D3 fields are masked, dropped, denied, or replaced with tenant-scoped pseudonyms
according to the active sink policy. Questions answered by the direct-answer shortcut send nothing to the provider.

This is a technical control, not a substitute for a data-processing agreement. Before using live
SAP data, confirm the provider, region, retention settings, account terms, and your
organization's privacy policy. Use the simulator when external model egress is not approved.
Retention periods and data classes are documented in [docs/DATA_HANDLING.md](docs/DATA_HANDLING.md).

## HTTP API

| Endpoint | Purpose |
|---|---|
| `GET /health` | Runtime, model, SAP backend, retention, and safety posture |
| `POST /chat` | One governed conversational turn |
| `POST /investigate` | Read-only multi-domain investigation; returns 404 unless enabled |
| `GET /tools` | Actor-visible tool and risk contracts |
| `GET /agents` | Domain/profile catalog |
| `GET /telemetry` | Token, cache, policy, privacy, and SAP-call metrics |
| `GET /sessions` | List actor-owned sessions |
| `DELETE /sessions/{id}` | Delete an actor-owned session |
| `GET /audit/recent` | Tenant-filtered audit records; requires `audit.read` |
| `GET /logs` | Masked in-memory logs; requires `audit.read` |
| `GET /ui/mcp` | Secret-free MCP status and client template |
| `POST /ui/mcp/test` | Read-only MCP initialize/tools-list diagnostic |

## MCP server

The MCP extra needs Python 3.11 or newer (official SDK v2); the rest of CertaOps still runs on 3.10.

```bash
python -m pip install -e ".[mcp]"
certaops-mcp --list
certaops-mcp                                            # stdio
certaops-mcp --transport http --host 127.0.0.1 --port 8765
```

```json
{
  "mcpServers": {
    "certaops": {
      "command": "/absolute/path/to/certaops/.venv/bin/certaops-mcp",
      "cwd": "/absolute/path/to/certaops",
      "env": {
        "SAP_BACKEND": "mock",
        "SAP_READ_ONLY": "true",
        "SAP_DRY_RUN": "true",
        "CERTAOPS_MCP_ALLOW_WRITE": "0"
      }
    }
  }
}
```

The stdio server acts as one process-scoped user and has no per-request authentication. For
several users, run the HTTP transport: each request resolves its own actor from a static or OIDC
bearer token, write tools are always closed, and Host/Origin checks and rate limits apply. The
server refuses to start over HTTP without authentication unless you explicitly allow it on
loopback. Inject SAP credentials from the environment or a secret store rather than committed
configuration. Setup and threat model: [docs/MCP.md](docs/MCP.md) (Turkish).

## Multi-agent investigation

Off by default. Set `AGENT_MULTI_AGENT_ENABLED=true`, then use `POST /investigate` or
`/investigate <question>` in the CLI.

| Step | Boundary |
|---|---|
| Planner | Sees the DLP-filtered question and the domain list, never SAP data. Code validates the plan and falls back to rules if it is invalid. |
| Specialists | One isolated runtime per domain, in parallel, with the caller's permissions cut down to reads. |
| Synthesizer | Has no tools. Findings reach it marked as untrusted data. |
| Verifier | Plain code, no model. Unsupported values trigger one repair, then are marked in the answer and flagged for review. |

If only one domain matches, a single runtime answers instead. Token, time, and iteration budgets
cover the whole investigation. The verifier checks that a value exists in the tool results, not
that the sentence around it is right. Design and known limits:
[docs/MULTI_AGENT.md](docs/MULTI_AGENT.md) (Turkish).

## Tool catalog

The registry holds 21 tools; 20 are visible in the default read-only catalog. The dormant
`sap_pr_submit` write exists only for isolated future-write regression tests and is denied by the
current release boundary.

| Domain | Representative tools |
|---|---|
| Platform | `sap_connection_health`, `sap_discover_capabilities`, `sap_get_execution_audit` |
| Master data | `sap_search_materials`, `sap_material_360` |
| Planning | `sap_stock_overview`, `sap_mrp_shortage_explain` |
| Procurement | `sap_compare_vendors`, `sap_supplier_score_360`, `sap_track_purchase_orders` |
| Procure-to-pay | `sap_document_flow`, `sap_purchase_order_360`, `sap_supplier_invoice_status`, `sap_invoice_block_explain` |
| Reporting | `sap_generate_report` |

Document relationships are never inferred. Each edge carries an SAP reference field such as
`EKPO-BANFN`, `MSEG-EBELN`, or `RSEG-EBELN`.

## Verification

| Check | What it covers |
|---|---|
| CI test suite | About 260 focused tests: authorization, approvals, duplicate-write protection, data protection, concurrency, multi-agent, OData mapping, and end-to-end flow, on Python 3.10 and 3.13 |
| Eval gate | Model-inclusive behaviour; security categories must pass at 100% |
| Performance gate | Schema token budget per agent, result budgets, SAP-call budgets (no N+1), read-only p95, and cross-tenant cache isolation |
| Supply chain | `pip-audit`, an SBOM, and Gitleaks across the full history |
| SAP API Business Hub soak | 20+ hours of continuous read-only use with both write locks enabled |

Simulator latency does not predict WAN, SAP workload, authorization, or custom-service latency.
The sandbox run validates the public API surface and the long-running read path; it does not
prove customer-tenant semantics or production capacity.

## Project status

CertaOps is an alpha release for architecture evaluation, simulator-backed development, and
controlled quality-tenant pilots. It is not a certified SAP product or a production support
offering. Production use still needs organization-specific threat modeling, managed identity and
secrets, external highly available state, immutable audit export, monitoring, backup, and
incident-response procedures.

## Repository layout

```text
src/certaops/
  runtime/        the single model loop and its domain profiles
  multiagent/     optional planner, specialists, and verifier
  mcp_*.py        MCP server over stdio and Streamable HTTP
  providers/      Gemini and Anthropic adapters
  core/           policy, approvals, idempotency, audit, sessions
  tools/          SAP tools and the tool registry
  sap/, adapters/ simulator, S/4HANA, ECC, and HTTP clients
  privacy/, risk/ data classification, DLP, and risk scoring
  channels/       REST API, CLI, and console endpoints
  webui/          operator console (HTML, CSS, JavaScript)
tests/            unit, security, multiagent, integration, eval
scripts/          launcher, demo, acceptance checks, SAP diagnostics
docs/             MCP, multi-agent, data handling, ECC requirements
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for the development workflow and [SECURITY.md](SECURITY.md)
for reporting vulnerabilities.

## Repository hygiene

`.env` files, private keys, local principals, SQLite state, logs, generated reports, archives,
and build outputs are ignored by Git; only sanitized `*.example` templates are versioned. If a
credential is ever committed, deleting the file is not enough: revoke it first, then rewrite the
history before publishing.

Changes must keep the core rule: identity, authorization, organizational scope, risk, approval,
DLP, and audit decisions stay in deterministic code, never in prompts.

## License and trademarks

Released under the [MIT License](LICENSE).

SAP and SAP S/4HANA are trademarks or registered trademarks of SAP SE or its affiliates in Germany
and other countries. Their use here describes interoperability only. No SAP logo or proprietary
artwork is included.
