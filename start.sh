#!/bin/sh
set -e

cd "$(dirname "$0")"

if [ ! -x .venv/bin/python ]; then
    rm -f .venv/skriptora-ready
    echo "Creating Python environment ..."
    python3 -m venv .venv
fi

if [ ! -f .venv/skriptora-ready ]; then
    echo "Installing Skriptora and its dependencies ..."
    .venv/bin/python -m pip install -e .
    printf '%s\n' ready > .venv/skriptora-ready
fi

exec .venv/bin/python -m skriptora
