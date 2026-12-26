#!/usr/bin/env sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$ROOT"

if ! command -v python3 >/dev/null 2>&1; then
    echo "Python 3.11 or later is required. Install it from https://www.python.org/downloads/ and try again." >&2
    exit 1
fi
if ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1; then
    echo "Python 3.11 or later is required. Current interpreter: $(python3 --version 2>&1)" >&2
    exit 1
fi

if [ ! -x .venv/bin/python ]; then
    echo "Creating the private MyLifeOS Python environment..."
    python3 -m venv .venv
fi

if ! .venv/bin/python -c 'import flask, flask_sqlalchemy, psycopg, tzdata' >/dev/null 2>&1; then
    echo "Installing the required Python packages. Internet access is needed the first time."
    .venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt
fi

unset DATABASE_URL MYLIFE_DATABASE
if [ "${1:-}" = "--demo" ]; then
    exec .venv/bin/python tools/run_demo.py
fi
if [ "${1:-}" = "--check" ]; then
    exec .venv/bin/python tools/check_services.py
fi
exec .venv/bin/python launcher.py
