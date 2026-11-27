import os

import pytest

from disklens.rules import CAUTION, KEEP, REVIEW, SAFE, classify, describe


@pytest.mark.parametrize("path,level", [
    # Windows
    (r"C:\Users\me\AppData\Local\Temp\foo.tmp", SAFE),
    (r"C:\Windows\Temp\foo", SAFE),
    (r"C:\Windows\System32\drivers", KEEP),
    (r"C:\Windows\WinSxS\amd64", KEEP),
    (r"C:\pagefile.sys", KEEP),
    (r"C:\hiberfil.sys", KEEP),
    (r"C:\$Recycle.Bin\S-1-5-21", SAFE),
    (r"C:\Users\me\Documents\taxes.docx", KEEP),
    (r"C:\Users\me\Downloads\big.iso", KEEP),
    (r"C:\Users\me\OneDrive\photos", KEEP),
    (r"C:\Users\me\.ssh\id_rsa", KEEP),
    (r"C:\Users\me\AppData\Local\Google\Chrome\User Data\Default\Cache\data_0", SAFE),
    (r"C:\Users\me\AppData\Local\Google\Chrome\User Data\Default", KEEP),
    (r"C:\Users\me\code\app\node_modules\react", CAUTION),
    (r"C:\Users\me\code\app\src\cache\index.js", CAUTION),
    (r"C:\Users\me\AppData\Local\Foo\cache", SAFE),
    (r"C:\Program Files\App\app.exe", CAUTION),
    (r"C:\Users\me\AppData\Local\Foo\settings.json", CAUTION),
    (r"C:\Users\me\mystery\thing", REVIEW),
    # macOS
    ("/Users/me/Library/Caches/com.apple.Safari", SAFE),
    ("/Users/me/Library/Logs/foo.log", SAFE),
    ("/Users/me/Library/Application Support/Slack/Cache", SAFE),
    ("/Users/me/Library/Application Support/Slack/IndexedDB", CAUTION),
    ("/Users/me/Library/Mobile Documents/com~apple~CloudDocs", KEEP),
    ("/Users/me/Documents/report.pdf", KEEP),
    ("/Applications/Safari.app/Contents", CAUTION),
    ("/Library/Caches/foo", SAFE),
    ("/System/Library/CoreServices", KEEP),
    ("/usr/local/bin/tool", KEEP),
    # Linux
    ("/home/me/.cache/pip/http", SAFE),
    ("/home/me/.config/Code/User", CAUTION),
    ("/home/me/project/__pycache__/x.pyc", SAFE),
    ("/home/me/project/dist/app.js", CAUTION),
    ("/tmp/build/out", SAFE),
    ("/var/log/syslog", SAFE),
    ("/var/cache/apt/archives", SAFE),
    ("/var/lib/docker/overlay2", CAUTION),
    ("/var/lib/dpkg/status", KEEP),
    ("/etc/ssh/sshd_config", KEEP),
    ("/opt/tool/bin", CAUTION),
    ("/mnt/data/random", REVIEW),
])
def test_levels(path, level):
    assert classify(path)[0] == level


def test_backslashes_and_case_are_normalised():
    assert classify("C:\\USERS\\ME\\APPDATA\\LOCAL\\TEMP\\x")[0] == SAFE
    assert classify("c:/users/me/appdata/local/temp/x")[0] == SAFE


def test_reason_is_always_present():
    level, reason = classify("/some/unknown/place")
    assert level == REVIEW
    assert reason


def test_describe_names_the_rule():
    info = describe("/tmp/thing")
    assert info["rule"] == "temp-system"
    assert info["level"] == SAFE


def test_name_fallback_cache_outside_cache_dir_is_caution():
    level, why = classify(os.path.join("C:\\", "Users", "me", "work", "cache"))
    assert level == CAUTION
    assert "cache" in why.lower()


def test_root_paths_do_not_crash():
    for path in ("/", "C:\\", "c:/", ""):
        level, reason = classify(path)
        assert level in {SAFE, CAUTION, REVIEW, KEEP}
