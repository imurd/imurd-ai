@echo off
setlocal
rem The command imurd in any folder (the program folder is added to PATH on request).
set "IMURD_CWD=%CD%"
call "%~dp0start.bat" %*
