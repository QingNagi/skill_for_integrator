#requires -version 5.1
<#
一键安装 traced-template-fill 到 Claude Code / Codex。

用法（在仓库根或任意目录）：
  powershell -NoProfile -ExecutionPolicy Bypass -File install-claude-code.ps1
      默认安装到当前 Windows 用户目录（该用户所有项目可用，即“全局”）
  powershell -NoProfile -ExecutionPolicy Bypass -File install-claude-code.ps1 -ProjectRoot "D:\验证项目"
      只安装到指定项目（项目级）
  powershell -NoProfile -ExecutionPolicy Bypass -File install-claude-code.ps1 -User
      显式指定全局（与默认相同）
  powershell -NoProfile -ExecutionPolicy Bypass -File install-claude-code.ps1 -SourceOnly

不需要预先安装 Python：仓库 release/ 中已有 Windows 运行时包时，会自动取出套装自带的 Python。
#>
[CmdletBinding()]
param(
    [string] $ProjectRoot,
    [switch] $User,
    [switch] $SourceOnly,
    [string] $RuntimeKit,
    [string] $RuntimeSha256,
    [switch] $ReusePreviousRuntime,
    [string] $ReleaseDir,
    [string] $Tag
)

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false) } catch { }
$here = $PSScriptRoot
$repo = Split-Path -Parent (Split-Path -Parent $here)   # tools/offline -> repo
$installer = Join-Path $here 'install_local.py'
if (-not (Test-Path -LiteralPath $installer)) { throw "缺少安装程序：$installer" }
. (Join-Path $here 'run.ps1')

# 某些 IDE/Agent 宿主（如 WorkBuddy）通过 PYTHONPATH 注入“安全删除”垫片，
# 会让安装器清理临时目录失败。这里只影响本次安装进程树。
if ($env:PYTHONPATH -or $env:PYTHONSTARTUP) {
    Write-Host "检测到 PYTHONPATH/PYTHONSTARTUP 注入，已为本次安装清除。"
}
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
Remove-Item Env:PYTHONSTARTUP -ErrorAction SilentlyContinue
$env:DI_INSTALL_ENV_CLEAN = '1'
$env:PYTHONUNBUFFERED = '1'

