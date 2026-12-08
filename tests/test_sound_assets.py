from __future__ import annotations

import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SOUNDS_DIR = ROOT / "assets" / "sounds"
EXPECTED_SOUNDS = ("soft", "chime", "double", "glass", "bong", "urgent")


def test_sound_assets_exist_valid_wav_and_under_size_budget() -> None:
    total_bytes = 0
    for name in EXPECTED_SOUNDS:
        path = SOUNDS_DIR / f"{name}.wav"
        assert path.is_file(), f"Missing sound asset: {path}"
        raw = path.read_bytes()
        assert raw[:4] == b"RIFF", f"{path.name} does not start with RIFF header"
        assert raw[8:12] == b"WAVE", f"{path.name} does not contain WAVE header"
        total_bytes += len(raw)
        with wave.open(str(path), "rb") as wf:
            assert wf.getnchannels() >= 1
            assert wf.getframerate() > 0
            assert wf.getnframes() > 0

    assert total_bytes < 512 * 1024, f"Total sound pack size {total_bytes} exceeds 512 KB"


def test_sound_license_mentions_cc0() -> None:
    license_path = SOUNDS_DIR / "LICENSE.txt"
    assert license_path.is_file()
    text = license_path.read_text(encoding="utf-8")
    assert "CC0 1.0" in text
    assert "Kenney" in text


def test_sidecar_serves_allowlisted_wav_and_rejects_traversal(tmp_path: Path) -> None:
    script = (
        "import { startLoopbackServer } from './sidecars/hud/main.mjs';"
        "const srv = await startLoopbackServer({"
        f"  port: 0, dbPath: {str(tmp_path / 'telemetry.db')!r},"
        f"  settingsPath: {str(tmp_path / 'settings.json')!r},"
        f"  runtimeStatePath: {str(tmp_path / 'runtime_state.json')!r},"
        "  autoLaunchPopup: false,"
        "});"
        "try {"
        "  const ok = await fetch(`${srv.url}/assets/sounds/double.wav`);"
        "  const buf = Buffer.from(await ok.arrayBuffer());"
        "  if (ok.status !== 200) throw new Error('expected 200, got ' + ok.status);"
        "  if (!(ok.headers.get('content-type') || '').includes('audio/wav')) throw new Error('bad mime');"
        "  if (buf.subarray(0, 4).toString('ascii') !== 'RIFF') throw new Error('bad riff');"
        "  for (const p of ['/assets/sounds/../../plugin.json', '/assets/sounds/%2e%2e/%2e%2e/plugin.json', '/assets/sounds/unknown.wav', '/assets/sounds/LICENSE.txt']) {"
        "    const r = await fetch(`${srv.url}${p}`);"
        "    if (r.status !== 400 && r.status !== 404) throw new Error(`expected 400/404 for ${p}, got ${r.status}`);"
        "  }"
        "} finally { await srv.close(); }"
    )
    res = subprocess.run(
        ["node", "--input-type=module", "-e", script],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert res.returncode == 0, f"stderr={res.stderr}\nstdout={res.stdout}"
