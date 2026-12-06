(function () {
  var ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});
  var copy = ns.copy;
  var core = ns.core;

  var periodDays = 7;
  var groupMode = 'grouped';
  var errorsOnly = false;
  var filterModel = '';
  var filterAccount = '';
  var cachedHistory = null;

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
      '      <th>Tarefa / Modelo</th><th>Conta</th><th>Tokens</th><th>Custo</th><th>Status</th><th>Avaliação</th>' +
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
        render(ctx, ctx.state);
      });
    }
    var selModel = root.querySelector('#hist-filter-model');
    if (selModel) {
      selModel.addEventListener('change', function () {
        filterModel = selModel.value || '';
        render(ctx, ctx.state);
      });
    }
    var selAcc = root.querySelector('#hist-filter-account');
    if (selAcc) {
      selAcc.addEventListener('change', function () {
        filterAccount = selAcc.value || '';
        render(ctx, ctx.state);
      });
    }
    var tbody = root.querySelector('#hist-tbody');
    if (tbody) {
      tbody.addEventListener('click', function (e) {
        var btn = e.target.closest('[data-fb-id]');
        if (!btn) return;
        var tid = btn.getAttribute('data-fb-id');
        var val = Number(btn.getAttribute('data-fb-val'));
        if (!tid) return;
        ctx.transport.sendFeedback({ task_id: tid, rating: val }).then(function () {
          if (ctx.showToast) ctx.showToast('Avaliação registrada', 'ok');
          loadData(ctx);
        }).catch(function () {
          if (ctx.showToast) ctx.showToast('Erro ao registrar avaliação', 'err');
        });
      });
    }
  }

  function loadData(ctx) {
    if (!ctx.transport || !ctx.transport.getHistory) {
      render(ctx, ctx.state);
      return Promise.resolve();
    }
    return ctx.transport.getHistory({ days: periodDays }).then(function (res) {
      cachedHistory = res || {};
      render(ctx, ctx.state);
    }).catch(function () {
      render(ctx, ctx.state);
    });
  }

  function renderSparkBars(items, color) {
    if (!items || !items.length) {
      return '<div class="p-muted" style="font-size:12px">Sem dados no período.</div>';
    }
    var max = Math.max.apply(null, items.map(function (x) { return Number(x.val || 0); }).concat([1]));
    var w = 240, h = 56;
    var bw = Math.max(4, Math.floor((w - 8) / items.length) - 2);
    var bars = items.map(function (x, i) {
      var bh = Math.max(2, Math.round((Number(x.val || 0) / max) * (h - 12)));
      var xPos = 4 + i * (bw + 2);
      var yPos = h - bh - 4;
      return '<rect x="' + xPos + '" y="' + yPos + '" width="' + bw + '" height="' + bh + '" rx="2" fill="' + color + '" opacity="0.85"><title>' + core.esc(x.label || '') + ': ' + core.esc(String(x.val || 0)) + '</title></rect>';
    }).join('');
    return '<svg viewBox="0 0 ' + w + ' ' + h + '" style="width:100%;height:56px;display:block">' + bars + '</svg>';
  }

  function render(ctx, globalState) {
    var root = ctx.root;
    var state = globalState || ctx.state || {};
    var hist = cachedHistory || state.history || {};
    var tasks = (hist.tasks || state.recent_tasks || []).slice();

    // Populate filter selects
    var selModel = root.querySelector('#hist-filter-model');
    if (selModel) {
      var models = {};
      tasks.forEach(function (t) { if (t.model) models[t.model] = true; });
      var curM = filterModel;
      selModel.innerHTML = '<option value="">Todos os modelos</option>' + Object.keys(models).sort().map(function (m) {
        return '<option value="' + core.esc(m) + '"' + (m === curM ? ' selected' : '') + '>' + core.esc(core.modelLabel ? core.modelLabel(m) : m) + '</option>';
      }).join('');
    }
    var selAcc = root.querySelector('#hist-filter-account');
    if (selAcc) {
      var accs = {};
      tasks.forEach(function (t) { if (t.account_id || t.account) accs[t.account_id || t.account] = true; });
      var curA = filterAccount;
      selAcc.innerHTML = '<option value="">Todas as contas</option>' + Object.keys(accs).sort().map(function (a) {
        return '<option value="' + core.esc(a) + '"' + (a === curA ? ' selected' : '') + '>' + core.esc(core.accountLabel ? core.accountLabel(state, a) : a) + '</option>';
      }).join('');
    }

    // Filter tasks
    var filtered = tasks.filter(function (t) {
      if (errorsOnly && !t.is_error && t.status !== 'error') return false;
      if (filterModel && t.model !== filterModel) return false;
      if (filterAccount && (t.account_id || t.account) !== filterAccount) return false;
      return true;
    });

    // Charts
    var chartHours = root.querySelector('#hist-chart-hours');
    var chartSavings = root.querySelector('#hist-chart-savings');
    var chartMix = root.querySelector('#hist-chart-mix');
    var daily = hist.daily || [];
    if (chartHours) {
      chartHours.innerHTML = renderSparkBars(daily.map(function (d) { return { label: d.date, val: d.hours || d.active_hours || 0 }; }), 'var(--accent)');
    }
    if (chartSavings) {
      chartSavings.innerHTML = renderSparkBars(daily.map(function (d) { return { label: d.date, val: d.savings_usd || 0 }; }), 'var(--ok)');
    }
    if (chartMix) {
      var mixMap = {};
      filtered.forEach(function (t) {
        var m = t.model || 'outros';
        mixMap[m] = (mixMap[m] || 0) + 1;
      });
      var mixEntries = Object.keys(mixMap).sort(function (a, b) { return mixMap[b] - mixMap[a]; }).slice(0, 4);
      chartMix.innerHTML = mixEntries.length
        ? mixEntries.map(function (m) {
          var pct = Math.round((mixMap[m] / Math.max(1, filtered.length)) * 100);
          return '<div class="p-row-between" style="font-size:12px;margin-bottom:4px"><span>' + core.esc(core.modelLabel ? core.modelLabel(m) : m) + '</span><strong>' + pct + '%</strong></div>';
        }).join('')
        : '<div class="p-muted" style="font-size:12px">Sem tarefas no filtro.</div>';
    }

    var sub = root.querySelector('#hist-table-sub');
    if (sub) {
      sub.textContent = filtered.length + ' tarefa(s) exibida(s) · modo ' + (groupMode === 'grouped' ? 'agrupado' : 'detalhado');
    }

    var tbody = root.querySelector('#hist-tbody');
    if (tbody) {
      if (!filtered.length) {
        tbody.innerHTML = '<tr><td colspan="6" class="p-muted" style="text-align:center;padding:18px">Nenhuma tarefa encontrada para os filtros selecionados.</td></tr>';
      } else {
        tbody.innerHTML = filtered.slice(0, 60).map(function (t) {
          var tid = core.esc(t.task_id || t.id || '');
          var acc = core.accountLabel ? core.accountLabel(state, t.account_id || t.account || '') : (t.account_id || '—');
          var mod = core.modelLabel ? core.modelLabel(t.model || '') : (t.model || '—');
          var tok = core.fmtK ? core.fmtK(t.total_tokens || t.tokens || 0) : String(t.total_tokens || 0);
          var cost = core.fmtMoney ? core.fmtMoney(t.cost_usd || 0) : ('$' + Number(t.cost_usd || 0).toFixed(3));
          var isErr = Boolean(t.is_error || t.status === 'error');
          var statusBadge = isErr ? '<span class="p-badge p-badge-err">Erro</span>' : '<span class="p-badge p-badge-ok">OK</span>';
          var fb = Number(t.feedback || t.rating || 0);
          var fbHtml = tid
            ? '<button type="button" class="p-btn p-btn-ghost p-btn-xs' + (fb > 0 ? ' active' : '') + '" data-fb-id="' + tid + '" data-fb-val="1" title="Bom">👍</button>' +
              '<button type="button" class="p-btn p-btn-ghost p-btn-xs' + (fb < 0 ? ' active' : '') + '" data-fb-id="' + tid + '" data-fb-val="-1" title="Ruim">👎</button>'
            : '—';
          return (
            '<tr>' +
            '<td><div style="font-weight:600">' + core.esc(t.title || t.archetype || 'Tarefa') + '</div><div class="p-muted" style="font-size:11px">' + core.esc(mod) + '</div></td>' +
            '<td>' + core.esc(acc) + '</td>' +
            '<td>' + core.esc(tok) + '</td>' +
            '<td>' + core.esc(cost) + '</td>' +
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
