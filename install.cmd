@echo off
setlocal DisableDelayedExpansion
rem Double-click this file. -ExecutionPolicy Bypass applies to this process only;
rem it does not change the machine's policy.
set "VANTA_INSTALLER=%~dp0install.ps1"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%VANTA_INSTALLER%" %*
set "VANTA_EXIT=%ERRORLEVEL%"
if "%~1"=="" pause
exit /b %VANTA_EXIT%
