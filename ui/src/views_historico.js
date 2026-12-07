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
  var cachedExplorer = null;
  var cachedLongTerm = null;

  function _periodToHorizon(p) {
    if (p === '6m') return '6m';
    if (p === 'all') return 'all';
    return '12m';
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
      '<section class="p-panel p-stack-lg" id="hist-root">' +
      '  <div class="p-panel-head">' +
      '    <div>' +
      '      <h2 class="p-panel-title">Histórico e evolução</h2>' +
      '      <p class="p-section-sub">Tendência de longo prazo e lista detalhada de tarefas no mesmo lugar.</p>' +
      '    </div>' +
      '    <div class="p-seg" id="hist-period-bar" role="group" aria-label="Período do histórico">' +
      periods.map(function (p) {
        return '<button type="button" class="p-seg-btn' + (p.k === periodKey ? ' active is-active' : '') + '" data-period="' + p.k + '">' + p.label + '</button>';
      }).join('') +
      '    </div>' +
      '  </div>' +
      '  <div class="p-grid-3" id="hist-charts">' +
      '    <div class="p-sub p-stack-sm">' +
      '      <div class="p-row-between" style="font-size:12px"><span class="p-muted">Horas ativas</span><strong id="hist-hours-total" class="tabular">—</strong></div>' +
      '      <div id="hist-chart-hours"></div>' +
      '    </div>' +
      '    <div class="p-sub p-stack-sm">' +
      '      <div class="p-row-between" style="font-size:12px"><span class="p-muted">Economia acumulada</span><strong id="hist-savings-total" class="tabular p-tone-ok">—</strong></div>' +
      '      <div id="hist-chart-savings"></div>' +
      '    </div>' +
      '    <div class="p-sub p-stack-sm">' +
      '      <div class="p-row-between" style="font-size:12px"><span class="p-muted">Mix de modelos</span><strong id="hist-mix-total" class="tabular">—</strong></div>' +
      '      <div id="hist-chart-mix"></div>' +
      '    </div>' +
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
      '      <thead><tr><th>Data</th><th>Projeto / Chat</th><th>Tarefa</th><th>Modelo</th><th>Cota 5h / $</th><th>Resultado</th></tr></thead>' +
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
    var params = { period: periodKey, limit: 60 };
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

  function _renderBarsSvg(items) {
    if (!items || !items.length) return '<div class="p-subtle" style="font-size:12px">Sem dados no período.</div>';
    var max = Math.max.apply(null, items.map(function (x) { return Number(x.val || 0); }).concat([0.01]));
    var w = 220, h = 64;
    var n = items.length;
    var bw = Math.max(12, Math.min(28, Math.floor((w - 16) / n) - 6));
    var gap = Math.max(4, Math.floor((w - 16 - bw * n) / Math.max(1, n - 1)));
    var rects = items.map(function (x, i) {
      var bh = Math.max(6, Math.round((Number(x.val || 0) / max) * (h - 12)));
      var xp = 8 + i * (bw + gap);
      var yp = h - bh - 4;
      var op = (0.45 + (0.55 * (i + 1)) / Math.max(1, n)).toFixed(2);
      return '<rect x="' + xp + '" y="' + yp + '" width="' + bw + '" height="' + bh + '" rx="5" fill="var(--brand)" opacity="' + op + '"><title>' + core.esc(x.label) + ': ' + Number(x.val || 0).toFixed(1) + 'h</title></rect>';
    }).join('');
    return '<svg viewBox="0 0 ' + w + ' ' + h + '" style="width:100%;height:64px;display:block">' + rects + '</svg>';
  }

  function _renderLineSvg(items) {
    if (!items || !items.length) return '<div class="p-subtle" style="font-size:12px">Sem economia registrada.</div>';
    var pts = items.length === 1 ? [{ label: '', val: 0 }, items[0]] : items;
    var max = Math.max.apply(null, pts.map(function (x) { return Number(x.val || 0); }).concat([0.01]));
    var w = 220, h = 64;
    var coords = pts.map(function (x, i) {
      var px = Math.round(10 + (i / Math.max(1, pts.length - 1)) * (w - 20));
      var py = Math.round((h - 10) - (Number(x.val || 0) / max) * (h - 22));
      return px + ',' + py;
    });
    var last = coords[coords.length - 1].split(',');
    return (
      '<svg viewBox="0 0 ' + w + ' ' + h + '" style="width:100%;height:64px;display:block">' +
      '  <polyline fill="none" stroke="var(--ok)" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" points="' + coords.join(' ') + '" />' +
      '  <circle cx="' + last[0] + '" cy="' + last[1] + '" r="4" fill="var(--ok)" />' +
      '</svg>'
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
          var hay = ((t.prompt_title || '') + ' ' + (t.checklist_step_title || '') + ' ' + (t.project_name || '') + ' ' + (t.chat_label || '') + ' ' + (t.model_id || '')).toLowerCase();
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
    var totSav = sum.total_savings_usd != null ? Number(sum.total_savings_usd) : Number((state.kpis && state.kpis.total_savings_usd) || 0);
    var totSavQ = sum.total_savings_quota_pct_5h != null ? Number(sum.total_savings_quota_pct_5h) : Number((state.kpis && state.kpis.total_savings_quota_pct_5h) || 0);

    var elH = root.querySelector('#hist-hours-total');
    if (elH) elH.textContent = totH.toFixed(1) + 'h';
    var elS = root.querySelector('#hist-savings-total');
    if (elS) elS.textContent = totSavQ > 0 ? (core.fmtQuota(totSavQ) + ' · ' + core.fmtUsd(totSav)) : core.fmtUsd(totSav);

    var chartHours = root.querySelector('#hist-chart-hours');
    var chartSavings = root.querySelector('#hist-chart-savings');
    var hSeries = months.map(function (m) { return { label: m.month_key || '', val: m.total_hours || 0 }; });
    var sSeries = months.map(function (m) { return { label: m.month_key || '', val: m.total_savings_usd || 0 }; });
    if (hSeries.length < 2 && rawRows.length) {
      var byDay = {};
      rawRows.forEach(function (r) {
        var day = String(r.started_at || r.ended_at || '').slice(0, 10) || 'hoje';
        if (!byDay[day]) byDay[day] = { h: 0, s: 0 };
        byDay[day].h += Number(r.duration_sec || 0) / 3600;
        byDay[day].s += Number(r.savings_usd || 0);
      });
      var days = Object.keys(byDay).sort().slice(-6);
      if (days.length) {
        hSeries = days.map(function (d) { return { label: d, val: Math.max(0.1, byDay[d].h) }; });
        sSeries = days.map(function (d) { return { label: d, val: byDay[d].s }; });
      }
    }
    if (chartHours) {
      chartHours.innerHTML = _renderBarsSvg(hSeries);
    }
    if (chartSavings) {
      var cum = 0;
      chartSavings.innerHTML = _renderLineSvg(sSeries.map(function (m) { cum += Number(m.val || 0); return { label: m.label, val: cum }; }));
    }
    var chartMix = root.querySelector('#hist-chart-mix');
    var mixTotalEl = root.querySelector('#hist-mix-total');
    if (chartMix) {
      var tc = { T1: 0, T2: 0, T3: 0, T4: 0 };
      if (months.length) {
        months.forEach(function (m) {
          var c = m.tier_counts || {};
          tc.T1 += Number(c.T1 || 0); tc.T2 += Number(c.T2 || 0); tc.T3 += Number(c.T3 || 0); tc.T4 += Number(c.T4 || 0);
        });
      } else {
        rawRows.forEach(function (r) { var t = r.tier || 'T2'; if (tc[t] !== undefined) tc[t]++; });
      }
      var totT = tc.T1 + tc.T2 + tc.T3 + tc.T4;
      if (totT > 0) {
        var p1 = Math.round((tc.T1 / totT) * 100);
        var p2 = Math.round((tc.T2 / totT) * 100);
        var p3 = Math.round((tc.T3 / totT) * 100);
        var p4 = Math.max(0, 100 - p1 - p2 - p3);
        if (mixTotalEl) mixTotalEl.textContent = (p2 + p3 + p4) + '% eficientes';
        chartMix.innerHTML =
          '<div class="p-stack-sm" style="padding-top:8px">' +
          '  <div class="p-mix-bar">' +
          (p1 ? '<div style="width:' + p1 + '%;background:var(--pred)" title="Máxima capacidade"></div>' : '') +
          (p2 ? '<div style="width:' + p2 + '%;background:var(--brand)" title="Equilibrado"></div>' : '') +
          (p3 ? '<div style="width:' + p3 + '%;background:var(--ok)" title="Rápido"></div>' : '') +
          (p4 ? '<div style="width:' + p4 + '%;background:var(--ink-3)" title="Ultra leve"></div>' : '') +
          '  </div>' +
          '  <div class="p-row p-subtle" style="gap:10px;font-size:12px">' +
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

    var sub = root.querySelector('#hist-table-sub');
    if (sub) {
      sub.textContent = items.length + ' registro(s) exibido(s) · ' + (groupMode === 'grouped' ? 'Agrupado por tarefa' : 'Lista detalhada');
    }

    var tbody = root.querySelector('#hist-tbody');
    if (tbody) {
      if (!items.length) {
        tbody.innerHTML = '<tr><td colspan="6" class="p-muted" style="text-align:center;padding:18px">Nenhuma tarefa encontrada para os filtros selecionados.</td></tr>';
      } else {
        tbody.innerHTML = items.slice(0, 60).map(function (t) {
          var isGroup = Boolean(t.group_key);
          var tid = core.esc(t.id || t.task_id || '');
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
            ? ' <span class="p-pill p-pill-brand">+' + subCnt + ' subagente' + (subCnt > 1 ? 's' : '') + '</span>'
            : ' <span class="p-pill p-pill-neutral">Só principal</span>';
          return (
            '<tr>' +
            '<td class="p-muted">' + core.esc(dt) + '</td>' +
            '<td><strong>' + core.esc(proj) + '</strong><span class="p-subtle">' + core.esc(chatLbl) + '</span></td>' +
            '<td>' + core.esc(title) + '</td>' +
            '<td>' + core.esc(mod) + subBadge + '</td>' +
            '<td><strong style="color:' + (qPct >= 2.5 ? 'var(--warn)' : 'var(--ink)') + '">' + (qPct > 0 ? '-' + qPct.toFixed(1) + '%' : core.fmtUsd(usd)) + '</strong>' + (qPct > 0 ? ' <span class="p-subtle">· ' + core.fmtUsd(usd) + '</span>' : '') + '</td>' +
            '<td>' + resPill +
            ' <button type="button" class="p-link-btn" data-fb-id="' + core.esc(t.id || '') + '" data-fb-val="1" aria-label="Útil">' + ((ns.icons && ns.icons.svg('thumbs-up', { size: 13 })) || '+1') + '</button>' +
            ' <button type="button" class="p-link-btn" data-fb-id="' + core.esc(t.id || '') + '" data-fb-val="-1" aria-label="Ruim">' + ((ns.icons && ns.icons.svg('thumbs-down', { size: 13 })) || '-1') + '</button>' +
            '</td>' +
            '</tr>'
          );
        }).join('');
      }
    }
  }

  ns.viewsHistorico = { template: template, bind: bind, render: render, loadData: loadData };
})();
