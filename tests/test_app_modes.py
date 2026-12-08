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
    assert cfg["uiPrefs"]["appMode"] == "completo"
    assert len(cfg["uiPrefs"]["simples"]["blocks"]) == 17
    assert cfg["popupMode"] == "full"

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


_MINI_DOM_JS = r"""
const VOID_TAGS = new Set(["area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr"]);

function parseAttrs(raw) {
  const attrs = {};
  const re = /([a-zA-Z0-9_:-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>/]+)))?/g;
  let m;
  while ((m = re.exec(raw)) !== null) {
    const k = m[1];
    const v = m[2] !== undefined ? m[2] : (m[3] !== undefined ? m[3] : (m[4] !== undefined ? m[4] : ""));
    attrs[k] = v;
  }
  return attrs;
}

function makeComment(text) {
  return { nodeType: 8, data: String(text || ""), parentNode: null };
}

function makeText(text) {
  return { nodeType: 3, textContent: String(text || ""), parentNode: null };
}

function matchesSimple(el, part) {
  if (!el || el.nodeType !== 1) return false;
  let rest = part.trim();
  if (!rest) return false;
  let tag = null;
  const tagM = rest.match(/^[a-zA-Z0-9_-]+/);
  if (tagM) {
    tag = tagM[0].toUpperCase();
    rest = rest.slice(tagM[0].length);
  }
  if (tag && el.tagName !== tag) return false;
  const tokens = rest.match(/(?:#[a-zA-Z0-9_-]+|\.[a-zA-Z0-9_-]+|\[[^\]]+\])/g) || [];
  for (const tok of tokens) {
    if (tok.startsWith("#")) {
      if (el.id !== tok.slice(1)) return false;
    } else if (tok.startsWith(".")) {
      if (!el.classList.contains(tok.slice(1))) return false;
    } else if (tok.startsWith("[")) {
      const inner = tok.slice(1, -1);
      const eq = inner.indexOf("=");
      if (eq > 0) {
        const k = inner.slice(0, eq).trim();
        const v = inner.slice(eq + 1).trim().replace(/^["']|["']$/g, "");
        if (el.getAttribute(k) !== v) return false;
      } else {
        if (!el.hasAttribute(inner.trim())) return false;
      }
    }
  }
  return true;
}

function matchesSelector(el, sel) {
  const groups = String(sel || "").split(",").map((s) => s.trim()).filter(Boolean);
  for (const g of groups) {
    const parts = g.split(/\s+/).filter(Boolean);
    if (!parts.length) continue;
    if (!matchesSimple(el, parts[parts.length - 1])) continue;
    let ok = true;
    let cur = el.parentNode;
    for (let i = parts.length - 2; i >= 0; i -= 1) {
      let found = false;
      while (cur) {
        if (matchesSimple(cur, parts[i])) { found = true; cur = cur.parentNode; break; }
        cur = cur.parentNode;
      }
      if (!found) { ok = false; break; }
    }
    if (ok) return true;
  }
  return false;
}

function makeEl(tag) {
  const _attrs = {};
  const _cls = new Set();
  const el = {
    nodeType: 1,
    tagName: String(tag || "div").toUpperCase(),
    childNodes: [],
    parentNode: null,
    style: {},
    value: "",
    checked: false,
    disabled: false,
    offsetWidth: 80,
    offsetLeft: 8,
    _listeners: {},
    dataset: new Proxy({}, {
      get(_t, prop) {
        const k = "data-" + String(prop).replace(/[A-Z]/g, (c) => "-" + c.toLowerCase());
        return _attrs[k];
      },
      set(_t, prop, val) {
        const k = "data-" + String(prop).replace(/[A-Z]/g, (c) => "-" + c.toLowerCase());
        _attrs[k] = String(val);
        return true;
      },
    }),
    classList: {
      add(...cls) { cls.forEach((c) => { if (c) _cls.add(c); }); _attrs.class = Array.from(_cls).join(" "); },
      remove(...cls) { cls.forEach((c) => _cls.delete(c)); _attrs.class = Array.from(_cls).join(" "); },
      toggle(c, force) {
        if (force === undefined) {
          if (_cls.has(c)) _cls.delete(c); else _cls.add(c);
        } else if (force) _cls.add(c); else _cls.delete(c);
        _attrs.class = Array.from(_cls).join(" ");
      },
      contains(c) { return _cls.has(c); },
    },
    get children() { return this.childNodes.filter((n) => n.nodeType === 1); },
    get options() { return this.querySelectorAll("option"); },
    get attributes() { return _attrs; },
    get id() { return _attrs.id || ""; },
    set id(v) { _attrs.id = String(v); },
    get className() { return _attrs.class || ""; },
    set className(v) {
      _cls.clear();
      String(v || "").split(/\s+/).filter(Boolean).forEach((c) => _cls.add(c));
      _attrs.class = Array.from(_cls).join(" ");
    },
    get hidden() { return Object.prototype.hasOwnProperty.call(_attrs, "hidden"); },
    set hidden(v) { if (v) _attrs.hidden = ""; else delete _attrs.hidden; },
    setAttribute(k, v) {
      const key = String(k);
      if (key === "class") { this.className = v; return; }
      if (key === "value") { this.value = String(v); }
      if (key === "checked") { this.checked = true; }
      if (key === "disabled") { this.disabled = true; }
      _attrs[key] = String(v);
    },
    removeAttribute(k) {
      delete _attrs[String(k)];
      if (k === "disabled") this.disabled = false;
      if (k === "checked") this.checked = false;
    },
    getAttribute(k) { return Object.prototype.hasOwnProperty.call(_attrs, k) ? _attrs[k] : null; },
    hasAttribute(k) { return Object.prototype.hasOwnProperty.call(_attrs, k); },
    addEventListener(ev, fn) { (this._listeners[ev] = this._listeners[ev] || []).push(fn); },
    removeEventListener() {},
    dispatchEvent(ev) {
      const event = Object.assign({ target: this, preventDefault() {}, stopPropagation() {} }, ev);
      let cur = this;
      while (cur) {
        const list = (cur._listeners && cur._listeners[event.type]) || [];
        for (const fn of list) fn.call(cur, event);
        cur = cur.parentNode;
      }
    },
    click() { this.dispatchEvent({ type: "click" }); },
    appendChild(child) {
      if (child.parentNode && child.parentNode.childNodes) {
        const idx = child.parentNode.childNodes.indexOf(child);
        if (idx >= 0) child.parentNode.childNodes.splice(idx, 1);
      }
      child.parentNode = this;
      this.childNodes.push(child);
      return child;
    },
    insertBefore(child, ref) {
      if (child.parentNode && child.parentNode.childNodes) {
        const idx = child.parentNode.childNodes.indexOf(child);
        if (idx >= 0) child.parentNode.childNodes.splice(idx, 1);
      }
      child.parentNode = this;
      const rIdx = ref ? this.childNodes.indexOf(ref) : -1;
      if (rIdx >= 0) this.childNodes.splice(rIdx, 0, child);
      else this.childNodes.push(child);
      return child;
    },
    removeChild(child) {
      const idx = this.childNodes.indexOf(child);
      if (idx >= 0) {
        this.childNodes.splice(idx, 1);
        child.parentNode = null;
      }
      return child;
    },
    remove() { if (this.parentNode) this.parentNode.removeChild(this); },
    contains(other) {
      let cur = other;
      while (cur) {
        if (cur === this) return true;
        cur = cur.parentNode;
      }
      return false;
    },
    closest(sel) {
      let cur = this;
      while (cur && cur.nodeType === 1) {
        if (matchesSelector(cur, sel)) return cur;
        cur = cur.parentNode;
      }
      return null;
    },
    querySelector(sel) { return this.querySelectorAll(sel)[0] || null; },
    querySelectorAll(sel) {
      const out = [];
      const walk = (node) => {
        for (const c of node.children || []) {
          if (matchesSelector(c, sel)) out.push(c);
          walk(c);
        }
      };
      walk(this);
      return out;
    },
    get textContent() {
      return this.childNodes.map((n) => (n.nodeType === 3 ? n.textContent : (n.nodeType === 1 ? n.textContent : ""))).join("");
    },
    set textContent(v) {
      this.childNodes.forEach((c) => { c.parentNode = null; });
      this.childNodes = [];
      if (v !== "" && v != null) this.appendChild(makeText(v));
    },
  };
  Object.defineProperty(el, "innerHTML", {
    get() { return this._rawHtml || this.textContent; },
    set(html) {
      this._rawHtml = String(html || "");
      this.childNodes.forEach((c) => { c.parentNode = null; });
      this.childNodes = [];
      parseHtmlInto(this, this._rawHtml);
    },
  });
  return el;
}

function parseHtmlInto(container, html) {
  const stack = [container];
  const tokenRe = /<!--([\s\S]*?)-->|<\/([a-zA-Z0-9_-]+)\s*>|<([a-zA-Z0-9_-]+)([^>]*?)(\/?)>|([^<]+)/g;
  let m;
  while ((m = tokenRe.exec(html)) !== null) {
    const parent = stack[stack.length - 1];
    if (m[1] !== undefined) {
      parent.appendChild(makeComment(m[1]));
    } else if (m[2] !== undefined) {
      const closeTag = m[2].toUpperCase();
      for (let i = stack.length - 1; i >= 1; i -= 1) {
        if (stack[i].tagName === closeTag) {
          stack.length = i;
          break;
        }
      }
    } else if (m[3] !== undefined) {
      const tag = m[3].toLowerCase();
      const attrs = parseAttrs(m[4] || "");
      const selfClosing = m[5] === "/" || VOID_TAGS.has(tag);
      const node = makeEl(tag);
      for (const [k, v] of Object.entries(attrs)) {
        node.setAttribute(k, v);
      }
      parent.appendChild(node);
      if (!selfClosing) stack.push(node);
    } else if (m[6] !== undefined) {
      parent.appendChild(makeText(m[6]));
    }
  }
}
"""


