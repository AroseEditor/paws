"""splitting what windows hands over as text.

a file dropped on a terminal isn't a file handle: cmd, powershell and windows terminal all
paste its path as characters. cmd wraps it in double quotes, powershell in single or double,
and several files arrive space separated on one line. a windows path is full of backslashes,
which posix shlex would eat as escapes, so this does its own small pass: quotes group,
backslashes stay literal, whitespace outside quotes separates.
"""

from __future__ import annotations

QUOTES = "\"'"


def split_paths(line: str) -> list[str]:
    """the path tokens in one line of pasted/dropped text, quotes off"""
    out: list[str] = []
    buf: list[str] = []
    quote = ""
    i = 0
    while i < len(line):
        ch = line[i]
        if quote:
            if ch == quote:
                quote = ""
            else:
                buf.append(ch)
        elif ch in QUOTES:
            quote = ch
        elif ch.isspace():
            if buf:
                out.append("".join(buf))
                buf = []
        elif ch == "&" and not buf and i + 1 < len(line) and line[i + 1] in QUOTES:
            pass  # powershell's call operator: & "C:\x\app.exe" - the & isn't part of the path
        else:
            buf.append(ch)
        i += 1
    if buf:
        out.append("".join(buf))
    return [token for token in out if token and token != "&"]
