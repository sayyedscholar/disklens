"""Safety labels for paths.

A label comes from the path string alone: folder names and locations. Nothing
is opened, executed or uploaded. Labels are advice, not proof - a folder named
"cache" inside your own project can still hold your data.
"""

import re

SAFE = "safe"
CAUTION = "caution"
REVIEW = "review"
KEEP = "keep"

#: How alarming a label is. Used to merge labels of several folders.
RANK = {SAFE: 0, CAUTION: 1, REVIEW: 2, KEEP: 3}

LEVELS = (SAFE, CAUTION, REVIEW, KEEP)


#: Folder names that are caches only when they sit in a cache location.
CACHE_NAMES = frozenset({
    "cache", "caches", "cache2", "cache_data", "code cache", "gpucache", "shadercache",
    "grshadercache", "graphitedawncache", "dawncache", "dawnwebgpucache", "webcache",
    "cachestorage", "component_crx_cache", "startupcache", "service worker",
})

#: Where a folder named "cache" really is a cache.
CACHE_CONTEXT = (
    "/appdata/local", "/appdata/roaming", "/library/caches", "/.cache",
    "/var/cache", "/tmp", "/temp", "/local/share", "/programdata",
)

_CACHE_ALT = "|".join(sorted((re.escape(n) for n in CACHE_NAMES), key=len, reverse=True))
_CACHE_CONTEXT_RE = (r"(?:/appdata/(?:local|roaming)|/library/(?:caches|application support)"
                     r"|/\.cache|/var/cache|/local/share|/programdata|^/(?:tmp|temp)|^[a-z]:/temp)")


class Rule:
    """One ordered path rule. The first rule that matches wins."""

    __slots__ = ("id", "level", "why", "pattern", "_rx")

    def __init__(self, id, level, pattern, why):
        self.id = id
        self.level = level
        self.why = why
        self.pattern = pattern
        self._rx = re.compile(pattern)

    def match(self, path):
        return self._rx.search(path)

    def __repr__(self):
        return "Rule(id=%r, level=%r)" % (self.id, self.level)


