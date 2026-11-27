"""Small helpers: sizes, colours, terminal width."""

import os
import sys

UNITS = ("B", "KB", "MB", "GB", "TB", "PB")

#: Set once by the CLI: False on consoles that cannot print box drawing or "…".
UNICODE = True


def set_unicode(flag):
    global UNICODE
    UNICODE = bool(flag)


def sep(pad="  "):
    """Column separator that degrades to ASCII."""
    return pad + ("\u00b7" if UNICODE else "-") + pad


def ellipsis():
    return "\u2026" if UNICODE else "..."


def human(n, precision=None):
    """Format a byte count the way Windows does (1 KB = 1024 B)."""
    n = float(n)
    i = 0
    while n >= 1024 and i < len(UNITS) - 1:
        n /= 1024.0
        i += 1
    if precision is None:
        precision = 0 if i == 0 else 1 if i <= 2 else 2
    return "%.*f %s" % (precision, n, UNITS[i])


def parse_size(text):
    """Parse "10", "10M", "1.5 GB", "512k" into bytes. Empty or None -> 0."""
    if text is None:
        return 0
    if isinstance(text, (int, float)):
        return int(text)
    s = str(text).strip().lower().replace(" ", "").replace("_", "")
    if not s:
        return 0
    multipliers = (
        ("kib", 1024), ("kb", 1024), ("k", 1024),
        ("mib", 1024 ** 2), ("mb", 1024 ** 2), ("m", 1024 ** 2),
        ("gib", 1024 ** 3), ("gb", 1024 ** 3), ("g", 1024 ** 3),
        ("tib", 1024 ** 4), ("tb", 1024 ** 4), ("t", 1024 ** 4),
        ("b", 1),
    )
    mult = 1
    for suffix, m in multipliers:
        if s.endswith(suffix) and len(s) > len(suffix):
            s = s[: -len(suffix)]
            mult = m
            break
    try:
        return int(float(s) * mult)
    except ValueError:
        return 0


def terminal_width(default=100):
    try:
        return max(40, os.get_terminal_size().columns)
    except OSError:
        return default


def supports_unicode(stream=None):
    stream = stream or sys.stdout
    enc = getattr(stream, "encoding", None) or "ascii"
    try:
        "\u2588\u2591\u2026\u00b7".encode(enc)
    except (LookupError, UnicodeEncodeError):
        return False
    return True


class Style:
    """ANSI colours, disabled automatically when output is not a terminal."""

    def __init__(self, enabled=True):
        self.on = bool(enabled)

    def _wrap(self, code, text):
        if not self.on:
            return text
        return "\033[%sm%s\033[0m" % (code, text)

    def dim(self, text):
        return self._wrap("2", text)

    def bold(self, text):
        return self._wrap("1", text)

    def green(self, text):
        return self._wrap("32", text)

    def yellow(self, text):
        return self._wrap("33", text)

    def red(self, text):
        return self._wrap("31", text)

    def blue(self, text):
        return self._wrap("36", text)

    def level(self, level, text=None):
        text = text if text is not None else level
        code = {"safe": "32", "caution": "33", "review": "2", "keep": "31"}.get(level, "0")
        return self._wrap(code, text)

    def badge(self, level):
        return self.level(level, "%-7s" % level)


def fit(text, width, keep="end"):
    """Truncate to width characters, adding an ellipsis."""
    if width <= 0:
        return ""
    if len(text) <= width:
        return text
    tail = ellipsis()
    if width <= len(tail):
        return text[:width]
    if keep == "start":
        return tail + text[-(width - len(tail)):]
    return text[: width - len(tail)] + tail
