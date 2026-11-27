"""DiskLens command line interface."""

import argparse
import json
import os
import signal
import sys
import threading
import time

from . import __version__
from . import scan as S
from .rules import LEVELS, RULES, SAFE, describe
from .util import Style, fit, human, parse_size, sep, set_unicode, supports_unicode, terminal_width

_ACTIVE = None


def _on_sigint(signum, frame):
    if _ACTIVE is not None:
        _ACTIVE.cancelled = True
    raise KeyboardInterrupt


# --------------------------------------------------------------------------- progress
class Progress:
    """Live one-line status on stderr. Silent when stderr is not a terminal."""

    def __init__(self, scanner, enabled=True, stream=None):
        self.sc = scanner
        self.stream = stream or sys.stderr
        self.enabled = bool(enabled) and self.stream.isatty()
        self._stop = threading.Event()
        self._thread = None
        self._width = 0

    def __enter__(self):
        if self.enabled:
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        if self._thread:
            self._thread.join(0.6)
        if self.enabled:
            self.stream.write("\r" + " " * self._width + "\r")
            self.stream.flush()

    def _run(self):
        while not self._stop.wait(0.12):
            self._draw()

    def _draw(self):
        sc = self.sc
        bits = []
        if sc.units_total:
            bits.append("%d/%d folders" % (sc.units_done, sc.units_total))
        bits.append("{:,} files".format(sc.files))
        if sc.errors:
            bits.append("%d unreadable" % sc.errors)
        head = "  scanning  " + sep().join(bits) + "  "
        room = max(10, terminal_width() - len(head) - 1)
        line = head + fit(sc.current, room, keep="start")
        self._width = max(self._width, len(line))
        self.stream.write("\r" + line)
        self.stream.flush()


# --------------------------------------------------------------------------- rendering
class Geometry:
    def __init__(self, term, show_bar, show_why):
        self.size_w = 9
        self.bar_w = 16 if show_bar else 0
        self.share_w = 4
        self.level_w = 7
        fixed = self.size_w + 2 + (self.bar_w + 2 if show_bar else 0) + self.share_w + 2 + self.level_w + 2
        avail = max(20, term - fixed)
        if show_why and avail >= 34:
            self.name_w = min(34, max(14, avail - 26))
            self.why_w = avail - self.name_w - 2
        else:
            self.why_w = 0
            self.name_w = min(56, max(14, avail))


def _bar(ratio, width, st, unicode_ok):
    ratio = 0.0 if ratio < 0 else 1.0 if ratio > 1 else ratio
    filled = int(round(ratio * width))
    full, empty = ("\u2588", "\u2591") if unicode_ok else ("#", ".")
    return st.blue(full * filled) + st.dim(empty * (width - filled))


def _row(item, total, max_size, depth, g, st, unicode_ok):
    share = (100.0 * item["size"] / total) if total else 0.0
    cells = ["%*s" % (g.size_w, human(item["size"]))]
    if g.bar_w:
        cells.append(_bar(item["size"] / max_size if max_size else 0, g.bar_w, st, unicode_ok))
    cells.append("%3.0f%%" % share)
    cells.append(st.level(item["level"], "%-*s" % (g.level_w, item["level"])))

    name_w = max(6, g.name_w - 2 * depth)
    label = item["name"] + ("/" if item.get("dir") else "")
    label = fit(label, name_w)
    line = "  ".join(cells) + "  " + st.dim("  " * depth) + label
    if g.why_w >= 10:
        line += " " * (name_w - len(label) + 2) + st.dim(fit(item.get("reason", ""), g.why_w))
    return line


def _render_group(items, depth, total, g, st, unicode_ok, out):
    if not items:
        return
    max_size = max(i["size"] for i in items) or 1
    for item in items:
        out.write(_row(item, total, max_size, depth, g, st, unicode_ok) + "\n")
        kids = item.get("children") or []
        if kids:
            _render_group(kids, depth + 1, total, g, st, unicode_ok, out)


def _header(g, st, unicode_ok):
    cells = ["%*s" % (g.size_w, "SIZE")]
    if g.bar_w:
        cells.append(" " * g.bar_w)
    cells.append("%4s" % "")
    cells.append("%-*s" % (g.level_w, "LEVEL"))
    line = "  ".join(cells) + "  NAME"
    if g.why_w >= 10:
        line += " " * (g.name_w - 4 + 2) + "WHY"
    return st.dim(line)


def _safe_total(items):
    total = 0
    for item in items:
        if item["level"] == SAFE:
            total += item["size"]
        elif item.get("children"):
            total += _safe_total(item["children"])
    return total


