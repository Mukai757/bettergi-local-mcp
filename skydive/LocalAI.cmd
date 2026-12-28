@echo off
cd /d "%~dp0"
pyw -3.12 -B GuardPanel.pyw --local
if errorlevel 1 pause
