@echo off
title LOC Power Search
cd /d "%~dp0"
echo.
echo   LOC // POWER SEARCH
echo   Development run from source: the same window as the EXE, no port.
echo   The owner opens the EXE from Desktop\TOOL BOX.
echo.
if exist ".venv\Scripts\pythonw.exe" (
  start "" ".venv\Scripts\pythonw.exe" "%CD%\run.py"
  goto :eof
)
py -3.11 "%CD%\run.py"
if errorlevel 1 pause
