@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
set PY=.venv\Scripts\python.exe
if exist python\python.exe set PY=python\python.exe
if not exist "%PY%" (
 echo Run start.bat first
 pause
 exit /b 1
)
"%PY%" chat.py
if errorlevel 1 pause
