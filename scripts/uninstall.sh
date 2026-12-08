#!/usr/bin/env bash
set -euo pipefail

TARGET_DIR="${TARGET_DIR:-$HOME/.gemini/config/plugins/agy-pulse}"
MARKER_FILE="$TARGET_DIR/.agy-pulse-managed"

if [ -L "$TARGET_DIR" ]; then
  rm -f "$TARGET_DIR"
  echo "[agy-pulse] Removed symlink $TARGET_DIR."
  exit 0
fi

if [ ! -d "$TARGET_DIR" ]; then
  echo "[agy-pulse] Nothing to remove ($TARGET_DIR does not exist)."
  exit 0
fi

if [ ! -f "$MARKER_FILE" ]; then
  echo "[agy-pulse] Refusing to remove unmanaged directory: $TARGET_DIR" >&2
  exit 1
fi

rm -rf "$TARGET_DIR"
echo "[agy-pulse] Uninstalled $TARGET_DIR (plugin_data preserved)."
