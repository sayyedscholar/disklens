"""Filesystem scanning.

Everything here is read-only: it opens directories, stats entries and sums
sizes. Nothing is deleted, moved, written or sent anywhere.
"""

import os
import shutil
import stat
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor

from .rules import KEEP, PRUNE, RANK, REVIEW, SAFE, classify

WIN = os.name == "nt"
MAC = sys.platform == "darwin"
HOME = os.path.expanduser("~")

#: Windows attributes for cloud-only files that are not really on this disk.
OFFLINE_MASK = 0x1000 | 0x400000 | 0x40000  # offline, recall-on-data-access, recall-on-open
REPARSE = 0x400

WORKERS = 8


# --------------------------------------------------------------------------- helpers
class Scanner:
    """Counters shared by a scan, so a UI can show progress."""

    def __init__(self):
        self.files = 0
        self.errors = 0
        self.current = ""
        self.error = ""
        self.cancelled = False
        self.units_total = 0
        self.units_done = 0
        self._lock = threading.Lock()

    def count_file(self):
        with self._lock:
            self.files += 1

    def count_error(self):
        with self._lock:
            self.errors += 1


def is_link_path(path):
    """True for symlinks and Windows junctions (never followed, never counted)."""
    try:
        st = os.lstat(path)
    except OSError:
        return True
    if stat.S_ISLNK(st.st_mode):
        return True
    if WIN:
        return bool(getattr(st, "st_file_attributes", 0) & REPARSE)
    return False


def is_link_entry(entry):
    try:
        if entry.is_symlink():
            return True
        if WIN:
            return bool(entry.stat(follow_symlinks=False).st_file_attributes & REPARSE)
    except OSError:
        return True
    return False


def disk_usage(path):
    """Return {total, used, free} or None if the path cannot be queried."""
    try:
        u = shutil.disk_usage(path)
    except OSError:
        return None
    if not u.total:
        return None
    return {"total": u.total, "used": u.used, "free": u.free}


def size_of(path, sc):
    """Total bytes of regular files under path, without following links."""
    total = 0
    stack = [path]
    while stack and not sc.cancelled:
        d = stack.pop()
        sc.current = d
        try:
            with os.scandir(d) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            if not is_link_entry(e):
                                stack.append(e.path)
                        elif e.is_file(follow_symlinks=False):
                            st = e.stat(follow_symlinks=False)
                            if WIN and getattr(st, "st_file_attributes", 0) & OFFLINE_MASK:
                                continue  # cloud placeholder, not on this disk
                            total += st.st_size
                            sc.count_file()
                    except OSError:
                        sc.count_error()
        except OSError:
            sc.count_error()
    return total


def _children(path, sc, include_files=True):
    """List (name, path, is_dir) for the direct children of path."""
    out = []
    try:
        with os.scandir(path) as it:
            for e in it:
                try:
                    is_dir = e.is_dir(follow_symlinks=False)
                except OSError:
                    sc.count_error()
                    continue
                if not is_dir and not include_files:
                    continue
                out.append((e.name, e.path, is_dir))
    except OSError as ex:
        sc.count_error()
        sc.error = str(ex)
    return out


def _file_size(path, sc):
    try:
        st = os.stat(path, follow_symlinks=False)
        if WIN and getattr(st, "st_file_attributes", 0) & OFFLINE_MASK:
            return 0
        sc.count_file()
        return st.st_size
    except OSError:
        sc.count_error()
        return 0


def node(name, path, size, is_dir, level=None, reason=None):
    """Build one result row. The label is filled in from the path if omitted."""
    if level is None:
        level, reason = classify(path)
    return {"name": name, "path": path, "size": size, "dir": bool(is_dir),
            "level": level, "reason": reason}


_node = node


# --------------------------------------------------------------------------- drives
def _win_volume_label(root):
    try:
        import ctypes

        name = ctypes.create_unicode_buffer(261)
        fs = ctypes.create_unicode_buffer(261)
        ok = ctypes.windll.kernel32.GetVolumeInformationW(
            ctypes.c_wchar_p(root), name, 261, None, None, None, fs, 261)
        return (name.value, fs.value) if ok else ("", "")
    except Exception:
        return "", ""


