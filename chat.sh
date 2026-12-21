#!/bin/sh
# Browser chat without the terminal interface. Closing this window stops the model.
cd "$(dirname "$0")" || exit 1
export PYTHONUTF8=1
if [ ! -x .venv/bin/python ]; then
  echo "Run ./start.sh first / Сначала запустите ./start.sh"
  exit 1
fi
exec .venv/bin/python chat.py "$@"
