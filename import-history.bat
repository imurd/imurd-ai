@echo off
cd /d "%~dp0"
set PY=.venv\Scripts\python.exe
if exist python\python.exe set PY=python\python.exe
if exist "%PY%" (
 "%PY%" migrate.py
) else (
 echo Run start.bat first
)
pause
