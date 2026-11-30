@echo off
setlocal EnableExtensions
rem One-click install of traced-template-fill for Claude Code / Codex.
rem Double-click, or run: install-claude-code.cmd
rem Default: current Windows user (available to all projects of this user).
rem Use -ProjectRoot "D:\project" to install into one project only.
rem Options: -ProjectRoot "D:\project"  -User  -SourceOnly  -RuntimeKit <zip>  -RuntimeSha256 <hex>  -ReusePreviousRuntime
set "PS=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if not exist "%PS%" set "PS=powershell.exe"
"%PS%" -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-claude-code.ps1" %*
set "result=%ERRORLEVEL%"
if "%~1"=="" pause
exit /b %result%
