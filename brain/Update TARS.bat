@echo off
rem Update TARS now. (Start TARS.bat and Start TARS voice.bat already do this by themselves.)
rem His notebook, diary and settings live in %USERPROFILE%\.claude_tars and aren't touched.
cd /d "%~dp0"
title Update TARS
python tars_start.py update
pause
