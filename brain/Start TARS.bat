@echo off
rem Double-click to talk to TARS through Claude Code. He updates himself first if there's
rem anything new, then says hello. Keep this file as it is: the updater relies on it.
cd /d "%~dp0"
title Claude TARS
python tars_start.py chat
if errorlevel 1 pause