#: Ordered path rules. Patterns run against a lowercased path with "/" separators.
_RAW = [
    # ---------------------------------------------------------------- your data
    ("personal", KEEP,
     r"^(?:[a-z]:)?/(?:users|home)/[^/]+/(?:documents|desktop|downloads?|pictures|photos|videos|movies|music|public)(?:/[^/]+)?$",
     "Your personal files. Never bulk-clean."),
    ("cloud-sync", KEEP,
     r"/(?:onedrive[^/]*|dropbox|google ?drive|icloud ?drive|nextcloud|pcloud|box sync|mega sync)(?:/|$)",
     "Synced cloud folder: deleting here deletes it everywhere."),
    ("credentials", KEEP,
     r"/(?:\.ssh|\.gnupg|\.aws|\.kube|\.password-store|keychains?|\.netrc|\.git-credentials|\.docker/config\.json)(?:/|$)",
     "Keys, tokens and credentials."),
    ("icloud-docs", KEEP,
     r"/library/mobile documents(?:/|$)",
     "iCloud Drive data."),
    ("cache-name", SAFE,
     _CACHE_CONTEXT_RE + r"(?:/.*)?/(?:" + _CACHE_ALT + r")(?:/|$)",
     "Cache. Rebuilt automatically."),
    ("browser-profile", KEEP,
     r"/(?:google/chrome|chromium|microsoft/edge|brave-software|vivaldi|opera software|mozilla/firefox)/.*"
     r"(?:user data|profiles?|default|bookmarks|login data|cookies|history|sessions)(?:/|$)",
     "Browser profile: logins, bookmarks, history. Clear cache in browser settings."),
    ("mail-store", KEEP,
     r"/(?:thunderbird|outlook|mail|\.eml|maildir|\.pst|\.ost)(?:/|$)",
     "Mail. Archive or move it, never bulk-delete."),

    # ------------------------------------------------------- junk you can delete
    ("trash", SAFE,
     r"/(?:\$recycle\.bin|\.trash(?:-\d+)?|\.local/share/trash)(?:/|$)",
     "Trash. Empty it to reclaim the space."),
    ("temp-user", SAFE,
     r"/appdata/local/temp(?:/|$)",
     "Temp files. Running apps may lock some of them."),
    ("temp-system", SAFE,
     r"^(?:[a-z]:)?/(?:windows/temp|tmp|var/tmp)(?:/|$)",
     "Temp files. Running apps may lock some of them."),
    ("update-cache", SAFE,
     r"/softwaredistribution/(?:download|deliveryoptimization)(?:/|$)",
     "Windows Update / Delivery Optimization cache."),
    ("crash-dumps", SAFE,
     r"/(?:crashdumps|crashpad|crash reports|appdata/local/microsoft/windows/wer)(?:/|$)",
     "Crash dumps and error reports."),
    ("mac-caches", SAFE,
     r"^(?:[a-z]:)?/users/[^/]+/library/(?:caches|logs)(?:/|$)|^/library/(?:caches|logs)(?:/|$)",
     "macOS caches and logs. Rebuilt automatically."),
    ("xdg-cache", SAFE,
     r"/\.cache(?:/|$)",
     "User cache. Rebuilt on demand."),
    ("system-cache", SAFE,
     r"^/var/cache(?:/|$)|^/var/log(?:/|$)",
     "System cache and logs. Safe to clear; old logs rarely matter."),
    ("win-prefetch", SAFE,
     r"^[a-z]:/windows/prefetch(?:/|$)",
     "Prefetch data. Rebuilds itself; boot may be briefly slower."),
    ("dev-cache", SAFE,
     r"/(?:__pycache__|\.pytest_cache|\.mypy_cache|\.ruff_cache|\.pytype|\.hypothesis|\.tox|\.nox|"
     r"\.eslintcache|\.stylelintcache|htmlcov)(?:/|$)",
     "Build/test cache. Regenerated on the next run."),
    ("pkg-cache", CAUTION,
     r"/(?:npm-cache|_cacache|yarn/cache|pnpm-store|pip/cache|\.nuget/packages|\.m2/repository|"
     r"\.gradle/caches|\.cargo/registry|\.pub-cache|go/pkg/mod|composer/cache)(?:/|$)",
     "Package cache. Re-downloaded on the next build, which can be slow."),
    ("vm-data", CAUTION,
     r"/(?:virtualbox vms|vmware|parallels|\.vagrant\.d|wsl|docker|containers|libvirt|qemu)(?:/|$)",
     "Virtual machine or container data. Remove it through its manager "
     "(docker system prune, Hyper-V, VirtualBox)."),

    # ------------------------------------------------------- OS protected
    ("win-winsxs", KEEP,
     r"^[a-z]:/windows/winsxs(?:/|$)",
     "Component store. Shrink with: dism /online /cleanup-image /startcomponentcleanup"),
    ("win-installer", CAUTION,
     r"^[a-z]:/windows/installer(?:/|$)",
     "Installer cache. Some apps need it to repair or uninstall."),
    ("win-system", KEEP,
     r"^[a-z]:/windows(?:/|$)",
     "Windows itself. Use Disk Cleanup, not Explorer."),
    ("win-pagefile", KEEP,
     r"^[a-z]:/(?:pagefile|swapfile)\.sys$",
     "Virtual memory. Resize it in System Properties, never delete it."),
    ("win-hibernate", KEEP,
     r"^[a-z]:/hiberfil\.sys$",
     "Hibernate file. Remove with: powercfg /h off (admin)."),
    ("win-protected", KEEP,
     r"^[a-z]:/(?:system volume information|recovery|\$[^/]*)(?:/|$)",
     "Protected by Windows."),
    ("win-old", CAUTION,
     r"^[a-z]:/windows\.old(?:/|$)",
     "Previous Windows install. Remove it through Disk Cleanup."),
    ("mac-system", KEEP,
     r"^/(?:system|usr|bin|sbin|lib|libexec|private/etc|private/var/db|dev|cores)(?:/|$)",
     "macOS system files."),
    ("mac-library", KEEP,
     r"^/library(?:/|$)",
     "System-wide support files."),
    ("linux-system", KEEP,
     r"^/(?:usr|bin|sbin|lib|lib32|lib64|libexec|etc|boot|dev|proc|sys|run|snap)(?:/|$)",
     "OS files."),
    ("linux-varlib", KEEP,
     r"^/var/lib(?:/|$)",
     "System state. Managed by package managers."),

    # ------------------------------------------------------- app and project data
    ("dev-build", CAUTION,
     r"/(?:node_modules|bower_components|vendor|target|\.next|\.nuxt|\.svelte-kit|\.parcel-cache|"
     r"\.turbo|\.angular|dist|build|out|obj)(?:/|$)",
     "Build output or dependencies. Your build tool regenerates it."),
    ("android-sdk", CAUTION,
     r"/(?:android/sdk|android sdk|\.android|appdata/local/android)(?:/|$)",
     "Android SDK and emulators. Manage them in Android Studio, not by hand."),
    ("game-data", CAUTION,
     r"/(?:steamapps|steam/userdata|epic games|riot games|battle\.net)(?:/|$)",
     "Game installs and saves. Uninstall through the launcher."),
    ("installer-cache", CAUTION,
     r"/(?:package cache|chocolatey|scoop/cache)(?:/|$)",
     "Installer cache. Some apps need it to repair or uninstall."),
    ("installed", CAUTION,
     r"^[a-z]:/program files(?: \(x86\))?(?:/|$)|^/opt(?:/|$)|^/applications(?:/|$)",
     "Installed software. Uninstall it properly, never delete by hand."),
    ("app-data", CAUTION,
     r"/(?:appdata/(?:local|roaming)|library/application support|library/containers|"
     r"library/group containers|\.config|\.local/share)/[^/]+(?:/|$)",
     "App settings and local data. Open it and delete only cache subfolders."),
]

