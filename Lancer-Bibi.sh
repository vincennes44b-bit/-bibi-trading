#!/bin/sh
set -eu
cd "$(dirname "$0")"
python3 -m venv .bibi-venv
.bibi-venv/bin/python -m pip install -r requirements-terminal.txt
.bibi-venv/bin/python bibi.py
