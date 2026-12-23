# Contributing

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -e ".[dev,oidc,mcp]"   # the mcp extra needs Python 3.11+
```

Everything below runs against the simulator. No SAP system or model key is needed.

## Before opening a pull request

```bash
ruff check .
pytest -q
python scripts/run_eval.py --strict
python scripts/verify.py
```

## Rules

- Identity, authorization, organizational scope, risk, approval, DLP, and audit decisions stay in
  deterministic code, never in prompts.
- Every tool is registered with a full `ToolSpec` and runs only through `execute_tool`.
- A SAP write with an unknown outcome is reconciled, never retried blindly.
- Add a test when it protects a behaviour that would hurt if it broke. Prefer one clear test over
  many variations of the same case.
- Never commit credentials, customer data, or real SAP document numbers.
