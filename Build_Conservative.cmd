@echo off
setlocal
cd /d "%~dp0"
if "%~1"=="" (
    powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\windows.ps1" -Mode conservative
) else (
    powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\windows.ps1" -Mode conservative -Iso "%~1"
)
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" echo Failed with exit code %RC%. See console and logs folder.
pause
exit /b %RC%
