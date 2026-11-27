"""Write a .sha256 file next to every file in a directory."""

import hashlib
import pathlib
import sys

folder = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "dist")
for path in sorted(folder.iterdir()):
    if path.is_file() and not path.name.endswith(".sha256"):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        (path.parent / (path.name + ".sha256")).write_text("%s  %s\n" % (digest, path.name))
        print("%s  %s" % (digest, path.name))
