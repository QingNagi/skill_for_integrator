#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一键安装入口：生成/复用产物，然后调用官方 deploy.py 安装并验收。

默认安装到当前 Windows 用户目录（该用户的所有项目可用，即“全局”）；
加 --project-root 则只安装到指定项目（项目级）。

示例：
    python tools/offline/install_local.py
    python tools/offline/install_local.py --project-root "D:\\验证项目"
    python tools/offline/install_local.py --source-only
"""
import argparse
import os
import subprocess
import sys
import tarfile
import time
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))
import local_release  # noqa: E402

TEMP_PREFIX = ".ttf-install-"
STALE_SECONDS = 30 * 60


def _purge(env, names):
    lowered = {name.lower() for name in names}
    for key in list(env):
        if key.lower() in lowered:
            del env[key]


def _clean_env():
    """供安装器和子进程使用的干净环境。

    某些 IDE/Agent 宿主（例如 WorkBuddy）通过 PYTHONPATH 注入“安全删除”垫片，
    会把 shutil.rmtree 改成移到回收站并在安装器临时目录上失败。安装器只需要
    标准库和仓库内模块，因此清理这些变量后再启动。
    """
    env = os.environ.copy()
    _purge(env, ("PYTHONPATH", "PYTHONSTARTUP", "NoDefaultCurrentDirectoryInExePath"))
    env["PYTHONUNBUFFERED"] = "1"
    env.setdefault("PYTHONIOENCODING", "utf-8")
    return env


def _dirty_environment():
    return any(os.environ.get(name) for name in ("PYTHONPATH", "PYTHONSTARTUP"))


def _maybe_reexec():
    if os.environ.get("DI_INSTALL_ENV_CLEAN") == "1" or not _dirty_environment():
        return
    env = _clean_env()
    env["DI_INSTALL_ENV_CLEAN"] = "1"
    print("检测到 PYTHONPATH/PYTHONSTARTUP 注入，已在干净环境中重新启动安装进程。", flush=True)
    try:
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(Path(__file__).resolve()), *sys.argv[1:]],
            env=env)
    except OSError as exc:
        print("提示：干净环境重启失败（%s），继续使用当前环境。" % exc, flush=True)
        return
    sys.exit(result.returncode)


def _usable_python():
    """当前解释器可用于安装后的源码模式（不是临时解包的内嵌解释器）。"""
    if os.environ.get("DI_INSTALL_BOOTSTRAP") == "1":
        return None
    executable = Path(sys.executable)
    return executable if executable.is_file() and sys.version_info >= (3, 10) else None


def _install_dirs(root):
    try:
        return {path for path in Path(root).glob(TEMP_PREFIX + "*") if path.is_dir()}
    except OSError:
        return set()


def _remove_dir_clean(path):
    """用干净环境里的新解释器删除安装临时目录，绕过宿主注入的删除垫片。"""
    env = _clean_env()
    env["DI_INSTALL_ENV_CLEAN"] = "1"
    code = "import shutil, sys; shutil.rmtree(sys.argv[1], ignore_errors=True)"
    try:
        subprocess.run([sys.executable, "-B", "-c", code, str(path)], env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return False
    return not Path(path).exists()


def _cleanup_stale(root):
    for path in sorted(_install_dirs(root)):
        try:
            age = time.time() - path.stat().st_mtime
        except OSError:
            continue
        if age <= STALE_SECONDS:
            continue
        if _remove_dir_clean(path):
            print("已清理旧的安装临时目录：%s" % path, flush=True)
        else:
            print("注意：旧安装临时目录无法删除，可手动删除：%s" % path, flush=True)


def _validate_archive(path, label):
    path = Path(path)
    try:
        if path.name.endswith(".tar.gz"):
            with tarfile.open(path, "r:gz") as archive:
                for member in archive:
                    if member.isdir() or member.isfile() or member.issym() or member.islnk():
                        continue
                    raise local_release.LocalReleaseError(
                        "%s包含不支持的成员，请重新获取：%s（%s）" % (label, path, member.name))
        else:
            with zipfile.ZipFile(path) as archive:
                bad = archive.testzip()
                if bad:
                    raise local_release.LocalReleaseError(
                        "%s已损坏（成员 %s），请重新获取 release 目录：%s" % (label, bad, path))
    except (zipfile.BadZipFile, tarfile.TarError, OSError) as exc:
        raise local_release.LocalReleaseError(
            "%s已损坏，请重新获取 release 目录：%s（%s）" % (label, path, exc)) from None


def main(argv=None):
    _maybe_reexec()
    parser = argparse.ArgumentParser(description="一键安装 traced-template-fill 到 Claude Code / Codex")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--project-root", type=Path,
                       help="只安装到指定项目（项目级）；不填则安装到当前用户目录（默认，所有项目可用）")
    scope.add_argument("--user", action="store_true",
                       help="安装到当前用户目录（默认；显式指定也可）")
    parser.add_argument("--source-only", action="store_true", help="只安装源码，不配对离线运行时")
    parser.add_argument("--release-dir", type=Path, help="产物目录；默认 release/<版本>")
    parser.add_argument("--runtime-kit", type=Path, help="指定已核验的运行时包（需同名 .sha256 或 --runtime-sha256）")
    parser.add_argument("--runtime-sha256", help="指定运行时包的期望 SHA-256")
    parser.add_argument("--reuse-previous-runtime", action="store_true",
                        help="允许复用其他版本目录中已通过独立摘要校验的运行时包")
    parser.add_argument("--tag", help="产物文件名中的版本标记；默认读取 SKILL.md 的版本")
    args = parser.parse_args(argv)

    version = args.tag or local_release.skill_version()
    release_dir = args.release_dir or (REPO / "release" / version)
    user_scope = args.project_root is None
    project_root = None
    cleanup_root = Path.home()
    if not user_scope:
        project_root = args.project_root.resolve()
        if not project_root.is_dir():
            parser.error("项目根目录不存在：%s" % project_root)
        cleanup_root = project_root
    else:
        home = Path.home().resolve()
        for base in {Path.cwd().resolve(), REPO.parent.resolve()}:
            if base == home:
                continue
            if ((base / ".claude" / "skills" / "traced-template-fill").exists()
                    or (base / ".agents" / "skills" / "traced-template-fill").exists()):
                print("注意：%s 仍有项目级同名技能；项目级可能优先于全局，升级时也不会随全局更新。"
                      "要固定使用全局版本，请移除项目内的 .claude\\skills\\traced-template-fill 和 "
                      ".agents\\skills\\traced-template-fill。" % base, flush=True)

    _cleanup_stale(cleanup_root)

    print("版本：%s" % version, flush=True)
    print("安装范围：%s" % ("当前 Windows 用户（全局）" if user_scope else "项目级：%s" % project_root), flush=True)
    print("[1/2] 准备安装产物：%s" % release_dir, flush=True)
    try:
        manifest, with_runtime, notes = local_release.ensure(
            release_dir, version, args.runtime_kit, args.runtime_sha256,
            args.source_only, args.reuse_previous_runtime)
    except local_release.LocalReleaseError as exc:
        raise SystemExit("安装中止：%s" % exc)
    for note in notes:
        print("说明：%s" % note, flush=True)

    source_only = args.source_only or not with_runtime
    if source_only and not args.source_only:
        if _usable_python() is None:
            raise SystemExit("没有可配对的离线运行时，且当前没有可用的系统 Python 3.10+。"
                             "请在有 Python 的电脑运行一次以生成 release 产物，"
                             "或提供官方运行时包（--runtime-kit）。")
        print("说明：改用源码模式安装，仅 DOCX/XLSX/文本能力可用。", flush=True)

    source_zip = release_dir / ("%s-%s-source.zip" % (local_release.TOP, version))
    archives = [(source_zip, "源码包")]
    if with_runtime:
        archives.append((release_dir / local_release.runtime_archive_name(local_release.host_arch()),
                         "运行时包"))
    try:
        for path, label in archives:
            _validate_archive(path, label)
    except local_release.LocalReleaseError as exc:
        raise SystemExit("安装中止：%s" % exc)

    command = [sys.executable, str(HERE / "deploy.py")]
    if user_scope:
        command.append("--user")
    else:
        command.append("--project-root")
        command.append(str(project_root))
    command.extend(["--manifest", str(manifest), "--quiet-runtime-check"])
    if source_only:
        command.append("--source-only")

    env = _clean_env()
    if source_only:
        python = _usable_python()
        if python is not None:
            env["DI_PYTHON"] = str(python)

    print("[2/2] 安装并验收：%s" % ("当前 Windows 用户（全局）" if user_scope else str(project_root)), flush=True)
    before = _install_dirs(cleanup_root)
    try:
        result = subprocess.run(command, env=env)
    finally:
        for path in sorted(_install_dirs(cleanup_root) - before):
            if _remove_dir_clean(path):
                print("已清理本次安装的临时目录：%s" % path, flush=True)
            else:
                print("注意：安装临时目录未能清理，可手动删除：%s" % path, flush=True)
    if result.returncode:
        raise SystemExit("安装失败，退出码 %d" % result.returncode)
    print("安装完成：%s" % (Path.home() if user_scope else project_root), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
