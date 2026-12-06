(function () {
  var ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});
  var copy = ns.copy;
  var core = ns.core;

  var timelineZoom = '24h';
  var editingAccountId = null;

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
      '    <span>🎯</span>' +
      '    <div style="flex:1"><strong>Precisão das estimativas: <span id="contas-acc-pct">~98.2%</span></strong> — quanto mais você calibra quando necessário, mais exata fica a previsão de autonomia.</div>' +
      '    <label class="p-chip p-clickable"><input type="checkbox" id="contas-live-inf"> Inferência ao vivo</label>' +
      '  </div>' +
      '  <div class="p-card">' +
      '    <div class="p-row-between p-mb-8">' +
      '      <div><div class="p-card-title">Linha do tempo multi-conta</div><div class="p-card-sub">Uso e resets ao longo do tempo</div></div>' +
      '      <div class="p-seg" id="contas-timeline-zoom">' +
      '        <button type="button" class="p-seg-btn active" data-zoom="24h">24h</button>' +
      '        <button type="button" class="p-seg-btn" data-zoom="7d">7d</button>' +
      '        <button type="button" class="p-seg-btn" data-zoom="30d">30d</button>' +
      '      </div>' +
      '    </div>' +
      '    <svg id="timeline-svg" viewBox="0 0 720 120" style="width:100%;height:120px;display:block"></svg>' +
      '  </div>' +
      '  <div class="p-card">' +
      '    <div class="p-card-title p-mb-8">Histórico de calibrações</div>' +
      '    <div class="p-table-wrap"><table class="p-table"><thead><tr>' +
      '      <th>Data</th><th>Conta</th><th>Pool</th><th>Ajuste</th><th>Ação</th>' +
      '    </tr></thead><tbody id="contas-cal-tbody"></tbody></table></div>' +
      '  </div>' +
      '</section>'
    );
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
          if (accId && newName && ctx.transport.renameAccount) {
            ctx.transport.renameAccount(accId, newName).then(function () {
              editingAccountId = null;
              if (ctx.showToast) ctx.showToast('Conta renomeada', 'ok');
              ctx.refresh();
            }).catch(function () {
              if (ctx.showToast) ctx.showToast('Erro ao renomear conta', 'err');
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
        if (swBtn && ctx.transport.switchAccount) {
          var targetId = swBtn.getAttribute('data-switch-acc');
          ctx.transport.switchAccount(targetId).then(function () {
            if (ctx.showToast) ctx.showToast('Conta ativa alterada', 'ok');
            ctx.refresh();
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
        if (!ctx.transport.exhaustAndSwitch) return;
        ctx.transport.exhaustAndSwitch().then(function () {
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
        if (!ctx.transport.updateSettings) return;
        ctx.transport.updateSettings({ live_inference: Boolean(liveInf.checked) }).then(function () {
          if (ctx.showToast) ctx.showToast('Inferência ao vivo atualizada', 'ok');
        });
      });
    }

    var tbody = root.querySelector('#contas-cal-tbody');
    if (tbody) {
      tbody.addEventListener('click', function (e) {
        var del = e.target.closest('[data-del-cal]');
        if (!del || !ctx.transport.deleteCalibration) return;
        var calId = del.getAttribute('data-del-cal');
        ctx.transport.deleteCalibration(calId).then(function () {
          if (ctx.showToast) ctx.showToast('Calibração removida', 'ok');
          ctx.refresh();
        });
      });
    }
  }

  function render(ctx, globalState) {
    var root = ctx.root;
    var state = globalState || ctx.state || {};
    var accounts = state.accounts || [];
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
              '  <button type="button" class="p-btn p-btn-ghost p-btn-xs" data-rename-cancel="1">✕</button>' +
              '</div>'
            );
          }
          var gemPct = Math.round(Number((acc.pools && acc.pools.gemini && acc.pools.gemini.pct_remaining) || acc.gemini_pct || 0));
          return (
            '<div class="p-card" style="padding:12px 14px;min-width:210px;border-color:' + (isAct ? 'var(--accent)' : 'var(--border)') + '">' +
            '  <div class="p-row-between">' +
            '    <strong style="font-size:14px">' + core.esc(label) + '</strong>' +
            '    <div class="p-row" style="gap:4px">' +
            '      <button type="button" class="p-btn p-btn-ghost p-btn-xs" data-rename-acc="' + core.esc(id) + '" title="Renomear">✎</button>' +
            (isAct ? '<span class="p-badge p-badge-ok">Ativa</span>' : '<button type="button" class="p-btn p-btn-ghost p-btn-xs" data-switch-acc="' + core.esc(id) + '">Usar</button>') +
            '    </div>' +
            '  </div>' +
            '  <div class="p-muted p-mt-4" style="font-size:12px">Gemini: <strong>' + gemPct + '%</strong></div>' +
            '  <div class="p-mt-8"><button type="button" class="p-btn p-btn-secondary p-btn-xs" data-cal-acc="' + core.esc(id) + '">Calibrar</button></div>' +
            '</div>'
          );
        }).join('');
      }
    }

    var accPctEl = root.querySelector('#contas-acc-pct');
    if (accPctEl) {
      var accVal = state.calibration_accuracy_pct != null ? Number(state.calibration_accuracy_pct).toFixed(1) + '%' : '~98.2%';
      accPctEl.textContent = accVal;
    }

    var liveInf = root.querySelector('#contas-live-inf');
    if (liveInf) {
      liveInf.checked = Boolean(state.settings && state.settings.live_inference !== false);
    }

    var svg = root.querySelector('#timeline-svg');
    if (svg) {
      var lanes = accounts.slice(0, 3);
      var rows = lanes.map(function (acc, idx) {
        var y = 24 + idx * 32;
        var label = core.esc(acc.label || acc.name || acc.id || ('Conta ' + (idx + 1)));
        var gemPct = Math.max(0, Math.min(100, Number((acc.pools && acc.pools.gemini && acc.pools.gemini.pct_remaining) || acc.gemini_pct || 0)));
        var barW = Math.round((gemPct / 100) * 520);
        return (
          '<text x="8" y="' + (y + 12) + '" font-size="11" fill="var(--text-muted)">' + label + '</text>' +
          '<rect x="130" y="' + y + '" width="520" height="16" rx="8" fill="var(--surface-2)"></rect>' +
          '<rect x="130" y="' + y + '" width="' + barW + '" height="16" rx="8" fill="' + (acc.id === activeId ? 'var(--accent)' : 'var(--ok)') + '" opacity="0.85"></rect>' +
          '<text x="660" y="' + (y + 12) + '" font-size="11" fill="var(--text)">' + Math.round(gemPct) + '% (' + core.esc(timelineZoom) + ')</text>'
        );
      }).join('');
      svg.innerHTML = rows || '<text x="12" y="60" font-size="12" fill="var(--text-muted)">Sem dados de timeline.</text>';
    }

    var tbody = root.querySelector('#contas-cal-tbody');
    if (tbody) {
      var cals = state.calibrations || state.calibration_history || [];
      if (!cals.length) {
        tbody.innerHTML = '<tr><td colspan="5" class="p-muted" style="text-align:center;padding:16px">Nenhuma calibração registrada ainda.</td></tr>';
      } else {
        tbody.innerHTML = cals.slice(0, 30).map(function (c) {
          var cid = core.esc(c.id || c.calibration_id || '');
          var dt = core.fmtSpDateTime ? core.fmtSpDateTime(c.created_at || c.ts || '') : (c.created_at || '—');
          var accName = core.accountLabel ? core.accountLabel(state, c.account_id || '') : (c.account_id || '—');
          return (
            '<tr>' +
            '<td>' + core.esc(dt) + '</td>' +
            '<td>' + core.esc(accName) + '</td>' +
            '<td>' + core.esc(c.pool || 'gemini') + '</td>' +
            '<td><strong>' + core.esc(String(c.pct_remaining != null ? c.pct_remaining + '%' : (c.note || '—'))) + '</strong></td>' +
            '<td>' + (cid ? '<button type="button" class="p-btn p-btn-ghost p-btn-xs" data-del-cal="' + cid + '">Remover</button>' : '—') + '</td>' +
            '</tr>'
          );
        }).join('');
      }
    }
  }

  ns.viewsContas = { template: template, bind: bind, render: render };
})();
