@echo off
setlocal
cd /d "%~dp0"

set "PYW="
if exist "venv\Scripts\pythonw.exe" set "PYW=venv\Scripts\pythonw.exe"
if not defined PYW if exist ".venv\Scripts\pythonw.exe" set "PYW=.venv\Scripts\pythonw.exe"
if not defined PYW set "PYW=pythonw"

start "" "%PYW%" "%~dp0phoenix_control.py"