def _summary(items, total, sc, elapsed, st, out, show_safe=False):
    count = sum(1 for _ in S.tree_walk(items))
    line = "  %s in %d entr%s" % (st.bold(human(total)), count, "y" if count == 1 else "ies")
    if sc.files:
        line += sep() + "{:,} files".format(sc.files)
    if sc.errors:
        line += sep() + "%d unreadable" % sc.errors
    line += sep() + "%.1fs" % elapsed
    if sc.cancelled:
        line += sep() + "stopped early"
    out.write("\n" + line + "\n")
    safe_total = _safe_total(items) if show_safe else 0
    if safe_total and safe_total != total:
        out.write("  %s labelled safe\n" % st.green(human(safe_total)))


def _filter_level(items, level):
    kept = []
    for item in items:
        kids = _filter_level(item.get("children") or [], level)
        if item["level"] == level or kids:
            clone = dict(item)
            clone["children"] = kids
            kept.append(clone)
    return kept


# --------------------------------------------------------------------------- commands
def _emit(a, payload, out):
    if a.json:
        json.dump(payload, out, indent=2)
        out.write("\n")
        return 0
    return None


def cmd_scan(a, st, out, uni):
    path = os.path.abspath(os.path.expanduser(a.path or S.HOME))
    if not os.path.isdir(path):
        return _fail("not a folder: %s" % path)

    sc = S.Scanner()
    global _ACTIVE
    _ACTIVE = sc
    min_size = parse_size(a.min_size)
    started = time.time()

    try:
        with Progress(sc, enabled=not a.no_progress and not a.json):
            if a.depth <= 0:
                items = [S.node(os.path.basename(path.rstrip("\\/")) or path, path,
                                 S.size_of(path, sc), True)]
            else:
                items = S.scan_dir(path, sc, depth=a.depth, min_size=min_size,
                                   include_files=not a.dirs_only, top=a.top, sort=a.sort)
            if a.level:
                items = _filter_level(items, a.level)
    finally:
        _ACTIVE = None
    elapsed = time.time() - started
    total = sum(i["size"] for i in items)

    if a.json:
        payload = {
            "version": __version__, "path": path, "depth": a.depth, "total": total,
            "items": items, "files": sc.files, "errors": sc.errors,
            "elapsed": round(elapsed, 2), "cancelled": sc.cancelled,
            "disk": S.disk_usage(path),
        }
        return _emit(a, payload, out)

    g = Geometry(terminal_width(), terminal_width() >= 88, True)
    out.write(st.bold("DiskLens %s" % __version__) + st.dim(sep() + "%s" % path + sep() + "depth %d" % a.depth) + "\n")
    disk = S.disk_usage(path)
    if disk:
        pct = 100.0 * disk["used"] / disk["total"]
        out.write(st.dim("  this volume: %s free of %s (%.0f%% used)" % (human(disk["free"]), human(disk["total"]), pct)) + "\n")
    out.write("\n")
    if not items:
        out.write("  Nothing to show.\n")
        return 0
    out.write(_header(g, st, uni) + "\n")
    _render_group(items, 0, total, g, st, uni, out)
    _summary(items, total, sc, elapsed, st, out, show_safe=True)
    return 0


def cmd_apps(a, st, out, uni):
    sc = S.Scanner()
    global _ACTIVE
    _ACTIVE = sc
    started = time.time()
    try:
        with Progress(sc, enabled=not a.no_progress and not a.json):
            items = S.app_totals(sc)
            if a.level:
                items = _filter_level(items, a.level)
            found = len(items)
            items = _top(items, a.top)
    finally:
        _ACTIVE = None
    elapsed = time.time() - started
    total = sum(i["size"] for i in items)

    if a.json:
        payload = {"version": __version__, "total": total, "items": items, "files": sc.files,
                   "errors": sc.errors, "elapsed": round(elapsed, 2)}
        return _emit(a, payload, out)

    g = Geometry(terminal_width(), terminal_width() >= 88, True)
    out.write(st.bold("Apps") + st.dim(sep() + "one row per app, summed across all its folders") + "\n\n")
    if not items:
        out.write("  Nothing to show.\n")
        return 0
    out.write(_header(g, st, uni) + "\n")
    _render_group(items, 0, total, g, st, uni, out)
    _summary(items, total, sc, elapsed, st, out)
    if found > len(items):
        out.write(st.dim("  top %d of %d apps%sraise --top to see more\n" % (len(items), found, sep())))
    out.write(st.dim("  disklens web expands any app into its folders\n"))
    return 0


def _top(items, n):
    if n and n > 0 and len(items) > n:
        return items[:n]
    return items


