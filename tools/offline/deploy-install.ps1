[CmdletBinding(DefaultParameterSetName='Project')]
param(
    [Parameter(Mandatory, ParameterSetName='Project')][string] $ProjectRoot,
    [Parameter(Mandatory, ParameterSetName='User')][switch] $User,
    [switch] $SourceOnly
)
$ErrorActionPreference = 'Stop'
$manifest = Join-Path $PSScriptRoot 'SHA256SUMS-@TAG@.txt'
function Confirm-ReleaseFile([string] $Name, [string] $Path) {
    $line = @(Get-Content -LiteralPath $manifest | Where-Object {
        $_ -cmatch ('^[0-9a-f]{64}  ' + [regex]::Escape($Name) + '$')
    })
    $hasher = [Security.Cryptography.SHA256]::Create()
    $stream = [IO.File]::OpenRead($Path)
    try {
        $actual = [BitConverter]::ToString($hasher.ComputeHash($stream)).Replace('-', '')
    } finally {
        $stream.Dispose()
        $hasher.Dispose()
    }
    if ($line.Count -ne 1 -or $actual -ne $line[0].Substring(0,64)) {
        throw "SHA-256 mismatch: $Name"
    }
}
function Invoke-InstallerPython([string] $Executable, [string[]] $Arguments) {
    $native = [Diagnostics.ProcessStartInfo]::new()
    $native.FileName = $Executable
    $native.WorkingDirectory = [Environment]::CurrentDirectory
    $native.UseShellExecute = $false
    $native.Arguments = (@($Arguments | ForEach-Object {
        $value = [string] $_
        if ($value -eq '') { '""'; return }
        # The legacy py launcher requires an unquoted version selector such as -3.
        if ($value -notmatch '[\s"]') { $value; return }
        $quoted = [regex]::Replace($value, '(\\*)"', '$1$1\"')
        '"' + [regex]::Replace($quoted, '(\\+)$', '$1$1') + '"'
    }) -join ' ')
    $process = [Diagnostics.Process]::Start($native)
    try {
        $process.WaitForExit()
        return $process.ExitCode
    } finally {
        $process.Dispose()
    }
}
function Test-InstallerPython([string] $Executable, [string[]] $Prefix = @()) {
    try {
        & $Executable @Prefix -I -c 'import sys; sys.exit(sys.version_info < (3,10))' 2>$null | Out-Null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    }
}
$helper = Join-Path $PSScriptRoot 'deploy.py'
Confirm-ReleaseFile 'deploy.py' $helper
$arguments = @('-I', '-B', '-X', 'utf8', $helper, '--manifest', $manifest)
if ($User) { $arguments += '--user' } else { $arguments += @('--project-root', $ProjectRoot) }
if ($SourceOnly) { $arguments += '--source-only' }
else {
    $cache = if ($env:DI_RUNTIME_DIR) {
        $env:DI_RUNTIME_DIR
    } elseif ($env:DI_CACHE_DIR) {
        Join-Path $env:DI_CACHE_DIR 'offline'
    } else {
        $local = if ($env:LOCALAPPDATA) { $env:LOCALAPPDATA } else { [Environment]::GetFolderPath('LocalApplicationData') }
        if (!$local) { throw 'Set DI_RUNTIME_DIR or DI_CACHE_DIR to a writable directory when local application data is unavailable.' }
        Join-Path $local 'traced-template-fill\offline'
    }
    $cache = [IO.Path]::GetFullPath($cache)
    $arguments += @('--runtime-dir', $cache)
}
foreach ($python in (Get-Command python.exe -All -CommandType Application -ErrorAction SilentlyContinue)) {
    if ($python.Source -notmatch '\\Microsoft\\WindowsApps\\python\.exe$' -and (Test-InstallerPython $python.Source)) {
        exit (Invoke-InstallerPython $python.Source $arguments)
    }
}
foreach ($py in (Get-Command py.exe -All -CommandType Application -ErrorAction SilentlyContinue)) {
    if ($py.Source -match '\\Microsoft\\WindowsApps\\py\.exe$') { continue }
    if (Test-InstallerPython $py.Source @('-3')) {
        exit (Invoke-InstallerPython $py.Source (@('-3') + $arguments))
    }
    if (Test-InstallerPython $py.Source) {
        exit (Invoke-InstallerPython $py.Source $arguments)
    }
}
if ($SourceOnly) { throw 'Source-only installation requires Python 3.10+' }
Add-Type -AssemblyName System.IO.Compression.FileSystem
$tempBase = [IO.Directory]::CreateDirectory($cache).FullName
$work = [IO.Directory]::CreateDirectory((Join-Path $tempBase ('ttf-' + [guid]::NewGuid().ToString('N'))))
try {
    $archive = 'traced-template-fill-runtime-win64.zip'
    $copy = Join-Path $work.FullName $archive
    [IO.File]::Copy((Join-Path $PSScriptRoot $archive), $copy)
    Confirm-ReleaseFile $archive $copy
    $payloadPath = Join-Path $work.FullName 'payload.zip'
    $outer = [IO.Compression.ZipFile]::OpenRead($copy)
    try {
        $member = $outer.GetEntry('traced-template-fill/offline-runtime/payload.zip')
        if (!$member) { throw 'Cannot find the offline runtime payload' }
        [IO.Compression.ZipFileExtensions]::ExtractToFile($member, $payloadPath)
    } finally {
        $outer.Dispose()
    }

    $pythonDir = [IO.Directory]::CreateDirectory((Join-Path $work.FullName 'python')).FullName
    $payload = [IO.Compression.ZipFile]::OpenRead($payloadPath)
    try {
        $prefix = 'traced-template-fill/runtime/python/'
        foreach ($entry in $payload.Entries) {
            if (!$entry.FullName.StartsWith($prefix, [StringComparison]::Ordinal)) { continue }
            $name = $entry.FullName.Substring($prefix.Length)
            if ($name -cmatch '^[A-Za-z0-9_][A-Za-z0-9_.-]*$') {
                [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, (Join-Path $pythonDir $name))
            }
        }
    } finally {
        $payload.Dispose()
    }
    $launcher = Join-Path $pythonDir 'python.exe'
    if (![IO.File]::Exists($launcher)) { throw 'Cannot find the offline interpreter' }
    $result = Invoke-InstallerPython $launcher $arguments
} finally {
    if ($work.Parent.FullName -eq $tempBase -and !($work.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        try { [IO.Directory]::Delete($work.FullName, $true) }
        catch { Write-Warning "The installation staging directory could not be removed: $($work.FullName)" }
    }
}
exit $result
