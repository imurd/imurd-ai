@echo off
cd /d "%~dp0"
rem Portable build: embedded Python next to the app, nothing to install.
if exist python\python.exe (
 python\python.exe manager.py || goto fail
 exit /b 0
)
if not exist .venv\Scripts\python.exe (
 python -m venv .venv || goto fail
)
if not exist .venv\ready (
 .venv\Scripts\python.exe -m pip install -r requirements.txt || goto fail
 echo ok>.venv\ready
)
.venv\Scripts\python.exe manager.py || goto fail
exit /b 0
:fail
pause
exit /b 1
