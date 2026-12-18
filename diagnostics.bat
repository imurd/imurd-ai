@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
if not exist .venv\ready (
 echo Run start.bat first
) else (
 .venv\Scripts\python.exe diagnose.py
)
pause
