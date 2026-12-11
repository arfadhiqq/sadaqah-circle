#!/usr/bin/env bash
# Start Sadaqah Circle on macOS / Linux:  ./run.sh
set -e
cd "$(dirname "$0")"
PY=$(command -v python3 || command -v python)
[ -z "$PY" ] && { echo "Install Python 3.11+ from https://www.python.org/downloads/"; exit 1; }
[ -d venv ] || { echo "First run: preparing the app..."; "$PY" -m venv venv; }
. venv/bin/activate
python -m pip install --disable-pip-version-check -q -r requirements.txt
python manage.py setup
echo; echo " Sadaqah Circle is running at http://127.0.0.1:8000  (Ctrl+C to stop)"; echo
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
