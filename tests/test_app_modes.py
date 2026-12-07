from __future__ import annotations

import subprocess
from pathlib import Path

from core import settings


def test_ui_prefs_defaults_and_sanitization(tmp_path: Path) -> None:
    sp = tmp_path / "settings.json"
    cfg = settings.load_settings(sp)
    assert cfg["uiPrefs"]["appMode"] == "simples"
    assert cfg["uiPrefs"]["simples"]["blocks"] == []
    assert cfg["popupMode"] == "compact"

    settings.save_settings(
        {
            "popupMode": "expanded",
            "uiPrefs": {
                "appMode": "invalid_mode",
                "customFlag": True,
                "simples": {
                    "blocks": [
                        {"id": "hoje_accounts_runway", "enabled": True, "variant": "compact"},
                        {"id": "hoje_accounts_runway", "enabled": False, "variant": "full"},
                        {"id": "planejar_pareto", "enabled": True, "variant": "weird"},
                        {"id": "", "enabled": True, "variant": "full"},
                        "not-a-dict",
                    ]
                },
            },
        },
        sp,
    )
    loaded = settings.load_settings(sp)
    assert loaded["uiPrefs"]["appMode"] == "simples"
    assert loaded["uiPrefs"]["customFlag"] is True
    blocks = loaded["uiPrefs"]["simples"]["blocks"]
    assert [b["id"] for b in blocks] == ["hoje_accounts_runway", "planejar_pareto"]
    assert blocks[0] == {"id": "hoje_accounts_runway", "enabled": True, "variant": "compact"}
    assert blocks[1] == {"id": "planejar_pareto", "enabled": True, "variant": "full"}
    assert loaded["popupMode"] == "expanded"

    # Switching appMode preserves popupMode independently
    settings.save_settings({"uiPrefs": {"appMode": "completo"}}, sp)
    loaded2 = settings.load_settings(sp)
    assert loaded2["uiPrefs"]["appMode"] == "completo"
    assert loaded2["popupMode"] == "expanded"
    assert [b["id"] for b in loaded2["uiPrefs"]["simples"]["blocks"]] == [
        "hoje_accounts_runway",
        "planejar_pareto",
    ]


def test_mode_catalog_completeness_and_normalization() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    script = r"""
const fs = require('fs');
const vm = require('vm');
const sandbox = { window: {} };
vm.runInNewContext(fs.readFileSync('ui/src/mode_catalog.js', 'utf8'), sandbox);
const cat = sandbox.window.__AgyPulseInternal.modeCatalog;
if (!cat || !Array.isArray(cat.BLOCKS) || cat.BLOCKS.length !== 17) {
  throw new Error('expected 17 blocks, got ' + (cat && cat.BLOCKS ? cat.BLOCKS.length : 'none'));
}
const defaults = cat.normalizeBlocks([]);
const enabledIds = defaults.filter((b) => b.enabled).map((b) => b.id);
const expected = ['hoje_accounts_runway', 'hoje_chat_context', 'planejar_simulator', 'hoje_actions_now'];
if (JSON.stringify(enabledIds) !== JSON.stringify(expected)) {
  throw new Error('bad defaults: ' + JSON.stringify(enabledIds));
}
for (const b of cat.BLOCKS) {
  if (!b.portalSource || !b.portalSource.tab || !b.portalSource.selector) {
    throw new Error('missing portalSource on ' + b.id);
  }
  for (const k of ['what', 'purpose', 'whyItMatters', 'howToRead', 'whyEnableInSimples']) {
    if (!b.guide || !b.guide[k] || String(b.guide[k]).trim().length < 10) {
      throw new Error('missing guide.' + k + ' on ' + b.id);
    }
  }
}
const norm = cat.normalizeBlocks([
  { id: 'planejar_pareto', enabled: true, variant: 'compact' },
  { id: 'unknown_id', enabled: true, variant: 'full' },
]);
const pareto = norm.find((x) => x.id === 'planejar_pareto');
if (!pareto || pareto.variant !== 'full') throw new Error('non-compact block must normalize to full');
if (norm.some((x) => x.id === 'unknown_id')) throw new Error('unknown id leaked');
if (norm.length !== 17) throw new Error('expected all 17 blocks appended, got ' + norm.length);
if (norm[0].id !== 'planejar_pareto') throw new Error('user ordering not preserved');
for (const presetId of ['essencial', 'planejamento', 'contas_cota']) {
  const p = cat.applyPreset(presetId);
  if (!Array.isArray(p) || p.length !== 17) throw new Error('bad preset ' + presetId);
}
if (!cat.getBlock('hoje_accounts_runway')) throw new Error('getBlock failed');
console.log('OK');
"""
    proc = subprocess.run(
        ["node", "-e", script],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    assert "OK" in proc.stdout

