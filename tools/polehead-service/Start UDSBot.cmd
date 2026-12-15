@echo off
rem Double-click to start UDSBot: the service, and its own Civil 3D if that is closed.
title UDSBot - keep this window open
cd /d "%~dp0"
python -u service.py start
echo.
echo UDSBot is not running in this window. The reason is above.
pause
