(function () {
  var ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});
  var copy = ns.copy;
  var core = ns.core;
  var createTransport = ns.createTransport;
  var viewsHoje = ns.viewsHoje;
  var viewsPlanejar = ns.viewsPlanejar;
  var viewsHistorico = ns.viewsHistorico;
  var viewsContas = ns.viewsContas;
  var viewsAjustes = ns.viewsAjustes;
  var overlays = ns.overlays;

  var TABS = [
    { id: 'hoje', label: 'Hoje', view: viewsHoje },
    { id: 'planejar', label: 'Planejar', view: viewsPlanejar },
    { id: 'historico', label: 'Histórico', view: viewsHistorico },
    { id: 'contas', label: 'Contas', view: viewsContas },
    { id: 'ajustes', label: 'Ajustes', view: viewsAjustes }
  ];

  function resolveTab(rawTab) {
    if (!rawTab) return 'hoje';
    if (copy && copy.TAB_MIGRATION && copy.TAB_MIGRATION[rawTab]) {
      return copy.TAB_MIGRATION[rawTab];
    }
    var found = TABS.some(function (t) { return t.id === rawTab; });
    return found ? rawTab : 'hoje';
  }

  function applyTheme(mode) {
    var m = mode || 'system';
    var resolved = m;
    if (m === 'system') {
      resolved = (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) ? 'dark' : 'light';
    }
    document.documentElement.setAttribute('data-theme', resolved);
  }

  function mount(options) {
    var opts = options || {};
    var surface = opts.surface || 'dashboard';
    var transport = createTransport(opts.transport || (surface === 'dashboard' ? 'mcp' : 'http'));
    var rootEl = opts.rootEl || document.getElementById('app-root') || document.body;
    var activeTab = resolveTab(opts.initialTab || (window.localStorage && window.localStorage.getItem('agypulse_tab')));

    var ctx = {
      surface: surface,
      root: rootEl,
      transport: transport,
      state: {},
      applyTheme: applyTheme
    };

    rootEl.classList.add('p-app', 'surface-' + surface);
    rootEl.innerHTML =
      '<header class="p-header">' +
      '  <div class="p-row" style="gap:10px">' +
      '    <strong class="p-brand">AGY Pulse</strong>' +
      '    <span class="p-chip" id="hdr-active-account">Conta: —</span>' +
      '    <button type="button" class="p-btn p-btn-ghost p-btn-xs" id="hdr-mode-slot" title="Ir para Modo Avançado em Ajustes">Modo Simples · Avançado em breve</button>' +
      '  </div>' +
      '  <div class="p-row" style="gap:6px">' +
      '    <button type="button" class="p-btn p-btn-ghost p-btn-sm" id="hdr-alerts-btn">Alertas <span class="p-badge" id="hdr-alerts-count">0</span></button>' +
      '    <button type="button" class="p-btn p-btn-ghost p-btn-sm" id="hdr-how-btn">Como calculamos?</button>' +
      '    <button type="button" class="p-btn p-btn-secondary p-btn-sm" id="hdr-refresh-btn">Atualizar</button>' +
      '    <button type="button" class="p-btn p-btn-ghost p-btn-sm" id="hdr-hud-btn">Popup HUD</button>' +
      '  </div>' +
      '</header>' +
      '<nav class="p-nav" id="app-nav">' +
      '  <div class="p-nav-indicator" id="app-nav-indicator"></div>' +
      TABS.map(function (t) {
        return '<button type="button" class="p-nav-btn' + (t.id === activeTab ? ' active' : '') + '" data-tab="' + t.id + '">' + t.label + '</button>';
      }).join('') +
      '</nav>' +
      '<main class="p-main">' +
      TABS.map(function (t) {
        return '<div class="p-pane' + (t.id === activeTab ? ' active' : '') + '" id="pane-' + t.id + '">' + (t.view ? t.view.template() : '') + '</div>';
      }).join('') +
      '</main>' +
      (overlays ? overlays.template() : '');

    function updateNavIndicator() {
      var nav = rootEl.querySelector('#app-nav');
      var ind = rootEl.querySelector('#app-nav-indicator');
      var activeBtn = nav && nav.querySelector('.p-nav-btn.active');
      if (ind && activeBtn) {
        ind.style.width = activeBtn.offsetWidth + 'px';
        ind.style.transform = 'translateX(' + activeBtn.offsetLeft + 'px)';
      }
    }

    function switchTab(tabId) {
      activeTab = resolveTab(tabId);
      try { if (window.localStorage) window.localStorage.setItem('agypulse_tab', activeTab); } catch (_) {}
      rootEl.querySelectorAll('.p-nav-btn').forEach(function (b) {
        b.classList.toggle('active', b.getAttribute('data-tab') === activeTab);
      });
      rootEl.querySelectorAll('.p-pane').forEach(function (p) {
        p.classList.toggle('active', p.id === 'pane-' + activeTab);
      });
      updateNavIndicator();
      var tabObj = TABS.filter(function (t) { return t.id === activeTab; })[0];
      if (tabObj && tabObj.view && tabObj.view.loadData) {
        tabObj.view.loadData(ctx);
      }
    }

    function rerender() {
      var state = ctx.state || {};
      applyTheme((state.settings && state.settings.theme_mode) || 'system');
      var accEl = rootEl.querySelector('#hdr-active-account');
      if (accEl) {
        var accName = core.accountLabel ? core.accountLabel(state, state.active_account_id) : (state.active_account_id || '—');
        accEl.textContent = 'Conta: ' + accName;
      }
      var alertCnt = rootEl.querySelector('#hdr-alerts-count');
      if (alertCnt) {
        var n = (state.notifications || []).filter(function (x) { return !x.dismissed; }).length;
        alertCnt.textContent = String(n);
      }
      TABS.forEach(function (t) {
        if (t.view && t.view.render) t.view.render(ctx, state);
      });
      if (overlays && overlays.renderNotifications) overlays.renderNotifications(ctx, state);
      if (opts.onStateUpdate) opts.onStateUpdate(state);
    }

    function refresh() {
      return transport.getState().then(function (st) {
        ctx.state = st || {};
        rerender();
        return ctx.state;
      }).catch(function () {
        rerender();
      });
    }

    ctx.switchTab = switchTab;
    ctx.rerender = rerender;
    ctx.refresh = refresh;
    ctx.openCalModal = function (accId) { if (overlays && overlays.openCalModal) overlays.openCalModal(ctx, accId); };
    ctx.openPriceSyncModal = function () { if (overlays && overlays.openPriceSyncModal) overlays.openPriceSyncModal(ctx); };
    ctx.openHowModal = function () { if (overlays && overlays.openHowModal) overlays.openHowModal(ctx); };
    ctx.openAlertsDrawer = function () { if (overlays && overlays.openAlertsDrawer) overlays.openAlertsDrawer(ctx); };
    ctx.showToast = function (msg, kind) { if (overlays && overlays.showToast) overlays.showToast(ctx, msg, kind); };

    if (overlays && overlays.bind) overlays.bind(ctx);
    TABS.forEach(function (t) {
      if (t.view && t.view.bind) t.view.bind(ctx);
    });

    var nav = rootEl.querySelector('#app-nav');
    if (nav) {
      nav.addEventListener('click', function (e) {
        var btn = e.target.closest('[data-tab]');
        if (btn) switchTab(btn.getAttribute('data-tab'));
      });
    }

    var modeSlot = rootEl.querySelector('#hdr-mode-slot');
    if (modeSlot) {
      modeSlot.addEventListener('click', function () {
        switchTab('ajustes');
        var slot = rootEl.querySelector('#ajustes-advanced-slot');
        if (slot && slot.scrollIntoView) slot.scrollIntoView({ behavior: 'smooth', block: 'center' });
      });
    }

    var alertsBtn = rootEl.querySelector('#hdr-alerts-btn');
    if (alertsBtn) alertsBtn.addEventListener('click', ctx.openAlertsDrawer);
    var howBtn = rootEl.querySelector('#hdr-how-btn');
    if (howBtn) howBtn.addEventListener('click', ctx.openHowModal);
    var refBtn = rootEl.querySelector('#hdr-refresh-btn');
    if (refBtn) refBtn.addEventListener('click', refresh);
    var hudBtn = rootEl.querySelector('#hdr-hud-btn');
    if (hudBtn) {
      hudBtn.addEventListener('click', function () {
        if (transport.launchHud) transport.launchHud();
      });
    }

    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && overlays && overlays.closeAll) {
        overlays.closeAll(ctx);
      }
    });

    updateNavIndicator();
    refresh();
    return ctx;
  }

  window.AgyPulseApp = {
    mount: mount,
    apiGet: function (path) { return createTransport('http').get(path); },
    apiPost: function (path, body) { return createTransport('http').post(path, body); },
    esc: core.esc,
    fmtK: core.fmtK,
    fmtSpDateTime: core.fmtSpDateTime
  };
})();
