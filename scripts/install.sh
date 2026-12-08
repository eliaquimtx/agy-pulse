#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TARGET_DIR="${TARGET_DIR:-$HOME/.gemini/config/plugins/agy-pulse}"
PYTHON_BIN="${PYTHON_BIN:-python3}"
VENV_DIR="$REPO_ROOT/.venv"
VENV_PY="$VENV_DIR/bin/python"
MARKER_FILE="$TARGET_DIR/.agy-pulse-managed"

echo "[agy-pulse] Repo root : $REPO_ROOT"
echo "[agy-pulse] Target    : $TARGET_DIR"

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "[agy-pulse] ERROR: $PYTHON_BIN not found in PATH." >&2
  exit 1
fi

if [ ! -x "$VENV_PY" ]; then
  echo "[agy-pulse] Creating plugin-local .venv..."
  "$PYTHON_BIN" -m venv "$VENV_DIR"
fi

echo "[agy-pulse] Installing pinned requirements..."
"$VENV_PY" -m pip install --disable-pip-version-check -r "$REPO_ROOT/requirements.txt"

mkdir -p "$(dirname "$TARGET_DIR")"
if [ -L "$TARGET_DIR" ]; then
  rm -f "$TARGET_DIR"
fi
if [ -d "$TARGET_DIR" ] && [ ! -f "$MARKER_FILE" ]; then
  echo "[agy-pulse] ERROR: $TARGET_DIR exists and is not managed by agy-pulse." >&2
  exit 1
fi
mkdir -p "$TARGET_DIR"

RUNTIME_FILES=(plugin.json hooks.json mcp_config.json requirements.txt README.md)
RUNTIME_DIRS=(assets bridge core hooks mcp scripts sidecars skills ui)

for f in "${RUNTIME_FILES[@]}"; do
  if [ -f "$REPO_ROOT/$f" ]; then
    cp -f "$REPO_ROOT/$f" "$TARGET_DIR/$f"
  fi
done

for d in "${RUNTIME_DIRS[@]}"; do
  if [ -d "$REPO_ROOT/$d" ]; then
    rm -rf "$TARGET_DIR/$d"
    cp -R "$REPO_ROOT/$d" "$TARGET_DIR/$d"
    find "$TARGET_DIR/$d" -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
  fi
done

ln -sfn "$VENV_DIR" "$TARGET_DIR/.venv"
date -u +"%Y-%m-%dT%H:%M:%SZ" > "$MARKER_FILE"

echo "[agy-pulse] Initializing local telemetry database..."
"$VENV_PY" -c "import sys; sys.path.insert(0, sys.argv[1]); from core.db import init_db; init_db()" "$REPO_ROOT"

echo "[agy-pulse] Install complete. Restart Antigravity to load the plugin."
