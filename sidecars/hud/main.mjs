// Unified Sidecar for agy-pulse (aux_pane + loopback HTTP API + Popup launcher).
//
// SOLE owner of SIDECAR_UI_ENTRYPOINT_AUX_PANE.
// Keeps read-only GetAvailableModels catalog refresh (10-min TTL) from desktop-context;
// NEVER calls GetUserStatus or any quota/auth endpoint.

import { execFile, spawn } from 'node:child_process';
import { existsSync, mkdirSync, readFileSync, statSync, writeFileSync } from 'node:fs';
import http from 'node:http';
import https from 'node:https';
import { homedir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const PLUGIN_ROOT = resolve(HERE, '..', '..');
const QUERIES_SCRIPT = join(PLUGIN_ROOT, 'core', 'queries.py');
const CONTEXT_SCRIPT = join(HERE, 'context_report.py');
const POPUP_SCRIPT = join(HERE, 'hud_popup.py');
const DEFAULT_UI_DIR = join(PLUGIN_ROOT, 'ui');

const GEMINI_DIR = process.env.ANTIGRAVITY_GEMINI_DIR || join(homedir(), '.gemini');
const CONVERSATIONS_DIR = join(GEMINI_DIR, 'antigravity', 'conversations');
const CANONICAL_DATA_DIR = join(homedir(), '.gemini', 'antigravity', 'plugin_data', 'agy-pulse');
const CATALOG_DIR = process.env.ANTIGRAVITY_EXECUTABLE_DATA_DIR || CANONICAL_DATA_DIR;
const CATALOG_PATH = join(CATALOG_DIR, 'model-catalog.json');
const CATALOG_TTL_MS = 10 * 60 * 1000;
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

// --- Python discovery ---------------------------------------------------------

const PYTHON_CANDIDATES = process.platform === 'win32'
  ? [['python', []], ['py', ['-3']], ['python3', []]]
  : [['python3', []], ['python', []]];
let cachedPython = null;

function runExec(cmd, args, { timeout = 15000, env = process.env, stdinText = null } = {}) {
  return new Promise((resolvePromise, reject) => {
    const child = execFile(
      cmd,
      args,
      {
        timeout,
        maxBuffer: 16 * 1024 * 1024,
        env: { ...env, PYTHONIOENCODING: 'utf-8' },
        windowsHide: true,
      },
      (err, stdout, stderr) => {
        if (err) {
          reject(new Error((stderr || stdout || err.message).trim()));
          return;
        }
        resolvePromise(stdout);
      },
    );
    if (stdinText !== null && child.stdin) {
      child.stdin.write(stdinText);
      child.stdin.end();
    }
  });
}

async function findSystemPython() {
  if (cachedPython) return cachedPython;
  for (const [cmd, pre] of PYTHON_CANDIDATES) {
    try {
      const out = await runExec(cmd, [...pre, '--version'], { timeout: 5000 });
      if (/^Python 3\./.test(out.trim())) {
        cachedPython = { cmd, pre };
        return cachedPython;
      }
    } catch {
      // Try next candidate
    }
  }
  throw new Error('Python 3 not found on PATH.');
}

async function findPopupPython() {
  const venvPy = process.platform === 'win32'
    ? join(PLUGIN_ROOT, '.venv', 'Scripts', 'python.exe')
    : join(PLUGIN_ROOT, '.venv', 'bin', 'python');
  if (existsSync(venvPy)) {
    return { cmd: venvPy, pre: [] };
  }
  return findSystemPython();
}

// --- Read-only GetAvailableModels catalog refresh -----------------------------

let catalogFetchedAt = 0;

function lsRequest(method, body) {
  const addr = (process.env.ANTIGRAVITY_LS_ADDRESS || '').trim();
  const csrf = (process.env.ANTIGRAVITY_CSRF_TOKEN || '').trim();
  if (!addr || !csrf) return Promise.reject(new Error('no language server address'));
  const base = new URL(addr.startsWith('http') ? addr : `http://${addr}`);
  const data = JSON.stringify(body);
  const transport = base.protocol === 'https:' ? https : http;
  return new Promise((resolvePromise, reject) => {
    const req = transport.request(
      {
        hostname: base.hostname,
        port: base.port,
        path: `/exa.language_server_pb.LanguageServerService/${method}`,
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Connect-Protocol-Version': '1',
          'x-codeium-csrf-token': csrf,
          'Content-Length': Buffer.byteLength(data),
        },
        timeout: 5000,
        rejectUnauthorized: false,
      },
      (res) => {
        let text = '';
        res.on('data', (chunk) => { text += chunk; });
        res.on('end', () => {
          if (res.statusCode < 200 || res.statusCode >= 300) {
            reject(new Error(`${method}: HTTP ${res.statusCode}`));
            return;
          }
          try {
            resolvePromise(JSON.parse(text));
          } catch (err) {
            reject(err);
          }
        });
      },
    );
    req.on('timeout', () => req.destroy(new Error(`${method}: timeout`)));
    req.on('error', reject);
    req.end(data);
  });
}

export async function refreshCatalog() {
  if (Date.now() - catalogFetchedAt < CATALOG_TTL_MS && existsSync(CATALOG_PATH)) return;
  catalogFetchedAt = Date.now();
  try {
    const resp = await lsRequest('GetAvailableModels', {
      metadata: { ideName: 'antigravity', extensionName: 'antigravity' },
    });
    const models = resp?.response?.models || resp?.models || {};
    const catalog = {};
    for (const [id, m] of Object.entries(models)) {
      const maxTokens = Number(m?.maxTokens) || 0;
      if (maxTokens > 0) {
        catalog[id] = { maxTokens, displayName: m.displayName || '' };
      }
    }
    if (Object.keys(catalog).length > 0) {
      mkdirSync(CATALOG_DIR, { recursive: true });
      writeFileSync(CATALOG_PATH, JSON.stringify(catalog));
    }
  } catch {
    // Fallback silently to local model-matrix.json limits
  }
}

// --- Context report helper ----------------------------------------------------

const contextCache = new Map();

