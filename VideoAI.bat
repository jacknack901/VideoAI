@echo off
title VideoAI
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"
set "PATH=%LOCALAPPDATA%\Microsoft\WinGet\Links;%PATH%"
"venv\Scripts\python.exe" hub.py %*
