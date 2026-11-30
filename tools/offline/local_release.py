#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成或复用当前源码版本的离线安装产物（源码包 + Windows 运行时包 + SHA256 清单）。

设计目标：
- 版本无关：版本号从 traced-template-fill/SKILL.md 读取，新版本无需改代码。
- 离线可用：运行时取自本机已验收的离线载荷，或 release/ 中已有且通过独立摘要校验的运行时包。
- 可复核：运行时包旁保留独立的 .sha256 文件；安装时先对照，再交给官方 deploy.py。
  默认只使用同版本目录中的运行时包，跨版本需显式允许。

用法（通常由 install_local.py 调用）：
    python tools/offline/local_release.py --release-dir release/1.4.4
"""
import argparse
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tarfile
import time
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
SKILL = REPO / "traced-template-fill"
WINDOWS = os.name == "nt"
sys.path.insert(0, str(HERE.parent))
import build_offline_bundle as bundle  # noqa: E402
from deploy import temporary_stage  # noqa: E402

TOP = bundle.TOP
PAYLOAD_KEEP = ("runtime/", "vendor/", "assets/", "THIRD_PARTY_NOTICES.md", "runtime-bom.cdx.json")
PAYLOAD_SKIP = ("runtime/skill-files.json", "runtime/stage_skill.py")


class LocalReleaseError(Exception):
    """可向用户直接展示的产物/校验错误。"""


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def skill_version():
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8-sig")
    match = re.search(r"(?m)^\s+version:\s*[\"']?([^\"'\s]+)", text)
    if not match:
        raise LocalReleaseError("无法从 traced-template-fill/SKILL.md 读取版本号")
    return match.group(1)


def host_arch():
    import platform
    if WINDOWS:
        return "win64"
    machine = platform.machine().lower()
    if machine in ("amd64", "x86_64"):
        machine = "x86_64"
    elif machine in ("arm64", "aarch64"):
        machine = "aarch64"
    return "linux-" + machine


def runtime_archive_name(arch):
    if arch == "win64":
        return TOP + "-runtime-win64.zip"
    return TOP + "-runtime-" + arch + ".tar.gz"


def runtime_platform(arch):
    if arch == "win64":
        return "win_amd64"
    return "manylinux_" + arch.split("-", 1)[1]


def put(archive, name, source, method=zipfile.ZIP_DEFLATED, mode=None):
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.create_system = 3
    if mode is None:
        mode = 0o100755 if name.endswith(".sh") else 0o100644
    info.external_attr = mode << 16
    info.compress_type = method
    if isinstance(source, (bytes, bytearray)):
        archive.writestr(info, bytes(source))
        return
    path = Path(source)
    info.file_size = path.stat().st_size
    with path.open("rb") as src, archive.open(info, "w") as dst:
        shutil.copyfileobj(src, dst)


def source_manifest():
    return bundle.source_manifest()


def source_names():
    return {TOP + "/" + rel for _, rel in bundle.source_files()}


def _same_json(left, right):
    try:
        return json.loads(left.read_text(encoding="utf-8-sig")) == json.loads(right.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False


def pins_match(payload_root):
    """载荷自带的 wheel/OCR 清单必须与本源码版本固定的一致。"""
    for name in ("wheels.lock.json", "ocr.lock.json"):
        reference = SKILL / "vendor" / name
        candidate = payload_root / "vendor" / name
        if not candidate.is_file():
            candidate = payload_root / "config" / name
        if not reference.is_file() or not candidate.is_file() or not _same_json(reference, candidate):
            return False
    return True


def _digest_path(path):
    return Path(str(path) + ".sha256")


def _record_digest(path, expected=None):
    """为一个运行时包写独立摘要（发布时生成，复用时不改写）。"""
    sidecar = _digest_path(path)
    text = "%s  %s\n" % (expected or sha256_of(path), Path(path).name)
    for attempt, delay in enumerate((0.05, 0.1, 0.2, 0.4, 0.8, None)):
        try:
            sidecar.write_text(text, encoding="ascii")
            return
        except OSError as exc:
            if delay is None or getattr(exc, "winerror", None) not in (5, 32, 33):
                raise LocalReleaseError("无法写入运行时包摘要，请检查目录权限：%s（%s）" % (sidecar, exc)) from None
            time.sleep(delay)


def _verify_digest(path, actual=None):
    """返回 True/False；没有独立摘要文件时返回 None。"""
    sidecar = _digest_path(path)
    if not sidecar.is_file():
        return None
    try:
        text = sidecar.read_text(encoding="ascii").strip()
    except (OSError, UnicodeError):
        return False
    parts = text.split()
    if not parts or not re.fullmatch(r"[0-9a-fA-F]{64}", parts[0]):
        return False
    return parts[0].lower() == (actual if actual is not None else sha256_of(path))


def _validate_zip(path, label):
    try:
        with zipfile.ZipFile(path) as archive:
            bad = archive.testzip()
    except (zipfile.BadZipFile, OSError) as exc:
        raise LocalReleaseError("%s已损坏，请重新获取 release 目录：%s（%s）" % (label, path, exc)) from None
    if bad:
        raise LocalReleaseError("%s已损坏（成员 %s），请重新获取 release 目录：%s" % (label, bad, path))


def _payload_files(payload_root):
    """只保留运行时部分；技能文本由安装器按当前源码逐文件校验后放入。"""
    for path in sorted(payload_root.rglob("*"), key=lambda item: item.relative_to(payload_root).as_posix()):
        if not path.is_file():
            continue
        rel = path.relative_to(payload_root).as_posix()
        if rel in PAYLOAD_SKIP:
            continue
        if rel.startswith(PAYLOAD_KEEP):
            yield rel, path


def _extract_kit_payload(kit_path, destination):
    """把运行时包内的 payload 解到 destination（仅 Windows zip 运行时包需要）。"""
    try:
        with zipfile.ZipFile(kit_path) as archive:
            member = TOP + "/offline-runtime/payload.zip"
            try:
                data = archive.read(member)
            except KeyError:
                raise LocalReleaseError("运行时包结构不完整，缺少 %s：%s" % (member, kit_path)) from None
        with zipfile.ZipFile(io.BytesIO(data)) as payload:
            for entry in payload.infolist():
                if entry.is_dir():
                    continue
                parts = entry.filename.split("/")
                if parts[0] != TOP or len(parts) < 2 or ".." in parts:
                    raise LocalReleaseError("运行时包成员无效：%s（%s）" % (entry.filename, kit_path))
                target = destination.joinpath(*parts[1:])
                target.parent.mkdir(parents=True, exist_ok=True)
                with payload.open(entry) as src, target.open("xb") as dst:
                    shutil.copyfileobj(src, dst)
    except (zipfile.BadZipFile, OSError) as exc:
        raise LocalReleaseError("运行时包已损坏，请重新获取 release 目录：%s（%s）" % (kit_path, exc)) from None


def _kit_manifest(kit_path, arch):
    try:
        if arch == "win64":
            with zipfile.ZipFile(kit_path) as archive:
                data = archive.read(TOP + "/offline-runtime/payload.zip")
            with zipfile.ZipFile(io.BytesIO(data)) as payload:
                return payload.read(TOP + "/runtime/skill-files.json")
        with tarfile.open(kit_path, "r|gz") as outer:
            for member in outer:
                if member.name != TOP + "/offline-runtime/payload.tar.gz" or not member.isfile():
                    continue
                with outer.extractfile(member) as stream, tarfile.open(fileobj=stream, mode="r|gz") as payload:
                    for entry in payload:
                        if entry.name == "runtime/skill-files.json" and entry.isfile() and entry.size <= 65536:
                            with payload.extractfile(entry) as manifest:
                                return manifest.read()
                break
    except (KeyError, OSError, EOFError, zipfile.BadZipFile, tarfile.TarError):
        return None


def _copy_verified_kit(source, target, expected):
    if source == target:
        if _verify_digest(target, expected) is None:
            _record_digest(target, expected)
        return
    if target.is_file() and _verify_digest(target, expected) and sha256_of(target) == expected:
        return
    with temporary_stage(target.parent) as temporary:
        staged = temporary / target.name
        shutil.copyfile(source, staged)
        if sha256_of(staged) != expected:
            raise LocalReleaseError("运行时包在校验后发生变化：%s" % source)
        _publish_kit(staged, target)


def _candidate_caches():
    if os.environ.get("DI_RUNTIME_DIR"):
        yield Path(os.environ["DI_RUNTIME_DIR"])
    if os.environ.get("DI_CACHE_DIR"):
        yield Path(os.environ["DI_CACHE_DIR"]) / "offline"
    if WINDOWS:
        if os.environ.get("LOCALAPPDATA"):
            yield Path(os.environ["LOCALAPPDATA"]) / "traced-template-fill" / "offline"
    else:
        base = os.environ.get("XDG_DATA_HOME")
        yield (Path(base) if base else Path.home() / ".local" / "share") / "traced-template-fill" / "offline"


def _cache_payloads(cache):
    if not cache.is_dir():
        return
    children = [item for item in cache.iterdir() if item.is_dir()]
    for child in sorted(children, key=lambda item: item.stat().st_mtime if item.exists() else 0, reverse=True):
        if ((child / ".offline-payload.sha256").is_file()
                and (child / "runtime").is_dir() and (child / "vendor").is_dir()):
            yield child


def find_runtime_payload(release_dir):
    """按优先级返回 (payload 目录, 说明)；找不到时返回 (None, '')。"""
    for cache in _candidate_caches():
        for payload in _cache_payloads(cache):
            if pins_match(payload):
                return payload, "本机离线缓存 %s" % payload
    inputs = release_dir.parent / "runtime-inputs" / host_arch()
    if (inputs / "runtime").is_dir() and (inputs / "vendor").is_dir() and pins_match(inputs):
        return inputs, "release/runtime-inputs/%s" % host_arch()
    return None, ""


def _required_names(payload_names, arch):
    if arch == "win64":
        import build_win64_agent_kit as wk
        members = set(payload_names) | source_names()
        required = wk.runtime_files(members)
        required.extend(["SKILL.md", "assets/offline-ocr.png", "vendor/wheels.lock.json",
                         "runtime/tessdata/eng.traineddata", "runtime/tessdata/chi_sim.traineddata"])
        return required
    raise LocalReleaseError("当前只支持在本机生成 Windows x64 运行时包；"
                            "Linux 请把官方生成的 traced-template-fill-runtime-<arch>.tar.gz 及其 .sha256 放入 release/<版本>/。")


def _write_payload(destination, payload_root, arch):
    manifest = source_manifest()
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        put(archive, TOP + "/runtime/skill-files.json", manifest)
        put(archive, TOP + "/runtime/stage_skill.py", HERE / "stage_skill.py")
        put(archive, TOP + "/vendor/pdf-mode.txt", b"full")
        for rel, path in _payload_files(payload_root):
            if rel == "vendor/pdf-mode.txt":
                continue
            method = zipfile.ZIP_STORED if rel.startswith("vendor/") and rel.endswith(".whl") else zipfile.ZIP_DEFLATED
            put(archive, TOP + "/" + rel, path, method)
    _validate_zip(destination, "运行时载荷")
    with zipfile.ZipFile(destination) as archive:
        names = archive.namelist()
    if len(names) != len(set(names)):
        raise LocalReleaseError("运行时载荷存在重复成员：" + str(destination))
    required = _required_names(names, arch)
    available = {name[len(TOP) + 1:] for name in set(names) | source_names()}
    missing = [name for name in required if name not in available]
    if missing:
        raise LocalReleaseError("运行时载荷缺少必需文件：%r（%s）" % (missing, destination))
    return required, sha256_of(destination)


def _write_windows_kit(kit_path, payload_path, payload_root, required, digest):
    template = (HERE / "run.cmd").read_text(encoding="ascii")
    run_cmd = template.replace("@PAYLOAD_SHA256@", digest).replace("\n", "\r\n").encode("ascii")
    runtime_files = ("\r\n".join(name.replace("/", "\\") for name in required) + "\r\n").encode("ascii")
    bom = payload_root / "runtime-bom.cdx.json"
    if not bom.is_file():
        raise LocalReleaseError("运行时载荷缺少 runtime-bom.cdx.json")
    kit_top = TOP + "/offline-runtime/"
    with zipfile.ZipFile(kit_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        put(archive, kit_top + "runtime-bom.cdx.json", bom)
        put(archive, kit_top + "run.cmd", run_cmd)
        put(archive, kit_top + "runtime-files.txt", runtime_files)
        put(archive, kit_top + "cmd_install.py", HERE / "cmd_install.py")
        put(archive, kit_top + "README.md", HERE / "runtime.md")
        put(archive, kit_top + "payload.zip", payload_path, zipfile.ZIP_STORED)
        put(archive, kit_top + "payload.sha256", (digest + "\r\n").encode("ascii"))
    _validate_zip(kit_path, "运行时包")


def _replace_with_retry(source, target):
    """Windows 上扫描器或外部观察者可能短暂占用刚写入的运行时包。"""
    for delay in (0.1, 0.2, 0.4, 0.8, 1.6, 3.2, None):
        try:
            os.replace(str(source), str(target))
            return
        except OSError as exc:
            if delay is None or getattr(exc, "winerror", None) not in (5, 32, 33):
                raise
            time.sleep(delay)


def _publish_kit(built, output):
    _replace_with_retry(built, output)
    _record_digest(output)


def _refresh_windows_kit(source_kit, output_path, arch):
    """用已有运行时包内的运行时部分 + 当前源码清单生成新的 Windows 运行时包。"""
    output_path = Path(output_path)
    with temporary_stage(output_path.parent) as tmp:
        _extract_kit_payload(source_kit, tmp)
        if not pins_match(tmp):
            return False
        with temporary_stage(output_path.parent) as stage:
            payload = stage / "payload.zip"
            required, digest = _write_payload(payload, tmp, arch)
            rebuilt = stage / runtime_archive_name(arch)
            _write_windows_kit(rebuilt, payload, tmp, required, digest)
            _publish_kit(rebuilt, output_path)
    return True


def _build_windows_kit_from_payload(payload_root, release_dir, arch):
    with temporary_stage(release_dir) as stage:
        payload = stage / "payload.zip"
        required, digest = _write_payload(payload, payload_root, arch)
        built = stage / runtime_archive_name(arch)
        _write_windows_kit(built, payload, payload_root, required, digest)
        _publish_kit(built, release_dir / runtime_archive_name(arch))


def _other_version_kits(release_dir, arch):
    """其他版本目录中同名运行时包，按修改时间从新到旧；不含当前版本目录。"""
    base = release_dir.parent
    if not base.is_dir():
        return []
    name = runtime_archive_name(arch)
    current = (release_dir / name).resolve()
    found = []
    for path in base.glob("*/" + name):
        if path.is_file() and path.resolve() != current:
            found.append(path)
    return sorted(found, key=lambda item: item.stat().st_mtime, reverse=True)


def ensure(release_dir, version=None, runtime_kit=None, runtime_sha256=None,
           source_only=False, reuse_previous=False):
    """确保 release_dir 中有当前版本的源码包和（可用的）运行时包。

    返回 (manifest 路径, 是否带运行时, 说明列表)。
    """
    version = version or skill_version()
    if version in (".", "..") or not re.fullmatch(r"[A-Za-z0-9_.-]+", version):
        raise LocalReleaseError("版本标记只允许字母、数字、点、连字符和下划线。")
    arch = host_arch()
    release_dir = Path(release_dir).resolve()
    input_dir = release_dir
    published_manifest = release_dir / ("SHA256SUMS-%s.txt" % version)
    if published_manifest.is_file():
        try:
            published = any(line.endswith("  deploy.py") for line in published_manifest.read_text("ascii").splitlines())
        except (OSError, UnicodeError) as exc:
            raise LocalReleaseError("无法读取发布清单：%s（%s）" % (published_manifest, exc)) from None
        if published:
            # The formal inventory also authenticates its installer and archives.
            release_dir = release_dir / ".oneclick"
            published_kit = input_dir / runtime_archive_name(arch)
            if runtime_kit is None and published_kit.is_file() and not source_only:
                runtime_kit = published_kit
    release_dir.mkdir(parents=True, exist_ok=True)
    notes = []
    if runtime_sha256 and not runtime_kit:
        raise LocalReleaseError("--runtime-sha256 需要与 --runtime-kit 一起使用")

    source_zip = release_dir / ("%s-%s-source.zip" % (TOP, version))
    bundle.build(str(release_dir), version, "source")
    if not source_zip.is_file():
        raise LocalReleaseError("源码包生成失败：" + str(source_zip))

    runtime_path = release_dir / runtime_archive_name(arch)
    runtime_ok = False
    want = source_manifest()

    if source_only:
        notes.append("按要求只安装源码（DOCX/XLSX/文本），不配对离线运行时。")
    elif runtime_kit:
        runtime_kit = Path(runtime_kit).resolve()
        if not runtime_kit.is_file():
            raise LocalReleaseError("指定的运行时包不存在：" + str(runtime_kit))
        verified_digest = sha256_of(runtime_kit)
        state = _verify_digest(runtime_kit, verified_digest)
        if state is False:
            raise LocalReleaseError("指定的运行时包校验失败（与同名 .sha256 不符）：%s" % runtime_kit)
        if runtime_sha256:
            if not re.fullmatch(r"[0-9a-fA-F]{64}", runtime_sha256):
                raise LocalReleaseError("--runtime-sha256 格式无效")
            if verified_digest != runtime_sha256.lower():
                raise LocalReleaseError("指定的运行时包 SHA-256 与 --runtime-sha256 不符：%s" % runtime_kit)
        elif state is None:
            raise LocalReleaseError("指定的运行时包缺少独立摘要文件（同名 .sha256），无法校验；"
                                    "请一并提供，或用 --runtime-sha256 指定摘要：%s" % runtime_kit)
        if _kit_manifest(runtime_kit, arch) == want:
            _copy_verified_kit(runtime_kit, runtime_path, verified_digest)
            notes.append("使用指定运行时包（独立摘要已校验）：%s" % runtime_kit)
        elif arch == "win64" and _refresh_windows_kit(runtime_kit, runtime_path, arch):
            notes.append("已按当前源码刷新指定运行时包（独立摘要已校验）")
        else:
            raise LocalReleaseError("指定运行时包与当前源码不匹配，请提供同一构建的运行时包。")
        runtime_ok = True
    elif arch != "win64":
        if runtime_path.is_file() and _verify_digest(runtime_path) is True:
            if _kit_manifest(runtime_path, arch) != want:
                raise LocalReleaseError("Linux 运行时包与当前源码不匹配，请提供同一构建的运行时包。")
            runtime_ok = True
            notes.append("使用已校验的 Linux 运行时包：" + runtime_path.name)
        elif runtime_path.is_file():
            raise LocalReleaseError("Linux 运行时包缺少有效独立摘要；"
                                    "请把官方包及其 .sha256 一起放入 %s。" % release_dir)
        else:
            notes.append("未找到 %s；请把官方构建的 Linux 运行时包放入 %s。"
                         % (runtime_archive_name(arch), release_dir))
    else:
        if runtime_path.is_file():
            state = _verify_digest(runtime_path)
            if state is True and _kit_manifest(runtime_path, arch) == want:
                runtime_ok = True
                notes.append("复用已校验的运行时包：" + runtime_path.name)
            elif state is True:
                if _refresh_windows_kit(runtime_path, runtime_path, arch):
                    runtime_ok = True
                    notes.append("同版本运行时包已按当前源码刷新（独立摘要已校验）")
                else:
                    notes.append("同版本运行时包与当前源码不匹配，未采用")
            else:
                reason = "校验失败" if state is False else "缺少独立摘要"
                found, label = find_runtime_payload(input_dir)
                if found is not None:
                    _build_windows_kit_from_payload(found, release_dir, arch)
                    runtime_ok = True
                    notes.append("运行时包%s，已从 %s 重新生成" % (reason, label))
                else:
                    raise LocalReleaseError("运行时包%s，且没有可用于重建的可信运行时组件；"
                                            "请重新获取 release 目录（需同时保留 .sha256 文件）：%s"
                                            % (reason, runtime_path))
        else:
            found, label = find_runtime_payload(input_dir)
            if found is not None:
                _build_windows_kit_from_payload(found, release_dir, arch)
                runtime_ok = True
                notes.append("从 %s 生成运行时包" % label)
            else:
                others = _other_version_kits(input_dir, arch)
                if others:
                    if not reuse_previous:
                        notes.append("发现其他版本的运行时包，默认不使用：%s；"
                                     "如需复用，请加 --reuse-previous-runtime（会校验独立摘要），"
                                     "或用 --runtime-kit/--runtime-sha256 指定。"
                                     % ", ".join(str(path) for path in others))
                    else:
                        for old in others:
                            if _verify_digest(old) is not True:
                                notes.append("跳过未通过独立摘要校验的旧包：%s" % old)
                                continue
                            try:
                                if _refresh_windows_kit(old, runtime_path, arch):
                                    runtime_ok = True
                                    notes.append("从旧版本运行时包 %s 刷新（独立摘要已校验）" % old)
                                    break
                                notes.append("跳过与当前源码组件不匹配的旧包：%s" % old)
                            except LocalReleaseError as exc:
                                notes.append(str(exc))
                if not runtime_ok:
                    notes.append("未找到可配对的离线运行时")

    if runtime_ok and not runtime_path.is_file():
        runtime_ok = False
    if not runtime_ok and not source_only:
        notes.append("将退回源码模式：只用 DOCX/XLSX/文本能力，需要本机 Python 3.10+。")

    entries = [source_zip]
    if runtime_ok and runtime_path is not None and runtime_path.is_file():
        entries.append(runtime_path)
    manifest = release_dir / ("SHA256SUMS-%s-oneclick.txt" % version)
    lines = ["%s  %s\n" % (sha256_of(path), path.name) for path in sorted(entries, key=lambda item: item.name)]
    with temporary_stage(release_dir) as temporary:
        staged = temporary / manifest.name
        staged.write_text("".join(lines), encoding="ascii")
        _replace_with_retry(staged, manifest)
    return manifest, runtime_ok, notes


def main(argv=None):
    parser = argparse.ArgumentParser(description="生成或复用当前版本的离线安装产物")
    parser.add_argument("--release-dir", type=Path, help="输出目录，默认 release/<版本>")
    parser.add_argument("--runtime-kit", type=Path, help="指定已核验的运行时包（需同名 .sha256 或 --runtime-sha256）")
    parser.add_argument("--runtime-sha256", help="指定运行时包的期望 SHA-256")
    parser.add_argument("--reuse-previous-runtime", action="store_true",
                        help="允许复用其他版本目录中已通过独立摘要校验的运行时包")
    parser.add_argument("--source-only", action="store_true", help="只生成源码包")
    args = parser.parse_args(argv)
    version = skill_version()
    release_dir = args.release_dir or (REPO / "release" / version)
    try:
        manifest, with_runtime, notes = ensure(
            release_dir, version, args.runtime_kit, args.runtime_sha256,
            args.source_only, args.reuse_previous_runtime)
    except LocalReleaseError as exc:
        raise SystemExit("生成安装产物失败：%s" % exc)
    print("版本:", version)
    print("清单:", manifest)
    print("运行时:", "已配对" if with_runtime else "无（源码模式）")
    for note in notes:
        print("说明:", note)


if __name__ == "__main__":
    main()
