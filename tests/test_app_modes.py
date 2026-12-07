from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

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


def test_mode_portal_move_restore_and_zero_duplicate_ids() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    script = r"""
const fs = require('fs');
const vm = require('vm');

class FakeNode {
  constructor(nodeType, tagOrText, attrs = {}) {
    this.nodeType = nodeType;
    this.tagName = nodeType === 1 ? String(tagOrText).toUpperCase() : null;
    this.data = nodeType === 8 ? String(tagOrText) : '';
    this.attrs = { ...attrs };
    this.id = attrs.id || '';
    this.parentNode = null;
    this.children = [];
  }
  getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; }
  setAttribute(k, v) { this.attrs[k] = String(v); if (k === 'id') this.id = String(v); }
  appendChild(child) {
    if (child.parentNode) child.parentNode.removeChild(child);
    child.parentNode = this;
    this.children.push(child);
    return child;
  }
  insertBefore(newNode, refNode) {
    if (newNode.parentNode) newNode.parentNode.removeChild(newNode);
    const idx = refNode ? this.children.indexOf(refNode) : -1;
    newNode.parentNode = this;
    if (idx === -1) this.children.push(newNode);
    else this.children.splice(idx, 0, newNode);
    return newNode;
  }
  removeChild(child) {
    const idx = this.children.indexOf(child);
    if (idx !== -1) {
      this.children.splice(idx, 1);
      child.parentNode = null;
    }
    return child;
  }
  querySelector(sel) {
    const m = /^\[data-module-id="([^"]+)"\]$/.exec(sel);
    if (!m) return null;
    const target = m[1];
    const walk = (n) => {
      for (const c of n.children) {
        if (c.nodeType === 1 && c.getAttribute('data-module-id') === target) return c;
        const found = walk(c);
        if (found) return found;
      }
      return null;
    };
    return walk(this);
  }
  countById(id) {
    let count = this.id === id ? 1 : 0;
    for (const c of this.children) count += c.countById(id);
    return count;
  }
}

const document = {
  createComment: (text) => new FakeNode(8, text),
};
const sandbox = { window: {}, document };
vm.runInNewContext(fs.readFileSync('ui/src/mode_catalog.js', 'utf8'), sandbox);
vm.runInNewContext(fs.readFileSync('ui/src/mode_portal.js', 'utf8'), sandbox);

const root = new FakeNode(1, 'div');
const paneHoje = root.appendChild(new FakeNode(1, 'div', { id: 'pane-hoje' }));
const beforeSec = paneHoje.appendChild(new FakeNode(1, 'section', { id: 'sec-before' }));
const targetSec = paneHoje.appendChild(new FakeNode(1, 'section', { id: 'sec-target', 'data-module-id': 'hoje_accounts_runway' }));
targetSec.appendChild(new FakeNode(1, 'input', { id: 'inner-input' }));
const afterSec = paneHoje.appendChild(new FakeNode(1, 'section', { id: 'sec-after' }));

const paneSimples = root.appendChild(new FakeNode(1, 'div', { id: 'pane-simples' }));
const slot1 = paneSimples.appendChild(new FakeNode(1, 'div', { id: 'slot-1' }));
const slot2 = paneSimples.appendChild(new FakeNode(1, 'div', { id: 'slot-2' }));

const portal = sandbox.window.__AgyPulseInternal.modePortal.createPortalManager(root);

if (!portal.mountInto('hoje_accounts_runway', slot1)) throw new Error('mountInto returned false');
if (!portal.isMounted('hoje_accounts_runway')) throw new Error('expected isMounted true');
if (slot1.children[0] !== targetSec) throw new Error('expected live node moved, not cloned');
if (root.countById('inner-input') !== 1) throw new Error('duplicate id after mount');
if (paneHoje.children[1].nodeType !== 8 || paneHoje.children[1].data !== 'portal-home:hoje_accounts_runway') {
  throw new Error('missing portal-home comment marker in exact position');
}
const tabs = portal.getActiveSourceTabs();
if (tabs.length !== 1 || tabs[0] !== 'hoje') throw new Error('bad active source tabs: ' + JSON.stringify(tabs));

// Re-mount into another slot should not lose original home or duplicate marker
if (!portal.mountInto('hoje_accounts_runway', slot2)) throw new Error('re-mount failed');
if (slot2.children[0] !== targetSec || slot1.children.length !== 0) throw new Error('re-mount did not move cleanly');
if (root.countById('inner-input') !== 1) throw new Error('duplicate id after re-mount');

// Restore returns exact node to exact position and removes marker
portal.restore('hoje_accounts_runway');
if (portal.isMounted('hoje_accounts_runway')) throw new Error('expected isMounted false after restore');
if (paneHoje.children[0] !== beforeSec || paneHoje.children[1] !== targetSec || paneHoje.children[2] !== afterSec) {
  throw new Error('did not restore to exact original position');
}
if (root.countById('inner-input') !== 1) throw new Error('duplicate id after restore');

// Idempotent restore and restoreAll
portal.restore('hoje_accounts_runway');
portal.mountInto('hoje_accounts_runway', slot1);
portal.restoreAll();
if (portal.isMounted('hoje_accounts_runway') || paneHoje.children[1] !== targetSec) {
  throw new Error('restoreAll failed');
}
if (portal.getActiveSourceTabs().length !== 0) throw new Error('active source tabs should be empty');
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


def test_all_views_contain_required_module_anchors() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    view_files = [
        repo_root / "ui" / "src" / "views_hoje.js",
        repo_root / "ui" / "src" / "views_planejar.js",
        repo_root / "ui" / "src" / "views_historico.js",
        repo_root / "ui" / "src" / "views_contas.js",
        repo_root / "ui" / "src" / "views_diagnostico.js",
        repo_root / "ui" / "src" / "views_ajustes.js",
    ]
    combined = "\n".join(p.read_text(encoding="utf-8") for p in view_files)
    expected_ids = [
        # Hoje (6)
        "hoje_accounts_runway",
        "hoje_chat_context",
        "hoje_actions_now",
        "hoje_kpis",
        "hoje_concurrency",
        "hoje_recent_tasks",
        # Planejar (4)
        "planejar_simulator",
        "planejar_pareto",
        "planejar_cycles",
        "planejar_ai_history",
        # Historico (1)
        "historico_evolution",
        # Contas (2)
        "contas_timeline",
        "contas_calibrations",
        # Diagnostico (4)
        "diag_chat_consultant",
        "diag_quota_breakdown",
        "diag_performance",
        "diag_habits",
        # Ajustes (3)
        "ajustes_general",
        "ajustes_alerts",
        "ajustes_ai_refiner",
    ]
    for mid in expected_ids:
        token = f'data-module-id="{mid}"'
        count = combined.count(token)
        assert count == 1, f"Expected {token} exactly once across views, found {count}"


def test_views_simples_smoke_and_render() -> None:
    node_exe = shutil.which("node")
    if not node_exe:
        pytest.skip("node executable not available")

    src = Path(__file__).resolve().parent.parent / "ui" / "src" / "views_simples.js"
    assert src.exists(), "ui/src/views_simples.js must exist"

    script = r"""
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

