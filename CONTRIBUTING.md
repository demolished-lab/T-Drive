# Contributing

Thanks for contributing. Keep changes small, tested, and truthful to the actual implementation.

## Setup
```powershell
python -m venv .venv
.\.venv\Scripts\pip install -e .[dev]
```

## Checks
```powershell
.\.venv\Scripts\python.exe -m pytest -rs -q
```

## Guidelines
- Do not commit secrets (`config.json`, `.session`, recovery keys, tokens, local DBs, `.venv`).
- Prefer focused fixes over broad refactors.
- Add/update tests for behavior changes.
- Update docs when CLI/config/security behavior changes.
- Do not add fake benchmarks, fake screenshots, or unsupported product claims.
- For security-sensitive changes (crypto, auth, node agent, containers), explain threat/limit impact in the PR.