def test_views_simples_real_dom_and_compact_cards() -> None:
    node_exe = shutil.which("node")
    if not node_exe:
        pytest.skip("node executable not available")

    bundle_path = Path(__file__).resolve().parent.parent / "ui" / "pulse_app.js"
    assert bundle_path.exists(), "ui/pulse_app.js must exist"

    script = _MINI_DOM_JS + r"""
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const rootEl = makeEl("div");
const storage = {};
const simCalls = [];
const settingsCalls = [];

const origDateNow = Date.now;
let fakeNowOffset = 0;
const sandbox = {
  Date: Object.assign(function (...args) { return args.length ? new Date(...args) : new Date(origDateNow() + fakeNowOffset); }, {
    now: () => origDateNow() + fakeNowOffset,
    parse: Date.parse,
    UTC: Date.UTC,
  }),
  window: {
    localStorage: {
      getItem: (k) => (k in storage ? storage[k] : null),
      setItem: (k, v) => { storage[k] = String(v); },
    },
    matchMedia: () => ({ matches: false, addEventListener: () => {} }),
    addEventListener: () => {},
    location: { search: "", pathname: "/aux" },
  },
  URLSearchParams,
  document: {
    documentElement: makeEl("html"),
    body: makeEl("body"),
    activeElement: null,
    createElement: (tag) => makeEl(tag),
    createComment: (text) => makeComment(text),
    getElementById: (id) => rootEl.querySelector("#" + id),
    querySelector: (s) => rootEl.querySelector(s),
    querySelectorAll: (s) => rootEl.querySelectorAll(s),
    addEventListener: () => {},
  },
  localStorage: {
    getItem: (k) => (k in storage ? storage[k] : null),
    setItem: (k, v) => { storage[k] = String(v); },
  },
  navigator: { clipboard: { writeText: async () => {} } },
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

// Build a realistic /api/global + chatState payload (zero fabricated fields)
const allCompactBlocks = internal.modeCatalog.getDefaultBlocks().map((b) => {
  const meta = internal.modeCatalog.getBlock(b.id);
  return {
    id: b.id,
    enabled: Boolean(meta && meta.hasCompact),
    variant: meta && meta.hasCompact ? "compact" : "full",
  };
});

const realState = {
  active_account_id: "acc_main",
  live_quota: [
    {
      account_id: "acc_main",
      label: "Conta Principal",
      windows: [
        { pool: "gemini", window_type: "5h", estimated_remaining_pct: 64, reset_remaining_sec: 7200 },
        { pool: "gemini", window_type: "weekly", estimated_remaining_pct: 82, reset_remaining_sec: 259200 },
      ],
    },
    {
      account_id: "acc_backup",
      label: "Conta Reserva",
      windows: [
        { pool: "gemini", window_type: "5h", estimated_remaining_pct: 100, reset_remaining_sec: 18000 },
        { pool: "gemini", window_type: "weekly", estimated_remaining_pct: 95, reset_remaining_sec: 345600 },
      ],
    },
  ],
  accounts: [
    { id: "acc_main", label: "Conta Principal", is_active: 1 },
    { id: "acc_backup", label: "Conta Reserva", is_active: 0 },
  ],
  predictions: {
    runway_by_pool: {
      gemini: { exhaust_minutes_p50: 190, hours_to_reset: 2.0, velocity_pct_per_hour_p50: 20 },
    },
    latest_chat_behavior: { turns_to_150k: 5 },
  },
  insights: [
    {
      badge: "Economia",
      severity: "warn",
      title: "Trocar para Hydrogen",
      body: "Tarefas simples podem usar modelo mais leve.",
      action_label: "Simular",
      action_target: "tab:planejar:sim",
    },
  ],
  kpis: {
    total_active_hours: 3.5,
    total_savings_quota_pct_5h: 14.2,
    total_savings_usd: 4.85,
    avg_cache_hit_ratio: 0.72,
    first_pass_rate: 0.91,
  },
  latest_chat: {
    conversation_id: "conv_123",
    context_compact_target_tokens: 150000,
    model_context_window: 1048576,
    turn0_tokens: 28000,
    contextReport: { used_tokens: 62000, limit_tokens: 1048576, used_pct: 5.9 },
  },
  settings: {
    popupMode: "compact",
    uiPrefs: {
      appMode: "simples",
      simples: { blocks: allCompactBlocks },
    },
  },
};

const handle = internal.app.mount({ rootEl, initialState: realState });
handle.transport.simulatePrompt = async (payload) => {
  simCalls.push(payload);
  return {
    recommended_model_id: "gemini-4-hydrogen",
    recommended_model_name: "Gemini 4 Hydrogen",
    refiner_status: payload.use_llm_refiner ? "ok" : "not_requested",
    models: [{ model_id: "gemini-4-hydrogen", display_name: "Gemini 4 Hydrogen", pool: "gemini", quota_5h_p50: 1.4, quota_5h_p85: 2.2 }],
  };
};
handle.transport.updateSettings = async (patch) => {
  settingsCalls.push(patch);
  return { settings: handle.state.settings };
};

// 1) Initial mount: #pane-simples visible, #pane-hoje hidden, mode switcher NOT hidden on narrow
const paneSimples = rootEl.querySelector("#pane-simples");
const paneHoje = rootEl.querySelector("#pane-hoje");
const switcher = rootEl.querySelector("#hdr-mode-switcher");
assert.ok(paneSimples && !paneSimples.hidden && paneSimples.classList.contains("active"), "#pane-simples must be active on mount");
assert.ok(paneHoje && paneHoje.hidden && !paneHoje.classList.contains("active"), "#pane-hoje must be hidden on mount");
assert.ok(switcher && !switcher.classList.contains("sp-hide-narrow"), "#hdr-mode-switcher must NOT have sp-hide-narrow");
const activeNavBtn = rootEl.querySelector("#app-nav .p-nav-btn.active");
assert.ok(activeNavBtn && activeNavBtn.getAttribute("data-tab") === "simples_home", "Meu Painel nav button must be active");

// 2) Verify all 6 compact cards rendered real data (zero NaN, zero crashes)
const homeText = rootEl.querySelector("#simples-home-list").textContent;
assert.ok(homeText.includes("Conta Principal"), "hoje_accounts_runway must render active account");
assert.ok(homeText.includes("64%"), "hoje_accounts_runway must render 5h quota %");
assert.ok(homeText.includes("82%"), "hoje_accounts_runway must render weekly quota %");
assert.ok(homeText.includes("Copiar /compact"), "hoje_chat_context must include Copiar /compact");
assert.ok(homeText.includes("Silenciar avisos de modelo (4h)"), "hoje_chat_context must include 4h snooze button");
assert.ok(homeText.includes("Estimar grátis") && homeText.includes("Análise profunda com IA"), "planejar_simulator must have free & AI buttons");
assert.ok(homeText.includes("Trocar para Hydrogen") || homeText.includes("Tarefas simples podem usar modelo mais leve."), "hoje_actions_now must render real insights");
assert.ok(homeText.includes("3h 30m"), "hoje_kpis must format total_active_hours");
assert.ok(homeText.includes("72%") && homeText.includes("91%"), "hoje_kpis must render cache & first pass %");
assert.ok(!homeText.includes("NaN") && !homeText.includes("undefined"), "Compact cards must not render NaN/undefined");

// 3) Compact simulator calls transport.simulatePrompt AND preserves textarea node across rerender()
const taBefore = rootEl.querySelector("[data-simples-sim-input]");
assert.ok(taBefore, "compact simulator textarea must exist");
taBefore.value = "Refatorar autenticacao OAuth";
taBefore.dispatchEvent({ type: "input" });
handle.rerender();
const taAfter = rootEl.querySelector("[data-simples-sim-input]");
assert.strictEqual(taBefore, taAfter, "rerender() must preserve simulator textarea node (no focus loss)");

const runBtn = rootEl.querySelector('[data-simples-sim-run="free"]');
assert.ok(runBtn, "free simulate button must exist");
runBtn.click();

setImmediate(() => {
  try {
    assert.strictEqual(simCalls.length, 1, "simulatePrompt must be called once");
    assert.strictEqual(simCalls[0].prompt_text, "Refatorar autenticacao OAuth");
    assert.strictEqual(simCalls[0].use_llm_refiner, false);
    const simResText = rootEl.querySelector("[data-simples-sim-result]").textContent;
    assert.ok(simResText.includes("Gemini 4 Hydrogen"), "compact simulator must render recommended model");

    // 2b) Layout attributes: compact chat context uses sleek bar layout
    const chatCard = rootEl.querySelector('[data-simples-block-id="hoje_chat_context"]');
    assert.ok(chatCard && chatCard.getAttribute("data-simples-layout") === "bar", "hoje_chat_context compact must use bar layout");

    // 2c) Anti-ping-pong race: stale refresh() while saveSimplesBlocks updateSettings is in-flight must NOT revert variant!
    let resolveSave;
    const origUpdate = handle.transport.updateSettings;
    handle.transport.updateSettings = () => new Promise((r) => { resolveSave = r; });
    handle.transport.getGlobal = async () => JSON.parse(JSON.stringify(realState)); // stale: all compact
    const fullBtn = rootEl.querySelector('[data-block-id="hoje_accounts_runway"][data-simples-variant="full"]');
    assert.ok(fullBtn, "Completa variant button must exist on hoje_accounts_runway");
    fullBtn.click();
    const accCardAfterClick = rootEl.querySelector('[data-simples-block-id="hoje_accounts_runway"]');
    assert.strictEqual(accCardAfterClick.getAttribute("data-simples-variant-active"), "full", "hoje_accounts_runway must immediately switch to full");
    assert.strictEqual(accCardAfterClick.getAttribute("data-simples-layout"), "full", "full variant must use full-width layout");

    // 4) Hide block -> Undo toast restores it
    handle.transport.updateSettings = origUpdate;
    const hideBtn = rootEl.querySelector('[data-simples-hide="hoje_kpis"]');
    assert.ok(hideBtn, "hide button must exist");
    hideBtn.click();
    assert.ok(!rootEl.querySelector('[data-simples-block-id="hoje_kpis"]'), "hidden block must disappear");
    const undoBtn = rootEl.querySelector("[data-toast-action]");
    assert.ok(undoBtn && undoBtn.textContent.includes("Desfazer"), "Hide must show Undo toast");
    undoBtn.click();
    assert.ok(rootEl.querySelector('[data-simples-block-id="hoje_kpis"]'), "Undo toast must restore hidden block");

    // 5) Configurar: renders 3 presets, search preserves input node & disables reorder buttons
    handle.openTab("simples_config");
    const presets = rootEl.querySelectorAll("[data-simples-preset]");
    assert.strictEqual(presets.length, 3, "Configurar must render all 3 presets");
    const searchBefore = rootEl.querySelector("[data-config-search]");
    assert.ok(searchBefore, "Configurar search input must exist");
    searchBefore.value = "cota";
    searchBefore.dispatchEvent({ type: "input" });
    const searchAfter = rootEl.querySelector("[data-config-search]");
    assert.strictEqual(searchBefore, searchAfter, "Typing in search must NOT replace search input node");
    const moveBtns = rootEl.querySelectorAll("[data-config-move]");
    assert.ok(moveBtns.length > 0 && moveBtns.every((b) => b.disabled), "Reorder buttons must be disabled while search filter is active");

    // 6) Verify stale refresh while save is in-flight keeps optimistic full variant, then after save+cooldown remote appMode syncs
    handle.openTab("simples_home");
    handle.refresh().then(() => {
      const accCardAfterStaleRefresh = rootEl.querySelector('[data-simples-block-id="hoje_accounts_runway"]');
      assert.strictEqual(accCardAfterStaleRefresh.getAttribute("data-simples-variant-active"), "full", "Stale refresh must NOT ping-pong block back to compact");
      if (resolveSave) resolveSave({ settings: handle.state.settings });
      return new Promise((r) => setImmediate(r));
    }).then(() => {
      fakeNowOffset += 5000; // advance past 1200ms cooldown
      handle.transport.getGlobal = async () => Object.assign({}, realState, {
        settings: {
          popupMode: "compact",
          uiPrefs: { appMode: "completo", dashboard: { activeTab: "planejar" }, simples: { blocks: allCompactBlocks } },
        },
      });
      return handle.refresh();
    }).then(() => {
      assert.strictEqual(handle.getAppMode(), "completo", "refresh() must sync remote appMode after cooldown");
      assert.strictEqual(handle.getState().settings.popupMode, "compact", "popupMode must remain untouched after sync");
      console.log("OK");
    }).catch((err) => {
      console.error(err);
      process.exit(1);
    });
  } catch (err) {
    console.error(err);
    process.exit(1);
  }
});
"""
    proc = subprocess.run(
        [node_exe, "-e", script],
        capture_output=True,
        text=True,
        env={**os.environ, "BUNDLE_PATH": str(bundle_path)},
        check=False,
    )
    assert proc.returncode == 0, f"Node test failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    assert "OK" in proc.stdout


