@echo off
rem traced-template-fill installer for cmd.exe and Explorer. It runs install.ps1 from this folder
rem with this process only exempt from the PowerShell script policy; install.ps1 still checks SHA256SUMS.
rem Usage: install.cmd -ProjectRoot D:\project   or   install.cmd -User   (add -SourceOnly if needed)
setlocal
set "PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if not exist "%PS%" set "PS=powershell.exe"
if "%~1"=="" (
  echo Usage: install.cmd -ProjectRoot ^<project folder^>   or   install.cmd -User
  exit /b 2
)
"%PS%" -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
exit /b %ERRORLEVEL%
