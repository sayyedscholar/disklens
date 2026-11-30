"""Move folders to the operating system's trash.

Scanning is read-only. This module exists only for the explicit "Trash"
button in the web view, and it never deletes anything outright: Windows uses
the Recycle Bin, macOS uses the Trash, Linux uses the freedesktop trash.
Everything can be restored from there.

The guards in `why_not` are the real safety net. The browser only offers the
button on `safe` rows, but the server re-checks every path on its own.
"""

import ctypes
import os
import shutil
import subprocess
import threading
import urllib.parse
from datetime import datetime

from .rules import SAFE, classify
from .scan import HOME, MAC, Scanner, is_link_path, size_of

#: One batch at a time, so two clicks cannot race on the same folder.
LOCK = threading.Lock()

#: SHFileOperationW is happiest below MAX_PATH.
WIN_MAX_PATH = 250

MAX_BATCH = 100


def _key(path):
    return os.path.normcase(os.path.normpath(path))


def _is_root(path):
    drive, tail = os.path.splitdrive(path)
    return tail in ("", os.sep, "/", "\\")


def _is_ancestor(parent, child):
    parent, child = _key(parent).rstrip("\\/"), _key(child).rstrip("\\/")
    return child.startswith(parent + os.sep) and child != parent


def why_not(path, home=None):
    """Return a human reason this path must not be trashed, or None if it may be."""
    if not isinstance(path, str) or not path.strip():
        return "No path given."
    if not os.path.isabs(path):
        return "Not an absolute path."
    if "\0" in path:
        return "Invalid path."

    p = os.path.normpath(path)
    home = os.path.normpath(home or HOME)

    if os.name == "nt" and p.startswith("\\\\"):
        return "Network paths are deleted outright on Windows, so they are refused."
    if not os.path.lexists(p):
        return "Already gone."
    if is_link_path(p):
        return "Links and junctions are never touched."
    if _is_root(p):
        return "That is a drive root."
    if _key(p) == _key(home):
        return "That is your home folder."
    if _is_ancestor(p, home):
        return "That folder contains your home folder."
    if os.name == "nt" and len(p) > WIN_MAX_PATH:
        return "Path is too long for the Windows Recycle Bin."

    level, reason = classify(p)
    if level != SAFE:
        return "Labelled %s: %s Only folders labelled safe are moved to trash." % (level, reason)
    return None


# --------------------------------------------------------------------------- backends
def _win_recycle(paths):
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("wFunc", wintypes.UINT),
            ("pFrom", wintypes.LPCWSTR),
            ("pTo", wintypes.LPCWSTR),
            ("fFlags", ctypes.c_ushort),
            ("fAnyOperationsAborted", wintypes.BOOL),
            ("hNameMappings", ctypes.c_void_p),
            ("lpszProgressTitle", wintypes.LPCWSTR),
        ]

    FO_DELETE = 3
    FOF_SILENT = 0x0004
    FOF_NOCONFIRMATION = 0x0010
    FOF_ALLOWUNDO = 0x0040
    FOF_NOCONFIRMMKDIR = 0x0200
    FOF_NOERRORUI = 0x0400

    op = SHFILEOPSTRUCTW()
    op.hwnd = None
    op.wFunc = FO_DELETE
    op.pFrom = "\0".join(os.path.normpath(p) for p in paths) + "\0\0"
    op.pTo = None
    op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI | FOF_NOCONFIRMMKDIR
    op.fAnyOperationsAborted = False
    op.hNameMappings = None
    op.lpszProgressTitle = None

    rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if rc != 0:
        raise OSError("the Recycle Bin refused the request (code %d)" % rc)
    if op.fAnyOperationsAborted:
        raise OSError("the operation was cancelled")


_MAC_SCRIPT = """on run argv
  set theItems to {}
  repeat with p in argv
    set end of theItems to (POSIX file (contents of p) as alias)
  end repeat
  tell application "Finder" to delete theItems
end run"""


def _mac_trash(paths):
    try:
        done = subprocess.run(["osascript", "-e", _MAC_SCRIPT] + paths,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError as ex:
        raise OSError("osascript is unavailable: %s" % ex)
    if done.returncode != 0:
        message = done.stderr.decode("utf-8", "replace").strip()
        raise OSError(message or "the Finder refused the request")


def _freedesktop_trash(paths):
    base = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    root = os.path.join(base, "Trash")
    files_dir, info_dir = os.path.join(root, "files"), os.path.join(root, "info")
    os.makedirs(files_dir, exist_ok=True)
    os.makedirs(info_dir, exist_ok=True)

    stamp = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    for path in paths:
        name = os.path.basename(path.rstrip("\\/")) or "item"
        target = os.path.join(files_dir, name)
        counter = 1
        while os.path.lexists(target):
            target = os.path.join(files_dir, "%s.%d" % (name, counter))
            counter += 1

        info = os.path.join(info_dir, os.path.basename(target) + ".trashinfo")
        with open(info, "w", encoding="utf-8") as handle:
            handle.write("[Trash Info]\nPath=%s\nDeletionDate=%s\n"
                         % (urllib.parse.quote(path, safe="/"), stamp))

        try:
            os.rename(path, target)
        except OSError:
            shutil.move(path, target)


def _linux_trash(paths):
    gio = shutil.which("gio")
    if gio:
        done = subprocess.run([gio, "trash"] + paths,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if done.returncode == 0:
            return
        message = done.stderr.decode("utf-8", "replace").strip()
        raise OSError(message or "gio trash failed")
    _freedesktop_trash(paths)


def _send(paths):
    if os.name == "nt":
        _win_recycle(paths)
    elif MAC:
        _mac_trash(paths)
    else:
        _linux_trash(paths)


# --------------------------------------------------------------------------- public
def trash_many(paths, home=None):
    """Move paths to the OS trash. Returns {moved, skipped, freed}.

    Every path is re-checked here, so a stale or hostile request cannot move
    something the rules call `keep`, `review` or `caution`.
    """
    if not isinstance(paths, list):
        raise ValueError("paths must be a list")
    result = {"moved": [], "skipped": [], "freed": 0}
    if not paths:
        return result
    if len(paths) > MAX_BATCH:
        raise ValueError("at most %d folders at a time" % MAX_BATCH)

    with LOCK:
        ready, seen = [], set()
        for raw in paths:
            try:
                reason = why_not(raw, home)
            except Exception as ex:  # a broken path must not break the batch
                reason = "Could not check: %s" % ex
            if reason:
                result["skipped"].append({"path": str(raw), "why": reason})
                continue
            key = _key(raw)
            if key in seen:
                continue
            seen.add(key)
            ready.append(os.path.normpath(raw))

        if not ready:
            return result

        sizes = {p: size_of(p, Scanner()) for p in ready}
        try:
            _send(ready)
        except OSError as ex:
            failure = str(ex)
        else:
            failure = ""

        for p in ready:
            if os.path.lexists(p):
                result["skipped"].append({"path": p, "why": failure or "still on disk"})
                continue
            result["moved"].append({"path": p, "size": sizes[p]})
            result["freed"] += sizes[p]
            print("trashed: %s" % p, flush=True)

    return result
