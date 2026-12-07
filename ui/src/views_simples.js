(function () {
  const ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});

  const SIMPLES_STATE = {
    configSubTab: "customize",
    searchQuery: "",
    expandedGuides: {},
    simPrompt: "",
    simResult: null,
    simBusy: false,
  };

  function getCore() {
    return ns.core || {
      esc: (s) => String(s == null ? "" : s),
      fmtPct: (v) => `${Math.round(Number(v || 0))}%`,
      fmtHours: (v) => `${Number(v || 0).toFixed(1)}h`,
      fmtNum: (v) => String(v == null ? 0 : v),
      fmtModelShort: (m) => String(m || ""),
      toast: () => {},
    };
  }

  function getBlocks(globalState) {
    const raw = globalState && globalState.settings && globalState.settings.uiPrefs &&
      globalState.settings.uiPrefs.simples && globalState.settings.uiPrefs.simples.blocks;
    return ns.modeCatalog.normalizeBlocks(raw);
  }

  function template() {
    return [
      '<section id="pane-simples" class="p-pane" hidden>',
      '  <div class="p-simples-head">',
      '    <div>',
      '      <h2 class="p-section-title">Meu Painel</h2>',
      '      <p class="p-section-sub">Visão direta dos seus blocos essenciais. Personalize em Configurar.</p>',
      '    </div>',
      '    <button type="button" class="p-btn p-btn-ghost" data-simples-go-config>Configurar painel</button>',
      '  </div>',
      '  <div id="simples-home-list" class="p-simples-grid"></div>',
      '</section>',
      '<section id="pane-simples-config" class="p-pane" hidden>',
      '  <div id="simples-config-root" class="p-simples-config"></div>',
      '</section>',
      '<section id="pane-avancado-preview" class="p-pane" hidden>',
      '  <div id="avancado-preview-root" class="p-avancado-preview"></div>',
      '</section>',
    ].join("\n");
  }

  function renderCompactCard(blockId, globalState) {
    const core = getCore();
    const esc = core.esc;
    const state = globalState || {};

    if (blockId === "hoje_accounts_runway") {
      const accounts = Array.isArray(state.accounts) ? state.accounts : [];
      const active = accounts.find((a) => a && a.active) || accounts[0];
      if (!active) {
        return '<div class="p-compact-empty">Nenhuma conta ativa detectada ainda.</div>';
      }
      const rem = active.remainingPct != null ? core.fmtPct(active.remainingPct) : "--";
      const runway = state.kpis && state.kpis.runwayHours != null ? core.fmtHours(state.kpis.runwayHours) : "--";
      return [
        '<div class="p-compact-row">',
        `  <div class="p-compact-kpi"><span class="p-compact-label">Conta ativa</span><strong>${esc(active.label || active.id || "Principal")}</strong></div>`,
        `  <div class="p-compact-kpi"><span class="p-compact-label">Cota restante</span><strong>${esc(rem)}</strong></div>`,
        `  <div class="p-compact-kpi"><span class="p-compact-label">Autonomia</span><strong>${esc(runway)}</strong></div>`,
        '</div>',
      ].join("");
    }

    if (blockId === "hoje_chat_context") {
      const ctxData = state.context || {};
      const pct = ctxData.pct != null ? core.fmtPct(ctxData.pct) : "0%";
      const tokens = core.fmtK ? core.fmtK(ctxData.tokens || 0) : String(ctxData.tokens || 0);
      const maxTokens = core.fmtK ? core.fmtK(ctxData.maxTokens || 0) : String(ctxData.maxTokens || 0);
      return [
        '<div class="p-compact-row">',
        `  <div class="p-compact-kpi"><span class="p-compact-label">Uso do contexto</span><strong>${esc(pct)}</strong></div>`,
        `  <div class="p-compact-kpi"><span class="p-compact-label">Tokens</span><strong>${esc(tokens)} / ${esc(maxTokens)}</strong></div>`,
        '</div>',
      ].join("");
    }

    if (blockId === "planejar_simulator") {
      const res = SIMPLES_STATE.simResult;
      const resHtml = res
        ? `<div class="p-compact-sim-result">Estimativa: <strong>${esc(res.recommendedModel || res.model || "Auto")}</strong> · Custo ${esc(core.fmtPct(res.expectedCostPct || 0))}</div>`
        : '<div class="p-compact-hint">Digite uma tarefa curta para estimar antes de rodar.</div>';
      return [
        '<div class="p-compact-sim">',
        `  <textarea class="p-input p-compact-sim-input" rows="2" placeholder="Descreva a tarefa..." data-simples-sim-input>${esc(SIMPLES_STATE.simPrompt)}</textarea>`,
        '  <div class="p-compact-sim-actions">',
        `    <button type="button" class="p-btn p-btn-primary p-btn-sm" data-simples-sim-run ${SIMPLES_STATE.simBusy ? "disabled" : ""}>${SIMPLES_STATE.simBusy ? "Estimando..." : "Estimar agora"}</button>`,
        resHtml,
        '  </div>',
        '</div>',
      ].join("");
    }

    if (blockId === "hoje_actions_now") {
      const recs = Array.isArray(state.recommendations) ? state.recommendations.slice(0, 3) : [];
      if (!recs.length) {
        return '<div class="p-compact-empty">Tudo equilibrado no momento. Nenhuma ação urgente.</div>';
      }
      return '<ul class="p-compact-list">' + recs.map((r) => {
        return `<li><strong>${esc(r.title || "Sugestão")}</strong><span>${esc(r.detail || "")}</span></li>`;
      }).join("") + "</ul>";
    }

    if (blockId === "hoje_kpis") {
      const k = state.kpis || {};
      return [
        '<div class="p-compact-row">',
        `  <div class="p-compact-kpi"><span class="p-compact-label">Tarefas hoje</span><strong>${esc(String(k.tasksToday || 0))}</strong></div>`,
        `  <div class="p-compact-kpi"><span class="p-compact-label">Custo médio</span><strong>${esc(core.fmtPct(k.avgCostPct || 0))}</strong></div>`,
        `  <div class="p-compact-kpi"><span class="p-compact-label">Autonomia</span><strong>${esc(core.fmtHours(k.runwayHours || 0))}</strong></div>`,
        '</div>',
      ].join("");
    }

    if (blockId === "planejar_cycles") {
      const c = state.cycles || {};
      return [
        '<div class="p-compact-row">',
        `  <div class="p-compact-kpi"><span class="p-compact-label">Próximo reset</span><strong>${esc(core.fmtHours(c.nextResetHours || 0))}</strong></div>`,
        `  <div class="p-compact-kpi"><span class="p-compact-label">Projeção ao fim</span><strong>${esc(core.fmtPct(c.projectedEndPct || 0))}</strong></div>`,
        '</div>',
      ].join("");
    }

    return '<div class="p-compact-empty">Modo compacto indisponível para este bloco.</div>';
  }

  function render(ctx, globalState) {
    const listEl = ctx.root.querySelector("#simples-home-list");
    if (!listEl) return;
    const core = getCore();
    const esc = core.esc;
    const blocks = getBlocks(globalState).filter((b) => b.enabled);

    if (ctx.portal && typeof ctx.portal.restoreAll === "function") {
      ctx.portal.restoreAll();
    }

    if (!blocks.length) {
      listEl.innerHTML = [
        '<div class="p-card p-simples-empty">',
        '  <h3>Nenhum bloco ativo no Meu Painel</h3>',
        '  <p>Ative blocos essenciais em Configurar para montar seu painel.</p>',
        '  <button type="button" class="p-btn p-btn-primary" data-simples-go-config>Abrir Configurar</button>',
        '</div>',
      ].join("");
      return;
    }

    listEl.innerHTML = "";
    blocks.forEach((entry) => {
      const meta = ns.modeCatalog.getBlock(entry.id);
      if (!meta) return;
      const variant = meta.hasCompact ? (entry.variant || "compact") : "full";

      const card = document.createElement("article");
      card.className = "p-card p-simples-block";
      card.setAttribute("data-simples-block-id", meta.id);

      const header = document.createElement("header");
      header.className = "p-simples-block-head";

      const titleWrap = document.createElement("div");
      titleWrap.className = "p-simples-block-title";
      titleWrap.innerHTML = `<strong>${esc(meta.title)}</strong><span class="p-simples-block-group">${esc(meta.group)}</span>`;

      const controls = document.createElement("div");
      controls.className = "p-simples-block-controls";
      const parts = [];
      if (meta.hasCompact) {
        parts.push(
          '<div class="p-seg p-seg-xs" role="group" aria-label="Versão do bloco">',
          `<button type="button" class="p-seg-btn ${variant === "compact" ? "is-active" : ""}" data-simples-variant="compact" data-block-id="${esc(meta.id)}">Enxuta</button>`,
          `<button type="button" class="p-seg-btn ${variant === "full" ? "is-active" : ""}" data-simples-variant="full" data-block-id="${esc(meta.id)}">Completa</button>`,
          '</div>'
        );
      }
      parts.push(
        `<button type="button" class="p-btn p-btn-ghost p-btn-xs" data-simples-open-full="${esc(meta.id)}">Abrir no Completo</button>`,
        `<button type="button" class="p-btn p-btn-ghost p-btn-xs" data-simples-hide="${esc(meta.id)}">Ocultar</button>`
      );
      controls.innerHTML = parts.join("");

      header.appendChild(titleWrap);
      header.appendChild(controls);

      const body = document.createElement("div");
      body.className = "p-simples-block-body";

      card.appendChild(header);
      card.appendChild(body);
      listEl.appendChild(card);

      if (variant === "compact" && meta.hasCompact) {
        body.innerHTML = renderCompactCard(meta.id, globalState);
      } else if (ctx.portal && typeof ctx.portal.mountInto === "function") {
        ctx.portal.mountInto(meta.id, body);
      }
    });
  }

  function renderConfigure(ctx, globalState) {
    const root = ctx.root.querySelector("#simples-config-root");
    if (!root) return;
    const core = getCore();
    const esc = core.esc;
    const sub = SIMPLES_STATE.configSubTab || "customize";

    if (ctx.portal && typeof ctx.portal.restoreAll === "function") {
      ctx.portal.restoreAll();
    }

    const headHtml = [
      '<div class="p-simples-config-head">',
      '  <div>',
      '    <h2 class="p-section-title">Configurar Modo Simples</h2>',
      '    <p class="p-section-sub">Escolha quais blocos aparecem no Meu Painel e ajuste preferências do app.</p>',
      '  </div>',
      '  <div class="p-seg" role="tablist">',
      `    <button type="button" class="p-seg-btn ${sub === "customize" ? "is-active" : ""}" data-config-sub="customize">Personalizar Meu Painel</button>`,
      `    <button type="button" class="p-seg-btn ${sub === "prefs" ? "is-active" : ""}" data-config-sub="prefs">Preferências do App</button>`,
      '  </div>',
      '</div>',
    ].join("");

    if (sub === "prefs") {
      root.innerHTML = headHtml + '<div id="simples-prefs-portal" class="p-simples-prefs-grid"></div>';
      const portalHost = root.querySelector("#simples-prefs-portal");
      if (portalHost && ctx.portal && typeof ctx.portal.mountInto === "function") {
        ns.modeCatalog.AJUSTES_MODULES.forEach((modId) => {
          const slot = document.createElement("div");
          slot.className = "p-simples-prefs-slot";
          portalHost.appendChild(slot);
          ctx.portal.mountInto(modId, slot);
        });
      }
      return;
    }

    const blocks = getBlocks(globalState);
    const query = (SIMPLES_STATE.searchQuery || "").trim().toLowerCase();
    const filtered = blocks.filter((entry) => {
      if (!query) return true;
      const meta = ns.modeCatalog.getBlock(entry.id);
      if (!meta) return false;
      const hay = `${meta.title} ${meta.group} ${meta.guide.what} ${meta.guide.purpose}`.toLowerCase();
      return hay.includes(query);
    });

    const presetsHtml = ns.modeCatalog.PRESETS.map((p) => {
      return `<button type="button" class="p-btn p-btn-ghost p-btn-sm" data-simples-preset="${esc(p.id)}" title="${esc(p.description)}">${esc(p.label)}</button>`;
    }).join("");

    const rowsHtml = filtered.map((entry, idx) => {
      const meta = ns.modeCatalog.getBlock(entry.id);
      if (!meta) return "";
      const isExpanded = !!SIMPLES_STATE.expandedGuides[meta.id];
      const variant = meta.hasCompact ? (entry.variant || "compact") : "full";
      const guide = meta.guide;
      return [
        `<div class="p-card p-config-row" data-config-block="${esc(meta.id)}">`,
        '  <div class="p-config-row-main">',
        '    <label class="p-config-toggle">',
        `      <input type="checkbox" data-config-enable="${esc(meta.id)}" ${entry.enabled ? "checked" : ""}>`,
        `      <span class="p-config-title">${esc(meta.title)}</span>`,
        `      <span class="p-simples-block-group">${esc(meta.group)}</span>`,
        '    </label>',
        '    <div class="p-config-row-actions">',
        meta.hasCompact
          ? `<div class="p-seg p-seg-xs"><button type="button" class="p-seg-btn ${variant === "compact" ? "is-active" : ""}" data-config-variant="compact" data-block-id="${esc(meta.id)}">Enxuta</button><button type="button" class="p-seg-btn ${variant === "full" ? "is-active" : ""}" data-config-variant="full" data-block-id="${esc(meta.id)}">Completa</button></div>`
          : '<span class="p-badge">Versão única</span>',
        `      <button type="button" class="p-btn p-btn-ghost p-btn-xs" data-config-move="-1" data-block-id="${esc(meta.id)}" ${idx === 0 ? "disabled" : ""} aria-label="Mover para cima">↑</button>`,
        `      <button type="button" class="p-btn p-btn-ghost p-btn-xs" data-config-move="1" data-block-id="${esc(meta.id)}" ${idx === filtered.length - 1 ? "disabled" : ""} aria-label="Mover para baixo">↓</button>`,
        `      <button type="button" class="p-btn p-btn-ghost p-btn-xs" data-config-guide="${esc(meta.id)}">${isExpanded ? "Fechar guia" : "Entender esta função"}</button>`,
        '    </div>',
        '  </div>',
        isExpanded ? [
          '  <div class="p-config-guide">',
          `    <p><strong>O que é:</strong> ${esc(guide.what)}</p>`,
          `    <p><strong>Para que serve:</strong> ${esc(guide.purpose)}</p>`,
          `    <p><strong>Por que importa:</strong> ${esc(guide.whyItMatters)}</p>`,
          `    <p><strong>Como ler:</strong> ${esc(guide.howToRead)}</p>`,
          `    <p><strong>Quando ativar no Simples:</strong> ${esc(guide.whyEnableInSimples)}</p>`,
          '  </div>',
        ].join("") : "",
        '</div>',
      ].join("");
    }).join("");

    root.innerHTML = [
      headHtml,
      '<div class="p-config-toolbar">',
      `  <div class="p-config-presets">${presetsHtml}</div>`,
      '  <div class="p-config-search-wrap">',
      `    <input type="search" class="p-input p-input-sm" placeholder="Buscar função..." value="${esc(SIMPLES_STATE.searchQuery)}" data-config-search>`,
      '    <button type="button" class="p-btn p-btn-ghost p-btn-sm" data-config-reset>Restaurar padrão do Simples</button>',
      '  </div>',
      '</div>',
      `<div class="p-config-list">${rowsHtml || '<div class="p-compact-empty">Nenhum bloco encontrado para essa busca.</div>'}</div>`,
    ].join("");
  }

  function renderAvancadoPreview(ctx) {
    const root = ctx.root.querySelector("#avancado-preview-root");
    if (!root) return;
    if (ctx.portal && typeof ctx.portal.restoreAll === "function") {
      ctx.portal.restoreAll();
    }
    root.innerHTML = [
      '<div class="p-card p-avancado-card">',
      '  <span class="p-badge">Em construção</span>',
      '  <h2>Modo Avançado</h2>',
      '  <p>Este modo reunirá ferramentas de engenharia de cota, inspeção de eventos brutos e automações em lote para usuários avançados.</p>',
      '  <ul class="p-avancado-list">',
      '    <li>Telemetria bruta por sessão, modelo e janela de 5 horas</li>',
      '    <li>Simulação comparativa em lote para múltiplos prompts e agentes</li>',
      '    <li>Regras personalizadas de alerta e exportação estruturada</li>',
      '  </ul>',
      '  <div class="p-avancado-actions">',
      '    <button type="button" class="p-btn p-btn-primary" data-avancado-back>Voltar ao modo anterior</button>',
      '  </div>',
      '</div>',
    ].join("");
  }

  function bind(ctx) {
    if (!ctx || !ctx.root || ctx.root.__simplesBound) return;
    ctx.root.__simplesBound = true;

    ctx.root.addEventListener("click", (ev) => {
      const target = ev.target && ev.target.closest ? ev.target.closest("[data-simples-go-config],[data-simples-variant],[data-simples-open-full],[data-simples-hide],[data-simples-sim-run],[data-config-sub],[data-simples-preset],[data-config-variant],[data-config-move],[data-config-guide],[data-config-reset],[data-avancado-back]") : null;
      if (!target) return;

      if (target.hasAttribute("data-simples-go-config")) {
        if (typeof ctx.openTab === "function") ctx.openTab("simples_config");
        return;
      }

      if (target.hasAttribute("data-simples-variant")) {
        const blockId = target.getAttribute("data-block-id");
        const variant = target.getAttribute("data-simples-variant");
        const blocks = getBlocks(ctx.getState ? ctx.getState() : {}).map((b) =>
          b.id === blockId ? Object.assign({}, b, { variant }) : b
        );
        if (typeof ctx.saveSimplesBlocks === "function") ctx.saveSimplesBlocks(blocks);
        return;
      }

      if (target.hasAttribute("data-simples-open-full")) {
        const blockId = target.getAttribute("data-simples-open-full");
        const meta = ns.modeCatalog.getBlock(blockId);
        if (meta && typeof ctx.setAppMode === "function") {
          ctx.setAppMode("completo", {
            tab: meta.portalSource.tab,
            subTab: meta.portalSource.subTab,
          });
        }
        return;
      }

      if (target.hasAttribute("data-simples-hide")) {
        const blockId = target.getAttribute("data-simples-hide");
        const prev = getBlocks(ctx.getState ? ctx.getState() : {});
        const next = prev.map((b) => (b.id === blockId ? Object.assign({}, b, { enabled: false }) : b));
        if (typeof ctx.saveSimplesBlocks === "function") ctx.saveSimplesBlocks(next);
        const core = getCore();
        if (typeof core.toast === "function") {
          core.toast("Bloco ocultado do Meu Painel.", {
            actionLabel: "Desfazer",
            onAction: () => {
              if (typeof ctx.saveSimplesBlocks === "function") ctx.saveSimplesBlocks(prev);
            },
          });
        }
        return;
      }

      if (target.hasAttribute("data-simples-sim-run")) {
        const prompt = (SIMPLES_STATE.simPrompt || "").trim();
        if (!prompt || SIMPLES_STATE.simBusy) return;
        SIMPLES_STATE.simBusy = true;
        if (typeof ctx.render === "function") ctx.render();
        Promise.resolve(
          ctx.transport && typeof ctx.transport.estimateTask === "function"
            ? ctx.transport.estimateTask({ prompt })
            : {}
        ).then((res) => {
          SIMPLES_STATE.simResult = res || {};
        }).finally(() => {
          SIMPLES_STATE.simBusy = false;
          if (typeof ctx.render === "function") ctx.render();
        });
        return;
      }

      if (target.hasAttribute("data-config-sub")) {
        SIMPLES_STATE.configSubTab = target.getAttribute("data-config-sub") || "customize";
        renderConfigure(ctx, ctx.getState ? ctx.getState() : {});
        return;
      }

      if (target.hasAttribute("data-simples-preset")) {
        const presetId = target.getAttribute("data-simples-preset");
        const next = ns.modeCatalog.applyPreset(presetId);
        if (typeof ctx.saveSimplesBlocks === "function") ctx.saveSimplesBlocks(next);
        return;
      }

      if (target.hasAttribute("data-config-variant")) {
        const blockId = target.getAttribute("data-block-id");
        const variant = target.getAttribute("data-config-variant");
        const next = getBlocks(ctx.getState ? ctx.getState() : {}).map((b) =>
          b.id === blockId ? Object.assign({}, b, { variant }) : b
        );
        if (typeof ctx.saveSimplesBlocks === "function") ctx.saveSimplesBlocks(next);
        return;
      }

      if (target.hasAttribute("data-config-move")) {
        const blockId = target.getAttribute("data-block-id");
        const delta = Number(target.getAttribute("data-config-move") || 0);
        const list = getBlocks(ctx.getState ? ctx.getState() : []).slice();
        const idx = list.findIndex((b) => b.id === blockId);
        const swapIdx = idx + delta;
        if (idx >= 0 && swapIdx >= 0 && swapIdx < list.length) {
          const tmp = list[idx];
          list[idx] = list[swapIdx];
          list[swapIdx] = tmp;
          if (typeof ctx.saveSimplesBlocks === "function") ctx.saveSimplesBlocks(list);
        }
        return;
      }

      if (target.hasAttribute("data-config-guide")) {
        const blockId = target.getAttribute("data-config-guide");
        SIMPLES_STATE.expandedGuides[blockId] = !SIMPLES_STATE.expandedGuides[blockId];
        renderConfigure(ctx, ctx.getState ? ctx.getState() : {});
        return;
      }

      if (target.hasAttribute("data-config-reset")) {
        const next = ns.modeCatalog.getDefaultBlocks();
        if (typeof ctx.saveSimplesBlocks === "function") ctx.saveSimplesBlocks(next);
        return;
      }

      if (target.hasAttribute("data-avancado-back")) {
        const prevMode = typeof ctx.getPreviousMode === "function" ? ctx.getPreviousMode() : "simples";
        if (typeof ctx.setAppMode === "function") {
          ctx.setAppMode(prevMode === "avancado" ? "simples" : prevMode);
        }
      }
    });

    ctx.root.addEventListener("change", (ev) => {
      const target = ev.target;
      if (!target || !target.hasAttribute || !target.hasAttribute("data-config-enable")) return;
      const blockId = target.getAttribute("data-config-enable");
      const enabled = !!target.checked;
      const next = getBlocks(ctx.getState ? ctx.getState() : {}).map((b) =>
        b.id === blockId ? Object.assign({}, b, { enabled }) : b
      );
      if (typeof ctx.saveSimplesBlocks === "function") ctx.saveSimplesBlocks(next);
    });

    ctx.root.addEventListener("input", (ev) => {
      const target = ev.target;
      if (!target || !target.hasAttribute) return;
      if (target.hasAttribute("data-config-search")) {
        SIMPLES_STATE.searchQuery = target.value || "";
        renderConfigure(ctx, ctx.getState ? ctx.getState() : {});
      } else if (target.hasAttribute("data-simples-sim-input")) {
        SIMPLES_STATE.simPrompt = target.value || "";
      }
    });
  }

  ns.viewsSimples = {
    template,
    bind,
    render,
    renderConfigure,
    renderAvancadoPreview,
  };
})();
