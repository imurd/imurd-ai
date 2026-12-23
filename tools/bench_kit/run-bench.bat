@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist "..\python\python.exe" (set PY=..\python\python.exe) else (set PY=python)
set PYTHONUTF8=1
"%PY%" -I -X utf8 run.py
pause