function Test-UsablePython {
    param([string] $Exe, [string[]] $Prefix = @())
    if (-not $Exe) { return $false }
    try {
        & $Exe @Prefix -I -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" 2>$null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    }
}

$python = $null
$pyPrefix = @()
$temp = $null

if ($env:DI_PYTHON -and (Test-UsablePython $env:DI_PYTHON)) {
    $python = $env:DI_PYTHON
}
if (-not $python) {
    # Prefer a real python.exe so a launcher prefix is never passed to an executable
    # that does not understand "-3".
    $cmd = Get-Command python -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($cmd -and $cmd.Source -notmatch '\\Microsoft\\WindowsApps\\python(?:3)?\.exe$' -and
        (Test-UsablePython $cmd.Source)) { $python = $cmd.Source }
}
if (-not $python) {
    $py = Get-Command py -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($py -and $py.Source -notmatch '\\Microsoft\\WindowsApps\\py\.exe$') {
        # Only the Windows launcher understands -3. A command named "py" that resolves to
        # python.exe must be called without it.
        $prefix = if ((Split-Path -Leaf $py.Source) -match '^py(\.exe)?$') { @('-3') } else { @() }
        if (Test-UsablePython $py.Source $prefix) {
            $python = $py.Source
            $pyPrefix = $prefix
        }
    }
}

function Get-BootstrapRuntime {
    if ($SourceOnly) { throw '源码模式需要系统 Python 3.10+。' }
    if ($RuntimeSha256 -and -not $RuntimeKit) { throw '-RuntimeSha256 需要与 -RuntimeKit 一起使用。' }
    if ($RuntimeKit) {
        Get-Item -LiteralPath $RuntimeKit -ErrorAction Stop
        return
    }
    $version = $Tag
    if (-not $version) {
        $skillFile = Join-Path $repo 'traced-template-fill\SKILL.md'
        $value = Select-String -LiteralPath $skillFile -Pattern '^\s+version:\s*["'']?([A-Za-z0-9_.-]+)' |
            Select-Object -First 1
        if ($value) { $version = $value.Matches[0].Groups[1].Value }
    }
    if (!$version -or $version -notmatch '^[A-Za-z0-9_.-]+$' -or $version -in '.', '..') {
        throw '无法读取有效的技能版本。'
    }
    $release = if ($ReleaseDir) { $ReleaseDir } else { Join-Path $repo ('release\' + $version) }
    $name = 'traced-template-fill-runtime-win64.zip'
    $current = Join-Path $release $name
    if (Test-Path -LiteralPath $current -PathType Leaf) {
        Get-Item -LiteralPath $current
        return
    }
    if ($ReusePreviousRuntime) {
        $parent = Split-Path -Parent ([IO.Path]::GetFullPath($release))
        Get-ChildItem -LiteralPath $parent -Directory -ErrorAction SilentlyContinue |
            ForEach-Object { Get-Item -LiteralPath (Join-Path $_.FullName $name) -ErrorAction SilentlyContinue } |
            Sort-Object LastWriteTime -Descending
    }
}

function Confirm-BootstrapArchive([IO.FileInfo] $Kit, [string] $Copy) {
    $sidecar = $Kit.FullName + '.sha256'
    $expected = @()
    if (Test-Path -LiteralPath $sidecar -PathType Leaf) {
        $digest = (Get-Content -LiteralPath $sidecar -Raw).Trim() -split '\s+', 2
        $expected += $digest[0]
    }
    if ($RuntimeSha256) { $expected += $RuntimeSha256 }
    if (!$expected.Count -or @($expected | Where-Object { $_ -notmatch '^[A-Fa-f0-9]{64}$' }).Count) {
        throw "缺少有效的运行时包 SHA-256：$($Kit.FullName)"
    }
    Copy-Item -LiteralPath $Kit.FullName -Destination $Copy -Force
    $actual = (Get-FileHash -LiteralPath $Copy -Algorithm SHA256).Hash
    foreach ($digest in $expected) {
        if ($actual -ne $digest) { throw "运行时包 SHA-256 校验失败：$($Kit.FullName)" }
    }
}

function Expand-BootstrapPython([string] $ArchivePath, [string] $Stage) {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $payloadPath = Join-Path $Stage 'payload.zip'
    $kitZip = [IO.Compression.ZipFile]::OpenRead($ArchivePath)
    try {
        $entry = $kitZip.GetEntry('traced-template-fill/offline-runtime/payload.zip')
        if (-not $entry) { throw '运行时包缺少 payload.zip。' }
        [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $payloadPath)
    } finally {
        $kitZip.Dispose()
    }
    $pythonDir = [IO.Directory]::CreateDirectory((Join-Path $Stage 'python')).FullName
    $payloadZip = [IO.Compression.ZipFile]::OpenRead($payloadPath)
    try {
        $prefix = 'traced-template-fill/runtime/python/'
        foreach ($entry in $payloadZip.Entries) {
            if (-not $entry.FullName.StartsWith($prefix, [StringComparison]::Ordinal)) { continue }
            $name = $entry.FullName.Substring($prefix.Length)
            if ($name -notmatch '^[A-Za-z0-9_][A-Za-z0-9_.-]*$' -or $name.EndsWith('.') -or
                $name -match '^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\.|$)') {
                throw '运行时包中的 Windows Python 文件名无效。'
            }
            [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, (Join-Path $pythonDir $name))
        }
    } finally {
        $payloadZip.Dispose()
    }
    Join-Path $pythonDir 'python.exe'
}

$arguments = @('-I', '-B', '-X', 'utf8', $installer)
if ($ProjectRoot) { $arguments += @('--project-root', $ProjectRoot) }
if ($User) { $arguments += '--user' }
if ($SourceOnly) { $arguments += '--source-only' }
if ($RuntimeKit) { $arguments += @('--runtime-kit', $RuntimeKit) }
if ($RuntimeSha256) { $arguments += @('--runtime-sha256', $RuntimeSha256) }
if ($ReusePreviousRuntime) { $arguments += '--reuse-previous-runtime' }
if ($ReleaseDir) { $arguments += @('--release-dir', $ReleaseDir) }
if ($Tag) { $arguments += @('--tag', $Tag) }

try {
    if (-not $python) {
        $candidates = @(Get-BootstrapRuntime)
        if (!$candidates.Count) {
            throw '未找到系统 Python 3.10+ 或当前版本的运行时包。请提供已核验的 -RuntimeKit，或使用平台完整包。'
        }
        $tempBase = if ($env:DI_RUNTIME_DIR) {
            $env:DI_RUNTIME_DIR
        } elseif ($env:DI_CACHE_DIR) {
            Join-Path $env:DI_CACHE_DIR 'offline'
        } else {
            [IO.Path]::GetTempPath()
        }
        $temp = [IO.Directory]::CreateDirectory((Join-Path $tempBase ('ttf-bootstrap-' + [guid]::NewGuid().ToString('N')))).FullName
        $archiveCopy = Join-Path $temp 'runtime.zip'
        $verified = $false
        foreach ($kit in $candidates) {
            try {
                Confirm-BootstrapArchive $kit $archiveCopy
                $verified = $true
                break
            } catch {
                if ($candidates.Count -eq 1) { throw }
                Write-Warning $_.Exception.Message
            }
        }
        if (!$verified) { throw '没有通过 SHA-256 校验的 Windows 运行时包。' }
        $python = Expand-BootstrapPython $archiveCopy $temp
        if (-not [IO.File]::Exists($python)) { throw '运行时包缺少 Python 解释器。' }
        $env:DI_INSTALL_BOOTSTRAP = '1'
        Write-Host "使用运行时包自带的 Python：$python"
    }
    $code = 0
    Invoke-OfflinePython $python ($pyPrefix + $arguments) ([ref]$code) -WorkingDirectory ([Environment]::CurrentDirectory)
} finally {
    if ($temp -and (Test-Path -LiteralPath $temp)) {
        Remove-Item -LiteralPath $temp -Recurse -Force -ErrorAction SilentlyContinue
    }
}
exit $code
