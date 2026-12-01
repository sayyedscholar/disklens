import json
import os
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from disklens.rules import KEEP, SAFE
from disklens.web import server as W


@pytest.fixture
def web():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), W.Handler)
    port = srv.server_address[1]
    W.ALLOWED_HOSTS.update({"127.0.0.1:%d" % port, "localhost:%d" % port})
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        yield "http://127.0.0.1:%d" % port
    finally:
        srv.shutdown()
        srv.server_close()


def get(base, path):
    sep = "&" if "?" in path else "?"
    with urllib.request.urlopen(base + path + sep + "t=" + W.TOKEN) as response:
        return response.status, response.read().decode("utf-8")


def post(base, path, payload):
    request = urllib.request.Request(
        base + path + "?t=" + W.TOKEN,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request) as response:
        return json.loads(response.read().decode("utf-8"))


def test_page_offers_trash_only_for_safe_rows(web):
    status, body = get(web, "/")
    assert status == 200
    assert "data-x=" in body
    assert "Recycle Bin" in body


def test_page_needs_the_token(web):
    with pytest.raises(urllib.error.HTTPError) as info:
        urllib.request.urlopen(web + "/")
    assert info.value.code == 403


def test_trash_refuses_a_keep_labelled_folder(web, tmp_path, monkeypatch):
    folder = tmp_path / "precious"
    folder.mkdir()
    monkeypatch.setattr(W.T, "classify", lambda p: (KEEP, "test system folder"))

    result = post(web, "/api/trash", {"paths": [str(folder)]})

    assert result["moved"] == []
    assert "keep" in result["skipped"][0]["why"]
    assert folder.exists()


def test_trash_moves_a_safe_folder(web, tmp_path, monkeypatch):
    folder = tmp_path / "cache"
    folder.mkdir()
    (folder / "blob.bin").write_bytes(b"x" * 300)
    graveyard = tmp_path / "graveyard"
    graveyard.mkdir()

    def fake_send(paths):
        for path in paths:
            os.rename(path, graveyard / os.path.basename(path))

    monkeypatch.setattr(W.T, "classify", lambda p: (SAFE, "cache"))
    monkeypatch.setattr(W.T, "_send", fake_send)

    result = post(web, "/api/trash", {"paths": [str(folder)]})

    assert result["freed"] == 300
    assert result["moved"][0]["path"] == str(folder)
    assert not folder.exists()
    assert (graveyard / "cache" / "blob.bin").exists()


def test_trash_rejects_an_empty_list(web):
    with pytest.raises(urllib.error.HTTPError) as info:
        post(web, "/api/trash", {"paths": []})
    assert info.value.code == 400


def wait_for_job(base, job_id, tries=200):
    for _ in range(tries):
        _, body = get(base, "/api/job?id=" + job_id)
        data = json.loads(body)
        if data.get("done") or data.get("error"):
            return data
        time.sleep(0.02)
    raise AssertionError("job did not finish")


def test_expand_lists_one_level_with_sizes(web, tmp_path):
    root = tmp_path / "root"
    (root / "big").mkdir(parents=True)
    (root / "big" / "a.bin").write_bytes(b"x" * 900)
    (root / "small").mkdir()
    (root / "small" / "b.bin").write_bytes(b"x" * 100)

    job = post(web, "/api/expand", {"path": str(root)})
    data = wait_for_job(web, job["id"])

    assert [(i["name"], i["size"], i["dir"]) for i in data["items"]] == [
        ("big", 900, True),
        ("small", 100, True),
    ]
    assert data["total"] == 1000
    assert data["mode"] == "expand"


def test_expand_refuses_a_file(web, tmp_path):
    file = tmp_path / "notes.txt"
    file.write_text("x", encoding="utf-8")

    with pytest.raises(urllib.error.HTTPError) as info:
        post(web, "/api/expand", {"path": str(file)})
    assert info.value.code == 400


def test_expand_needs_the_token(web, tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    request = urllib.request.Request(
        web + "/api/expand",
        data=json.dumps({"path": str(root)}).encode(),
        headers={"Content-Type": "application/json"},
    )
    with pytest.raises(urllib.error.HTTPError) as info:
        urllib.request.urlopen(request)
    assert info.value.code == 403
