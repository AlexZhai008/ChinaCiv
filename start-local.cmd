@echo off
cd /d "%~dp0"
python -m scripts.serve_local
if errorlevel 1 pause
