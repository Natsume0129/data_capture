@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run.ps1" -Lang zh
if errorlevel 1 pause
