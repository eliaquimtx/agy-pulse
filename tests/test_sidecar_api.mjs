import assert from 'node:assert/strict';
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';

import { startLoopbackServer } from '../sidecars/hud/main.mjs';

test('sidecar loopback API serves global state and persists mutations', async (t) => {
  const dir = mkdtempSync(join(tmpdir(), 'agy-pulse-sidecar-'));
  const dbPath = join(dir, 'telemetry.db');
  const settingsPath = join(dir, 'settings.json');
  const runtimeStatePath = join(dir, 'runtime_state.json');

  const prevLsAddr = process.env.ANTIGRAVITY_LS_ADDRESS;
  const prevCsrf = process.env.ANTIGRAVITY_CSRF_TOKEN;
  delete process.env.ANTIGRAVITY_LS_ADDRESS;
  delete process.env.ANTIGRAVITY_CSRF_TOKEN;

  const srv = await startLoopbackServer({
    port: 0,
    dbPath,
    settingsPath,
    runtimeStatePath,
    autoLaunchPopup: false,
  });

  t.after(async () => {
    await srv.close();
    if (prevLsAddr !== undefined) process.env.ANTIGRAVITY_LS_ADDRESS = prevLsAddr;
    if (prevCsrf !== undefined) process.env.ANTIGRAVITY_CSRF_TOKEN = prevCsrf;
    rmSync(dir, { recursive: true, force: true });
  });

  assert.ok(srv.port > 0, 'should bind to an ephemeral port');
  assert.ok(existsSync(runtimeStatePath), 'should write runtime_state.json');
  const rtState = JSON.parse(readFileSync(runtimeStatePath, 'utf8'));
  assert.equal(rtState.port, srv.port);

  // 1. GET /api/global
  const globalRes = await fetch(`${srv.url}/api/global`);
  assert.equal(globalRes.status, 200);
  const globalData = await globalRes.json();
  assert.ok(globalData.kpis, 'should include kpis');
  assert.ok(Array.isArray(globalData.accounts), 'should include accounts');
  assert.equal(globalData.accounts.length, 3);
  assert.equal(globalData.active_account_id, 'acc-1');
  assert.ok(globalData.model_matrix_health, 'should include model_matrix_health');
  assert.ok(globalData.settings, 'should include settings');

  // 2. POST /api/accounts/switch
  const switchRes = await fetch(`${srv.url}/api/accounts/switch`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      target_account_id: 'acc-2',
      exhausted_window: '5h',
      pool: 'gemini',
      note: 'limit reached',
    }),
  });
  assert.equal(switchRes.status, 200);
  const switchData = await switchRes.json();
  assert.equal(switchData.active_account_id, 'acc-2');

  // 3. POST /api/quota/calibrate
  const calRes = await fetch(`${srv.url}/api/quota/calibrate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      account_id: 'acc-2',
      pool: 'gemini',
      window_type: '5h',
      remaining_fraction: 0.75,
    }),
  });
  assert.equal(calRes.status, 200);
  const calData = await calRes.json();
  assert.equal(calData.snapshot.remaining_fraction, 0.75);

  // 4. POST /api/settings
  const setRes = await fetch(`${srv.url}/api/settings`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      inlineFooterMode: 'always',
      globalHotkeyEnabled: true,
      globalHotkey: 'Ctrl+Alt+H',
    }),
  });
  assert.equal(setRes.status, 200);
  const setData = await setRes.json();
  assert.equal(setData.settings.inlineFooterMode, 'always');
  assert.equal(setData.settings.globalHotkeyEnabled, true);
  assert.equal(setData.settings.globalHotkey, 'Ctrl+Alt+H');

  // 5. Verify persistence via subsequent GET /api/global and GET /api/chat
  const globalAfter = await (await fetch(`${srv.url}/api/global`)).json();
  assert.equal(globalAfter.active_account_id, 'acc-2');
  assert.equal(globalAfter.settings.inlineFooterMode, 'always');
  assert.ok(globalAfter.timeline.events.length >= 2, 'should record exhaust + switch events');

  const chatRes = await fetch(`${srv.url}/api/chat`);
  assert.equal(chatRes.status, 200);
  const chatData = await chatRes.json();
  assert.equal(chatData.active_account_id, 'acc-2');

  // 6. Verify global payload includes latest_chat parity and /api/models/refresh works
  assert.ok(globalAfter.latest_chat, 'should include latest_chat for panel parity');
  const refreshRes = await fetch(`${srv.url}/api/models/refresh`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: '{}',
  });
  assert.equal(refreshRes.status, 200);
  const refreshData = await refreshRes.json();
  assert.equal(refreshData.started, false, 'must never auto-spawn a background conversation');
  assert.ok(typeof refreshData.fallbackPrompt === 'string' && refreshData.fallbackPrompt.includes('refresh-models'));

  // 7. Verify SSE /api/events broadcasts sync immediately on mutation
  const sseAc = new AbortController();
  const sseRes = await fetch(`${srv.url}/api/events`, { signal: sseAc.signal });
  assert.equal(sseRes.status, 200);
  const reader = sseRes.body.getReader();
  const dec = new TextDecoder();
  const first = await reader.read();
  assert.ok(dec.decode(first.value).includes('event: sync'));
  await fetch(`${srv.url}/api/settings`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ inlineFooterMode: 'alerts_only' }),
  });
  const second = await reader.read();
  assert.ok(dec.decode(second.value).includes('settings_update'));

  // 8. Verify active-chat sync & pure-read /api/chat (per-screen pin isolation)
  const actRes = await fetch(`${srv.url}/api/active-chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ conversationId: '11111111-1111-1111-1111-111111111111' }),
  });
  assert.equal(actRes.status, 200);
  const third = await reader.read();
  assert.ok(dec.decode(third.value).includes('active_chat'));

  // Reading another pinned chat via POST /api/chat must NOT overwrite host activeChat
  const pinnedRes = await fetch(`${srv.url}/api/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ conversationId: '22222222-2222-2222-2222-222222222222' }),
  });
  assert.equal(pinnedRes.status, 200);
  const pinnedData = await pinnedRes.json();
  assert.equal(pinnedData.conversation_id, '22222222-2222-2222-2222-222222222222');
  assert.equal(pinnedData.host_active_conversation_id, '11111111-1111-1111-1111-111111111111');

  // Following host active chat (empty conversationId) still returns chat 1
  const followRes = await fetch(`${srv.url}/api/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ conversationId: '' }),
  });
  assert.equal(followRes.status, 200);
  const followData = await followRes.json();
  assert.equal(followData.conversation_id, '11111111-1111-1111-1111-111111111111');
  assert.equal(followData.host_active_conversation_id, '11111111-1111-1111-1111-111111111111');

  // 9. Verify predictive engine routes (/api/predict/overview & /api/predict/simulate)
  const predOvRes = await fetch(`${srv.url}/api/predict/overview`);
  assert.equal(predOvRes.status, 200);
  const predOv = await predOvRes.json();
  assert.ok(predOv.forecast && predOv.pacing && predOv.accuracy, 'overview should return forecast, pacing, accuracy');

  const predSimRes = await fetch(`${srv.url}/api/predict/simulate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ prompt_text: 'Add unit tests for core/queries.py', context_tokens: 15000 }),
  });
  assert.equal(predSimRes.status, 200);
  const predSim = await predSimRes.json();
  assert.ok(predSim.recommended_model_id && Array.isArray(predSim.models), 'simulate should return recommendation and model breakdown');

  // 10. Verify GET /favicon.ico returns 200 image/x-icon with non-empty bytes (BUG-01)
  const favRes = await fetch(`${srv.url}/favicon.ico`);
  assert.equal(favRes.status, 200, 'GET /favicon.ico should return 200');
  assert.ok(
    String(favRes.headers.get('content-type') || '').includes('image/x-icon'),
    'GET /favicon.ico should return image/x-icon'
  );
  const favBuf = await favRes.arrayBuffer();
  assert.ok(favBuf.byteLength > 0, 'GET /favicon.ico should return non-empty bytes');

  // 11. Verify GET /api/global?conversation_id=<cid> forwards conversation_id (BUG-09)
  const scopedGlobalRes = await fetch(`${srv.url}/api/global?conversation_id=33333333-3333-3333-3333-333333333333`);
  assert.equal(scopedGlobalRes.status, 200);
  const scopedGlobal = await scopedGlobalRes.json();
  assert.equal(
    scopedGlobal.latest_chat?.conversation_id,
    '33333333-3333-3333-3333-333333333333',
    'GET /api/global?conversation_id= should forward conversation_id to get_global_state'
  );

  // 12. Verify /api/diagnostics, /api/scheduler, and /api/chat/snooze
  const diagRes = await fetch(`${srv.url}/api/diagnostics?days=30`);
  assert.equal(diagRes.status, 200, 'GET /api/diagnostics should return 200');
  const diagData = await diagRes.json();
  assert.ok(diagData.waste_anatomy && diagData.drift && diagData.schedule, 'diagnostics should include waste_anatomy, drift, schedule');

  const schRes = await fetch(`${srv.url}/api/scheduler`);
  assert.equal(schRes.status, 200, 'GET /api/scheduler should return 200');
  const schData = await schRes.json();
  assert.ok(schData.recommended_account_id, 'scheduler should return recommended_account_id');

  const snoozeRes = await fetch(`${srv.url}/api/chat/snooze`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ conversation_id: 'conv-snooze-1', snooze: true, hours: 2 }),
  });
  assert.equal(snoozeRes.status, 200, 'POST /api/chat/snooze should return 200');
  const snoozeData = await snoozeRes.json();
  assert.equal(snoozeData.ok, true);

  // 13. Verify bundled CC0 audio serving and path allowlist
  const wavRes = await fetch(`${srv.url}/assets/sounds/double.wav`);
  assert.equal(wavRes.status, 200, 'GET /assets/sounds/double.wav should return 200');
  assert.ok(String(wavRes.headers.get('content-type') || '').includes('audio/wav'));
  const wavBuf = await wavRes.arrayBuffer();
  assert.ok(wavBuf.byteLength > 1000, 'double.wav should return non-empty WAV payload');

  const badWavRes = await fetch(`${srv.url}/assets/sounds/nonexistent.wav`);
  assert.equal(badWavRes.status, 404, 'non-allowlisted sound must return 404');

  // 14. Verify /api/model-matrix, /api/models/refresh (update_model_matrix), and /api/model-matrix/reset
  const mmRes = await fetch(`${srv.url}/api/model-matrix`);
  assert.equal(mmRes.status, 200, 'GET /api/model-matrix should return 200');
  const mmData = await mmRes.json();
  assert.ok(Array.isArray(mmData.models) && mmData.models.length > 0, 'model-matrix should return models');
  assert.ok(mmData.tiers_comparison && mmData.tiers_comparison.T1, 'model-matrix should return tiers_comparison');
  assert.ok(mmData.health, 'model-matrix should return health');
  assert.ok(String(mmData.refresh_prompt || '').includes('update_model_matrix'), 'refresh_prompt should mention update_model_matrix');
  assert.ok(String(refreshData.fallbackPrompt || '').includes('update_model_matrix'), 'POST /api/models/refresh prompt should mention update_model_matrix');

  const mmResetRes = await fetch(`${srv.url}/api/model-matrix/reset`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: '{}',
  });
  assert.equal(mmResetRes.status, 200, 'POST /api/model-matrix/reset should return 200');
  const mmResetData = await mmResetRes.json();
  assert.equal(mmResetData.ok, true);
  assert.equal(mmResetData.source, 'bundled');

  sseAc.abort();
});