function makeEl(tag) {
  const el = {
    tagName: tag.toUpperCase(),
    children: [],
    dataset: {},
    attributes: {},
    style: {},
    hidden: false,
    className: "",
    _innerHTML: "",
    textContent: "",
    _listeners: {},
    classList: {
      _set: new Set(),
      add(...cls) { cls.forEach((c) => this._set.add(c)); },
      remove(...cls) { cls.forEach((c) => this._set.delete(c)); },
      toggle(c, force) {
        if (force === undefined) {
          if (this._set.has(c)) this._set.delete(c);
          else this._set.add(c);
        } else if (force) this._set.add(c);
        else this._set.delete(c);
      },
      contains(c) { return this._set.has(c); }
    },
    setAttribute(k, v) { this.attributes[k] = String(v); },
    getAttribute(k) { return this.attributes[k] ?? null; },
    addEventListener(ev, fn) { (this._listeners[ev] = this._listeners[ev] || []).push(fn); },
    appendChild(child) { this.children.push(child); child.parentNode = this; return child; },
    querySelector(sel) {
      if (sel.startsWith("#")) {
        const id = sel.slice(1);
        for (const c of this.children) {
          if (c.attributes.id === id) return c;
          const found = c.querySelector ? c.querySelector(sel) : null;
          if (found) return found;
        }
      }
      return null;
    },
    querySelectorAll() { return []; },
    closest() { return null; },
  };
  Object.defineProperty(el, "innerHTML", {
    get() { return this._innerHTML; },
    set(v) { this._innerHTML = String(v); }
  });
  return el;
}

const rootEl = makeEl("div");
const sandbox = {
  window: {
    __AgyPulseInternal: {
      core: {
        esc: (s) => String(s ?? ""),
        fmtPct: (v) => `${Math.round(Number(v || 0))}%`,
        fmtHours: (v) => `${Number(v || 0).toFixed(1)}h`,
        fmtNum: (v) => String(v ?? 0),
        fmtModelShort: (m) => String(m || ""),
        toast: () => {},
      },
      copy: {},
      icons: { svg: () => "<svg></svg>" },
    },
  },
  document: {
    documentElement: makeEl("html"),
    body: makeEl("body"),
    createElement: (tag) => makeEl(tag),
  },
  setTimeout: () => 0,
  clearTimeout: () => {},
};
sandbox.window.window = sandbox.window;