def _short_path(path):
    """A readable label for a folder that may live anywhere under the home folder."""
    try:
        rel = os.path.relpath(path, S.HOME)
    except ValueError:
        return path
    if rel.startswith("..") or os.path.isabs(rel):
        return path
    return rel.replace(os.sep, "/")


def cmd_reclaim(a, st, out, uni):
    sc = S.Scanner()
    global _ACTIVE
    _ACTIVE = sc
    started = time.time()
    floor = parse_size(a.min_size)
    if a.min_size is None:
        floor = 1024 * 1024  # a megabyte of noise is not worth a line
    try:
        with Progress(sc, enabled=not a.no_progress and not a.json):
            items = S.find_reclaimable(S.reclaim_roots(), sc, floor)
            if a.level and a.level != SAFE:
                items = _filter_level(items, a.level)
            found = len(items)
            items = _top(items, a.top)
    finally:
        _ACTIVE = None
    elapsed = time.time() - started
    total = sum(i["size"] for i in items)

    if a.json:
        payload = {"version": __version__, "total": total, "items": items, "files": sc.files,
                   "errors": sc.errors, "elapsed": round(elapsed, 2), "roots": S.reclaim_roots()}
        return _emit(a, payload, out)

    g = Geometry(terminal_width(), terminal_width() >= 88, True)
    out.write(st.bold("Reclaimable") + st.dim(sep() + "cache, temp and log folders found under your home and temp") + "\n\n")
    if not items:
        out.write("  Nothing found. Your disk is tidy.\n")
        return 0
    for item in items:
        item["name"] = _short_path(item["path"])
    out.write(_header(g, st, uni) + "\n")
    _render_group(items, 0, total, g, st, uni, out)
    _summary(items, total, sc, elapsed, st, out, show_safe=True)
    if found > len(items):
        out.write(st.dim("  top %d of %d folders%sraise --top to see more\n" % (len(items), found, sep())))
    out.write(st.dim("  Nothing was deleted. Remove these yourself, or let the owning app rebuild them.\n"))
    return 0


def cmd_drives(a, st, out, uni):
    drives = S.list_drives()
    if a.json:
        return _emit(a, {"version": __version__, "drives": drives}, out)
    if not drives:
        return _fail("no drives found")

    term = terminal_width()
    bar_w = 18 if term >= 80 else 0
    label_w = min(26, max(6, max(len(d["label"]) for d in drives)))

    out.write(st.bold("Drives") + "\n\n")
    head = "  %-*s  %9s  %9s  %9s  %4s" % (label_w, "VOLUME", "TOTAL", "USED", "FREE", "USE")
    if bar_w:
        head += "  " + " " * bar_w
    out.write(st.dim(head) + "\n")

    for d in drives:
        pct = 100.0 * d["used"] / d["total"]
        line = "  %-*s  %9s  %9s  %9s  %3.0f%%" % (
            label_w, fit(d["label"], label_w), human(d["total"]), human(d["used"]), human(d["free"]), pct)
        if bar_w:
            line += "  " + _bar(pct / 100.0, bar_w, st, uni)
        out.write(line + "\n")
    out.write("\n" + st.dim("  Scan one with: disklens scan <path>") + "\n")
    return 0


def cmd_rules(a, st, out, uni):
    if a.path:
        info = describe(a.path)
        if a.json:
            return _emit(a, info, out)
        out.write(st.bold(info["path"]) + "\n")
        out.write("  level   %s\n" % st.level(info["level"], info["level"]))
        out.write("  rule    %s\n" % info["rule"])
        out.write("  why     %s\n" % info["reason"])
        return 0

    if a.json:
        payload = {"version": __version__,
                   "rules": [{"id": r.id, "level": r.level, "pattern": r.pattern, "why": r.why} for r in RULES],
                   "levels": list(LEVELS)}
        return _emit(a, payload, out)

    out.write(st.bold("Safety labels") + st.dim(sep() + "first match wins, checked in this order") + "\n\n")
    pattern_w = max(20, min(58, terminal_width() - 40))
    for rule in RULES:
        out.write("  %s  %-22s  %s\n" % (st.badge(rule.level), rule.id,
                                          st.dim(fit(rule.pattern, pattern_w))))
    out.write("\n" + st.dim("  Name fallbacks (only when no path rule matched): a folder called cache,\n"
                           "  logs or temp is safe inside a standard cache location, caution elsewhere.\n") + "\n")
    out.write(st.dim("  Check one path with: disklens rules <path>") + "\n")
    return 0


def cmd_web(a, st, out, uni):
    from .web.server import serve

    return serve(port=a.port, open_browser=not a.no_browser)