function workspacePathFromUri(uri) {
  if (!uri || !uri.startsWith('file:')) return '';
  let p = decodeURIComponent(uri.replace(/^file:\/\//, ''));
  if (/^\/[A-Za-z]:/.test(p)) p = p.slice(1);
  return p;
}

function fileStamp(filePath) {
  try {
    const s = statSync(filePath);
    return `${s.mtimeMs}:${s.size}`;
  } catch {
    return '-';
  }
}

async function getContextReport(conversationId, workspaceUri) {
  if (!UUID_RE.test(conversationId || '')) {
    return { error: 'no-conversation' };
  }
  const convDb = join(CONVERSATIONS_DIR, `${conversationId}.db`);
  if (!existsSync(convDb)) {
    return { error: 'no-database' };
  }
  await refreshCatalog();
  const workspace = workspacePathFromUri(workspaceUri);
  const cacheKey = [
    fileStamp(convDb),
    fileStamp(`${convDb}-wal`),
    workspace,
    fileStamp(CATALOG_PATH),
  ].join('|');
  const hit = contextCache.get(conversationId);
  if (hit && hit.key === cacheKey) return hit.report;

  const { cmd, pre } = await findSystemPython();
  const args = [...pre, CONTEXT_SCRIPT, '--db', convDb, '--json'];
  if (existsSync(CATALOG_PATH)) args.push('--model-catalog', CATALOG_PATH);
  if (workspace) args.push('--workspace', workspace);
  const out = await runExec(cmd, args, { timeout: 20000 });
  const parsed = { ...JSON.parse(out), updatedAt: new Date().toISOString() };
  contextCache.set(conversationId, { key: cacheKey, report: parsed });
  return parsed;
}

// --- core/queries.py persistent warm worker pool ------------------------------

const MAX_WORKERS_PER_ENV = 3;
const queryWorkerPools = new Map();
let nextWorkerReqId = 1;

function _envPoolKey(envOverrides = {}) {
  const keys = Object.keys(envOverrides || {}).sort();
  if (!keys.length) return 'default';
  return keys.map((k) => `${k}=${String(envOverrides[k] ?? '')}`).join('\u0000');
}

function _spawnQueryWorker(py, envOverrides) {
  const env = { ...process.env, ...envOverrides, PYTHONIOENCODING: 'utf-8', PYTHONUNBUFFERED: '1' };
  const child = spawn(py.cmd, [...py.pre, QUERIES_SCRIPT, 'worker'], {
    env,
    stdio: ['pipe', 'pipe', 'pipe'],
    windowsHide: true,
  });
  const w = {
    child,
    busy: false,
    dead: false,
    buf: '',
    stderr: '',
    current: null,
  };
  const failCurrent = (err) => {
    const cur = w.current;
    w.current = null;
    w.busy = false;
    if (cur) {
      if (cur.timer) clearTimeout(cur.timer);
      cur.reject(err);
    }
  };
  child.stdout.setEncoding('utf8');
  child.stdout.on('data', (chunk) => {
    w.buf += chunk;
    let nl;
    while ((nl = w.buf.indexOf('\n')) !== -1) {
      const line = w.buf.slice(0, nl).trim();
      w.buf = w.buf.slice(nl + 1);
      if (!line) continue;
      const cur = w.current;
      if (!cur) continue;
      w.current = null;
      w.busy = false;
      if (cur.timer) clearTimeout(cur.timer);
      try {
        const msg = JSON.parse(line);
        if (msg && msg.ok) {
          cur.resolve(msg.result);
        } else {
          cur.reject(new Error((msg && msg.error) || 'Worker query error'));
        }
      } catch (parseErr) {
        cur.reject(parseErr);
      }
      if (cur.onDone) cur.onDone();
    }
  });
  child.stderr.setEncoding('utf8');
  child.stderr.on('data', (chunk) => {
    w.stderr = (w.stderr + chunk).slice(-2000);
  });
  const markDead = (reason) => {
    if (w.dead) return;
    w.dead = true;
    failCurrent(new Error(reason || w.stderr.trim() || 'Query worker exited'));
  };
  child.on('error', (err) => markDead(err.message));
  child.on('exit', () => markDead('Query worker exited'));
  return w;
}

function shutdownQueryWorkers(envOverrides = null) {
  const targetKey = envOverrides ? _envPoolKey(envOverrides) : null;
  for (const [k, pool] of queryWorkerPools.entries()) {
    if (targetKey && k !== targetKey) continue;
    for (const w of pool.workers) {
      w.dead = true;
      try { w.child.stdin.end(); } catch { /* ignore */ }
      try { w.child.kill(); } catch { /* ignore */ }
    }
    pool.workers.length = 0;
    while (pool.queue.length) {
      const item = pool.queue.shift();
      if (item && item.reject) item.reject(new Error('Query worker pool shut down'));
    }
    queryWorkerPools.delete(k);
  }
}

process.on('exit', () => shutdownQueryWorkers());

async function runQuery(cmdName, payload = {}, envOverrides = {}) {
  const py = await findSystemPython();
  const key = _envPoolKey(envOverrides);
  let pool = queryWorkerPools.get(key);
  if (!pool) {
    pool = { workers: [], queue: [] };
    queryWorkerPools.set(key, pool);
  }

  const dispatchNext = () => {
    pool.workers = pool.workers.filter((w) => !w.dead && w.child.exitCode === null);
    while (pool.queue.length > 0) {
      let worker = pool.workers.find((w) => !w.busy && !w.dead);
      if (!worker && pool.workers.length < MAX_WORKERS_PER_ENV) {
        worker = _spawnQueryWorker(py, envOverrides);
        pool.workers.push(worker);
      }
      if (!worker) break;
      const task = pool.queue.shift();
      worker.busy = true;
      const reqId = nextWorkerReqId++;
      const timer = setTimeout(() => {
        if (worker.current && worker.current.id === reqId) {
          worker.dead = true;
          try { worker.child.kill(); } catch { /* ignore */ }
          const cur = worker.current;
          worker.current = null;
          worker.busy = false;
          cur.reject(new Error(`Query timeout: ${task.cmdName}`));
          dispatchNext();
        }
      }, 25000);
      if (typeof timer.unref === 'function') timer.unref();
      worker.current = {
        id: reqId,
        resolve: task.resolve,
        reject: task.reject,
        timer,
        onDone: dispatchNext,
      };
      try {
        worker.child.stdin.write(`${JSON.stringify({ id: reqId, cmd: task.cmdName, payload: task.payload || {} })}\n`);
      } catch (writeErr) {
        clearTimeout(timer);
        worker.current = null;
        worker.busy = false;
        worker.dead = true;
        try { worker.child.kill(); } catch { /* ignore */ }
        task.reject(writeErr);
      }
    }
  };

  return new Promise((resolvePromise, rejectPromise) => {
    pool.queue.push({ cmdName, payload, resolve: resolvePromise, reject: rejectPromise });
    dispatchNext();
  });
}

// --- Popup process manager ----------------------------------------------------

let popupChild = null;

async function togglePopup(hudUrl, envOverrides = {}) {
  if (popupChild && popupChild.exitCode === null && !popupChild.killed) {
    try {
      popupChild.kill();
    } catch {
      // ignore
    }
    popupChild = null;
    return { ok: true, action: 'closed' };
  }
  if (!existsSync(POPUP_SCRIPT)) {
    return { ok: false, action: 'missing_script' };
  }
  const { cmd, pre } = await findPopupPython();
  popupChild = spawn(cmd, [...pre, POPUP_SCRIPT, '--url', hudUrl], {
    env: { ...process.env, ...envOverrides },
    detached: false,
    stdio: 'ignore',
    windowsHide: true,
  });
  popupChild.on('exit', () => {
    popupChild = null;
  });
  return { ok: true, action: 'launched', pid: popupChild.pid };
}

const REFRESH_MODELS_PROMPT =
  'Execute the --refresh-models protocol described in '
  + 'skills/model-cost-router/references/refresh-models-protocol.md: '
  + 'verify current model availability, pricing, Pareto frontier, and update both '
  + 'skills/model-cost-router/references/model-matrix.md and '
  + 'skills/model-cost-router/references/model-matrix.json.';

async function startModelRefresh(_projectId = '') {
  // Never spawn background conversations automatically; return the copyable prompt
  // so the user runs --refresh-models explicitly when desired.
  return {
    started: false,
    reason: 'manual_trigger_only',
    fallbackPrompt: REFRESH_MODELS_PROMPT,
  };
}

// --- HTTP helpers -------------------------------------------------------------

function readJsonBody(req, maxBytes = 2 * 1024 * 1024) {
  return new Promise((resolvePromise, reject) => {
    let raw = '';
    let receivedBytes = 0;
    req.on('data', (chunk) => {
      receivedBytes += Buffer.isBuffer(chunk) ? chunk.length : Buffer.byteLength(String(chunk));
      if (receivedBytes > maxBytes) {
        reject(new Error('Request body too large'));
        return;
      }
      raw += chunk;
    });
    req.on('end', () => {
      if (!raw.trim()) {
        resolvePromise({});
        return;
      }
      try {
        resolvePromise(JSON.parse(raw));
      } catch (err) {
        reject(new Error(`Invalid JSON body: ${err.message}`));
      }
    });
    req.on('error', reject);
  });
}

function sendJson(res, statusCode, data) {
  const body = JSON.stringify(data);
  res.writeHead(statusCode, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
  });
  res.end(body);
}

function serveStaticFile(res, filePath, contentType) {
  if (!existsSync(filePath)) {
    res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
    res.end('Not found');
    return;
  }
  res.writeHead(200, {
    'Content-Type': contentType,
    'Cache-Control': 'no-store',
  });
  res.end(readFileSync(filePath));
}

// --- Loopback HTTP server -----------------------------------------------------

export async function startLoopbackServer(options = {}) {
  const {
    port = 0,
    dbPath = null,
    settingsPath = null,
    runtimeStatePath = process.env.AGY_PULSE_RUNTIME_STATE || join(CANONICAL_DATA_DIR, 'runtime_state.json'),
    uiDir = DEFAULT_UI_DIR,
    autoLaunchPopup = false,
  } = options;

  const envOverrides = {};
  if (dbPath) envOverrides.AGY_PULSE_DB = dbPath;
  if (settingsPath) envOverrides.AGY_PULSE_SETTINGS = settingsPath;
  if (runtimeStatePath) envOverrides.AGY_PULSE_RUNTIME_STATE = runtimeStatePath;

  let boundUrl = '';
  let activeChat = { conversationId: '', workspace: '', updatedAt: 0 };

  function updateActiveChat(conversationId, workspaceUri, notify = true) {
    const cid = String(conversationId || '').trim();
    const ws = String(workspaceUri || '').trim();
    if (!cid) return false;
    const changed = cid !== activeChat.conversationId || (ws && ws !== activeChat.workspace);
    if (changed) {
      activeChat = {
        conversationId: cid,
        workspace: ws || activeChat.workspace,
        updatedAt: Date.now(),
      };
      if (notify && typeof broadcastSync === 'function') {
        broadcastSync('active_chat');
      }
    }
    return changed;
  }

  let lastResolvedChatId = '';
  const inFlightGlobal = new Map();
  let cachedGlobal = { key: '', ts: 0, data: null };

  const handlers = {
    async chat(conversationId, workspaceUri) {
      const incomingCid = String(conversationId || '').trim();
      const incomingWs = String(workspaceUri || '').trim();
      const effectiveCid = incomingCid || activeChat.conversationId || '';
      const effectiveWs = incomingWs || activeChat.workspace || '';
      const chatPromise = runQuery(
        'chat-state',
        { conversation_id: effectiveCid },
        envOverrides,
      );
      const earlyReportPromise = effectiveCid && UUID_RE.test(effectiveCid)
        ? getContextReport(effectiveCid, effectiveWs).catch((err) => ({ error: 'failed', message: err.message }))
        : null;
      const chatState = await chatPromise;
      const resolvedId = chatState.conversation_id || effectiveCid || '';
      if (resolvedId && UUID_RE.test(resolvedId)) lastResolvedChatId = resolvedId;
      let contextReport = { error: 'no-conversation' };
      if (resolvedId) {
        if (earlyReportPromise && resolvedId === effectiveCid) {
          contextReport = await earlyReportPromise;
        } else {
          try {
            contextReport = await getContextReport(resolvedId, effectiveWs);
          } catch (err) {
            contextReport = { error: 'failed', message: err.message };
          }
        }
      }
      return {
        ...chatState,
        contextReport,
        host_active_conversation_id: activeChat.conversationId || '',
      };
    },
    async setActiveChat(body) {
      const cid = String(body?.conversationId || body?.conversation_id || '').trim();
      const ws = String(body?.workspace || body?.workspaceUri || '').trim();
      const changed = updateActiveChat(cid, ws, true);
      return { ok: true, changed, activeChat };
    },
    async global(conversationId = '') {
      const cid = String(conversationId || '').trim();
      const stamp = typeof currentSyncStamp === 'function' ? currentSyncStamp() : '';
      const cacheKey = `${cid}|${stamp}`;
      if (cachedGlobal.data && cachedGlobal.key === cacheKey && (Date.now() - cachedGlobal.ts) < 2500) {
        return cachedGlobal.data;
      }
      if (inFlightGlobal.has(cacheKey)) {
        return inFlightGlobal.get(cacheKey);
      }
      const p = runQuery('global-state', cid ? { conversation_id: cid } : {}, envOverrides)
        .then((res) => {
          const latestCid = res?.latest_chat?.conversation_id || '';
          if (latestCid && UUID_RE.test(latestCid)) lastResolvedChatId = latestCid;
          cachedGlobal = { key: cacheKey, ts: Date.now(), data: res };
          return res;
        })
        .finally(() => {
          inFlightGlobal.delete(cacheKey);
        });
      inFlightGlobal.set(cacheKey, p);
      return p;
    },
    async accountsList() {
      return runQuery('accounts-list', {}, envOverrides);
    },
    async switchAccount(body) {
      return runQuery('switch-account', body, envOverrides);
    },
    async upsertAccount(body) {
      return runQuery('upsert-account', body, envOverrides);
    },
    async calibrateQuota(body) {
      return runQuery('calibrate-quota', body, envOverrides);
    },
    async deleteCalibration(body) {
      return runQuery('delete-calibration', body, envOverrides);
    },
    async updateSettings(body) {
      return runQuery('update-settings', body, envOverrides);
    },
    async popupToggle() {
      return togglePopup(`${boundUrl}/hud`, envOverrides);
    },
    async startModelRefresh(body) {
      const mm = await runQuery('model-matrix', { include_legacy: false, days: 60 }, envOverrides).catch(() => null);
      const base = await startModelRefresh(body?.projectId || body?.project_id || '');
      if (mm && typeof mm.refresh_prompt === 'string' && mm.refresh_prompt.trim()) {
        return { ...base, fallbackPrompt: mm.refresh_prompt };
      }
      return base;
    },
    async modelMatrix(opts) {
      return runQuery('model-matrix', opts || {}, envOverrides);
    },
    async resetModelMatrix() {
      return runQuery('model-matrix-reset', {}, envOverrides);
    },
    async recommendation(body) {
      return runQuery('recommendation', body || {}, envOverrides);
    },
    async previewPriceSync(body) {
      return runQuery('preview-price-sync', body || {}, envOverrides);
    },
    async applyPriceSync(body) {
      return runQuery('apply-price-sync', body || {}, envOverrides);
    },
    async runRollup(body) {
      return runQuery('run-rollup', body || {}, envOverrides);
    },
    async explore(body) {
      return runQuery('explore', body || {}, envOverrides);
    },
    async longTerm(body) {
      return runQuery('long-term', body || {}, envOverrides);
    },
    async routingProfile(body) {
      return runQuery('routing-profile', body || {}, envOverrides);
    },
    async resolveQuotaAnomaly(body) {
      return runQuery('resolve-quota-anomaly', body || {}, envOverrides);
    },
    async taskFeedback(body) {
      return runQuery('task-feedback', body || {}, envOverrides);
    },
    async notificationAction(body) {
      return runQuery('notification-action', body || {}, envOverrides);
    },
    async predictOverview(body) {
      return runQuery('predict-overview', body || {}, envOverrides);
    },
    async predictSimulate(body) {
      return runQuery('predict-simulate', body || {}, envOverrides);
    },
    async predictTestRefiner(body) {
      return runQuery('predict-test-refiner', body || {}, envOverrides);
    },
    async predictRefineHistory(body) {
      return runQuery('predict-refine-history', body || {}, envOverrides);
    },
    async predictAiAnalyses(body) {
      return runQuery('predict-ai-analyses', body || {}, envOverrides);
    },
    async predictRateAiAnalysis(body) {
      return runQuery('predict-rate-ai-analysis', body || {}, envOverrides);
    },
    async diagnostics(body) {
      const req = body && typeof body === 'object' ? { ...body } : {};
      const effectiveCid = String(req.conversation_id || activeChat.conversationId || lastResolvedChatId || '').trim();
      const effectiveWs = String(req.workspace || activeChat.workspace || '').trim();
      if (effectiveCid && !req.conversation_id) req.conversation_id = effectiveCid;
      if (effectiveCid && UUID_RE.test(effectiveCid) && !req.context_report) {
        try {
          const cr = await getContextReport(effectiveCid, effectiveWs);
          if (cr && !cr.error) req.context_report = cr;
        } catch {
          // Proceed without live context_report if unavailable
        }
      }
      return runQuery('diagnostics', req, envOverrides);
    },
    async scheduler(body) {
      return runQuery('scheduler', body || {}, envOverrides);
    },
    async snoozeChat(body) {
      return runQuery('snooze-chat', body || {}, envOverrides);
    },
    async updateStatus(body) {
      return runQuery('update-status', body || {}, envOverrides);
    },
    async updateCheck(body) {
      return runQuery('update-check', body || {}, envOverrides);
    },
    async updateApply(body) {
      return runQuery('update-apply', body || {}, envOverrides);
    },
    async testOsNotification(body) {
      return runQuery('test-os-notify', body || {}, envOverrides);
    },
  };

  const server = http.createServer(async (req, res) => {
    try {
      const parsed = new URL(req.url || '/', 'http://127.0.0.1');
      const pathname = parsed.pathname;
      const method = (req.method || 'GET').toUpperCase();

      if (method === 'GET' && pathname === '/health') {
        sendJson(res, 200, { ok: true, pid: process.pid, url: boundUrl });
        return;
      }
      if (method === 'GET' && (pathname === '/hud' || pathname === '/hud.html')) {
        serveStaticFile(res, join(uiDir, 'hud.html'), 'text/html; charset=utf-8');
        return;
      }
      if (method === 'GET' && (pathname === '/aux' || pathname === '/aux.html')) {
        serveStaticFile(res, join(uiDir, 'aux_pane.html'), 'text/html; charset=utf-8');
        return;
      }
      if (method === 'GET' && pathname === '/tokens.css') {
        serveStaticFile(res, join(uiDir, 'tokens.css'), 'text/css; charset=utf-8');
        return;
      }
      if (method === 'GET' && pathname === '/pulse_app.js') {
        serveStaticFile(res, join(uiDir, 'pulse_app.js'), 'application/javascript; charset=utf-8');
        return;
      }
      if (method === 'GET' && pathname === '/favicon.ico') {
        serveStaticFile(res, join(PLUGIN_ROOT, 'assets', 'agy_pulse.ico'), 'image/x-icon');
        return;
      }
      if (method === 'GET' && pathname.startsWith('/assets/sounds/')) {
        const rawName = pathname.slice('/assets/sounds/'.length);
        const ALLOWED_SOUNDS = new Set(['soft.wav', 'chime.wav', 'double.wav', 'glass.wav', 'bong.wav', 'urgent.wav']);
        if (!ALLOWED_SOUNDS.has(rawName)) {
          sendJson(res, 404, { ok: false, error: 'sound_not_found' });
          return;
        }
        serveStaticFile(res, join(PLUGIN_ROOT, 'assets', 'sounds', rawName), 'audio/wav');
        return;
      }
      if (method === 'GET' && pathname === '/preload.js') {
        res.writeHead(200, { 'Content-Type': 'application/javascript; charset=utf-8', 'Cache-Control': 'no-store' });
        res.end('// loopback preload stub\n');
        return;
      }
      if (method === 'GET' && pathname === '/api/chat') {
        const convId = parsed.searchParams.get('conversationId') || '';
        const ws = parsed.searchParams.get('workspace') || '';
        sendJson(res, 200, await handlers.chat(convId, ws));
        return;
      }
      if (method === 'POST' && pathname === '/api/chat') {
        const body = await readJsonBody(req);
        const convId = String(body?.conversationId || body?.conversation_id || '').trim();
        const ws = String(body?.workspace || body?.workspaceUri || '').trim();
        sendJson(res, 200, await handlers.chat(convId, ws));
        return;
      }
      if (method === 'POST' && pathname === '/api/active-chat') {
        sendJson(res, 200, await handlers.setActiveChat(await readJsonBody(req)));
        return;
      }
      if (method === 'GET' && pathname === '/api/global') {
        const convId = parsed.searchParams.get('conversation_id') || parsed.searchParams.get('conversationId') || '';
        const out = await handlers.global(convId);
        lastWatchedStamp = currentSyncStamp();
        sendJson(res, 200, out);
        return;
      }
      if (method === 'GET' && pathname === '/api/sync-version') {
        sendJson(res, 200, { version: currentSyncStamp() });
        return;
      }
      if (method === 'GET' && pathname === '/api/events') {
        res.writeHead(200, {
          'Content-Type': 'text/event-stream; charset=utf-8',
          'Cache-Control': 'no-cache, no-transform',
          Connection: 'keep-alive',
          'Access-Control-Allow-Origin': '*',
        });
        res.write(`event: sync\ndata: ${JSON.stringify({ reason: 'connected', version: currentSyncStamp() })}\n\n`);
        sseClients.add(res);
        req.on('close', () => { sseClients.delete(res); });
        return;
      }
      if (method === 'GET' && pathname === '/api/accounts') {
        sendJson(res, 200, await handlers.accountsList());
        return;
      }
      if (method === 'POST' && pathname === '/api/accounts/switch') {
        const out = await handlers.switchAccount(await readJsonBody(req));
        sendJson(res, 200, out);
        broadcastSync('accounts_switch');
        return;
      }
      if (method === 'POST' && pathname === '/api/accounts/upsert') {
        const out = await handlers.upsertAccount(await readJsonBody(req));
        sendJson(res, 200, out);
        broadcastSync('accounts_upsert');
        return;
      }
      if (method === 'POST' && pathname === '/api/quota/calibrate') {
        const out = await handlers.calibrateQuota(await readJsonBody(req));
        sendJson(res, 200, out);
        broadcastSync('quota_calibrate');
        return;
      }
      if (method === 'POST' && pathname === '/api/quota/delete-calibration') {
        const out = await handlers.deleteCalibration(await readJsonBody(req));
        sendJson(res, 200, out);
        broadcastSync('quota_delete');
        return;
      }
      if (method === 'POST' && pathname === '/api/settings') {
        const out = await handlers.updateSettings(await readJsonBody(req));
        sendJson(res, 200, out);
        broadcastSync('settings_update');
        return;
      }
      if (method === 'POST' && pathname === '/api/popup/toggle') {
        sendJson(res, 200, await handlers.popupToggle());
        return;
      }
      if (method === 'POST' && pathname === '/api/plugin/restart') {
        const body = await readJsonBody(req);
        const hard = Boolean(body?.hard);
        broadcastSync('plugin_reload');
        sendJson(res, 200, { ok: true, hard, ts: Date.now() });
        if (hard) {
          setTimeout(() => {
            try { process.exit(0); } catch { /* ignore */ }
          }, 220);
        }
        return;
      }
      if (method === 'POST' && pathname === '/api/models/refresh') {
        sendJson(res, 200, await handlers.startModelRefresh(await readJsonBody(req)));
        return;
      }
      if (method === 'GET' && pathname === '/api/model-matrix') {
        const rawLeg = parsed.searchParams.get('includeLegacy') ?? parsed.searchParams.get('include_legacy');
        const includeLegacy = rawLeg === 'true' || rawLeg === '1';
        const rawAa = parsed.searchParams.get('force_aa') ?? parsed.searchParams.get('forceAa');
        const forceAa = rawAa === 'true' || rawAa === '1';
        const days = Number(parsed.searchParams.get('days') || 60);
        sendJson(res, 200, await handlers.modelMatrix({ include_legacy: includeLegacy, days, force_aa: forceAa }));
        return;
      }
      if (method === 'POST' && pathname === '/api/model-matrix/reset') {
        const out = await handlers.resetModelMatrix();
        broadcastSync('model_matrix_reset');
        sendJson(res, 200, out);
        return;
      }
      if (method === 'GET' && pathname === '/api/recommendation') {
        const archetype = parsed.searchParams.get('taskArchetype')
          || parsed.searchParams.get('task_archetype')
          || 'code_edit';
        const contextTokens = Number(
          parsed.searchParams.get('contextTokens')
            || parsed.searchParams.get('context_tokens')
            || 0,
        );
        const lambdaProfile = parsed.searchParams.get('lambdaProfile')
          || parsed.searchParams.get('lambda_profile')
          || '';
        const sessionMode = parsed.searchParams.get('sessionMode')
          || parsed.searchParams.get('session_mode')
          || 'planned';
        const isMixed = (parsed.searchParams.get('isMixedScope') || parsed.searchParams.get('is_mixed_scope') || '') === 'true';
        const scopeLevel = parsed.searchParams.get('scopeLevel') || parsed.searchParams.get('scope_level') || '';
        const scopeKey = parsed.searchParams.get('scopeKey') || parsed.searchParams.get('scope_key') || '';
        sendJson(
          res,
          200,
          await handlers.recommendation({
            task_archetype: archetype,
            context_tokens: Number.isFinite(contextTokens) ? contextTokens : 0,
            lambda_profile: lambdaProfile,
            session_mode: sessionMode,
            is_mixed_scope: isMixed,
            scope_level: scopeLevel,
            scope_key: scopeKey,
          }),
        );
        return;
      }
      if (method === 'POST' && pathname === '/api/recommendation') {
        sendJson(res, 200, await handlers.recommendation(await readJsonBody(req)));
        return;
      }
      if (method === 'POST' && pathname === '/api/explore') {
        sendJson(res, 200, await handlers.explore(await readJsonBody(req)));
        return;
      }
      if (method === 'GET' && pathname === '/api/long-term') {
        const horizon = parsed.searchParams.get('horizon') || '12m';
        sendJson(res, 200, await handlers.longTerm({ horizon }));
        return;
      }
      if (method === 'GET' && pathname === '/api/routing-profile') {
        const projectName = parsed.searchParams.get('project_name') || '';
        sendJson(res, 200, await handlers.routingProfile({ project_name: projectName }));
        return;
      }
      if (method === 'POST' && pathname === '/api/quota/resolve-anomaly') {
        const out = await handlers.resolveQuotaAnomaly(await readJsonBody(req));
        sendJson(res, 200, out);
        broadcastSync('quota_anomaly');
        return;
      }
      if (method === 'POST' && pathname === '/api/tasks/feedback') {
        const out = await handlers.taskFeedback(await readJsonBody(req));
        sendJson(res, 200, out);
        broadcastSync('task_feedback');
        return;
      }
      if (method === 'POST' && pathname === '/api/pricing/sync-preview') {
        sendJson(res, 200, await handlers.previewPriceSync(await readJsonBody(req)));
        return;
      }
      if (method === 'POST' && pathname === '/api/pricing/sync-apply') {
        const out = await handlers.applyPriceSync(await readJsonBody(req));
        sendJson(res, 200, out);
        broadcastSync('pricing_sync');
        return;
      }
      if (method === 'POST' && pathname === '/api/maintenance/rollup') {
        const out = await handlers.runRollup(await readJsonBody(req));
        sendJson(res, 200, out);
        broadcastSync('rollup');
        return;
      }
      if (method === 'POST' && pathname === '/api/notifications/action') {
        const out = await handlers.notificationAction(await readJsonBody(req));
        sendJson(res, 200, out);
        broadcastSync('notifications');
        return;
      }
      if (method === 'POST' && pathname === '/api/notifications/test-os') {
        const out = await handlers.testOsNotification(await readJsonBody(req));
        sendJson(res, 200, out);
        return;
      }
      if (method === 'GET' && pathname === '/api/predict/overview') {
        const params = {};
        if (parsed.searchParams.get('account_id')) params.account_id = parsed.searchParams.get('account_id');
        if (parsed.searchParams.get('conversation_id')) params.conversation_id = parsed.searchParams.get('conversation_id');
        if (parsed.searchParams.get('days')) params.days = Number(parsed.searchParams.get('days'));
        sendJson(res, 200, await handlers.predictOverview(params));
        return;
      }
      if (method === 'POST' && pathname === '/api/predict/simulate') {
        sendJson(res, 200, await handlers.predictSimulate(await readJsonBody(req, 8 * 1024 * 1024)));
        return;
      }
      if (method === 'POST' && pathname === '/api/predict/test-refiner') {
        sendJson(res, 200, await handlers.predictTestRefiner(await readJsonBody(req)));
        return;
      }
      if (method === 'POST' && pathname === '/api/predict/refine-history') {
        const out = await handlers.predictRefineHistory(await readJsonBody(req));
        sendJson(res, 200, out);
        broadcastSync('predict_refine');
        return;
      }
      if (method === 'GET' && pathname === '/api/predict/ai-analyses') {
        const limit = Number(parsed.searchParams.get('limit') || '40') || 40;
        sendJson(res, 200, await handlers.predictAiAnalyses({ limit }));
        return;
      }
      if (method === 'POST' && pathname === '/api/predict/ai-analyses/rate') {
        const out = await handlers.predictRateAiAnalysis(await readJsonBody(req));
        sendJson(res, 200, out);
        return;
      }
      if ((method === 'GET' || method === 'POST') && pathname === '/api/diagnostics') {
        const body = method === 'POST' ? await readJsonBody(req) : {};
        const days = Number(body.days || parsed.searchParams.get('days') || '30') || 30;
        const cid = String(body.conversation_id || parsed.searchParams.get('conversation_id') || '').trim();
        const out = await handlers.diagnostics({ days, conversation_id: cid });
        sendJson(res, 200, out);
        return;
      }
      if (method === 'GET' && pathname === '/api/scheduler') {
        const horizon = Number(parsed.searchParams.get('horizon_hours') || '12') || 12;
        const out = await handlers.scheduler({ horizon_hours: horizon });
        sendJson(res, 200, out);
        return;
      }
      if (method === 'POST' && pathname === '/api/chat/snooze') {
        const out = await handlers.snoozeChat(await readJsonBody(req));
        sendJson(res, 200, out);
        broadcastSync('chat_snooze');
        return;
      }
      if (method === 'GET' && pathname === '/api/update/status') {
        const force = parsed.searchParams.get('force') === 'true' || parsed.searchParams.get('force') === '1';
        sendJson(res, 200, await handlers.updateStatus({ force }));
        return;
      }
      if (method === 'POST' && pathname === '/api/update/check') {
        sendJson(res, 200, await handlers.updateCheck(await readJsonBody(req)));
        return;
      }
      if (method === 'POST' && pathname === '/api/update/apply') {
        const out = await handlers.updateApply(await readJsonBody(req));
        sendJson(res, 200, out);
        broadcastSync('update_apply');
        return;
      }

      sendJson(res, 404, { error: 'not_found', path: pathname });
    } catch (err) {
      sendJson(res, 500, { error: 'internal_error', message: err.message });
    }
  });

  const sseClients = new Set();
  const effectiveDbPath = dbPath || join(GEMINI_DIR, 'antigravity', 'plugin_data', 'agy-pulse', 'telemetry.db');
  const effectiveSettingsPath = settingsPath || join(GEMINI_DIR, 'antigravity', 'plugin_data', 'agy-pulse', 'settings.json');
  const effectiveAdvisoryPath = join(dirname(effectiveDbPath), 'live_advisory.json');
  const effectiveNotifPath = join(dirname(effectiveSettingsPath), 'notification_state.json');
  const currentSyncStamp = () => {
    const watchedCid = activeChat.conversationId || lastResolvedChatId || '';
    const convDb = watchedCid && UUID_RE.test(watchedCid) ? join(CONVERSATIONS_DIR, `${watchedCid}.db`) : '';
    return [
      fileStamp(effectiveDbPath),
      fileStamp(`${effectiveDbPath}-wal`),
      fileStamp(effectiveSettingsPath),
      fileStamp(effectiveAdvisoryPath),
      fileStamp(effectiveNotifPath),
      convDb ? fileStamp(convDb) : '-',
      convDb ? fileStamp(`${convDb}-wal`) : '-',
    ].join('|');
  };
  let lastWatchedStamp = currentSyncStamp();
  const broadcastSync = (reason) => {
    lastWatchedStamp = currentSyncStamp();
    cachedGlobal = { key: '', ts: 0, data: null };
    if (!sseClients.size) return;
    const msg = `event: sync\ndata: ${JSON.stringify({ reason, version: lastWatchedStamp })}\n\n`;
    for (const client of sseClients) {
      try {
        client.write(msg);
      } catch {
        sseClients.delete(client);
      }
    }
  };
  const syncWatchTimer = setInterval(() => {
    const nextStamp = currentSyncStamp();
    if (nextStamp !== lastWatchedStamp) {
      lastWatchedStamp = nextStamp;
      broadcastSync('fs_change');
    }
  }, 1000);
  if (typeof syncWatchTimer.unref === 'function') syncWatchTimer.unref();

  await new Promise((resolvePromise, reject) => {
    server.once('error', reject);
    server.listen(port, '127.0.0.1', () => {
      server.off('error', reject);
      resolvePromise();
    });
  });

  const addr = server.address();
  const actualPort = typeof addr === 'object' && addr ? addr.port : port;
  boundUrl = `http://127.0.0.1:${actualPort}`;

  if (runtimeStatePath) {
    mkdirSync(dirname(runtimeStatePath), { recursive: true });
    writeFileSync(
      runtimeStatePath,
      JSON.stringify(
        {
          pid: process.pid,
          port: actualPort,
          url: boundUrl,
          updatedAt: new Date().toISOString(),
        },
        null,
        2,
      ),
    );
  }

  if (autoLaunchPopup) {
    try {
      const globalData = await handlers.global();
      if (globalData?.settings?.autoLaunchPopup) {
        await handlers.popupToggle();
      }
    } catch {
      // Non-fatal
    }
  }

  return {
    server,
    port: actualPort,
    url: boundUrl,
    handlers,
    broadcastSync,
    getSyncStamp: currentSyncStamp,
    async close() {
      clearInterval(syncWatchTimer);
      for (const client of sseClients) {
        try {
          client.end();
        } catch {
          // ignore
        }
      }
      sseClients.clear();
      if (popupChild && popupChild.exitCode === null) {
        try {
          popupChild.kill();
        } catch {
          // ignore
        }
        popupChild = null;
      }
      shutdownQueryWorkers(envOverrides);
      await new Promise((resolvePromise) => server.close(() => resolvePromise()));
    },
  };
}

// --- Antigravity SidecarApp entrypoint (only when executed directly) ----------

const isMain = process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url);