vm.runInNewContext(fs.readFileSync(process.env.CATALOG_PATH, "utf8"), sandbox);
vm.runInNewContext(fs.readFileSync(process.env.VIEWS_SIMPLES_PATH, "utf8"), sandbox);

const vs = sandbox.window.__AgyPulseInternal.viewsSimples;
assert.ok(vs && typeof vs.template === "function");
assert.ok(typeof vs.bind === "function");
assert.ok(typeof vs.render === "function");
assert.ok(typeof vs.renderConfigure === "function");
assert.ok(typeof vs.renderAvancadoPreview === "function");

const tpl = vs.template();
assert.ok(tpl.includes("simples-home-list"));
assert.ok(tpl.includes("simples-config-root"));
assert.ok(tpl.includes("avancado-preview-root"));

const mountCalls = [];
const ctx = {
  root: rootEl,
  portal: {
    mountInto(id, slot) { mountCalls.push(id); return true; },
    restore() { return true; },
    restoreAll() {},
    isMounted() { return false; },
  },
  transport: {
    estimateTask: async () => ({}),
    updateSettings: async () => ({}),
    refreshTelemetry: async () => ({}),
  },
  setAppMode: () => {},
  saveSimplesBlocks: () => {},
  openTab: () => {},
  getPreviousMode: () => "simples",
};

const state = {
  settings: {
    uiPrefs: {
      appMode: "simples",
      simples: {
        blocks: sandbox.window.__AgyPulseInternal.modeCatalog.getDefaultBlocks(),
      },
    },
  },
  accounts: [{ id: "acc1", label: "Conta Principal", remainingPct: 68, resetAt: "2026-12-07T23:00:00Z", active: true }],
  context: { pct: 42, tokens: 42000, maxTokens: 100000 },
  recommendations: [{ title: "Trocar para Hydrogen", detail: "Economia estimada de 40%", action: "switch" }],
  kpis: { tasksToday: 7, avgCostPct: 2.1, runwayHours: 4.5 },
  cycles: { nextResetHours: 3.2, projectedEndPct: 18 },
};

vs.bind(ctx);
vs.render(ctx, state);
vs.renderConfigure(ctx, state);
vs.renderAvancadoPreview(ctx);
console.log("OK");
"""
    catalog_path = Path(__file__).resolve().parent.parent / "ui" / "src" / "mode_catalog.js"
    proc = subprocess.run(
        [node_exe, "-e", script],
        capture_output=True,
        text=True,
        env={**os.environ, "CATALOG_PATH": str(catalog_path), "VIEWS_SIMPLES_PATH": str(src)},
        check=False,
    )
    assert proc.returncode == 0, f"Node test failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    assert "OK" in proc.stdout


def test_full_bundle_mode_switching_and_no_duplicate_ids() -> None:
    node_exe = shutil.which("node")
    if not node_exe:
        pytest.skip("node executable not available")

    bundle_path = Path(__file__).resolve().parent.parent / "ui" / "pulse_app.js"
    assert bundle_path.exists(), "ui/pulse_app.js must exist"

    script = r"""
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const allElements = [];
function makeEl(tag) {
  const el = {
    tagName: String(tag || "div").toUpperCase(),
    children: [],
    parentNode: null,
    dataset: {},
    attributes: {},
    style: {},
    hidden: false,
    className: "",
    _innerHTML: "",
    textContent: "",
    value: "",
    checked: false,
    _listeners: {},
    classList: {
      _set: new Set(),
      add(...cls) { cls.forEach((c) => this._set.add(c)); },
      remove(...cls) { cls.forEach((c) => this._set.delete(c)); },
      toggle(c, force) {
        if (force === undefined) {
          if (this._set.has(c)) this._set.delete(c);
          else this._set.add(c);
        } else if (force) this._set.add(c);
        else this._set.delete(c);
      },
      contains(c) { return this._set.has(c); }
    },
    setAttribute(k, v) { this.attributes[k] = String(v); },
    getAttribute(k) { return this.attributes[k] ?? null; },
    hasAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attributes, k); },
    addEventListener(ev, fn) { (this._listeners[ev] = this._listeners[ev] || []).push(fn); },
    removeEventListener() {},
    appendChild(child) {
      if (child.parentNode && child.parentNode.children) {
        const idx = child.parentNode.children.indexOf(child);
        if (idx >= 0) child.parentNode.children.splice(idx, 1);
      }
      child.parentNode = this;
      this.children.push(child);
      return child;
    },
    insertBefore(child, ref) {
      if (child.parentNode && child.parentNode.children) {
        const idx = child.parentNode.children.indexOf(child);
        if (idx >= 0) child.parentNode.children.splice(idx, 1);
      }
      child.parentNode = this;
      const rIdx = ref ? this.children.indexOf(ref) : -1;
      if (rIdx >= 0) this.children.splice(rIdx, 0, child);
      else this.children.push(child);
      return child;
    },
    replaceChild(newChild, oldChild) {
      const idx = this.children.indexOf(oldChild);
      if (idx >= 0) {
        newChild.parentNode = this;
        this.children[idx] = newChild;
        oldChild.parentNode = null;
      }
      return oldChild;
    },
    remove() {
      if (this.parentNode && this.parentNode.children) {
        const idx = this.parentNode.children.indexOf(this);
        if (idx >= 0) this.parentNode.children.splice(idx, 1);
        this.parentNode = null;
      }
    },
    querySelector(sel) { return this.querySelectorAll(sel)[0] || null; },
    querySelectorAll(sel) {
      const out = [];
      const walk = (node) => {
        for (const c of node.children || []) {
          if (sel.startsWith("#") && c.attributes && c.attributes.id === sel.slice(1)) out.push(c);
          else if (sel.startsWith("[") && sel.endsWith("]")) {
            const inner = sel.slice(1, -1);
            const eq = inner.indexOf("=");
            if (eq > 0) {
              const k = inner.slice(0, eq);
              const v = inner.slice(eq + 1).replace(/^"|"$/g, "");
              if (c.attributes && c.attributes[k] === v) out.push(c);
            } else if (c.attributes && Object.prototype.hasOwnProperty.call(c.attributes, inner)) {
              out.push(c);
            }
          }
          walk(c);
        }
      };
      walk(this);
      return out;
    },
    closest() { return null; },
  };
  Object.defineProperty(el, "id", {
    get() { return this.attributes.id || ""; },
    set(v) { this.attributes.id = String(v); }
  });
  Object.defineProperty(el, "innerHTML", {
    get() { return this._innerHTML; },
    set(v) {
      this._innerHTML = String(v);
      this.children = [];
    }
  });
  allElements.push(el);
  return el;
}

