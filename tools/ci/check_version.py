"""Check that every place carrying the release version agrees, and print it for CI.

SKILL.md (metadata.version) is the source of truth. scripts/dilib/__init__.py and the newest
CHANGELOG heading must match it; when a tag is given or the workflow runs for a tag, the tag must
match too. The previous version is the second CHANGELOG heading, so a missing git tag never matters.
With GITHUB_OUTPUT set, "version" and "previous" are written there for later steps.
"""
import argparse
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "traced-template-fill"
VERSION = r"\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.\-]+)?"


def skill_version(text):
    front = text.split("---", 2)
    found = re.search(r'(?m)^\s+version:\s*"?(%s)"?\s*$' % VERSION, front[1] if len(front) == 3 else "")
    if not found:
        raise ValueError("SKILL.md 的 metadata.version 缺失或格式不对")
    return found[1]


def package_version(text):
    found = re.search(r'(?m)^__version__\s*=\s*"(%s)"\s*$' % VERSION, text)
    if not found:
        raise ValueError("scripts/dilib/__init__.py 没有 __version__")
    return found[1]


def changelog_versions(text):
    return re.findall(r"(?m)^##\s+(%s)\b" % VERSION, text)


def check(root=ROOT, tag=None, *, require_previous=False):
    skill = root / "traced-template-fill"
    version = skill_version((skill / "SKILL.md").read_text(encoding="utf-8"))
    problems = []
    package = package_version((skill / "scripts/dilib/__init__.py").read_text(encoding="utf-8"))
    if package != version:
        problems.append("__init__.py 为 %s，SKILL.md 为 %s" % (package, version))
    history = changelog_versions((root / "CHANGELOG.md").read_text(encoding="utf-8"))
    if not history or history[0] != version:
        problems.append("CHANGELOG 最新标题为 %s，SKILL.md 为 %s" % (history[0] if history else "（无）", version))
    if tag and tag.lstrip("v") != version:
        problems.append("标签 %s 与 SKILL.md 的 %s 不符" % (tag, version))
    previous = next((v for v in history[1:] if v != version), "")
    if require_previous and not previous:
        problems.append("源码发布门禁需要 CHANGELOG 里的上一版版本号")
    return version, previous, problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", help="要核对的标签；省略时在 GitHub 的标签构建中读取 GITHUB_REF")
    parser.add_argument("--require-previous", action="store_true", help="源码门禁需要上一版版本号")
    args = parser.parse_args(argv)
    tag = args.tag
    ref = os.environ.get("GITHUB_REF", "")
    if tag is None and ref.startswith("refs/tags/"):
        tag = ref[len("refs/tags/"):]
    try:
        version, previous, problems = check(tag=tag, require_previous=args.require_previous)
    except (OSError, ValueError) as exc:
        print("版本检查失败：%s" % exc, file=sys.stderr)
        return 1
    for problem in problems:
        print("版本不一致：" + problem, file=sys.stderr)
    print("version=%s previous=%s" % (version, previous or "(none)"))
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
            stream.write("version=%s\nprevious=%s\n" % (version, previous))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
