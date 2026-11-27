#!/bin/sh
# DiskLens installer for Linux and macOS.
#   curl -fsSL https://raw.githubusercontent.com/sayyedscholar/disklens/main/install.sh | sh
set -eu

REPO="sayyedscholar/disklens"
NAME="disklens"

say() { printf '%s\n' "$*"; }
die() { printf 'disklens: %s\n' "$*" >&2; exit 1; }

system="$(uname -s)"
machine="$(uname -m)"

case "$system" in
  Linux)  platform="linux" ;;
  Darwin) platform="macos" ;;
  *) die "unsupported system: $system. Download a binary from https://github.com/$REPO/releases" ;;
esac

case "$machine" in
  x86_64|amd64)  cpu="x86_64" ;;
  arm64|aarch64) cpu="arm64" ;;
  *) die "unsupported CPU: $machine" ;;
esac

asset="disklens-$platform-$cpu"
base="https://github.com/$REPO/releases/latest/download"
target_dir="${DISKLENS_DIR:-$HOME/.local/bin}"
target="$target_dir/$NAME"

command -v curl >/dev/null 2>&1 || die "curl is required"

mkdir -p "$target_dir"

say "Downloading $asset ..."
curl -fsSL "$base/$asset" -o "$target" || die "download failed: $base/$asset"

if curl -fsSL "$base/$asset.sha256" -o "$target.sha256" 2>/dev/null; then
  expected="$(cut -d' ' -f1 "$target.sha256")"
  if command -v sha256sum >/dev/null 2>&1; then
    actual="$(sha256sum "$target" | cut -d' ' -f1)"
  elif command -v shasum >/dev/null 2>&1; then
    actual="$(shasum -a 256 "$target" | cut -d' ' -f1)"
  else
    actual=""
  fi
  rm -f "$target.sha256"
  if [ -n "$actual" ] && [ "$actual" != "$expected" ]; then
    rm -f "$target"
    die "checksum mismatch, nothing was installed"
  fi
  say "Checksum verified."
fi

chmod +x "$target"
say "Installed $target"
"$target" --version

case ":$PATH:" in
  *":$target_dir:"*) ;;
  *)
    say ""
    say "Add it to your PATH:"
    say "  echo 'export PATH=\"$target_dir:\$PATH\"' >> ~/.profile"
    ;;
esac
