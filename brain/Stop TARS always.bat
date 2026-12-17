@echo off
rem Stop the background TARS and don't start him with Windows any more.
cd /d "%~dp0"
title Stop TARS always
python tars_start.py remove-always
pause
