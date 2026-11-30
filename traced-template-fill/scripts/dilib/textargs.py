# -*- coding: utf-8 -*-
"""--task-file / --user-quote-file: pass the user's exact wording without going through a shell.

cmd.exe expands %VAR%, drops text after an unmatched quote and cannot carry line breaks; Windows
PowerShell 5.1 replaces Chinese with "?" when piping to a native program. A file (or stdin) avoids
all of that. The CLI never deletes the file it was given: callers clean up their own files.
"""
import sys

from .common import DIError, decode_text, normalize_quote
from . import fs

TEXT_ARG_LIMIT = 1 << 20          # 1 MiB of encoded bytes
STDIN = "-"
# (destination, file destination, inline option, file option)
TEXT_ARGS = (("task", "task_file", "--task", "--task-file"),
             ("user_quote", "user_quote_file", "--user-quote", "--user-quote-file"))


def _read_bytes(value, option, stdin):
    if value == STDIN:
        if stdin is None or stdin.isatty():
            raise DIError("%s - 要从标准输入读取，但标准输入是终端或不可用。请改给文件路径，"
                          "或用 here-doc、重定向传入内容。" % option)
        return stdin.buffer.read(TEXT_ARG_LIMIT + 1)
    try:
        with fs.open(value, "rb") as stream:
            return stream.read(TEXT_ARG_LIMIT + 1)
    except OSError as exc:
        raise DIError("无法读取 %s 指定的文件“%s”：%s" % (option, value, exc.strerror or exc)) from exc


def read_text_arg(value, option, stdin=None):
    """Return the normalized text of a file argument: LF line endings, no trailing newline."""
    raw = _read_bytes(value, option, sys.stdin if stdin is None else stdin)
    if len(raw) > TEXT_ARG_LIMIT:
        raise DIError("%s 的内容超过 1 MiB，请只传入用户原话。" % option)
    text = decode_text(raw, strict=True, what="%s 的内容" % option).text
    if "\x00" in text:
        raise DIError("%s 的内容含 NUL 字符，不是纯文本。" % option)
    text = normalize_quote(text)
    if not text.strip():
        raise DIError("%s 的内容为空。" % option)
    return text


def resolve_text_args(args, stdin=None):
    """Validate the pairs after parsing (so --json keeps its JSON error) and fill the inline values."""
    options = vars(args)
    given = [item for item in TEXT_ARGS if options.get(item[1]) is not None]
    from_stdin = [item[3] for item in given if options[item[1]] == STDIN]
    if len(from_stdin) > 1:
        raise DIError("一条命令只能有一个参数从标准输入读取（%s）。请把其余内容写入文件。" % "、".join(from_stdin))
    for dest, file_dest, option, file_option in given:
        if options.get(dest):
            raise DIError("%s 与 %s 只能给一个。" % (option, file_option))
    for dest, file_dest, option, file_option in given:
        options[dest] = read_text_arg(options[file_dest], file_option, stdin)
    return args
