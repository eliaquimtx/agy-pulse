(function () {
  'use strict';
  var ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});
  var copy = ns.copy;
  var core = ns.core;

  var periodDays = 7;
  var groupMode = 'grouped';
  var errorsOnly = false;
  var filterModel = '';
  var filterAccount = '';
  var cachedExplorer = null;
  var cachedLongTerm = null;

  function _daysToPeriod(d) {
    if (d === 1) return 'today';
    if (d === 7) return '7d';
    if (d === 30) return '30d';
    if (d === 90) return '90d';
    if (d === 180) return '6m';
    if (d === 365) return '12m';
    return 'all';
  }

  function _daysToHorizon(d) {
    if (d === 180) return '6m';
    if (d === 365) return '12m';
    if (d === 0) return 'all';
    return '12m';
  }

  function template() {
    var periods = [
      { d: 1, label: 'Hoje' },
      { d: 7, label: '7d' },
      { d: 30, label: '30d' },
      { d: 90, label: '90d' },
      { d: 180, label: '6m' },
      { d: 365, label: '12m' },
      { d: 0, label: 'Tudo' }
    ];
    return (
      '<section class="p-stack" id="hist-root">' +
      '  <div class="p-card p-row-between" style="flex-wrap:wrap;gap:10px">' +
      '    <div class="p-seg" id="hist-period-bar">' +
      periods.map(function (p) {
        return '<button type="button" class="p-seg-btn' + (p.d === periodDays ? ' active' : '') + '" data-days="' + p.d + '">' + p.label + '</button>';
      }).join('') +
      '    </div>' +
      '    <div class="p-row" style="gap:8px;flex-wrap:wrap">' +
      '      <select class="p-select" id="hist-filter-model" aria-label="Filtrar por modelo"><option value="">Todos os modelos</option></select>' +
      '      <select class="p-select" id="hist-filter-account" aria-label="Filtrar por conta"><option value="">Todas as contas</option></select>' +
      '      <label class="p-chip p-clickable" style="user-select:none"><input type="checkbox" id="hist-errors-only"> Só erros</label>' +
      '      <div class="p-seg" id="hist-group-mode">' +
      '        <button type="button" class="p-seg-btn active" data-mode="grouped">Agrupado</button>' +
      '        <button type="button" class="p-seg-btn" data-mode="detailed">Detalhado</button>' +
      '      </div>' +
      '    </div>' +
      '  </div>' +
      '  <div class="p-grid-3" id="hist-charts">' +
      '    <div class="p-card"><div class="p-card-title">Horas ativas</div><div id="hist-chart-hours" class="p-mt-8"></div></div>' +
      '    <div class="p-card"><div class="p-card-title">Economia acumulada</div><div id="hist-chart-savings" class="p-mt-8"></div></div>' +
      '    <div class="p-card"><div class="p-card-title">Mix de modelos</div><div id="hist-chart-mix" class="p-mt-8"></div></div>' +
      '  </div>' +
      '  <div class="p-card">' +
      '    <div class="p-row-between p-mb-8">' +
      '      <div><div class="p-card-title">Registro de tarefas</div><div class="p-card-sub" id="hist-table-sub">Carregando histórico...</div></div>' +
      '    </div>' +
      '    <div class="p-table-wrap"><table class="p-table"><thead><tr>' +
      '      <th>Tarefa / Modelo</th><th>Conta</th><th>Tokens / Turnos</th><th>Custo</th><th>Status</th><th>Avaliação</th>' +
      '    </tr></thead><tbody id="hist-tbody"></tbody></table></div>' +
      '  </div>' +
      '</section>'
    );
  }

  function bind(ctx) {
    var root = ctx.root;
    var periodBar = root.querySelector('#hist-period-bar');
    if (periodBar) {
      periodBar.addEventListener('click', function (e) {
        var btn = e.target.closest('[data-days]');
        if (!btn) return;
        periodDays = Number(btn.getAttribute('data-days')) || 0;
        periodBar.querySelectorAll('.p-seg-btn').forEach(function (b) {
          b.classList.toggle('active', b === btn);
        });
        loadData(ctx);
      });
    }
    var groupBar = root.querySelector('#hist-group-mode');
    if (groupBar) {
      groupBar.addEventListener('click', function (e) {
        var btn = e.target.closest('[data-mode]');
        if (!btn) return;
        groupMode = btn.getAttribute('data-mode') || 'grouped';
        groupBar.querySelectorAll('.p-seg-btn').forEach(function (b) {
          b.classList.toggle('active', b === btn);
        });
        render(ctx, ctx.state);
      });
    }
    var errChk = root.querySelector('#hist-errors-only');
    if (errChk) {
      errChk.addEventListener('change', function () {
        errorsOnly = Boolean(errChk.checked);
        loadData(ctx);
      });
    }
    var selModel = root.querySelector('#hist-filter-model');
    if (selModel) {
      selModel.addEventListener('change', function () {
        filterModel = selModel.value || '';
        loadData(ctx);
      });
    }
    var selAcc = root.querySelector('#hist-filter-account');
    if (selAcc) {
      selAcc.addEventListener('change', function () {
        filterAccount = selAcc.value || '';
        loadData(ctx);
      });
    }
    var tbody = root.querySelector('#hist-tbody');
    if (tbody) {
      tbody.addEventListener('click', function (e) {
        var btn = e.target.closest('[data-fb-id]');
        if (!btn || !ctx.transport || !ctx.transport.submitTaskFeedback) return;
        var tid = btn.getAttribute('data-fb-id');
        var val = Number(btn.getAttribute('data-fb-val'));
        if (!tid) return;
        ctx.transport.submitTaskFeedback(Number(tid), val).then(function () {
          if (ctx.showToast) ctx.showToast('Avaliação registrada', 'ok');
          loadData(ctx);
        }).catch(function () {
          if (ctx.showToast) ctx.showToast('Erro ao registrar avaliação', 'danger');
        });
      });
    }
  }

  function loadData(ctx) {
    if (!ctx.transport) {
      render(ctx, ctx.state);
      return Promise.resolve();
    }
    var params = {
      period: _daysToPeriod(periodDays),
      limit: 60
    };
    if (filterModel) params.model_id = filterModel;
    if (filterAccount) params.account_id = filterAccount;
    if (errorsOnly) params.only_errors = true;

    var p1 = ctx.transport.queryExplorer ? ctx.transport.queryExplorer(params).catch(function () { return null; }) : Promise.resolve(null);
    var p2 = ctx.transport.queryLongTerm ? ctx.transport.queryLongTerm(_daysToHorizon(periodDays)).catch(function () { return null; }) : Promise.resolve(null);
    return Promise.all([p1, p2]).then(function (results) {
      if (results[0]) cachedExplorer = results[0];
      if (results[1]) cachedLongTerm = results[1];
      render(ctx, ctx.state);
    });
  }

  function renderSparkBars(items, color) {
    if (!items || !items.length) {
      return '<div class="p-muted" style="font-size:12px">Sem dados no período.</div>';
    }
    var max = Math.max.apply(null, items.map(function (x) { return Number(x.val || 0); }).concat([0.01]));
    var w = 240, h = 56;
    var bw = Math.max(8, Math.min(36, Math.floor((w - 8) / items.length) - 4));
    var bars = items.map(function (x, i) {
      var bh = Math.max(3, Math.round((Number(x.val || 0) / max) * (h - 12)));
      var xPos = 4 + i * (bw + 4);
      var yPos = h - bh - 4;
      return '<rect x="' + xPos + '" y="' + yPos + '" width="' + bw + '" height="' + bh + '" rx="3" fill="' + color + '" opacity="0.88"><title>' + core.esc(x.label || '') + ': ' + core.esc(String(Number(x.val || 0).toFixed(2))) + '</title></rect>';
    }).join('');
    return '<svg viewBox="0 0 ' + w + ' ' + h + '" style="width:100%;height:56px;display:block">' + bars + '</svg>';
  }

  function render(ctx, globalState) {
    var root = ctx.root;
    var state = globalState || ctx.state || {};
    var ex = cachedExplorer || {};
    var lt = cachedLongTerm || {};
    var rawRows = Array.isArray(ex.rows) ? ex.rows : Array.isArray(state.latest_chat && state.latest_chat.tasks) ? state.latest_chat.tasks : [];
    var rawGroups = Array.isArray(ex.groups) ? ex.groups : [];
    var items = (groupMode === 'grouped' && rawGroups.length) ? rawGroups : rawRows;

    var selModel = root.querySelector('#hist-filter-model');
    if (selModel) {
      var facetModels = (ex.facets && Array.isArray(ex.facets.models) && ex.facets.models.length)
        ? ex.facets.models
        : Object.keys(rawRows.reduce(function (acc, t) { var m = t.model_id || t.model; if (m) acc[m] = true; return acc; }, {})).sort();
      selModel.innerHTML = '<option value="">Todos os modelos</option>' + facetModels.map(function (m) {
        return '<option value="' + core.esc(m) + '"' + (m === filterModel ? ' selected' : '') + '>' + core.esc(core.modelLabel(m)) + '</option>';
      }).join('');
    }

    var selAcc = root.querySelector('#hist-filter-account');
    if (selAcc) {
      var accList = Array.isArray(state.accounts) ? state.accounts : [];
      selAcc.innerHTML = '<option value="">Todas as contas</option>' + accList.map(function (a) {
        var aid = a.id || a.account_id || '';
        return '<option value="' + core.esc(aid) + '"' + (aid === filterAccount ? ' selected' : '') + '>' + core.esc(a.label || a.name || aid) + '</option>';
      }).join('');
    }

    var months = Array.isArray(lt.months) && lt.months.length ? lt.months : Array.isArray(state.monthly_rollups) ? state.monthly_rollups : [];
    var chartHours = root.querySelector('#hist-chart-hours');
    var chartSavings = root.querySelector('#hist-chart-savings');
    var chartMix = root.querySelector('#hist-chart-mix');
    if (chartHours) {
      var hSeries = months.map(function (m) { return { label: m.month_key || m.month || '', val: m.total_hours || 0 }; });
      chartHours.innerHTML = renderSparkBars(hSeries, 'var(--brand)');
    }
    if (chartSavings) {
      var sSeries = months.map(function (m) { return { label: m.month_key || m.month || '', val: m.total_savings_usd || 0 }; });
      chartSavings.innerHTML = renderSparkBars(sSeries, 'var(--ok)');
    }
    if (chartMix) {
      var mixMap = {};
      rawRows.forEach(function (t) {
        var m = t.model_id || t.model || 'outros';
        mixMap[m] = (mixMap[m] || 0) + 1;
      });
      var mixEntries = Object.keys(mixMap).sort(function (a, b) { return mixMap[b] - mixMap[a]; }).slice(0, 4);
      chartMix.innerHTML = mixEntries.length
        ? mixEntries.map(function (m) {
          var pct = Math.round((mixMap[m] / Math.max(1, rawRows.length)) * 100);
          return '<div class="p-row-between" style="font-size:12px;margin-bottom:4px"><span>' + core.esc(core.modelLabel(m)) + '</span><strong class="tabular">' + pct + '%</strong></div>';
        }).join('')
        : '<div class="p-muted" style="font-size:12px">Sem tarefas no filtro.</div>';
    }

    var sub = root.querySelector('#hist-table-sub');
    if (sub) {
      var sum = ex.summary || {};
      var extra = sum.total_hours ? (' · ' + Number(sum.total_hours).toFixed(1) + 'h · ' + core.fmtUsd(sum.total_usd || 0)) : '';
      sub.textContent = items.length + ' registro(s) exibido(s) · modo ' + (groupMode === 'grouped' ? 'agrupado' : 'detalhado') + extra;
    }

    var tbody = root.querySelector('#hist-tbody');
    if (tbody) {
      if (!items.length) {
        tbody.innerHTML = '<tr><td colspan="6" class="p-muted" style="text-align:center;padding:18px">Nenhuma tarefa encontrada para os filtros selecionados.</td></tr>';
      } else {
        tbody.innerHTML = items.slice(0, 60).map(function (t) {
          var isGroup = Boolean(t.group_key);
          var tid = core.esc(t.id || t.task_id || t.root_task_id || '');
          var acc = core.accountLabel(state, t.account_id || t.account || '');
          var modRaw = t.model_id || t.primary_model_id || t.model || '';
          var mod = core.modelLabel(modRaw);
          var tokNum = Number(t.total_tokens || ((t.input_tokens || 0) + (t.cache_read_tokens || 0) + (t.output_tokens || 0)));
          var tokCell = isGroup && t.task_count ? (t.task_count + ' turnos') : core.fmtK(tokNum);
          var cost = core.fmtUsd(t.total_usd ?? t.usd_equivalent ?? t.cost_usd ?? 0);
          var isErr = Boolean(t.is_error || t.status === 'error' || Number(t.tool_errors || 0) > 0);
          var statusBadge = isErr ? '<span class="p-badge p-badge-err">Atenção</span>' : '<span class="p-badge p-badge-ok">OK</span>';
          var title = t.prompt_title || t.checklist_step_title || t.title || copy.humanizeArchetype(t.task_archetype || t.archetype);
          var fb = Number(t.user_feedback || t.feedback || t.rating || 0);
          var fbHtml = (!isGroup && tid)
            ? '<button type="button" class="p-btn p-btn-ghost p-btn-xs' + (fb > 0 ? ' active' : '') + '" data-fb-id="' + tid + '" data-fb-val="1" title="Bom">👍</button>' +
              '<button type="button" class="p-btn p-btn-ghost p-btn-xs' + (fb < 0 ? ' active' : '') + '" data-fb-id="' + tid + '" data-fb-val="-1" title="Ruim">👎</button>'
            : '—';
          return (
            '<tr>' +
            '<td><div style="font-weight:600">' + core.esc(title) + '</div><div class="p-muted" style="font-size:12px">' + core.esc(mod) + '</div></td>' +
            '<td>' + core.esc(acc) + '</td>' +
            '<td class="tabular">' + core.esc(tokCell) + '</td>' +
            '<td class="tabular">' + core.esc(cost) + '</td>' +
            '<td>' + statusBadge + '</td>' +
            '<td><div class="p-row" style="gap:4px">' + fbHtml + '</div></td>' +
            '</tr>'
          );
        }).join('');
      }
    }
  }

  ns.viewsHistorico = { template: template, bind: bind, render: render, loadData: loadData };
})();
