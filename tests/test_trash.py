import os

import pytest

from disklens import trash
from disklens.rules import KEEP, REVIEW, SAFE


def safe_classify(path):
    return SAFE, "cache"


def test_refuses_relative_empty_and_missing(tmp_path):
    assert "absolute" in trash.why_not("relative/path")
    assert "No path" in trash.why_not("")
    assert "No path" in trash.why_not("   ")
    assert "Already gone" in trash.why_not(str(tmp_path / "nope"))


def test_refuses_home_root_and_ancestors(tmp_path):
    home = tmp_path / "a" / "b"
    home.mkdir(parents=True)

    assert "home folder" in trash.why_not(str(home), home=str(home))
    assert "drive root" in trash.why_not(os.path.abspath(os.sep), home=str(home))
    assert "contains your home" in trash.why_not(str(tmp_path), home=str(home))


def test_refuses_paths_that_are_not_safe(tmp_path, monkeypatch):
    folder = tmp_path / "something"
    folder.mkdir()

    monkeypatch.setattr(trash, "classify", lambda p: (KEEP, "system files"))
    assert "keep" in trash.why_not(str(folder))

    monkeypatch.setattr(trash, "classify", lambda p: (REVIEW, "unknown"))
    assert "review" in trash.why_not(str(folder))

    monkeypatch.setattr(trash, "classify", safe_classify)
    assert trash.why_not(str(folder)) is None


def test_refuses_links(tmp_path, monkeypatch):
    target = tmp_path / "real"
    target.mkdir()
    link = tmp_path / "link"
    try:
        link.symlink_to(target, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this machine does not allow creating symlinks")

    monkeypatch.setattr(trash, "classify", safe_classify)
    assert "Link" in trash.why_not(str(link))


def test_trash_many_moves_only_safe_and_reports_sizes(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    safe = root / "cache"
    safe.mkdir()
    (safe / "blob.bin").write_bytes(b"x" * 500)
    keep = root / "keep"
    keep.mkdir()
    (keep / "notes.txt").write_bytes(b"x" * 7)

    graveyard = tmp_path / "graveyard"
    graveyard.mkdir()

    def fake_classify(path):
        return (SAFE, "cache") if os.path.basename(str(path)) == "cache" else (KEEP, "keep")

    def fake_send(paths):
        for path in paths:
            os.rename(path, graveyard / os.path.basename(path))

    monkeypatch.setattr(trash, "classify", fake_classify)
    monkeypatch.setattr(trash, "_send", fake_send)

    result = trash.trash_many([str(safe), str(keep), str(root / "missing")])

    assert [m["path"] for m in result["moved"]] == [str(safe)]
    assert result["freed"] == 500
    assert len(result["skipped"]) == 2
    assert not safe.exists()
    assert keep.exists()


def test_trash_many_reports_backend_failure(tmp_path, monkeypatch):
    folder = tmp_path / "cache"
    folder.mkdir()

    def boom(paths):
        raise OSError("the Recycle Bin refused the request")

    monkeypatch.setattr(trash, "classify", safe_classify)
    monkeypatch.setattr(trash, "_send", boom)

    result = trash.trash_many([str(folder)])
    assert result["moved"] == []
    assert "Recycle Bin" in result["skipped"][0]["why"]
    assert folder.exists()


def test_batch_limit_is_enforced():
    with pytest.raises(ValueError):
        trash.trash_many(["x"] * (trash.MAX_BATCH + 1))


def test_non_list_input_is_rejected():
    with pytest.raises(ValueError):
        trash.trash_many("C:\\Windows")
