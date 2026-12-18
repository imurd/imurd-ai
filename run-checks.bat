@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
if not exist .venv\ready (
 echo Run start.bat first
 exit /b 1
)
set failed=0
for %%f in (check*.py) do (
 if /i not "%%f"=="check_support.py" (
  .venv\Scripts\python.exe %%f >"%TEMP%\localai-%%~nf.log" 2>&1 && (echo PASS %%f) || (echo FAIL %%f - see %TEMP%\localai-%%~nf.log & set failed=1)
 )
)
exit /b %failed%
