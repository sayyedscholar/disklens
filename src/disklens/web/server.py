"""Optional local web dashboard.

Binds 127.0.0.1 only and every request must carry a random token, so nothing
leaves the machine and nothing on your network can reach it.
"""

import json
import os
import secrets
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .. import __version__
from .. import scan as S
from .. import trash as T
from ..rules import SAFE

MAX_ROWS = 400

TOKEN = secrets.token_urlsafe(16)
JOBS = {}
CURRENT = {}
ALLOWED_HOSTS = set()

_HERE = os.path.dirname(os.path.abspath(__file__))


def _load_page():
    with open(os.path.join(_HERE, "page.html"), encoding="utf-8") as handle:
        return handle.read()


PAGE = _load_page()


class Job:
    """One scan running in a background thread."""

    def __init__(self, mode, path, include_files=False):
        self.id = secrets.token_hex(6)
        self.mode = mode
        self.path = path
        self.include_files = include_files
        self.sc = S.Scanner()
        self.items = []
        self.done = False
        self.t0 = time.time()

    def run(self):
        try:
            if self.mode in ("folders", "expand"):
                self.items = S.scan_dir(self.path, self.sc, depth=1,
                                        include_files=self.include_files, top=None)
            elif self.mode == "apps":
                self.items = S.app_totals(self.sc)
            else:
                self.items = S.find_reclaimable(S.reclaim_roots(), self.sc)
        except Exception as ex:  # never let a scan kill the server
            self.sc.error = str(ex)
        finally:
            self.done = True


def snapshot(job):
    items = sorted(job.items, key=lambda i: -i["size"])
    total = sum(i["size"] for i in items)
    safe_total = sum(i["size"] for i in items if i["level"] == SAFE)
    out = {
        "done": job.done,
        "files": job.sc.files,
        "errors": job.sc.errors,
        "current": job.sc.current,
        "error": job.sc.error,
        "items": items[:MAX_ROWS],
        "more": max(0, len(items) - MAX_ROWS),
        "total": total,
        "safe_total": safe_total,
        "units_total": job.sc.units_total,
        "units_done": job.sc.units_done,
        "cancelled": job.sc.cancelled,
        "elapsed": round(time.time() - job.t0, 1),
        "mode": job.mode,
    }
    if job.mode == "folders":
        trimmed = job.path.rstrip("\\/")
        parent = os.path.dirname(trimmed) if trimmed else ""
        out["parent"] = parent if parent and parent != job.path else ""
        out["disk"] = S.disk_usage(job.path)
    return out


# --------------------------------------------------------------------------- reveal
def _win_foreground_unlock():
    """Windows blocks background processes from raising windows. An Alt tap lifts that."""
    try:
        import ctypes

        user32 = ctypes.windll.user32
        user32.keybd_event(0x12, 0, 0, 0)
        user32.keybd_event(0x12, 0, 2, 0)
        user32.AllowSetForegroundWindow(0xFFFFFFFF)  # ASFW_ANY
    except Exception:
        pass


def reveal(path):
    """Open the OS file manager with this path selected."""
    path = os.path.normpath(os.path.realpath(path))
    if not os.path.exists(path):
        return False
    try:
        if os.name == "nt":
            import ctypes

            _win_foreground_unlock()
            rc = ctypes.windll.shell32.ShellExecuteW(
                None, "open", "explorer.exe", '/select,"%s"' % path, None, 1)
            return rc > 32
        if S.MAC:
            import subprocess

            subprocess.Popen(["open", "-R", path])
        else:
            import subprocess

            subprocess.Popen(["xdg-open", path if os.path.isdir(path) else os.path.dirname(path)])
        return True
    except Exception:
        return False


# --------------------------------------------------------------------------- server
class Handler(BaseHTTPRequestHandler):
    server_version = "DiskLens/" + __version__

    def log_message(self, *args):
        pass

    def _authed(self):
        if self.headers.get("Host", "") not in ALLOWED_HOSTS:
            return False
        return parse_qs(urlparse(self.path).query).get("t", [""])[0] == TOKEN

    def _send(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body)
        body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; style-src 'unsafe-inline'; "
                         "script-src 'unsafe-inline'; img-src data:; connect-src 'self'; "
                         "base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        try:
            length = int(self.headers.get("Content-Length", "0") or 0)
        except ValueError:
            length = 0
        if length < 0 or length > 1_000_000:
            return {}
        try:
            return json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            return {}

    def do_GET(self):
        if not self._authed():
            return self._send(403, {"error": "forbidden"})
        url = urlparse(self.path)
        query = parse_qs(url.query)
        if url.path == "/":
            return self._send(200, PAGE, "text/html")
        if url.path == "/api/info":
            return self._send(200, {"version": __version__, "os": sys.platform,
                                    "home": S.HOME, "roots": S.quick_roots(), "drives": S.list_drives()})
        if url.path == "/api/drives":
            return self._send(200, S.list_drives())
        if url.path == "/api/job":
            job = JOBS.get(query.get("id", [""])[0])
            return self._send(200, snapshot(job) if job else {"error": "no such job"})
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._authed():
            return self._send(403, {"error": "forbidden"})
        url, body = urlparse(self.path), self._body()

        if url.path == "/api/start":
            mode = body.get("mode", "folders")
            if mode not in ("folders", "apps", "safe"):
                return self._send(400, {"error": "bad mode"})
            path = os.path.abspath(os.path.expanduser(body.get("path") or S.HOME))
            if mode == "folders" and not os.path.isdir(path):
                return self._send(400, {"error": "Not a folder: " + path})
            previous = CURRENT.get(mode)
            if previous:  # replace only the previous scan of the same tab
                previous.sc.cancelled = True
                JOBS.pop(previous.id, None)
            job = Job(mode, path, bool(body.get("files")))
            JOBS[job.id] = CURRENT[mode] = job
            threading.Thread(target=job.run, daemon=True).start()
            return self._send(200, {"id": job.id})

        if url.path == "/api/cancel":
            job = JOBS.get(body.get("id", ""))
            if job:
                job.sc.cancelled = True
            return self._send(200, {"ok": bool(job)})

        if url.path == "/api/expand":
            path = os.path.abspath(os.path.expanduser(body.get("path") or ""))
            if not os.path.isdir(path):
                return self._send(400, {"error": "Not a folder: " + path})
            if S.is_link_path(path):
                return self._send(400, {"error": "That is a link. DiskLens does not follow links."})
            job = Job("expand", path, bool(body.get("files")))
            JOBS[job.id] = job
            threading.Thread(target=job.run, daemon=True).start()
            return self._send(200, {"id": job.id})

        if url.path == "/api/reveal":
            return self._send(200, {"ok": reveal(body.get("path", ""))})

        if url.path == "/api/trash":
            paths = body.get("paths")
            if not isinstance(paths, list) or not paths:
                return self._send(400, {"error": "no paths given"})
            try:
                result = T.trash_many(paths)
            except ValueError as ex:
                return self._send(400, {"error": str(ex)})
            return self._send(200, result)

        self._send(404, {"error": "not found"})


def serve(port=0, open_browser=True, host="127.0.0.1"):
    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    port = server.server_address[1]
    ALLOWED_HOSTS.update({"127.0.0.1:%d" % port, "localhost:%d" % port})
    url = "http://127.0.0.1:%d/?t=%s" % (port, TOKEN)
    print("DiskLens %s web dashboard (localhost only)." % __version__, flush=True)
    print("Ctrl+C to stop.\n" + url, flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
