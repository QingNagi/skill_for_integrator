#requires -version 5.1
<#
一键安装 traced-template-fill 到 Claude Code（同时保留 Codex 可用入口）。

双击或运行：
  powershell -NoProfile -ExecutionPolicy Bypass -File install-claude-code.ps1
  powershell -NoProfile -ExecutionPolicy Bypass -File install-claude-code.ps1 -ProjectRoot "D:\验证项目"

默认安装到当前 Windows 用户目录（该用户所有项目可用，即“全局”）；
加 -ProjectRoot 只安装到指定项目（项目级）。版本号自动读取 SKILL.md。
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

$oneclick = Join-Path (Split-Path -Parent $PSScriptRoot) 'tools\offline\oneclick.ps1'
if (-not (Test-Path -LiteralPath $oneclick)) {
    throw "缺少安装脚本：$oneclick"
}

& $oneclick @PSBoundParameters
exit $LASTEXITCODE
