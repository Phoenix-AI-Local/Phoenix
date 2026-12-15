@echo off
setlocal
cd /d "%~dp0"

title Phoenix Server Starter

set "PY="
if exist "venv\Scripts\python.exe" set "PY=venv\Scripts\python.exe"
if not defined PY if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if not defined PY set "PY=python"

echo [Phoenix] Starte Server mit: %PY%
echo [Phoenix] Projektpfad: %CD%
echo.

"%PY%" app.py
set "EXITCODE=%ERRORLEVEL%"

echo.
if not "%EXITCODE%"=="0" (
  echo [Phoenix] Server wurde mit Fehler beendet. ExitCode=%EXITCODE%
) else (
  echo [Phoenix] Server wurde beendet.
)

echo.
pause
