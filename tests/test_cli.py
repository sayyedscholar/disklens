import json
import os

from disklens import scan as S
from disklens.cli import main
from disklens.rules import KEEP, REVIEW, SAFE


def run(argv, capsys):
    code = main(argv)
    out, err = capsys.readouterr()
    return code, out, err


def test_scan_json(tmp_path, capsys):
    (tmp_path / "big").mkdir()
    (tmp_path / "big" / "blob.bin").write_bytes(b"x" * 4096)
    (tmp_path / "small.txt").write_bytes(b"x" * 8)

    code, out, _ = run(["scan", str(tmp_path), "--json"], capsys)
    assert code == 0
    data = json.loads(out)
    assert data["total"] == 4104
    assert data["files"] == 2
    assert data["items"][0]["name"] == "big"


def test_scan_text(tmp_path, capsys):
    (tmp_path / "folder").mkdir()
    (tmp_path / "folder" / "blob.bin").write_bytes(b"x" * 2048)

    code, out, _ = run(["scan", str(tmp_path), "--no-color", "--no-progress"], capsys)
    assert code == 0
    assert "folder/" in out
    assert "2.0 KB" in out


def test_scan_depth_zero_reports_total(tmp_path, capsys):
    (tmp_path / "a.bin").write_bytes(b"x" * 100)
    code, out, _ = run(["scan", str(tmp_path), "--depth", "0", "--json"], capsys)
    assert code == 0
    assert json.loads(out)["total"] == 100


def test_scan_missing_folder_fails(capsys):
    code, _, err = run(["scan", "/definitely/not/here"], capsys)
    assert code == 1
    assert "not a folder" in err


def test_drives_json(capsys):
    code, out, _ = run(["drives", "--json"], capsys)
    assert code == 0
    assert json.loads(out)["drives"]


def test_rules_explain_path(capsys):
    code, out, _ = run(["rules", "/tmp/foo", "--json"], capsys)
    assert code == 0
    info = json.loads(out)
    assert info["level"] == "safe"
    assert info["rule"] == "temp-system"


def test_rules_listing(capsys):
    code, out, _ = run(["rules", "--no-color"], capsys)
    assert code == 0
    assert "personal" in out
    assert "win-system" in out


def test_version_flag(capsys):
    try:
        main(["--version"])
    except SystemExit as ex:
        assert ex.code == 0
    out, _ = capsys.readouterr()
    assert "disklens " in out


def test_reclaim_json_on_tmp_tree(tmp_path, capsys):
    # The test root lives in the system temp dir, so it is itself reclaimable.
    (tmp_path / "blob.bin").write_bytes(b"x" * 512)
    code, out, _ = run(["reclaim", "--json"], capsys)
    assert code == 0
    data = json.loads(out)
    assert data["total"] >= 512


def test_apps_top_limits_rows(tmp_path, capsys, monkeypatch):
    for name, size in (("A", 300), ("B", 200), ("C", 100)):
        (tmp_path / name).mkdir()
        (tmp_path / name / "x.bin").write_bytes(b"x" * size)
    monkeypatch.setattr(S, "app_roots", lambda: [str(tmp_path)])

    code, out, _ = run(["apps", "--top", "2", "--json"], capsys)
    assert code == 0
    assert [i["name"] for i in json.loads(out)["items"]] == ["A", "B"]


def test_reclaim_top_limits_rows(tmp_path, capsys, monkeypatch):
    root = tmp_path / "proj"
    for i in range(3):
        (root / ("c%d" % i) / "cache").mkdir(parents=True)
        (root / ("c%d" % i) / "cache" / "blob").write_bytes(b"x" * (1000 * (i + 1)))

    def fake(path):
        base = os.path.basename(str(path))
        if base == "cache":
            return SAFE, "cache"
        if str(path) == str(root):
            return KEEP, "test root"
        return REVIEW, "unknown"

    monkeypatch.setattr(S, "reclaim_roots", lambda: [str(root)])
    monkeypatch.setattr(S, "classify", fake)

    code, out, _ = run(["reclaim", "--top", "2", "--min-size", "0", "--json"], capsys)
    assert code == 0
    items = json.loads(out)["items"]
    assert len(items) == 2
    assert items[0]["size"] == 3000


def test_global_top_before_command(tmp_path, capsys):
    for name, size in (("a", 300), ("b", 100)):
        (tmp_path / name).mkdir()
        (tmp_path / name / "x.bin").write_bytes(b"x" * size)

    code, out, _ = run(["--top", "1", "scan", str(tmp_path), "--json"], capsys)
    assert code == 0
    assert len(json.loads(out)["items"]) == 1
