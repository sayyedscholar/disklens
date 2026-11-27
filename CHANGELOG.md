# Changelog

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
