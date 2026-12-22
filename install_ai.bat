@echo off
title VideoAI
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"
"venv\Scripts\python.exe" install_ai.py
pause
