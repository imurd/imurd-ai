#!/bin/sh
# imurd AI on Linux. The archive of a release brings its own Python in python/; a copy of the repository creates
# .venv on the first start and reinstalls packages when requirements.txt changes.
# The folder imurd was started in: a project folder opens without asking.
export IMURD_CWD="${IMURD_CWD:-$PWD}"
cd "$(dirname "$0")" || exit 1
export PYTHONUTF8=1
if [ -x python/bin/python3 ]; then
  exec python/bin/python3 manager.py "$@"
fi
if [ ! -x .venv/bin/python ]; then
  PY=$(command -v python3 || command -v python)
  if [ -z "$PY" ]; then
    echo "Python 3.12 or newer is needed / Нужен Python 3.12 или новее: sudo apt install python3 python3-venv"
    exit 1
  fi
  "$PY" -m venv .venv || { echo "Could not create .venv / Не удалось создать .venv: sudo apt install python3-venv"; exit 1; }
fi
if ! cmp -s requirements.txt .venv/requirements.txt; then
  .venv/bin/python -m pip install -r requirements.txt || exit 1
  cp requirements.txt .venv/requirements.txt
fi
exec .venv/bin/python manager.py "$@"
