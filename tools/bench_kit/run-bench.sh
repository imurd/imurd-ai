#!/bin/sh
cd "$(dirname "$0")"
if [ -x ../python/bin/python3 ]; then PY=../python/bin/python3; else PY=python3; fi
exec "$PY" -I -X utf8 run.py
