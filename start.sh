#!/usr/bin/env bash
# Install dependencies (into .venv) and start the service on port 8000.
# Usage: ./start.sh        (set PYTHON=/path/to/python3 to choose an interpreter)
set -euo pipefail
cd "$(dirname "$0")"

# True if the command is a Python 3.10+ that actually runs. (On Windows,
# "python3" can be a Microsoft Store placeholder that exists but runs nothing.)
usable() {
  "$@" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1
}

venv_python() {
  if [ -x .venv/bin/python ]; then echo .venv/bin/python
  elif [ -x .venv/Scripts/python.exe ]; then echo .venv/Scripts/python.exe
  fi
}

# RUN is an array so interpreter paths with spaces survive.
RUN=()
existing="$(venv_python)"
if [ -n "$existing" ] && usable "$existing"; then
  RUN=("$existing")
else
  PY=()
  if [ -n "${PYTHON:-}" ]; then
    if usable "$PYTHON"; then PY=("$PYTHON"); fi
  else
    for candidate in python3 python; do
      if usable "$candidate"; then PY=("$candidate"); break; fi
    done
    if [ ${#PY[@]} -eq 0 ] && usable py -3; then PY=(py -3); fi
  fi
  if [ ${#PY[@]} -eq 0 ]; then
    echo "Python 3.10 or newer is required but no working interpreter was found." >&2
    echo "Install Python, or point to one with PYTHON=/path/to/python3 ./start.sh" >&2
    exit 1
  fi

  rm -rf .venv
  if "${PY[@]}" -m venv .venv >/dev/null 2>&1; then
    RUN=("$(venv_python)")
  else
    # Some Linux images ship Python without the venv module; install for the user instead.
    # (Recent Debian/Ubuntu refuse user installs too, so say how to get venv.)
    echo "python -m venv is unavailable (on Debian/Ubuntu: sudo apt install python3-venv);" \
         "trying a user install instead." >&2
    RUN=("${PY[@]}")
    PIP_USER_FLAG="--user"
  fi
fi

# Virtual environments made by tools such as uv have no pip until asked for one.
"${RUN[@]}" -m pip --version >/dev/null 2>&1 || "${RUN[@]}" -m ensurepip --upgrade >/dev/null
"${RUN[@]}" -m pip install --quiet --disable-pip-version-check ${PIP_USER_FLAG:-} -r requirements.txt

echo ""
echo "  Invoice extractor: open http://localhost:8000 in your browser."
echo "  (Uvicorn prints http://0.0.0.0:8000 below: that is the address it listens"
echo "   on, meaning every network interface, not a page you can open.)"
echo ""
# On Windows (Git Bash) open the page automatically once it is ready.
case "${OSTYPE:-}" in
  msys* | cygwin*) "${RUN[@]}" scripts/open_browser.py & ;;
esac

# 0.0.0.0 so the service is also reachable from outside a container or VM.
exec "${RUN[@]}" -m uvicorn app.main:app --host 0.0.0.0 --port 8000