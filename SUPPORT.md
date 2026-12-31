# Support

## Before opening an issue
- Run `python -m tdrive.cli doctor` and include the redacted output.
- Include OS, Python version, T-Drive version, install method, and exact command/logs (redact secrets).
- Never include Telegram session files, `api_hash`, recovery keys, node tokens, or private channel IDs.

## Good places to report
- Bugs / regressions: GitHub issue with reproduction steps.
- Docs problems: GitHub issue with the file/section.
- Security issues: see `SECURITY.md` (private report).

## Out of scope / needs caution
- Public hosting hardening beyond local/operator-managed setup.
- Claims of unlimited Telegram storage or guaranteed throughput.
- Running untrusted container images or exposing node-agent without TLS/auth.
