# DiskLens

[![CI](https://github.com/sayyedscholar/disklens/actions/workflows/ci.yml/badge.svg)](https://github.com/sayyedscholar/disklens/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/sayyedscholar/disklens?sort=semver)](https://github.com/sayyedscholar/disklens/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](pyproject.toml)

**See where your disk space goes, and what is safe to clean.**

DiskLens is a fast disk usage tool for Windows, macOS and Linux. It shows the
biggest folders first, labels each one `safe`, `caution`, `review` or `keep`,
and tells you *why*. Scanning never touches your files; the optional web view
can move folders you pick to the Recycle Bin or Trash.

- **Terminal first.** One command, no GUI, no install wizard. JSON for scripts.
- **Drill-down tree.** In the web view, click a folder's arrow to open it in
  place and follow the biggest space hogs down, level by level.
- **Read-only by default.** No delete, no move, no upload while scanning.
- **Trash, not delete.** The web view's Trash button sends `safe` folders to
  the Recycle Bin or Trash, where you can put them back.
- **Zero dependencies.** Pure Python standard library, ~2 400 lines.
- **All three systems.** Windows, macOS and Linux, x86-64 and ARM64.
- **Honest labels.** Rules are shown (`disklens rules`), not hidden magic.

```console
$ disklens reclaim

Reclaimable  ·  cache, temp and log folders found under your home and temp

     SIZE                          LEVEL    NAME                            WHY
  2.81 GB  ████████████████   39%  safe     .cache/                         User cache. Rebuilt on …
  1.45 GB  ████████░░░░░░░░   20%  safe     AppData/Local/Temp/             Temp files. Running app…
  1.13 GB  ██████░░░░░░░░░░   16%  safe     AppData/Local/Pub/Cache/        Cache. Rebuilt automati…
  1.06 GB  ██████░░░░░░░░░░   15%  safe     AppData/Local/NetBeans/Cache/   Cache. Rebuilt automati…
 750.2 MB  ████░░░░░░░░░░░░   10%  safe     AppData/Local/uv/cache/         Cache. Rebuilt automati…

  7.18 GB in 5 entries  ·  217,026 files  ·  18.2s
  top 5 of 233 folders  ·  raise --top to see more
  Nothing was deleted. Remove these yourself, or let the owning app rebuild them.
```

The terminal only reports. To actually clear something, use the web view below.

## Install

### Download a binary (no Python needed)

Grab the file for your system from the
[latest release](https://github.com/sayyedscholar/disklens/releases/latest):

| System | File |
| --- | --- |
| Windows x64 | `disklens-windows-x86_64.exe` |
| macOS Apple Silicon | `disklens-macos-arm64` |
| macOS Intel | `disklens-macos-x86_64` |
| Linux x64 | `disklens-linux-x86_64` |
| Linux ARM64 | `disklens-linux-arm64` |

On macOS and Linux, make it executable first:

```sh
chmod +x disklens-macos-arm64
./disklens-macos-arm64
```

> Downloaded with a browser? macOS may quarantine the file. Clear it with
> `xattr -d com.apple.quarantine ./disklens-macos-arm64`.

### One-line installer

Linux and macOS:

```sh
curl -fsSL https://raw.githubusercontent.com/sayyedscholar/disklens/main/install.sh | sh
```

Windows (PowerShell):

```powershell
irm https://raw.githubusercontent.com/sayyedscholar/disklens/main/install.ps1 | iex
```

Both scripts download the right binary for your CPU, verify its SHA-256 and put
`disklens` on your PATH.

### With Python (3.9+)

DiskLens is not on PyPI yet, so install it straight from GitHub:

```sh
pipx install git+https://github.com/sayyedscholar/disklens   # isolated, recommended
uv tool install git+https://github.com/sayyedscholar/disklens
pip install --user git+https://github.com/sayyedscholar/disklens
```

### From source

```sh
git clone https://github.com/sayyedscholar/disklens
cd disklens
pip install -e ".[dev]"
python -m pytest
```

## Usage

```text
disklens [COMMAND] [OPTIONS]

COMMAND
  scan [PATH]    what takes space in a folder (default: your home folder)
  apps           total size per app, across all of its folders
  reclaim        cache, temp and log folders you can clear
  drives         drives and free space
  rules [PATH]   explain the safety labels, or label one path
  web            browser dashboard on localhost, with Trash for safe folders
```

Every command accepts `--json`, `--no-color` and `--no-progress`. `scan`, `apps`
and `reclaim` also accept `--top N`, `--min-size SIZE` and
`--level {safe,caution,review,keep}`.

`scan` defaults to your home folder, one level deep, 20 rows. `reclaim` hides
folders under 1 MB unless you pass `--min-size 0`.

### Examples

```sh
disklens                        # biggest folders in your home
disklens scan C:\ --depth 2     # two levels deep
disklens scan . --dirs-only     # folders only
disklens scan ~/Videos --depth 0   # just the total size
disklens reclaim --top 10       # what you can actually free
disklens reclaim --min-size 0   # include folders under 1 MB too
disklens apps                   # which app is the space hog
disklens drives                 # free space per volume
disklens rules ~/.cache         # why is this labelled safe?
disklens web                    # dashboard, with a Trash button
```

### Following the space down

The **Folders** tab is a tree. Every folder row has an arrow: click **▸** to
open that folder in place and see its children, sorted biggest first. Keep
clicking to walk down until you reach the culprit. Each level shows the
folder's size, its share of the parent, and a bar compared with its biggest
sibling, so the largest branch is obvious at a glance.

Children are measured only when you open a folder, so the first list appears
fast instead of walking every branch up front. Click a folder's **name**
instead to make it the new root (with an **Up** button to go back), or
**Reveal** to open it in Explorer or Finder.

### Cleaning up in the browser

`disklens web` opens a local dashboard: drives, folders, apps, and the
reclaimable list. Each `safe` folder gets a **Trash** button next to Reveal and
Copy. Click it, confirm the path and size, and the folder moves to the
Recycle Bin (Windows) or Trash (macOS and Linux) — recoverable, not gone.

What the button will not do:

| Refused | Why |
| --- | --- |
| `caution`, `review`, `keep` rows | Only `safe` is offered, and the server re-checks |
| Drive roots, your home folder, anything containing your home | Too easy to lose everything |
| Symlinks and junctions | They may point at another volume |
| Network/UNC paths on Windows | Windows deletes those outright instead of recycling |
| Paths over 250 characters on Windows | The Recycle Bin API cannot take them |

Every path is re-labelled on the server immediately before the move, so a
stale page cannot delete something that changed since the scan. The terminal
never deletes anything; cleaning is web-only and per folder.

### JSON

Every command speaks JSON, so it composes with `jq`, scripts and dashboards:

```console
$ disklens scan . --json
{
  "version": "1.2.0",
  "path": "C:\\Users\\me\\code\\app",
  "depth": 1,
  "total": 812345678,
  "items": [
    {
      "name": "node_modules",
      "path": "C:\\Users\\me\\code\\app\\node_modules",
      "size": 701234567,
      "dir": true,
      "level": "caution",
      "reason": "Build output or dependencies. Your build tool regenerates it."
    }
  ],
  "files": 41233,
  "errors": 0,
  "elapsed": 1.4,
  "cancelled": false,
  "disk": {"total": 512000000000, "used": 400000000000, "free": 112000000000}
}
```

Find the ten biggest reclaimable folders:

```sh
disklens reclaim --json | jq -r '.items[:10][] | "\(.size)\t\(.path)"'
```

## What the labels mean

| Label | Meaning | What to do |
| --- | --- | --- |
| `safe` | Regenerable cache, temp or log by name and location. | Trash it from the web view. Apps rebuild it. |
| `caution` | Real data: app settings, SDKs, build output, package caches. | Remove it through the app or your build tool. |
| `review` | Unknown. No rule matched. | Look at it before touching it. |
| `keep` | OS files, credentials, browser profiles, your documents. | Leave it alone. |

The rules are plain regular expressions in
[`src/disklens/rules.py`](src/disklens/rules.py) and are listed by
`disklens rules`. First match wins. Labels come from the path string only -
DiskLens never opens a file to decide.

A folder named `cache` is only `safe` when it sits in a standard cache location
(`AppData\Local`, `~/.cache`, `~/Library/Caches`, `/var/cache`, temp dirs).
Anywhere else it is `caution`, because it might be yours.

## Safety and privacy

- **Scanning only reads.** `scan`, `apps`, `reclaim`, `drives` and `rules` call
  `scandir`, `stat`, `lstat` and `disk_usage` and nothing else.
- **The only write is Trash, and you press it.** The web view moves a folder to
  the Recycle Bin or Trash after a confirmation dialog. Nothing is deleted
  outright, so a mistake is one restore away.
- **Only `safe` folders, re-checked on the server.** The browser hides the
  button everywhere else, and the server re-labels each path right before the
  move, refusing anything that is not `safe` any more.
- **No network calls.** No telemetry, no update check, no analytics.
- **The web dashboard is local only.** It binds `127.0.0.1` and every request
  must carry a random token generated per run, so other machines on your
  network cannot reach it.
- **Links and junctions are never followed**, so a scan cannot escape into
  another volume or loop forever - and they are never trashed either.
- **Cloud-only files are skipped** on Windows (OneDrive placeholders are not
  counted as disk usage).

## How it works

1. List the children of a folder.
2. Size each one with a depth-first walk, eight folders in parallel.
3. Skip symlinks and junctions; skip cloud placeholders.
4. Label each child with the rule table.
5. Sort by size and print, or return JSON.

The `reclaim` scan walks your home and temp folders, and when it finds a `safe`
folder it takes its total and does not descend further - so nothing is counted
twice.

## Development

```sh
pip install -e ".[dev]"
python -m pytest
python -m disklens scan .
```

Layout:

```
src/disklens/
  cli.py        commands, rendering, progress
  scan.py       sizing and walking (read-only)
  rules.py      the label table
  trash.py      Recycle Bin / Trash moves (web only)
  util.py       sizes, colours, terminal helpers
  web/          optional local dashboard (server.py + page.html)
tests/          pytest suite
packaging/      PyInstaller entry point
```

### Release

```sh
# bump the version in pyproject.toml and src/disklens/__init__.py
git tag v1.2.0
git push origin v1.2.0
```

GitHub Actions builds standalone binaries for Windows, macOS (Intel and Apple
Silicon) and Linux (x64 and ARM64), plus a wheel and sdist, and attaches them
to the release.

## License

MIT. See [LICENSE](LICENSE).
