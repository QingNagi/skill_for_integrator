@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "kit=%~dp0"
set "digest=@PAYLOAD_SHA256@"
if not defined LOCALAPPDATA if not defined DI_CACHE_DIR if not defined DI_RUNTIME_DIR goto known_folder
set "cache=%LOCALAPPDATA%\traced-template-fill\offline"
if defined DI_CACHE_DIR set "cache=%DI_CACHE_DIR%\offline"
if defined DI_RUNTIME_DIR set "cache=%DI_RUNTIME_DIR%"
for %%F in ("%cache%") do set "cache=%%~fF"
rem Keep native execution paths ordinary, and use extended paths for filesystem checks and cleanup.
set "ioCache=\\?\%cache%"
if "%cache:~0,2%"=="\\" set "ioCache=\\?\UNC\%cache:~2%"
if "%cache:~0,4%"=="\\?\" set "ioCache=%cache%"
set "installed=%cache%\%digest:~0,24%"
set "ioInstalled=%ioCache%\%digest:~0,24%"
set "marker=.offline-payload.sha256"
set "system=%SystemRoot%\System32"
rem System32 is redirected in a 32-bit host; Sysnative reaches the real one there.
set "tar=%system%\tar.exe"
if not exist "%tar%" if exist "%SystemRoot%\Sysnative\tar.exe" set "tar=%SystemRoot%\Sysnative\tar.exe"
rem Let cmd open Unicode paths. FINDSTR filename arguments use the system ANSI code page.
"%system%\findstr.exe" /l /x /c:"%digest%" < "%kit%payload.sha256" >nul || goto damaged

if not exist "%ioInstalled%\%marker%" goto prepare
"%system%\findstr.exe" /l /x /c:"%digest%" < "%ioInstalled%\%marker%" >nul || goto prepare
if not exist "%kit%runtime-files.txt" goto damaged
for /f "usebackq delims=" %%F in ("%kit%runtime-files.txt") do (
    rem FOR treats the question mark in an extended path as a wildcard and skips missing files.
    if not exist "%ioInstalled%\%%F" goto prepare
    for %%P in ("%ioInstalled%\%%F") do (
        if "%%~zP"=="" goto prepare
        if "%%~zP"=="0" goto prepare
    )
)
:launch
"%installed%\runtime\python\python.exe" -B -X utf8 "%installed%\scripts\di.py" %*
exit /b %errorlevel%

:prepare
if not exist "%kit%payload.zip" goto damaged
rem The built-in bsdtar ships with Windows 10 1803 and Server 2019 or later.
if not exist "%tar%" goto no_tar
if not exist "%cache%\." mkdir "%cache%" 2>nul
if not exist "%cache%\." goto no_cache
set "RANDOM="
set /a attempts=0
:temporary
set /a attempts+=1
set "stageName=.cmd-%RANDOM%-%RANDOM%-%RANDOM%"
set "stage=%cache%\%stageName%"
mkdir "%stage%" 2>nul && goto staged
if exist "%stage%\." if %attempts% LSS 32 goto temporary
echo Cannot create an installation staging directory in the cache. 1>&2
exit /b 1
:staged
set "rc=1"
set "step=copy"
copy /b /y "%kit%payload.zip" "%stage%\payload.zip" >nul || goto cleanup
set "step=hash"
"%system%\certutil.exe" -hashfile "%stage%\payload.zip" SHA256 > "%stage%\computed.sha256" || goto cleanup
set "step=checksum"
"%system%\findstr.exe" /i /l /x /c:"%digest%" < "%stage%\computed.sha256" >nul || goto cleanup
set "step=extract"
rem START gives tar a Unicode working directory without changing the caller's directory.
rem Keep tar arguments ASCII for versions that use the Windows ANSI code page.
start "" /b /wait /d "%stage%" "%tar%" -xf payload.zip "traced-template-fill/runtime/python" || goto cleanup
set "step=install"
"%stage%\traced-template-fill\runtime\python\python.exe" -B -X utf8 "%kit%cmd_install.py" "%stage%\payload.zip" "%installed%" "%digest%" "%kit%runtime-files.txt"
set "rc=%errorlevel%"
:cleanup
rem stage is a fresh direct child of the absolute cache path.
for %%P in ("%stage%\..") do if /i "%%~fP"=="%cache%" rd /s /q "%ioCache%\%stageName%"
if "%rc%"=="0" goto launch
if "%step%"=="copy" echo Offline installation failed: cannot copy payload.zip into the cache. Check free space and write access to "%cache%". 1>&2
if "%step%"=="hash" echo Offline installation failed: certutil could not compute the payload checksum. 1>&2
if "%step%"=="checksum" echo Offline installation failed: the copied payload.zip does not match payload.sha256. Restore this version of the offline kit. 1>&2
if "%step%"=="extract" echo Offline installation failed: tar.exe could not extract the Python runtime. Check free space and the cache path "%cache%". 1>&2
if "%step%"=="install" echo Offline installation failed while installing the verified runtime; see the messages above. 1>&2
exit /b %rc%

:no_tar
echo This Windows has no built-in tar.exe (Windows 10 1803 / Server 2019 or later include it). 1>&2
echo Run install.cmd or install.ps1 from the offline kit instead; they do not need tar.exe. 1>&2
exit /b 1

:no_cache
echo Cannot create the runtime cache directory "%cache%". Set DI_CACHE_DIR to a writable local folder. 1>&2
exit /b 1

:known_folder
rem The full kit's PowerShell launcher can ask Windows for a redirected user data directory.
set "ps=%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
if not exist "%ps%" goto missing_cache
if not exist "%kit%run.ps1" goto missing_cache
"%ps%" -NoProfile -NonInteractive -File "%kit%run.ps1" %*
exit /b %errorlevel%

:missing_cache
echo Local application data is unavailable. Set DI_CACHE_DIR or DI_RUNTIME_DIR to a writable local folder. 1>&2
exit /b 1

:damaged
echo Missing or mismatched payload. Restore this version of the offline kit. 1>&2
exit /b 1
