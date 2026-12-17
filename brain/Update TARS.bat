@echo off
rem Update TARS: downloads the latest code from GitHub and copies it over this folder.
rem His notebook, diary and idle-moment settings live in your user folder
rem (%USERPROFILE%\.claude_tars), so updating never touches them.
rem Close the TARS windows first.
setlocal
set "ZIP=%TEMP%\claude-tars.zip"
set "TMP_DIR=%TEMP%\claude-tars-update"
set "DEST=%~dp0.."

echo Downloading the latest TARS code...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; Invoke-WebRequest 'https://github.com/G-Hancox/Claude-Tars/archive/refs/heads/main.zip' -OutFile '%ZIP%'; if (Test-Path '%TMP_DIR%') { Remove-Item '%TMP_DIR%' -Recurse -Force }; Expand-Archive '%ZIP%' '%TMP_DIR%'"
if errorlevel 1 (
  echo.
  echo Couldn't download the update. Check the internet connection and try again.
  pause
  exit /b 1
)

rem Copy the new files over this folder. Files of yours that aren't in the download stay put.
robocopy "%TMP_DIR%\Claude-Tars-main" "%DEST%" /E /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 (
  echo.
  echo Couldn't copy the update in. Close any TARS windows and try again.
  pause
  exit /b 1
)

rmdir /s /q "%TMP_DIR%" 2>nul
del "%ZIP%" 2>nul
echo.
echo TARS is up to date. Start him again with Start TARS.bat or Start TARS voice.bat.
pause
