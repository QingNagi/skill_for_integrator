#!/bin/sh
# 一键安装 traced-template-fill 到 Claude Code / Codex（GNU/Linux）。
# 默认安装到当前用户目录（该用户所有项目可用）；加 --project-root 只安装到指定项目。
# 需要本机 Python 3.10+；完整离线能力请把官方 Linux 运行时包放入 release/<版本>/。
set -eu
repo=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)
python3 -I -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null || {
    printf '%s\n' "需要 Python 3.10+。可先在有 Python 的电脑生成 release 产物，或安装系统 Python。" >&2
    exit 1
}
exec python3 -I -B -X utf8 "$repo/tools/offline/install_local.py" "$@"
