#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 nao encontrado. Instale em https://www.python.org/downloads/ e rode de novo."
  exit 1
fi
if [ ! -d .venv ]; then
  echo "Primeira vez: preparando o ambiente, pode levar um minuto..."
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r requirements.txt
fi
echo "Tracker Telemetry API no ar em http://127.0.0.1:5000 (Ctrl+C encerra)"
( sleep 2; (xdg-open http://127.0.0.1:5000 2>/dev/null || open http://127.0.0.1:5000 2>/dev/null) & )
.venv/bin/python -m flask --app app run
