/* Overlays: Alerts Drawer, Quick Calibration Modal, Price Sync Preview, How It Works & Toast Stack */
(function () {
  'use strict';
  const ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});

  function template() {
    return `
      <!-- Alerts Drawer -->
      <div id="alerts-drawer-backdrop" class="p-backdrop" hidden>
        <aside class="p-drawer" role="dialog" aria-modal="true" aria-label="Central de alertas">
          <div class="p-modal-head">
            <div>
              <h3 class="p-panel-title">Alertas</h3>
              <p class="p-subtle">Avisos do momento e alertas antecipados</p>
            </div>
            <button type="button" class="p-btn p-btn-ghost p-btn-sm" data-close-overlay="alerts-drawer-backdrop" aria-label="Fechar alertas">✕</button>
          </div>

          <div class="p-row-between">
            <div class="p-seg" role="tablist">
              <button type="button" class="p-seg-btn is-active" data-notif-tab="active">Ativos</button>
              <button type="button" class="p-seg-btn" data-notif-tab="history">Histórico</button>
            </div>
            <div class="p-seg" role="tablist">
              <button type="button" class="p-seg-btn is-active" data-notif-kind="all">Todos</button>
              <button type="button" class="p-seg-btn" data-notif-kind="reactive">Agora</button>
              <button type="button" class="p-seg-btn" data-notif-kind="predictive">Antecipados</button>
            </div>
          </div>

          <div id="alerts-drawer-list" class="p-notif-list"></div>

          <div class="p-modal-foot">
            <button type="button" id="alerts-mark-all-btn" class="p-btn p-btn-ghost p-btn-sm">Marcar tudo como lido</button>
            <button type="button" id="alerts-clear-hist-btn" class="p-btn p-btn-ghost p-btn-sm" hidden>Limpar histórico</button>
          </div>
        </aside>
      </div>

      <!-- Quick Calibration & Reset Modal -->
      <div id="quick-cal-backdrop" class="p-backdrop" hidden>
        <div class="p-modal" role="dialog" aria-modal="true" aria-label="Calibrar cota e renovação">
          <div class="p-modal-head">
            <div>
              <h3 class="p-panel-title">Calibrar saldo e renovação</h3>
              <p id="quick-cal-sub" class="p-subtle">Informe o que aparece na sua conta agora</p>
            </div>
            <button type="button" class="p-btn p-btn-ghost p-btn-sm" data-close-overlay="quick-cal-backdrop" aria-label="Fechar">✕</button>
          </div>

          <div class="p-stack">
            <input type="hidden" id="qcal-account-id" />
            <input type="hidden" id="qcal-pool" />
            <input type="hidden" id="qcal-window" />

            <div class="p-form-grid">
              <div class="p-field">
                <label for="qcal-pct" class="p-label">Cota restante (%)</label>
                <input id="qcal-pct" type="number" min="0" max="100" step="1" class="p-input tabular" placeholder="Ex.: 80" />
              </div>
              <div class="p-field">
                <label for="qcal-reset-hours" class="p-label">Renova em (horas)</label>
                <input id="qcal-reset-hours" type="number" min="0" max="168" step="1" class="p-input tabular" placeholder="Ex.: 3" />
              </div>
              <div class="p-field">
                <label for="qcal-reset-mins" class="p-label">Minutos</label>
                <input id="qcal-reset-mins" type="number" min="0" max="59" step="1" class="p-input tabular" placeholder="Ex.: 45" />
              </div>
            </div>
            <p class="p-subtle">Dica: se a conta está em 100%, a contagem de renovação só começa no primeiro uso.</p>
          </div>

          <div class="p-modal-foot">
            <button type="button" id="qcal-reset-only-btn" class="p-btn p-btn-secondary">Só atualizar reset</button>
            <button type="button" id="qcal-save-btn" class="p-btn p-btn-primary">Salvar ajuste</button>
          </div>
        </div>
      </div>

      <!-- Price Sync Preview Modal -->
      <div id="price-sync-modal" class="p-backdrop" hidden>
        <div class="p-modal" role="dialog" aria-modal="true" aria-label="Prévia de atualização de preços">
          <div class="p-modal-head">
            <div>
              <h3 class="p-panel-title">Atualizar tabela de preços</h3>
              <p class="p-subtle">Revise as alterações antes de aplicar</p>
            </div>
            <button type="button" class="p-btn p-btn-ghost p-btn-sm" data-close-overlay="price-sync-modal" aria-label="Fechar">✕</button>
          </div>
          <div id="price-sync-body" class="p-stack"></div>
          <div class="p-modal-foot">
            <button type="button" class="p-btn p-btn-ghost" data-close-overlay="price-sync-modal">Cancelar</button>
            <button type="button" id="price-sync-apply-btn" class="p-btn p-btn-primary">Aplicar atualização</button>
          </div>
        </div>
      </div>

      <!-- How It Works Modal -->
      <div id="how-modal" class="p-backdrop" hidden>
        <div class="p-modal" role="dialog" aria-modal="true" aria-label="Como calculamos">
          <div class="p-modal-head">
            <div>
              <h3 class="p-panel-title">Como calculamos suas estimativas</h3>
              <p class="p-subtle">Transparência sem jargão estatístico</p>
            </div>
            <button type="button" class="p-btn p-btn-ghost p-btn-sm" data-close-overlay="how-modal" aria-label="Fechar">✕</button>
          </div>
          <div class="p-stack">
            <div class="p-card">
              <strong>1. Cota e renovação por conta</strong>
              <p class="p-muted">Cada conta acompanha seus próprios ciclos de 5 horas e semanal. Quando uma conta está em 100%, o relógio de 5h só começa a contar no momento da primeira queda de uso.</p>
            </div>
            <div class="p-card">
              <strong>2. Previsão de duração</strong>
              <p class="p-muted">Combinamos o saldo atual com o ritmo recente de consumo e a quantidade de chats abertos em paralelo para estimar se a cota dura até a próxima renovação.</p>
            </div>
            <div class="p-card">
              <strong>3. Sugestão de modelo</strong>
              <p class="p-muted">Aprendemos com suas tarefas anteriores (custo, tempo e se precisou de retrabalho) para indicar o modelo com melhor custo-benefício em cada tipo de pedido.</p>
            </div>
          </div>
          <div class="p-modal-foot">
            <button type="button" class="p-btn p-btn-primary" data-close-overlay="how-modal">Entendi</button>
          </div>
        </div>
      </div>

      <!-- Toast Stack -->
      <div id="toast-stack" class="p-toast-stack" aria-live="polite"></div>
    `;
  }

  function _open(root, id) {
    const el = root && root.querySelector(`#${id}`);
    if (el) el.hidden = false;
  }

  function _close(root, id) {
    const el = root && root.querySelector(`#${id}`);
    if (el) el.hidden = true;
  }

  function openAlertsDrawer(ctx) {
    _open(ctx.root, 'alerts-drawer-backdrop');
  }

  function openHowModal(ctx) {
    _open(ctx.root, 'how-modal');
  }

  function openCalModal(ctx, opts) {
    const root = ctx.root;
    if (!root) return;
    const o = opts || {};
    const sub = root.querySelector('#quick-cal-sub');
    const poolLabel = o.pool === 'claude_gpt' ? 'Claude / GPT' : 'Gemini';
    const winLabel = o.windowType === 'weekly' ? 'Semanal' : 'Ciclo de 5h';
    if (sub) {
      sub.textContent = `${o.accountName || 'Conta ativa'} · ${poolLabel} (${winLabel})`;
    }
    const setVal = (id, v) => {
      const el = root.querySelector(`#${id}`);
      if (el) el.value = v;
    };
    setVal('qcal-account-id', o.accountId || '');
    setVal('qcal-pool', o.pool || 'gemini');
    setVal('qcal-window', o.windowType || '5h');
    setVal('qcal-pct', o.currentPct !== undefined && o.currentPct !== '' ? String(o.currentPct) : '');
    const sec = Number(o.resetSec);
    if (Number.isFinite(sec) && sec > 0) {
      setVal('qcal-reset-hours', String(Math.floor(sec / 3600)));
      setVal('qcal-reset-mins', String(Math.floor((sec % 3600) / 60)));
    } else {
      setVal('qcal-reset-hours', '');
      setVal('qcal-reset-mins', '');
    }
    _open(root, 'quick-cal-backdrop');
  }

  function openPriceSyncModal(ctx, diffData) {
    const root = ctx.root;
    const core = ns.core;
    if (!root) return;
    const body = root.querySelector('#price-sync-body');
    const rawList = (diffData && (diffData.changes || diffData.updates || diffData.diffs)) || [];
    const changes = Array.isArray(rawList) ? rawList : [];
    ctx.state.pendingPriceUpdates = changes;
    if (body) {
      if (!changes.length) {
        body.innerHTML = `<div class="p-empty">Sua tabela de preços já está atualizada.</div>`;
      } else {
        body.innerHTML = `
          <div class="p-table-wrap">
            <table class="p-table">
              <thead>
                <tr><th>Modelo</th><th>Antes</th><th>Depois</th></tr>
              </thead>
              <tbody>
                ${changes.map((c) => `
                  <tr>
                    <td><strong>${core.esc(c.model || c.model_id || c.id || '')}</strong></td>
                    <td class="tabular">${core.esc(c.before != null ? c.before : (c.old_input_per_1m != null ? `$${c.old_input_per_1m}` : '—'))}</td>
                    <td class="tabular">${core.esc(c.after != null ? c.after : (c.new_input_per_1m != null ? `$${c.new_input_per_1m}` : '—'))}</td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        `;
      }
    }
    _open(root, 'price-sync-modal');
  }

  function showToast(ctx, itemOrMsg, kind) {
    const root = ctx.root;
    const core = ns.core;
    if (!root || !itemOrMsg) return;
    const item = typeof itemOrMsg === 'string'
      ? { title: itemOrMsg, tone: kind || 'brand' }
      : itemOrMsg;
    const stack = root.querySelector('#toast-stack');
    if (!stack) return;

    const tone = item.tone || kind || 'brand';
    const toast = document.createElement('div');
    toast.className = `p-toast p-toast-${tone}`;
    toast.innerHTML = `
      <div class="p-toast-body">
        <strong>${core.esc(item.title || 'Aviso')}</strong>
        ${item.body ? `<span>${core.esc(item.body)}</span>` : ''}
      </div>
      <button type="button" class="p-btn p-btn-ghost p-btn-xs" aria-label="Fechar">✕</button>
    `;
    toast.querySelector('button').addEventListener('click', () => toast.remove());
    stack.appendChild(toast);

    const soundCfg = (ctx.state && ctx.state.settings && ctx.state.settings.notifications) || {};
    if (item.playSound && !(ctx.state && ctx.state.notifications && ctx.state.notifications.quiet_active)) {
      core.playNotificationSound(soundCfg.soundPreset || 'soft', soundCfg.soundVolume);
    }

    setTimeout(() => {
      if (toast.parentNode) toast.remove();
    }, Number(item.durationMs || 4500));
  }

  function renderNotifications(ctx, globalOrNotifState) {
    const root = ctx.root;
    const core = ns.core;
    if (!root) return;
    const listEl = root.querySelector('#alerts-drawer-list');
    const clearBtn = root.querySelector('#alerts-clear-hist-btn');
    const markAllBtn = root.querySelector('#alerts-mark-all-btn');
    if (!listEl) return;

    const tab = (ctx.state && ctx.state.notifTab) || 'active';
    const kind = (ctx.state && ctx.state.notifKind) || 'all';
    const parsed = core.getNotificationLists
      ? core.getNotificationLists(
          globalOrNotifState && (globalOrNotifState.notifications !== undefined)
            ? globalOrNotifState
            : { notifications: globalOrNotifState }
        )
      : { active: [], history: [] };
    if (ctx.state) ctx.state.lastNotifications = parsed;
    const items = tab === 'history' ? parsed.history : parsed.active;

    const filtered = items.filter((n) => {
      const isPred = String(n.kind || n.category || '').toLowerCase() === 'predictive' || Boolean(n.predictive);
      if (kind === 'predictive') return isPred;
      if (kind === 'reactive') return !isPred;
      return true;
    });

    if (clearBtn) clearBtn.hidden = tab !== 'history' || !items.length;
    if (markAllBtn) markAllBtn.hidden = tab !== 'active' || !items.length;

    if (!filtered.length) {
      listEl.innerHTML = `<div class="p-empty">${tab === 'history' ? 'Nenhum alerta no histórico.' : 'Nenhum alerta ativo neste filtro.'}</div>`;
      return;
    }

    listEl.innerHTML = filtered.map((n) => {
      const nid = n.id || n.notification_id || '';
      const isPred = String(n.kind || n.category || '').toLowerCase() === 'predictive' || Boolean(n.predictive);
      const cls = isPred ? 'p-notif-pred' : 'p-notif-reactive';
      const badge = isPred ? 'Antecipado' : 'Agora';
      return `
        <div class="p-card p-notif-item ${cls} ${n.read ? 'is-read' : ''}">
          <div class="p-notif-top">
            <span class="p-badge ${isPred ? 'p-badge-pred' : 'p-badge-warn'}">${badge}</span>
            <span class="p-subtle">${core.fmtSpDateTime(n.created_at || n.timestamp)}</span>
          </div>
          <strong>${core.esc(n.title || 'Alerta')}</strong>
          <p class="p-muted">${core.esc(n.message || n.body || '')}</p>
          <div class="p-row-actions">
            ${tab === 'active'
              ? `<button type="button" class="p-btn p-btn-ghost p-btn-xs" data-notif-act="read" data-notif-id="${core.esc(nid)}">Marcar lido</button>
                 <button type="button" class="p-btn p-btn-ghost p-btn-xs" data-notif-act="dismiss" data-notif-id="${core.esc(nid)}">Dispensar</button>`
              : `<button type="button" class="p-btn p-btn-ghost p-btn-xs" data-notif-act="restore" data-notif-id="${core.esc(nid)}">Restaurar</button>`}
          </div>
        </div>
      `;
    }).join('');
  }

  function bind(ctx) {
    const root = ctx.root;
    if (!root) return;

    root.addEventListener('click', async (ev) => {
      const closeBtn = ev.target.closest('[data-close-overlay]');
      if (closeBtn) {
        _close(root, closeBtn.getAttribute('data-close-overlay'));
        return;
      }

      if (ev.target.classList && ev.target.classList.contains('p-backdrop')) {
        ev.target.hidden = true;
        return;
      }

      const tabBtn = ev.target.closest('[data-notif-tab]');
      if (tabBtn) {
        ctx.state.notifTab = tabBtn.getAttribute('data-notif-tab') || 'active';
        root.querySelectorAll('[data-notif-tab]').forEach((b) => b.classList.toggle('is-active', b === tabBtn));
        renderNotifications(ctx, ctx.state.lastNotifications);
        return;
      }

      const kindBtn = ev.target.closest('[data-notif-kind]');
      if (kindBtn) {
        ctx.state.notifKind = kindBtn.getAttribute('data-notif-kind') || 'all';
        root.querySelectorAll('[data-notif-kind]').forEach((b) => b.classList.toggle('is-active', b === kindBtn));
        renderNotifications(ctx, ctx.state.lastNotifications);
        return;
      }

      const actBtn = ev.target.closest('[data-notif-act]');
      if (actBtn && ctx.transport) {
        const action = actBtn.getAttribute('data-notif-act');
        const id = actBtn.getAttribute('data-notif-id');
        try {
          await ctx.transport.notifAction({ action, id });
          if (ctx.refresh) await ctx.refresh();
        } catch (_) {}
        return;
      }

      if (ev.target.closest('#alerts-mark-all-btn') && ctx.transport) {
        try {
          await ctx.transport.notifAction({ action: 'mark_all_read' });
          if (ctx.refresh) await ctx.refresh();
        } catch (_) {}
        return;
      }

      if (ev.target.closest('#alerts-clear-hist-btn') && ctx.transport) {
        try {
          await ctx.transport.notifAction({ action: 'clear_history' });
          if (ctx.refresh) await ctx.refresh();
        } catch (_) {}
        return;
      }

      if (ev.target.closest('#qcal-save-btn') || ev.target.closest('#qcal-reset-only-btn')) {
        const resetOnly = Boolean(ev.target.closest('#qcal-reset-only-btn'));
        const accountId = (root.querySelector('#qcal-account-id') || {}).value || '';
        const pool = (root.querySelector('#qcal-pool') || {}).value || 'gemini';
        const windowType = (root.querySelector('#qcal-window') || {}).value || '5h';
        const pctRaw = (root.querySelector('#qcal-pct') || {}).value;
        const hrs = Number((root.querySelector('#qcal-reset-hours') || {}).value || 0);
        const mins = Number((root.querySelector('#qcal-reset-mins') || {}).value || 0);
        const resetSec = hrs * 3600 + mins * 60;

        const payload = {
          account_id: accountId || undefined,
          pool,
          window: windowType,
          reset_only: resetOnly,
        };
        if (!resetOnly && pctRaw !== '') {
          payload.remaining_pct = Math.max(0, Math.min(100, Number(pctRaw)));
        }
        if (resetSec > 0) {
          payload.reset_in_sec = resetSec;
        }

        if (!ctx.transport) return;
        try {
          await ctx.transport.calibrateQuota(payload);
          _close(root, 'quick-cal-backdrop');
          showToast(ctx, { title: 'Calibração salva', body: 'Estimativas atualizadas.', tone: 'ok' });
          if (ctx.refresh) await ctx.refresh();
        } catch (err) {
          showToast(ctx, { title: 'Erro ao calibrar', body: String(err.message || err), tone: 'danger' });
        }
        return;
      }

      if (ev.target.closest('#price-sync-apply-btn') && ctx.transport) {
        const btn = ev.target.closest('#price-sync-apply-btn');
        btn.disabled = true;
        try {
          await ctx.transport.applyPriceSync((ctx.state && ctx.state.pendingPriceUpdates) || []);
          _close(root, 'price-sync-modal');
          showToast(ctx, { title: 'Preços atualizados', body: 'Tabela sincronizada com sucesso.', tone: 'ok' });
          if (ctx.refresh) await ctx.refresh();
        } catch (err) {
          showToast(ctx, { title: 'Falha ao aplicar preços', body: String(err.message || err), tone: 'danger' });
        } finally {
          btn.disabled = false;
        }
      }
    });

    document.addEventListener('keydown', (ev) => {
      if (ev.key === 'Escape') {
        closeAll(ctx);
      }
    });
  }

  function closeAll(ctx) {
    const root = ctx && ctx.root;
    if (!root) return;
    ['alerts-drawer-backdrop', 'quick-cal-backdrop', 'price-sync-modal', 'how-modal'].forEach((id) => _close(root, id));
  }

  ns.overlays = {
    template,
    bind,
    renderNotifications,
    openCalModal,
    openPriceSyncModal,
    openHowModal,
    openAlertsDrawer,
    closeAll,
    showToast,
  };
})();
