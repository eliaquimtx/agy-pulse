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

    return {
      mode: 'mcp',
      init,
      getGlobal: (conversationId) =>
        callTool('app_get_dashboard', conversationId ? { conversation_id: conversationId } : {}),
      getChat: (conversationId) =>
        callTool('app_get_dashboard', conversationId ? { conversation_id: conversationId } : {}),
      switchAccount: (payload) => callTool('app_switch_account', payload),
      upsertAccount: (payload) => callTool('app_upsert_account', payload),
      calibrateQuota: (payload) => callTool('app_calibrate_quota', payload),
      deleteCalibration: (id) => callTool('app_delete_calibration', { id }),
      resolveAnomaly: (payload) => callTool('app_resolve_quota_anomaly', payload),
      updateSettings: (patch) => callTool('app_update_settings', patch),
      togglePopup: () => callTool('app_toggle_popup', {}),
      refreshModels: () => callTool('app_start_model_refresh', {}),
      previewPriceSync: () => callTool('app_preview_price_sync', {}),
      applyPriceSync: () => callTool('app_apply_price_sync', {}),
      getRecommendation: (params) => callTool('app_get_recommendation', params),
      queryExplorer: (params) => callTool('app_explore_tasks', params),
      queryLongTerm: (horizon) => callTool('app_long_term_analytics', { horizon }),
      submitTaskFeedback: (taskId, rating) =>
        callTool('app_task_feedback', { task_id: taskId, rating }),
      notifAction: (payload) => callTool('app_notification_action', payload),
      simulatePrompt: (payload) => callTool('app_simulate_prompt', payload),
      testLlmRefiner: (payload) => callTool('app_test_llm_refiner', payload),
      refineHistory: () => callTool('app_refine_history', {}),
      restartPlugin: () => callTool('app_reload_plugin', {}),
    };
  }

  function _createHttpTransport() {
    let eventSource = null;

    async function req(path, options) {
      const res = await fetch(path, {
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
      }
      if (typeof EventSource === 'function' && onSyncEvent) {
        try {
          eventSource = new EventSource('/api/events');
          eventSource.onmessage = (ev) => {
            try {
              onSyncEvent(JSON.parse(ev.data || '{}'));
            } catch (_) {
              onSyncEvent({ type: 'sync' });
            }
          };
        } catch (_) {}
      }
      if (onHostTheme && window.matchMedia) {
        const mq = window.matchMedia('(prefers-color-scheme: dark)');
        onHostTheme(mq.matches ? 'dark' : 'light');
      }
    }

    return {
      mode: 'http',
      init,
      getGlobal: (conversationId) =>
        req(`/api/global${qs(conversationId ? { conversation_id: conversationId } : null)}`),
      getChat: (conversationId) =>
        req(`/api/chat${qs(conversationId ? { conversation_id: conversationId } : null)}`),
      switchAccount: (payload) =>
        req('/api/accounts/switch', { method: 'POST', body: JSON.stringify(payload || {}) }),
      upsertAccount: (payload) =>
        req('/api/accounts/upsert', { method: 'POST', body: JSON.stringify(payload || {}) }),
      calibrateQuota: (payload) =>
        req('/api/quota/calibrate', { method: 'POST', body: JSON.stringify(payload || {}) }),
      deleteCalibration: (id) =>
        req('/api/quota/delete-calibration', { method: 'POST', body: JSON.stringify({ id }) }),
      resolveAnomaly: (payload) =>
        req('/api/quota/resolve-anomaly', { method: 'POST', body: JSON.stringify(payload || {}) }),
      updateSettings: (patch) =>
        req('/api/settings', { method: 'POST', body: JSON.stringify(patch || {}) }),
      togglePopup: () => req('/api/popup/toggle', { method: 'POST', body: '{}' }),
      refreshModels: () => req('/api/models/refresh', { method: 'POST', body: '{}' }),
      previewPriceSync: () => req('/api/pricing/sync-preview'),
      applyPriceSync: () => req('/api/pricing/sync-apply', { method: 'POST', body: '{}' }),
      getRecommendation: (params) => req(`/api/recommendation${qs(params)}`),
      queryExplorer: (params) => req(`/api/explore${qs(params)}`),
      queryLongTerm: (horizon) => req(`/api/long-term${qs({ horizon })}`),
      submitTaskFeedback: (taskId, rating) =>
        req('/api/tasks/feedback', {
          method: 'POST',
          body: JSON.stringify({ task_id: taskId, rating }),
        }),
      notifAction: (payload) =>
        req('/api/notifications/action', { method: 'POST', body: JSON.stringify(payload || {}) }),
      simulatePrompt: (payload) =>
        req('/api/predict/simulate', { method: 'POST', body: JSON.stringify(payload || {}) }),
      testLlmRefiner: (payload) =>
        req('/api/predict/test-refiner', { method: 'POST', body: JSON.stringify(payload || {}) }),
      refineHistory: () => req('/api/predict/refine-history', { method: 'POST', body: '{}' }),
      restartPlugin: () => req('/api/plugin/restart', { method: 'POST', body: '{}' }),
    };
  }

  ns.createTransport = function createTransport(mode) {
    return mode === 'mcp' ? _createMcpTransport() : _createHttpTransport();
  };
})();
