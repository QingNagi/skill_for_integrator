@echo off
setlocal EnableExtensions DisableDelayedExpansion
if exist "%~dp0offline-runtime\" goto paired
for %%D in ("%~dp0..") do if /i "%%~nxD"=="skills" (
    for %%H in ("%~dp0..\..") do (
        if /i "%%~nxH"==".agents" goto registered
        if /i "%%~nxH"==".claude" goto registered
    )
)
:standalone
set "runner=%~dp0runtime\python\python.exe"
set "runner_args="
if exist "%runner%" goto launch
rem Source mode. Each candidate must start and report Python 3.10 or newer:
rem DI_PYTHON, then python.exe on PATH outside WindowsApps, then the py launcher
rem (python.org installers do not change PATH by default), then the WindowsApps
rem alias. The Store installer stub exits with an error and is skipped.
set "runner="
set "here=%CD%"
if not "%here:~-1%"=="\" set "here=%here%\"
set "where=%SystemRoot%\System32\where.exe"
if defined DI_PYTHON goto explicit
if not exist "%where%" goto missing
rem $PATH: searches only the PATH entries, never the current directory first.
for /f "delims=" %%P in ('"%where%" $PATH:python.exe 2^>nul') do call :candidate "%%~fP" path
if defined runner goto launch
for /f "delims=" %%P in ('"%where%" $PATH:py.exe 2^>nul') do call :candidate "%%~fP" py
if defined runner goto launch
for /f "delims=" %%P in ('"%where%" $PATH:python.exe 2^>nul') do call :candidate "%%~fP" apps
if defined runner goto launch
:missing
echo traced-template-fill needs Python 3.10 or newer, and none was found. 1>&2
echo   1. Install Python 3.10+ from python.org; the "py" launcher it installs is enough. 1>&2
echo   2. Or set DI_PYTHON to the full path of a python.exe. 1>&2
echo   3. Or use the Windows x64 offline kit, which includes its own Python. 1>&2
exit /b 1

:explicit
set "DI_PYTHON=%DI_PYTHON:"=%"
call :usable "%DI_PYTHON%"
if errorlevel 1 goto unusable
set "runner=%DI_PYTHON%"
goto launch
:unusable
echo DI_PYTHON does not start a Python 3.10 or newer: "%DI_PYTHON%" 1>&2
exit /b 1

:launch
"%runner%" %runner_args% -B -X utf8 "%~dp0scripts\di.py" %*
exit /b %errorlevel%

:candidate
if defined runner exit /b 0
set "cand=%~1"
set "cand_dir=%~dp1"
if /i "%cand_dir%"=="%here%" exit /b 0
set "cand_args="
if "%~2"=="py" set "cand_args=-3"
if "%~2"=="py" goto candidate_check
set "in_apps=0"
if /i not "%cand_dir:\WindowsApps\=%"=="%cand_dir%" set "in_apps=1"
if "%~2"=="path" if "%in_apps%"=="1" exit /b 0
if "%~2"=="apps" if "%in_apps%"=="0" exit /b 0
:candidate_check
call :usable "%cand%" %cand_args%
if not errorlevel 1 goto candidate_ready
if not "%~2"=="py" exit /b 0
rem A Python interpreter itself can also be named py.exe.
set "cand_args="
call :usable "%cand%"
if errorlevel 1 exit /b 0
:candidate_ready
set "runner=%cand%"
set "runner_args=%cand_args%"
exit /b 0

:usable
"%~1" %2 -I -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
exit /b %errorlevel%

:registered
set "binding=%~dp0..\..\..\.traced-template-fill\win64"
if not exist "%binding%\." goto standalone
"%binding%\runtime\python\python.exe" -B -X utf8 "%binding%\scripts\di.py" %*
exit /b %errorlevel%

:paired
"%~dp0offline-runtime\run.cmd" %*