RULES = [Rule(*row) for row in _RAW]

LOG_NAMES = frozenset({"log", "logs"})
TEMP_NAMES = frozenset({"temp", "tmp"})

#: Regenerable without any tooling.
SAFE_BUILD_NAMES = frozenset({"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", "htmlcov"})

#: Regenerable, but the rebuild may be slow or need the network.
CAUTION_BUILD_NAMES = frozenset({
    "node_modules", "bower_components", "vendor", "target", "dist", "build", "out", "obj",
    ".next", ".nuxt", ".svelte-kit", ".parcel-cache", ".turbo", ".angular",
    "venv", ".venv", "env", ".tox", ".nox", ".gradle", ".cargo",
})

#: Never descend into these while hunting for reclaimable space.
PRUNE = frozenset({
    "node_modules", ".git", ".venv", "venv", "site-packages", "$recycle.bin",
    ".gradle", ".cargo", ".nuget", ".m2", "dist-packages",
})

DEFAULT = (REVIEW, "Unknown. Open it and inspect. Never auto-labelled safe.")


def normalize(path):
    """Lowercase a path and use "/" everywhere."""
    p = str(path).replace("\\", "/").lower()
    if len(p) > 1:
        p = p.rstrip("/") or "/"
    return p


def _in_cache_context(path):
    return any(ctx in path for ctx in CACHE_CONTEXT) or path.startswith(("/tmp", "/temp", "/var/tmp"))


def _classify_name(name, path):
    if name in CACHE_NAMES:
        if _in_cache_context(path):
            return SAFE, "Cache. Rebuilt automatically."
        return CAUTION, "Named like a cache but outside a standard cache folder. Check before deleting."
    if name in LOG_NAMES:
        if _in_cache_context(path) or path.startswith(("/var/log", "/library/logs")):
            return SAFE, "Logs. Apps recreate them."
        return CAUTION, "Logs. Safe to delete, but they help when debugging."
    if name in TEMP_NAMES:
        return SAFE, "Temp files. Running apps may lock some of them."
    if name in SAFE_BUILD_NAMES:
        return SAFE, "Build cache. Regenerated on the next run."
    if name in CAUTION_BUILD_NAMES:
        return CAUTION, "Build output or dependencies. Your build tool regenerates it."
    return DEFAULT


def _decide(p):
    """Return (level, reason, rule_id) for an already normalised path."""
    for rule in RULES:
        if rule.match(p):
            return rule.level, rule.why, rule.id
    name = p.rsplit("/", 1)[-1]
    level, why = _classify_name(name, p)
    if level == REVIEW and p.count("/") >= 2:
        parent = p.rsplit("/", 2)[-2]
        if parent:
            parent_level, parent_why = _classify_name(parent, p)
            if parent_level != REVIEW:
                return parent_level, parent_why, "name:" + parent
    return level, why, "name:" + name


def classify(path):
    """Return (level, reason) for a path. Cheap: string matching only."""
    level, why, _ = _decide(normalize(path))
    return level, why


def describe(path):
    """Like classify(), plus the rule that decided it."""
    level, why, rule_id = _decide(normalize(path))
    return {"path": str(path), "level": level, "reason": why, "rule": rule_id}
