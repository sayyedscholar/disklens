import os

import pytest

from disklens import scan
from disklens.rules import KEEP, REVIEW, SAFE
from disklens.util import human, parse_size


def make_tree(root):
    (root / "a").mkdir(parents=True)
    (root / "a" / "one.bin").write_bytes(b"x" * 1000)
    (root / "b").mkdir()
    (root / "b" / "two.bin").write_bytes(b"x" * 2000)
    (root / "top.txt").write_bytes(b"x" * 500)
    return root


def test_size_of_counts_files(tmp_path):
    root = make_tree(tmp_path / "root")
    sc = scan.Scanner()
    assert scan.size_of(str(root), sc) == 3500
    assert sc.files == 3


def test_scan_dir_depth_one(tmp_path):
    root = make_tree(tmp_path / "root")
    sc = scan.Scanner()
    items = scan.scan_dir(str(root), sc, depth=1)
    by_name = {i["name"]: i for i in items}
    assert set(by_name) == {"a", "b", "top.txt"}
    assert by_name["a"]["size"] == 1000
    assert by_name["b"]["size"] == 2000
    assert by_name["top.txt"]["dir"] is False
    assert items[0]["name"] == "b"  # sorted by size


def test_scan_dir_dirs_only_and_nesting(tmp_path):
    root = make_tree(tmp_path / "root")
    sc = scan.Scanner()
    items = scan.scan_dir(str(root), sc, depth=1, include_files=False)
    assert [i["name"] for i in items] == ["b", "a"]  # top.txt is hidden

    items = scan.scan_dir(str(root), sc, depth=2)
    assert [i["name"] for i in items] == ["b", "a", "top.txt"]
    assert items[0]["children"][0]["name"] == "two.bin"
    assert items[0]["children"][0]["size"] == 2000


def test_scan_dir_min_size_and_top(tmp_path):
    root = make_tree(tmp_path / "root")
    sc = scan.Scanner()
    items = scan.scan_dir(str(root), sc, depth=1, min_size=1500)
    assert [i["name"] for i in items] == ["b"]
    items = scan.scan_dir(str(root), sc, depth=1, top=1)
    assert len(items) == 1


def test_missing_folder_is_reported_not_raised(tmp_path):
    sc = scan.Scanner()
    assert scan.scan_dir(str(tmp_path / "nope"), sc, depth=1) == []
    assert sc.errors >= 1


def test_find_reclaimable_walks_and_stops_at_safe_dirs(tmp_path, monkeypatch):
    root = tmp_path / "root"
    (root / "project" / "cache" / "deep").mkdir(parents=True)
    (root / "project" / "cache" / "deep" / "blob").write_bytes(b"x" * 4000)
    (root / "project" / "src").mkdir(parents=True)
    (root / "project" / "src" / "main.py").write_bytes(b"x" * 10)

    real = scan.classify
    root_key = os.path.normcase(str(root))

    def fake(path):
        key = os.path.normcase(str(path))
        if key == root_key:
            return KEEP, "test root"
        if key.endswith("cache"):
            return SAFE, "cache"
        return REVIEW, "unknown"

    monkeypatch.setattr(scan, "classify", fake)
    sc = scan.Scanner()
    found = scan.find_reclaimable([str(root)], sc)
    assert len(found) == 1
    assert found[0]["size"] == 4000
    assert found[0]["level"] == SAFE
    assert found[0]["path"].endswith("cache")


def test_app_totals_groups_locations(tmp_path, monkeypatch):
    first, second = tmp_path / "r1", tmp_path / "r2"
    (first / "Foo").mkdir(parents=True)
    (second / "Foo").mkdir(parents=True)
    (first / "Bar").mkdir()
    (first / "Foo" / "a.bin").write_bytes(b"x" * 100)
    (second / "Foo" / "b.bin").write_bytes(b"x" * 50)
    (first / "Bar" / "c.bin").write_bytes(b"x" * 10)

    monkeypatch.setattr(scan, "app_roots", lambda: [str(first), str(second)])
    items = scan.app_totals(scan.Scanner())
    assert items[0]["name"] == "Foo"
    assert items[0]["size"] == 150
    assert items[0]["reason"] == "2 locations"
    assert [p["size"] for p in items[0]["parts"]] == [100, 50]
    assert items[1]["name"] == "Bar"
    assert items[1]["reason"] == "1 location"


def test_list_drives_returns_sizes():
    drives = scan.list_drives()
    assert drives, "at least one drive should be visible"
    for drive in drives:
        assert drive["total"] > 0
        assert 0 <= drive["used"] <= drive["total"]
        assert drive["free"] >= 0


def test_human_and_parse_size_round_trip():
    assert human(0) == "0 B"
    assert human(1536) == "1.5 KB"
    assert human(1024 ** 3) == "1.00 GB"
    assert parse_size("10") == 10
    assert parse_size("10K") == 10240
    assert parse_size("1.5 GB") == int(1.5 * 1024 ** 3)
    assert parse_size("") == 0
    assert parse_size("nonsense") == 0


def test_scan_dir_ignores_links(tmp_path):
    root = tmp_path / "root"
    (root / "real").mkdir(parents=True)
    (root / "real" / "file.bin").write_bytes(b"x" * 100)
    try:
        (root / "link").symlink_to(root / "real", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks need privileges on this platform")
    sc = scan.Scanner()
    items = {i["name"]: i for i in scan.scan_dir(str(root), sc, depth=1)}
    assert items["link"]["size"] == 0
    assert "Link" in items["link"]["reason"]
