#!/bin/sh
cd "$(dirname "$0")" || exit 1
export PYTHONUTF8=1
if [ -x python/bin/python3 ]; then
  exec python/bin/python3 diagnose.py "$@"
fi
if [ ! -x .venv/bin/python ]; then
  echo "Run ./start.sh first / Сначала запустите ./start.sh"
  exit 1
fi
exec .venv/bin/python diagnose.py "$@"
