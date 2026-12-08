(function () {
  'use strict';
  var ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});
  var copy = ns.copy;
  var core = ns.core;

  var LIVE_PREF_KEY = 'agy-pulse-show-live-inf';
  var timelineZoom = '7d';
  var editingAccountId = null;
  var showLiveInference = false;
  var livePrefHydrated = false;
  try {
    showLiveInference = window.localStorage && window.localStorage.getItem(LIVE_PREF_KEY) === '1';
  } catch (_e) {
    showLiveInference = false;
  }

  function template() {
    return (
      '<div class="p-view" id="contas-root">' +
      '  <section class="p-panel p-stack-lg" data-module-id="contas_timeline">' +
      '    <div class="p-panel-head">' +
      '      <div>' +
      '        <h2 class="p-panel-title">Contas e linha do tempo de uso</h2>' +
      '        <p class="p-section-sub">Alterne entre contas, edite nomes ou registre o percentual real exibido no painel do Antigravity.</p>' +
      '      </div>' +
      '      <div class="p-seg" id="contas-timeline-zoom" role="group" aria-label="Zoom da linha do tempo">' +
      '        <button type="button" class="p-seg-btn" data-zoom="24h">24h</button>' +
      '        <button type="button" class="p-seg-btn active is-active" data-zoom="7d">7 dias</button>' +
      '        <button type="button" class="p-seg-btn" data-zoom="30d">30 dias</button>' +
      '      </div>' +
      '    </div>' +
      '    <div id="contas-chips" class="p-row" style="gap:10px"></div>' +
      '    <div class="p-sub p-stack-sm">' +
      '      <div class="p-row-between p-subtle" style="font-size:12px">' +
      '        <span id="contas-tl-title">Linha do tempo multi-conta (últimos 7 dias)</span>' +
      '        <span id="contas-tl-legend"></span>' +
      '      </div>' +
      '      <svg id="timeline-svg" viewBox="0 0 760 54" style="width:100%;height:50px;display:block"></svg>' +
      '    </div>' +
      '    <div id="contas-rotation-schedule" class="p-sub p-stack-sm"></div>' +
      '    <div class="p-sub p-row-between" style="gap:10px">' +
      '      <div class="p-row" style="gap:8px">' +
      '        <select id="contas-quick-pool" class="p-select" aria-label="Pool"><option value="gemini">Pool: Gemini</option><option value="claude_gpt">Pool: Claude / GPT</option></select>' +
      '        <select id="contas-quick-win" class="p-select" aria-label="Ciclo"><option value="5h">Ciclo de 5h</option><option value="weekly">Semanal</option></select>' +
      '        <input id="contas-quick-pct" class="p-input tabular" style="width:82px" type="number" min="0" max="100" placeholder="%" aria-label="Percentual atual" />' +
      '        <input id="contas-quick-reset" class="p-input" style="width:190px" type="text" placeholder="Reset: 5d 12h ou 13/12 11:49…" aria-label="Quando reseta" />' +
      '        <button type="button" id="contas-quick-save" class="p-btn p-btn-primary p-btn-sm">Registrar %</button>' +
      '      </div>' +
      '      <button type="button" class="p-btn p-btn-warn p-btn-sm" id="contas-exhaust-btn">Cota acabou → Trocar</button>' +
      '    </div>' +
      '  </section>' +
      '  <section class="p-panel p-stack" data-module-id="contas_calibrations">' +
      '    <div class="p-panel-head">' +
      '      <div>' +
      '        <h3 class="p-panel-title-sm">Histórico de conferências de cota</h3>' +
      '        <p class="p-section-sub">Precisão atual das estimativas: <strong id="contas-acc-pct" style="color:var(--ok)">Aprendendo</strong> <span id="contas-acc-meta" class="p-subtle"></span></p>' +
      '      </div>' +
      '      <button type="button" class="p-btn p-btn-sm" id="contas-live-inf-btn">Mostrar estimativas ao vivo</button>' +
      '    </div>' +
      '    <div class="p-table-wrap">' +
      '      <table class="p-table">' +
      '        <thead><tr><th>Horário</th><th>Conta</th><th>Chat / Projeto</th>' + core.thTip('Pool / Ciclo', 'th_cal_pool') + core.thTip('Origem', 'th_cal_source') + core.thTip('Antes → Agora', 'th_cal_before_after') + core.thTip('Acertividade', 'th_cal_accuracy') + '<th>Ação</th></tr></thead>' +
      '        <tbody id="contas-cal-tbody" class="tabular"></tbody>' +
      '      </table>' +
      '    </div>' +
      '  </section>' +
      '</div>'
    );
  }

  function _pickNextAccount(state) {
    var accounts = Array.isArray(state && state.accounts) ? state.accounts : [];
    var activeId = (state && state.active_account_id) || '';
    var bestId = '';
    var bestPct = -1;
    accounts.forEach(function (acc) {
      var aid = acc.id || acc.account_id || '';
      if (!aid || aid === activeId) return;
      var wins = core.getAccountQuotaWindows(state, aid, 'gemini');
      if (wins.win5h && wins.win5h.blocked_by_weekly) return;
      if (wins.winWeekly && wins.winWeekly.calibrated && Number(wins.winWeekly.estimated_remaining_pct) <= 0) return;
      var pct = Number(wins.win5h && wins.win5h.estimated_remaining_pct);
      var score = Number.isFinite(pct) ? pct : 100;
      if (score > bestPct) { bestPct = score; bestId = aid; }
    });
    return bestId;
  }

  function bind(ctx) {
    var root = ctx.root;
    var chips = root.querySelector('#contas-chips');
    if (chips) {
      chips.addEventListener('click', function (e) {
        var renameBtn = e.target.closest('[data-rename-acc]');
        if (renameBtn) {
          editingAccountId = renameBtn.getAttribute('data-rename-acc');
          render(ctx, ctx.state);
          var inp = chips.querySelector('#contas-rename-input');
          if (inp) { inp.focus(); inp.select(); }
          return;
        }
        var cancelBtn = e.target.closest('[data-rename-cancel]');
        if (cancelBtn) {
          editingAccountId = null;
          render(ctx, ctx.state);
          return;
        }
        var saveBtn = e.target.closest('[data-rename-save]');
        if (saveBtn) {
          var accId = saveBtn.getAttribute('data-rename-save');
          var inpEl = chips.querySelector('#contas-rename-input');
          var planEl = chips.querySelector('#contas-plan-select');
          var newName = inpEl ? inpEl.value.trim() : '';
          var newPlan = planEl ? planEl.value : 'pro';
          if (accId && newName && ctx.transport && ctx.transport.upsertAccount) {
            ctx.transport.upsertAccount({ account_id: accId, label: newName, plan_tier: newPlan }).then(function () {
              editingAccountId = null;
              if (ctx.showToast) ctx.showToast({ title: 'Conta atualizada', body: '"' + newName + '" (' + newPlan.toUpperCase() + ').', tone: 'ok' });
              ctx.refresh();
            }).catch(function () {
              if (ctx.showToast) ctx.showToast('Erro ao atualizar conta', 'danger');
            });
          }
          return;
        }
        var swBtn = e.target.closest('[data-switch-acc]');
        if (swBtn && ctx.transport && ctx.transport.switchAccount) {
          var targetId = swBtn.getAttribute('data-switch-acc');
          var prevActive = ctx.state.active_account_id;
          ctx.state.active_account_id = targetId;
          if (Array.isArray(ctx.state.accounts)) {
            ctx.state.accounts.forEach(function (a) {
              var aid = a.id || a.account_id || '';
              a.is_active = aid === targetId ? 1 : 0;
            });
          }
          if (ctx.rerender) ctx.rerender();
          if (ctx.showToast) ctx.showToast({ title: 'Conta ativa alterada', body: 'Agora acompanhando ' + core.accountLabel(ctx.state, targetId) + '.', tone: 'ok' });
          ctx.transport.switchAccount({ target_account_id: targetId }).catch(function () {
            ctx.state.active_account_id = prevActive;
            if (Array.isArray(ctx.state.accounts)) {
              ctx.state.accounts.forEach(function (a) {
                var aid = a.id || a.account_id || '';
                a.is_active = aid === prevActive ? 1 : 0;
              });
            }
            if (ctx.rerender) ctx.rerender();
            if (ctx.showToast) ctx.showToast('Erro ao trocar conta', 'danger');
          });
        }
      });
      chips.addEventListener('keydown', function (e) {
        if (e.target && e.target.id === 'contas-rename-input') {
          if (e.key === 'Enter') {
            var save = chips.querySelector('[data-rename-save]');
            if (save) save.click();
          } else if (e.key === 'Escape') {
            editingAccountId = null;
            render(ctx, ctx.state);
          }
        }
      });
    }

    var quickSave = root.querySelector('#contas-quick-save');
    if (quickSave) {
      quickSave.addEventListener('click', function () {
        if (!ctx.transport || !ctx.transport.calibrateQuota) return;
        var pool = (root.querySelector('#contas-quick-pool') || {}).value || 'gemini';
        var win = (root.querySelector('#contas-quick-win') || {}).value || '5h';
        var pctRaw = (root.querySelector('#contas-quick-pct') || {}).value;
        var resetRaw = (root.querySelector('#contas-quick-reset') || {}).value || '';
        if (pctRaw === '' && !resetRaw) {
          if (ctx.showToast) ctx.showToast('Informe o % ou o horário de reset', 'warn');
          return;
        }
        var payload = {
          account_id: (ctx.state && ctx.state.active_account_id) || '',
          pool: pool,
          window: win,
          reset_only: pctRaw === ''
        };
        if (pctRaw !== '') payload.remaining_pct = Math.max(0, Math.min(100, Number(pctRaw)));
        var parsedReset = ns.overlays && ns.overlays.parseResetInput ? ns.overlays.parseResetInput(resetRaw) : null;
        if (parsedReset) Object.assign(payload, parsedReset);
        ctx.transport.calibrateQuota(payload).then(function () {
          if (ctx.showToast) ctx.showToast({ title: 'Cota calibrada', body: 'Estimativa atualizada para a conta ativa.', tone: 'ok' });
          ctx.refresh();
        }).catch(function () {
          if (ctx.showToast) ctx.showToast('Erro ao calibrar cota', 'danger');
        });
      });
    }

    var exhaustBtn = root.querySelector('#contas-exhaust-btn');
    if (exhaustBtn) {
      exhaustBtn.addEventListener('click', function () {
        if (!ctx.transport || !ctx.transport.switchAccount) return;
        var nextId = _pickNextAccount(ctx.state);
        if (!nextId) {
          if (ctx.showToast) ctx.showToast('Nenhuma outra conta disponível para trocar', 'warn');
          return;
        }
        var pool = (root.querySelector('#contas-quick-pool') || {}).value || 'gemini';
        ctx.transport.switchAccount({ target_account_id: nextId, exhausted_window: '5h', pool: pool }).then(function () {
          if (ctx.showToast) ctx.showToast({ title: 'Troca registrada', body: 'Cota 5h marcada em 0% e conta trocada para ' + core.accountLabel(ctx.state, nextId) + '.', tone: 'warn' });
          ctx.refresh();
        }).catch(function () {
          if (ctx.showToast) ctx.showToast('Não foi possível trocar automaticamente', 'warn');
        });
      });
    }

    var zoomBar = root.querySelector('#contas-timeline-zoom');
    if (zoomBar) {
      zoomBar.addEventListener('click', function (e) {
        var btn = e.target.closest('[data-zoom]');
        if (!btn) return;
        timelineZoom = btn.getAttribute('data-zoom') || '7d';
        zoomBar.querySelectorAll('.p-seg-btn').forEach(function (b) {
          var act = b === btn;
          b.classList.toggle('active', act);
          b.classList.toggle('is-active', act);
        });
        render(ctx, ctx.state);
      });
    }

    var liveBtn = root.querySelector('#contas-live-inf-btn');
    if (liveBtn) {
      liveBtn.addEventListener('click', function () {
        showLiveInference = !showLiveInference;
        livePrefHydrated = true;
        try {
          if (window.localStorage) window.localStorage.setItem(LIVE_PREF_KEY, showLiveInference ? '1' : '0');
        } catch (_e) {}
        if (ctx.state) {
          ctx.state.settings = ctx.state.settings || {};
          ctx.state.settings.uiPrefs = Object.assign({}, ctx.state.settings.uiPrefs || {}, { showLiveInference: showLiveInference });
        }
        render(ctx, ctx.state);
        if (ctx.transport && ctx.transport.updateSettings) {
          ctx.transport.updateSettings({ uiPrefs: { showLiveInference: showLiveInference } }).catch(function () {});
        }
      });
    }

    var tbody = root.querySelector('#contas-cal-tbody');
    if (tbody) {
      tbody.addEventListener('click', function (e) {
        var del = e.target.closest('[data-del-cal]');
        if (!del || !ctx.transport || !ctx.transport.deleteCalibration) return;
        ctx.transport.deleteCalibration(Number(del.getAttribute('data-del-cal'))).then(function () {
          if (ctx.showToast) ctx.showToast('Conferência removida', 'ok');
          ctx.refresh();
        }).catch(function () {
          if (ctx.showToast) ctx.showToast('Erro ao remover conferência', 'danger');
        });
      });
    }
  }

  function render(ctx, globalState) {
    var root = ctx.root;
    var state = globalState || ctx.state || {};
    if (!livePrefHydrated && state.settings && state.settings.uiPrefs && typeof state.settings.uiPrefs.showLiveInference === 'boolean') {
      showLiveInference = state.settings.uiPrefs.showLiveInference;
      livePrefHydrated = true;
      try {
        if (window.localStorage) window.localStorage.setItem(LIVE_PREF_KEY, showLiveInference ? '1' : '0');
      } catch (_e) {}
    }
    var accounts = Array.isArray(state.accounts) ? state.accounts : [];
    var activeId = state.active_account_id || '';
    var defaultColors = ['var(--brand)', 'var(--ok)', 'var(--ink-3)'];
    var colorByAcc = {};
    accounts.forEach(function (a, i) { colorByAcc[a.id] = a.color_token || defaultColors[i % defaultColors.length]; });

    var chips = root.querySelector('#contas-chips');
    if (chips) {
      if (!accounts.length) {
        chips.innerHTML = '<div class="p-muted">Nenhuma conta encontrada.</div>';
      } else {
        chips.innerHTML = accounts.map(function (acc) {
          var id = acc.id || acc.account_id || '';
          var isAct = id === activeId;
          var label = acc.label || acc.name || id;
          var planRaw = String(acc.plan_tier || 'pro').toLowerCase();
          var planLabels = { free: 'Free', pro: 'Pro', team: 'Team', ultra: 'Ultra' };
          var planLbl = planLabels[planRaw] || 'Pro';
          if (editingAccountId === id) {
            return (
              '<div class="p-sub p-row" style="gap:6px;padding:6px 10px;flex-wrap:wrap">' +
              '  <input id="contas-rename-input" class="p-input" style="width:120px;padding:4px 8px" value="' + core.esc(label) + '" maxlength="40">' +
              '  <select id="contas-plan-select" class="p-select" style="padding:4px 6px;font-size:11.5px" aria-label="Plano da conta">' +
              '    <option value="free"' + (planRaw === 'free' ? ' selected' : '') + '>Free</option>' +
              '    <option value="pro"' + (planRaw === 'pro' ? ' selected' : '') + '>Pro</option>' +
              '    <option value="team"' + (planRaw === 'team' ? ' selected' : '') + '>Team</option>' +
              '    <option value="ultra"' + (planRaw === 'ultra' ? ' selected' : '') + '>Ultra</option>' +
              '  </select>' +
              '  <button type="button" class="p-btn p-btn-primary p-btn-xs" data-rename-save="' + core.esc(id) + '">Salvar</button>' +
              '  <button type="button" class="p-btn p-btn-xs" data-rename-cancel="1" aria-label="Cancelar">' + ((ns.icons && ns.icons.svg('x', { size: 14 })) || 'X') + '</button>' +
              '</div>'
            );
          }
          return (
            '<div class="p-sub p-row" style="gap:8px;padding:6px 12px;' + (isAct ? 'border-color:var(--brand)' : '') + '">' +
            '  <span class="p-acc-dot" style="width:8px;height:8px;background:' + core.esc(colorByAcc[id]) + '"></span>' +
            '  <button type="button" class="p-link-btn" style="color:var(--ink);text-decoration:none" data-switch-acc="' + core.esc(id) + '">' + core.esc(label) + (isAct ? ' (ativa)' : '') + '</button>' +
            '  <span class="p-pill p-pill-neutral" style="font-size:10px;padding:1px 6px">' + core.esc(planLbl) + '</span>' +
            '  <button type="button" class="p-link-btn" style="color:var(--ink-3);text-decoration:none" data-rename-acc="' + core.esc(id) + '" title="Editar nome e plano">' + ((ns.icons && ns.icons.svg('pencil', { size: 14 })) || 'Editar') + '</button>' +
            '</div>'
          );
        }).join('');
      }
    }

    var tlTitle = root.querySelector('#contas-tl-title');
    if (tlTitle) {
      var zLbl = timelineZoom === '24h' ? 'últimas 24h' : timelineZoom === '30d' ? 'últimos 30 dias' : 'últimos 7 dias';
      tlTitle.textContent = 'Linha do tempo multi-conta (' + zLbl + ')';
    }
    var tlLegend = root.querySelector('#contas-tl-legend');
    if (tlLegend) {
      tlLegend.innerHTML = accounts.map(function (a) {
        return '<span style="margin-left:8px"><span style="color:' + core.esc(colorByAcc[a.id]) + '">■</span> ' + core.esc(a.label || a.id) + '</span>';
      }).join('');
    }

    var svg = root.querySelector('#timeline-svg');
    if (svg) {
      var blocks = (state.timeline && Array.isArray(state.timeline.blocks) && state.timeline.blocks)
        || (state.active_hours && Array.isArray(state.active_hours.timeline_blocks) && state.active_hours.timeline_blocks)
        || [];
      if (blocks.length) {
        var zoomHours = timelineZoom === '24h' ? 24 : timelineZoom === '30d' ? 720 : 168;
        var cutoffMs = Date.now() - zoomHours * 3600 * 1000;
        var filteredBlocks = blocks.filter(function (b) {
          var tsVal = Date.parse(b.end_ts || b.start_ts || b.ts || '');
          return !Number.isFinite(tsVal) || tsVal >= cutoffMs;
        });
        var recent = (filteredBlocks.length ? filteredBlocks : blocks).slice(-24);
        var stepW = Math.floor(740 / Math.max(1, recent.length));
        var rects = recent.map(function (b, idx) {
          var x = 10 + idx * stepW;
          var w = Math.max(8, stepW - 4);
          var fill = colorByAcc[b.account_id] || 'var(--brand)';
          return '<rect x="' + x + '" y="15" width="' + w + '" height="24" rx="6" fill="' + core.esc(fill) + '" opacity="0.88"><title>' + core.esc(core.accountLabel(state, b.account_id)) + '</title></rect>';
        }).join('');
        svg.innerHTML = '<rect x="0" y="10" width="760" height="34" rx="8" fill="var(--surface)" />' + rects;
      } else {
        var bars = accounts.slice(0, 3).map(function (a, i) {
          var wins = core.getAccountQuotaWindows(state, a.id, 'gemini');
          var pct = wins.win5h && wins.win5h.estimated_remaining_pct != null ? Number(wins.win5h.estimated_remaining_pct) : 0;
          var x = 12 + i * 246;
          var w = Math.max(16, Math.round((pct / 100) * 230));
          return '<rect x="' + x + '" y="15" width="' + w + '" height="24" rx="6" fill="' + core.esc(colorByAcc[a.id]) + '" opacity="0.85"><title>' + core.esc(a.label) + ': ' + Math.round(pct) + '%</title></rect>';
        }).join('');
        svg.innerHTML = '<rect x="0" y="10" width="760" height="34" rx="8" fill="var(--surface)" />' + bars;
      }
    }

    var quickPct = root.querySelector('#contas-quick-pct');
    if (quickPct && !quickPct.value && activeId) {
      var curW = core.getAccountQuotaWindows(state, activeId, 'gemini');
      if (curW.win5h && curW.win5h.estimated_remaining_pct != null) {
        quickPct.value = String(Math.round(Number(curW.win5h.estimated_remaining_pct)));
      }
    }

    var accPctEl = root.querySelector('#contas-acc-pct');
    var accMetaEl = root.querySelector('#contas-acc-meta');
    var accSum = state.inference_accuracy_summary || {};
    if (accPctEl) {
      if (accSum.evaluated_count && Number.isFinite(Number(accSum.mae_pct))) {
        var accNum = Math.max(0, Math.min(100, 100 - Math.abs(Number(accSum.mae_pct)))).toFixed(1);
        accPctEl.textContent = '~' + accNum + '%';
        if (accMetaEl) accMetaEl.textContent = '(diferença média de ' + Number(accSum.mae_pct).toFixed(1) + '% nas últimas ' + accSum.evaluated_count + ' conferências)';
      } else {
        accPctEl.textContent = 'Aprendendo';
        if (accMetaEl) accMetaEl.textContent = '';
      }
    }

    var rawCals = Array.isArray(state.calibration_history) ? state.calibration_history : [];
    var liveCount = rawCals.filter(function (c) { return c.is_live_inference; }).length;
    var liveBtn = root.querySelector('#contas-live-inf-btn');
    if (liveBtn) {
      liveBtn.textContent = (showLiveInference ? 'Ocultar estimativas ao vivo' : 'Mostrar estimativas ao vivo') + (liveCount ? ' (' + liveCount + ')' : '');
    }

    var cals = showLiveInference ? rawCals : rawCals.filter(function (c) { return !c.is_live_inference; });
    var tbody = root.querySelector('#contas-cal-tbody');
    if (tbody) {
      if (!cals.length) {
        tbody.innerHTML = '<tr><td colspan="8" class="p-muted" style="text-align:center;padding:16px">Nenhuma conferência registrada ainda.</td></tr>';
      } else {
        var chatMetaMap = state.chat_meta_by_id || {};
        tbody.innerHTML = cals.slice(0, 30).map(function (c) {
          var cid = c.id != null ? core.esc(String(c.id)) : '';
          var dt = core.fmtSpDateTime(c.ts || '');
          var accName = c.account_label || core.accountLabel(state, c.account_id || '');
          var cm = (c.conversation_id && chatMetaMap[c.conversation_id]) || {};
          var pc = c.primary_chat || {};
          var chatLbl = pc.chat_label || pc.project_name || c.chat_label || cm.chat_label || cm.project_name || '—';
          var repoName = pc.repo_name || cm.repo_name || '';
          var repoLbl = repoName && repoName !== chatLbl ? (' · ' + repoName) : '';
          var poolLbl = c.pool === 'claude_gpt' ? 'Claude / GPT' : 'Gemini';
          var winLbl = (c.window_type === 'weekly' || c.window_type === '7d') ? 'Semanal' : '5h';
          var originPill = c.is_live_inference
            ? '<span class="p-pill p-pill-neutral">Estimativa viva</span>'
            : '<span class="p-pill p-pill-brand">' + core.esc(c.origin_label || 'Manual') + '</span>';
          var prev = c.prev_remaining_pct != null ? Math.round(Number(c.prev_remaining_pct)) + '% → ' : '';
          var now = c.remaining_pct != null ? Math.round(Number(c.remaining_pct)) + '%' : '—';
          var delta = '';
          if (c.delta_pct != null) {
            var dNum = Number(c.delta_pct);
            var isDrop = (c.prev_remaining_pct != null && c.remaining_pct != null)
              ? Number(c.remaining_pct) < Number(c.prev_remaining_pct)
              : dNum > 0;
            var sign = dNum === 0 ? '' : (isDrop ? '-' : '+');
            delta = ' (' + sign + Math.abs(dNum).toFixed(1) + '%)';
          }
          var errCell = '<span class="p-subtle">Referência</span>';
          if (c.is_live_inference) {
            errCell = '<span class="p-subtle">Em andamento</span>';
          } else if (c.inferred_error_pct != null) {
            var absE = Math.abs(Number(c.inferred_error_pct));
            var score = Math.max(0, Math.min(100, Math.round(100 - absE * 4)));
            var grade = absE <= 1.5 ? 'Precisa' : absE <= 4 ? 'Muito boa' : 'Ajustada';
            var pillCls = absE <= 4 ? 'p-pill-ok' : 'p-pill-warn';
            var prevHint = c.inferred_remaining_pct != null ? ' <span class="p-subtle" style="font-size:12px">prev. ' + Number(c.inferred_remaining_pct).toFixed(1) + '%</span>' : '';
            errCell = '<span class="p-pill ' + pillCls + '">' + grade + ' · ' + score + '/100</span>' + prevHint;
          }
          return (
            '<tr' + (c.is_live_inference ? ' style="opacity:0.8"' : '') + '>' +
            '<td class="p-muted">' + core.esc(dt) + '</td>' +
            '<td>' + core.esc(accName) + '</td>' +
            '<td>' + core.esc(chatLbl) + '<span class="p-subtle">' + core.esc(repoLbl) + '</span></td>' +
            '<td>' + core.esc(poolLbl + ' · ' + winLbl) + '</td>' +
            '<td>' + originPill + '</td>' +
            '<td><strong>' + core.esc(prev + now) + '</strong><span class="p-subtle">' + core.esc(delta) + '</span></td>' +
            '<td>' + errCell + '</td>' +
            '<td>' + (cid ? '<button type="button" class="p-btn p-btn-xs" data-del-cal="' + cid + '">Remover</button>' : '—') + '</td>' +
            '</tr>'
          );
        }).join('');
      }
    }
    const schedHost = root.querySelector('#contas-rotation-schedule');
    const sched = (ctx.state && ctx.state.account_schedule) || (globalState && globalState.account_schedule);
    if (schedHost) {
      const blocks = sched && Array.isArray(sched.timeline_blocks)
        ? sched.timeline_blocks
        : (sched && Array.isArray(sched.slots) ? sched.slots : []);
      if (blocks.length) {
        const reason = sched.switch_reason
          ? '<div class="p-subtle" style="font-size:12px">' + core.esc(sched.switch_reason) + '</div>'
          : '';
        schedHost.style.display = '';
        schedHost.innerHTML =
          '<div class="p-row-between"><span style="font-size:12px;font-weight:600">Agenda de rotação (próximas 12h)</span>' +
          (sched.recommended_account_label ? '<span class="p-pill p-pill-ok">Recomendada: ' + core.esc(sched.recommended_account_label) + '</span>' : '') +
          '</div>' +
          reason +
          '<div class="p-row" style="gap:6px;flex-wrap:wrap">' +
          blocks.map(function (s) {
            var lbl = s.account_label || s.account_id || '';
            var pct = s.rem_5h_pct != null ? ' · ' + Math.round(Number(s.rem_5h_pct)) + '%' : '';
            return '<span class="p-pill p-pill-neutral">' + core.esc(lbl + pct) + '</span>';
          }).join('') +
          '</div>';
      } else {
        schedHost.style.display = 'none';
      }
    }
    if (!sched && ctx.transport && ctx.transport.getAccountSchedule && ctx.state && !ctx.state._schedLoaded) {
      ctx.state._schedLoaded = true;
      ctx.transport.getAccountSchedule().then(function (res) {
        if (ctx.state) ctx.state.account_schedule = res;
        render(ctx, ctx.state);
      }).catch(function () {});
    }
  }

  ns.viewsContas = { template: template, bind: bind, render: render };
})();