if (isMain) {
  const loopback = await startLoopbackServer({ port: 0, autoLaunchPopup: true });

  const { Response, SidecarApp } = await import('sidecar_sdk');
  const app = new SidecarApp();

  app.page('/aux', () => {
    const primaryAux = join(DEFAULT_UI_DIR, 'aux_pane.html');
    const fallbackAux = join(DEFAULT_UI_DIR, 'aux.html');
    const auxPath = existsSync(primaryAux) ? primaryAux : fallbackAux;
    const html = existsSync(auxPath)
      ? readFileSync(auxPath, 'utf8')
      : '<!doctype html><html><body><h1>Agy Pulse</h1><p>UI assets pending.</p></body></html>';
    return new Response(html, { contentType: 'text/html' });
  });

  app.page('/tokens.css', () => {
    const cssPath = join(DEFAULT_UI_DIR, 'tokens.css');
    const css = existsSync(cssPath) ? readFileSync(cssPath, 'utf8') : '';
    return new Response(css, { contentType: 'text/css' });
  });

  app.page('/pulse_app.js', () => {
    const jsPath = join(DEFAULT_UI_DIR, 'pulse_app.js');
    const js = existsSync(jsPath) ? readFileSync(jsPath, 'utf8') : '';
    return new Response(js, { contentType: 'application/javascript' });
  });

  const mutateAndBroadcast = (fn, reason) => async (data) => {
    const out = await fn(data || {});
    if (typeof loopback.broadcastSync === 'function') loopback.broadcastSync(reason);
    return out;
  };
  app.api('/api/chat', async (data) => loopback.handlers.chat(data?.conversationId || data?.conversation_id, data?.workspace || data?.workspaceUri), 'GET');
  app.api('/api/chat', async (data) => loopback.handlers.chat(data?.conversationId || data?.conversation_id, data?.workspace || data?.workspaceUri), 'POST');
  app.api('/api/active-chat', async (data) => loopback.handlers.setActiveChat(data || {}), 'POST');
  app.api('/api/global', async (data) => loopback.handlers.global(data?.conversation_id || data?.conversationId || ''), 'GET');
  app.api('/api/sync-version', async () => ({ version: typeof loopback.getSyncStamp === 'function' ? loopback.getSyncStamp() : '' }), 'GET');
  app.api('/api/accounts', async () => loopback.handlers.accountsList(), 'GET');
  app.api('/api/plugin/restart', async (data) => {
    const hard = Boolean(data?.hard);
    if (typeof loopback.broadcastSync === 'function') loopback.broadcastSync('plugin_reload');
    if (hard) {
      setTimeout(() => {
        try { process.exit(0); } catch { /* ignore */ }
      }, 220);
    }
    return { ok: true, hard, ts: Date.now() };
  }, 'POST');
  app.api('/api/accounts/switch', mutateAndBroadcast(loopback.handlers.switchAccount, 'accounts_switch'), 'POST');
  app.api('/api/accounts/upsert', mutateAndBroadcast(loopback.handlers.upsertAccount, 'accounts_upsert'), 'POST');
  app.api('/api/quota/calibrate', mutateAndBroadcast(loopback.handlers.calibrateQuota, 'quota_calibrate'), 'POST');
  app.api('/api/quota/delete-calibration', mutateAndBroadcast(loopback.handlers.deleteCalibration, 'quota_delete'), 'POST');
  app.api('/api/settings', mutateAndBroadcast(loopback.handlers.updateSettings, 'settings_update'), 'POST');
  app.api('/api/popup/toggle', async () => loopback.handlers.popupToggle(), 'POST');
  app.api('/api/models/refresh', async (data) => loopback.handlers.startModelRefresh(data || {}), 'POST');
  app.api('/api/model-matrix', async (data) => loopback.handlers.modelMatrix(data || {}), 'GET');
  app.api('/api/model-matrix/reset', mutateAndBroadcast(loopback.handlers.resetModelMatrix, 'model_matrix_reset'), 'POST');
  app.api('/api/recommendation', async (data) => loopback.handlers.recommendation(data || {}), 'GET');
  app.api('/api/recommendation', async (data) => loopback.handlers.recommendation(data || {}), 'POST');
  app.api('/api/pricing/sync-preview', async (data) => loopback.handlers.previewPriceSync(data || {}), 'POST');
  app.api('/api/pricing/sync-apply', mutateAndBroadcast(loopback.handlers.applyPriceSync, 'pricing_apply'), 'POST');
  app.api('/api/maintenance/rollup', mutateAndBroadcast(loopback.handlers.runRollup, 'rollup'), 'POST');
  app.api('/api/explore', async (data) => loopback.handlers.explore(data || {}), 'POST');
  app.api('/api/long-term', async (data) => loopback.handlers.longTerm(data || {}), 'GET');
  app.api('/api/routing-profile', async (data) => loopback.handlers.routingProfile(data || {}), 'GET');
  app.api('/api/quota/resolve-anomaly', mutateAndBroadcast(loopback.handlers.resolveQuotaAnomaly, 'quota_anomaly'), 'POST');
  app.api('/api/tasks/feedback', mutateAndBroadcast(loopback.handlers.taskFeedback, 'task_feedback'), 'POST');
  app.api('/api/notifications/action', mutateAndBroadcast(loopback.handlers.notificationAction, 'notifications'), 'POST');
  app.api('/api/notifications/test-os', async (data) => loopback.handlers.testOsNotification(data || {}), 'POST');
  app.api('/api/predict/overview', async (data) => loopback.handlers.predictOverview(data || {}), 'GET');
  app.api('/api/predict/simulate', async (data) => loopback.handlers.predictSimulate(data || {}), 'POST');
  app.api('/api/predict/test-refiner', async (data) => loopback.handlers.predictTestRefiner(data || {}), 'POST');
  app.api('/api/predict/refine-history', mutateAndBroadcast(loopback.handlers.predictRefineHistory, 'predict_refine'), 'POST');
  app.api('/api/predict/ai-analyses', async (data) => loopback.handlers.predictAiAnalyses(data || {}), 'GET');
  app.api('/api/predict/ai-analyses/rate', async (data) => loopback.handlers.predictRateAiAnalysis(data || {}), 'POST');
  app.api('/api/diagnostics', async (data) => loopback.handlers.diagnostics(data || {}), 'GET');
  app.api('/api/scheduler', async (data) => loopback.handlers.scheduler(data || {}), 'GET');
  app.api('/api/chat/snooze', mutateAndBroadcast(loopback.handlers.snoozeChat, 'chat_snooze'), 'POST');
  app.api('/api/update/status', async (data) => loopback.handlers.updateStatus(data || {}), 'GET');
  app.api('/api/update/check', async (data) => loopback.handlers.updateCheck(data || {}), 'POST');
  app.api('/api/update/apply', mutateAndBroadcast(loopback.handlers.updateApply, 'update_apply'), 'POST');

  app.run();
  refreshCatalog();
}
