@echo off
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\run_full_system.ps1"
set EXITCODE=%ERRORLEVEL%
if not %EXITCODE%==0 (
  echo.
  echo Startup failed with exit code %EXITCODE%.
  pause
  exit /b %EXITCODE%
)
echo.
pause
endlocal
