@echo off
rem Run TARS in the background whenever this PC is on: he says hello when you switch his
rem power on, listens for "Hey TARS" and has his idle moments, and waits when he's off.
cd /d "%~dp0"
title Run TARS always
python tars_start.py install-always
pause
