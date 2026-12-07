(function () {
  'use strict';
  var ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});
  var copy = ns.copy;
  var core = ns.core;

  var periodKey = '30d';
  var groupMode = 'grouped';
  var errorsOnly = false;
  var filterModel = '';
  var filterAccount = '';
  var filterProject = '';
  var filterArchetype = '';
  var searchQuery = '';
  var chartsExpanded = false;
  var expandedGroups = {};
  var expandedSteps = {};
  var expandedTasks = {};
  var cachedExplorer = null;
  var cachedLongTerm = null;

  function _periodToHorizon(p) {
    if (p === '6m') return '6m';
    if (p === 'all') return 'all';
    return '12m';
  }

  function _bucketKey(isoStr, pKey) {
    var s = String(isoStr || '');
    if (!s) return '';
    if (pKey === 'today') return s.slice(11, 13) ? (s.slice(11, 13) + 'h') : 'hoje';
    if (pKey === '6m' || pKey === '12m') return s.slice(0, 7);
    return s.slice(5, 10);
  }

  function _fbButtonHtml(attrs, val, currentRating, source) {
    var active = Number(currentRating) === val;
    var isUp = val > 0;
    var bg = active ? (isUp ? 'var(--ok)' : 'var(--danger)') : 'transparent';
    var fg = active ? '#fff' : 'var(--ink-3)';
    var bd = active ? (isUp ? 'var(--ok)' : 'var(--danger)') : 'var(--line)';
    var title = isUp
      ? (active ? 'Marcada como útil (' + (source || 'salvo') + ')' : 'Marcar como útil')
      : (active ? 'Marcada como ruim (' + (source || 'salvo') + ')' : 'Marcar como ruim / ajuste');
    var icon = (ns.icons && ns.icons.svg(isUp ? 'thumbs-up' : 'thumbs-down', { size: 12 })) || (isUp ? '+1' : '-1');
    return (
      '<button type="button" class="p-btn p-btn-ghost" ' + attrs +
      ' data-fb-val="' + val + '" aria-pressed="' + (active ? 'true' : 'false') + '" aria-label="' + core.esc(title) + '" title="' + core.esc(title) + '"' +
      ' style="padding:3px 6px;min-height:24px;line-height:1;border:1px solid ' + bd + ';background:' + bg + ';color:' + fg + ';border-radius:6px">' +
      icon +
      '</button>'
    );
  }

  function _quotaCellHtml(qPct, usd, pool, usdPer1Pct) {
    var poolLbl = pool === 'claude_gpt' ? 'Claude/GPT' : 'Gemini';
    var rateTip = usdPer1Pct > 0
      ? ('Pool ' + poolLbl + ' · ~$' + Number(usdPer1Pct).toFixed(2) + ' por 1% da cota 5h')
      : ('Pool ' + poolLbl);
    return (
      '<span title="' + core.esc(rateTip) + '">' +
      '<strong style="color:' + (qPct >= 5 ? 'var(--warn)' : 'var(--ink)') + '">' +
      (qPct > 0 ? ('-' + qPct.toFixed(1) + '%') : core.fmtUsd(usd)) +
      '</strong>' +
      (qPct > 0 ? (' <span class="p-subtle">· ' + core.fmtUsd(usd) + '</span>') : '') +
      '</span>'
    );
  }

  function template() {
    var periods = [
      { k: 'today', label: 'Hoje' },
      { k: '7d', label: '7d' },
      { k: '30d', label: '30d' },
      { k: '6m', label: '6m' },
      { k: '12m', label: '12m' }
    ];
    return (
      '<section class="p-panel p-stack-lg" id="hist-root" data-module-id="historico_evolution">' +
      '  <div class="p-panel-head">' +
      '    <div>' +
      '      <h2 class="p-panel-title">Histórico e evolução</h2>' +
      '      <p class="p-section-sub">Tendência de consumo, economia e lista hierárquica de tarefas no mesmo lugar.</p>' +
      '    </div>' +
      '    <div class="p-row-actions" style="flex-wrap:wrap">' +
      '      <div class="p-seg" id="hist-period-bar" role="group" aria-label="Período do histórico">' +
      periods.map(function (p) {
        return '<button type="button" class="p-seg-btn' + (p.k === periodKey ? ' active is-active' : '') + '" data-period="' + p.k + '">' + p.label + '</button>';
      }).join('') +
      '      </div>' +
      '      <button type="button" class="p-btn" id="hist-toggle-charts-btn" aria-expanded="false">Expandir gráficos</button>' +
      '    </div>' +
      '  </div>' +
      '  <div class="p-grid-3" id="hist-charts">' +
      '    <div class="p-sub p-stack-sm" data-tip="hist_chart_hours" tabindex="0">' +
      '      <div class="p-row-between" style="font-size:12px"><span class="p-muted p-tip-lbl">Cota 5h e horas ativas<span class="p-tip-i" aria-hidden="true">i</span></span><strong id="hist-hours-total" class="tabular">—</strong></div>' +
      '      <div id="hist-chart-hours"></div>' +
      '    </div>' +
      '    <div class="p-sub p-stack-sm" data-tip="hist_chart_savings" tabindex="0">' +
      '      <div class="p-row-between" style="font-size:12px"><span class="p-muted p-tip-lbl">Economia acumulada<span class="p-tip-i" aria-hidden="true">i</span></span><strong id="hist-savings-total" class="tabular p-tone-ok">—</strong></div>' +
      '      <div id="hist-chart-savings"></div>' +
      '    </div>' +
      '    <div class="p-sub p-stack-sm" data-tip="hist_chart_mix" tabindex="0">' +
      '      <div class="p-row-between" style="font-size:12px"><span class="p-muted p-tip-lbl">Mix de modelos e 1ª tentativa<span class="p-tip-i" aria-hidden="true">i</span></span><strong id="hist-mix-total" class="tabular">—</strong></div>' +
      '      <div id="hist-chart-mix"></div>' +
      '    </div>' +
      '  </div>' +
      '  <div id="hist-charts-expanded" class="p-grid-2" hidden>' +
      '    <div class="p-sub p-stack-sm">' +
      '      <div class="p-row-between" style="font-size:12px"><strong>Cota consumida por modelo</strong><span class="p-subtle" id="hist-exp-model-sub">Top 6 no período</span></div>' +
      '      <div id="hist-chart-by-model"></div>' +
      '    </div>' +
      '    <div class="p-sub p-stack-sm">' +
      '      <div class="p-row-between" style="font-size:12px"><strong>Cota consumida por projeto</strong><span class="p-subtle" id="hist-exp-proj-sub">Top 6 no período</span></div>' +
      '      <div id="hist-chart-by-project"></div>' +
      '    </div>' +
      '    <div class="p-sub p-stack-sm">' +
      '      <div class="p-row-between" style="font-size:12px"><strong>Distribuição por tipo de tarefa</strong><span class="p-subtle">Arquétipos e retrabalho</span></div>' +
      '      <div id="hist-chart-by-arch"></div>' +
      '    </div>' +
      '    <div class="p-sub p-stack-sm">' +
      '      <div class="p-row-between" style="font-size:12px"><strong>Acerto de 1ª × Retrabalho</strong><span class="p-subtle" id="hist-exp-fp-sub">Evolução no período</span></div>' +
      '      <div id="hist-chart-fp-trend"></div>' +
      '    </div>' +
      '  </div>' +
      '  <div id="hist-adj-insights-wrap" hidden>' +
      '    <details class="p-sub" id="hist-adj-details" style="padding:10px 12px">' +
      '      <summary class="p-row-between" style="cursor:pointer;user-select:none;font-size:12.5px;list-style:none">' +
      '        <span class="p-row" style="gap:8px"><strong class="p-tip-lbl" data-tip="hist_adj_patterns" tabindex="0">Ajustes e erros mais comuns<span class="p-tip-i" aria-hidden="true">i</span></strong><span class="p-subtle" id="hist-adj-summary-text"></span></span>' +
      '        <span class="p-row" id="hist-adj-cause-pills" style="gap:6px;flex-wrap:wrap"></span>' +
      '      </summary>' +
      '      <div id="hist-adj-body" class="p-stack-sm" style="margin-top:10px;padding-top:10px;border-top:1px solid var(--line)"></div>' +
      '    </details>' +
      '  </div>' +
      '  <div class="p-grid-6">' +
      '    <select class="p-select" id="hist-filter-account" aria-label="Filtrar por conta"><option value="">Todas as contas</option></select>' +
      '    <select class="p-select" id="hist-filter-project" aria-label="Filtrar por projeto"><option value="">Todos os projetos</option></select>' +
      '    <select class="p-select" id="hist-filter-model" aria-label="Filtrar por modelo"><option value="">Todos os modelos</option></select>' +
      '    <select class="p-select" id="hist-filter-archetype" aria-label="Filtrar por tipo"><option value="">Todos os tipos</option></select>' +
      '    <input class="p-input p-col-span-2" id="hist-search" type="search" placeholder="Buscar tarefa, chat ou etapa…" aria-label="Buscar tarefa" />' +
      '  </div>' +
      '  <div class="p-row-between">' +
      '    <label class="p-row p-clickable" style="font-size:12px;color:var(--ink-2)">' +
      '      <input type="checkbox" id="hist-errors-only"> Mostrar apenas tarefas com retrabalho ou erro' +
      '    </label>' +
      '    <div class="p-seg" id="hist-group-mode" role="group" aria-label="Formato da lista">' +
      '      <button type="button" class="p-seg-btn active is-active" data-mode="grouped">Agrupado por tarefa</button>' +
      '      <button type="button" class="p-seg-btn" data-mode="detailed">Lista detalhada</button>' +
      '    </div>' +
      '  </div>' +
      '  <div class="p-table-wrap">' +
      '    <table class="p-table">' +
      '      <thead><tr><th>Data</th><th>Projeto / Chat</th><th>Tarefa</th>' + core.thTip('Modelo', 'th_model') + core.thTip('Cota 5h / $', 'th_hist_cost') + core.thTip('Resultado', 'th_hist_result') + '</tr></thead>' +
      '      <tbody id="hist-tbody" class="tabular"></tbody>' +
      '    </table>' +
      '  </div>' +
      '  <div id="hist-table-sub" class="p-subtle" style="font-size:12px"></div>' +
      '</section>'
    );
  }

  function bind(ctx) {
    var root = ctx.root;
    var periodBar = root.querySelector('#hist-period-bar');
    if (periodBar) {
      periodBar.addEventListener('click', function (e) {
        var btn = e.target.closest('[data-period]');
        if (!btn) return;
        periodKey = btn.getAttribute('data-period') || '30d';
        periodBar.querySelectorAll('.p-seg-btn').forEach(function (b) {
          var act = b === btn;
          b.classList.toggle('active', act);
          b.classList.toggle('is-active', act);
        });
        loadData(ctx);
      });
    }
    var toggleChartsBtn = root.querySelector('#hist-toggle-charts-btn');
    if (toggleChartsBtn) {
      toggleChartsBtn.addEventListener('click', function () {
        chartsExpanded = !chartsExpanded;
        toggleChartsBtn.setAttribute('aria-expanded', chartsExpanded ? 'true' : 'false');
        toggleChartsBtn.textContent = chartsExpanded ? 'Recolher gráficos' : 'Expandir gráficos';
        var exp = root.querySelector('#hist-charts-expanded');
        if (exp) exp.hidden = !chartsExpanded;
        if (chartsExpanded) render(ctx, ctx.state);
      });
    }
    var groupBar = root.querySelector('#hist-group-mode');
    if (groupBar) {
      groupBar.addEventListener('click', function (e) {
        var btn = e.target.closest('[data-mode]');
        if (!btn) return;
        groupMode = btn.getAttribute('data-mode') || 'grouped';
        groupBar.querySelectorAll('.p-seg-btn').forEach(function (b) {
          var act = b === btn;
          b.classList.toggle('active', act);
          b.classList.toggle('is-active', act);
        });
        render(ctx, ctx.state);
      });
    }
    var bindChange = function (id, setter, reload) {
      var el = root.querySelector('#' + id);
      if (el) {
        el.addEventListener(el.type === 'search' ? 'input' : 'change', function () {
          setter(el.type === 'checkbox' ? Boolean(el.checked) : (el.value || ''));
          if (reload) loadData(ctx);
          else render(ctx, ctx.state);
        });
      }
    };
    bindChange('hist-errors-only', function (v) { errorsOnly = v; }, true);
    bindChange('hist-filter-model', function (v) { filterModel = v; }, true);
    bindChange('hist-filter-account', function (v) { filterAccount = v; }, true);
    bindChange('hist-filter-project', function (v) { filterProject = v; }, true);
    bindChange('hist-filter-archetype', function (v) { filterArchetype = v; }, true);
    bindChange('hist-search', function (v) { searchQuery = v.trim().toLowerCase(); }, false);

    var tbody = root.querySelector('#hist-tbody');
    if (tbody) {
      tbody.addEventListener('click', function (e) {
        // 1) Feedback buttons (prompt / checklist / task)
        var fbBtn = e.target.closest('[data-fb-scope]');
        if (fbBtn && ctx.transport && ctx.transport.submitTaskFeedback) {
          e.stopPropagation();
          var scope = fbBtn.getAttribute('data-fb-scope') || 'task';
          var val = Number(fbBtn.getAttribute('data-fb-val') || 0);
          var payload = { scope_level: scope, rating: val };
          if (scope === 'prompt') {
            payload.conversation_id = fbBtn.getAttribute('data-fb-conv') || '';
            payload.root_task_seq = Number(fbBtn.getAttribute('data-fb-rseq') || 0);
            if (!payload.conversation_id) return;
          } else if (scope === 'checklist') {
            payload.checklist_step_id = Number(fbBtn.getAttribute('data-fb-step') || 0);
            if (!payload.checklist_step_id) return;
          } else {
            payload.task_id = Number(fbBtn.getAttribute('data-fb-id') || 0);
            if (!payload.task_id) return;
          }
          // Immediate visual fill on the clicked pair
          var wrap = fbBtn.parentElement;
          if (wrap) {
            wrap.querySelectorAll('[data-fb-scope]').forEach(function (b) {
              var isMe = b === fbBtn;
              var bVal = Number(b.getAttribute('data-fb-val') || 0);
              b.setAttribute('aria-pressed', isMe ? 'true' : 'false');
              b.style.background = isMe ? (bVal > 0 ? 'var(--ok)' : 'var(--danger)') : 'transparent';
              b.style.color = isMe ? '#fff' : 'var(--ink-3)';
              b.style.borderColor = isMe ? (bVal > 0 ? 'var(--ok)' : 'var(--danger)') : 'var(--line)';
            });
          }
          ctx.transport.submitTaskFeedback(payload).then(function () {
            if (ctx.showToast) {
              ctx.showToast({
                title: val > 0 ? 'Avaliação positiva salva' : 'Marcada para melhoria',
                body: 'Feedback registrado e incorporado nas recomendações de modelo.',
                tone: val > 0 ? 'ok' : 'warn'
              });
            }
            loadData(ctx);
          }).catch(function () {
            if (ctx.showToast) {
              ctx.showToast({
                title: 'Erro ao registrar avaliação',
                body: 'Tente novamente em alguns instantes.',
                tone: 'danger'
              });
            }
          });
          return;
        }

        // 2) Step expand toggle inside an expanded group
        var stepToggle = e.target.closest('[data-toggle-step]');
        if (stepToggle) {
          e.stopPropagation();
          var sk = stepToggle.getAttribute('data-toggle-step');
          if (sk) {
            expandedSteps[sk] = !expandedSteps[sk];
            render(ctx, ctx.state);
          }
          return;
        }

        // 3) Group expand toggle (chevron button or row click)
        var grpToggle = e.target.closest('[data-toggle-group]');
        if (grpToggle) {
          var gk = grpToggle.getAttribute('data-toggle-group');
          if (gk) {
            expandedGroups[gk] = !expandedGroups[gk];
            render(ctx, ctx.state);
          }
          return;
        }

        // 4) Detailed task row expand toggle
        var taskToggle = e.target.closest('[data-toggle-task]');
        if (taskToggle) {
          var tk = taskToggle.getAttribute('data-toggle-task');
          if (tk) {
            expandedTasks[tk] = !expandedTasks[tk];
            render(ctx, ctx.state);
          }
        }
      });
    }
  }

  function loadData(ctx) {
    if (!ctx.transport) {
      render(ctx, ctx.state);
      return Promise.resolve();
    }
    var params = { period: periodKey, limit: 120 };
    if (filterModel) params.model_id = filterModel;
    if (filterAccount) params.account_id = filterAccount;
    if (filterProject) params.project_name = filterProject;
    if (filterArchetype) params.task_archetype = filterArchetype;
    if (errorsOnly) params.errors_only = true;

    var p1 = ctx.transport.queryExplorer ? ctx.transport.queryExplorer(params).catch(function () { return null; }) : Promise.resolve(null);
    var p2 = ctx.transport.queryLongTerm ? ctx.transport.queryLongTerm(_periodToHorizon(periodKey)).catch(function () { return null; }) : Promise.resolve(null);
    return Promise.all([p1, p2]).then(function (results) {
      if (results[0]) cachedExplorer = results[0];
      if (results[1]) cachedLongTerm = results[1];
      render(ctx, ctx.state);
    });
  }

  function _renderBarsSvg(items, unit) {
    if (!items || !items.length) return '<div class="p-subtle" style="font-size:12px">Sem dados no período.</div>';
    var max = Math.max.apply(null, items.map(function (x) { return Number(x.val || 0); }).concat([0.01]));
    var w = 260, h = 82, plotH = 56;
    var n = items.length;
    var bw = Math.max(10, Math.min(28, Math.floor((w - 16) / n) - 4));
    var totalW = bw * n + Math.max(0, n - 1) * 4;
    var startX = Math.max(8, Math.floor((w - totalW) / 2));
    var step = n > 1 ? Math.floor((w - 16 - bw) / (n - 1)) : 0;
    var labelEvery = n > 7 ? Math.ceil(n / 5) : 1;
    var bars = items.map(function (x, i) {
      var val = Number(x.val || 0);
      var bh = Math.max(4, Math.round((val / max) * (plotH - 6)));
      var xp = n === 1 ? Math.floor((w - bw) / 2) : (8 + i * step);
      var yp = plotH - bh + 6;
      var op = (0.55 + (0.45 * (i + 1)) / Math.max(1, n)).toFixed(2);
      var lbl = (i === 0 || i === n - 1 || i % labelEvery === 0)
        ? '<text x="' + (xp + bw / 2) + '" y="' + (h - 4) + '" text-anchor="middle" font-size="9" fill="var(--ink-3)">' + core.esc(String(x.short || x.label).slice(0, 6)) + '</text>'
        : '';
      var tip = core.esc(x.label) + ': ' + val.toFixed(1) + (unit || '') + (x.extra ? (' (' + core.esc(x.extra) + ')') : '');
      return '<rect x="' + xp + '" y="' + yp + '" width="' + bw + '" height="' + bh + '" rx="4" fill="var(--brand)" opacity="' + op + '"><title>' + tip + '</title></rect>' + lbl;
    }).join('');
    return '<svg viewBox="0 0 ' + w + ' ' + h + '" style="width:100%;height:82px;display:block">' + bars + '</svg>';
  }

  function _renderLineSvg(items, unit) {
    if (!items || !items.length) return '<div class="p-subtle" style="font-size:12px">Sem economia registrada no período.</div>';
    var pts = items.length === 1 ? [{ label: 'Início', short: '', val: 0 }, items[0]] : items;
    var max = Math.max.apply(null, pts.map(function (x) { return Number(x.val || 0); }).concat([0.01]));
    var w = 260, h = 82, plotH = 56;
    var coords = pts.map(function (x, i) {
      var px = Math.round(12 + (i / Math.max(1, pts.length - 1)) * (w - 24));
      var py = Math.round((plotH + 4) - (Number(x.val || 0) / max) * (plotH - 10));
      return { x: px, y: py, item: x };
    });
    var poly = coords.map(function (c) { return c.x + ',' + c.y; }).join(' ');
    var area = coords[0].x + ',' + (plotH + 4) + ' ' + poly + ' ' + coords[coords.length - 1].x + ',' + (plotH + 4);
    var dots = coords.map(function (c) {
      var tip = core.esc(c.item.label) + ': ' + Number(c.item.val || 0).toFixed(1) + (unit || '');
      return '<circle cx="' + c.x + '" cy="' + c.y + '" r="3.5" fill="var(--ok)"><title>' + tip + '</title></circle>';
    }).join('');
    var firstLbl = core.esc(String(pts[0].short || pts[0].label || '').slice(0, 8));
    var lastLbl = core.esc(String(pts[pts.length - 1].short || pts[pts.length - 1].label || '').slice(0, 8));
    return (
      '<svg viewBox="0 0 ' + w + ' ' + h + '" style="width:100%;height:82px;display:block">' +
      '  <polygon fill="var(--ok)" opacity="0.14" points="' + area + '" />' +
      '  <polyline fill="none" stroke="var(--ok)" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" points="' + poly + '" />' +
      dots +
      '  <text x="12" y="' + (h - 4) + '" font-size="9" fill="var(--ink-3)">' + firstLbl + '</text>' +
      '  <text x="' + (w - 12) + '" y="' + (h - 4) + '" text-anchor="end" font-size="9" fill="var(--ink-3)">' + lastLbl + '</text>' +
      '</svg>'
    );
  }

  function _renderHorizontalBars(entries, colorVar) {
    if (!entries || !entries.length) {
      return '<div class="p-subtle" style="font-size:12px">Sem dados suficientes neste período.</div>';
    }
    var maxVal = Math.max.apply(null, entries.map(function (e) { return Number(e.val || 0); }).concat([0.01]));
    return '<div class="p-stack-sm">' + entries.map(function (e) {
      var pct = Math.max(3, Math.round((Number(e.val || 0) / maxVal) * 100));
      return (
        '<div class="p-stack-xs" style="gap:3px">' +
        '  <div class="p-row-between" style="font-size:12px">' +
        '    <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:58%" title="' + core.esc(e.label) + '">' + core.esc(e.label) + '</span>' +
        '    <span class="tabular p-subtle">' + e.rightHtml + '</span>' +
        '  </div>' +
        '  <div style="height:7px;border-radius:999px;background:var(--surface-2);overflow:hidden">' +
        '    <div style="height:100%;width:' + pct + '%;background:' + (e.color || colorVar || 'var(--brand)') + ';border-radius:999px"></div>' +
        '  </div>' +
        '</div>'
      );
    }).join('') + '</div>';
  }

  function _renderStackedFpSvg(buckets) {
    if (!buckets || !buckets.length) {
      return '<div class="p-subtle" style="font-size:12px">Sem dados no período.</div>';
    }
    var maxTot = Math.max.apply(null, buckets.map(function (b) { return (b.ok || 0) + (b.err || 0); }).concat([1]));
    var w = 320, h = 104, plotH = 74;
    var n = buckets.length;
    var bw = Math.max(12, Math.min(30, Math.floor((w - 20) / n) - 5));
    var step = n > 1 ? Math.floor((w - 20 - bw) / (n - 1)) : 0;
    var labelEvery = n > 7 ? Math.ceil(n / 5) : 1;
    var cols = buckets.map(function (b, i) {
      var ok = Number(b.ok || 0);
      var err = Number(b.err || 0);
      var tot = ok + err;
      var totH = Math.max(4, Math.round((tot / maxTot) * (plotH - 6)));
      var errH = err > 0 ? Math.max(3, Math.round((err / Math.max(1, tot)) * totH)) : 0;
      var okH = Math.max(0, totH - errH);
      var xp = n === 1 ? Math.floor((w - bw) / 2) : (10 + i * step);
      var yOk = plotH - okH + 6;
      var yErr = yOk - errH;
      var fpPct = tot > 0 ? Math.round((ok / tot) * 100) : 100;
      var tip = core.esc(b.label) + ': ' + ok + ' de 1ª, ' + err + ' com ajuste (' + fpPct + '% ok)';
      var lbl = (i === 0 || i === n - 1 || i % labelEvery === 0)
        ? '<text x="' + (xp + bw / 2) + '" y="' + (h - 4) + '" text-anchor="middle" font-size="9" fill="var(--ink-3)">' + core.esc(String(b.short || b.label).slice(0, 6)) + '</text>'
        : '';
      return (
        '<g><title>' + tip + '</title>' +
        (okH > 0 ? '<rect x="' + xp + '" y="' + yOk + '" width="' + bw + '" height="' + okH + '" rx="3" fill="var(--ok)" opacity="0.85" />' : '') +
        (errH > 0 ? '<rect x="' + xp + '" y="' + yErr + '" width="' + bw + '" height="' + errH + '" rx="3" fill="var(--warn)" opacity="0.9" />' : '') +
        lbl + '</g>'
      );
    }).join('');
    return (
      '<svg viewBox="0 0 ' + w + ' ' + h + '" style="width:100%;height:104px;display:block">' + cols + '</svg>' +
      '<div class="p-row p-subtle" style="gap:12px;font-size:11.5px">' +
      '  <span><span style="color:var(--ok)">●</span> 1ª tentativa</span>' +
      '  <span><span style="color:var(--warn)">●</span> Com ajuste / erro</span>' +
      '</div>'
    );
  }

  function _renderExpandedCharts(root, rawRows) {
    var byModelEl = root.querySelector('#hist-chart-by-model');
    var byProjEl = root.querySelector('#hist-chart-by-project');
    var byArchEl = root.querySelector('#hist-chart-by-arch');
    var fpTrendEl = root.querySelector('#hist-chart-fp-trend');
    if (!byModelEl && !byProjEl && !byArchEl && !fpTrendEl) return;

    var mMap = {}, pMap = {}, aMap = {}, tMap = {};
    rawRows.forEach(function (r) {
      var q = Number(r.quota_pct_5h || 0);
      var u = Number(r.total_usd || r.usd_equivalent || 0);
      var isErr = Boolean(Number(r.tool_error_count || 0) > 0 || Number(r.user_correction_flag || 0) > 0);

      var mid = String(r.model_id || 'desconhecido');
      if (!mMap[mid]) mMap[mid] = { q: 0, u: 0, n: 0, ok: 0 };
      mMap[mid].q += q; mMap[mid].u += u; mMap[mid].n++; if (!isErr) mMap[mid].ok++;

      var proj = String(r.repo_name || r.project_name || 'Sem projeto');
      if (!pMap[proj]) pMap[proj] = { q: 0, u: 0, n: 0 };
      pMap[proj].q += q; pMap[proj].u += u; pMap[proj].n++;

      var arch = String(r.task_archetype || 'code_edit');
      if (!aMap[arch]) aMap[arch] = { q: 0, u: 0, n: 0, err: 0 };
      aMap[arch].q += q; aMap[arch].u += u; aMap[arch].n++; if (isErr) aMap[arch].err++;

      var bk = _bucketKey(r.started_at || r.ended_at, periodKey) || 'hoje';
      if (!tMap[bk]) tMap[bk] = { ok: 0, err: 0 };
      if (isErr) tMap[bk].err++; else tMap[bk].ok++;
    });

    if (byModelEl) {
      var mList = Object.keys(mMap).map(function (k) {
        var v = mMap[k];
        var fp = v.n ? Math.round((v.ok / v.n) * 100) : 100;
        return {
          label: core.modelLabel(k),
          val: v.q > 0 ? v.q : v.u,
          rightHtml: '<strong>' + (v.q > 0 ? core.fmtQuota(v.q) : core.fmtUsd(v.u)) + '</strong> · ' + v.n + ' tar · ' + fp + '% ok'
        };
      }).sort(function (a, b) { return b.val - a.val; }).slice(0, 6);
      byModelEl.innerHTML = _renderHorizontalBars(mList, 'var(--brand)');
    }

    if (byProjEl) {
      var pList = Object.keys(pMap).map(function (k) {
        var v = pMap[k];
        return {
          label: k,
          val: v.q > 0 ? v.q : v.u,
          rightHtml: '<strong>' + (v.q > 0 ? core.fmtQuota(v.q) : core.fmtUsd(v.u)) + '</strong> · ' + core.fmtUsd(v.u) + ' · ' + v.n + ' tar'
        };
      }).sort(function (a, b) { return b.val - a.val; }).slice(0, 6);
      byProjEl.innerHTML = _renderHorizontalBars(pList, 'var(--pred)');
    }

    if (byArchEl) {
      var aList = Object.keys(aMap).map(function (k) {
        var v = aMap[k];
        var errPct = v.n ? Math.round((v.err / v.n) * 100) : 0;
        return {
          label: copy.humanizeArchetype(k),
          val: v.n,
          color: errPct >= 30 ? 'var(--warn)' : 'var(--ok)',
          rightHtml: '<strong>' + v.n + ' tar</strong> · ' + (v.q > 0 ? core.fmtQuota(v.q) : core.fmtUsd(v.u)) + (errPct > 0 ? (' · ' + errPct + '% ajuste') : '')
        };
      }).sort(function (a, b) { return b.val - a.val; }).slice(0, 6);
      byArchEl.innerHTML = _renderHorizontalBars(aList, 'var(--ok)');
    }

    if (fpTrendEl) {
      var keys = Object.keys(tMap).sort().slice(-10);
      var buckets = keys.map(function (k) { return { label: k, short: k, ok: tMap[k].ok, err: tMap[k].err }; });
      fpTrendEl.innerHTML = _renderStackedFpSvg(buckets);
    }
  }

  function _causePillClass(cause) {
    if (cause === 'instruction') return 'p-pill p-pill-pred';
    if (cause === 'infra') return 'p-pill p-pill-neutral';
    if (cause === 'environment') return 'p-pill p-pill-brand';
    return 'p-pill p-pill-warn';
  }

  function _renderTaskAdjustmentsHtml(adjs) {
    if (!Array.isArray(adjs) || !adjs.length) return '';
    return (
      '<div class="p-stack-xs" style="margin-top:8px;padding:8px 10px;border-radius:8px;background:var(--surface-2);border:1px solid var(--line)">' +
      '  <div class="p-subtle" style="font-size:11.5px;font-weight:600">O que causou o ajuste</div>' +
      adjs.map(function (a) {
        var cnt = Number(a.count || 1);
        var toolPart = a.tool ? (' · <span class="p-subtle">' + core.esc(a.tool) + '</span>') : '';
        var hintPart = a.hint ? ('<div class="p-subtle" style="font-size:11.5px;margin-top:2px;word-break:break-word">' + core.esc(a.hint) + '</div>') : '';
        var tipPart = a.tip ? ('<div class="p-muted" style="font-size:11px;margin-top:2px">Dica: ' + core.esc(a.tip) + '</div>') : '';
        return (
          '<div style="padding:5px 0;border-top:1px solid var(--line)">' +
          '  <div class="p-row-between" style="gap:8px;flex-wrap:wrap;font-size:12px">' +
          '    <span><strong>' + core.esc(a.label || a.type || 'Ajuste') + '</strong>' + (cnt > 1 ? (' <span class="p-subtle">×' + cnt + '</span>') : '') + toolPart + '</span>' +
          '    <span class="' + _causePillClass(a.cause) + '" style="font-size:11px">' + core.esc(a.cause_label || 'Modelo') + '</span>' +
          '  </div>' +
          hintPart + tipPart +
          '</div>'
        );
      }).join('') +
      '</div>'
    );
  }

  function _renderAdjustmentInsightsPanel(root, insights) {
    var wrap = root.querySelector('#hist-adj-insights-wrap');
    if (!wrap) return;
    var ins = insights || {};
    var topTypes = Array.isArray(ins.top_types) ? ins.top_types : [];
    var byCause = Array.isArray(ins.by_cause) ? ins.by_cause : [];
    var totalTasks = Number(ins.total_adjusted_tasks || 0);
    var totalOcc = Number(ins.total_occurrences || 0);
    if (!topTypes.length || totalTasks <= 0) {
      wrap.hidden = true;
      return;
    }
    wrap.hidden = false;
    var sumEl = root.querySelector('#hist-adj-summary-text');
    if (sumEl) {
      sumEl.textContent = totalTasks + ' tarefa(s) com ajuste · ' + totalOcc + ' ocorrência(s) — clique para ver causas e dicas';
    }
    var pillsEl = root.querySelector('#hist-adj-cause-pills');
    if (pillsEl) {
      pillsEl.innerHTML = byCause.map(function (c) {
        return '<span class="' + _causePillClass(c.cause) + '" style="font-size:11px">' + core.esc(c.label) + ': ' + Math.round(Number(c.pct || 0)) + '%</span>';
      }).join('');
    }
    var bodyEl = root.querySelector('#hist-adj-body');
    if (bodyEl) {
      var maxCnt = Math.max.apply(null, topTypes.map(function (x) { return Number(x.count || 0); }).concat([1]));
      bodyEl.innerHTML = topTypes.map(function (it) {
        var cnt = Number(it.count || 0);
        var pctBar = Math.max(4, Math.round((cnt / maxCnt) * 100));
        var barColor = it.cause === 'instruction' ? 'var(--pred)' : (it.cause === 'infra' ? 'var(--ink-3)' : (it.cause === 'environment' ? 'var(--brand)' : 'var(--warn)'));
        var hints = Array.isArray(it.sample_hints) && it.sample_hints.length
          ? '<div class="p-subtle" style="font-size:11px;margin-top:2px">Ex.: ' + core.esc(it.sample_hints[0]) + '</div>'
          : '';
        return (
          '<div class="p-stack-xs" style="padding:6px 8px;border-radius:6px;background:var(--surface-1)">' +
          '  <div class="p-row-between" style="gap:8px;flex-wrap:wrap;font-size:12px">' +
          '    <span class="p-row" style="gap:6px;flex-wrap:wrap"><strong>' + core.esc(it.label) + '</strong><span class="' + _causePillClass(it.cause) + '" style="font-size:10.5px">' + core.esc(it.cause_label) + '</span></span>' +
          '    <span class="tabular p-muted"><strong>' + cnt + 'x</strong> · ' + Number(it.tasks_affected || 0) + ' tarefa(s) (' + Number(it.pct_of_adjusted || 0).toFixed(0) + '%)</span>' +
          '  </div>' +
          '  <div style="height:5px;border-radius:999px;background:var(--surface-2);overflow:hidden"><div style="height:100%;width:' + pctBar + '%;background:' + barColor + ';border-radius:999px"></div></div>' +
          '  <div class="p-muted" style="font-size:11.5px">' + core.esc(it.tip || '') + '</div>' +
          hints +
          '</div>'
        );
      }).join('');
    }
  }

  function _renderGroupDetailHtml(g) {
    var steps = Array.isArray(g.checklist_steps) ? g.checklist_steps : [];
    var unassigned = Array.isArray(g.unassigned_tasks) ? g.unassigned_tasks : [];
    var archs = Array.isArray(g.archetypes) && g.archetypes.length
      ? g.archetypes.map(function (a) { return '<span class="p-pill p-pill-neutral">' + core.esc(copy.humanizeArchetype(a)) + '</span>'; }).join(' ')
      : '';
    var qWk = Number(g.quota_pct_weekly || 0);
    var metaHtml =
      '<div class="p-row-between" style="flex-wrap:wrap;gap:8px;padding-bottom:8px;border-bottom:1px solid var(--line)">' +
      '  <div class="p-row" style="gap:6px;flex-wrap:wrap">' +
      '    <span class="p-subtle" style="font-size:11.5px">Arquétipos:</span>' + (archs || '<span class="p-subtle">—</span>') +
      '  </div>' +
      '  <div class="p-subtle tabular" style="font-size:11.5px">' +
      g.task_count + ' turno(s)' +
      (steps.length ? (' · ' + steps.length + ' etapa(s) do checklist') : '') +
      (qWk > 0 ? (' · Semanal: -' + qWk.toFixed(1) + '%') : '') +
      '  </div>' +
      '</div>';

    var stepsHtml = '';
    if (steps.length) {
      stepsHtml = '<div class="p-stack-xs" style="margin-top:8px"><div class="p-subtle" style="font-size:11.5px;font-weight:600">Etapas do checklist</div>' +
        steps.map(function (st) {
          var sKey = String(g.group_key) + ':s:' + String(st.checklist_step_id);
          var isStepOpen = Boolean(expandedSteps[sKey]);
          var sTasks = Array.isArray(st.tasks) ? st.tasks : [];
          var sArchs = Array.isArray(st.archetypes) ? st.archetypes.map(copy.humanizeArchetype).join(', ') : '';
          var sMods = Array.isArray(st.models) && st.models.length ? st.models.map(core.modelLabel).join(' + ') : '—';
          var sFbAttrs = 'data-fb-scope="checklist" data-fb-step="' + core.esc(st.checklist_step_id) + '"';
          var sFb = _fbButtonHtml(sFbAttrs, 1, st.effective_rating, st.rating_source) + ' ' +
                    _fbButtonHtml(sFbAttrs, -1, st.effective_rating, st.rating_source);
          var childTasksHtml = '';
          if (isStepOpen && sTasks.length) {
            childTasksHtml = '<div class="p-stack-xs" style="margin-top:6px;padding-left:18px;border-left:2px solid var(--line)">' +
              sTasks.map(function (ct) { return _renderMiniTaskRow(ct); }).join('') +
              '</div>';
          }
          return (
            '<div class="p-panel p-panel-compact" style="background:var(--surface-2);padding:8px 10px">' +
            '  <div class="p-row-between" style="gap:8px;flex-wrap:wrap">' +
            '    <div class="p-row" style="gap:6px;flex:1;min-width:200px">' +
            (sTasks.length ? ('<button type="button" class="p-link-btn" data-toggle-step="' + core.esc(sKey) + '" style="font-size:12px;padding:0 4px">' + (isStepOpen ? '▾' : '▸') + '</button>') : '<span class="p-subtle" style="padding:0 4px">·</span>') +
            '      <strong style="font-size:12.5px">' + core.esc(st.title || ('Etapa #' + st.checklist_step_id)) + '</strong>' +
            (sArchs ? (' <span class="p-pill p-pill-neutral">' + core.esc(sArchs) + '</span>') : '') +
            '    </div>' +
            '    <div class="p-row tabular" style="gap:8px;font-size:12px">' +
            '      <span class="p-muted">' + core.esc(sMods) + '</span>' +
            '      <span>' + _quotaCellHtml(Number(st.quota_pct_5h || 0), Number(st.total_usd || 0), g.quota_pool, Number(g.quota_usd_per_1pct || 0)) + '</span>' +
            '      <span class="p-row" style="gap:4px">' + sFb + '</span>' +
            '    </div>' +
            '  </div>' +
            childTasksHtml +
            '</div>'
          );
        }).join('') + '</div>';
    }

    var unassignedHtml = '';
    if (unassigned.length) {
      unassignedHtml = '<div class="p-stack-xs" style="margin-top:8px"><div class="p-subtle" style="font-size:11.5px;font-weight:600">' +
        (steps.length ? 'Turnos fora do checklist' : 'Turnos / Subtarefas executadas') +
        '</div>' + unassigned.map(function (ut) { return _renderMiniTaskRow(ut); }).join('') + '</div>';
    }

    var adjsHtml = _renderTaskAdjustmentsHtml(g.adjustments);

    return '<tr class="hist-detail-row"><td colspan="6" style="background:var(--surface-1);padding:10px 14px 12px 28px">' +
      metaHtml + adjsHtml + stepsHtml + unassignedHtml +
      '</td></tr>';
  }

  function _renderMiniTaskRow(t) {
    var dt = core.fmtSpDateTime(t.started_at || t.ended_at || '');
    var arch = copy.humanizeArchetype(t.task_archetype || 'code_edit');
    var mod = core.modelLabel(t.model_id || '');
    var dur = Number(t.duration_sec || 0);
    var durStr = dur >= 60 ? (Math.round(dur / 60) + 'm') : (Math.round(dur) + 's');
    var errs = Number(t.tool_error_count || 0);
    var calls = Number(t.inference_calls || 1);
    var title = t.checklist_step_title || t.effective_prompt || t.prompt_preview || arch;
    var fbAttrs = 'data-fb-scope="task" data-fb-id="' + core.esc(t.id || '') + '"';
    var fb = _fbButtonHtml(fbAttrs, 1, t.effective_rating, t.rating_source) + ' ' +
             _fbButtonHtml(fbAttrs, -1, t.effective_rating, t.rating_source);
    return (
      '<div class="p-row-between" style="gap:8px;padding:5px 8px;border-radius:6px;background:var(--surface-2);font-size:12px;flex-wrap:wrap">' +
      '  <div class="p-row" style="gap:6px;flex:1;min-width:200px">' +
      '    <span class="p-subtle">' + core.esc(dt) + '</span>' +
      '    <span class="p-pill p-pill-neutral">' + core.esc(arch) + '</span>' +
      '    <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:280px" title="' + core.esc(title) + '">' + core.esc(title) + '</span>' +
      '  </div>' +
      '  <div class="p-row tabular" style="gap:8px">' +
      '    <span class="p-muted">' + core.esc(mod) + ' · ' + calls + 'x · ' + durStr + '</span>' +
      (errs > 0 ? ('<span class="p-pill p-pill-warn">' + errs + ' erro' + (errs > 1 ? 's' : '') + '</span>') : '') +
      '    <span>' + _quotaCellHtml(Number(t.quota_pct_5h || 0), Number(t.total_usd || 0), t.quota_pool, Number(t.quota_usd_per_1pct || 0)) + '</span>' +
      '    <span class="p-row" style="gap:4px">' + fb + '</span>' +
      '  </div>' +
      '</div>'
    );
  }

  function _renderTaskDetailHtml(t) {
    var promptFull = t.effective_prompt || t.prompt_preview || t.checklist_step_title || '—';
    var arch = copy.humanizeArchetype(t.task_archetype || 'code_edit');
    var dur = Number(t.duration_sec || 0);
    var durStr = dur >= 60 ? ((dur / 60).toFixed(1) + ' min') : (Math.round(dur) + ' s');
    var peakCtx = Number(t.peak_context_tokens || 0);
    var calls = Number(t.inference_calls || 1);
    var errs = Number(t.tool_error_count || 0);
    var rate = Number(t.quota_usd_per_1pct || 0);
    return (
      '<tr class="hist-detail-row"><td colspan="6" style="background:var(--surface-1);padding:10px 14px 12px 28px">' +
      '  <div class="p-stack-xs" style="font-size:12px">' +
      '    <div><strong>Resumo da tarefa:</strong> <span class="p-muted">' + core.esc(promptFull) + '</span></div>' +
      '    <div class="p-row tabular" style="gap:12px;flex-wrap:wrap;color:var(--ink-2)">' +
      '      <span>Tipo: <strong>' + core.esc(arch) + '</strong></span>' +
      '      <span>Chamadas: <strong>' + calls + '</strong></span>' +
      '      <span>Duração: <strong>' + durStr + '</strong></span>' +
      (peakCtx > 0 ? ('<span>Pico de contexto: <strong>' + (peakCtx / 1000).toFixed(1) + 'k</strong></span>') : '') +
      '      <span>Erros de ferramenta: <strong>' + errs + '</strong></span>' +
      (rate > 0 ? ('<span>Conversão atual: <strong>~$' + rate.toFixed(2) + ' / 1% cota 5h</strong></span>') : '') +
      '    </div>' +
      _renderTaskAdjustmentsHtml(t.adjustments) +
      '  </div>' +
      '</td></tr>'
    );
  }

  function render(ctx, globalState) {
    var root = ctx.root;
    var state = globalState || ctx.state || {};
    var ex = cachedExplorer || {};
    var lt = cachedLongTerm || {};
    var rawRows = Array.isArray(ex.rows) ? ex.rows : Array.isArray(state.latest_chat && state.latest_chat.tasks) ? state.latest_chat.tasks : [];
    var rawGroups = Array.isArray(ex.groups) ? ex.groups : [];
    var baseItems = (groupMode === 'grouped' && rawGroups.length) ? rawGroups : rawRows;
    var items = searchQuery
      ? baseItems.filter(function (t) {
          var hay = ((t.prompt_title || '') + ' ' + (t.checklist_step_title || '') + ' ' + (t.project_name || '') + ' ' + (t.repo_name || '') + ' ' + (t.chat_label || '') + ' ' + (t.model_id || '')).toLowerCase();
          return hay.indexOf(searchQuery) >= 0;
        })
      : baseItems;

    var fillSelect = function (id, placeholder, list, current, labelFn) {
      var sel = root.querySelector('#' + id);
      if (!sel) return;
      sel.innerHTML = '<option value="">' + placeholder + '</option>' + list.map(function (v) {
        var val = typeof v === 'string' ? v : v.value;
        var lbl = typeof v === 'string' ? (labelFn ? labelFn(v) : v) : v.label;
        return '<option value="' + core.esc(val) + '"' + (val === current ? ' selected' : '') + '>' + core.esc(lbl) + '</option>';
      }).join('');
    };

    var accs = (Array.isArray(state.accounts) ? state.accounts : []).map(function (a) { return { value: a.id, label: a.label || a.name || a.id }; });
    fillSelect('hist-filter-account', 'Todas as contas', accs, filterAccount);
    fillSelect('hist-filter-project', 'Todos os projetos', (ex.facets && ex.facets.projects) || [], filterProject);
    fillSelect('hist-filter-model', 'Todos os modelos', (ex.facets && ex.facets.models) || [], filterModel, core.modelLabel);
    fillSelect('hist-filter-archetype', 'Todos os tipos', (ex.facets && ex.facets.archetypes) || [], filterArchetype, copy.humanizeArchetype);

    var months = Array.isArray(lt.months) && lt.months.length ? lt.months : Array.isArray(state.monthly_rollups) ? state.monthly_rollups : [];
    var sum = ex.summary || {};
    var totH = sum.total_hours != null ? Number(sum.total_hours) : Number((state.kpis && state.kpis.total_active_hours) || 0);
    var totQ5 = sum.total_quota_5h_pct != null ? Number(sum.total_quota_5h_pct) : 0;
    var totSav = sum.total_savings_usd != null ? Number(sum.total_savings_usd) : Number((state.kpis && state.kpis.total_savings_usd) || 0);
    var totSavQ = sum.total_savings_quota_pct_5h != null ? Number(sum.total_savings_quota_pct_5h) : Number((state.kpis && state.kpis.total_savings_quota_pct_5h) || 0);
    var fpRate = sum.first_pass_rate != null ? Math.round(Number(sum.first_pass_rate) * 100) : null;

    var elH = root.querySelector('#hist-hours-total');
    if (elH) elH.textContent = (totQ5 > 0 ? (core.fmtQuota(totQ5) + ' · ') : '') + totH.toFixed(1) + 'h';
    var elS = root.querySelector('#hist-savings-total');
    if (elS) elS.textContent = totSavQ > 0 ? (core.fmtQuota(totSavQ) + ' · ' + core.fmtUsd(totSav)) : core.fmtUsd(totSav);

    // Build period-reactive time series from filtered rawRows (fallback to months for 6m/12m)
    var hSeries = [];
    var sSeries = [];
    var useMonths = (periodKey === '6m' || periodKey === '12m') && months.length >= 2;
    if (useMonths) {
      hSeries = months.map(function (m) {
        return { label: m.month_key || '', short: String(m.month_key || '').slice(5), val: Number(m.total_hours || 0), extra: (m.task_count || 0) + ' tar' };
      });
      sSeries = months.map(function (m) {
        return { label: m.month_key || '', short: String(m.month_key || '').slice(5), val: Number(m.total_savings_usd || 0) };
      });
    } else if (rawRows.length) {
      var byBucket = {};
      rawRows.forEach(function (r) {
        var bk = _bucketKey(r.started_at || r.ended_at, periodKey) || 'hoje';
        if (!byBucket[bk]) byBucket[bk] = { q: 0, h: 0, sq: 0, su: 0, n: 0 };
        byBucket[bk].q += Number(r.quota_pct_5h || 0);
        byBucket[bk].h += Number(r.duration_sec || 0) / 3600;
        byBucket[bk].sq += Number(r.savings_quota_pct_5h || 0);
        byBucket[bk].su += Number(r.savings_usd_vs_baseline || 0);
        byBucket[bk].n++;
      });
      var bKeys = Object.keys(byBucket).sort().slice(-10);
      hSeries = bKeys.map(function (k) {
        var b = byBucket[k];
        return { label: k, short: k, val: b.q > 0 ? b.q : Math.max(0.1, b.h), extra: b.h.toFixed(1) + 'h · ' + b.n + ' tar' };
      });
      sSeries = bKeys.map(function (k) {
        var b = byBucket[k];
        return { label: k, short: k, val: b.sq > 0 ? b.sq : b.su };
      });
    }

    var chartHours = root.querySelector('#hist-chart-hours');
    if (chartHours) {
      var hUnit = (!useMonths && totQ5 > 0) ? '% cota' : 'h';
      chartHours.innerHTML = _renderBarsSvg(hSeries, hUnit);
    }
    var chartSavings = root.querySelector('#hist-chart-savings');
    if (chartSavings) {
      var cum = 0;
      var sUnit = (!useMonths && totSavQ > 0) ? '% cota' : ' USD';
      chartSavings.innerHTML = _renderLineSvg(sSeries.map(function (m) { cum += Number(m.val || 0); return { label: m.label, short: m.short, val: cum }; }), sUnit);
    }

    var chartMix = root.querySelector('#hist-chart-mix');
    var mixTotalEl = root.querySelector('#hist-mix-total');
    if (chartMix) {
      var tc = { T1: 0, T2: 0, T3: 0, T4: 0 };
      if (rawRows.length) {
        rawRows.forEach(function (r) { var t = r.tier || 'T2'; if (tc[t] !== undefined) tc[t]++; });
      } else if (months.length) {
        months.forEach(function (m) {
          var c = m.tier_counts || {};
          tc.T1 += Number(c.T1 || 0); tc.T2 += Number(c.T2 || 0); tc.T3 += Number(c.T3 || 0); tc.T4 += Number(c.T4 || 0);
        });
      }
      var totT = tc.T1 + tc.T2 + tc.T3 + tc.T4;
      if (totT > 0) {
        var p1 = Math.round((tc.T1 / totT) * 100);
        var p2 = Math.round((tc.T2 / totT) * 100);
        var p3 = Math.round((tc.T3 / totT) * 100);
        var p4 = Math.max(0, 100 - p1 - p2 - p3);
        if (mixTotalEl) mixTotalEl.textContent = fpRate != null ? (fpRate + '% de 1ª') : ((p2 + p3 + p4) + '% eficientes');
        chartMix.innerHTML =
          '<div class="p-stack-sm" style="padding-top:10px">' +
          '  <div class="p-mix-bar">' +
          (p1 ? '<div style="width:' + p1 + '%;background:var(--pred)" title="Máxima capacidade (' + p1 + '%)"></div>' : '') +
          (p2 ? '<div style="width:' + p2 + '%;background:var(--brand)" title="Equilibrado (' + p2 + '%)"></div>' : '') +
          (p3 ? '<div style="width:' + p3 + '%;background:var(--ok)" title="Rápido (' + p3 + '%)"></div>' : '') +
          (p4 ? '<div style="width:' + p4 + '%;background:var(--ink-3)" title="Ultra leve (' + p4 + '%)"></div>' : '') +
          '  </div>' +
          '  <div class="p-row p-subtle" style="gap:10px;font-size:11.5px;flex-wrap:wrap">' +
          '    <span><span style="color:var(--brand)">●</span> Equil. ' + p2 + '%</span>' +
          '    <span><span style="color:var(--ok)">●</span> Rápido ' + p3 + '%</span>' +
          '    <span><span style="color:var(--pred)">●</span> Máx ' + p1 + '%</span>' +
          '  </div>' +
          '</div>';
      } else {
        if (mixTotalEl) mixTotalEl.textContent = '—';
        chartMix.innerHTML = '<div class="p-subtle" style="font-size:12px">Sem tarefas no período.</div>';
      }
    }

    if (chartsExpanded) {
      _renderExpandedCharts(root, rawRows);
    }
    _renderAdjustmentInsightsPanel(root, ex.adjustment_insights);

    var sub = root.querySelector('#hist-table-sub');
    if (sub) {
      sub.textContent = items.length + ' registro(s) exibido(s) · ' +
        (groupMode === 'grouped' ? 'Agrupado por tarefa (clique na linha para abrir etapas e subtarefas)' : 'Lista detalhada (clique na linha para ver detalhes)');
    }

    var tbody = root.querySelector('#hist-tbody');
    if (tbody) {
      if (!items.length) {
        tbody.innerHTML = '<tr><td colspan="6" class="p-muted" style="text-align:center;padding:18px">Nenhuma tarefa encontrada para os filtros selecionados.</td></tr>';
      } else {
        tbody.innerHTML = items.slice(0, 60).map(function (t) {
          var isGroup = Boolean(t.group_key);
          var gKey = String(t.group_key || '');
          var tKey = String(t.id || t.task_id || '');
          var isOpen = isGroup ? Boolean(expandedGroups[gKey]) : Boolean(expandedTasks[tKey]);
          var dt = core.fmtSpDateTime(t.started_at || t.ended_at || '');
          var proj = t.repo_name || t.project_name || core.accountLabel(state, t.account_id || '');
          var chatLbl = t.chat_label && t.chat_label !== proj ? (' · ' + t.chat_label) : '';
          var title = t.prompt_title || t.checklist_step_title || t.title || copy.humanizeArchetype(t.task_archetype || t.archetype);
          var mod = (Array.isArray(t.models) && t.models.length)
            ? t.models.map(core.modelLabel).join(' + ')
            : core.modelLabel(t.model_id || t.primary_model_id || t.model || '');
          var qPct = Number(t.quota_pct_5h ?? t.total_quota_5h_pct ?? t.quota_5h_pct ?? 0);
          var usd = Number(t.total_usd ?? t.usd_equivalent ?? t.cost_usd ?? 0);
          var isErr = Boolean(Number(t.tool_error_count || t.tool_errors || 0) > 0 || t.user_correction_flag || t.has_error || t.is_error || t.status === 'error');
          var resPill = isErr ? '<span class="p-pill p-pill-warn">Com ajuste</span>' : '<span class="p-pill p-pill-ok">1ª tentativa</span>';
          var subCnt = Number(t.subagent_count || 0);
          var subBadge = subCnt > 0
            ? ' <span class="p-pill p-pill-brand">+' + subCnt + ' sub</span>'
            : '';
          var countBadges = '';
          if (isGroup) {
            var parts = [];
            if (Number(t.checklist_count || 0) > 0) parts.push(t.checklist_count + ' etapa' + (t.checklist_count > 1 ? 's' : ''));
            if (Number(t.task_count || 0) > 1) parts.push(t.task_count + ' turnos');
            if (parts.length) countBadges = ' <span class="p-pill p-pill-neutral">' + core.esc(parts.join(' · ')) + '</span>';
          }
          var fbAttrs = isGroup
            ? ('data-fb-scope="prompt" data-fb-conv="' + core.esc(t.conversation_id || '') + '" data-fb-rseq="' + core.esc(t.root_task_seq || 0) + '"')
            : ('data-fb-scope="task" data-fb-id="' + core.esc(tKey) + '"');
          var fbHtml = _fbButtonHtml(fbAttrs, 1, t.effective_rating, t.rating_source) + ' ' +
                       _fbButtonHtml(fbAttrs, -1, t.effective_rating, t.rating_source);
          var toggleAttr = isGroup
            ? ('data-toggle-group="' + core.esc(gKey) + '"')
            : ('data-toggle-task="' + core.esc(tKey) + '"');
          var mainRow =
            '<tr ' + toggleAttr + ' style="cursor:pointer">' +
            '<td class="p-muted"><span style="display:inline-block;width:14px;color:var(--ink-3)">' + (isOpen ? '▾' : '▸') + '</span>' + core.esc(dt) + '</td>' +
            '<td><strong>' + core.esc(proj) + '</strong><span class="p-subtle">' + core.esc(chatLbl) + '</span></td>' +
            '<td>' + core.esc(title) + countBadges + '</td>' +
            '<td>' + core.esc(mod) + subBadge + '</td>' +
            '<td>' + _quotaCellHtml(qPct, usd, t.quota_pool, Number(t.quota_usd_per_1pct || 0)) + '</td>' +
            '<td><div class="p-row" style="gap:4px;flex-wrap:nowrap">' + resPill + ' ' + fbHtml + '</div></td>' +
            '</tr>';
          var detailRow = isOpen ? (isGroup ? _renderGroupDetailHtml(t) : _renderTaskDetailHtml(t)) : '';
          return mainRow + detailRow;
        }).join('');
      }
    }
  }

  ns.viewsHistorico = { template: template, bind: bind, render: render, loadData: loadData };
})();