def test_full_bundle_mode_switching_portal_and_no_duplicate_ids() -> None:
    node_exe = shutil.which("node")
    if not node_exe:
        pytest.skip("node executable not available")

    bundle_path = Path(__file__).resolve().parent.parent / "ui" / "pulse_app.js"
    assert bundle_path.exists(), "ui/pulse_app.js must exist"

    script = _MINI_DOM_JS + r"""
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const rootEl = makeEl("div");
const storage = {};
const origDateNow = Date.now;
let fakeNowOffset = 0;
const sandbox = {
  Date: Object.assign(function (...args) { return args.length ? new Date(...args) : new Date(origDateNow() + fakeNowOffset); }, {
    now: () => origDateNow() + fakeNowOffset,
    parse: Date.parse,
    UTC: Date.UTC,
  }),
  window: {
    localStorage: {
      getItem: (k) => (k in storage ? storage[k] : null),
      setItem: (k, v) => { storage[k] = String(v); },
    },
    matchMedia: () => ({ matches: false, addEventListener: () => {} }),
    addEventListener: () => {},
    location: { search: "", pathname: "/aux" },
  },
  URLSearchParams,
  document: {
    documentElement: makeEl("html"),
    body: makeEl("body"),
    activeElement: null,
    createElement: (tag) => makeEl(tag),
    createComment: (text) => makeComment(text),
    getElementById: (id) => rootEl.querySelector("#" + id),
    querySelector: (s) => rootEl.querySelector(s),
    querySelectorAll: (s) => rootEl.querySelectorAll(s),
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

function assertZeroDuplicateIds(label) {
  const ids = {};
  let count = 0;
  const walk = (node) => {
    if (node.nodeType === 1 && node.id) {
      assert.ok(!ids[node.id], `Duplicate id #${node.id} during ${label}`);
      ids[node.id] = true;
      count += 1;
    }
    for (const c of node.children || []) walk(c);
  };
  walk(rootEl);
  assert.ok(count >= 50, `Expected real parsed DOM with >=50 unique IDs during ${label}, found ${count}`);
}

const blocksWithPortals = internal.modeCatalog.getDefaultBlocks().map((b) => {
  if (b.id === "diag_performance" || b.id === "hoje_concurrency" || b.id === "hoje_accounts_runway") {
    return { id: b.id, enabled: true, variant: "full" };
  }
  return b;
});

const diagFixture = {
  generated_at: "2026-12-07T18:00:00Z",
  waste_anatomy: { total_usd: 12.5, waste_usd: 2.1, items: [] },
  drift: { quality_drifts: [], latency_drifts: [], quota_drifts: [] },
  context_action: { used_tokens: 45000, status: "ok", handoff_snippet: "/compact" },
  recurring_loops: [],
};

const handle = internal.app.mount({
  rootEl: rootEl,
  initialState: {
    diagnostics: diagFixture,
    _diagFetched: true,
    pool_concurrency: { total_active_primary: 0, total_active_workers: 0, window_minutes: 15 },
    settings: {
      popupMode: "compact",
      uiPrefs: {
        appMode: "simples",
        dashboard: { activeTab: "historico" },
        simples: { blocks: blocksWithPortals },
      },
    },
  },
});

// Verify real DOM portal moved diag_performance and hoje_concurrency into #simples-home-list
assertZeroDuplicateIds("initial simples with portals");
const homeList = rootEl.querySelector("#simples-home-list");
assert.ok(homeList.querySelector('[data-module-id="hoje_accounts_runway"]'), "hoje_accounts_runway must be portaled into Meu Painel");
assert.ok(homeList.querySelector('[data-module-id="hoje_concurrency"]'), "hoje_concurrency must be portaled into Meu Painel");
const portaledConc = homeList.querySelector("#pool-concurrency-card");
assert.ok(portaledConc && !portaledConc.hidden, "Portaled hoje_concurrency must stay visible even when 0 active chats");

// Trigger viewsDiagnostico render with updated diagnostics while diag_performance is portaled!
handle.state.diagnostics = Object.assign({}, diagFixture, { generated_at: "2026-12-07T18:05:00Z" });
internal.viewsDiagnostico.render(handle, handle.state);
handle.rerender();
assertZeroDuplicateIds("after diag_performance rebuild while portaled");
assert.strictEqual(rootEl.querySelectorAll('[data-module-id="diag_performance"]').length, 1, "Must have exactly 1 diag_performance node");
assert.ok(homeList.querySelector('[data-module-id="diag_performance"]'), "diag_performance must remain mounted in Meu Painel");

// Switch to Configurar -> Preferencias do App (portals ajustes_* modules)
handle.openTab("simples_config");
const prefsTabBtn = rootEl.querySelector('[data-config-sub="prefs"]');
assert.ok(prefsTabBtn, "Preferencias do App sub-tab button must exist");
prefsTabBtn.click();
assertZeroDuplicateIds("simples_config prefs with ajustes portals");
assert.ok(rootEl.querySelector('#simples-prefs-portal [data-module-id="ajustes_general"]'), "ajustes_general must be portaled in prefs");

// Mode switching cycle: simples -> completo -> avancado -> simples
["completo", "avancado", "simples"].forEach((mode) => {
  handle.setAppMode(mode);
  assertZeroDuplicateIds("mode=" + mode);
  if (mode === "completo") {
    const paneHoje = rootEl.querySelector("#pane-hoje");
    const paneSimples = rootEl.querySelector("#pane-simples");
    assert.ok(paneHoje && !paneHoje.hidden && paneHoje.classList.contains("active"), "Completo must unhide #pane-hoje");
    assert.ok(paneSimples && paneSimples.hidden, "Completo must hide #pane-simples");
    assert.ok(paneHoje.querySelector('[data-module-id="hoje_accounts_runway"]'), "Leaving Simples must restore portaled node to #pane-hoje");
  }
});

assert.strictEqual(handle.getState().settings.popupMode, "compact", "popupMode must remain untouched");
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





