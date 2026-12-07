/* Tab 1: Hoje — Mockup-aligned Hero 3-account cards, Insights, 4 KPIs, Concurrency & 2-col Chat */
(function () {
  'use strict';
  const ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});

  function _toneClass(pct) {
    const n = Number(pct);
    if (!Number.isFinite(n)) return 'ok';
    if (n <= 15) return 'danger';
    if (n <= 38) return 'warn';
    return 'ok';
  }

  function _poolLabel(pool) {
    return pool === 'claude_gpt' ? 'Claude / GPT' : 'Gemini';
  }

  function _fmtClock(iso) {
    if (!iso) return '';
    try {
      const d = new Date(iso);
      if (Number.isNaN(d.getTime())) return '';
      return new Intl.DateTimeFormat('pt-BR', {
        timeZone: 'America/Sao_Paulo',
        hour: '2-digit',
        minute: '2-digit',
      }).format(d);
    } catch (_) {
      return '';
    }
  }

  function template() {
    return `
      <div class="p-view" data-view="hoje">
        <div id="live-advisory-banner" class="p-banner p-banner-brand" hidden></div>
        <div id="quota-anomaly-banner" class="p-banner p-banner-warn" hidden></div>

        <!-- HERO: Suas contas e tempo disponível (direto no canvas, 3 cards independentes) -->
        <section class="p-stack" data-module-id="hoje_accounts_runway">
          <div class="p-section-head">
            <div>
              <h2 class="p-panel-title">Suas contas e tempo disponível</h2>
              <p id="hoje-hero-summary" class="p-section-sub">Carregando autonomia e renovação das contas…</p>
            </div>
            <div class="p-seg" role="group" aria-label="Filtrar pool nas contas">
              <button type="button" class="p-seg-btn active is-active" data-hoje-pool="gemini" aria-selected="true">Gemini</button>
              <button type="button" class="p-seg-btn" data-hoje-pool="claude_gpt" aria-selected="false">Claude / GPT</button>
            </div>
          </div>
          <div id="live-quota-grid" class="p-grid-3"></div>
        </section>

        <!-- INSIGHTS INTELIGENTES -->
        <section class="p-panel p-stack" data-module-id="hoje_actions_now">
          <div class="p-panel-head">
            <div>
              <h2 class="p-panel-title">O que você pode melhorar agora</h2>
              <p class="p-section-sub">Análise automática do seu uso de agentes para evitar desperdício de cota e retrabalho</p>
            </div>
            <span id="hoje-insights-pill" class="p-pill p-pill-pred tabular">Analisando</span>
          </div>
          <div id="hoje-insights-grid" class="p-grid-3"></div>
        </section>

        <!-- 4 KPIs ESSENCIAIS -->
        <section id="hoje-kpi-grid" class="p-grid-4" aria-label="Resumo geral" data-module-id="hoje_kpis">
          <div class="p-panel p-panel-compact" data-tip="kpi_active_hours" tabindex="0">
            <div class="p-subtle p-tip-lbl" style="font-size:12px">Horas ativas (30d)<span class="p-tip-i" aria-hidden="true">i</span></div>
            <div id="kpi-active-hours" class="p-kpi-val tabular">—</div>
            <div id="kpi-active-sub" class="p-muted" style="font-size:12px;margin-top:2px">Sem contar pausas &gt; 10 min</div>
          </div>
          <div class="p-panel p-panel-compact" data-tip="kpi_savings" tabindex="0">
            <div class="p-subtle p-tip-lbl" style="font-size:12px">Economia acumulada<span class="p-tip-i" aria-hidden="true">i</span></div>
            <div id="kpi-savings" class="p-kpi-val tabular p-tone-ok">—</div>
            <div id="kpi-savings-sub" class="p-muted tabular" style="font-size:12px;margin-top:2px">Ciclos de 5h poupados</div>
          </div>
          <div class="p-panel p-panel-compact" data-tip="kpi_cache" tabindex="0">
            <div class="p-subtle p-tip-lbl" style="font-size:12px">Reaproveitamento de cache<span class="p-tip-i" aria-hidden="true">i</span></div>
            <div id="kpi-cache" class="p-kpi-val tabular">—</div>
            <div id="kpi-cache-sub" class="p-muted" style="font-size:12px;margin-top:2px">Respostas mais rápidas e baratas</div>
          </div>
          <div class="p-panel p-panel-compact" data-tip="kpi_first_pass" tabindex="0">
            <div class="p-subtle p-tip-lbl" style="font-size:12px">Acerto de primeira<span class="p-tip-i" aria-hidden="true">i</span></div>
            <div id="kpi-first-pass" class="p-kpi-val tabular">—</div>
            <div id="kpi-first-pass-sub" class="p-muted tabular" style="font-size:12px;margin-top:2px">Tarefas sem retrabalho</div>
          </div>
        </section>

        <!-- CONCORRÊNCIA & RITMO -->
        <section id="pool-concurrency-card" class="p-panel p-panel-compact p-row-between" hidden data-module-id="hoje_concurrency">
          <div class="p-row" style="gap:10px;min-width:0">
            <span id="pool-concurrency-pill" class="p-pill p-pill-ok">Ritmo saudável</span>
            <div id="pool-concurrency-text" class="p-muted" style="font-size:12.5px"></div>
          </div>
          <button type="button" class="p-btn p-btn-xs" data-hoje-sim-concurrency>Simular + chats</button>
        </section>

        <!-- CHAT ATUAL + ÚLTIMAS TAREFAS (2 painéis lado a lado como no mockup) -->
        <div id="hoje-chat" class="p-grid-2">
          <section class="p-panel p-stack" data-tip="chat_context" data-module-id="hoje_chat_context">
            <div class="p-row-between">
              <h3 class="p-panel-title-sm p-tip-lbl">Chat atual · Memória de contexto<span class="p-tip-i" aria-hidden="true">i</span></h3>
              <span id="chat-ctx-pill" class="p-pill p-pill-neutral tabular">—</span>
            </div>

            <div class="p-row-nowrap">
              <select id="chat-switcher-sel" class="p-select" style="flex:1" aria-label="Selecionar conversa"></select>
              <button type="button" id="chat-pin-btn" class="p-btn p-btn-sm" aria-pressed="false" title="Fixar conversa selecionada">Fixar</button>
            </div>

            <div class="p-stack-sm">
              <div class="p-bar p-bar-lg">
                <div id="chat-ctx-bar" class="p-bar-fill p-fill-ok" style="width:0%"></div>
              </div>
              <div id="chat-dot-grid" class="p-ctx-blocks" aria-label="Mapa visual da memória do chat"></div>
              <div class="p-row-between" style="font-size:12px">
                <span id="chat-meta-sub" class="p-subtle">Meta de compactação: 150k</span>
                <span id="chat-compact-hint" class="p-muted" style="font-weight:600">Contexto saudável</span>
              </div>
            </div>

            <div class="p-grid-3" style="gap:10px">
              <div class="p-sub" style="padding:10px 12px" data-tip="chat_compactions" tabindex="0">
                <div class="p-subtle p-tip-lbl" style="font-size:12px">Compactações<span class="p-tip-i" aria-hidden="true">i</span></div>
                <div id="chat-kpi-compactions" class="tabular" style="font-size:16px;font-weight:600;margin-top:2px">0</div>
              </div>
              <div class="p-sub" style="padding:10px 12px" data-tip="chat_cache" tabindex="0">
                <div class="p-subtle p-tip-lbl" style="font-size:12px">Cache<span class="p-tip-i" aria-hidden="true">i</span></div>
                <div id="chat-kpi-cache" class="tabular" style="font-size:16px;font-weight:600;margin-top:2px">—</div>
              </div>
              <div class="p-sub" style="padding:10px 12px" data-tip="chat_savings" tabindex="0">
                <div class="p-subtle p-tip-lbl" style="font-size:12px">Economia<span class="p-tip-i" aria-hidden="true">i</span></div>
                <div id="chat-kpi-cost" class="tabular p-tone-ok" style="font-size:16px;font-weight:600;margin-top:2px">$0.00</div>
              </div>
            </div>
          </section>

          <section class="p-panel p-stack" data-module-id="hoje_recent_tasks">
            <div class="p-row-between">
              <h3 class="p-panel-title-sm">Últimas tarefas deste chat</h3>
              <span class="p-subtle p-tip-lbl" style="font-size:12px" data-tip="chat_recent_impact" tabindex="0">Impacto na cota 5h<span class="p-tip-i" aria-hidden="true">i</span></span>
            </div>
            <div id="chat-task-list" class="p-stack-sm"></div>
          </section>
        </div>
      </div>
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
          b.classList.toggle('active', active);
          b.classList.toggle('is-active', active);
          b.setAttribute('aria-selected', active ? 'true' : 'false');
        });
        if (ctx.rerender) ctx.rerender();
        return;
      }

      if (ev.target.closest('[data-dismiss-advisory]')) {
        ctx.state.advDismissed = true;
        const advEl = root.querySelector('#live-advisory-banner');
        if (advEl) advEl.hidden = true;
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
        // Optimistic instant UI update so switching feels instantaneous
        const prevActive = ctx.state.active_account_id;
        ctx.state.active_account_id = accountId;
        if (Array.isArray(ctx.state.accounts)) {
          ctx.state.accounts.forEach((a) => {
            const aid = a.id || a.account_id || '';
            a.is_active = aid === accountId ? 1 : 0;
          });
        }
        if (ctx.rerender) ctx.rerender();
        if (ctx.showToast) {
          ctx.showToast({ title: 'Conta ativa alterada', body: `Agora acompanhando ${ns.core.accountLabel(ctx.state, accountId)}.`, tone: 'ok' });
        }
        try {
          await ctx.transport.switchAccount({ target_account_id: accountId });
        } catch (err) {
          ctx.state.active_account_id = prevActive;
          if (Array.isArray(ctx.state.accounts)) {
            ctx.state.accounts.forEach((a) => {
              const aid = a.id || a.account_id || '';
              a.is_active = aid === prevActive ? 1 : 0;
            });
          }
          if (ctx.rerender) ctx.rerender();
          if (ctx.showToast) {
            ctx.showToast({ title: 'Falha ao trocar conta', body: String(err.message || err), tone: 'danger' });
          }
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
        const anom = (ctx.state && ctx.state.global && (ctx.state.global.pending_quota_anomaly || ctx.state.global.quota_anomaly)) || {};
        anomalyBtn.disabled = true;
        try {
          await ctx.transport.resolveAnomaly({
            resolution,
            account_id: anom.account_id || '',
            pool: anom.pool || 'gemini',
            window_type: anom.window_type || '5h',
            since_ts: anom.exhausted_ts || '',
          });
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
          await ctx.transport.submitTaskFeedback(Number(taskId), rating);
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
        pinBtn.classList.toggle('p-btn-soft', ctx.state.chatPinned);
        pinBtn.textContent = ctx.state.chatPinned ? 'Fixado' : 'Fixar';
        return;
      }

      const copyCompactBtn = ev.target.closest('[data-copy-handoff]');
      if (copyCompactBtn) {
        const text = '/compact';
        let copied = false;
        if (navigator.clipboard && navigator.clipboard.writeText) {
          try {
            await navigator.clipboard.writeText(text);
            copied = true;
          } catch (_) {
            copied = false;
          }
        }
        if (!copied) {
          try {
            const ta = document.createElement('textarea');
            ta.value = text;
            ta.setAttribute('readonly', '');
            ta.style.position = 'fixed';
            ta.style.opacity = '0';
            document.body.appendChild(ta);
            ta.select();
            copied = document.execCommand('copy');
            document.body.removeChild(ta);
          } catch (_) {
            copied = false;
          }
        }
        if (copied) {
          const origHtml = copyCompactBtn.innerHTML;
          copyCompactBtn.classList.add('p-btn-soft');
          copyCompactBtn.innerHTML = `${(ns.icons && ns.icons.svg('check', { size: 13 })) || ''} Copiado!`;
          setTimeout(() => {
            if (copyCompactBtn && copyCompactBtn.isConnected) {
              copyCompactBtn.classList.remove('p-btn-soft');
              copyCompactBtn.innerHTML = origHtml;
            }
          }, 1500);
          if (ctx.showToast) {
            ctx.showToast({
              title: 'Comando /compact copiado',
              body: 'Cole no campo do chat do Antigravity para resumir a conversa e economizar cota.',
              tone: 'ok',
            });
          }
        } else if (ctx.showToast) {
          ctx.showToast({
            title: 'Não foi possível copiar automaticamente',
            body: 'Digite /compact diretamente no chat do Antigravity.',
            tone: 'warn',
          });
        }
        return;
      }

      const snoozeBtn = ev.target.closest('[data-snooze-chat]');
      if (snoozeBtn && ctx.transport && ctx.transport.snoozeChat) {
        const convId = String(snoozeBtn.getAttribute('data-snooze-chat') || '').trim();
        if (!convId) return;
        const currentlySnoozed = snoozeBtn.getAttribute('data-snoozed') === '1';
        const nextSnooze = !currentlySnoozed;
        const prevMap = Object.assign({}, (ctx.state && ctx.state.settings && ctx.state.settings.snoozedConversations) || {});
        const nextMap = Object.assign({}, prevMap);
        const optimisticUntil = nextSnooze ? new Date(Date.now() + 4 * 3600 * 1000).toISOString() : '';
        if (nextSnooze) {
          nextMap[convId] = optimisticUntil;
        } else {
          delete nextMap[convId];
        }
        if (!ctx.state.settings) ctx.state.settings = {};
        ctx.state.settings.snoozedConversations = nextMap;
        snoozeBtn.disabled = true;
        snoozeBtn.classList.add('is-busy');
        _renderV2ChatControls(ctx, root, ctx.state && ctx.state.chatState ? ctx.state.chatState : { conversation_id: convId });
        try {
          const res = await ctx.transport.snoozeChat({ conversation_id: convId, snooze: nextSnooze, hours: 4 });
          if (res && res.until_iso && nextSnooze) {
            ctx.state.settings.snoozedConversations[convId] = res.until_iso;
          }
          if (ctx.showToast) {
            ctx.showToast(
              nextSnooze
                ? { title: 'Avisos de modelo silenciados por 4h', body: 'Este chat não exibirá sugestões de troca de modelo nas próximas 4 horas.', tone: 'ok' }
                : { title: 'Avisos de modelo reativados', body: 'Voltará a receber sugestões automáticas de modelo neste chat.', tone: 'ok' }
            );
          }
          if (ctx.rerender) ctx.rerender();
        } catch (err) {
          ctx.state.settings.snoozedConversations = prevMap;
          if (ctx.rerender) ctx.rerender();
          if (ctx.showToast) {
            ctx.showToast({ title: 'Erro ao atualizar preferência', body: String((err && err.message) || err || 'Tente novamente.'), tone: 'danger' });
          }
        } finally {
          snoozeBtn.disabled = false;
          snoozeBtn.classList.remove('is-busy');
        }
        return;
      }
    });

    root.addEventListener('change', async (ev) => {
      if (ev.target && ev.target.id === 'chat-switcher-sel') {
        ctx.state.selectedChatId = ev.target.value || '';
        ctx.state.chatPinned = Boolean(ctx.state.selectedChatId);
        const pinBtn = root.querySelector('#chat-pin-btn');
        if (pinBtn) {
          pinBtn.classList.toggle('p-btn-soft', ctx.state.chatPinned);
          pinBtn.textContent = ctx.state.chatPinned ? 'Fixado' : 'Fixar';
        }
        if (ctx.refresh) await ctx.refresh();
      }
    });
  }

  function _renderBanners(ctx, root, globalState) {
    const core = ns.core;
    const advEl = root.querySelector('#live-advisory-banner');
    const adv = globalState && (globalState.live_advisory || globalState.advisory);
    if (advEl) {
      if (!ctx.state.advDismissed && adv && adv.should_notify && (adv.message || adv.title)) {
        advEl.hidden = false;
        const savPill = Number(adv.estimated_savings_pct) > 0
          ? `<span class="p-pill p-pill-ok tabular">Economia ~${Number(adv.estimated_savings_pct).toFixed(0)}%</span>`
          : '';
        advEl.innerHTML = `
          <div class="p-banner-body">
            <div class="p-banner-title">${core.esc(adv.title || 'Sugestão para a tarefa em andamento')}</div>
            <div class="p-banner-text">${core.esc(adv.message || '')}</div>
          </div>
          <div class="p-row-actions">
            ${savPill}
            <button type="button" class="p-btn p-btn-xs" data-dismiss-advisory="1">Entendi</button>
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
      if (anom && anom.active !== false) {
        anomEl.hidden = false;
        anomEl.innerHTML = `
          <div class="p-banner-body">
            <div class="p-banner-title">Atividade detectada após cota 0%</div>
            <div class="p-banner-text">${core.esc(anom.message || 'Houve novas tarefas depois que a cota zerou. O que aconteceu?')}</div>
          </div>
          <div class="p-row-actions">
            <button type="button" class="p-btn p-btn-primary p-btn-xs" data-anomaly-action="account_switch">Foi troca de conta</button>
            <button type="button" class="p-btn p-btn-xs" data-anomaly-action="early_reset">Google resetou antes</button>
          </div>
        `;
      } else {
        anomEl.hidden = true;
        anomEl.innerHTML = '';
      }
    }
  }

  function _accountNote(isActive, pct5h, win5h, rwInfo, reset5h) {
    if (win5h && win5h.blocked_by_weekly) {
      const raw5 = win5h.raw_estimated_remaining_pct != null ? `${Math.round(Number(win5h.raw_estimated_remaining_pct))}%` : '100%';
      return {
        text: `Semanal zerada — ciclo de 5h (${raw5}) fica bloqueado até o reset semanal.`,
        tone: 'danger',
      };
    }
    const src = String((win5h && win5h.reset_source) || '').toLowerCase();
    if (src === 'awaiting_first_drop' || (Number.isFinite(pct5h) && pct5h >= 99.9 && !win5h.reset_remaining_sec)) {
      return {
        text: isActive ? 'Pool intacto — pronta para uso imediato.' : 'O relógio de 5h só começa quando você enviar a 1ª tarefa real.',
        tone: isActive ? 'ok' : 'neutral',
      };
    }
    if (rwInfo.tone === 'danger' || (Number.isFinite(pct5h) && pct5h <= 15)) {
      return { text: `No ritmo atual, pode acabar antes do reset (${reset5h.text.toLowerCase()}).`, tone: 'danger' };
    }
    if (rwInfo.tone === 'warn' || (Number.isFinite(pct5h) && pct5h <= 38)) {
      return { text: `Ritmo elevado — considere aliviar com modelos mais leves ou alternar conta.`, tone: 'warn' };
    }
    return {
      text: isActive ? 'Ritmo confortável — cota suficiente até a próxima renovação.' : 'Pronta para assumir quando a conta ativa apertar.',
      tone: isActive ? 'ok' : 'neutral',
    };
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
      b.classList.toggle('active', active);
      b.classList.toggle('is-active', active);
      b.setAttribute('aria-selected', active ? 'true' : 'false');
    });

    const accounts = Array.isArray(globalState && globalState.accounts) ? globalState.accounts : [];
    const activeId = (globalState && globalState.active_account_id) || '';
    const predRunway = (globalState && globalState.predictions && globalState.predictions.runway_by_pool) || {};
    const autonomy = (globalState && globalState.autonomy) || {};
    const conc = (globalState && globalState.pool_concurrency) || {};

    if (!accounts.length) {
      grid.innerHTML = `<div class="p-empty">Nenhuma conta cadastrada ainda. Abra <strong>Contas</strong> para configurar.</div>`;
      if (summaryEl) summaryEl.textContent = 'Cadastre suas contas para acompanhar saldo e tempo de renovação.';
      return;
    }

    const defaultColors = ['var(--brand)', 'var(--ok)', 'var(--ink-3)'];
    const activeWinsRef = core.getAccountQuotaWindows(globalState, activeId, pool);
    const activeRwRef = predRunway[pool] || null;
    const activeWkPctRef = activeWinsRef.winWeekly && activeWinsRef.winWeekly.estimated_remaining_pct != null
      ? Number(activeWinsRef.winWeekly.estimated_remaining_pct)
      : NaN;
    const activeWkDaysRef = activeRwRef ? Number(activeRwRef.weekly_days_to_exhaust_p50 || 0) : 0;
    const fallbackWeeklyDaysPer100 = (activeWkDaysRef > 0 && Number.isFinite(activeWkPctRef) && activeWkPctRef > 0)
      ? (activeWkDaysRef / (activeWkPctRef / 100))
      : 0;

    grid.innerHTML = accounts.map((acc, idx) => {
      const accId = acc.id || acc.account_id || '';
      const accName = acc.label || acc.display_name || acc.name || accId || 'Conta';
      const isActive = accId === activeId || Boolean(acc.is_active);
      const dotColor = acc.color_token || defaultColors[idx % defaultColors.length];
      const wins = core.getAccountQuotaWindows(globalState, accId, pool);
      const win5h = wins.win5h || {};
      const winW = wins.winWeekly || {};

      const pct5h = win5h.estimated_remaining_pct != null ? Number(win5h.estimated_remaining_pct) : NaN;
      const pctW = winW.estimated_remaining_pct != null ? Number(winW.estimated_remaining_pct) : NaN;
      const reset5h = copy.humanizeReset(win5h);
      const resetW = copy.humanizeReset(winW);
      const rwObj = isActive ? (predRunway[pool] || null) : null;
      const rwInfo = copy.humanizeRunway(rwObj, win5h);
      const wkRwInfo = copy.humanizeWeeklyRunway
        ? copy.humanizeWeeklyRunway(rwObj, winW, fallbackWeeklyDaysPer100)
        : { text: '', tone: 'neutral' };
      const blockedByWeekly = Boolean(win5h.blocked_by_weekly);
      const raw5hPct = win5h.raw_estimated_remaining_pct != null ? Number(win5h.raw_estimated_remaining_pct) : pct5h;
      const tone5h = blockedByWeekly ? 'danger' : (rwInfo.tone === 'danger' ? 'danger' : rwInfo.tone === 'warn' ? 'warn' : _toneClass(pct5h));
      const note = _accountNote(isActive, pct5h, win5h, rwInfo, reset5h);
      const reset5hText = blockedByWeekly
        ? `5h: ${Number.isFinite(raw5hPct) ? `${Math.round(raw5hPct)}%` : '—'} (bloq. semanal)`
        : reset5h.text;
      const w5Fill = tone5h === 'danger' ? 'var(--danger)' : tone5h === 'warn' ? 'var(--warn)' : 'var(--ok)';
      const wkFill = Number.isFinite(pctW) && pctW <= 0 ? 'var(--danger)' : (isActive ? 'var(--brand)' : 'var(--ok)');
      const wkRwColor = wkRwInfo.tone === 'danger' ? 'var(--danger)' : (wkRwInfo.tone === 'warn' ? 'var(--warn)' : 'var(--ink-2)');

      return `
        <article class="p-acc ${isActive ? 'is-active' : ''}">
          <div class="p-stack">
            <div class="p-row-between">
              <div class="p-row-nowrap">
                <span class="p-acc-dot" style="background:${core.esc(dotColor)}"></span>
                <span class="p-acc-name p-truncate">${core.esc(accName)}</span>
              </div>
              ${isActive
                ? '<span class="p-pill p-pill-brand">Em uso</span>'
                : `<button type="button" class="p-btn p-btn-xs" data-switch-account="${core.esc(accId)}">Usar esta</button>`}
            </div>

            <button type="button" class="p-qrow" data-cal-trigger
              data-account-id="${core.esc(accId)}"
              data-account-name="${core.esc(accName)}"
              data-pool="${core.esc(pool)}"
              data-window="5h"
              data-pct="${Number.isFinite(pct5h) ? Math.round(pct5h) : ''}"
              data-reset-sec="${Number.isFinite(Number(win5h.reset_remaining_sec)) ? Math.round(Number(win5h.reset_remaining_sec)) : ''}"
              title="Clique para calibrar cota ou horário de renovação">
              <div class="p-row-between" style="align-items:baseline">
                <span class="p-muted" style="font-size:12px;font-weight:500">Ciclo de 5h · ${_poolLabel(pool)}</span>
                <span class="p-acc-pct tabular">${Number.isFinite(pct5h) ? `${Math.round(pct5h)}%` : '—'}</span>
              </div>
              <div class="p-bar">
                <div class="p-bar-fill" style="width:${Number.isFinite(pct5h) ? Math.max(0, Math.min(100, pct5h)) : 0}%;background:${w5Fill}"></div>
              </div>
              <div class="p-row-between tabular" style="font-size:12px">
                <strong style="color:${blockedByWeekly ? 'var(--danger)' : 'var(--ink)'}">${core.esc(blockedByWeekly ? 'Bloqueada pela semanal' : rwInfo.text)}</strong>
                <span class="p-subtle">${core.esc(reset5hText)}</span>
              </div>
            </button>

            <div class="p-divider">
              <button type="button" class="p-qrow" data-cal-trigger
                data-account-id="${core.esc(accId)}"
                data-account-name="${core.esc(accName)}"
                data-pool="${core.esc(pool)}"
                data-window="weekly"
                data-pct="${Number.isFinite(pctW) ? Math.round(pctW) : ''}"
                data-reset-sec="${Number.isFinite(Number(winW.reset_remaining_sec)) ? Math.round(Number(winW.reset_remaining_sec)) : ''}"
                title="Clique para calibrar cota semanal">
                <div class="p-row-between tabular" style="font-size:12px">
                  <span class="p-muted">Semanal</span>
                  <span><strong>${Number.isFinite(pctW) ? `${Math.round(pctW)}%` : '—'}</strong> <span class="p-subtle">· ${core.esc(resetW.text)}</span></span>
                </div>
                <div class="p-bar p-bar-sm">
                  <div class="p-bar-fill" style="width:${Number.isFinite(pctW) ? Math.max(0, Math.min(100, pctW)) : 0}%;background:${wkFill}"></div>
                </div>
                ${wkRwInfo.text ? `<div class="tabular" style="font-size:11.5px;color:${wkRwColor};margin-top:2px">${core.esc(wkRwInfo.text)}</div>` : ''}
              </button>
            </div>
          </div>

          <div class="p-acc-note ${note.tone !== 'neutral' ? `tone-${note.tone}` : ''}">${core.esc(note.text)}</div>
        </article>
      `;
    }).join('');

    if (summaryEl) {
      // Compute live remaining autonomy across non-blocked accounts for the selected pool
      const activeWins = core.getAccountQuotaWindows(globalState, activeId, pool);
      const activePct5h = activeWins.win5h && activeWins.win5h.estimated_remaining_pct != null
        ? Number(activeWins.win5h.estimated_remaining_pct)
        : NaN;
      const activeRw = predRunway[pool] || null;
      const activeExhaustMin = activeRw ? Number(activeRw.exhaust_minutes_p50 || 0) : 0;

      // Estimate current burn rate (% of 5h pool per hour) from live runway or historical average
      let burnPctPerHour = 0;
      if (activeExhaustMin > 0 && Number.isFinite(activePct5h) && activePct5h > 0) {
        burnPctPerHour = activePct5h / (activeExhaustMin / 60);
      } else {
        const byAcc = (autonomy && autonomy.by_account) || {};
        const histHours = [];
        Object.values(byAcc).forEach((st) => {
          const pSt = st && st.by_pool && st.by_pool[pool];
          const hVal = Number((pSt && pSt.avg_5h_hours) || (st && st.avg_5h_hours) || 0);
          if (hVal > 0.25 && hVal <= 24) histHours.push(hVal);
        });
        const avgCycleH = histHours.length
          ? histHours.reduce((a, b) => a + b, 0) / histHours.length
          : 5.0;
        burnPctPerHour = 100 / Math.max(0.5, avgCycleH);
      }
      burnPctPerHour = Math.max(4, Math.min(200, burnPctPerHour));

      let liveHoursTotal = 0;
      let availableAccounts = 0;
      accounts.forEach((acc) => {
        const aid = acc.id || acc.account_id || '';
        const isAct = aid === activeId || Boolean(acc.is_active);
        const w = core.getAccountQuotaWindows(globalState, aid, pool);
        const w5 = w.win5h || {};
        const wW = w.winWeekly || {};
        const p5 = w5.estimated_remaining_pct != null ? Number(w5.estimated_remaining_pct) : NaN;
        const pW = wW.estimated_remaining_pct != null ? Number(wW.estimated_remaining_pct) : NaN;
        const blocked = Boolean(w5.blocked_by_weekly) || (Number.isFinite(pW) && pW <= 0);
        if (blocked || !Number.isFinite(p5) || p5 <= 0) return;
        availableAccounts += 1;
        if (isAct && activeExhaustMin > 0) {
          liveHoursTotal += Math.min(24, activeExhaustMin / 60);
        } else {
          liveHoursTotal += Math.min(24, p5 / burnPctPerHour);
        }
      });

      const chatsNow = Number(conc.total_active_primary || 1);
      const accCountTxt = `${availableAccounts} de ${accounts.length} conta${accounts.length === 1 ? '' : 's'} livre${availableAccounts === 1 ? '' : 's'}`;
      const combTxt = availableAccounts > 0
        ? `~${core.fmtDurationMin(liveHoursTotal * 60)} livres (${accCountTxt})`
        : `0min livres (todas bloqueadas ou esgotadas)`;
      const paceColor = availableAccounts === 0 ? 'var(--danger)' : chatsNow >= 3 ? 'var(--warn)' : 'var(--ok)';
      const paceLabel = chatsNow >= 3
        ? `Ritmo intenso (${chatsNow} chats ativos)`
        : `Ritmo estável (${chatsNow} chat${chatsNow > 1 ? 's' : ''} ativo${chatsNow > 1 ? 's' : ''})`;
      summaryEl.innerHTML = `Autonomia livre agora (${core.esc(_poolLabel(pool))}): <strong style="color:var(--ink)">${core.esc(combTxt)}</strong> · <span style="color:${paceColor};font-weight:600">${core.esc(paceLabel)}</span>`;
    }
  }

  function _renderInsights(root, globalState) {
    const core = ns.core;
    const grid = root.querySelector('#hoje-insights-grid');
    const pill = root.querySelector('#hoje-insights-pill');
    if (!grid) return;
    const insights = Array.isArray(globalState && globalState.insights) ? globalState.insights : [];
    if (pill) {
      pill.textContent = insights.length === 1 && insights[0].category === 'balanced_usage'
        ? 'Tudo equilibrado'
        : `${insights.length} insight${insights.length === 1 ? '' : 's'} ativo${insights.length === 1 ? '' : 's'}`;
    }
    if (!insights.length) {
      grid.innerHTML = `<div class="p-empty">Tudo equilibrado por aqui. Continue usando normalmente e novas dicas aparecerão conforme o histórico cresce.</div>`;
      return;
    }
    grid.innerHTML = insights.slice(0, 3).map((item) => {
      const sev = String(item.severity || 'pred').toLowerCase();
      const pillTone = sev === 'danger' ? 'danger' : sev === 'warn' ? 'warn' : sev === 'ok' ? 'ok' : 'pred';
      const btnLabel = item.action_label || item.cta_label || 'Ver';
      const btnTarget = item.action_target || item.action || '';
      const shortCta = item.title || btnLabel;
      return `
        <article class="p-insight-card">
          <div class="p-stack-sm">
            <div class="p-row-between">
              <span class="p-pill p-pill-${pillTone}">${core.esc(item.badge || 'Dica de uso')}</span>
              ${item.metric ? `<span class="p-subtle tabular" style="font-size:12px;font-weight:600">${core.esc(item.metric)}</span>` : ''}
            </div>
            <p>${core.esc(item.body || item.message || '')}</p>
          </div>
          <div class="p-insight-foot">
            <span class="p-insight-cta-text p-truncate" title="${core.esc(shortCta)}">${core.esc(shortCta)}</span>
            ${btnTarget ? `<button type="button" class="p-btn p-btn-xs" data-insight-action="${core.esc(btnTarget)}">${core.esc(btnLabel)}</button>` : ''}
          </div>
        </article>
      `;
    }).join('');
  }

  function _renderKpisAndConcurrency(ctx, root, globalState) {
    const core = ns.core;
    const kpis = (globalState && globalState.kpis) || {};
    const setText = (id, val) => {
      const el = root.querySelector(`#${id}`);
      if (el) el.textContent = val;
    };

    const activeMin = kpis.total_active_hours != null
      ? Number(kpis.total_active_hours) * 60
      : Number(kpis.active_minutes || 0);
    setText('kpi-active-hours', activeMin > 0 ? core.fmtDurationMin(activeMin) : '0min');
    setText('kpi-active-sub', `Sem contar pausas > ${Number(kpis.idle_cutoff_minutes || 10)} min`);

    const savedUsd = Number(kpis.total_savings_usd ?? kpis.savings_usd ?? 0);
    const savedQuotaPct = Number(kpis.total_savings_quota_pct_5h || 0);
    setText('kpi-savings', savedQuotaPct > 0 ? core.fmtQuota(savedQuotaPct) : core.fmtUsd(savedUsd));
    setText(
      'kpi-savings-sub',
      savedQuotaPct > 0
        ? `${core.fmtUsd(savedUsd)} equiv. · escolha de modelo e cache`
        : 'Via escolha de modelo e cache'
    );

    const rawCache = kpis.avg_cache_hit_ratio ?? kpis.cache_hit_pct;
    const cachePct = rawCache != null ? (Number(rawCache) <= 1 ? Number(rawCache) * 100 : Number(rawCache)) : NaN;
    setText('kpi-cache', Number.isFinite(cachePct) ? core.fmtPct(cachePct, 0) : '—');
    setText('kpi-cache-sub', 'Respostas mais rápidas e baratas');

    const rawFp = kpis.first_pass_rate ?? kpis.first_pass_pct;
    const firstPass = rawFp != null ? (Number(rawFp) <= 1 ? Number(rawFp) * 100 : Number(rawFp)) : NaN;
    setText('kpi-first-pass', Number.isFinite(firstPass) ? core.fmtPct(firstPass, 0) : '—');
    setText('kpi-first-pass-sub', `${Number(kpis.first_pass_tasks ?? 0)} tarefas sem retrabalho`);

    const concCard = root.querySelector('#pool-concurrency-card');
    const concText = root.querySelector('#pool-concurrency-text');
    const concPill = root.querySelector('#pool-concurrency-pill');
    const conc = (globalState && (globalState.pool_concurrency || globalState.concurrency)) || {};
    const rwGem = (globalState && globalState.predictions && globalState.predictions.runway_by_pool && globalState.predictions.runway_by_pool.gemini) || {};
    const activeChats = Number(conc.total_active_primary ?? conc.active_chats ?? 0);
    const workers = Number(conc.total_active_workers || 0);
    const showConc = activeChats >= 1 || workers >= 1;
    const concPortaled = Boolean(ctx && ctx.portal && typeof ctx.portal.isMounted === 'function' && ctx.portal.isMounted('hoje_concurrency'));
    if (concCard) {
      concCard.hidden = !(showConc || concPortaled);
      if (showConc) {
        if (concPill) {
          concPill.className = `p-pill ${activeChats >= 3 ? 'p-pill-warn' : 'p-pill-ok'}`;
          concPill.textContent = activeChats >= 3 ? 'Ritmo elevado' : 'Ritmo saudável';
        }
        if (concText) {
          const vel = Number(rwGem.velocity_pct_per_hour_p50 || 0);
          const extra = workers > 0 ? ` (+${workers} subagente${workers > 1 ? 's' : ''})` : '';
          const velHtml = vel > 0 ? ` · consumo combinado de <strong class="tabular" style="color:var(--ink)">~${Math.round(vel)}% / hora</strong> no pool Gemini.` : '.';
          concText.innerHTML = `<strong style="color:var(--ink)">${activeChats} chat${activeChats === 1 ? '' : 's'} ativo${activeChats === 1 ? '' : 's'} nos últimos ${Number(conc.window_minutes || 15)} min</strong>${core.esc(extra)}${velHtml}`;
        }
      } else if (concPortaled) {
        if (concPill) {
          concPill.className = 'p-pill p-pill-neutral';
          concPill.textContent = 'Sem chats ativos';
        }
        if (concText) {
          concText.textContent = `Nenhum chat ativo nos últimos ${Number(conc.window_minutes || 15)} min.`;
        }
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
      sel.innerHTML = chats.length
        ? chats.map((c) => {
            const cid = c.conversation_id || c.id || '';
            const label = c.chat_label || c.chat_title || c.project_name || cid.slice(0, 8) || 'Conversa';
            const repo = c.repo_name ? ` · ${c.repo_name}` : '';
            const shortId = cid ? ` (${cid.slice(0, 8)})` : '';
            return `<option value="${core.esc(cid)}" ${cid === currentId ? 'selected' : ''}>${core.esc(label + repo + shortId)}</option>`;
          }).join('')
        : `<option value="">Conversa atual</option>`;
    }

    const tasks = Array.isArray(activeChat.tasks) ? activeChat.tasks : [];
    const lastTask = tasks.length ? tasks[tasks.length - 1] : {};
    const totals = activeChat.totals || {};
    const session = activeChat.session || {};
    const cr = activeChat.contextReport && !activeChat.contextReport.error ? activeChat.contextReport : null;
    const targetTok = Number(activeChat.context_compact_target_tokens || 150000);
    const limitTok = Number((cr && cr.limit_tokens) || activeChat.model_context_window || 1048576);
    const ctxTokens = (cr && Number(cr.used_tokens) > 0)
      ? Number(cr.used_tokens)
      : Number(lastTask.context_after_tokens || totals.peak_context_tokens || 0);
    const windowPct = (cr && cr.used_pct != null && Number.isFinite(Number(cr.used_pct)))
      ? Math.max(0, Math.min(100, Number(cr.used_pct)))
      : (limitTok > 0 && ctxTokens > 0 ? Math.max(0, Math.min(100, (ctxTokens / limitTok) * 100)) : 0);
    const compactRatio = targetTok > 0 && ctxTokens > 0 ? (ctxTokens / targetTok) * 100 : 0;

    const pillEl = root.querySelector('#chat-ctx-pill');
    const barEl = root.querySelector('#chat-ctx-bar');
    const dotGrid = root.querySelector('#chat-dot-grid');
    const metaSub = root.querySelector('#chat-meta-sub');
    const hintEl = root.querySelector('#chat-compact-hint');

    const tone = compactRatio >= 100 ? 'danger' : compactRatio >= 75 ? 'warn' : 'ok';
    if (pillEl) {
      pillEl.className = `p-pill p-pill-${tone} tabular`;
      if (ctxTokens > 0) {
        pillEl.textContent = `${core.fmtK(ctxTokens)} / ${core.fmtK(limitTok)} (${windowPct.toFixed(1)}%)`;
      } else {
        pillEl.textContent = 'Sem uso ainda';
      }
    }
    if (barEl) {
      barEl.style.width = `${Math.max(ctxTokens > 0 ? 2 : 0, Math.min(100, windowPct)).toFixed(1)}%`;
      barEl.className = `p-bar-fill p-fill-${tone}`;
    }
    if (dotGrid) {
      const filled = Math.max(ctxTokens > 0 ? 1 : 0, Math.round((windowPct / 100) * 20));
      let blocks = '';
      for (let i = 0; i < 20; i++) {
        let bg = '';
        if (i < filled) {
          bg = tone === 'danger' ? 'background:var(--danger)' : tone === 'warn' ? 'background:var(--warn)' : 'background:var(--ok)';
        }
        blocks += `<div class="p-ctx-cell" style="${bg}"></div>`;
      }
      dotGrid.innerHTML = blocks;
    }
    if (metaSub) {
      const srcTag = cr ? 'Ao vivo (Antigravity)' : 'Última tarefa';
      metaSub.textContent = `${srcTag} · Meta /compact: ${core.fmtK(targetTok)} · Janela: ${core.fmtK(limitTok)}`;
    }
    const latestBehavior = (activeChat && activeChat.behavior_forecast)
      || (globalState && globalState.predictions && globalState.predictions.latest_chat_behavior)
      || {};
    const turns = latestBehavior.turns_to_150k;
    if (hintEl) {
      if (ctxTokens >= targetTok) {
        hintEl.textContent = `Acima da meta de ${core.fmtK(targetTok)} — considere rodar /compact`;
        hintEl.style.color = 'var(--danger)';
      } else if (turns != null && Number.isFinite(Number(turns))) {
        const n = Math.max(0, Math.round(Number(turns)));
        hintEl.textContent = n === 0 ? 'Hora de rodar /compact' : `~${n} turno${n === 1 ? '' : 's'} antes de compactar`;
        hintEl.style.color = n <= 3 ? 'var(--warn)' : 'var(--ink-2)';
      } else {
        hintEl.textContent = 'Contexto saudável neste chat';
        hintEl.style.color = 'var(--ok)';
      }
    }

    const setText = (id, val) => {
      const el = root.querySelector(`#${id}`);
      if (el) el.textContent = val;
    };
    const rawChatCache = totals.avg_cache_hit_ratio;
    const chatCachePct = rawChatCache != null ? (Number(rawChatCache) <= 1 ? Number(rawChatCache) * 100 : Number(rawChatCache)) : NaN;
    setText('chat-kpi-compactions', String(Number(session.compaction_count || 0)));
    setText('chat-kpi-cache', Number.isFinite(chatCachePct) ? core.fmtPct(chatCachePct, 0) : '—');
    const chatQuotaTotal = tasks.reduce((acc, t) => acc + Number(t.quota_pct_5h ?? t.quota_pct_delta ?? 0), 0);
    const chatUsdTotal = Number(totals.total_usd_equivalent ?? 0);
    setText(
      'chat-kpi-cost',
      chatQuotaTotal > 0
        ? `${core.fmtQuota(chatQuotaTotal)} · ${core.fmtUsd(chatUsdTotal)}`
        : core.fmtUsd(chatUsdTotal)
    );

    const taskList = root.querySelector('#chat-task-list');
    if (taskList) {
      if (!tasks.length) {
        taskList.innerHTML = `<div class="p-empty">Nenhuma tarefa registrada neste chat ainda.</div>`;
      } else {
        const recent = tasks.slice(-4).reverse();
        taskList.innerHTML = recent.map((t) => {
          const title = t.checklist_step_title || t.effective_prompt || t.prompt_preview || t.summary || t.title || ns.copy.humanizeArchetype(t.task_archetype || t.archetype);
          const modName = core.modelLabel(t.model_id || t.model || '');
          const clock = _fmtClock(t.started_at || t.ended_at);
          const subCount = Number(t.subagent_count || 0);
          const agentScope = subCount > 0 ? `${subCount} subagente${subCount > 1 ? 's' : ''}` : 'Só principal';
          const isOk = !(Number(t.tool_error_count || t.tool_errors || 0) > 0 || Boolean(t.user_correction_flag) || t.is_error);
          const qPct = Number(t.quota_pct_5h ?? t.quota_5h_pct ?? t.quota_pct_delta ?? t.estimated_quota_5h_pct ?? 0);
          const usd = Number(t.usd_equivalent ?? t.cost_usd ?? 0);
          return `
            <div class="p-task-item">
              <div style="min-width:0;flex:1">
                <div class="p-truncate" style="font-size:12.5px;font-weight:600;color:var(--ink)">${core.esc(title)}</div>
                <div class="p-subtle" style="font-size:12px;margin-top:2px">
                  ${clock ? `${clock} · ` : ''}${core.esc(modName)} · ${agentScope} ·
                  <span style="color:${isOk ? 'var(--ok)' : 'var(--warn)'}">${isOk ? '1ª tentativa' : 'Com ajuste'}</span>
                </div>
              </div>
              <div class="tabular" style="text-align:right;flex-shrink:0">
                <div style="font-size:12px;font-weight:600;color:${qPct >= 2.5 ? 'var(--warn)' : 'var(--ink)'}">${qPct > 0 ? `-${qPct.toFixed(1)}%` : core.fmtUsd(usd)}</div>
                ${qPct > 0 ? `<div class="p-subtle" style="font-size:12px">${core.fmtUsd(usd)}</div>` : ''}
              </div>
            </div>
          `;
        }).join('');
      }
    }
  }

  function _getChatSnoozeUntil(ctx, convId) {
    if (!convId) return null;
    const map = (ctx && ctx.state && ctx.state.settings && ctx.state.settings.snoozedConversations)
      || (ctx && ctx.state && ctx.state.global && ctx.state.global.settings && ctx.state.global.settings.snoozedConversations)
      || null;
    if (!map || typeof map !== 'object') return null;
    const raw = map[convId];
    if (!raw) return null;
    const dt = new Date(String(raw));
    if (Number.isNaN(dt.getTime()) || dt.getTime() <= Date.now()) return null;
    return dt;
  }

  function _renderV2ChatControls(ctx, root, chatState) {
    const view = root.querySelector('[data-view="hoje"]');
    if (!view) return;
    let bar = view.querySelector('#v2-chat-consultant');
    if (!bar) {
      bar = document.createElement('section');
      bar.id = 'v2-chat-consultant';
      bar.className = 'p-panel p-panel-compact p-row-between';
      bar.setAttribute('aria-label', 'Ações rápidas do chat atual');
      view.appendChild(bar);
    }
    const core = ns.core;
    const activeChat = (chatState && chatState.conversation_id ? chatState : null)
      || (ctx && ctx.state && ctx.state.global && (ctx.state.global.latest_chat || ctx.state.global.active_chat))
      || {};
    const convId = String(activeChat.conversation_id || activeChat.chat_id || activeChat.id || '').trim();
    let turn0 = Number(activeChat.turn0_tokens || 0);
    const cr = activeChat.contextReport && !activeChat.contextReport.error ? activeChat.contextReport : null;
    if (!turn0 && cr && Array.isArray(cr.categories)) {
      const fixedKeys = { system_prompt: 1, system_tools: 1, rules: 1, skills: 1, subagents: 1, plugins: 1, mcp_tools: 1 };
      turn0 = cr.categories.reduce((acc, c) => acc + (fixedKeys[c.key] ? Number(c.tokens || 0) : 0), 0);
    }
    const turn0Label = turn0 > 0 ? core.fmtK(turn0) : '—';
    const turn0Tone = turn0 >= 50000 ? 'p-pill-warn' : 'p-pill-neutral';
    const snoozeUntil = _getChatSnoozeUntil(ctx, convId);
    const isSnoozed = Boolean(snoozeUntil);
    const untilClock = snoozeUntil
      ? snoozeUntil.toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })
      : '';
    const snoozeLabel = isSnoozed
      ? `Avisos silenciados até ${untilClock} · Reativar`
      : 'Silenciar avisos de modelo (4h)';
    const sig = `${convId}|${turn0Label}|${turn0Tone}|${isSnoozed ? untilClock : '0'}`;
    if (bar.dataset.renderSig === sig) return;
    bar.dataset.renderSig = sig;

    const copyIcon = (ns.icons && ns.icons.svg('copy', { size: 13 })) || '';
    const tipI = '<span class="p-tip-i" aria-hidden="true">i</span>';
    bar.innerHTML = `
      <div class="p-row" style="gap:8px;flex-wrap:wrap;align-items:center">
        <span class="p-subtle" style="font-size:12px;font-weight:600">Este chat</span>
        <span class="p-pill ${turn0Tone} p-tip-lbl tabular" data-tip="chat_turn0" tabindex="0">Contexto fixo inicial: ${core.esc(turn0Label)}${tipI}</span>
        <button type="button" class="p-btn p-btn-xs" data-copy-handoff="1" data-tip="chat_copy_compact">${copyIcon} Copiar /compact${tipI}</button>
      </div>
      <button type="button" class="p-btn p-btn-xs ${isSnoozed ? 'p-btn-soft' : ''}" data-snooze-chat="${core.esc(convId)}" data-snoozed="${isSnoozed ? '1' : '0'}" data-tip="chat_snooze_model" aria-pressed="${isSnoozed ? 'true' : 'false'}" ${convId ? '' : 'disabled'}>${core.esc(snoozeLabel)}${tipI}</button>
    `;
  }

  function render(ctx, globalState, chatState) {
    const root = ctx.root;
    if (!root) return;
    _renderBanners(ctx, root, globalState || {});
    _renderHeroQuotas(ctx, root, globalState || {});
    _renderInsights(root, globalState || {});
    _renderKpisAndConcurrency(ctx, root, globalState || {});
    _renderChat(ctx, root, globalState || {}, chatState || {});
    _renderV2ChatControls(ctx, root, chatState || {});
  }

  ns.viewsHoje = { template, bind, render };
})();
