@echo off
cd /d "%~dp0"
if exist .venv\Scripts\python.exe (
 .venv\Scripts\python.exe migrate.py
) else (
 echo Run start.bat first
)
pause
