/* Dual transport adapter: MCP App JSON-RPC 2.0 (postMessage) + Sidecar HTTP/SSE */
(function () {
  'use strict';
  const ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});

  function _parseMcpResult(res) {
    if (res && res.structuredContent && typeof res.structuredContent === 'object') {
      return res.structuredContent;
    }
    if (res && Array.isArray(res.content)) {
      for (let i = 0; i < res.content.length; i++) {
        const block = res.content[i];
        if (block && block.type === 'text' && typeof block.text === 'string') {
          try {
            return JSON.parse(block.text);
          } catch (_) {
            return { ok: true, text: block.text };
          }
        }
      }
    }
    return res || {};
  }

  function _normalizeSwitchPayload(payload) {
    if (typeof payload === 'string') {
      return { target_account_id: payload };
    }
    const p = payload || {};
    return {
      target_account_id: p.target_account_id || p.account_id || p.id || '',
      exhausted_window: p.exhausted_window || '',
      pool: p.pool || 'gemini',
      note: p.note || '',
    };
  }

  function _normalizeUpsertPayload(payload) {
    const p = payload || {};
    return {
      account_id: p.account_id || p.id || '',
      label: p.label || p.name || '',
      color_token: p.color_token || '',
      plan_tier: p.plan_tier || '',
    };
  }

  function _normalizeCalibratePayload(payload) {
    const p = payload || {};
    const out = {
      account_id: p.account_id || '',
      pool: p.pool || 'gemini',
      window_type: p.window_type || p.window || '5h',
      reset_only: Boolean(p.reset_only),
    };
    if (p.remaining_fraction !== undefined && p.remaining_fraction !== null) {
      out.remaining_fraction = Math.max(0, Math.min(1, Number(p.remaining_fraction)));
    } else if (p.remaining_pct !== undefined && p.remaining_pct !== null && p.remaining_pct !== '') {
      out.remaining_fraction = Math.max(0, Math.min(1, Number(p.remaining_pct) / 100));
    } else {
      out.remaining_fraction = 1.0;
    }
    if (p.reset_time) {
      out.reset_time = String(p.reset_time);
    } else if (Number(p.reset_in_sec) > 0) {
      out.reset_time = new Date(Date.now() + Number(p.reset_in_sec) * 1000).toISOString();
    }
    return out;
  }

  function _createMcpTransport() {
    let nextId = 1;
    const pending = new Map();
    let hostThemeCb = null;
    let syncCb = null;
    let initialized = false;
    let pollTimer = null;
    let lastSyncVersion = null;

    function sendRpc(method, params) {
      return new Promise((resolve, reject) => {
        const id = nextId++;
        pending.set(id, { resolve, reject });
        try {
          window.parent.postMessage(
            { jsonrpc: '2.0', id, method, params: params || {} },
            '*'
          );
        } catch (err) {
          pending.delete(id);
          reject(err);
        }
      });
    }

    function sendNotif(method, params) {
      try {
        window.parent.postMessage(
          { jsonrpc: '2.0', method, params: params || {} },
          '*'
        );
      } catch (_) {}
    }

    function onMessage(ev) {
      const msg = ev && ev.data;
      if (!msg || typeof msg !== 'object' || msg.jsonrpc !== '2.0') return;
      if (msg.id !== undefined && pending.has(msg.id)) {
        const { resolve, reject } = pending.get(msg.id);
        pending.delete(msg.id);
        if (msg.error) {
          reject(new Error(msg.error.message || 'MCP RPC error'));
        } else {
          resolve(msg.result);
        }
        return;
      }
      if (msg.method === 'ui/notifications/host-context-changed' && hostThemeCb) {
        const theme = msg.params && msg.params.theme;
        if (theme) hostThemeCb(theme);
      }
    }

    async function callTool(name, args) {
      const result = await sendRpc('tools/call', { name, arguments: args || {} });
      return _parseMcpResult(result);
    }

    async function init(onHostTheme, onSyncEvent) {
      hostThemeCb = onHostTheme || null;
      syncCb = onSyncEvent || null;
      if (initialized) return;
      initialized = true;
      window.addEventListener('message', onMessage);
      try {
        const initRes = await sendRpc('ui/initialize', {
          appInfo: { name: 'agy-pulse', version: '0.3.0' },
          appCapabilities: {},
          protocolVersion: '2026-01-26',
        });
        sendNotif('ui/notifications/initialized', {});
        const hostTheme =
          initRes && initRes.hostContext && initRes.hostContext.theme;
        if (hostTheme && hostThemeCb) hostThemeCb(hostTheme);
      } catch (_) {
        // Host may already be initialized or running in standalone preview
      }
      if (pollTimer) clearInterval(pollTimer);
      pollTimer = setInterval(async () => {
        if (!syncCb) return;
        try {
          const sv = await callTool('app_get_sync_version', {});
          const ver = sv && (sv.version ?? sv.sync_version ?? JSON.stringify(sv));
          if (lastSyncVersion !== null && ver !== lastSyncVersion) {
            syncCb({ type: 'sync', version: ver });
          }
          lastSyncVersion = ver;
        } catch (_) {}
      }, 4000);
    }

    const mcpApi = {
      mode: 'mcp',
      init,
      getGlobal: (conversationId) =>
        callTool('app_get_dashboard', conversationId ? { conversation_id: conversationId } : {}),
      getChat: async (conversationId) => {
        const dash = await callTool(
          'app_get_dashboard',
          conversationId ? { conversation_id: conversationId } : {},
        );
        const lc = (dash && dash.latest_chat) || {};
        const tasks = Array.isArray(lc.tasks) ? lc.tasks : [];
        return {
          conversation_id: lc.conversation_id || conversationId || '',
          tasks,
          totals: lc.totals || {},
          last_task: lc.last_task || (tasks.length ? tasks[tasks.length - 1] : null),
          session: lc.session || null,
          live_advisory: (dash && dash.live_advisory) || null,
          behavior_forecast:
            lc.behavior_forecast ||
            (dash && dash.predictions && dash.predictions.latest_chat_behavior) ||
            null,
          pool_concurrency: (dash && dash.pool_concurrency) || null,
          settings: (dash && dash.settings) || null,
        };
      },
      setActiveChat: () => Promise.resolve({ ok: true }),
      switchAccount: (payload) => callTool('app_switch_account', _normalizeSwitchPayload(payload)),
      upsertAccount: (payload) => callTool('app_upsert_account', _normalizeUpsertPayload(payload)),
      calibrateQuota: (payload) => callTool('app_calibrate_quota', _normalizeCalibratePayload(payload)),
      deleteCalibration: (id) => callTool('app_delete_calibration', { snapshot_id: Number(id) }),
      resolveAnomaly: (payload) => callTool('app_resolve_quota_anomaly', payload || {}),
      updateSettings: (patch) => callTool('app_update_settings', { patch: patch || {} }),
      togglePopup: () => callTool('app_toggle_popup', {}),
      refreshModels: () => callTool('app_start_model_refresh', {}),
      previewPriceSync: () => callTool('app_preview_price_sync', {}),
      applyPriceSync: (updates) =>
        callTool('app_apply_price_sync', { updates: Array.isArray(updates) ? updates : [] }),
      getRecommendation: (params) => callTool('app_get_recommendation', params || {}),
      getModelMatrix: (params) => callTool('app_get_model_matrix', params || {}),
      resetModelMatrix: () => callTool('app_reset_model_matrix', {}),
      getDiagnostics: (params) => callTool('app_get_diagnostics', params || {}),
      getAccountSchedule: () => callTool('app_get_account_schedule', {}),
      snoozeChat: (payload) => callTool('app_snooze_chat', payload || {}),
      queryExplorer: (params) => callTool('app_explore_tasks', params || {}),
      queryLongTerm: (horizon) => callTool('app_long_term_analytics', { horizon: horizon || '12m' }),
      submitTaskFeedback: (arg1, arg2) => {
        const body = (arg1 && typeof arg1 === 'object')
          ? arg1
          : { scope_level: 'task', task_id: Number(arg1), rating: Number(arg2) };
        return callTool('app_task_feedback', body);
      },
      notifAction: (payload) => callTool('app_notification_action', payload || {}),
      simulatePrompt: (payload) => callTool('app_simulate_prompt', payload || {}),
      testLlmRefiner: (payload) => callTool('app_test_llm_refiner', payload || {}),
      refineHistory: () => callTool('app_refine_history', {}),
      listAiAnalyses: (limit) => callTool('app_list_ai_analyses', { limit: Number(limit || 40) }),
      rateAiAnalysis: (id, rating) => callTool('app_rate_ai_analysis', { id: Number(id), rating: Number(rating) }),
      getUpdateStatus: () => callTool('app_get_update_status', {}),
      checkUpdates: (opts) => callTool('app_check_update', { force: opts && opts.force !== undefined ? Boolean(opts.force) : true }),
      applyUpdate: (opts) => callTool('app_apply_update', { zip_url: (opts && opts.zip_url) || '' }),
      testOsNotification: (payload) => {
        const p = payload || {};
        return callTool('app_test_os_notification', {
          title: p.title || 'Agy Pulse',
          body: p.body || 'Notificação nativa de teste do sistema operacional.',
          sound_preset: p.soundPreset || p.sound_preset || 'double',
          sound_volume: p.soundVolume !== undefined ? Number(p.soundVolume) : 0.55,
          play_sound: p.playSound !== undefined ? Boolean(p.playSound) : true,
        });
      },
      restartPlugin: () => callTool('app_reload_plugin', {}),
    };
    mcpApi.getState = mcpApi.getGlobal;
    mcpApi.launchHud = mcpApi.togglePopup;
    return mcpApi;
  }

  function _createHttpTransport() {
    let eventSource = null;
    let pollTimer = null;
    let lastSyncVersion = null;

    async function req(path, options) {
      const res = await fetch(path, {
        cache: 'no-store',
        headers: { 'Content-Type': 'application/json' },
        ...options,
      });
      const text = await res.text();
      let data = {};
      if (text) {
        try {
          data = JSON.parse(text);
        } catch (_) {
          data = { raw: text };
        }
      }
      if (!res.ok) {
        throw new Error((data && data.error) || `HTTP ${res.status}`);
      }
      return data;
    }

    function qs(params) {
      const sp = new URLSearchParams();
      if (params && typeof params === 'object') {
        Object.keys(params).forEach((k) => {
          const v = params[k];
          if (v !== undefined && v !== null && v !== '') sp.set(k, String(v));
        });
      }
      const s = sp.toString();
      return s ? `?${s}` : '';
    }

    async function init(onHostTheme, onSyncEvent) {
      if (eventSource) {
        try { eventSource.close(); } catch (_) {}
        eventSource = null;
      }
      if (pollTimer) {
        clearInterval(pollTimer);
        pollTimer = null;
      }
      const startSyncFallback = () => {
        if (pollTimer || !onSyncEvent) return;
        pollTimer = setInterval(async () => {
          try {
            const sv = await req('/api/sync-version');
            const ver = sv && (sv.version ?? sv.sync_version ?? '');
            if (lastSyncVersion !== null && ver && ver !== lastSyncVersion) {
              onSyncEvent({ type: 'sync', version: ver });
            }
            if (ver) lastSyncVersion = ver;
          } catch (_) {}
        }, 4000);
      };
      if (typeof EventSource === 'function' && onSyncEvent) {
        try {
          eventSource = new EventSource('/api/events');
          let receivedMessage = false;
          const handleSync = (ev) => {
            receivedMessage = true;
            try {
              onSyncEvent(JSON.parse(ev.data || '{}'));
            } catch (_) {
              onSyncEvent({ type: 'sync' });
            }
          };
          eventSource.addEventListener('sync', handleSync);
          eventSource.onmessage = handleSync;
          eventSource.onerror = () => {
            if (!receivedMessage) {
              try { eventSource.close(); } catch (_) {}
              eventSource = null;
              startSyncFallback();
            }
          };
        } catch (_) {
          startSyncFallback();
        }
      } else if (onSyncEvent) {
        startSyncFallback();
      }
      if (onHostTheme && window.matchMedia) {
        const mq = window.matchMedia('(prefers-color-scheme: dark)');
        onHostTheme(mq.matches ? 'dark' : 'light');
      }
    }

    const httpApi = {
      mode: 'http',
      init,
      get: (path) => req(path),
      post: (path, body) => req(path, { method: 'POST', body: JSON.stringify(body || {}) }),
      getGlobal: (conversationId) =>
        req(`/api/global${qs(conversationId ? { conversation_id: conversationId } : null)}`),
      getChat: (conversationId, workspace) =>
        req('/api/chat', {
          method: 'POST',
          body: JSON.stringify({
            conversationId: conversationId || '',
            workspace: workspace || '',
          }),
        }),
      setActiveChat: (payload) =>
        req('/api/active-chat', { method: 'POST', body: JSON.stringify(payload || {}) }),
      switchAccount: (payload) =>
        req('/api/accounts/switch', { method: 'POST', body: JSON.stringify(_normalizeSwitchPayload(payload)) }),
      upsertAccount: (payload) =>
        req('/api/accounts/upsert', { method: 'POST', body: JSON.stringify(_normalizeUpsertPayload(payload)) }),
      calibrateQuota: (payload) =>
        req('/api/quota/calibrate', { method: 'POST', body: JSON.stringify(_normalizeCalibratePayload(payload)) }),
      deleteCalibration: (id) =>
        req('/api/quota/delete-calibration', {
          method: 'POST',
          body: JSON.stringify({ id: Number(id), snapshot_id: Number(id) }),
        }),
      resolveAnomaly: (payload) =>
        req('/api/quota/resolve-anomaly', { method: 'POST', body: JSON.stringify(payload || {}) }),
      updateSettings: (patch) =>
        req('/api/settings', { method: 'POST', body: JSON.stringify(patch || {}) }),
      togglePopup: () => req('/api/popup/toggle', { method: 'POST', body: '{}' }),
      refreshModels: () => req('/api/models/refresh', { method: 'POST', body: '{}' }),
      previewPriceSync: () => req('/api/pricing/sync-preview', { method: 'POST', body: '{}' }),
      applyPriceSync: (updates) =>
        req('/api/pricing/sync-apply', {
          method: 'POST',
          body: JSON.stringify({ updates: Array.isArray(updates) ? updates : [] }),
        }),
      getRecommendation: (params) => req(`/api/recommendation${qs(params)}`),
      getModelMatrix: (params) => req(`/api/model-matrix${qs(params)}`),
      resetModelMatrix: () => req('/api/model-matrix/reset', { method: 'POST', body: '{}' }),
      getDiagnostics: (params) => req(`/api/diagnostics${qs(params)}`),
      getAccountSchedule: () => req('/api/scheduler'),
      snoozeChat: (payload) =>
        req('/api/chat/snooze', { method: 'POST', body: JSON.stringify(payload || {}) }),
      queryExplorer: (params) =>
        req('/api/explore', { method: 'POST', body: JSON.stringify(params || {}) }),
      queryLongTerm: (horizon) => req(`/api/long-term${qs({ horizon: horizon || '12m' })}`),
      submitTaskFeedback: (arg1, arg2) => {
        const body = (arg1 && typeof arg1 === 'object')
          ? arg1
          : { scope_level: 'task', task_id: Number(arg1), rating: Number(arg2) };
        return req('/api/tasks/feedback', {
          method: 'POST',
          body: JSON.stringify(body),
        });
      },
      notifAction: (payload) =>
        req('/api/notifications/action', { method: 'POST', body: JSON.stringify(payload || {}) }),
      simulatePrompt: (payload) =>
        req('/api/predict/simulate', { method: 'POST', body: JSON.stringify(payload || {}) }),
      testLlmRefiner: (payload) =>
        req('/api/predict/test-refiner', { method: 'POST', body: JSON.stringify(payload || {}) }),
      refineHistory: () => req('/api/predict/refine-history', { method: 'POST', body: '{}' }),
      listAiAnalyses: (limit) => req(`/api/predict/ai-analyses${qs({ limit: Number(limit || 40) })}`),
      rateAiAnalysis: (id, rating) =>
        req('/api/predict/ai-analyses/rate', {
          method: 'POST',
          body: JSON.stringify({ id: Number(id), rating: Number(rating) }),
        }),
      getUpdateStatus: () => req('/api/update/status'),
      checkUpdates: (opts) =>
        req('/api/update/check', {
          method: 'POST',
          body: JSON.stringify(opts || { force: true }),
        }),
      applyUpdate: (opts) =>
        req('/api/update/apply', {
          method: 'POST',
          body: JSON.stringify(opts || {}),
        }),
      testOsNotification: (payload) =>
        req('/api/notifications/test-os', {
          method: 'POST',
          body: JSON.stringify(payload || {}),
        }),
      restartPlugin: (opts) =>
        req('/api/plugin/restart', { method: 'POST', body: JSON.stringify(opts || { hard: true }) }),
    };
    httpApi.getState = httpApi.getGlobal;
    httpApi.launchHud = httpApi.togglePopup;
    return httpApi;
  }

  ns.createTransport = function createTransport(mode) {
    return mode === 'mcp' ? _createMcpTransport() : _createHttpTransport();
  };
})();
