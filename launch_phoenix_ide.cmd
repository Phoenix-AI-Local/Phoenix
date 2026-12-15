@echo off
title Phoenix AI Desktop IDE Launcher
echo ===================================================
echo Starte Phoenix AI Native Windows 11 Desktop App...
echo ===================================================
powershell -Command "Start-Process 'msedge.exe' -ArgumentList '--app=http://127.0.0.1:5000/ide --window-size=1600,1000'"