# --------------------------------------------------------------------------- parser
def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                        help="machine-readable JSON on stdout")
    common.add_argument("--no-color", action="store_true", default=argparse.SUPPRESS,
                        help="disable ANSI colours")
    common.add_argument("--no-progress", action="store_true", default=argparse.SUPPRESS,
                        help="hide the live progress line")

    filters = argparse.ArgumentParser(add_help=False)
    filters.add_argument("--top", type=int, default=argparse.SUPPRESS, metavar="N",
                         help="show at most N entries (default 20)")
    filters.add_argument("--min-size", default=argparse.SUPPRESS, metavar="SIZE",
                         help="hide entries smaller than SIZE, e.g. 100M")

    ap = argparse.ArgumentParser(
        prog="disklens",
        parents=[common, filters],
        description="See where your disk space goes, and what is safe to clean. Read-only.",
        epilog="Examples:\n"
               "  disklens                          scan your home folder\n"
               "  disklens scan C:\\ --depth 2       two levels deep on a drive\n"
               "  disklens reclaim                  cache, temp and logs you can clear\n"
               "  disklens apps                     one row per app\n"
               "  disklens scan . --json            feed a script\n"
               "  disklens web                      browser dashboard on localhost\n",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-V", "--version", action="version", version="disklens " + __version__)

    sub = ap.add_subparsers(dest="cmd", metavar="COMMAND")

    p = sub.add_parser("scan", parents=[common, filters], help="what takes space in a folder")
    p.add_argument("path", nargs="?", default=None, help="folder to scan (default: your home folder)")
    p.add_argument("-d", "--depth", type=int, default=1, metavar="N",
                   help="levels to descend; 0 = total only (default 1)")
    p.add_argument("--dirs-only", action="store_true", help="hide files, show folders only")
    p.add_argument("--sort", choices=("size", "name"), default="size", help="sort order (default size)")
    p.add_argument("--level", choices=LEVELS, help="only show entries with this label")
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("apps", parents=[common, filters], help="total size per app")
    p.add_argument("--level", choices=LEVELS, help="only show apps with this label")
    p.set_defaults(func=cmd_apps)

    p = sub.add_parser("reclaim", aliases=["safe"], parents=[common, filters],
                       help="cache, temp and log folders you can clear")
    p.add_argument("--level", choices=LEVELS, help="only show entries with this label")
    p.set_defaults(func=cmd_reclaim)

    p = sub.add_parser("drives", parents=[common], help="drives and free space")
    p.set_defaults(func=cmd_drives)

    p = sub.add_parser("rules", parents=[common], help="explain the safety labels")
    p.add_argument("path", nargs="?", default=None, help="check one path")
    p.set_defaults(func=cmd_rules)

    p = sub.add_parser("web", parents=[common], help="browser dashboard (localhost only)")
    p.add_argument("--port", type=int, default=0, help="port to use (default: pick a free one)")
    p.add_argument("--no-browser", action="store_true", help="do not open a browser")
    p.set_defaults(func=cmd_web)

    return ap


def _defaults(a):
    for name, value in (("json", False), ("no_color", False), ("no_progress", False),
                        ("top", 20), ("min_size", None)):
        if not hasattr(a, name):
            setattr(a, name, value)
    if a.cmd is None:  # bare `disklens` scans the home folder
        a.func = cmd_scan
        a.path = None
        a.depth = 1
        a.dirs_only = False
        a.sort = "size"
        a.level = None
    return a


def _fail(message):
    sys.stderr.write("disklens: %s\n" % message)
    return 1


def _enable_windows_ansi():
    if os.name != "nt":
        return True
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(kernel32.SetConsoleMode(handle, mode.value | 0x0004))
    except Exception:
        return False


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except Exception:
            pass

    args = _defaults(build_parser().parse_args(argv))

    colour = (not args.no_color and sys.stdout.isatty()
              and os.environ.get("NO_COLOR") is None and os.environ.get("TERM") != "dumb")
    st = Style(colour and _enable_windows_ansi())
    uni = supports_unicode(sys.stdout)
    set_unicode(uni)

    try:
        signal.signal(signal.SIGINT, _on_sigint)
    except (ValueError, AttributeError):
        pass

    try:
        return args.func(args, st, sys.stdout, uni) or 0
    except KeyboardInterrupt:
        sys.stderr.write("\nStopped. Nothing was changed.\n")
        return 130
    except BrokenPipeError:
        try:
            sys.stdout.close()
        except Exception:
            pass
        return 0


if __name__ == "__main__":
    sys.exit(main())
