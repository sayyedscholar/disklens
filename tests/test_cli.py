import json

from disklens.cli import main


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