def list_drives():
    """Every mounted volume with its size, label and filesystem."""
    paths = []
    if WIN:
        for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            root = letter + ":\\"
            if os.path.isdir(root):
                paths.append(root)
    elif MAC:
        paths.append("/")
        if os.path.isdir("/Volumes"):
            try:
                paths += [os.path.join("/Volumes", v) for v in sorted(os.listdir("/Volumes"))]
            except OSError:
                pass
    else:
        paths.append("/")
        ok_fs = {"ext2", "ext3", "ext4", "btrfs", "xfs", "ntfs", "ntfs3", "vfat", "exfat",
                 "fuseblk", "zfs", "f2fs", "bcachefs", "apfs"}
        try:
            with open("/proc/mounts", encoding="utf-8", errors="replace") as f:
                for line in f:
                    parts = line.split()
                    if len(parts) < 3:
                        continue
                    mount, fstype = parts[1].replace("\\040", " "), parts[2]
                    if fstype in ok_fs and mount not in paths and not mount.startswith(("/boot", "/snap", "/var/lib")):
                        paths.append(mount)
        except OSError:
            pass

    out = []
    for path in dict.fromkeys(paths):
        usage = disk_usage(path)
        if not usage:
            continue
        label, fstype = ("", "")
        if WIN:
            label, fstype = _win_volume_label(path)
        if not label:
            label = path.rstrip("\\/") or path
        item = {"path": path, "label": label, "fstype": fstype}
        item.update(usage)
        out.append(item)
    return out


# --------------------------------------------------------------------------- roots
def app_roots():
    """Directories that hold per-app data and installed software."""
    if WIN:
        cand = [os.environ.get("LOCALAPPDATA"), os.environ.get("APPDATA"),
                os.environ.get("PROGRAMDATA"), os.environ.get("ProgramFiles"),
                os.environ.get("ProgramFiles(x86)")]
    elif MAC:
        cand = [HOME + "/Library/Application Support", HOME + "/Library/Caches",
                HOME + "/Library/Containers", "/Applications"]
    else:
        cand = [HOME + "/.cache", HOME + "/.config", HOME + "/.local/share", "/opt"]
    return [p for p in dict.fromkeys(cand) if p and os.path.isdir(p)]


def reclaim_roots():
    """Where to hunt for caches, temp files and logs."""
    tops = [HOME, tempfile.gettempdir()]
    if WIN:
        system_root = os.environ.get("SystemRoot", "C:\\Windows")
        tops += [os.environ.get("PROGRAMDATA", ""), os.path.join(system_root, "Temp")]
    else:
        tops += ["/tmp", "/var/tmp", "/var/cache"]
    tops = [os.path.realpath(t) for t in tops if t and os.path.isdir(t)]
    # Drop roots that are inside another root, so nothing is counted twice.
    unique = list(dict.fromkeys(tops))
    return [t for t in unique
            if not any(o != t and t.lower().startswith(o.lower().rstrip("\\/") + os.sep) for o in unique)]


def quick_roots():
    """Shortcut buttons for the web UI."""
    out = [("Home", HOME), ("Temp", tempfile.gettempdir())]
    for root in app_roots():
        out.append((os.path.basename(root) or root, root))
    for drive in list_drives():
        out.append((drive["label"], drive["path"]))
    seen, result = set(), []
    for label, path in out:
        if path and path not in seen:
            seen.add(path)
            result.append({"label": label, "path": path})
    return result


# --------------------------------------------------------------------------- scans
def _measure(kid, sc, depth, min_size, include_files, top, sort, parallel):
    name, path, is_dir = kid
    link = is_link_path(path)
    if link:
        size = 0
    elif is_dir:
        size = size_of(path, sc)
    else:
        size = _file_size(path, sc)

    level, reason = classify(path)
    if link:
        level, reason = REVIEW, "Link or junction. Not followed, not counted."
    node = _node(name, path, size, is_dir, level, reason)
    if is_dir and not link and depth > 1 and level != KEEP:
        node["children"] = scan_dir(path, sc, depth - 1, min_size, include_files, top, sort, parallel=False)
    return node