const rootEl = makeEl("div");
const storage = {};
const sandbox = {
  window: {
    localStorage: {
      getItem: (k) => (k in storage ? storage[k] : null),
      setItem: (k, v) => { storage[k] = String(v); },
    },
    matchMedia: () => ({ matches: false, addEventListener: () => {} }),
    addEventListener: () => {},
    location: { search: "" },
  },
  URLSearchParams,
  document: {
    documentElement: makeEl("html"),
    body: makeEl("body"),
    createElement: (tag) => makeEl(tag),
    createComment: (text) => ({ nodeType: 8, data: text, parentNode: null }),
    getElementById: () => null,
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener: () => {},
  },
  localStorage: {
    getItem: (k) => (k in storage ? storage[k] : null),
    setItem: (k, v) => { storage[k] = String(v); },
  },
  fetch: async () => ({ ok: true, json: async () => ({}) }),
  EventSource: function () { return { close() {}, addEventListener() {} }; },
  setTimeout: () => 0,
  clearTimeout: () => {},
  setInterval: () => 0,
  clearInterval: () => {},
  console,
};
sandbox.window.window = sandbox.window;
sandbox.window.document = sandbox.document;

vm.runInNewContext(fs.readFileSync(process.env.BUNDLE_PATH, "utf8"), sandbox);
const internal = sandbox.window.__AgyPulseInternal;
assert.ok(internal && internal.app && typeof internal.app.mount === "function", "app.mount must exist");
const handle = internal.app.mount({
  rootEl: rootEl,
  initialState: {
    settings: {
      popupMode: "compact",
      uiPrefs: { appMode: "simples", simples: { blocks: internal.modeCatalog.getDefaultBlocks() } },
    },
  },
});
handle.state.settings = {
  popupMode: "compact",
  uiPrefs: { appMode: "simples", simples: { blocks: internal.modeCatalog.getDefaultBlocks() } },
};
assert.ok(handle && typeof handle.setAppMode === "function", "mount handle must expose setAppMode");

["simples", "completo", "avancado", "simples"].forEach((mode) => {
  handle.setAppMode(mode);
  const ids = {};
  const walk = (node) => {
    if (node.attributes && node.attributes.id) {
      assert.ok(!ids[node.attributes.id], `Duplicate id ${node.attributes.id} in mode ${mode}`);
      ids[node.attributes.id] = true;
    }
    for (const c of node.children || []) walk(c);
  };
  walk(rootEl);
});
assert.strictEqual(handle.getState().settings.popupMode, "compact");
console.log("OK");
"""
    proc = subprocess.run(
        [node_exe, "-e", script],
        capture_output=True,
        text=True,
        env={**os.environ, "BUNDLE_PATH": str(bundle_path)},
        check=False,
    )
    assert proc.returncode == 0, f"Node VM bundle test failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    assert "OK" in proc.stdout




