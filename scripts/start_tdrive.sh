#!/usr/bin/env bash
cd "$(dirname "$0")/.."
if [ -x .venv/bin/python ]; then
  exec .venv/bin/python -m tdrive.launcher start
fi
exec python3 -m tdrive.launcher start