def scan_dir(path, sc, depth=1, min_size=0, include_files=True, top=None, sort="size", parallel=True):
    """Children of path with their total sizes, optionally nested `depth` levels.

    Returns a list of dicts: name, path, size, dir, level, reason, children.
    """
    kids = _children(path, sc, include_files)
    if depth <= 0:
        kids = []

    if parallel:
        sc.units_total = len(kids)

    def unit(kid):
        node = _measure(kid, sc, depth, min_size, include_files, top, sort, parallel)
        if parallel:
            sc.units_done += 1
        return node

    if parallel and len(kids) > 1:
        with ThreadPoolExecutor(max_workers=min(WORKERS, len(kids))) as ex:
            nodes = list(ex.map(unit, kids))
    else:
        nodes = [unit(kid) for kid in kids]

    nodes = [n for n in nodes if n["size"] >= min_size]
    if sort == "name":
        nodes.sort(key=lambda n: (not n["dir"], n["name"].lower()))
    else:
        nodes.sort(key=lambda n: (-n["size"], n["name"].lower()))
    if top:
        nodes = nodes[:top]
    return nodes


def _walk_safe(top, sc, min_size):
    found = []
    stack = [top]
    while stack and not sc.cancelled:
        d = stack.pop()
        sc.current = d
        try:
            with os.scandir(d) as it:
                for e in it:
                    try:
                        if not e.is_dir(follow_symlinks=False) or is_link_entry(e):
                            continue
                    except OSError:
                        continue
                    level, reason = classify(e.path)
                    if level == SAFE:
                        size = size_of(e.path, sc)
                        if size >= min_size:
                            found.append(_node(e.name, e.path, size, True, level, reason))
                    elif level == KEEP or e.name.lower() in PRUNE:
                        continue
                    else:
                        stack.append(e.path)
        except OSError:
            sc.count_error()
    return found


def find_reclaimable(roots, sc, min_size=0):
    """Cache, temp and log folders under `roots`. Never descends into one it found."""
    unique = list(dict.fromkeys(os.path.realpath(r) for r in roots if r and os.path.isdir(r)))
    unique = [t for t in unique
              if not any(o != t and t.lower().startswith(o.lower().rstrip("\\/") + os.sep) for o in unique)]

    found, work = [], []
    for top in unique:
        level, reason = classify(top)
        if level == SAFE:
            found.append(_node(os.path.basename(top) or top, top, size_of(top, sc), True, level, reason))
            continue
        for name, path, is_dir in _children(top, sc, include_files=False):
            if not is_dir:
                continue
            level, reason = classify(path)
            if level == SAFE:
                found.append(_node(name, path, size_of(path, sc), True, level, reason))
            elif level != KEEP and name.lower() not in PRUNE:
                work.append(path)

    sc.units_total = len(work)

    def unit(path):
        found.extend(_walk_safe(path, sc, min_size))
        sc.units_done += 1

    if work:
        with ThreadPoolExecutor(max_workers=min(WORKERS, len(work))) as ex:
            list(ex.map(unit, work))
    found.sort(key=lambda n: -n["size"])
    return found


def app_totals(sc):
    """One row per app, summed across every app-data and install location."""
    kids = []
    for root in app_roots():
        kids += [k for k in _children(root, sc, include_files=False) if k[2]]
    sc.units_total = len(kids)

    def measure(kid):
        name, path, _ = kid
        size = size_of(path, sc)
        level, reason = classify(path)
        sc.units_done += 1
        return name, path, size, level, reason

    if kids:
        with ThreadPoolExecutor(max_workers=min(WORKERS, len(kids))) as ex:
            measured = list(ex.map(measure, kids))
    else:
        measured = []

    groups = {}
    for name, path, size, level, reason in measured:
        key = name.lower()
        group = groups.get(key)
        if group is None:
            group = groups[key] = {"name": name, "path": path, "size": 0, "dir": True,
                                   "level": SAFE, "parts": []}
        group["size"] += size
        group["parts"].append(_node(name, path, size, True, level, reason))
        if RANK[level] > RANK[group["level"]]:
            group["level"] = level

    for group in groups.values():
        group["parts"].sort(key=lambda p: -p["size"])
        count = len(group["parts"])
        group["reason"] = "%d location%s" % (count, "" if count == 1 else "s")
        group["path"] = group["parts"][0]["path"]
    return sorted(groups.values(), key=lambda g: -g["size"])


def tree_walk(items, depth=0):
    """Yield (item, depth) for an item list, children after their parent."""
    for item in items:
        yield item, depth
        for child, child_depth in tree_walk(item.get("children") or [], depth + 1):
            yield child, child_depth


__all__ = [
    "HOME", "WIN", "MAC", "Scanner", "app_totals", "app_roots", "disk_usage",
    "find_reclaimable", "is_link_entry", "is_link_path", "list_drives", "node",
    "quick_roots", "reclaim_roots", "scan_dir", "size_of", "tree_walk",
]
