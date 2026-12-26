#!/usr/bin/env bash
# Do not overwrite conflicting WAL. Atomic publish after copying/syncing.
set -euo pipefail
umask 077
src=$1
name=$2
[[ "$name" =~ ^[A-F0-9]{24}(\.[A-F0-9]{8}\.backup)?$ || "$name" =~ ^[A-F0-9]{8}\.history$ ]] || exit 2
dest="/archive/$name"
if [[ -e "$dest" ]]; then
  cmp -s "$src" "$dest"
  exit
fi
tmp=$(mktemp "/archive/.$name.XXXXXXXX")
trap 'rm -f "$tmp"' EXIT
cp "$src" "$tmp"
sync -f "$tmp"
# No other instance writes this archive. Retain the original if a file exists.
if [[ -e "$dest" ]]; then cmp -s "$tmp" "$dest"; else mv "$tmp" "$dest"; fi
sync -f /archive
