"""Field checks for 1.4.1 that need a real Windows host or a git checkout.

  python qa/verify_141.py quotes <dir>          write quote files in the encodings Windows tools produce
  python qa/verify_141.py check-quote <job> <dir>  compare the task recorded in <job> with expected.json
  python qa/verify_141.py sources <dir>         write the same small table in ten text encodings
  python qa/verify_141.py eol [<repo>]          line endings in the work tree and in `git archive HEAD`

The quote text contains a line break, ASCII double quotes, %PATH%, ^, & and Chinese, which is what
cmd.exe and Windows PowerShell 5.1 damage when the text is passed on the command line.
"""
import argparse
import hashlib
import io
import json
import subprocess
import sys
import tarfile
from pathlib import Path

QUOTE = '按样品号填写，只用 _Vnorm 的数据；"未知条件"留空。\n不要展开 %PATH%，也保留 ^ & | < > ! 这些字符。'
TABLE = [["样品", "参考电压", "通道电阻", "时钟读数"], ["1", "0.50", "81~82", "75"]]


def quotes(directory):
    directory.mkdir(parents=True, exist_ok=False)
    crlf = QUOTE.replace("\n", "\r\n") + "\r\n"
    samples = {"utf8.txt": crlf.encode("utf-8"), "utf8-bom.txt": b"\xef\xbb\xbf" + crlf.encode("utf-8"),
               "utf16le-bom.txt": b"\xff\xfe" + crlf.encode("utf-16-le"),     # PowerShell 5.1 Out-File and >
               "gbk.txt": crlf.encode("gbk"),                                # PowerShell 5.1 Set-Content, zh-CN
               "lf-no-newline.txt": QUOTE.encode("utf-8")}
    for name, data in samples.items():
        (directory / name).write_bytes(data)
    expected = {"sha256": hashlib.sha256(QUOTE.encode("utf-8")).hexdigest(), "files": sorted(samples)}
    (directory / "expected.json").write_text(json.dumps(expected, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote %d quote files; recorded task must hash to %s" % (len(samples), expected["sha256"]))


def check_quote(job, directory):
    task = json.loads((job / "job.json").read_text(encoding="utf-8"))["task"]
    expected = json.loads((directory / "expected.json").read_text(encoding="utf-8"))["sha256"]
    actual = hashlib.sha256(task.encode("utf-8")).hexdigest()
    print("OK" if actual == expected else "MISMATCH", actual)
    return 0 if actual == expected else 1


def sources(directory):
    directory.mkdir(parents=True, exist_ok=False)
    csv_text = "\r\n".join(",".join(row) for row in TABLE) + "\r\n"
    tab_text = "\r\n".join("\t".join(row) for row in TABLE) + "\r\n"
    md_text = "# 电特性\r\n\r\n" + "\r\n".join("| " + " | ".join(row) + " |" for row in
                                              [TABLE[0], ["---"] * 4, TABLE[1]]) + "\r\n"
    samples = {"utf8.csv": csv_text.encode("utf-8"), "utf8-bom.csv": b"\xef\xbb\xbf" + csv_text.encode("utf-8"),
               "gbk.csv": csv_text.encode("gbk"), "utf16le-bom.csv": b"\xff\xfe" + csv_text.encode("utf-16-le"),
               "utf16be-bom.csv": b"\xfe\xff" + csv_text.encode("utf-16-be"),
               "utf16le-nobom.csv": csv_text.encode("utf-16-le"),
               "utf32le-bom.csv": b"\xff\xfe\x00\x00" + csv_text.encode("utf-32-le"),
               "excel-unicode-text.tsv": b"\xff\xfe" + tab_text.encode("utf-16-le"),
               "gbk.md": md_text.encode("gbk"), "undecodable.txt": b"\x81\x30\xff\xfe\x80 0.50\r\n"}
    for name, data in samples.items():
        (directory / name).write_bytes(data)
    print("wrote %d source samples; all but undecodable.txt must give 0.50 / 81~82 / 75, undecodable.txt must warn" % len(samples))


def eol(repo):
    def classify(data):
        crlf = data.count(b"\r\n")
        lf = data.count(b"\n") - crlf
        return "crlf" if crlf and not lf else "lf" if lf and not crlf else "mixed" if crlf else "none"
    names = subprocess.run(["git", "-C", str(repo), "ls-files", "*.cmd", "*.sh"], capture_output=True, text=True,
                           check=True).stdout.split()
    archive = subprocess.run(["git", "-C", str(repo), "archive", "--format=tar", "HEAD"] + names,
                             capture_output=True, check=True).stdout
    exported = {}
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        for member in tar.getmembers():
            if member.isfile():
                exported[member.name] = classify(tar.extractfile(member).read())
    failed = 0
    for name in names:
        want = "crlf" if name.endswith(".cmd") else "lf"
        tree = classify((repo / name).read_bytes())
        ok = tree == want and exported.get(name) == want
        failed += not ok
        print("%-6s %-45s work tree %-5s archive %-5s" % ("OK" if ok else "WRONG", name, tree, exported.get(name)))
    return 1 if failed else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("quotes").add_argument("directory", type=Path)
    check = sub.add_parser("check-quote")
    check.add_argument("job", type=Path)
    check.add_argument("directory", type=Path)
    sub.add_parser("sources").add_argument("directory", type=Path)
    sub.add_parser("eol").add_argument("repo", type=Path, nargs="?", default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    if args.action == "quotes":
        return quotes(args.directory)
    if args.action == "check-quote":
        return check_quote(args.job, args.directory)
    if args.action == "sources":
        return sources(args.directory)
    return eol(args.repo)


if __name__ == "__main__":
    sys.exit(main())
