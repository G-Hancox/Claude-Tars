@echo off
rem Double-click for hands-free TARS: say "Hey TARS", then talk. Leave this window open.
rem He updates himself first if there's anything new.
cd /d "%~dp0"
title Claude TARS - voice
python tars_start.py voice
pause
