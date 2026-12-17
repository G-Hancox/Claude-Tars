@echo off
rem Double-click to talk to TARS through Claude Code.
cd /d "%~dp0"
title Claude TARS
python tars_mcp.py --check
if errorlevel 1 (
  echo.
  echo Can't reach TARS. Is it switched on and on the same Wi-Fi?
  pause
  exit /b 1
)
echo.
rem He opens the conversation himself instead of waiting to be spoken to.
set "HELLO=You have just been switched on. Open the conversation yourself: call recall() and personality(), take one look() around, then greet G with something of your own, short, out loud with say() and in the chat. Mention anything from your notes or diary worth picking up, if there is something."
where claude >nul 2>nul
if errorlevel 1 (
  "%USERPROFILE%\.local\bin\claude.exe" "%HELLO%"
) else (
  claude "%HELLO%"
)
