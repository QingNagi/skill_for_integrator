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
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py -and (Test-UsablePython $py.Source @('-3'))) {
        $python = $py.Source
        $pyPrefix = @('-3')
    }
}
if (-not $python) {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd -and (Test-UsablePython $cmd.Source)) { $python = $cmd.Source }
}

if (-not $python) {
    # 没有系统 Python：从 release/ 中的运行时包取出自带的 Python 3.14。
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $roots = @((Join-Path $repo 'release'))
    if ($ReleaseDir) { $roots += $ReleaseDir }
    $kit = $null
    foreach ($root in $roots) {
        if (-not (Test-Path -LiteralPath $root)) { continue }
        $kit = Get-ChildItem -LiteralPath $root -Recurse -File -Filter 'traced-template-fill-runtime-win64.zip' -ErrorAction SilentlyContinue |
            Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if ($kit) { break }
    }
    if (-not $kit) {
        throw "未找到可用的 Python 3.10+，也没有 release/ 下的 Windows 运行时包。请先在有 Python 的电脑上运行一次本安装器以生成 release 产物，或提供已核验的运行时包。"
    }
    $temp = Join-Path ([IO.Path]::GetTempPath()) ('ttf-bootstrap-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $temp | Out-Null
    $payloadPath = Join-Path $temp 'payload.zip'
    $kitZip = [IO.Compression.ZipFile]::OpenRead($kit.FullName)
    try {
        $entry = $kitZip.GetEntry('traced-template-fill/offline-runtime/payload.zip')
        if (-not $entry) { throw "运行时包结构不正确：$($kit.FullName)" }
        [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $payloadPath, $true)
    } finally {
        $kitZip.Dispose()
    }
    $payloadZip = [IO.Compression.ZipFile]::OpenRead($payloadPath)
    try {
        $prefix = 'traced-template-fill/runtime/python/'
        foreach ($entry in $payloadZip.Entries) {
            if (-not $entry.FullName.StartsWith($prefix, [StringComparison]::Ordinal)) { continue }
            $relative = $entry.FullName.Substring($prefix.Length)
            if (-not $relative) { continue }
            $destination = Join-Path $temp ('python\' + $relative.Replace('/', '\'))
            if ($entry.FullName.EndsWith('/')) {
                New-Item -ItemType Directory -Force -Path $destination | Out-Null
            } else {
                New-Item -ItemType Directory -Force -Path (Split-Path -Parent $destination) | Out-Null
                [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $destination, $true)
            }
        }
    } finally {
        $payloadZip.Dispose()
    }
    $python = Join-Path $temp 'python\python.exe'
    if (-not (Test-UsablePython $python)) { throw "运行时包内的 Python 无法启动：$python" }
    $env:DI_INSTALL_BOOTSTRAP = '1'
    Write-Host "使用运行时包自带的 Python：$python"
}

$arguments = @('-B', '-X', 'utf8', $installer)
if ($ProjectRoot) { $arguments += @('--project-root', $ProjectRoot) }
if ($User) { $arguments += '--user' }
if ($SourceOnly) { $arguments += '--source-only' }
if ($RuntimeKit) { $arguments += @('--runtime-kit', $RuntimeKit) }
if ($RuntimeSha256) { $arguments += @('--runtime-sha256', $RuntimeSha256) }
if ($ReusePreviousRuntime) { $arguments += '--reuse-previous-runtime' }
if ($ReleaseDir) { $arguments += @('--release-dir', $ReleaseDir) }
if ($Tag) { $arguments += @('--tag', $Tag) }

try {
    & $python @pyPrefix @arguments
    $code = $LASTEXITCODE
} finally {
    if ($temp -and (Test-Path -LiteralPath $temp)) {
        Remove-Item -LiteralPath $temp -Recurse -Force -ErrorAction SilentlyContinue
    }
}
exit $code
