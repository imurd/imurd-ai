@echo off
setlocal
rem The folder imurd was started in: a project folder opens without asking.
if not defined IMURD_CWD set "IMURD_CWD=%CD%"
cd /d "%~dp0"
rem Portable build: embedded Python next to the app, nothing to install.
if exist python\python.exe (
 python\python.exe manager.py %* || goto fail
 exit /b 0
)
if not exist .venv\Scripts\python.exe (
 python -m venv .venv || goto fail
)
rem Dependencies are installed again when requirements.txt differs from the copy saved after the last install.
fc /b requirements.txt .venv\requirements.txt >nul 2>&1 || (
 .venv\Scripts\python.exe -m pip install -r requirements.txt || goto fail
 copy /y requirements.txt .venv\requirements.txt >nul
)
.venv\Scripts\python.exe manager.py %* || goto fail
exit /b 0
:fail
pause
exit /b 1
