(function () {
  'use strict';
  var ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});
  var copy = ns.copy;
  var core = ns.core;

  var timelineZoom = '24h';
  var editingAccountId = null;
  var showLiveInference = true;

  function template() {
    return (
      '<section class="p-stack" id="contas-root">' +
      '  <div class="p-card">' +
      '    <div class="p-row-between p-mb-8">' +
      '      <div><div class="p-card-title">Contas configuradas</div><div class="p-card-sub">Renomeie contas, alterne a conta ativa ou calibre manualmente.</div></div>' +
      '      <button type="button" class="p-btn p-btn-secondary p-btn-sm" id="contas-exhaust-btn">Cota acabou → Trocar</button>' +
      '    </div>' +
      '    <div class="p-row" style="gap:10px;flex-wrap:wrap" id="contas-chips"></div>' +
      '  </div>' +
      '  <div class="p-banner p-banner-info" id="contas-accuracy-banner">' +
      '    <div style="flex:1"><strong>Precisão das estimativas: <span id="contas-acc-pct">Aprendendo</span></strong> — quanto mais você calibra quando necessário, mais exata fica a previsão de autonomia.</div>' +
      '    <label class="p-chip p-clickable"><input type="checkbox" id="contas-live-inf" checked> Mostrar inferências ao vivo</label>' +
      '  </div>' +
      '  <div class="p-card">' +
      '    <div class="p-row-between p-mb-8">' +
      '      <div><div class="p-card-title">Linha do tempo multi-conta</div><div class="p-card-sub">Saldo atual e ritmo das contas no ciclo de 5h</div></div>' +
      '      <div class="p-seg" id="contas-timeline-zoom">' +
      '        <button type="button" class="p-seg-btn active" data-zoom="24h">24h</button>' +
      '        <button type="button" class="p-seg-btn" data-zoom="7d">7d</button>' +
      '        <button type="button" class="p-seg-btn" data-zoom="30d">30d</button>' +
      '      </div>' +
      '    </div>' +
      '    <svg id="timeline-svg" viewBox="0 0 720 120" style="width:100%;height:120px;display:block"></svg>' +
      '  </div>' +
      '  <div class="p-card">' +
      '    <div class="p-card-title p-mb-8">Histórico de conferências de cota</div>' +
      '    <div class="p-table-wrap"><table class="p-table"><thead><tr>' +
      '      <th>Data</th><th>Conta</th><th>Pool / Janela</th><th>Saldo</th><th>Origem</th><th>Ação</th>' +
      '    </tr></thead><tbody id="contas-cal-tbody"></tbody></table></div>' +
      '  </div>' +
      '</section>'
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
      var pct = Number(wins.win5h && wins.win5h.estimated_remaining_pct);
      var score = Number.isFinite(pct) ? pct : 100;
      if (score > bestPct) {
        bestPct = score;
        bestId = aid;
      }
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
          var newName = inpEl ? inpEl.value.trim() : '';
          if (accId && newName && ctx.transport && ctx.transport.upsertAccount) {
            ctx.transport.upsertAccount({ account_id: accId, label: newName }).then(function () {
              editingAccountId = null;
              if (ctx.showToast) ctx.showToast('Conta renomeada', 'ok');
              ctx.refresh();
            }).catch(function () {
              if (ctx.showToast) ctx.showToast('Erro ao renomear conta', 'danger');
            });
          }
          return;
        }
        var calBtn = e.target.closest('[data-cal-acc]');
        if (calBtn && ctx.openCalModal) {
          ctx.openCalModal(calBtn.getAttribute('data-cal-acc'));
          return;
        }
        var swBtn = e.target.closest('[data-switch-acc]');
        if (swBtn && ctx.transport && ctx.transport.switchAccount) {
          var targetId = swBtn.getAttribute('data-switch-acc');
          ctx.transport.switchAccount({ target_account_id: targetId }).then(function () {
            if (ctx.showToast) ctx.showToast('Conta ativa alterada', 'ok');
            ctx.refresh();
          }).catch(function () {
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

    var exhaustBtn = root.querySelector('#contas-exhaust-btn');
    if (exhaustBtn) {
      exhaustBtn.addEventListener('click', function () {
        if (!ctx.transport || !ctx.transport.switchAccount) return;
        var nextId = _pickNextAccount(ctx.state);
        if (!nextId) {
          if (ctx.showToast) ctx.showToast('Nenhuma outra conta disponível para trocar', 'warn');
          return;
        }
        var pool = (ctx.state && ctx.state.selectedPool) || 'gemini';
        ctx.transport.switchAccount({
          target_account_id: nextId,
          exhausted_window: '5h',
          pool: pool
        }).then(function () {
          if (ctx.showToast) ctx.showToast('Cota marcada como esgotada e conta trocada', 'ok');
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
        timelineZoom = btn.getAttribute('data-zoom') || '24h';
        zoomBar.querySelectorAll('.p-seg-btn').forEach(function (b) {
          b.classList.toggle('active', b === btn);
        });
        render(ctx, ctx.state);
      });
    }

    var liveInf = root.querySelector('#contas-live-inf');
    if (liveInf) {
      liveInf.addEventListener('change', function () {
        showLiveInference = Boolean(liveInf.checked);
        render(ctx, ctx.state);
      });
    }

    var tbody = root.querySelector('#contas-cal-tbody');
    if (tbody) {
      tbody.addEventListener('click', function (e) {
        var del = e.target.closest('[data-del-cal]');
        if (!del || !ctx.transport || !ctx.transport.deleteCalibration) return;
        var calId = del.getAttribute('data-del-cal');
        ctx.transport.deleteCalibration(Number(calId)).then(function () {
          if (ctx.showToast) ctx.showToast('Calibração removida', 'ok');
          ctx.refresh();
        }).catch(function () {
          if (ctx.showToast) ctx.showToast('Erro ao remover calibração', 'danger');
        });
      });
    }
  }

  function render(ctx, globalState) {
    var root = ctx.root;
    var state = globalState || ctx.state || {};
    var accounts = Array.isArray(state.accounts) ? state.accounts : [];
    var activeId = state.active_account_id || '';

    var chips = root.querySelector('#contas-chips');
    if (chips) {
      if (!accounts.length) {
        chips.innerHTML = '<div class="p-muted">Nenhuma conta encontrada.</div>';
      } else {
        chips.innerHTML = accounts.map(function (acc) {
          var id = acc.id || acc.account_id || '';
          var isAct = id === activeId;
          var label = acc.label || acc.name || id;
          if (editingAccountId === id) {
            return (
              '<div class="p-card p-row" style="gap:6px;padding:10px 12px">' +
              '  <input id="contas-rename-input" class="p-input" style="width:140px" value="' + core.esc(label) + '" maxlength="40">' +
              '  <button type="button" class="p-btn p-btn-primary p-btn-xs" data-rename-save="' + core.esc(id) + '">Salvar</button>' +
              '  <button type="button" class="p-btn p-btn-ghost p-btn-xs" data-rename-cancel="1" aria-label="Cancelar">✕</button>' +
              '</div>'
            );
          }
          var gemWins = core.getAccountQuotaWindows(state, id, 'gemini');
          var cgWins = core.getAccountQuotaWindows(state, id, 'claude_gpt');
          var gemPct = gemWins.win5h && gemWins.win5h.estimated_remaining_pct != null ? Math.round(Number(gemWins.win5h.estimated_remaining_pct)) + '%' : '—';
          var cgPct = cgWins.win5h && cgWins.win5h.estimated_remaining_pct != null ? Math.round(Number(cgWins.win5h.estimated_remaining_pct)) + '%' : '—';
          return (
            '<div class="p-card" style="padding:12px 14px;min-width:220px;border-color:' + (isAct ? 'var(--brand)' : 'var(--border)') + '">' +
            '  <div class="p-row-between">' +
            '    <strong style="font-size:14px">' + core.esc(label) + '</strong>' +
            '    <div class="p-row" style="gap:4px">' +
            '      <button type="button" class="p-btn p-btn-ghost p-btn-xs" data-rename-acc="' + core.esc(id) + '" title="Renomear">✎</button>' +
            (isAct ? '<span class="p-badge p-badge-ok">Ativa</span>' : '<button type="button" class="p-btn p-btn-ghost p-btn-xs" data-switch-acc="' + core.esc(id) + '">Usar</button>') +
            '    </div>' +
            '  </div>' +
            '  <div class="p-muted p-mt-4 tabular" style="font-size:12px">Gemini: <strong>' + gemPct + '</strong> · Claude/GPT: <strong>' + cgPct + '</strong></div>' +
            '  <div class="p-mt-8"><button type="button" class="p-btn p-btn-secondary p-btn-xs" data-cal-acc="' + core.esc(id) + '">Calibrar</button></div>' +
            '</div>'
          );
        }).join('');
      }
    }

    var accPctEl = root.querySelector('#contas-acc-pct');
    if (accPctEl) {
      var accSummary = state.inference_accuracy_summary || {};
      accPctEl.textContent = copy.humanizeAccuracy(accSummary.mae_pct, accSummary.evaluated_count);
    }

    var liveInf = root.querySelector('#contas-live-inf');
    if (liveInf) liveInf.checked = showLiveInference;

    var svg = root.querySelector('#timeline-svg');
    if (svg) {
      var lanes = accounts.slice(0, 3);
      var rows = lanes.map(function (acc, idx) {
        var y = 22 + idx * 34;
        var id = acc.id || acc.account_id || '';
        var label = core.esc(acc.label || acc.name || id || ('Conta ' + (idx + 1)));
        var wins = core.getAccountQuotaWindows(state, id, 'gemini');
        var rawPct = wins.win5h && wins.win5h.estimated_remaining_pct != null ? Number(wins.win5h.estimated_remaining_pct) : 0;
        var gemPct = Math.max(0, Math.min(100, rawPct));
        var barW = Math.round((gemPct / 100) * 500);
        return (
          '<text x="8" y="' + (y + 13) + '" font-size="12" fill="var(--ink-2)">' + label + '</text>' +
          '<rect x="135" y="' + y + '" width="500" height="16" rx="8" fill="var(--surface-2)"></rect>' +
          '<rect x="135" y="' + y + '" width="' + barW + '" height="16" rx="8" fill="' + (id === activeId ? 'var(--brand)' : 'var(--ok)') + '" opacity="0.88"></rect>' +
          '<text x="645" y="' + (y + 13) + '" font-size="12" fill="var(--ink)">' + Math.round(gemPct) + '% (' + core.esc(timelineZoom) + ')</text>'
        );
      }).join('');
      svg.innerHTML = rows || '<text x="12" y="60" font-size="12" fill="var(--ink-2)">Sem dados de timeline.</text>';
    }

    var tbody = root.querySelector('#contas-cal-tbody');
    if (tbody) {
      var rawCals = Array.isArray(state.calibration_history) ? state.calibration_history : Array.isArray(state.calibrations) ? state.calibrations : [];
      var cals = showLiveInference ? rawCals : rawCals.filter(function (c) { return !c.is_live_inference; });
      if (!cals.length) {
        tbody.innerHTML = '<tr><td colspan="6" class="p-muted" style="text-align:center;padding:16px">Nenhuma conferência registrada ainda.</td></tr>';
      } else {
        tbody.innerHTML = cals.slice(0, 30).map(function (c) {
          var cid = c.id != null ? core.esc(String(c.id)) : '';
          var dt = core.fmtSpDateTime(c.ts || c.created_at || '');
          var accName = c.account_label || core.accountLabel(state, c.account_id || '');
          var poolLbl = c.pool === 'claude_gpt' ? 'Claude / GPT' : 'Gemini';
          var winLbl = (c.window_type === 'weekly' || c.window_type === '7d') ? 'Semanal' : '5h';
          var pctVal = c.remaining_pct != null ? Math.round(Number(c.remaining_pct)) + '%' : (c.pct_remaining != null ? Math.round(Number(c.pct_remaining)) + '%' : '—');
          var origin = c.origin_label || (c.is_live_inference ? 'Estimativa ao vivo' : 'Manual');
          return (
            '<tr>' +
            '<td class="tabular">' + core.esc(dt) + '</td>' +
            '<td>' + core.esc(accName) + '</td>' +
            '<td>' + core.esc(poolLbl + ' · ' + winLbl) + '</td>' +
            '<td class="tabular"><strong>' + core.esc(pctVal) + '</strong></td>' +
            '<td><span class="p-badge ' + (c.is_live_inference ? 'p-badge-pred' : 'p-badge-neutral') + '">' + core.esc(origin) + '</span></td>' +
            '<td>' + (cid ? '<button type="button" class="p-btn p-btn-ghost p-btn-xs" data-del-cal="' + cid + '">Remover</button>' : '—') + '</td>' +
            '</tr>'
          );
        }).join('');
      }
    }
  }

  ns.viewsContas = { template: template, bind: bind, render: render };
})();
