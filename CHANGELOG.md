# Changelog

## 1.2.0

- The web view's folder list is now a **drill-down tree**. Every folder row has
  a **▸** arrow: click it to open the folder in place, keep clicking to walk
  down to the biggest space hog. Each level shows the folder's size, its share
  of the parent and a bar against its biggest sibling.
- Children are measured only when a folder is opened (`POST /api/expand`), so
  the first list stays fast. Opening a folder you have already opened is
  instant; the result is cached for that scan.
- Clicking a folder's name still makes it the new root, with Up to go back.
  Files never get a drill arrow or a Trash button.
- Trashing a nested folder now shrinks its parent and the root total in the
  tree, so the numbers on screen stay honest.
- Filters (`Filter`, `safe only`) walk the opened tree and keep matching
  ancestors as context.
- Tests for the expand endpoint: one level with sizes, refusing a file, and
  the token check.

## 1.1.0

- The web view has a **Trash** button on folders labelled `safe`. It moves the
  folder to the Recycle Bin (Windows) or Trash (macOS, Linux), so it can be
  restored. Scanning and the CLI are still read-only.
- Guards, enforced on the server, not just hidden in the page: only `safe`
  folders, never drive roots, your home folder or anything containing it,
  never links or junctions, never network paths on Windows, nothing over 250
  characters on Windows. Every path is re-labelled immediately before the move.
- Refusals come back with a reason, and the page shows it in a toast.
- Tests for the guards, the trash backends and the HTTP endpoint.

## 1.0.2

- `--top` and `--min-size` are listed only on the commands that use them, so
  `disklens drives --help` no longer advertises filters that do nothing.
- `--top`/`--min-size` still work before the command (`disklens --top 5 scan .`).
- Tests for the new limits and for global options.

## 1.0.1

- `reclaim` and `apps` now honour `--top` (they used to print every entry).
- `reclaim` shows paths relative to your home folder, so two folders both named
  `Cache` are no longer indistinguishable.
- `reclaim` hides folders under 1 MB by default; `--min-size 0` brings them back.
- A truncation hint (`top 20 of 233 folders`) tells you when there is more.
- ASCII fallback for consoles that cannot print `·`, `…` or `█`, so Windows
  `cmd.exe` output stays readable.
- `disklens web` flushes its URL immediately, so it works when output is piped.

## 1.0.0

First release.

- `scan`, `apps`, `reclaim`, `drives`, `rules` and `web` commands.
- JSON output on every command.
- Read-only by design: no delete, no move, no network.
- Standalone binaries for Windows, macOS and Linux (x64 and ARM64).
