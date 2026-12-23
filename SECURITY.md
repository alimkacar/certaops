# Security policy

CertaOps is an alpha release. Only the latest version on `main` receives fixes.

## Reporting a vulnerability

Please do not open a public issue. Use **Security > Report a vulnerability** on the GitHub
repository. Include the affected version, the configuration (without secrets), and the steps to
reproduce. Do not include customer data or credentials.

## Scope

The most relevant reports concern authorization or organizational-scope bypass, approval reuse,
duplicate SAP writes, data leaking to the model, logs, or another user, and prompt injection that
leads to an unauthorized tool call. The design is described in [README.md](README.md#safety-boundary)
and [docs/DATA_HANDLING.md](docs/DATA_HANDLING.md).
