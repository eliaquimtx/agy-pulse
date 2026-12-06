/* Tab 1: Hoje — Hero 3-account quotas, actionable insights, 4 KPIs, concurrency & chat context */
(function () {
  'use strict';
  const ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});

  function _toneClass(pct) {
    const n = Number(pct);
    if (!Number.isFinite(n)) return 'neutral';
    if (n <= 15) return 'danger';
    if (n <= 35) return 'warn';
    return 'ok';
  }

  function _poolLabel(pool) {
    return pool === 'claude_gpt' ? 'Claude / GPT' : 'Gemini';
  }

  function template() {
    return `
      <section class="p-view p-stack" data-view="hoje">
        <div id="live-advisory-banner" class="p-banner p-banner-info" hidden></div>
        <div id="quota-anomaly-banner" class="p-banner p-banner-warn" hidden></div>

        <article class="p-panel p-hero">
          <div class="p-panel-head">
            <div>
              <h2 class="p-panel-title">Suas contas e tempo disponível</h2>
              <p id="hoje-hero-summary" class="p-subtle">Carregando saldo e renovação das contas…</p>
            </div>
            <div class="p-seg" role="tablist" aria-label="Escolher conjunto de modelos">
              <button type="button" class="p-seg-btn is-active" data-hoje-pool="gemini" role="tab" aria-selected="true">Gemini</button>
              <button type="button" class="p-seg-btn" data-hoje-pool="claude_gpt" role="tab" aria-selected="false">Claude / GPT</button>
            </div>
          </div>
          <div id="live-quota-grid" class="p-quota-grid"></div>
        </article>

        <article class="p-panel">
          <div class="p-panel-head">
            <div>
              <h3 class="p-panel-title">O que você pode melhorar agora</h3>
              <p class="p-subtle">Sugestões práticas baseadas no seu uso recente</p>
            </div>
            <button type="button" class="p-btn p-btn-ghost p-btn-sm" data-hoje-open-how>Como calculamos?</button>
          </div>
          <div id="hoje-insights-grid" class="p-insights-grid"></div>
        </article>

        <div id="hoje-kpi-grid" class="p-kpi-grid">
          <article class="p-card p-kpi">
            <span class="p-kpi-label">Horas ativas</span>
            <strong id="kpi-active-hours" class="p-kpi-val tabular">—</strong>
            <span id="kpi-active-sub" class="p-subtle">Tempo real de agente</span>
          </article>
          <article class="p-card p-kpi">
            <span class="p-kpi-label">Economia acumulada</span>
            <strong id="kpi-savings" class="p-kpi-val tabular">—</strong>
            <span id="kpi-savings-sub" class="p-subtle">Ciclos poupados</span>
          </article>
          <article class="p-card p-kpi">
            <span class="p-kpi-label">Reaproveitamento de cache</span>
            <strong id="kpi-cache" class="p-kpi-val tabular">—</strong>
            <span id="kpi-cache-sub" class="p-subtle">Tokens reaproveitados</span>
          </article>
          <article class="p-card p-kpi">
            <span class="p-kpi-label">Acerto de primeira</span>
            <strong id="kpi-first-pass" class="p-kpi-val tabular">—</strong>
            <span id="kpi-first-pass-sub" class="p-subtle">Sem retrabalho imediato</span>
          </article>
        </div>

        <article id="pool-concurrency-card" class="p-panel p-strip" hidden>
          <div class="p-strip-main">
            <span class="p-badge p-badge-warn">Ritmo elevado</span>
            <div id="pool-concurrency-text" class="p-strip-text"></div>
          </div>
          <button type="button" class="p-btn p-btn-secondary p-btn-sm" data-hoje-sim-concurrency>Simular + chats</button>
        </article>

        <article id="hoje-chat" class="p-panel">
          <div class="p-panel-head">
            <div>
              <h3 class="p-panel-title">Chat atual e últimas tarefas</h3>
              <p id="chat-meta-sub" class="p-subtle">Acompanhe o peso do contexto antes de compactar</p>
            </div>
            <div class="p-row-actions">
              <select id="chat-switcher-sel" class="p-select" aria-label="Selecionar conversa"></select>
              <button type="button" id="chat-pin-btn" class="p-btn p-btn-ghost p-btn-sm" aria-pressed="false" title="Fixar conversa selecionada">Fixar</button>
            </div>
          </div>

          <div class="p-ctx-box">
            <div class="p-ctx-top">
              <span class="p-muted">Uso da janela de contexto</span>
              <strong id="chat-ctx-pct" class="tabular">—</strong>
            </div>
            <div class="p-bar">
              <div id="chat-ctx-bar" class="p-bar-fill" style="width:0%"></div>
            </div>
            <div id="chat-dot-grid" class="p-dot-grid" aria-hidden="true"></div>
            <div class="p-ctx-foot">
              <span id="chat-compact-hint" class="p-subtle">Turnos estimados até compactar: —</span>
              <div class="p-mini-kpis">
                <span class="p-chip tabular">Tokens: <strong id="chat-kpi-tokens">—</strong></span>
                <span class="p-chip tabular">Custo: <strong id="chat-kpi-cost">—</strong></span>
                <span class="p-chip tabular">Cache: <strong id="chat-kpi-cache">—</strong></span>
              </div>
            </div>
          </div>

          <div id="chat-task-list" class="p-task-list"></div>
        </article>
      </section>
    `;
  }

  function _dispatchInsightAction(ctx, action) {
    const act = String(action || '').trim();
    if (!act) return;
    if (act === 'open:how') {
      if (ctx.openHowModal) ctx.openHowModal();
      return;
    }
    if (act === 'open:cal') {
      if (ctx.openCalModal) ctx.openCalModal({});
      return;
    }
    if (act.startsWith('pool:')) {
      const pool = act.slice(5);
      ctx.state.selectedPool = pool === 'claude_gpt' ? 'claude_gpt' : 'gemini';
      if (ctx.rerender) ctx.rerender();
      return;
    }
    if (act.startsWith('scroll:')) {
      const targetId = act.slice(7);
      const el = document.getElementById(targetId);
      if (el && typeof el.scrollIntoView === 'function') {
        el.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
      return;
    }
    if (act.startsWith('tab:')) {
      const parts = act.split(':');
      const tab = parts[1] || 'hoje';
      const sub = parts[2] || null;
      if (ctx.switchTab) ctx.switchTab(tab, sub);
    }
  }

  function bind(ctx) {
    const root = ctx.root;
    if (!root) return;

    root.addEventListener('click', async (ev) => {
      const poolBtn = ev.target.closest('[data-hoje-pool]');
      if (poolBtn) {
        const pool = poolBtn.getAttribute('data-hoje-pool') || 'gemini';
        ctx.state.selectedPool = pool;
        root.querySelectorAll('[data-hoje-pool]').forEach((b) => {
          const active = b.getAttribute('data-hoje-pool') === pool;
          b.classList.toggle('is-active', active);
          b.setAttribute('aria-selected', active ? 'true' : 'false');
        });
        if (ctx.rerender) ctx.rerender();
        return;
      }

      if (ev.target.closest('[data-hoje-open-how]')) {
        if (ctx.openHowModal) ctx.openHowModal();
        return;
      }

      if (ev.target.closest('[data-hoje-sim-concurrency]')) {
        ctx.state.pendingSimMode = 'concurrency';
        if (ctx.switchTab) ctx.switchTab('planejar', 'sim');
        return;
      }

      const switchAccBtn = ev.target.closest('[data-switch-account]');
      if (switchAccBtn) {
        const accountId = switchAccBtn.getAttribute('data-switch-account');
        if (!accountId || !ctx.transport) return;
        switchAccBtn.disabled = true;
        try {
          await ctx.transport.switchAccount({ account_id: accountId });
          if (ctx.showToast) {
            ctx.showToast({ title: 'Conta ativa atualizada', body: 'Alternância aplicada com sucesso.', tone: 'ok' });
          }
          if (ctx.refresh) await ctx.refresh();
        } catch (err) {
          if (ctx.showToast) {
            ctx.showToast({ title: 'Falha ao trocar conta', body: String(err.message || err), tone: 'danger' });
          }
        } finally {
          switchAccBtn.disabled = false;
        }
        return;
      }

      const calRow = ev.target.closest('[data-cal-trigger]');
      if (calRow) {
        if (ctx.openCalModal) {
          ctx.openCalModal({
            accountId: calRow.getAttribute('data-account-id') || '',
            accountName: calRow.getAttribute('data-account-name') || '',
            pool: calRow.getAttribute('data-pool') || ctx.state.selectedPool || 'gemini',
            windowType: calRow.getAttribute('data-window') || '5h',
            currentPct: calRow.getAttribute('data-pct') || '',
            resetSec: calRow.getAttribute('data-reset-sec') || '',
          });
        }
        return;
      }

      const insightBtn = ev.target.closest('[data-insight-action]');
      if (insightBtn) {
        _dispatchInsightAction(ctx, insightBtn.getAttribute('data-insight-action'));
        return;
      }

      const anomalyBtn = ev.target.closest('[data-anomaly-action]');
      if (anomalyBtn && ctx.transport) {
        const resolution = anomalyBtn.getAttribute('data-anomaly-action');
        anomalyBtn.disabled = true;
        try {
          await ctx.transport.resolveAnomaly({ resolution });
          if (ctx.showToast) {
            ctx.showToast({ title: 'Calibração ajustada', body: 'Obrigado pelo retorno.', tone: 'ok' });
          }
          if (ctx.refresh) await ctx.refresh();
        } catch (err) {
          if (ctx.showToast) {
            ctx.showToast({ title: 'Erro ao resolver alerta', body: String(err.message || err), tone: 'danger' });
          }
        } finally {
          anomalyBtn.disabled = false;
        }
        return;
      }

      const fbBtn = ev.target.closest('[data-task-feedback]');
      if (fbBtn && ctx.transport) {
        const taskId = fbBtn.getAttribute('data-task-id');
        const rating = Number(fbBtn.getAttribute('data-task-feedback'));
        fbBtn.disabled = true;
        try {
          await ctx.transport.submitTaskFeedback(taskId, rating);
          if (ctx.refresh) await ctx.refresh();
        } catch (_) {
          fbBtn.disabled = false;
        }
        return;
      }

      const pinBtn = ev.target.closest('#chat-pin-btn');
      if (pinBtn) {
        ctx.state.chatPinned = !ctx.state.chatPinned;
        pinBtn.setAttribute('aria-pressed', ctx.state.chatPinned ? 'true' : 'false');
        pinBtn.classList.toggle('is-active', ctx.state.chatPinned);
        pinBtn.textContent = ctx.state.chatPinned ? 'Fixado' : 'Fixar';
      }
    });

    root.addEventListener('change', async (ev) => {
      if (ev.target && ev.target.id === 'chat-switcher-sel') {
        ctx.state.selectedChatId = ev.target.value || '';
        ctx.state.chatPinned = Boolean(ctx.state.selectedChatId);
        if (ctx.refresh) await ctx.refresh();
      }
    });
  }

  function _renderBanners(root, globalState) {
    const core = ns.core;
    const advEl = root.querySelector('#live-advisory-banner');
    const adv = globalState && (globalState.live_advisory || globalState.advisory);
    if (advEl) {
      if (adv && (adv.message || adv.title)) {
        advEl.hidden = false;
        advEl.innerHTML = `
          <div class="p-banner-body">
            <strong>${core.esc(adv.title || 'Aviso ao vivo')}</strong>
            <span>${core.esc(adv.message || '')}</span>
          </div>
        `;
      } else {
        advEl.hidden = true;
        advEl.innerHTML = '';
      }
    }

    const anomEl = root.querySelector('#quota-anomaly-banner');
    const anom = globalState && (globalState.pending_quota_anomaly || globalState.quota_anomaly);
    if (anomEl) {
      if (anom && (anom.active !== false)) {
        anomEl.hidden = false;
        anomEl.innerHTML = `
          <div class="p-banner-body">
            <strong>Cota voltou a responder após 0%</strong>
            <span>${core.esc(anom.message || 'O que aconteceu para a cota voltar a funcionar?')}</span>
          </div>
          <div class="p-row-actions">
            <button type="button" class="p-btn p-btn-secondary p-btn-sm" data-anomaly-action="account_switch">Foi troca de conta</button>
            <button type="button" class="p-btn p-btn-ghost p-btn-sm" data-anomaly-action="early_reset">Google resetou antes</button>
          </div>
        `;
      } else {
        anomEl.hidden = true;
        anomEl.innerHTML = '';
      }
    }
  }

  function _renderHeroQuotas(ctx, root, globalState) {
    const core = ns.core;
    const copy = ns.copy;
    const pool = ctx.state.selectedPool || 'gemini';
    const grid = root.querySelector('#live-quota-grid');
    const summaryEl = root.querySelector('#hoje-hero-summary');
    if (!grid) return;

    root.querySelectorAll('[data-hoje-pool]').forEach((b) => {
      const active = b.getAttribute('data-hoje-pool') === pool;
      b.classList.toggle('is-active', active);
      b.setAttribute('aria-selected', active ? 'true' : 'false');
    });

    const accounts = Array.isArray(globalState && globalState.accounts) ? globalState.accounts : [];
    const activeId = (globalState && globalState.active_account_id) || '';
    const runwayMap = (globalState && globalState.runway_by_account) || {};
    const predRunway = (globalState && globalState.predictions && globalState.predictions.runway_by_pool) || {};

    if (!accounts.length) {
      grid.innerHTML = `<div class="p-empty">Nenhuma conta cadastrada ainda. Abra <strong>Contas</strong> para adicionar suas contas.</div>`;
      if (summaryEl) summaryEl.textContent = 'Cadastre suas contas para acompanhar saldo e tempo de renovação.';
      return;
    }

    let totalPct5h = 0;
    let calibratedCount = 0;
    const cardsHtml = accounts.map((acc) => {
      const accId = acc.id || acc.account_id || '';
      const accName = acc.label || acc.display_name || acc.name || accId || 'Conta';
      const isActive = accId === activeId || Boolean(acc.is_active);
      const wins = core.getAccountQuotaWindows(globalState, accId, pool);
      const win5h = wins.win5h || {};
      const winW = wins.winWeekly || {};

      const pct5h = win5h.estimated_remaining_pct != null ? Number(win5h.estimated_remaining_pct) : NaN;
      const pctW = winW.estimated_remaining_pct != null ? Number(winW.estimated_remaining_pct) : NaN;
      if (Number.isFinite(pct5h)) {
        totalPct5h += Math.max(0, Math.min(100, pct5h));
        calibratedCount += 1;
      }

      const reset5h = copy.humanizeReset(win5h);
      const resetW = copy.humanizeReset(winW);
      const runwayObj = (runwayMap[accId] && runwayMap[accId][pool]) || (isActive ? predRunway[pool] : null) || null;
      const runwayInfo = copy.humanizeRunway(runwayObj, win5h);
      const tone5h = _toneClass(pct5h);
      const toneW = _toneClass(pctW);

      return `
        <div class="p-card p-acc-card ${isActive ? 'is-active' : ''}">
          <div class="p-acc-head">
            <div class="p-acc-title-wrap">
              <strong class="p-acc-name">${core.esc(accName)}</strong>
              ${isActive ? '<span class="p-badge p-badge-brand">Ativa</span>' : ''}
            </div>
            ${!isActive ? `<button type="button" class="p-btn p-btn-ghost p-btn-xs" data-switch-account="${core.esc(accId)}">Usar esta</button>` : ''}
          </div>

          <button type="button" class="p-quota-row" data-cal-trigger
            data-account-id="${core.esc(accId)}"
            data-account-name="${core.esc(accName)}"
            data-pool="${core.esc(pool)}"
            data-window="5h"
            data-pct="${Number.isFinite(pct5h) ? Math.round(pct5h) : ''}"
            data-reset-sec="${Number.isFinite(Number(win5h.reset_remaining_sec)) ? Math.round(Number(win5h.reset_remaining_sec)) : ''}"
            title="Clique para calibrar saldo ou tempo de renovação">
            <div class="p-quota-row-top">
              <span class="p-muted">Ciclo de 5h · ${_poolLabel(pool)}</span>
              <strong class="tabular p-tone-${tone5h}">${Number.isFinite(pct5h) ? `${Math.round(pct5h)}%` : '—'}</strong>
            </div>
            <div class="p-bar">
              <div class="p-bar-fill p-fill-${tone5h}" style="width:${Number.isFinite(pct5h) ? Math.max(0, Math.min(100, pct5h)) : 0}%"></div>
            </div>
            <div class="p-quota-row-meta">
              <span class="p-tone-${runwayInfo.tone}">${core.esc(runwayInfo.text)}</span>
              <span class="p-subtle">${core.esc(reset5h.text)}</span>
            </div>
          </button>

          <button type="button" class="p-quota-row p-quota-row-compact" data-cal-trigger
            data-account-id="${core.esc(accId)}"
            data-account-name="${core.esc(accName)}"
            data-pool="${core.esc(pool)}"
            data-window="weekly"
            data-pct="${Number.isFinite(pctW) ? Math.round(pctW) : ''}"
            data-reset-sec="${Number.isFinite(Number(winW.reset_remaining_sec)) ? Math.round(Number(winW.reset_remaining_sec)) : ''}"
            title="Clique para calibrar cota semanal">
            <div class="p-quota-row-top">
              <span class="p-subtle">Semanal</span>
              <span class="tabular p-tone-${toneW}">${Number.isFinite(pctW) ? `${Math.round(pctW)}%` : '—'}</span>
            </div>
            <div class="p-bar p-bar-thin">
              <div class="p-bar-fill p-fill-${toneW}" style="width:${Number.isFinite(pctW) ? Math.max(0, Math.min(100, pctW)) : 0}%"></div>
            </div>
            <div class="p-quota-row-meta">
              <span class="p-subtle">${core.esc(resetW.text)}</span>
              <span class="p-subtle">Clique para calibrar</span>
            </div>
          </button>
        </div>
      `;
    }).join('');

    grid.innerHTML = cardsHtml;
    if (summaryEl) {
      const avg = calibratedCount ? Math.round(totalPct5h / calibratedCount) : null;
      summaryEl.textContent = avg !== null
        ? `${accounts.length} conta(s) monitorada(s) em ${_poolLabel(pool)} · Média disponível no ciclo de 5h: ${avg}%`
        : `${accounts.length} conta(s) em ${_poolLabel(pool)} · Clique em qualquer barra para calibrar.`;
    }
  }

  function _renderInsights(root, globalState) {
    const core = ns.core;
    const grid = root.querySelector('#hoje-insights-grid');
    if (!grid) return;
    const insights = Array.isArray(globalState && globalState.insights) ? globalState.insights : [];
    if (!insights.length) {
      grid.innerHTML = `<div class="p-empty">Tudo equilibrado por aqui. Continue usando normalmente e novas dicas aparecerão conforme o histórico cresce.</div>`;
      return;
    }
    grid.innerHTML = insights.slice(0, 4).map((item) => {
      const sev = String(item.severity || 'info').toLowerCase();
      const tone = sev === 'danger' || sev === 'critical' ? 'danger' : sev === 'warn' || sev === 'warning' ? 'warn' : sev === 'ok' || sev === 'success' ? 'ok' : 'pred';
      const btnLabel = item.action_label || item.cta_label || '';
      const btnTarget = item.action_target || item.action || '';
      return `
        <div class="p-card p-insight-card p-insight-${tone}">
          <div class="p-insight-body" style="width:100%">
            <div class="p-row-between" style="margin-bottom:4px">
              ${item.badge ? `<span class="p-badge p-badge-${tone}">${core.esc(item.badge)}</span>` : '<span></span>'}
              ${item.metric ? `<span class="p-subtle tabular" style="font-weight:600">${core.esc(item.metric)}</span>` : ''}
            </div>
            <strong class="p-insight-title">${core.esc(item.title || 'Dica de uso')}</strong>
            <p class="p-muted">${core.esc(item.body || item.message || '')}</p>
          </div>
          ${btnLabel ? `<button type="button" class="p-btn p-btn-secondary p-btn-xs" data-insight-action="${core.esc(btnTarget)}">${core.esc(btnLabel)}</button>` : ''}
        </div>
      `;
    }).join('');
  }

  function _renderKpisAndConcurrency(root, globalState) {
    const core = ns.core;
    const kpis = (globalState && globalState.kpis) || {};
    const setText = (id, val) => {
      const el = root.querySelector(`#${id}`);
      if (el) el.textContent = val;
    };

    const activeMin = kpis.total_active_hours != null
      ? Number(kpis.total_active_hours) * 60
      : Number(kpis.active_minutes || kpis.active_time_min || 0);
    setText('kpi-active-hours', activeMin > 0 ? core.fmtDurationMin(activeMin) : '0min');
    setText('kpi-active-sub', `${Number(kpis.total_tasks || kpis.tasks_count || 0)} tarefas registradas`);

    const savedUsd = Number(kpis.total_savings_usd ?? kpis.savings_usd ?? kpis.estimated_savings_usd ?? 0);
    const savedQuotaPct = Number(kpis.total_savings_quota_pct_5h || 0);
    const savedCycles = Number(kpis.cycles_saved || (savedQuotaPct > 0 ? savedQuotaPct / 100 : 0));
    setText('kpi-savings', core.fmtUsd(savedUsd));
    setText('kpi-savings-sub', savedCycles > 0 ? `~${savedCycles.toFixed(1)} ciclos de 5h poupados` : 'Via escolha de modelo e cache');

    const rawCache = kpis.avg_cache_hit_ratio ?? kpis.cache_hit_pct ?? kpis.cache_reuse_pct;
    const cachePct = rawCache != null ? (Number(rawCache) <= 1 ? Number(rawCache) * 100 : Number(rawCache)) : NaN;
    setText('kpi-cache', Number.isFinite(cachePct) ? core.fmtPct(cachePct, 0) : '—');
    setText('kpi-cache-sub', kpis.cache_tokens ? `${core.fmtK(kpis.cache_tokens)} tokens em cache` : 'Tokens reaproveitados');

    const rawFp = kpis.first_pass_rate ?? kpis.first_pass_pct ?? kpis.first_pass_rate_pct;
    const firstPass = rawFp != null ? (Number(rawFp) <= 1 ? Number(rawFp) * 100 : Number(rawFp)) : NaN;
    setText('kpi-first-pass', Number.isFinite(firstPass) ? core.fmtPct(firstPass, 0) : '—');
    setText('kpi-first-pass-sub', 'Sem retrabalho imediato');

    const concCard = root.querySelector('#pool-concurrency-card');
    const concText = root.querySelector('#pool-concurrency-text');
    const conc = (globalState && (globalState.pool_concurrency || globalState.concurrency)) || {};
    const activeChats = Number(conc.total_active_primary ?? conc.active_chats ?? conc.parallel_chats ?? 0);
    const workers = Number(conc.total_active_workers || 0);
    const elevated = Boolean(conc.elevated_burn) || activeChats >= 2 || workers >= 2;
    if (concCard) {
      concCard.hidden = !elevated;
      if (elevated && concText) {
        const extra = workers > 0 ? ` (+${workers} subagente${workers > 1 ? 's' : ''})` : '';
        const hint = conc.spillover_hint ? ` · ${conc.spillover_hint}` : '';
        concText.textContent = `${activeChats || 2} chats ativos em paralelo${extra}${hint}`;
      }
    }
  }

  function _renderChat(ctx, root, globalState, chatState) {
    const core = ns.core;
    const sel = root.querySelector('#chat-switcher-sel');
    const chats = Array.isArray(globalState && globalState.recent_sessions)
      ? globalState.recent_sessions
      : Array.isArray(globalState && globalState.recent_chats) ? globalState.recent_chats : [];
    const activeChat = (chatState && chatState.conversation_id ? chatState : null)
      || (globalState && (globalState.latest_chat || globalState.active_chat)) || {};
    const currentId = ctx.state.selectedChatId || activeChat.conversation_id || activeChat.id || '';

    if (sel) {
      const opts = chats.length
        ? chats.map((c) => {
            const cid = c.conversation_id || c.id || '';
            const label = c.chat_label || c.chat_title || c.title || c.project_name || cid.slice(0, 12) || 'Conversa';
            return `<option value="${core.esc(cid)}" ${cid === currentId ? 'selected' : ''}>${core.esc(label)}</option>`;
          }).join('')
        : `<option value="">Conversa atual</option>`;
      sel.innerHTML = opts;
    }

    const tasks = Array.isArray(activeChat.tasks) ? activeChat.tasks : Array.isArray(globalState && globalState.recent_tasks) ? globalState.recent_tasks : [];
    const lastTask = tasks.length ? tasks[tasks.length - 1] : {};
    const totals = activeChat.totals || {};
    const budget = Number(activeChat.context_compact_target_tokens || activeChat.context_budget_tokens || activeChat.model_context_window || 200000);
    const ctxTokens = Number(lastTask.context_after_tokens || totals.peak_context_tokens || 0);
    const computedPct = budget > 0 && ctxTokens > 0 ? (ctxTokens / budget) * 100 : 0;
    const ctxPct = Math.max(0, Math.min(100, Number(activeChat.context_pct ?? activeChat.ctx_pct ?? computedPct)));

    const ctxPctEl = root.querySelector('#chat-ctx-pct');
    const ctxBar = root.querySelector('#chat-ctx-bar');
    const dotGrid = root.querySelector('#chat-dot-grid');
    if (ctxPctEl) ctxPctEl.textContent = ctxTokens > 0 ? `${Math.round(ctxPct)}% (${core.fmtK(ctxTokens)} tokens)` : `${Math.round(ctxPct)}%`;
    if (ctxBar) {
      ctxBar.style.width = `${ctxPct}%`;
      ctxBar.className = `p-bar-fill p-fill-${ctxPct >= 80 ? 'danger' : ctxPct >= 60 ? 'warn' : 'ok'}`;
    }
    if (dotGrid) {
      const filled = Math.round((ctxPct / 100) * 20);
      let dots = '';
      for (let i = 0; i < 20; i++) {
        dots += `<span class="p-dot ${i < filled ? 'is-filled' : ''}"></span>`;
      }
      dotGrid.innerHTML = dots;
    }

    const latestBehavior = (globalState && globalState.predictions && globalState.predictions.latest_chat_behavior) || {};
    const turns = activeChat.turns_to_compact ?? latestBehavior.turns_to_150k;
    const hintEl = root.querySelector('#chat-compact-hint');
    if (hintEl) {
      hintEl.textContent = turns != null && Number.isFinite(Number(turns))
        ? `Turnos estimados até compactar: ~${Math.max(0, Math.round(Number(turns)))}`
        : 'Contexto saudável neste chat';
    }

    const setText = (id, val) => {
      const el = root.querySelector(`#${id}`);
      if (el) el.textContent = val;
    };
    const rawChatCache = totals.avg_cache_hit_ratio ?? activeChat.cache_hit_pct;
    const chatCachePct = rawChatCache != null ? (Number(rawChatCache) <= 1 ? Number(rawChatCache) * 100 : Number(rawChatCache)) : NaN;
    setText('chat-kpi-tokens', core.fmtK(ctxTokens || activeChat.total_tokens || 0));
    setText('chat-kpi-cost', core.fmtUsd(totals.total_usd_equivalent ?? activeChat.cost_usd ?? activeChat.total_cost_usd ?? 0));
    setText('chat-kpi-cache', Number.isFinite(chatCachePct) ? core.fmtPct(chatCachePct, 0) : '—');

    const taskList = root.querySelector('#chat-task-list');
    if (taskList) {
      if (!tasks.length) {
        taskList.innerHTML = `<div class="p-empty">Nenhuma tarefa registrada neste chat ainda.</div>`;
      } else {
        const recent = tasks.slice(-8).reverse();
        taskList.innerHTML = recent.map((t) => {
          const tid = t.task_id || t.id || '';
          const rating = Number(t.user_feedback || t.user_rating || 0);
          const tokTotal = Number(t.total_tokens || ((t.input_tokens || 0) + (t.cache_read_tokens || 0) + (t.output_tokens || 0)));
          const title = t.checklist_step_title || t.summary || t.title || ns.copy.humanizeArchetype(t.task_archetype || t.archetype);
          const modName = core.modelLabel(t.model_id || t.model || '');
          return `
            <div class="p-task-row">
              <div class="p-task-main">
                <strong>${core.esc(title)}</strong>
                <span class="p-subtle">${core.esc(modName)} · ${core.fmtK(tokTotal)} tokens · ${core.fmtUsd(t.usd_equivalent ?? t.cost_usd ?? 0)}</span>
              </div>
              <div class="p-row-actions">
                <button type="button" class="p-btn p-btn-ghost p-btn-xs ${rating > 0 ? 'is-active' : ''}" data-task-id="${core.esc(tid)}" data-task-feedback="1" title="Boa resposta">👍</button>
                <button type="button" class="p-btn p-btn-ghost p-btn-xs ${rating < 0 ? 'is-active' : ''}" data-task-id="${core.esc(tid)}" data-task-feedback="-1" title="Poderia melhorar">👎</button>
              </div>
            </div>
          `;
        }).join('');
      }
    }
  }

  function render(ctx, globalState, chatState) {
    const root = ctx.root;
    if (!root) return;
    _renderBanners(root, globalState || {});
    _renderHeroQuotas(ctx, root, globalState || {});
    _renderInsights(root, globalState || {});
    _renderKpisAndConcurrency(root, globalState || {});
    _renderChat(ctx, root, globalState || {}, chatState || {});
  }

  ns.viewsHoje = { template, bind, render };
})();
