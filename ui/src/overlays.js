/* Overlays: Mockup-aligned Alerts Drawer, Quick Calibration Modal, Price Sync Preview, How It Works & Toast Stack */
(function () {
  'use strict';
  const ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});

  function _parseResetInput(raw) {
    const text = String(raw || '').trim();
    if (!text) return null;
    // Matches "3h30", "3h 34m", "5d 12h", "45m"
    const durMatch = text.match(/^(?:(\d+)\s*d)?\s*(?:(\d+)\s*h)?\s*(?:(\d+)\s*m(?:in)?)?$/i);
    if (durMatch && (durMatch[1] || durMatch[2] || durMatch[3])) {
      const days = Number(durMatch[1] || 0);
      const hrs = Number(durMatch[2] || 0);
      const mins = Number(durMatch[3] || 0);
      const sec = days * 86400 + hrs * 3600 + mins * 60;
      if (sec > 0) return { reset_in_sec: sec };
    }
    // Matches "dd/mm HH:MM" or "dd/mm/yyyy HH:MM"
    const brDt = text.match(/^(\d{1,2})\/(\d{1,2})(?:\/(\d{4}))?\s+(\d{1,2}):(\d{2})$/);
    if (brDt) {
      const now = new Date();
      const dd = Number(brDt[1]);
      const mm = Number(brDt[2]) - 1;
      const yyyy = brDt[3] ? Number(brDt[3]) : now.getFullYear();
      const hh = Number(brDt[4]);
      const mi = Number(brDt[5]);
      const target = new Date(yyyy, mm, dd, hh, mi, 0, 0);
      if (!Number.isNaN(target.getTime())) {
        if (!brDt[3] && target.getTime() < now.getTime() - 86400000) {
          target.setFullYear(target.getFullYear() + 1);
        }
        return { reset_time: target.toISOString() };
      }
    }
    // Matches ISO / datetime-local "YYYY-MM-DDTHH:MM"
    if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(text)) {
      const target = new Date(text);
      if (!Number.isNaN(target.getTime())) {
        return { reset_time: target.toISOString() };
      }
    }
    // Matches clock "16:51"
    const clockMatch = text.match(/^(\d{1,2}):(\d{2})$/);
    if (clockMatch) {
      const h = Number(clockMatch[1]);
      const m = Number(clockMatch[2]);
      if (h >= 0 && h <= 23 && m >= 0 && m <= 59) {
        const now = new Date();
        const target = new Date(now.getTime());
        target.setHours(h, m, 0, 0);
        if (target.getTime() <= now.getTime()) {
          target.setDate(target.getDate() + 1);
        }
        return { reset_time: target.toISOString() };
      }
    }
    return null;
  }

  function template() {
    return `
      <!-- Alerts Drawer -->
      <div id="alerts-drawer-backdrop" class="p-backdrop p-backdrop-drawer" hidden>
        <aside class="p-drawer" role="dialog" aria-modal="true" aria-label="Central de alertas">
          <div class="p-modal-head" style="margin-bottom:0">
            <div>
              <h3 class="p-panel-title-sm">Alertas</h3>
              <p class="p-section-sub">Avisos do momento e alertas antecipados</p>
            </div>
            <div class="p-row" style="gap:6px">
              <button type="button" id="alerts-settings-btn" class="p-btn p-btn-ghost p-btn-xs" title="Abrir configurações de alertas e notificações">${(ns.icons && ns.icons.svg('sliders', { size: 13 })) || ''} Config. alertas</button>
              <button type="button" class="p-btn p-btn-xs" data-close-overlay="alerts-drawer-backdrop" aria-label="Fechar alertas">Fechar</button>
            </div>
          </div>

          <div class="p-row-between">
            <div class="p-seg" role="tablist">
              <button type="button" class="p-seg-btn active is-active" data-notif-tab="active">Ativos</button>
              <button type="button" class="p-seg-btn" data-notif-tab="history">Histórico</button>
            </div>
            <div class="p-seg" role="tablist">
              <button type="button" class="p-seg-btn active is-active" data-notif-kind="all">Todos</button>
              <button type="button" class="p-seg-btn" data-notif-kind="reactive">Agora</button>
              <button type="button" class="p-seg-btn" data-notif-kind="predictive">Antecipados</button>
            </div>
          </div>

          <div id="alerts-drawer-list" class="p-notif-list"></div>

          <div class="p-modal-foot" style="margin-top:0;justify-content:space-between;flex-wrap:wrap;gap:8px">
            <div class="p-row" style="gap:8px">
              <button type="button" id="alerts-mark-all-btn" class="p-btn p-btn-sm">Marcar lidos</button>
              <button type="button" id="alerts-dismiss-all-btn" class="p-btn p-btn-warn p-btn-sm">Dispensar todos</button>
              <button type="button" id="alerts-clear-hist-btn" class="p-btn p-btn-sm" hidden>Limpar histórico</button>
            </div>
          </div>
        </aside>
      </div>

      <!-- Quick Calibration & Reset Modal -->
      <div id="quick-cal-backdrop" class="p-backdrop" hidden>
        <div class="p-modal" role="dialog" aria-modal="true" aria-label="Calibrar cota e renovação">
          <div class="p-modal-head">
            <div>
              <h3 class="p-panel-title-sm">Calibrar saldo e renovação</h3>
              <p id="quick-cal-sub" class="p-section-sub">Informe o que aparece no painel do Antigravity agora.</p>
            </div>
            <button type="button" class="p-btn p-btn-xs" data-close-overlay="quick-cal-backdrop" aria-label="Fechar">${(ns.icons && ns.icons.svg('x', { size: 14 })) || 'X'}</button>
          </div>

          <div class="p-stack">
            <div class="p-form-grid">
              <label class="p-field">
                <span>Conta</span>
                <select id="qcal-account-id" class="p-select"></select>
              </label>
              <label class="p-field">
                <span>Pool</span>
                <select id="qcal-pool" class="p-select">
                  <option value="gemini">Gemini</option>
                  <option value="claude_gpt">Claude / GPT</option>
                </select>
              </label>
              <label class="p-field">
                <span>Ciclo</span>
                <select id="qcal-window" class="p-select">
                  <option value="5h">Ciclo de 5h</option>
                  <option value="weekly">Semanal</option>
                </select>
              </label>
              <label class="p-field">
                <span>Cota restante (%)</span>
                <input id="qcal-pct" type="number" min="0" max="100" step="1" class="p-input tabular" placeholder="Ex.: 80" />
              </label>
            </div>

            <div class="p-field" id="qcal-reset-box">
              <div class="p-row-between" style="align-items:center;margin-bottom:6px">
                <span>Quando reseta (opcional)</span>
                <div class="p-seg" role="tablist" aria-label="Modo de entrada do reset">
                  <button type="button" class="p-seg-btn active is-active" data-qcal-mode="dur">Tempo restante</button>
                  <button type="button" class="p-seg-btn" data-qcal-mode="dt">Data e hora</button>
                </div>
              </div>

              <div id="qcal-dur-row" class="p-row" style="gap:8px;align-items:flex-end">
                <label class="p-field" id="qcal-days-wrap" style="flex:1;margin:0">
                  <span class="p-subtle" style="font-size:11px">Dias</span>
                  <input id="qcal-days" type="number" min="0" max="7" step="1" class="p-input tabular" placeholder="0" />
                </label>
                <label class="p-field" style="flex:1;margin:0">
                  <span class="p-subtle" style="font-size:11px">Horas</span>
                  <input id="qcal-hours" type="number" min="0" max="23" step="1" class="p-input tabular" placeholder="0" />
                </label>
                <label class="p-field" style="flex:1;margin:0">
                  <span class="p-subtle" style="font-size:11px">Minutos</span>
                  <input id="qcal-mins" type="number" min="0" max="59" step="1" class="p-input tabular" placeholder="0" />
                </label>
                <button type="button" id="qcal-clear-reset" class="p-btn p-btn-sm" style="height:36px" title="Limpar horário de reset">Limpar</button>
              </div>

              <div id="qcal-dt-row" class="p-row" style="gap:8px;align-items:center" hidden>
                <input id="qcal-reset-dt" type="datetime-local" class="p-input tabular" style="flex:1" />
                <button type="button" id="qcal-clear-reset-dt" class="p-btn p-btn-sm" style="height:36px" title="Limpar horário de reset">Limpar</button>
              </div>

              <input id="qcal-reset-text" type="hidden" />
              <div id="qcal-reset-preview" class="p-subtle tabular" style="font-size:12px;margin-top:4px">Se deixar vazio, mantém o relógio atual. Em 100%, a contagem começa sozinha no 1º uso.</div>
            </div>
          </div>

          <div class="p-modal-foot">
            <button type="button" class="p-btn p-btn-sm" data-close-overlay="quick-cal-backdrop">Cancelar</button>
            <button type="button" id="qcal-reset-only-btn" class="p-btn p-btn-soft p-btn-sm">Só atualizar reset</button>
            <button type="button" id="qcal-save-btn" class="p-btn p-btn-primary p-btn-sm">Salvar ajuste</button>
          </div>
        </div>
      </div>

      <!-- Price Sync Preview Modal -->
      <div id="price-sync-modal" class="p-backdrop" hidden>
        <div class="p-modal p-modal-wide" role="dialog" aria-modal="true" aria-label="Prévia de atualização de preços">
          <div class="p-modal-head">
            <div>
              <h3 class="p-panel-title-sm">Sincronizar preços por provedor</h3>
              <p class="p-section-sub">Foco nos modelos disponíveis no Antigravity (entrada, saída e cache por 1M tokens).</p>
            </div>
            <span id="price-sync-count" class="p-pill p-pill-brand">0 alterações</span>
          </div>
          <div id="price-sync-controls" class="p-stack-sm" style="margin-bottom:8px">
            <div class="p-row-between" style="flex-wrap:wrap;gap:6px">
              <div class="p-seg" role="group" aria-label="Escopo de modelos">
                <button type="button" class="p-seg-btn active is-active" data-ps-scope="antigravity">Disponíveis no Antigravity</button>
                <button type="button" class="p-seg-btn" data-ps-scope="all">Todos do catálogo</button>
              </div>
              <div class="p-row-actions" style="gap:6px">
                <button type="button" class="p-btn p-btn-xs" id="price-sync-select-visible">Selecionar visíveis</button>
                <button type="button" class="p-btn p-btn-soft p-btn-xs" id="price-sync-clear-sel">Limpar</button>
              </div>
            </div>
            <div class="p-seg" id="price-sync-providers" role="group" aria-label="Filtrar por provedor">
              <button type="button" class="p-seg-btn active is-active" data-ps-prov="all">Todos</button>
              <button type="button" class="p-seg-btn" data-ps-prov="google">Google (Gemini)</button>
              <button type="button" class="p-seg-btn" data-ps-prov="anthropic">Anthropic (Claude)</button>
              <button type="button" class="p-seg-btn" data-ps-prov="openai">OpenAI</button>
            </div>
          </div>
          <div id="price-sync-body" class="p-stack-sm" style="max-height:50vh;overflow:auto;padding-right:2px"></div>
          <div class="p-modal-foot">
            <button type="button" class="p-btn p-btn-sm" data-close-overlay="price-sync-modal">Cancelar</button>
            <button type="button" id="price-sync-apply-btn" class="p-btn p-btn-primary p-btn-sm">Confirmar e aplicar</button>
          </div>
        </div>
      </div>

      <!-- How It Works Modal (4 cards matching mockup) -->
      <div id="how-modal" class="p-backdrop" hidden>
        <div class="p-modal p-modal-wide" role="dialog" aria-modal="true" aria-label="Como calculamos">
          <div class="p-modal-head">
            <div>
              <h3 class="p-panel-title-sm">Como o Agy Pulse calcula</h3>
              <p class="p-section-sub">Explicação simples — sem matemática pesada na frente.</p>
            </div>
            <button type="button" class="p-btn p-btn-xs" data-close-overlay="how-modal">Fechar</button>
          </div>
          <div class="p-stack-sm" style="font-size:12.5px;line-height:1.5">
            <div class="p-sub">
              <strong>1. Cota restante e relógio de reset</strong>
              <p class="p-muted" style="margin:4px 0 0">Cada tarefa concluída atualiza automaticamente a estimativa com base nas suas conferências manuais. Quando uma conta volta a 100%, o relógio de 5h só dispara na primeira tarefa real.</p>
            </div>
            <div class="p-sub">
              <strong>2. Quanto tempo a cota dura (autonomia)</strong>
              <p class="p-muted" style="margin:4px 0 0">Comparamos o seu ritmo recente com o tempo que falta até o reset, mostrando uma faixa segura do cenário típico até o ritmo mais intenso.</p>
            </div>
            <div class="p-sub">
              <strong>3. Qual modelo recomendamos</strong>
              <p class="p-muted" style="margin:4px 0 0">Analisamos quais modelos acertam de primeira em cada tipo de tarefa no seu próprio histórico, equilibrando taxa de sucesso e gasto de cota.</p>
            </div>
            <div class="p-sub">
              <strong>4. Privacidade local</strong>
              <p class="p-muted" style="margin:4px 0 0">Toda telemetria é processada e salva apenas na sua máquina. Nenhum conteúdo de prompt é enviado para fora, exceto se você ativar a análise profunda por conta própria.</p>
            </div>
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

  function openAlertsDrawer(ctx) { _open(ctx.root, 'alerts-drawer-backdrop'); }
  function openHowModal(ctx) { _open(ctx.root, 'how-modal'); }

  function _toLocalDatetimeInput(dt) {
    if (!dt || Number.isNaN(dt.getTime())) return '';
    const pad = (n) => String(n).padStart(2, '0');
    return `${dt.getFullYear()}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())}T${pad(dt.getHours())}:${pad(dt.getMinutes())}`;
  }

  function _syncQcalFromDuration(root) {
    const core = ns.core;
    const winType = (root.querySelector('#qcal-window') || {}).value || '5h';
    const dEl = root.querySelector('#qcal-days');
    const hEl = root.querySelector('#qcal-hours');
    const mEl = root.querySelector('#qcal-mins');
    const dtEl = root.querySelector('#qcal-reset-dt');
    const txtEl = root.querySelector('#qcal-reset-text');
    const prevEl = root.querySelector('#qcal-reset-preview');

    const days = winType === 'weekly' ? Math.max(0, Math.min(7, Number((dEl && dEl.value) || 0))) : 0;
    const hrs = Math.max(0, Math.min(winType === 'weekly' ? 23 : 5, Number((hEl && hEl.value) || 0)));
    const mins = Math.max(0, Math.min(59, Number((mEl && mEl.value) || 0)));
    const sec = days * 86400 + hrs * 3600 + mins * 60;

    if (sec > 0) {
      const target = new Date(Date.now() + sec * 1000);
      if (dtEl) dtEl.value = _toLocalDatetimeInput(target);
      if (txtEl) txtEl.value = core.fmtResetDuration(sec);
      const when = core.fmtResetTarget ? core.fmtResetTarget(target.toISOString()) : '';
      if (prevEl) prevEl.innerHTML = `Renova em: <strong style="color:var(--ink)">${core.esc(core.fmtResetDuration(sec))}</strong>${when ? ` (${core.esc(when)})` : ''}`;
    } else {
      if (dtEl) dtEl.value = '';
      if (txtEl) txtEl.value = '';
      if (prevEl) prevEl.textContent = 'Se deixar vazio, mantém o relógio atual. Em 100%, a contagem começa sozinha no 1º uso.';
    }
  }

  function _syncQcalFromDatetime(root) {
    const core = ns.core;
    const winType = (root.querySelector('#qcal-window') || {}).value || '5h';
    const dEl = root.querySelector('#qcal-days');
    const hEl = root.querySelector('#qcal-hours');
    const mEl = root.querySelector('#qcal-mins');
    const dtEl = root.querySelector('#qcal-reset-dt');
    const txtEl = root.querySelector('#qcal-reset-text');
    const prevEl = root.querySelector('#qcal-reset-preview');
    const raw = (dtEl && dtEl.value) || '';
    if (!raw) {
      if (dEl) dEl.value = '';
      if (hEl) hEl.value = '';
      if (mEl) mEl.value = '';
      if (txtEl) txtEl.value = '';
      if (prevEl) prevEl.textContent = 'Se deixar vazio, mantém o relógio atual. Em 100%, a contagem começa sozinha no 1º uso.';
      return;
    }
    const target = new Date(raw);
    if (Number.isNaN(target.getTime())) return;
    const sec = Math.max(60, Math.round((target.getTime() - Date.now()) / 1000));
    const days = winType === 'weekly' ? Math.floor(sec / 86400) : 0;
    const hrs = Math.floor((sec - days * 86400) / 3600);
    const mins = Math.floor((sec % 3600) / 60);
    if (dEl) dEl.value = days > 0 ? String(days) : '';
    if (hEl) hEl.value = String(hrs);
    if (mEl) mEl.value = String(mins);
    if (txtEl) txtEl.value = raw;
    const when = core.fmtResetTarget ? core.fmtResetTarget(target.toISOString()) : '';
    if (prevEl) prevEl.innerHTML = `Renova em: <strong style="color:var(--ink)">${core.esc(core.fmtResetDuration(sec))}</strong>${when ? ` (${core.esc(when)})` : ''}`;
  }

  function _updateQcalWindowFields(root) {
    const winType = (root.querySelector('#qcal-window') || {}).value || '5h';
    const daysWrap = root.querySelector('#qcal-days-wrap');
    const hoursEl = root.querySelector('#qcal-hours');
    if (daysWrap) daysWrap.hidden = winType !== 'weekly';
    if (hoursEl) hoursEl.max = winType === 'weekly' ? '23' : '5';
  }

  function openCalModal(ctx, opts) {
    const root = ctx.root;
    const core = ns.core;
    if (!root) return;
    const o = opts || {};
    const accSel = root.querySelector('#qcal-account-id');
    const accounts = (ctx.state && Array.isArray(ctx.state.accounts)) ? ctx.state.accounts : [];
    const targetAcc = o.accountId || (ctx.state && ctx.state.active_account_id) || (accounts[0] && accounts[0].id) || '';
    if (accSel) {
      accSel.innerHTML = accounts.length
        ? accounts.map((a) => `<option value="${core.esc(a.id)}" ${a.id === targetAcc ? 'selected' : ''}>${core.esc(a.label || a.name || a.id)}</option>`).join('')
        : `<option value="${core.esc(targetAcc)}">${core.esc(o.accountName || targetAcc || 'Conta ativa')}</option>`;
    }
    const setVal = (id, v) => {
      const el = root.querySelector(`#${id}`);
      if (el) el.value = v;
    };
    const winType = o.windowType || '5h';
    setVal('qcal-pool', o.pool || 'gemini');
    setVal('qcal-window', winType);
    setVal('qcal-pct', o.currentPct !== undefined && o.currentPct !== '' ? String(o.currentPct) : '');
    _updateQcalWindowFields(root);

    // Reset mode toggle back to duration
    root.querySelectorAll('[data-qcal-mode]').forEach((b) => {
      const isDur = b.getAttribute('data-qcal-mode') === 'dur';
      b.classList.toggle('active', isDur);
      b.classList.toggle('is-active', isDur);
    });
    const durRow = root.querySelector('#qcal-dur-row');
    const dtRow = root.querySelector('#qcal-dt-row');
    if (durRow) durRow.hidden = false;
    if (dtRow) dtRow.hidden = true;

    const sec = Number(o.resetSec);
    if (Number.isFinite(sec) && sec > 0) {
      const days = winType === 'weekly' ? Math.floor(sec / 86400) : 0;
      const hrs = Math.floor((sec - days * 86400) / 3600);
      const mins = Math.floor((sec % 3600) / 60);
      setVal('qcal-days', days > 0 ? String(days) : '');
      setVal('qcal-hours', String(hrs));
      setVal('qcal-mins', String(mins));
      _syncQcalFromDuration(root);
    } else {
      setVal('qcal-days', '');
      setVal('qcal-hours', '');
      setVal('qcal-mins', '');
      setVal('qcal-reset-dt', '');
      setVal('qcal-reset-text', '');
      _syncQcalFromDuration(root);
    }
    _open(root, 'quick-cal-backdrop');
  }

  const _PS_PROVIDER_LABELS = {
    google: 'Google (Gemini)',
    anthropic: 'Anthropic (Claude)',
    openai: 'OpenAI',
    other: 'Outros',
  };

  function _inferPsProvider(item) {
    const raw = String((item && item.provider) || '').toLowerCase();
    if (raw === 'google' || raw === 'anthropic' || raw === 'openai') return raw;
    const mid = String((item && (item.model_id || item.model || item.id)) || '').toLowerCase();
    if (mid.includes('gemini')) return 'google';
    if (mid.includes('claude')) return 'anthropic';
    if (mid.includes('gpt') || /^o[134](-|$)/.test(mid)) return 'openai';
    return 'other';
  }

  function _fmtUsdRate(v) {
    if (v === null || v === undefined || v === '' || Number.isNaN(Number(v))) return '—';
    const n = Number(v);
    if (n === 0) return '$0.00';
    return n < 0.1 ? `$${n.toFixed(3)}` : `$${n.toFixed(2)}`;
  }

  function _updatePriceSyncHeader(ctx) {
    const root = ctx.root;
    if (!root) return;
    const ps = ctx.state._priceSync || { items: [], selected: {}, scope: 'antigravity', provider: 'all' };
    const cnt = root.querySelector('#price-sync-count');
    const applyBtn = root.querySelector('#price-sync-apply-btn');
    const scopeItems = ps.items.filter((it) => (ps.scope === 'all' ? true : Boolean(it._inAgy)));
    const visible = scopeItems.filter((it) => (ps.provider === 'all' ? true : it._prov === ps.provider));
    const selectedIds = Object.keys(ps.selected).filter((k) => ps.selected[k]);
    ctx.state.pendingPriceUpdates = ps.items.filter((it) => Boolean(ps.selected[it._key]));
    if (cnt) cnt.textContent = `${visible.length} visíveis · ${selectedIds.length} selecionados`;
    if (applyBtn) {
      applyBtn.disabled = selectedIds.length === 0;
      applyBtn.textContent = selectedIds.length > 0 ? `Confirmar e aplicar (${selectedIds.length})` : 'Confirmar e aplicar';
    }
    return { scopeItems, visible, selectedIds };
  }

  function _renderPriceSyncList(ctx) {
    const root = ctx.root;
    const core = ns.core;
    if (!root) return;
    const ps = ctx.state._priceSync || { items: [], selected: {}, scope: 'antigravity', provider: 'all' };
    const body = root.querySelector('#price-sync-body');
    const summary = _updatePriceSyncHeader(ctx);
    const scopeItems = summary.scopeItems;
    const visible = summary.visible;
    const provCounts = { all: scopeItems.length, google: 0, anthropic: 0, openai: 0 };
    scopeItems.forEach((it) => {
      if (provCounts[it._prov] !== undefined) provCounts[it._prov] += 1;
    });

    root.querySelectorAll('[data-ps-scope]').forEach((b) => {
      const act = b.getAttribute('data-ps-scope') === ps.scope;
      b.classList.toggle('active', act);
      b.classList.toggle('is-active', act);
    });
    root.querySelectorAll('[data-ps-prov]').forEach((b) => {
      const pk = b.getAttribute('data-ps-prov') || 'all';
      const act = pk === ps.provider;
      b.classList.toggle('active', act);
      b.classList.toggle('is-active', act);
      const baseLbl = pk === 'all' ? 'Todos' : (_PS_PROVIDER_LABELS[pk] || pk);
      b.textContent = `${baseLbl} (${provCounts[pk] || 0})`;
    });

    if (!body) return;
    if (!visible.length) {
      body.innerHTML = ps.scope === 'antigravity'
        ? '<div class="p-empty">Todos os modelos disponíveis no Antigravity já estão com os preços atualizados. Use "Todos do catálogo" para consultar outros provedores.</div>'
        : '<div class="p-empty">Nenhuma alteração encontrada para este filtro.</div>';
      return;
    }

    body.innerHTML = visible.map((c) => {
      const oldObj = c.old || {};
      const newObj = c.new || {};
      const isUnchanged = c.action === 'unchanged';
      const isUpdate = !isUnchanged && (c.action === 'update' || oldObj.input_per_1m != null);
      const inVal = newObj.input_per_1m != null ? newObj.input_per_1m : (c.input_per_1m != null ? c.input_per_1m : c.new_input_per_1m);
      const outVal = newObj.output_per_1m != null ? newObj.output_per_1m : (c.output_per_1m != null ? c.output_per_1m : c.new_output_per_1m);
      const cacheVal = newObj.cached_per_1m != null ? newObj.cached_per_1m : c.cached_per_1m;

      let priceLine = '';
      if (isUpdate) {
        const oldIn = oldObj.input_per_1m != null ? oldObj.input_per_1m : c.old_input_per_1m;
        const oldOut = oldObj.output_per_1m != null ? oldObj.output_per_1m : c.old_output_per_1m;
        priceLine =
          `<div style="text-align:right;font-size:11.5px">` +
          `<div>In: <span class="p-subtle" style="text-decoration:line-through">${core.esc(_fmtUsdRate(oldIn))}</span> → <strong style="color:var(--ok)">${core.esc(_fmtUsdRate(inVal))}</strong></div>` +
          `<div>Out: <span class="p-subtle" style="text-decoration:line-through">${core.esc(_fmtUsdRate(oldOut))}</span> → <strong style="color:var(--ok)">${core.esc(_fmtUsdRate(outVal))}</strong></div>` +
          `</div>`;
      } else if (isUnchanged) {
        priceLine =
          `<div style="text-align:right;font-size:11.5px">` +
          `<div>In <strong>${core.esc(_fmtUsdRate(inVal))}</strong> · Out <strong>${core.esc(_fmtUsdRate(outVal))}</strong></div>` +
          `<div class="p-subtle" style="font-size:10.5px">Cache ${core.esc(_fmtUsdRate(cacheVal))} / 1M</div>` +
          `</div>`;
      } else {
        priceLine =
          `<div style="text-align:right;font-size:11.5px">` +
          `<div>In <strong style="color:var(--ok)">${core.esc(_fmtUsdRate(inVal))}</strong> · Out <strong style="color:var(--ok)">${core.esc(_fmtUsdRate(outVal))}</strong></div>` +
          `<div class="p-subtle" style="font-size:10.5px">Cache ${core.esc(_fmtUsdRate(cacheVal))} / 1M</div>` +
          `</div>`;
      }

      const badges = [];
      badges.push(`<span class="p-pill p-pill-neutral" style="font-size:10px">${core.esc(_PS_PROVIDER_LABELS[c._prov] || 'Outro')}</span>`);
      if (c._inAgy) {
        badges.push('<span class="p-pill p-pill-ok" style="font-size:10px">Antigravity</span>');
      }
      if (isUnchanged) {
        badges.push('<span class="p-pill p-pill-info" style="font-size:10px">Preço atualizado</span>');
      }
      if (c.intelligence_index != null) {
        badges.push(`<span class="p-pill p-pill-brand" style="font-size:10px">II ${core.esc(Number(c.intelligence_index).toFixed(1))}</span>`);
      }
      if (c.est_cost_per_task_usd != null && Number(c.est_cost_per_task_usd) > 0) {
        badges.push(`<span class="p-subtle" style="font-size:10.5px">~${core.esc(_fmtUsdRate(c.est_cost_per_task_usd))}/tarefa</span>`);
      }

      if (isUnchanged) {
        return `
          <div class="p-sub p-row-between tabular" style="font-size:12px;gap:10px;align-items:center;opacity:0.86">
            <div style="display:flex;align-items:flex-start;gap:8px;min-width:0;flex:1">
              <span style="width:8px;height:8px;border-radius:50%;background:var(--ok);display:inline-block;margin:5px 3px 0;flex-shrink:0" aria-hidden="true"></span>
              <div style="min-width:0">
                <div style="font-weight:600;word-break:break-word">${core.esc(c.display_name || c.model || c.model_id || c.id || '')}</div>
                <div class="p-subtle" style="font-size:11px">${core.esc(c.model_id || c.id || '')}</div>
                <div style="display:flex;flex-wrap:wrap;gap:4px;margin-top:4px;align-items:center">${badges.join('')}</div>
              </div>
            </div>
            ${priceLine}
          </div>
        `;
      }

      const checked = ps.selected[c._key] ? ' checked' : '';
      return `
        <label class="p-sub p-row-between tabular" style="font-size:12px;gap:10px;cursor:pointer;align-items:center">
          <div style="display:flex;align-items:flex-start;gap:8px;min-width:0;flex:1">
            <input type="checkbox" data-ps-check="${core.esc(c._key)}"${checked} style="margin-top:3px" />
            <div style="min-width:0">
              <div style="font-weight:600;word-break:break-word">${core.esc(c.display_name || c.model || c.model_id || c.id || '')}</div>
              <div class="p-subtle" style="font-size:11px">${core.esc(c.model_id || c.id || '')}</div>
              <div style="display:flex;flex-wrap:wrap;gap:4px;margin-top:4px;align-items:center">${badges.join('')}</div>
            </div>
          </div>
          ${priceLine}
        </label>
      `;
    }).join('');
  }

  function openPriceSyncModal(ctx, diffData) {
    const root = ctx.root;
    if (!root) return;
    const priceChanges = Array.isArray(diffData && diffData.price_changes) ? diffData.price_changes : [];
    const upToDateAgy = Array.isArray(diffData && diffData.antigravity_up_to_date) ? diffData.antigravity_up_to_date : [];
    const addedModels = Array.isArray(diffData && diffData.added) ? diffData.added : [];
    const rawList = (priceChanges.length || upToDateAgy.length || addedModels.length)
      ? priceChanges.concat(upToDateAgy, addedModels)
      : ((diffData && (diffData.changes || diffData.updates || diffData.diffs)) || []);
    const items = (Array.isArray(rawList) ? rawList : []).map((it, idx) => {
      const key = String(it.model_id || it.model || it.id || `row_${idx}`);
      const inAgy = it.in_antigravity !== undefined
        ? Boolean(it.in_antigravity)
        : (it.action === 'update' || it.action === 'unchanged');
      return Object.assign({}, it, {
        _key: key,
        _prov: _inferPsProvider(it),
        _inAgy: inAgy,
      });
    });

    const selected = {};
    items.forEach((it) => {
      if (it._inAgy && it.action !== 'unchanged') selected[it._key] = true;
    });
    const hasAgy = items.some((it) => it._inAgy);
    ctx.state._priceSync = {
      items,
      selected,
      scope: hasAgy ? 'antigravity' : 'all',
      provider: 'all',
    };
    _renderPriceSyncList(ctx);
    _open(root, 'price-sync-modal');
  }

  function showToast(ctx, itemOrMsg, kind) {
    const root = ctx.root;
    const core = ns.core;
    if (!root || !itemOrMsg) return;
    const item = typeof itemOrMsg === 'string'
      ? { title: itemOrMsg, tone: kind || 'ok' }
      : itemOrMsg;
    const stack = root.querySelector('#toast-stack');
    if (!stack) return;

    const tone = item.tone || kind || 'ok';
    const cls = tone === 'pred' ? 'p-notif-pred' : tone === 'warn' ? 'p-notif-reactive' : tone === 'danger' || tone === 'err' ? 'p-notif-critical' : '';
    const pillCls = tone === 'pred' ? 'p-pill-pred' : tone === 'warn' ? 'p-pill-warn' : tone === 'danger' || tone === 'err' ? 'p-pill-danger' : 'p-pill-ok';
    const pillTxt = tone === 'pred' ? 'Antecipado' : tone === 'warn' ? 'Atenção' : tone === 'danger' || tone === 'err' ? 'Erro' : 'Atualizado';

    const hasAction = Boolean(item.actionLabel && typeof item.onAction === 'function');
    const toast = document.createElement('div');
    toast.className = `p-toast ${cls}`;
    toast.innerHTML = `
      <div class="p-row-between">
        <span class="p-pill ${pillCls}">${pillTxt}</span>
        <button type="button" class="p-link-btn" data-toast-close="1" aria-label="Fechar">${(ns.icons && ns.icons.svg('x', { size: 14 })) || 'X'}</button>
      </div>
      <div style="font-size:12.5px;font-weight:600;color:var(--ink)">${core.esc(item.title || 'Aviso')}</div>
      ${item.body ? `<div class="p-muted" style="font-size:12px">${core.esc(item.body)}</div>` : ''}
      ${hasAction ? `<div class="p-row" style="margin-top:4px"><button type="button" class="p-btn p-btn-xs p-btn-soft" data-toast-action="1">${core.esc(item.actionLabel)}</button></div>` : ''}
    `;
    const closeBtn = toast.querySelector('[data-toast-close]');
    if (closeBtn) closeBtn.addEventListener('click', () => toast.remove());
    if (hasAction) {
      const actBtn = toast.querySelector('[data-toast-action]');
      if (actBtn) {
        actBtn.addEventListener('click', () => {
          try { item.onAction(); } finally { toast.remove(); }
        });
      }
    }
    stack.appendChild(toast);

    const soundCfg = (ctx.state && ctx.state.settings && ctx.state.settings.notifications) || {};
    const osSoundHandlesAudio = soundCfg.osNotificationsEnabled !== false && soundCfg.osSoundEnabled !== false;
    if (
      item.playSound
      && !osSoundHandlesAudio
      && !(ctx.state && ctx.state.notifications && ctx.state.notifications.quiet_active)
    ) {
      core.playNotificationSound(soundCfg.soundPreset || 'soft', soundCfg.soundVolume);
    }
    const defaultDuration = hasAction ? 6500 : 4200;
    setTimeout(() => { if (toast.parentNode) toast.remove(); }, Number(item.durationMs || defaultDuration));
  }

  function _humanizeNotifText(text, core) {
    let out = String(text || '');
    if (!out) return '';
    // Replace raw model slugs like gemini-4-neon-low or claude-opus-5.5-high
    out = out.replace(/\b(?:gemini|claude|gpt|o\d)-[a-z0-9._-]+\b/gi, (slug) =>
      core && core.modelLabel ? core.modelLabel(slug) : slug
    );
    // Clean internal mode / tier jargon
    out = out.replace(/\s*\((?:adhoc|plan|T[1-4])\)/gi, '');
    out = out.replace(/\bcode_edit\b/g, 'edição de código');
    out = out.replace(/\bquick_fix\b/g, 'ajuste rápido');
    out = out.replace(/\bdebug\b/g, 'depuração');
    out = out.replace(/\brefactor\b/g, 'refatoração');
    out = out.replace(/\bresearch\b/g, 'pesquisa');
    out = out.replace(/\breview\b/g, 'revisão');
    out = out.replace(/\bchat\b/g, 'conversa rápida');
    out = out.replace(/\btarefas T1\/revisões\b/gi, 'tarefas complexas ou revisões');
    out = out.replace(/\bzona \/compact\b/gi, 'faixa de compactação');
    out = out.replace(/\s{2,}/g, ' ').trim();
    return out;
  }

  function _resolveNotifContext(n, state, core) {
    const chatObj = n && typeof n.chat === 'object' && n.chat ? n.chat : null;
    const actPayload = (n && n.action && n.action.payload) || {};
    const cid = (chatObj && chatObj.conversation_id) || n.conversation_id || actPayload.conversation_id || '';
    const chatMetaMap = (state && state.chat_meta_by_id) || {};
    const meta = (cid && chatMetaMap[cid]) || {};
    const chatLabel = (chatObj && (chatObj.chat_title || chatObj.label)) || meta.chat_title || meta.chat_label || meta.project_name || '';
    const repoName = (chatObj && chatObj.repo_name) || meta.repo_name || '';
    if (chatLabel || cid) {
      return {
        kind: 'chat',
        cid,
        label: chatLabel || (cid ? `Chat ${String(cid).slice(0, 8)}` : ''),
        repo: repoName && repoName !== chatLabel ? repoName : '',
      };
    }
    const accObj = n && typeof n.account === 'object' && n.account ? n.account : null;
    const accId = (accObj && accObj.id) || actPayload.account_id || (n.category && /quota|calibration|rotation/i.test(String(n.category)) ? (state && state.active_account_id) || '' : '');
    const accLabel = (accObj && accObj.label) || (accId && core && core.accountLabel ? core.accountLabel(state, accId) : '');
    if (accLabel) {
      return { kind: 'account', accountId: accId, label: accLabel };
    }
    return null;
  }

  function renderNotifications(ctx, globalOrNotifState) {
    const root = ctx.root;
    const core = ns.core;
    if (!root) return;
    const listEl = root.querySelector('#alerts-drawer-list');
    const clearBtn = root.querySelector('#alerts-clear-hist-btn');
    const markAllBtn = root.querySelector('#alerts-mark-all-btn');
    const dismissAllBtn = root.querySelector('#alerts-dismiss-all-btn');
    if (!listEl) return;

    const tab = (ctx.state && ctx.state.notifTab) || 'active';
    const kind = (ctx.state && ctx.state.notifKind) || 'all';
    const parsed = core.getNotificationLists(
      globalOrNotifState && globalOrNotifState.notifications !== undefined
        ? globalOrNotifState
        : { notifications: globalOrNotifState }
    );
    if (ctx.state) ctx.state.lastNotifications = parsed;
    const items = tab === 'history' ? parsed.history : parsed.active;
    if (tab === 'active' && Array.isArray(items)) {
      items.forEach((n) => {
        if ((n.type === 'modelHealthDrift' || n.type === 'accountRotation') && !n._toasted) {
          n._toasted = true;
          showToast(ctx, { title: n.title || 'Alerta', body: n.body || '', tone: 'warn' });
        }
      });
    }

    const filtered = items.filter((n) => {
      const isPred = String(n.kind || n.category || '').toLowerCase() === 'predictive' || Boolean(n.predictive);
      if (kind === 'predictive') return isPred;
      if (kind === 'reactive') return !isPred;
      return true;
    });

    if (clearBtn) clearBtn.hidden = tab !== 'history' || !items.length;
    if (markAllBtn) markAllBtn.hidden = tab !== 'active' || !items.length || parsed.unreadCount === 0;
    if (dismissAllBtn) dismissAllBtn.hidden = tab !== 'active' || !items.length;

    if (!filtered.length) {
      listEl.innerHTML = `<div class="p-empty">${tab === 'history' ? 'Nenhum alerta no histórico.' : 'Nenhum alerta ativo neste filtro.'}</div>`;
      return;
    }

    listEl.innerHTML = filtered.map((n) => {
      const nid = n.id || n.notification_id || '';
      const isPred = String(n.kind || n.category || '').toLowerCase() === 'predictive' || Boolean(n.predictive);
      const isCrit = String(n.severity || '').toLowerCase() === 'critical';
      const cls = isPred ? 'p-notif-pred' : isCrit ? 'p-notif-critical' : 'p-notif-reactive';
      const pill = isPred ? '<span class="p-pill p-pill-pred">Antecipado</span>' : isCrit ? '<span class="p-pill p-pill-danger">Crítico</span>' : '<span class="p-pill p-pill-warn">Agora</span>';
      const cleanTitle = _humanizeNotifText(n.title || 'Alerta', core);
      const cleanBody = _humanizeNotifText(n.body || n.message || '', core);
      const ctxMeta = _resolveNotifContext(n, ctx.state, core);
      let ctxLineHtml = '';
      if (ctxMeta && ctxMeta.kind === 'chat') {
        ctxLineHtml = `<div class="p-row" style="gap:6px;flex-wrap:wrap;font-size:11.5px;margin-top:2px"><span class="p-subtle">Chat:</span><strong style="font-weight:500">${core.esc(ctxMeta.label)}</strong>${ctxMeta.repo ? `<span class="p-pill p-pill-neutral" style="font-size:10.5px">${core.esc(ctxMeta.repo)}</span>` : ''}</div>`;
      } else if (ctxMeta && ctxMeta.kind === 'account') {
        ctxLineHtml = `<div class="p-row" style="gap:6px;font-size:11.5px;margin-top:2px"><span class="p-subtle">Conta:</span><span class="p-pill p-pill-neutral" style="font-size:10.5px">${core.esc(ctxMeta.label)}</span></div>`;
      }
      const act = n && typeof n.action === 'object' ? n.action : null;
      let shortcutBtn = '';
      if (tab === 'active') {
        if (ctxMeta && ctxMeta.kind === 'chat' && ctxMeta.cid) {
          shortcutBtn = `<button type="button" class="p-btn p-btn-primary p-btn-xs" data-notif-open-chat="${core.esc(ctxMeta.cid)}">Ver chat</button>`;
        } else if (act && act.type === 'calibrate') {
          shortcutBtn = `<button type="button" class="p-btn p-btn-primary p-btn-xs" data-notif-open-cal="1">Calibrar</button>`;
        } else if (act && act.type === 'switch_tab' && act.payload && act.payload.tab) {
          const targetTab = String(act.payload.tab);
          const tabLbl = targetTab === 'accounts' ? 'Ver contas' : targetTab === 'diagnostics' ? 'Ver diagnóstico' : targetTab === 'predict' ? 'Ver plano' : 'Abrir';
          shortcutBtn = `<button type="button" class="p-btn p-btn-xs" data-notif-open-tab="${core.esc(targetTab)}">${core.esc(tabLbl)}</button>`;
        }
      }
      return `
        <div class="p-notif-item ${cls} ${n.read ? 'is-read' : ''}">
          <div class="p-row-between">
            ${pill}
            <span class="p-subtle tabular" style="font-size:12px">${core.fmtSpDateTime(n.created_at || n.timestamp)}</span>
          </div>
          <strong style="font-size:12.5px">${core.esc(cleanTitle)}</strong>
          ${ctxLineHtml}
          <p class="p-muted" style="margin:0;font-size:12px">${core.esc(cleanBody)}</p>
          <div class="p-row-actions">
            ${tab === 'active'
              ? `${shortcutBtn}${!n.read ? `<button type="button" class="p-btn p-btn-xs" data-notif-act="mark_read" data-notif-id="${core.esc(nid)}">Lido</button>` : ''}<button type="button" class="p-btn p-btn-ghost p-btn-xs" data-notif-act="dismiss" data-notif-id="${core.esc(nid)}">Dispensar</button>`
              : `<button type="button" class="p-btn p-btn-xs" data-notif-act="restore" data-notif-id="${core.esc(nid)}">Restaurar</button>`}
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
        root.querySelectorAll('[data-notif-tab]').forEach((b) => {
          b.classList.toggle('active', b === tabBtn);
          b.classList.toggle('is-active', b === tabBtn);
        });
        renderNotifications(ctx, ctx.state);
        return;
      }

      const kindBtn = ev.target.closest('[data-notif-kind]');
      if (kindBtn) {
        ctx.state.notifKind = kindBtn.getAttribute('data-notif-kind') || 'all';
        root.querySelectorAll('[data-notif-kind]').forEach((b) => {
          b.classList.toggle('active', b === kindBtn);
          b.classList.toggle('is-active', b === kindBtn);
        });
        renderNotifications(ctx, ctx.state);
        return;
      }

      if (ev.target.closest('#alerts-settings-btn')) {
        _close(root, 'alerts-drawer-backdrop');
        if (ctx.switchTab) ctx.switchTab('ajustes');
        setTimeout(() => {
          const panel = root.querySelector('#ajustes-alerts-panel');
          if (panel) {
            if (typeof panel.scrollIntoView === 'function') {
              panel.scrollIntoView({ behavior: 'smooth', block: 'center' });
            }
            panel.classList.remove('p-panel-flash');
            void panel.offsetWidth;
            panel.classList.add('p-panel-flash');
          }
        }, 60);
        return;
      }

      const openChatBtn = ev.target.closest('[data-notif-open-chat]');
      if (openChatBtn) {
        const cid = openChatBtn.getAttribute('data-notif-open-chat') || '';
        if (cid && ctx.state) {
          ctx.state.selectedChatId = cid;
          ctx.state.chatPinned = true;
        }
        _close(root, 'alerts-drawer-backdrop');
        if (ctx.switchTab) ctx.switchTab('hoje');
        if (ctx.refresh) ctx.refresh();
        return;
      }

      const openCalBtn = ev.target.closest('[data-notif-open-cal]');
      if (openCalBtn) {
        _close(root, 'alerts-drawer-backdrop');
        if (ctx.openCalModal) ctx.openCalModal();
        return;
      }

      const openTabBtn = ev.target.closest('[data-notif-open-tab]');
      if (openTabBtn) {
        const t = openTabBtn.getAttribute('data-notif-open-tab') || 'hoje';
        _close(root, 'alerts-drawer-backdrop');
        if (ctx.switchTab) ctx.switchTab(t);
        return;
      }

      const applyOptimisticNotif = (action, id, ids) => {
        const st = ctx.state;
        if (!st || !st.notifications) return;
        const idSet = new Set((ids || []).map((x) => String(x)));
        if (id) idSet.add(String(id));
        const raw = st.notifications;

        const mutateArrays = (activeArr, histArr) => {
          let nextActive = Array.isArray(activeArr) ? activeArr.slice() : [];
          let nextHist = Array.isArray(histArr) ? histArr.slice() : [];
          if (action === 'dismiss' && id) {
            const idx = nextActive.findIndex((n) => String(n.id || n.notification_id || '') === String(id));
            if (idx >= 0) {
              const moved = Object.assign({}, nextActive[idx], { dismissed: true, read: true, status: 'dismissed' });
              nextActive.splice(idx, 1);
              if (!nextHist.some((h) => String(h.id || h.notification_id || '') === String(id))) {
                nextHist.unshift(moved);
              }
            }
          } else if (action === 'mark_read' && id) {
            nextActive = nextActive.map((n) => (String(n.id || n.notification_id || '') === String(id) ? Object.assign({}, n, { read: true, status: 'read' }) : n));
          } else if (action === 'restore' && id) {
            const idx = nextHist.findIndex((n) => String(n.id || n.notification_id || '') === String(id));
            if (idx >= 0) {
              const moved = Object.assign({}, nextHist[idx], { dismissed: false, status: 'active' });
              nextHist.splice(idx, 1);
              nextActive.unshift(moved);
            }
          } else if (action === 'mark_all_read') {
            nextActive = nextActive.map((n) => Object.assign({}, n, { read: true, status: 'read' }));
          } else if (action === 'dismiss_all') {
            nextActive.forEach((n) => {
              const nid = String(n.id || n.notification_id || '');
              if (nid && !nextHist.some((h) => String(h.id || h.notification_id || '') === nid)) {
                nextHist.unshift(Object.assign({}, n, { dismissed: true, read: true, status: 'dismissed' }));
              }
            });
            nextActive = [];
          } else if (action === 'clear_history') {
            nextHist = [];
          }
          return { nextActive, nextHist };
        };

        if (Array.isArray(raw)) {
          const active = raw.filter((n) => n && !n.dismissed);
          const hist = raw.filter((n) => n && n.dismissed);
          const res = mutateArrays(active, hist);
          st.notifications = res.nextActive.concat(res.nextHist);
        } else if (typeof raw === 'object') {
          const activeKey = Array.isArray(raw.items) ? 'items' : 'active';
          const res = mutateArrays(raw[activeKey] || [], raw.history || []);
          raw[activeKey] = res.nextActive;
          raw.history = res.nextHist;
          raw.unread_count = res.nextActive.filter((n) => n && !n.read).length;
        }
        renderNotifications(ctx, st);
        if (ctx.updateHeaderBadges) ctx.updateHeaderBadges();
      };

      const actBtn = ev.target.closest('[data-notif-act]');
      if (actBtn && ctx.transport) {
        const action = actBtn.getAttribute('data-notif-act');
        const id = actBtn.getAttribute('data-notif-id');
        applyOptimisticNotif(action, id, null);
        ctx.transport.notifAction({ action, id }).then(() => {
          if (ctx.transport.mode !== 'http' && ctx.refresh) ctx.refresh();
        }).catch(() => {
          if (ctx.refresh) ctx.refresh();
        });
        return;
      }

      if (ev.target.closest('#alerts-mark-all-btn') && ctx.transport) {
        const parsed = ns.core.getNotificationLists(ctx.state);
        const activeIds = parsed.active
          .map((n) => String(n.id || n.notification_id || n.notif_id || ''))
          .filter(Boolean);
        applyOptimisticNotif('mark_all_read', null, activeIds);
        ctx.transport.notifAction({ action: 'mark_all_read', ids: activeIds }).then(() => {
          if (ctx.transport.mode !== 'http' && ctx.refresh) ctx.refresh();
        }).catch(() => {
          if (ctx.refresh) ctx.refresh();
        });
        return;
      }

      if (ev.target.closest('#alerts-dismiss-all-btn') && ctx.transport) {
        const parsed = ns.core.getNotificationLists(ctx.state);
        const activeIds = parsed.active
          .map((n) => String(n.id || n.notification_id || n.notif_id || ''))
          .filter(Boolean);
        applyOptimisticNotif('dismiss_all', null, activeIds);
        showToast(ctx, { title: 'Alertas dispensados', body: 'Todos os alertas ativos foram movidos para o histórico.', tone: 'ok' });
        ctx.transport.notifAction({ action: 'dismiss_all', ids: activeIds }).then(() => {
          if (ctx.transport.mode !== 'http' && ctx.refresh) ctx.refresh();
        }).catch(() => {
          if (ctx.refresh) ctx.refresh();
        });
        return;
      }

      if (ev.target.closest('#alerts-clear-hist-btn') && ctx.transport) {
        applyOptimisticNotif('clear_history', null, null);
        ctx.transport.notifAction({ action: 'clear_history' }).then(() => {
          if (ctx.transport.mode !== 'http' && ctx.refresh) ctx.refresh();
        }).catch(() => {
          if (ctx.refresh) ctx.refresh();
        });
        return;
      }

      const qcalModeBtn = ev.target.closest('[data-qcal-mode]');
      if (qcalModeBtn) {
        const mode = qcalModeBtn.getAttribute('data-qcal-mode') || 'dur';
        root.querySelectorAll('[data-qcal-mode]').forEach((b) => {
          const on = b === qcalModeBtn;
          b.classList.toggle('active', on);
          b.classList.toggle('is-active', on);
        });
        const durRow = root.querySelector('#qcal-dur-row');
        const dtRow = root.querySelector('#qcal-dt-row');
        if (durRow) durRow.hidden = mode !== 'dur';
        if (dtRow) dtRow.hidden = mode !== 'dt';
        return;
      }

      if (ev.target.closest('#qcal-clear-reset') || ev.target.closest('#qcal-clear-reset-dt')) {
        ['qcal-days', 'qcal-hours', 'qcal-mins', 'qcal-reset-dt', 'qcal-reset-text'].forEach((id) => {
          const el = root.querySelector(`#${id}`);
          if (el) el.value = '';
        });
        _syncQcalFromDuration(root);
        return;
      }

      if (ev.target.closest('#qcal-save-btn') || ev.target.closest('#qcal-reset-only-btn')) {
        const clickedBtn = ev.target.closest('#qcal-reset-only-btn') || ev.target.closest('#qcal-save-btn');
        const resetOnly = Boolean(ev.target.closest('#qcal-reset-only-btn'));
        const accountId = (root.querySelector('#qcal-account-id') || {}).value || '';
        const pool = (root.querySelector('#qcal-pool') || {}).value || 'gemini';
        const windowType = (root.querySelector('#qcal-window') || {}).value || '5h';
        const pctRaw = (root.querySelector('#qcal-pct') || {}).value;
        const resetRaw = (root.querySelector('#qcal-reset-text') || {}).value || '';
        const parsedReset = _parseResetInput(resetRaw);

        const payload = {
          account_id: accountId || undefined,
          pool,
          window: windowType,
          reset_only: resetOnly,
        };
        if (!resetOnly && pctRaw !== '') {
          payload.remaining_pct = Math.max(0, Math.min(100, Number(pctRaw)));
        }
        if (parsedReset) {
          Object.assign(payload, parsedReset);
        }
        if (!ctx.transport) return;
        const origLabel = clickedBtn ? clickedBtn.textContent : '';
        if (clickedBtn) {
          clickedBtn.disabled = true;
          clickedBtn.classList.add('is-busy');
          clickedBtn.textContent = 'Salvando…';
        }
        try {
          await ctx.transport.calibrateQuota(payload);
          _close(root, 'quick-cal-backdrop');
          showToast(ctx, { title: resetOnly ? 'Reset atualizado' : 'Cota calibrada', body: 'Estimativas e autonomia recalculadas imediatamente.', tone: 'ok' });
          if (ctx.transport.mode !== 'http' && ctx.refresh) ctx.refresh();
        } catch (err) {
          showToast(ctx, { title: 'Erro ao calibrar', body: String(err.message || err), tone: 'danger' });
        } finally {
          if (clickedBtn) {
            clickedBtn.disabled = false;
            clickedBtn.classList.remove('is-busy');
            clickedBtn.textContent = origLabel;
          }
        }
        return;
      }

      const psScopeBtn = ev.target.closest('[data-ps-scope]');
      if (psScopeBtn && ctx.state && ctx.state._priceSync) {
        ctx.state._priceSync.scope = psScopeBtn.getAttribute('data-ps-scope') || 'antigravity';
        _renderPriceSyncList(ctx);
        return;
      }

      const psProvBtn = ev.target.closest('[data-ps-prov]');
      if (psProvBtn && ctx.state && ctx.state._priceSync) {
        ctx.state._priceSync.provider = psProvBtn.getAttribute('data-ps-prov') || 'all';
        _renderPriceSyncList(ctx);
        return;
      }

      if (ev.target.closest('#price-sync-select-visible') && ctx.state && ctx.state._priceSync) {
        const ps = ctx.state._priceSync;
        ps.items.forEach((it) => {
          if (it.action === 'unchanged') return;
          const inScope = ps.scope === 'all' || Boolean(it._inAgy);
          const inProv = ps.provider === 'all' || it._prov === ps.provider;
          if (inScope && inProv) ps.selected[it._key] = true;
        });
        root.querySelectorAll('#price-sync-body [data-ps-check]').forEach((chk) => {
          chk.checked = true;
        });
        _updatePriceSyncHeader(ctx);
        return;
      }

      if (ev.target.closest('#price-sync-clear-sel') && ctx.state && ctx.state._priceSync) {
        ctx.state._priceSync.selected = {};
        root.querySelectorAll('#price-sync-body [data-ps-check]').forEach((chk) => {
          chk.checked = false;
        });
        _updatePriceSyncHeader(ctx);
        return;
      }

      if (ev.target.closest('#price-sync-apply-btn') && ctx.transport) {
        const btn = ev.target.closest('#price-sync-apply-btn');
        const chosen = ((ctx.state && ctx.state.pendingPriceUpdates) || []).map((it) => {
          const clean = Object.assign({}, it);
          delete clean._key;
          delete clean._prov;
          delete clean._inAgy;
          return clean;
        });
        if (!chosen.length) return;
        btn.disabled = true;
        try {
          await ctx.transport.applyPriceSync(chosen);
          if (ctx.state) {
            ctx.state._modelMatrixDirty = true;
            ctx.state._modelMatrixRenderSig = '';
          }
          _close(root, 'price-sync-modal');
          showToast(ctx, { title: 'Preços sincronizados', body: `${chosen.length} modelo(s) atualizados no catálogo.`, tone: 'ok' });
          if (ctx.refresh) await ctx.refresh();
        } catch (err) {
          showToast(ctx, { title: 'Falha ao aplicar preços', body: String(err.message || err), tone: 'danger' });
        } finally {
          btn.disabled = false;
        }
      }
    });

    root.addEventListener('input', (ev) => {
      const id = ev.target && ev.target.id;
      if (id === 'qcal-days' || id === 'qcal-hours' || id === 'qcal-mins') {
        _syncQcalFromDuration(root);
      } else if (id === 'qcal-reset-dt') {
        _syncQcalFromDatetime(root);
      }
    });

    root.addEventListener('change', (ev) => {
      const psChk = ev.target && ev.target.getAttribute && ev.target.getAttribute('data-ps-check');
      if (psChk && ctx.state && ctx.state._priceSync) {
        ctx.state._priceSync.selected[psChk] = Boolean(ev.target.checked);
        _updatePriceSyncHeader(ctx);
        return;
      }
      const id = ev.target && ev.target.id;
      if (id === 'qcal-window') {
        _updateQcalWindowFields(root);
        _syncQcalFromDuration(root);
      } else if (id === 'qcal-reset-dt') {
        _syncQcalFromDatetime(root);
      }
    });

    document.addEventListener('keydown', (ev) => {
      if (ev.key === 'Escape') closeAll(ctx);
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
    parseResetInput: _parseResetInput,
  };
})();
