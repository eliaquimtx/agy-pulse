// Shared full-parity UI engine for agy-pulse Side Panel (aux_pane.html) and Popup (hud.html).
// Uses loopback HTTP REST + SSE (/api/events) and maintains 100% feature parity with dashboard.html.
(function () {
  'use strict';

  const esc = (s) =>
    String(s ?? '').replace(/[&<>"']/g, (c) => ({
      '&': '&amp;',
      '<': '&lt;',
      '>': '&gt;',
      '"': '&quot;',
      "'": '&#39;',
    }[c]));

  const fmtK = (n) => {
    const val = Number(n) || 0;
    if (val >= 1_000_000) return `${(val / 1_000_000).toFixed(val % 1_000_000 === 0 ? 0 : 1)}M`;
    return `${Math.round(val / 1000)}k`;
  };

  function fmtSpDateTime(iso) {
    if (!iso) return '—';
    try {
      const d = new Date(iso);
      if (Number.isNaN(d.getTime())) return String(iso).slice(5, 16).replace('T', ' ');
      const parts = new Intl.DateTimeFormat('en-CA', {
        timeZone: 'America/Sao_Paulo',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        hour12: false,
      }).formatToParts(d);
      const m = Object.fromEntries(parts.map((p) => [p.type, p.value]));
      return `${m.month}-${m.day} ${m.hour}:${m.minute}`;
    } catch {
      return String(iso).slice(5, 16).replace('T', ' ');
    }
  }

  const maturityLabel = (m) => (m === 'reliable' ? 'Confiável' : m === 'partial' ? 'Parcial' : 'Aprendendo');
  const maturityClass = (m) => (m === 'reliable' ? 'badge-ok' : m === 'partial' ? 'badge-info' : 'badge-subtle');

  function formatChatCell(info, extraCount) {
    if (!info || (!info.conversation_id && !info.chat_short_id)) return '<span class="meta-label">—</span>';
    const fullId = String(info.conversation_id || '');
    const sid = String(info.chat_short_id || fullId.slice(0, 8));
    const title = String(info.chat_title || '').trim();
    const proj = String(info.project_name || '').trim();
    const repo = String(info.repo_name || '').trim();
    const primary = title || proj || repo || `Chat ${sid}`;
    const chips = [];
    if (proj && proj.toLowerCase() !== primary.toLowerCase()) {
      chips.push(`<span class="badge badge-subtle" style="font-size:9.5px;padding:1px 5px;" title="Projeto: ${esc(proj)}">📁 ${esc(proj)}</span>`);
    }
    if (repo && repo.toLowerCase() !== proj.toLowerCase()) {
      chips.push(`<span class="badge badge-subtle" style="font-size:9.5px;padding:1px 5px;" title="Repositório: ${esc(repo)}">⎇ ${esc(repo)}</span>`);
    } else if (repo && !proj) {
      chips.push(`<span class="badge badge-subtle" style="font-size:9.5px;padding:1px 5px;" title="Repositório: ${esc(repo)}">⎇ ${esc(repo)}</span>`);
    }
    chips.push(`<code style="font-size:9.5px;opacity:0.78;">${esc(sid)}</code>`);
    if (extraCount > 0) chips.push(`<span class="badge badge-subtle" style="font-size:9.5px;padding:1px 4px;">+${extraCount}</span>`);
    const tip = [
      title ? `Chat: ${title}` : '',
      proj ? `Projeto: ${proj}` : '',
      repo ? `Repo: ${repo}` : '',
      fullId ? `ID: ${fullId}` : '',
    ].filter(Boolean).join('\n');
    return `<div style="display:flex;flex-direction:column;gap:2px;max-width:175px;" title="${esc(tip)}">` +
      `<span style="font-weight:700;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${esc(primary)}</span>` +
      `<span style="display:flex;align-items:center;gap:4px;flex-wrap:wrap;line-height:1.2;">${chips.join('')}</span>` +
      `</div>`;
  }

  function formatAgentsCell(hasSub, subCount, subModels, taskSubCount, taskSubModels) {
    const tCount = Number(taskSubCount ?? -1);
    const tModels = Array.isArray(taskSubModels) ? taskSubModels.filter(Boolean) : [];
    const cModels = Array.isArray(subModels) ? subModels.filter(Boolean) : [];
    if (tCount > 0) {
      const mStr = (tModels.length ? tModels : cModels).join(', ') || 'modelo n/d';
      const tip = `Esta tarefa específica disparou ${tCount} subagente(s).\nModelo dos subagentes: ${mStr}`;
      return `<div style="display:flex;flex-direction:column;gap:2px;max-width:190px;" title="${esc(tip)}">` +
        `<span><span class="badge badge-info">Sub nesta tarefa (${tCount})</span></span>` +
        `<span style="font-size:10.5px;color:var(--muted-fg);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">Sub: <code>${esc(mStr)}</code></span>` +
        `</div>`;
    }
    if (hasSub || subCount > 0 || cModels.length > 0) {
      const n = Math.max(Number(subCount) || 0, cModels.length > 0 ? 1 : 0);
      const mStr = cModels.length ? cModels.join(', ') : 'modelo n/d';
      const isTaskCtx = tCount === 0;
      const badgeLbl = isTaskCtx ? `Chat c/ ${n} sub (outro turno)` : `Chat c/ ${n} sub`;
      const badgeCls = isTaskCtx ? 'badge-subtle' : 'badge-info';
      const tip = isTaskCtx
        ? `Esta tarefa rodou apenas no agente principal.\nO chat usou ${n} subagente(s) em outro turno (${mStr}) — custo não duplicado aqui.`
        : `Este chat lançou ${n} subagente(s) em paralelo.\nModelo dos subagentes: ${mStr}`;
      return `<div style="display:flex;flex-direction:column;gap:2px;max-width:200px;" title="${esc(tip)}">` +
        `<span><span class="badge ${badgeCls}">${esc(badgeLbl)}</span></span>` +
        `<span style="font-size:10px;color:var(--muted-fg);opacity:0.85;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">Sub: <code>${esc(mStr)}</code></span>` +
        `</div>`;
    }
    return '<span class="badge badge-subtle" title="Este chat rodou apenas o agente principal (sem subagentes).">Só principal</span>';
  }

  function formatModelCell(modelId, modelsSequence, distinctCount) {
    const seq = Array.isArray(modelsSequence) ? modelsSequence.filter(Boolean) : [];
    const dCount = Number(distinctCount || (seq.length ? new Set(seq).size : 1));
    if (dCount > 1 && seq.length > 1) {
      const extra = dCount - 1;
      const seqStr = seq.join(' → ');
      return `<span title="Troca de modelo durante a tarefa (cada passo precificado pelo modelo real):\n${esc(seqStr)}">${esc(modelId)} <span class="badge badge-warn" style="font-size:9.5px;padding:1px 5px;">+${extra} mod</span></span>`;
    }
    return esc(modelId || '—');
  }

  function formatTaskCell(taskObj, archetype) {
    const t = (taskObj && typeof taskObj === 'object') ? taskObj : { prompt_preview: taskObj };
    const prompt = String(t.effective_prompt || t.prompt_preview || '').trim();
    const inherited = Boolean(t.prompt_inherited);
    const parentSeq = t.parent_task_seq ? `#${t.parent_task_seq}` : '';
    const arch = String(archetype || t.task_archetype || 'chat');
    if (!prompt) {
      return `<span class="badge badge-subtle">${esc(arch)}</span>`;
    }
    const icon = inherited ? '↳' : '💬';
    const head = inherited
      ? `↳ Continuação do prompt ${parentSeq ? `(${parentSeq})` : 'anterior'}`
      : 'Prompt da tarefa';
    return `<span class="task-tip-wrap" tabindex="0">` +
      `<span class="badge badge-subtle">${esc(arch)}</span>` +
      `<span class="task-tip-icon" aria-hidden="true">${icon}</span>` +
      `<span class="task-tip-pop" role="tooltip">` +
      `<div class="task-tip-pop-head">${esc(head)}</div>` +
      `<div>${esc(prompt)}</div>` +
      `</span></span>`;
  }

  function getFetchFn() {
    if (window.sidecar && typeof window.sidecar.fetch === 'function') {
      return window.sidecar.fetch.bind(window.sidecar);
    }
    return fetch;
  }

  async function apiGet(path) {
    if (window.antigravity && typeof window.antigravity.api === 'function') {
      try {
        const res = await window.antigravity.api(path, { method: 'GET' });
        if (res && typeof res === 'object') return res;
      } catch {
        // Fallback to loopback fetch
      }
    }
    const r = await getFetchFn()(path, { cache: 'no-store' });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return r.json();
  }

  async function apiPost(path, body) {
    if (window.antigravity && typeof window.antigravity.api === 'function') {
      try {
        const res = await window.antigravity.api(path, { method: 'POST', body: body || {} });
        if (res && typeof res === 'object') return res;
      } catch {
        // Fallback to loopback fetch
      }
    }
    const r = await getFetchFn()(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {}),
    });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    return r.json();
  }

  function playNotifSound(preset, volume) {
    try {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      const ctx = new Ctx();
      const vol = Math.max(0.01, Math.min(0.25, (Number(volume ?? 0.5) || 0.5) * 0.18));
      const tone = (freq1, freq2, start, dur, type) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = type || 'sine';
        osc.frequency.setValueAtTime(freq1, ctx.currentTime + start);
        if (freq2 && freq2 !== freq1) osc.frequency.exponentialRampToValueAtTime(freq2, ctx.currentTime + start + dur * 0.6);
        gain.gain.setValueAtTime(vol, ctx.currentTime + start);
        gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + start + dur);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(ctx.currentTime + start);
        osc.stop(ctx.currentTime + start + dur + 0.02);
      };
      if (preset === 'ping') {
        tone(1046, 1318, 0, 0.22, 'sine');
      } else if (preset === 'double') {
        tone(740, 740, 0, 0.11, 'triangle');
        tone(988, 988, 0.14, 0.16, 'triangle');
      } else if (preset === 'alert') {
        tone(440, 330, 0, 0.16, 'sawtooth');
        tone(330, 262, 0.18, 0.2, 'sawtooth');
      } else {
        tone(660, 880, 0, 0.24, 'sine');
      }
    } catch {
      // ignore blocked audio
    }
  }

  function buildFullTemplate(surface) {
    const popupBtnHtml =
      surface === 'aux'
        ? '<button id="btn-popup" class="btn btn-primary btn-sm" type="button">Abrir/Fixar Popup</button>'
        : '';
    return `
    <div class="pulse-full-shell">
      <header class="hero" style="display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;margin-bottom:10px;">
        <div>
          <h1 style="margin:0;font-size:20px;letter-spacing:-0.02em;">Agy <span class="gradient-text">Pulse</span></h1>
          <div id="hero-sub" class="meta-label">Telemetria • Cota % • Bandit Adaptativo • Longo Prazo</div>
        </div>
        <div class="actions" style="display:flex;flex-wrap:wrap;align-items:center;gap:6px;">
          <button id="btn-theme-toggle" class="btn btn-sm" type="button" title="Alternar tema (Claro / Escuro)">🌙</button>
          <button id="btn-notif-bell" class="notif-bell-btn" type="button" aria-label="Central de Notificações">
            <span>🔔</span><span>Alertas</span><span id="notif-bell-badge" class="notif-bell-badge zero">0</span>
          </button>
          <button id="btn-refresh" class="btn btn-sm" type="button">Atualizar</button>
          <button id="btn-restart-plugin" class="btn btn-sm" type="button" title="Reinicia o sidecar e recarrega a UI para aplicar atualizações sem desativar o plugin">↻ Reiniciar</button>
          ${popupBtnHtml}
        </div>
      </header>

      <nav class="nav-tabs" role="tablist" aria-label="Seções do Agy Pulse">
        <button class="nav-tab" role="tab" data-tab="now" aria-selected="true" type="button">Agora</button>
        <button class="nav-tab" role="tab" data-tab="predict" aria-selected="false" type="button">Previsões</button>
        <button class="nav-tab" role="tab" data-tab="rec" aria-selected="false" type="button">Recomendações</button>
        <button class="nav-tab" role="tab" data-tab="explore" aria-selected="false" type="button">Explorar</button>
        <button class="nav-tab" role="tab" data-tab="longterm" aria-selected="false" type="button">Longo Prazo</button>
        <button class="nav-tab" role="tab" data-tab="accounts" aria-selected="false" type="button">Contas</button>
        <button class="nav-tab" role="tab" data-tab="settings" aria-selected="false" type="button">Configurações</button>
        <button class="nav-tab" role="tab" data-tab="methodology" aria-selected="false" type="button">Metodologia</button>
      </nav>

      <!-- TAB 1: AGORA -->
      <section id="pane-now" class="tab-pane active" role="tabpanel">
        <div id="live-advisory-banner" class="banner banner-ok" style="display:none;" role="status">
          <div style="display:flex;flex-direction:column;gap:3px;">
            <span class="meta-label">Recomendação ao Vivo (Tarefa Atual)</span>
            <div id="live-advisory-text" style="font-size:12.5px;font-weight:600;"></div>
          </div>
          <span id="live-advisory-badge" class="badge">Alinhado</span>
        </div>

        <div id="quota-anomaly-banner" class="banner banner-warn" style="display:none;" role="alert">
          <div style="display:flex;flex-direction:column;gap:3px;">
            <span class="meta-label">Atividade Detectada Após Cota 0%</span>
            <div id="quota-anomaly-text" style="font-size:12px;"></div>
          </div>
          <div class="actions" style="display:flex;gap:6px;flex-wrap:wrap;">
            <button id="btn-anomaly-switch" class="btn btn-primary btn-sm" type="button">Foi Troca de Conta</button>
            <button id="btn-anomaly-reset" class="btn btn-accent btn-sm" type="button">Reset Antecipado</button>
          </div>
        </div>

        <section class="kpi-row" aria-label="KPIs Globais">
          <div class="glass-card hover-glow kpi-card">
            <div class="meta-label">Horas Ativas <span id="tip-hours" class="info-tip" tabindex="0" data-tip="Tempo real somando intervalos entre tarefas consecutivas até o corte de ociosidade (padrão 10 min).">?</span></div>
            <div id="kpi-hours" class="kpi-val tabular-nums">0.0h</div>
            <div id="kpi-sessions" class="meta-label tabular-nums">0 sessões</div>
          </div>
          <div class="glass-card hover-glow kpi-card">
            <div class="meta-label">Tarefas <span id="tip-tasks" class="info-tip" tabindex="0" data-tip="Total de turnos USER_INPUT registrados no banco local.">?</span></div>
            <div id="kpi-tasks" class="kpi-val tabular-nums">0</div>
            <div id="kpi-autonomy" class="meta-label tabular-nums">Autonomia: —</div>
          </div>
          <div class="glass-card hover-glow kpi-card">
            <div class="meta-label">Economia Acumulada <span id="tip-savings" class="info-tip" tabindex="0" data-tip="Cálculo contrafactual: custo do modelo baseline do pool menos o custo real em $ e % da cota 5h.">?</span></div>
            <div id="kpi-savings" class="kpi-val tabular-nums">$0.00</div>
            <div id="kpi-usd" class="meta-label tabular-nums">Total eq.: $0.00</div>
          </div>
          <div class="glass-card hover-glow kpi-card">
            <div class="meta-label">Acerto de 1ª <span id="tip-firstpass" class="info-tip" tabindex="0" data-tip="Percentual de tarefas concluídas com 0 erros de ferramenta e sem correção manual.">?</span></div>
            <div id="kpi-firstpass" class="kpi-val tabular-nums">100%</div>
            <div id="kpi-cache" class="meta-label tabular-nums">Cache hit: 0%</div>
          </div>
        </section>

        <section class="glass-card hover-glow card" aria-label="Cota Estimada ao Vivo">
          <div class="row">
            <span class="meta-label">Cota Estimada ao Vivo (Clique para calibrar)</span>
            <span id="live-quota-acc" class="badge badge-subtle">acc-1</span>
          </div>
          <div id="live-quota-grid" class="quota-grid"></div>
        </section>

        <section id="agora-pred-strip" class="pred-kpi-strip" aria-label="KPIs Preditivos" style="display:none;">
          <div class="pred-kpi-card">
            <span class="meta-label">Runway P50–P85</span>
            <div id="agora-pred-runway" class="tabular-nums" style="font-size:13px;font-weight:700;">—</div>
            <div id="agora-pred-runway-sub" style="font-size:10.5px;color:var(--muted-fg);">—</div>
          </div>
          <div class="pred-kpi-card">
            <span class="meta-label">Envelope 5h vs Semanal</span>
            <div id="agora-pred-envelope" class="tabular-nums" style="font-size:13px;font-weight:700;">—</div>
            <div id="agora-pred-envelope-sub" style="font-size:10.5px;color:var(--muted-fg);">—</div>
          </div>
          <div class="pred-kpi-card">
            <span class="meta-label">Saúde do Chat</span>
            <div id="agora-pred-chat" class="tabular-nums" style="font-size:13px;font-weight:700;">—</div>
            <div style="display:flex;align-items:center;justify-content:space-between;gap:6px;margin-top:2px;">
              <span id="agora-pred-chat-sub" style="font-size:10.5px;color:var(--muted-fg);">—</span>
              <button id="btn-agora-open-sim" class="btn btn-xs" type="button" style="color:var(--pred-accent);border-color:var(--pred-border);">Abrir Simulador →</button>
            </div>
          </div>
        </section>

        <section id="pool-concurrency-card" class="glass-card hover-glow card" aria-label="Concorrência e Ritmo do Pool" style="display:none;">
          <div class="row">
            <div>
              <span class="meta-label">Concorrência &amp; Ritmo do Pool (15 min)</span>
              <div id="pool-conc-summary" class="tabular-nums" style="font-size:11.5px;margin-top:2px;">—</div>
            </div>
            <span id="pool-conc-badge" class="badge badge-subtle">Calmo</span>
          </div>
          <div id="pool-conc-grid" class="quota-grid" style="margin-top:6px;"></div>
          <div id="pool-conc-isolation" class="meta-label" style="display:none;margin-top:6px;padding:5px 8px;border-radius:6px;background:rgba(148,163,184,0.12);color:var(--fg);"></div>
          <div id="pool-conc-spillover" class="meta-label" style="display:none;margin-top:6px;padding:5px 8px;border-radius:6px;background:rgba(59,130,246,0.12);color:var(--fg);"></div>
        </section>

        <section class="glass-card hover-glow card" aria-label="Timeline de Sessões">
          <div class="row">
            <span class="meta-label">Timeline de Sessões &amp; Trocas de Conta</span>
            <div class="actions" style="display:flex;gap:4px;">
              <button class="btn btn-xs zoom-btn" data-zoom="24h" type="button">24h</button>
              <button class="btn btn-xs btn-primary zoom-btn" data-zoom="7d" type="button">7d</button>
              <button class="btn btn-xs zoom-btn" data-zoom="30d" type="button">30d</button>
            </div>
          </div>
          <svg id="timeline-svg" viewBox="0 0 800 100" style="width:100%;height:100px;display:block;"></svg>
        </section>

        <div class="grid-2">
          <section class="glass-card hover-glow card" aria-label="Chat Atual — Contexto">
            <div class="row">
              <span class="meta-label">Chat Atual — Janela &amp; Meta /compact</span>
              <span id="chat-ctx-ratio" class="badge tabular-nums">0k / 1M</span>
            </div>
            <div class="chat-picker-bar" style="display:flex;align-items:center;gap:6px;flex-wrap:nowrap;">
              <select id="chat-switcher-sel" class="select" style="flex:1;min-width:0;font-size:11.5px;padding:4px 8px;" aria-label="Selecionar chat"></select>
              <button id="chat-pin-btn" class="btn btn-xs" type="button" style="white-space:nowrap;flex-shrink:0;" title="Acompanhando o chat aberto. Clique para fixar este chat apenas nesta tela.">📌 Fixar</button>
            </div>
            <div id="chat-ctx-identity" style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;font-size:12px;"></div>
            <div id="chat-ctx-sub" class="meta-label tabular-nums">Meta /compact: 150k · Teto operacional: 256k</div>
            <div class="progress-track"><div id="chat-ctx-bar" class="progress-fill" style="width:0%"></div></div>
            <div id="chat-dot-grid" class="dot-grid" aria-label="Grid proporcional de contexto"></div>
            <div class="ctx-legend">
              <span class="ctx-legend-item"><span class="ctx-swatch" style="background:var(--primary)"></span>0–50% Saudável</span>
              <span class="ctx-legend-item"><span class="ctx-swatch" style="background:var(--status-warn)"></span>50–75% Atenção</span>
              <span class="ctx-legend-item"><span class="ctx-swatch" style="background:var(--status-danger)"></span>≥75% Compactar</span>
              <span class="ctx-legend-item"><span class="ctx-swatch" style="background:var(--card-muted)"></span>Livre</span>
            </div>
            <div class="kpi-grid-3">
              <div class="kpi-mini"><div class="meta-label">Compactions</div><div id="chat-kpi-compactions" class="kpi-mini-val tabular-nums">0</div></div>
              <div class="kpi-mini"><div class="meta-label">Cache Hit</div><div id="chat-kpi-cache" class="kpi-mini-val tabular-nums">0%</div></div>
              <div class="kpi-mini"><div class="meta-label">Economia</div><div id="chat-kpi-savings" class="kpi-mini-val tabular-nums">$0.00</div></div>
            </div>
            <div id="context-breakdown-box" style="display:flex;flex-direction:column;gap:4px;margin-top:6px;"></div>
            <div id="context-heavy-files" style="display:flex;flex-direction:column;gap:3px;margin-top:4px;"></div>
          </section>

          <section class="glass-card hover-glow card" aria-label="Últimas Tarefas">
            <div class="row">
              <span class="meta-label">Últimas Tarefas (% Cota 5h · USD)</span>
            </div>
            <div id="chat-conv-badge" class="chat-meta-strip">—</div>
            <div id="chat-task-list" class="task-list"><div class="meta-label">Nenhuma tarefa registrada ainda.</div></div>
          </section>
        </div>
      </section>

      <!-- TAB: PREVISÕES -->
      <section id="pane-predict" class="tab-pane" role="tabpanel">
        <section class="glass-card card" aria-label="Simulador Pré-Voo">
          <div class="row">
            <div>
              <span class="meta-label">Simulador Pré-Voo (Camada A/B Local + Camada C Opt-in)</span>
              <div style="font-size:11.5px;color:var(--muted-fg);">Estime custo, tokens e impacto na cota antes de enviar o prompt.</div>
            </div>
            <div class="preset-bar" style="gap:4px;">
              <button class="preset-btn active" type="button" data-sim-mode="single">Prompt Único</button>
              <button class="preset-btn" type="button" data-sim-mode="batch">Bloco/Lista</button>
              <button class="preset-btn" type="button" data-sim-mode="concurrency">+N Chats</button>
            </div>
          </div>
          <textarea id="sim-prompt-input" class="input" rows="3" placeholder="Cole seu prompt, lista de blocos (1 por linha) ou cenário de concorrência..." style="width:100%;resize:vertical;font-family:inherit;font-size:12px;"></textarea>
          <div class="filter-grid">
            <label style="font-size:11px;color:var(--muted-fg);">Projeto
              <select id="sim-project" class="select" style="width:100%;margin-top:3px;"><option value="">Auto / Global</option></select>
            </label>
            <label style="font-size:11px;color:var(--muted-fg);">Contexto
              <select id="sim-context-preset" class="select" style="width:100%;margin-top:3px;">
                <option value="fresh">Novo (0%)</option>
                <option value="mid">Médio (45%)</option>
                <option value="heavy">Pesado (80%)</option>
              </select>
            </label>
            <label style="font-size:11px;color:var(--muted-fg);">Categoria
              <select id="sim-category" class="select" style="width:100%;margin-top:3px;">
                <option value="">Auto</option>
                <option value="plan_design">Planejamento / Arquitetura</option>
                <option value="ui_frontend">Frontend / UI</option>
                <option value="backend_logic">Backend / Lógica</option>
                <option value="db_schema">Banco / Schema</option>
                <option value="deploy_infra">Deploy / Infra</option>
                <option value="test_verify">Testes / Verificação</option>
                <option value="git_release">Git / Release</option>
                <option value="debug_fix">Debug / Correção</option>
              </select>
            </label>
            <label style="font-size:11px;color:var(--muted-fg);">Escala
              <select id="sim-scale" class="select" style="width:100%;margin-top:3px;">
                <option value="">Auto</option>
                <option value="S">S (Pequena)</option>
                <option value="M">M (Média)</option>
                <option value="L">L (Grande)</option>
                <option value="XL">XL (Muito grande)</option>
              </select>
            </label>
            <label style="font-size:11px;color:var(--muted-fg);">Execução
              <select id="sim-mode" class="select" style="width:100%;margin-top:3px;">
                <option value="auto">Auto</option>
                <option value="single">Single</option>
                <option value="subagent">Subagent</option>
                <option value="orchestrator">Orchestrator</option>
                <option value="swarm">Swarm</option>
              </select>
            </label>
          </div>
          <div id="sim-conc-row" class="filter-grid" style="display:none;">
            <label style="font-size:11px;color:var(--muted-fg);">Chats adicionais (+N)
              <input id="sim-extra-chats" class="input tabular-nums" type="number" min="1" max="12" value="2" style="width:100%;margin-top:3px;" />
            </label>
            <label style="font-size:11px;color:var(--muted-fg);">Pool alvo
              <select id="sim-conc-pool" class="select" style="width:100%;margin-top:3px;">
                <option value="gemini">Gemini</option>
                <option value="claude_gpt">Claude / GPT</option>
              </select>
            </label>
            <label style="font-size:11px;color:var(--muted-fg);">Tier dos chats
              <select id="sim-conc-tier" class="select" style="width:100%;margin-top:3px;">
                <option value="T1">T1 (Heavy)</option>
                <option value="T2" selected>T2 (Balanced)</option>
                <option value="T3">T3 (Fast)</option>
              </select>
            </label>
          </div>
          <div class="row">
            <div style="display:flex;gap:6px;flex-wrap:wrap;">
              <button id="btn-sim-run" class="btn btn-primary btn-xs" type="button">Simular (0 tokens)</button>
              <button id="btn-sim-llm" class="btn btn-xs" type="button" style="border-color:var(--pred-border);color:var(--pred-accent);">✨ Refinar c/ LLM</button>
            </div>
            <span id="sim-status" class="status-line"></span>
          </div>
          <div id="sim-result-box" style="display:none;flex-direction:column;gap:8px;margin-top:4px;"></div>
        </section>

        <div class="grid-2">
          <section class="glass-card card" aria-label="Runway e Burn-down">
            <div class="row">
              <span class="meta-label">Runway P50–P85 por Pool</span>
              <span id="pred-runway-badge" class="pred-pill">—</span>
            </div>
            <div id="pred-runway-grid" style="display:flex;flex-direction:column;gap:8px;"></div>
            <span class="meta-label" style="margin-top:6px;">Burn-down dos Planos Ativos</span>
            <div id="pred-burndown-list" style="display:flex;flex-direction:column;gap:5px;font-size:11.5px;"></div>
          </section>

          <section class="glass-card card" aria-label="Pacing e Sobra Multi-Conta">
            <div class="row">
              <span class="meta-label">Pacing, Sobra ("Use ou Perca") &amp; Spillover</span>
              <span id="pred-pacing-badge" class="badge badge-subtle">—</span>
            </div>
            <div id="pred-pacing-box" style="display:flex;flex-direction:column;gap:6px;font-size:11.5px;"></div>
          </section>
        </div>

        <section class="glass-card card" aria-label="Perfis por Projeto e Auto-Validação">
          <div class="row">
            <div>
              <span class="meta-label">Perfis por Projeto × Categoria &amp; Auto-Validação</span>
              <div id="pred-accuracy-summary" style="font-size:11.5px;color:var(--muted-fg);">—</div>
            </div>
            <button id="btn-pred-refine-history" class="btn btn-xs" type="button" style="border-color:var(--pred-border);color:var(--pred-accent);">✨ Refinar priors históricos</button>
          </div>
          <div id="pred-profiles-table" class="table-wrap"></div>
          <div id="pred-accuracy-box" class="table-wrap" style="margin-top:6px;"></div>
        </section>
      </section>

      <!-- TAB 2: RECOMENDAÇÕES -->
      <section id="pane-rec" class="tab-pane" role="tabpanel">
        <section class="glass-card hover-glow card" aria-label="Guia Automático em 3 Níveis">
          <div class="row">
            <span class="meta-label">Guia Automático Hierárquico (HierTS + BwK)</span>
            <div style="display:flex;align-items:center;gap:4px;flex-wrap:wrap;" role="group" aria-label="Nível de granularidade">
              <button class="preset-btn rec-level-btn" data-rec-level="task_category" type="button" title="Nível 1: recomendação para a tarefa inteira (todos os passos + execuções)">N1 · Tarefa</button>
              <button class="preset-btn rec-level-btn active" data-rec-level="step_category" type="button" title="Nível 2: recomendação por tipo de passo do checklist">N2 · Passo</button>
              <button class="preset-btn rec-level-btn" data-rec-level="archetype" type="button" title="Nível 3: recomendação granular por arquétipo de execução">N3 · Arquétipo</button>
            </div>
          </div>
          <div id="rec-guide-subtitle" style="font-size:11.5px;color:var(--muted-fg);">Clique em qualquer card para ver de onde veio a recomendação (evidência direta, shrinkage hierárquico e pressão BwK).</div>
          <div id="archetype-guide-grid" class="guide-grid"></div>
        </section>

        <section id="recommendations-hub" class="glass-card hover-glow card" aria-label="Simulador e Evidência do Bandit">
          <div class="row">
            <span class="meta-label">Detalhes &amp; Simulador (Bandit + BwK)</span>
            <span id="bandit-progress-badge" class="badge badge-subtle tabular-nums">0 / 25 tarefas</span>
          </div>
          <div class="filter-grid">
            <select id="rec-archetype" class="select" aria-label="Arquétipo">
              <option value="code_edit">Arquétipo: code_edit</option>
              <option value="debug">Arquétipo: debug</option>
              <option value="refactor">Arquétipo: refactor</option>
              <option value="plan">Arquétipo: plan</option>
              <option value="research">Arquétipo: research</option>
              <option value="review">Arquétipo: review</option>
              <option value="ops">Arquétipo: ops</option>
              <option value="chat">Arquétipo: chat</option>
            </select>
            <div style="display:flex;align-items:center;gap:4px;">
              <select id="rec-ctx" class="select" style="flex:1;" aria-label="Tamanho do contexto">
                <option value="30000">Contexto &lt;60k (small)</option>
                <option value="100000">Contexto 60–150k (medium)</option>
                <option value="180000">Contexto &gt;150k (large)</option>
              </select>
              <span class="info-tip" tabindex="0" data-tip="Em chats longos, cada turno reenvia o histórico e eleva a queima de cota. O Bandit usa pooling hierárquico.">?</span>
            </div>
            <button id="btn-run-rec" class="btn btn-primary btn-sm" type="button">Atualizar</button>
          </div>
          <div id="bandit-evidence" class="rec-card">
            <div class="row">
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                <strong id="rec-model-name" style="font-size:15px;">—</strong>
                <span id="rec-tier-badge" class="badge">T2</span>
                <span id="rec-pool-badge" class="badge badge-subtle">Pool Gemini</span>
                <span id="rec-maturity-badge" class="badge badge-subtle">Aprendendo</span>
              </div>
              <span id="rec-savings-badge" class="badge badge-ok tabular-nums">—</span>
            </div>
            <div id="rec-evidence-text" style="font-size:12px;line-height:1.45;">Carregando evidências...</div>
            <div id="rec-explain-box" style="display:none;margin-top:4px;padding:8px 10px;border-radius:10px;background:var(--background);border:1px solid var(--border);font-size:11.5px;flex-direction:column;gap:5px;"></div>
            <div id="rec-cold-start" style="font-size:11.5px;color:var(--muted-fg);"></div>
          </div>
          <div class="table-wrap">
            <table class="table">
              <thead>
                <tr><th>#</th><th>Modelo</th><th>Tier</th><th>Pool</th><th>N</th><th>Acerto 1ª</th><th>% 5h / Tarefa</th><th>% / Acerto</th><th>Acertos (~h) / Ciclo</th><th>$ / Tarefa</th></tr>
              </thead>
              <tbody id="bandit-ranking-body"><tr><td colspan="10" class="meta-label">Sem dados.</td></tr></tbody>
            </table>
          </div>
        </section>

        <section id="pareto-frontier-card" class="glass-card hover-glow card" aria-label="Fronteira de Pareto" style="display:none;">
          <div class="row">
            <div>
              <span class="meta-label">Fronteira de Pareto — Individual vs. Orchestrator</span>
              <div class="meta-label" style="font-size:10.5px;margin-top:2px;">● Individual · ◆ Orchestrator · ▲ Swarm</div>
            </div>
          </div>
          <svg id="pareto-svg" viewBox="0 0 600 200" style="width:100%;height:190px;display:block;margin-top:6px;"></svg>
          <div id="pareto-orch-summary" class="meta-label" style="margin-top:5px;display:none;"></div>
        </section>
      </section>

      <!-- TAB 3: EXPLORAR -->
      <section id="pane-explore" class="tab-pane" role="tabpanel">
        <section class="glass-card hover-glow card" aria-label="Explorar Tarefas">
          <div class="row">
            <span class="meta-label">Explorar Tarefas &amp; Feedback</span>
            <span id="explore-summary" class="badge badge-subtle tabular-nums">0 tarefas</span>
          </div>
          <div class="preset-bar" style="justify-content:space-between;flex-wrap:wrap;gap:6px;">
            <div style="display:flex;align-items:center;gap:4px;flex-wrap:wrap;">
              <span class="meta-label" style="margin-right:4px;">Período:</span>
              <button class="preset-btn exp-preset" data-period="today" type="button">Hoje</button>
              <button class="preset-btn exp-preset" data-period="7d" type="button">7 dias</button>
              <button class="preset-btn exp-preset active" data-period="30d" type="button">30 dias</button>
              <button class="preset-btn exp-preset" data-period="all" type="button">Tudo</button>
            </div>
            <div style="display:flex;align-items:center;gap:4px;">
              <span class="meta-label" style="margin-right:2px;">Visão:</span>
              <button id="exp-view-grouped" class="preset-btn exp-view-btn active" data-view="grouped" type="button">Por Tarefa (Árvore)</button>
              <button id="exp-view-flat" class="preset-btn exp-view-btn" data-view="flat" type="button">Lista Plana</button>
            </div>
          </div>
          <div class="filter-grid">
            <input id="exp-task-q" class="input" type="search" placeholder="Filtrar por tarefa, passo ou chat..." style="min-width:190px;grid-column:span 2;" />
            <select id="exp-period" class="select"><option value="today">Hoje</option><option value="7d">7 dias</option><option value="30d" selected>30 dias</option><option value="all">Tudo</option></select>
            <select id="exp-account" class="select"><option value="">Todas contas</option></select>
            <select id="exp-project" class="select"><option value="">Todos projetos</option></select>
            <select id="exp-model" class="select"><option value="">Todos modelos</option></select>
            <select id="exp-tier" class="select"><option value="">Todos tiers</option><option value="T1">T1</option><option value="T2">T2</option><option value="T3">T3</option><option value="T4">T4</option></select>
            <select id="exp-pool" class="select"><option value="">Todos pools</option><option value="gemini">Gemini</option><option value="claude_gpt">Claude/GPT</option></select>
            <select id="exp-arch" class="select"><option value="">Todos arq.</option><option value="code_edit">code_edit</option><option value="debug">debug</option><option value="refactor">refactor</option><option value="plan">plan</option><option value="research">research</option><option value="review">review</option><option value="ops">ops</option><option value="chat">chat</option></select>
            <label style="display:flex;align-items:center;gap:5px;font-size:12px;"><input id="exp-errors" type="checkbox" /> Só erros</label>
          </div>
          <div id="explore-hier" style="display:flex;flex-direction:column;gap:8px;margin-top:8px;padding-bottom:60px;"></div>
          <div id="explore-flat-wrap" class="table-wrap" style="display:none;padding-bottom:90px;">
            <table class="table">
              <thead><tr><th>Data</th><th>Chat / Repo / ID</th><th>Agentes</th><th>Tarefa</th><th>Modelo</th><th>Cota / $</th><th>Nota</th></tr></thead>
              <tbody id="explore-body"><tr><td colspan="7" class="meta-label">Carregando...</td></tr></tbody>
            </table>
          </div>
        </section>
      </section>

      <!-- TAB 4: LONGO PRAZO -->
      <section id="pane-longterm" class="tab-pane" role="tabpanel">
        <section class="glass-card hover-glow card" aria-label="Análise de Longo Prazo">
          <div class="row">
            <span class="meta-label">Evolução de Custo, Economia &amp; Autonomia</span>
            <div class="actions" style="display:flex;gap:4px;">
              <button class="btn btn-xs lt-horizon" data-horizon="3m" type="button">3m</button>
              <button class="btn btn-xs lt-horizon" data-horizon="6m" type="button">6m</button>
              <button class="btn btn-xs btn-primary lt-horizon" data-horizon="12m" type="button">12m</button>
              <button id="btn-run-rollup" class="btn btn-xs" type="button">Rollup 90d</button>
            </div>
          </div>
          <div class="kpi-row">
            <div class="kpi-mini"><div class="meta-label">Tarefas no Período</div><div id="lt-tasks" class="kpi-mini-val tabular-nums">0</div></div>
            <div class="kpi-mini"><div class="meta-label">USD Equivalente</div><div id="lt-usd" class="kpi-mini-val tabular-nums">$0.00</div></div>
            <div class="kpi-mini"><div class="meta-label">Economia Acumulada</div><div id="lt-savings" class="kpi-mini-val tabular-nums">$0.00</div></div>
            <div class="kpi-mini"><div class="meta-label">Acerto de 1ª</div><div id="lt-fp" class="kpi-mini-val tabular-nums">100%</div></div>
          </div>
          <svg id="lt-chart-svg" viewBox="0 0 800 140" style="width:100%;height:140px;display:block;"></svg>
          <div class="table-wrap" style="margin-top:8px;">
            <table class="table">
              <thead><tr><th>Mês</th><th>Tarefas</th><th>Horas</th><th>USD Eq.</th><th>Economia</th><th>Esgotamentos</th></tr></thead>
              <tbody id="lt-table-body"><tr><td colspan="6" class="meta-label">Sem histórico ainda.</td></tr></tbody>
            </table>
          </div>
          <div id="lt-rollup-status" class="status-line"></div>
        </section>
      </section>

      <!-- TAB 5: CONTAS -->
      <section id="pane-accounts" class="tab-pane" role="tabpanel">
        <section class="glass-card hover-glow card" aria-label="Contas e Calibração">
          <div class="row">
            <span class="meta-label">Contas &amp; Calibração de Cota <span id="accounts-active-badge" class="badge badge-subtle" style="margin-left:6px;">—</span></span>
            <button id="btn-open-qcal" class="btn btn-primary btn-xs" type="button">Calibração Rápida</button>
          </div>
          <div id="accounts-list" style="display:flex;flex-wrap:wrap;gap:6px;"></div>
          <div class="filter-grid">
            <select id="switch-target" class="select" aria-label="Conta alvo"></select>
            <button id="btn-switch-acc" class="btn btn-sm" type="button">Trocar Conta</button>
            <select id="exhaust-pool" class="select"><option value="gemini">Pool: Gemini</option><option value="claude_gpt">Pool: Claude/GPT</option></select>
            <select id="exhaust-win" class="select"><option value="5h">Janela 5h</option><option value="weekly">Janela Semanal</option></select>
            <button id="btn-exhaust" class="btn btn-accent btn-sm" type="button">Cota acabou → Trocar</button>
            <input id="cal-pct" class="input tabular-nums" type="number" min="0" max="100" value="80" aria-label="Cota %" />
            <input id="cal-reset" class="input" type="text" placeholder="Reset: 4h30 ou 19:30" title="Opcional: em quanto tempo reseta (ex: 4h30, 5d 12h, 19:30). Se vazio, mantém atual ou conta ao descer." aria-label="Tempo até reset" style="min-width:138px;" />
            <button id="btn-cal" class="btn btn-sm" type="button">Calibrar</button>
          </div>
        </section>

        <section class="glass-card hover-glow card" aria-label="Histórico de Calibrações">
          <div class="row" style="align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
            <span class="meta-label">Histórico de Calibrações de Cota (EWMA por Intervalo)</span>
            <button id="btn-toggle-live-inf" class="btn btn-xs" type="button" style="display:none;" title="Mostrar ou ocultar estimativas ao vivo (opcional: o algoritmo já avalia automaticamente quando você faz um registro manual)">Ver inferências ao vivo (0)</button>
          </div>
          <div id="cal-inference-summary" style="display:none;margin:6px 0 8px;padding:8px 10px;border-radius:10px;border:1px solid var(--border);background:var(--card-muted);font-size:11.5px;"></div>
          <div class="table-wrap">
            <table class="table">
              <thead><tr><th>Horário (SP)</th><th>Conta</th><th>Chat / Projeto / Repo / ID</th><th>Subagentes (Chat)</th><th>Pool / Janela</th><th>Origem</th><th>Antes → Agora (Δ%)</th><th>Tarefas &amp; Modelos</th><th>$ Intervalo</th><th>EWMA</th><th>Ação</th></tr></thead>
              <tbody id="cal-history-body"><tr><td colspan="11" class="meta-label">Nenhuma calibração registrada ainda.</td></tr></tbody>
            </table>
          </div>
        </section>
      </section>

      <!-- TAB 6: CONFIGURAÇÕES -->
      <section id="pane-settings" class="tab-pane" role="tabpanel">
        <div class="grid-2">
          <section class="glass-card hover-glow card" aria-label="Matriz de Modelos">
            <div class="row">
              <span class="meta-label">Matriz de Modelos (T1–T4)</span>
              <span id="matrix-ttl-badge" class="badge badge-ok">OK</span>
            </div>
            <div id="tiers-list" style="display:flex;flex-direction:column;gap:5px;font-size:12px;"></div>
            <div class="actions" style="display:flex;flex-wrap:wrap;gap:6px;">
              <button id="btn-refresh-models" class="btn btn-accent btn-sm" type="button">Pesquisar modelos novos</button>
              <button id="btn-sync-prices" class="btn btn-sm" type="button">Sincronizar Preços</button>
              <button id="btn-copy-refresh" class="btn btn-xs" type="button" style="display:none;">Copiar Prompt</button>
            </div>
            <div id="refresh-models-out" class="status-line"></div>
          </section>

          <section class="glass-card hover-glow card" aria-label="Configurações Gerais">
            <span class="meta-label">Configurações Gerais</span>
            <div class="row">
              <label style="font-size:12px;"><input id="set-autoLaunchPopup" type="checkbox" /> Auto-launch Popup</label>
              <label style="font-size:12px;"><input id="set-globalHotkeyEnabled" type="checkbox" /> Atalho Global</label>
            </div>
            <div class="filter-grid">
              <input id="set-globalHotkey" class="input" type="text" placeholder="Ctrl+Alt+P" />
              <select id="set-inlineFooterMode" class="select">
                <option value="off">Rodapé: off</option>
                <option value="alerts_only">Rodapé: alerts_only</option>
                <option value="always">Rodapé: always</option>
              </select>
              <select id="set-lambdaProfile" class="select">
                <option value="economic">λ Econômico</option>
                <option value="balanced">λ Equilibrado</option>
                <option value="max_quality">λ Qualidade</option>
              </select>
              <select id="set-proactiveNotificationMode" class="select">
                <option value="off">Notif.: Desligada</option>
                <option value="strong_mismatch">Notif.: Desalinhamento forte</option>
                <option value="always">Notif.: Sempre</option>
              </select>
              <select id="set-themeMode" class="select" aria-label="Tema da interface">
                <option value="system">Tema: Sistema</option>
                <option value="light">Tema: Claro</option>
                <option value="dark">Tema: Escuro</option>
              </select>
            </div>
            <div class="row">
              <button id="btn-save-settings" class="btn btn-primary btn-sm" type="button">Salvar Configurações</button>
              <span id="settings-status" class="status-line"></span>
            </div>
          </section>
        </div>

        <!-- Dedicated Notifications Config Section -->
        <section class="glass-card hover-glow card" aria-label="Configurações de Notificações">
          <div class="row">
            <div>
              <span class="meta-label">Central &amp; Regras de Notificações (Cards estilo App)</span>
              <div style="font-size:11.5px;color:var(--muted-fg);">Sincronizado automaticamente entre Dashboard, Side Panel e Popup.</div>
            </div>
            <div class="actions" style="display:flex;gap:6px;flex-wrap:wrap;">
              <button id="btn-notif-test" class="btn btn-accent btn-sm" type="button">Testar Notificação</button>
              <button id="btn-save-notif" class="btn btn-primary btn-sm" type="button">Salvar Notificações</button>
            </div>
          </div>
          <div class="notif-cfg-grid">
            <label class="notif-toggle-row"><span><strong>Ativar notificações</strong><small>Liga/desliga todos os alertas</small></span><input id="ncfg-enabled" type="checkbox" /></label>
            <label class="notif-toggle-row"><span><strong>Cards flutuantes (Toast)</strong><small>Mostra card no canto ao detectar alerta</small></span><input id="ncfg-showToastCards" type="checkbox" /></label>
            <label class="notif-toggle-row"><span><strong>Som discreto</strong><small>Chime suave quando chegar novo card</small></span><input id="ncfg-soundEnabled" type="checkbox" /></label>
            <label class="notif-toggle-row"><span><strong>Não Perturbe (Horário SP)</strong><small>Silencia toasts flutuantes no período</small></span><input id="ncfg-quietHoursEnabled" type="checkbox" /></label>
          </div>
          <div class="filter-grid">
            <label style="font-size:11px;color:var(--muted-fg);">Timbre do Som
              <select id="ncfg-soundPreset" class="select" style="width:100%;margin-top:3px;">
                <option value="chime">Chime suave</option>
                <option value="ping">Ping cristalino</option>
                <option value="double">Toque duplo</option>
                <option value="alert">Alerta grave</option>
              </select>
            </label>
            <label style="font-size:11px;color:var(--muted-fg);">Volume (<span id="ncfg-soundVolume-lbl">50%</span>)
              <div style="display:flex;gap:5px;align-items:center;margin-top:3px;">
                <input id="ncfg-soundVolume" type="range" min="10" max="100" step="5" value="50" style="flex:1;" />
                <button id="btn-notif-play-sound" class="btn btn-xs" type="button" title="Ouvir som">🔊</button>
              </div>
            </label>
            <label style="font-size:11px;color:var(--muted-fg);">Duração Toast (s)<input id="ncfg-toastDurationSec" class="input tabular-nums" type="number" min="0" max="60" value="8" style="width:100%;margin-top:3px;" /></label>
            <label style="font-size:11px;color:var(--muted-fg);">Silêncio Início (SP)<input id="ncfg-quietHoursStart" class="input tabular-nums" type="time" value="22:00" style="width:100%;margin-top:3px;" /></label>
            <label style="font-size:11px;color:var(--muted-fg);">Silêncio Fim (SP)<input id="ncfg-quietHoursEnd" class="input tabular-nums" type="time" value="08:00" style="width:100%;margin-top:3px;" /></label>
            <label style="font-size:11px;color:var(--muted-fg);">Aviso Cota 5h (%)<input id="ncfg-quota5hWarnPct" class="input tabular-nums" type="number" min="5" max="90" value="25" style="width:100%;margin-top:3px;" /></label>
            <label style="font-size:11px;color:var(--muted-fg);">Crítico Cota 5h (%)<input id="ncfg-quota5hCriticalPct" class="input tabular-nums" type="number" min="1" max="50" value="10" style="width:100%;margin-top:3px;" /></label>
            <label style="font-size:11px;color:var(--muted-fg);">Aviso Contexto (%)<input id="ncfg-contextWarnPct" class="input tabular-nums" type="number" min="30" max="100" value="75" style="width:100%;margin-top:3px;" /></label>
          </div>
          <span class="meta-label">Categorias de Alerta</span>
          <div class="notif-cfg-grid">
            <label class="notif-toggle-row"><span><strong>Modelo overkill / desalinhado</strong><small>Sugere modelo mais econômico ou adequado</small></span><input id="ncat-modelMismatch" type="checkbox" /></label>
            <label class="notif-toggle-row"><span><strong>Cota 5h / Semanal baixa</strong><small>Dispara nos limiares configurados</small></span><input id="ncat-quotaLow" type="checkbox" /></label>
            <label class="notif-toggle-row"><span><strong>Anomalia pós-esgotamento</strong><small>Uso detectado após cota 0%</small></span><input id="ncat-quotaAnomaly" type="checkbox" /></label>
            <label class="notif-toggle-row"><span><strong>Contexto na zona /compact</strong><small>Avisa quando o chat chega no teto</small></span><input id="ncat-contextCompact" type="checkbox" /></label>
            <label class="notif-toggle-row"><span><strong>Calibração desatualizada</strong><small>Lembra de registrar % restante</small></span><input id="ncat-calibrationStale" type="checkbox" /></label>
            <label class="notif-toggle-row"><span><strong>Matriz de modelos vencida</strong><small>Avisa quando TTL de preços expira</small></span><input id="ncat-matrixExpired" type="checkbox" /></label>
          </div>
          <span class="meta-label" style="margin-top:6px;color:var(--pred-accent);">Notificações Preditivas</span>
          <div class="notif-cfg-grid">
            <label class="notif-toggle-row"><span><strong>Risco de Runway (5h/Semanal)</strong><small>Avisa quando P85 cruza o reset</small></span><input id="ncat-quotaRunwayRisk" type="checkbox" /></label>
            <label class="notif-toggle-row"><span><strong>Sobra de Cota (Use ou Perca)</strong><small>Indica margem ociosa antes do reset</small></span><input id="ncat-quotaSurplus" type="checkbox" /></label>
            <label class="notif-toggle-row"><span><strong>Previsão de /compact</strong><small>Estima turnos restantes até o teto</small></span><input id="ncat-contextForecast" type="checkbox" /></label>
            <label class="notif-toggle-row"><span><strong>Loop de Retrabalho</strong><small>Detecta edições repetidas sem avanço</small></span><input id="ncat-reworkLoopRisk" type="checkbox" /></label>
            <label class="notif-toggle-row"><span><strong>Som preditivo</strong><small>Toca chime para alertas preditivos</small></span><input id="ncfg-predictiveSoundEnabled" type="checkbox" /></label>
            <label style="font-size:11px;color:var(--muted-fg);">Toast Preditivo
              <select id="ncfg-predictiveToastPolicy" class="select" style="width:100%;margin-top:3px;">
                <option value="high_only">Apenas alta severidade</option>
                <option value="all">Todos preditivos</option>
                <option value="off">Desligado</option>
              </select>
            </label>
          </div>
          <span id="notif-settings-status" class="status-line"></span>
        </section>

        <section class="glass-card card" aria-label="Motor Preditivo e Refinador LLM">
          <div class="row">
            <div>
              <span class="meta-label" style="color:var(--pred-accent);">Motor Preditivo &amp; Refinador LLM (Camada C Opt-In)</span>
              <div style="font-size:11px;color:var(--muted-fg);">Zero texto bruto salvo em banco; fallback automático para Camada A.</div>
            </div>
            <div style="display:flex;gap:6px;">
              <button id="btn-predcfg-test" class="btn btn-xs" type="button">Testar Conexão</button>
              <button id="btn-predcfg-save" class="btn btn-primary btn-xs" type="button">Salvar Refinador</button>
            </div>
          </div>
          <div class="notif-cfg-grid">
            <label class="notif-toggle-row"><span><strong>Ativar Refinador LLM</strong><small>Habilita Camada C no Simulador</small></span><input id="predcfg-enabled" type="checkbox" /></label>
          </div>
          <div class="filter-grid">
            <label style="font-size:11px;color:var(--muted-fg);">Modo
              <select id="predcfg-mode" class="select" style="width:100%;margin-top:3px;">
                <option value="on_demand">Sob demanda</option>
                <option value="auto_simulator">Auto no Simulador</option>
              </select>
            </label>
            <label style="font-size:11px;color:var(--muted-fg);">Provider
              <select id="predcfg-provider" class="select" style="width:100%;margin-top:3px;">
                <option value="ollama">Ollama (Local)</option>
                <option value="openai_compatible">OpenAI-compatible</option>
                <option value="gemini_api">Gemini API</option>
              </select>
            </label>
            <label style="font-size:11px;color:var(--muted-fg);">Endpoint<input id="predcfg-endpoint" class="input" type="text" placeholder="http://127.0.0.1:11434" style="width:100%;margin-top:3px;" /></label>
            <label style="font-size:11px;color:var(--muted-fg);">Modelo<input id="predcfg-model" class="input" type="text" placeholder="qwen2.5:3b" style="width:100%;margin-top:3px;" /></label>
            <label style="font-size:11px;color:var(--muted-fg);">Env Var Chave<input id="predcfg-apiKeyEnvVar" class="input" type="text" placeholder="GEMINI_API_KEY" style="width:100%;margin-top:3px;" /></label>
            <label style="font-size:11px;color:var(--muted-fg);">Timeout (s)<input id="predcfg-timeoutSec" class="input tabular-nums" type="number" min="1" max="30" value="6" style="width:100%;margin-top:3px;" /></label>
          </div>
          <span id="predcfg-status" class="status-line"></span>
        </section>

        <section class="glass-card hover-glow card" aria-label="Resumo Arquétipo x Modelo">
          <span class="meta-label">Resumo Arquétipo × Modelo (Acerto 1ª · Cota 5h · $ eq.)</span>
          <div class="table-wrap">
            <table class="table">
              <thead><tr><th>Arquétipo</th><th>Modelo</th><th>Tier</th><th>N</th><th>Acerto 1ª</th><th>Cota 5h / tarefa</th><th>$ eq. (API)</th></tr></thead>
              <tbody id="archetype-body"><tr><td colspan="7" class="meta-label">Sem dados ainda.</td></tr></tbody>
            </table>
          </div>
        </section>
      </section>

      <!-- TAB 6: METODOLOGIA -->
      <section id="pane-methodology" class="tab-pane" role="tabpanel">
        <div class="method-grid">
          <section class="glass-card hover-glow card">
            <span class="meta-label">1. Coleta de Telemetria</span>
            <p style="font-size:12px;line-height:1.5;margin:4px 0 0;">
              <strong>Turnos &amp; Tokens:</strong> Lidos localmente de <code>transcript.jsonl</code> a cada hook <code>Stop</code>, segmentados por <code>USER_INPUT</code> e precificados passo-a-passo.<br/>
              <strong>Janela de Contexto:</strong> O breakdown e os arquivos pesados vêm de <code>context_report.py</code>.
            </p>
          </section>
          <section class="glass-card hover-glow card">
            <span class="meta-label">2. KPIs (O que são e comparado a quê)</span>
            <p style="font-size:12px;line-height:1.5;margin:4px 0 0;">
              <strong>Horas Ativas:</strong> Soma intervalos consecutivos até o corte de ociosidade.<br/>
              <strong>Economia Acumulada ($ e % Cota):</strong> Custo do modelo baseline do pool menos custo real.<br/>
              <strong>Acerto de 1ª:</strong> Tarefas com 0 erros de ferramenta e sem correção manual.
            </p>
          </section>
          <section class="glass-card hover-glow card">
            <span class="meta-label">3. Calibração de Cota (Ridge por Modelo + Anti-Ruído 1%)</span>
            <p style="font-size:12px;line-height:1.5;margin:4px 0 0;">
              Micro-quedas (ex: <code>20% → 19%</code>) são agrupadas em blocos (<code>≥3%</code>) para o EWMA do pool e depois refinadas com <strong>Regressão Ridge Não-Negativa por Modelo</strong>.
            </p>
          </section>
          <section class="glass-card hover-glow card">
            <span class="meta-label">4. Motor de Recomendação (Bandit + BwK)</span>
            <p style="font-size:12px;line-height:1.5;margin:4px 0 0;">
              Combina <strong>Beta LCB</strong> (incerteza por amostra), gate <code>N ≥ 3</code> e preço sombra dinâmico <strong>BwK</strong> que protege sua cota 5h quando ela cai abaixo de 50%, mostrando <code>% 5h / Tarefa</code>, <code>% / Acerto</code> e <code>Acertos (~h) / Ciclo</code>.
            </p>
          </section>
        </div>
      </section>
    </div>

    <!-- Notifications Drawer -->
    <div id="notif-drawer-backdrop" class="notif-drawer-backdrop" role="dialog" aria-modal="true" aria-label="Central de Notificações">
      <aside class="notif-drawer">
        <div class="row">
          <div>
            <span class="meta-label">Central de Notificações</span>
            <div id="notif-drawer-sub" style="font-size:11px;color:var(--muted-fg);">0 alertas ativos</div>
          </div>
          <button id="btn-notif-close" class="btn btn-xs" type="button">✕</button>
        </div>
        <div class="preset-bar" style="gap:6px;">
          <button id="btn-notif-tab-active" class="preset-btn active" type="button">Ativas (0)</button>
          <button id="btn-notif-tab-history" class="preset-btn" type="button">Histórico (0)</button>
        </div>
        <div class="notif-filter-bar" role="group" aria-label="Filtro de tipo de notificação">
          <button class="notif-filter-btn active" type="button" data-kind="all">Todas</button>
          <button class="notif-filter-btn" type="button" data-kind="reactive">Reativas</button>
          <button class="notif-filter-btn" type="button" data-kind="predictive">Previsões</button>
        </div>
        <div class="actions" style="display:flex;gap:6px;flex-wrap:wrap;">
          <button id="btn-notif-mark-all" class="btn btn-xs" type="button">Marcar todas lidas</button>
          <button id="btn-notif-dismiss-all" class="btn btn-xs btn-accent" type="button">Limpar todas</button>
          <button id="btn-notif-restore" class="btn btn-xs" type="button">Restaurar dispensadas</button>
          <button id="btn-notif-clear-hist" class="btn btn-xs" type="button" style="display:none;">Limpar histórico</button>
          <button id="btn-notif-go-cfg" class="btn btn-xs" type="button">Configurar</button>
        </div>
        <div id="notif-drawer-list" class="notif-drawer-list"></div>
      </aside>
    </div>

    <!-- Floating Toast Cards -->
    <div id="toast-stack" class="toast-stack" aria-live="polite"></div>

    <!-- Quick Quota Calibration Modal -->
    <div id="quick-cal-backdrop" class="quick-cal-backdrop" role="dialog" aria-modal="true" aria-label="Calibração Rápida de Cota">
      <div class="quick-cal-modal">
        <div class="row">
          <span class="meta-label">Calibração Rápida de Cota</span>
          <button id="btn-qcal-close" class="btn btn-xs" type="button">✕</button>
        </div>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
          <select id="qcal-acc" class="select" aria-label="Conta"></select>
          <select id="qcal-pool" class="select" aria-label="Pool"><option value="gemini">Pool: Gemini</option><option value="claude_gpt">Pool: Claude/GPT</option></select>
        </div>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;">
          <select id="qcal-win" class="select" aria-label="Janela"><option value="5h">Janela 5h</option><option value="weekly">Janela Semanal</option></select>
          <input id="qcal-pct" class="input tabular-nums" type="number" min="0" max="100" value="80" aria-label="% restante" />
        </div>
        <div style="display:flex;flex-direction:column;gap:4px;">
          <input id="qcal-reset" class="input" type="text" placeholder="Reseta em: ex. 4h30, 5d 12h ou 19:30 (opcional)" aria-label="Quando a cota reseta" />
          <span class="meta-label" style="font-size:10.5px;">Opcional: vazio mantém o reset atual; após voltar a 100%, a contagem começa sozinha na 1ª queda.</span>
        </div>
        <div class="row" style="justify-content:flex-end;gap:6px;flex-wrap:wrap;">
          <button id="btn-qcal-cancel" class="btn btn-sm" type="button">Cancelar</button>
          <button id="btn-qcal-reset-only" class="btn btn-sm" type="button" title="Atualizar apenas o horário do reset sem alterar a % nem o histórico EWMA">Só atualizar reset</button>
          <button id="btn-qcal-save" class="btn btn-primary btn-sm" type="button">Salvar Calibração</button>
        </div>
      </div>
    </div>

    <!-- Reviewable genai-prices Sync Modal -->
    <dialog id="price-sync-modal" class="glass-card" style="max-width:560px;width:92%;padding:18px;color:var(--foreground);" aria-label="Prévia de Sincronização genai-prices">
      <div style="display:flex;flex-direction:column;gap:12px;">
        <div class="row">
          <span class="meta-label">Prévia de Sincronização (genai-prices)</span>
          <span id="price-sync-summary" class="badge badge-subtle tabular-nums">—</span>
        </div>
        <div id="price-sync-diff-list" style="max-height:260px;overflow-y:auto;display:flex;flex-direction:column;gap:6px;font-size:12px;"></div>
        <div class="row" style="justify-content:flex-end;gap:6px;">
          <button id="btn-cancel-price-sync" class="btn btn-sm" type="button">Cancelar</button>
          <button id="btn-confirm-price-sync" class="btn btn-primary btn-sm" type="button" disabled>Confirmar e Aplicar</button>
        </div>
      </div>
    </dialog>`;
  }

  function mount(options) {
    const surface = (options && options.surface) || 'aux';
    const rootEl = (options && options.rootEl) || document.getElementById('pulse-app-root');
    const onStateUpdate = options && typeof options.onStateUpdate === 'function' ? options.onStateUpdate : null;
    if (!rootEl) return null;

    rootEl.innerHTML = buildFullTemplate(surface);
    const q = (sel) => rootEl.querySelector(sel);
    const qa = (sel) => rootEl.querySelectorAll(sel);

    let lastGlobal = null;
    let lastChat = null;
    function readRawHostCid() {
      try {
        const sc = window.sidecar;
        const scCid = (sc && (sc.conversationId || (sc.context && sc.context.conversationId)))
          ? String(sc.conversationId || sc.context.conversationId).trim()
          : '';
        if (scCid) return scCid;
      } catch {
        // ignore
      }
      try {
        const params = new URLSearchParams(window.location.search);
        const pCid = String(params.get('conversationId') || params.get('conversation_id') || '').trim();
        if (pCid) return pCid;
      } catch {
        // ignore
      }
      return '';
    }
    function getPinStorageKey(hostCidOverride) {
      if (surface === 'aux') {
        const hCid = String(hostCidOverride || readRawHostCid() || '').trim();
        return hCid ? `agy_pulse_pinned_chat_aux_${hCid}` : 'agy_pulse_pinned_chat_aux';
      }
      return `agy_pulse_pinned_chat_${surface}`;
    }
    function loadPinnedForCurrentScope(hostCidOverride) {
      try {
        return String(window.sessionStorage.getItem(getPinStorageKey(hostCidOverride)) || '').trim();
      } catch {
        return '';
      }
    }
    const UI_PREFS_LS_KEY = `agy_pulse_ui_prefs_${surface}`;
    let uiPrefs = {};
    try {
      const rawPrefs = window.localStorage.getItem(UI_PREFS_LS_KEY);
      if (rawPrefs) {
        const parsed = JSON.parse(rawPrefs);
        if (parsed && typeof parsed === 'object') uiPrefs = parsed;
      }
    } catch {
      uiPrefs = {};
    }
    let uiPrefsHydratedFromServer = false;
    let uiPrefsSaveTimer = null;
    function saveUiPrefs(patch) {
      if (!patch || typeof patch !== 'object') return;
      uiPrefs = Object.assign({}, uiPrefs, patch);
      try {
        window.localStorage.setItem(UI_PREFS_LS_KEY, JSON.stringify(uiPrefs));
      } catch {
        // ignore storage errors
      }
      if (uiPrefsSaveTimer) clearTimeout(uiPrefsSaveTimer);
      uiPrefsSaveTimer = setTimeout(() => {
        const payload = { uiPrefs: {} };
        payload.uiPrefs[surface] = uiPrefs;
        apiPost('/api/settings', payload).catch(() => {});
      }, 350);
    }

    let pinnedConvId = loadPinnedForCurrentScope();
    if (!pinnedConvId && surface !== 'aux' && uiPrefs.pinnedConvId) {
      pinnedConvId = String(uiPrefs.pinnedConvId || '').trim();
    }
    let lastReportedHostCid = '';
    let lastReportedHostWs = '';
    let currentZoom = String(uiPrefs.timelineZoom || '7d');
    let currentHorizon = String(uiPrefs.ltHorizon || '12m');
    let recScopeLevel = String(uiPrefs.recScopeLevel || 'step_category');
    let recSelectedKey = String(uiPrefs.recSelectedKey || '');
    let exploreLoaded = false;
    let longTermLoaded = false;
    let lastRefreshPrompt = '';
    let pendingPriceUpdates = [];
    const seenToastIds = new Set();
    const optimisticDismissed = new Set();
    const optimisticRead = new Set();
    let notifInitialized = false;
    let notifDrawerTab = String(uiPrefs.notifDrawerTab || 'active');
    let notifKindFilter = String(uiPrefs.notifKindFilter || 'all');
    let predictSubMode = String(uiPrefs.predictSubMode || 'single');
    let predictLoaded = false;
    let notifCfgLockUntil = 0;
    let notifSaveTimer = null;

    function switchTab(tab, persist = true) {
      const target = tab === 'config' ? 'settings' : (tab || 'now');
      qa('.nav-tab').forEach((b) => b.setAttribute('aria-selected', b.dataset.tab === target ? 'true' : 'false'));
      qa('.tab-pane').forEach((p) => p.classList.toggle('active', p.id === `pane-${target}`));
      if (persist) saveUiPrefs({ activeTab: target });
      if (target === 'explore' && !exploreLoaded) loadExplorer();
      if (target === 'longterm' && !longTermLoaded) loadLongTerm();
      if (target === 'predict' && !predictLoaded) loadPredictOverview();
    }

    qa('.nav-tab').forEach((btn) => btn.addEventListener('click', () => switchTab(btn.dataset.tab, true)));

    function fmtResetDuration(sec) {
      const s = Math.max(0, Math.floor(Number(sec) || 0));
      if (s <= 0) return 'agora';
      const d = Math.floor(s / 86400);
      const h = Math.floor((s % 86400) / 3600);
      const m = Math.floor((s % 3600) / 60);
      if (d > 0) return h > 0 ? `${d}d ${h}h` : `${d}d`;
      if (h > 0) return m > 0 ? `${h}h ${m}m` : `${h}h`;
      return `${Math.max(1, m)}m`;
    }

    function fmtResetClockSP(iso) {
      if (!iso) return '';
      try {
        const dt = new Date(iso);
        if (Number.isNaN(dt.getTime())) return '';
        const now = new Date();
        const sameDay = dt.toLocaleDateString('pt-BR', { timeZone: 'America/Sao_Paulo' }) === now.toLocaleDateString('pt-BR', { timeZone: 'America/Sao_Paulo' });
        if (sameDay) {
          return dt.toLocaleTimeString('pt-BR', { timeZone: 'America/Sao_Paulo', hour: '2-digit', minute: '2-digit' });
        }
        return dt.toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo', day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
      } catch {
        return '';
      }
    }

    function renderResetPillHtml(w) {
      const src = String((w && w.reset_source) || 'unknown');
      let remSec = w && w.reset_remaining_sec != null ? Number(w.reset_remaining_sec) : null;
      if (w && w.reset_time) {
        const parsed = Date.parse(w.reset_time);
        if (!Number.isNaN(parsed)) remSec = Math.max(0, Math.floor((parsed - Date.now()) / 1000));
      }
      const clock = w && w.reset_time ? fmtResetClockSP(w.reset_time) : '';
      if (remSec != null && remSec > 0) {
        const dur = fmtResetDuration(remSec);
        if (src === 'manual') {
          return `<span class="meta-label tabular-nums" style="font-size:10.5px;" title="Reset manual (${esc(clock)} SP). Após zerar, a próxima contagem inicia automaticamente na 1ª queda.">⏱ ${esc(dur)}${clock ? ` (${esc(clock)})` : ''}</span>`;
        }
        if (src === 'auto_first_drop') {
          return `<span class="meta-label tabular-nums" style="font-size:10.5px;color:var(--primary);" title="Contagem automática iniciada na 1ª queda (${esc(clock)} SP). Clique para ajustar manualmente.">⏱ ${esc(dur)} · auto${clock ? ` (${esc(clock)})` : ''}</span>`;
        }
        return `<span class="meta-label tabular-nums" style="font-size:10.5px;" title="Reset estimado pela 1ª atividade recente (${esc(clock)} SP). Clique para informar o reset exato.">⏱ ~${esc(dur)} · est.</span>`;
      }
      if (src === 'awaiting_first_drop') {
        return `<span class="meta-label" style="font-size:10.5px;color:var(--status-ok);" title="Cota cheia: o contador de reset começa automaticamente assim que começar a descer.">⏱ 100% · conta ao descer</span>`;
      }
      return `<span class="meta-label" style="font-size:10.5px;opacity:0.75;" title="Clique para informar em quanto tempo esta cota reseta (ex: 4h30 ou 19:30)">⏱ Definir reset</span>`;
    }

    function openQuickCal(accId, pool, win, pct, resetHint) {
      const backdrop = q('#quick-cal-backdrop');
      const accSel = q('#qcal-acc');
      accSel.innerHTML = '';
      ((lastGlobal && lastGlobal.accounts) || [{ id: 'acc-1', label: 'Conta 1' }]).forEach((a) => {
        const opt = document.createElement('option');
        opt.value = a.id;
        opt.textContent = a.label;
        accSel.appendChild(opt);
      });
      if (accId) accSel.value = accId;
      if (pool) q('#qcal-pool').value = pool;
      if (win) q('#qcal-win').value = win;
      if (pct !== undefined && pct !== null) q('#qcal-pct').value = String(pct);
      const resetInput = q('#qcal-reset');
      if (resetInput) {
        resetInput.value = '';
        resetInput.placeholder = resetHint
          ? `Atual: ${resetHint} · digite novo (ex: 4h30 ou 19:30)`
          : 'Reseta em: ex. 4h30, 5d 12h ou 19:30 (opcional)';
      }
      backdrop.classList.add('open');
    }
    const closeQuickCal = () => q('#quick-cal-backdrop').classList.remove('open');

    let showLiveInferences = Boolean(uiPrefs.showLiveInferences);
    let lastManualCalEval = null;

    function toneBadgeClass(tone) {
      if (tone === 'ok') return 'badge-ok';
      if (tone === 'warn') return 'badge-warn';
      if (tone === 'danger') return 'badge-danger';
      return 'badge-subtle';
    }

    function renderInferenceEvalSummary(summaryObj, fallbackEval) {
      const box = q('#cal-inference-summary');
      if (!box) return;
      const s = summaryObj && typeof summaryObj === 'object' ? summaryObj : {};
      const ev = (fallbackEval && fallbackEval.score != null ? fallbackEval : null) || s.last_eval || null;
      if (!ev) {
        box.style.display = 'none';
        box.innerHTML = '';
        return;
      }
      const errVal = Number(ev.error_pct ?? 0);
      const errSign = errVal > 0 ? '+' : '';
      const pLbl = ev.pool === 'claude_gpt' ? 'Claude' : 'Gemini';
      const wLbl = ev.window_type === '5h' ? '5h' : 'Sem.';
      const accLbl = ev.account_label ? `${ev.account_label} · ` : '';
      const tipText = String(ev.impact_tooltip || ev.short_summary || '');
      const statsParts = [];
      if (s.evaluated_count > 0 && s.mae_pct != null) {
        statsParts.push(`MAE médio: ${Number(s.mae_pct).toFixed(1)} pp (${s.evaluated_count} aval.)`);
      }
      if (s.good_rate_pct != null && s.evaluated_count > 0) {
        statsParts.push(`${s.good_rate_pct}% boas/precisas`);
      }
      const badgeStyle = ev.tone === 'danger' ? 'background:color-mix(in srgb,var(--status-danger) 18%,transparent);color:var(--status-danger);border-color:color-mix(in srgb,var(--status-danger) 45%,transparent);' : '';
      box.style.display = 'block';
      box.innerHTML =
        `<div style="display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">` +
        `<div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">` +
        `<span class="meta-label" style="font-weight:700;">Última inferência avaliada:</span>` +
        `<span class="badge ${toneBadgeClass(ev.tone)}" style="${badgeStyle}">${esc(ev.label || 'Avaliada')}${ev.score != null ? ` · ${ev.score}/100` : ''}</span>` +
        `<span class="tabular-nums">Inferido <strong>${Number(ev.inferred_pct ?? 0).toFixed(1)}%</strong> vs Real <strong>${Math.round(Number(ev.real_pct ?? 0))}%</strong> (${errSign}${errVal.toFixed(1)} pp)</span>` +
        `<span class="meta-label">(${esc(`${accLbl}${pLbl} · ${wLbl}`)})</span>` +
        `</div>` +
        `<div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">` +
        (statsParts.length ? `<span class="meta-label tabular-nums">${esc(statsParts.join(' · '))}</span>` : '') +
        `<span class="task-tip-wrap" tabindex="0">` +
        `<span class="badge badge-subtle" style="cursor:help;">ⓘ Impacto no algoritmo</span>` +
        `<span class="task-tip-pop" role="tooltip" style="max-width:340px;">` +
        `<div class="task-tip-pop-head">Como esta diferença ajusta o algoritmo</div>` +
        `<div>${esc(tipText)}</div>` +
        `</span></span>` +
        `</div>` +
        `</div>`;
    }

    const btnToggleLiveInf = q('#btn-toggle-live-inf');
    if (btnToggleLiveInf) {
      btnToggleLiveInf.addEventListener('click', () => {
        showLiveInferences = !showLiveInferences;
        saveUiPrefs({ showLiveInferences });
        if (lastGlobal) renderGlobal(lastGlobal);
      });
    }

    q('#btn-qcal-close').addEventListener('click', closeQuickCal);
    q('#btn-qcal-cancel').addEventListener('click', closeQuickCal);
    q('#quick-cal-backdrop').addEventListener('click', (e) => { if (e.target === q('#quick-cal-backdrop')) closeQuickCal(); });
    q('#btn-open-qcal').addEventListener('click', () => openQuickCal(lastGlobal?.active_account_id || 'acc-1', 'gemini', '5h', 80));
    q('#btn-qcal-save').addEventListener('click', async () => {
      const pct = Math.max(0, Math.min(100, Number(q('#qcal-pct').value) || 0));
      const rawReset = String(q('#qcal-reset')?.value || '').trim();
      const payload = {
        account_id: q('#qcal-acc').value || lastGlobal?.active_account_id || 'acc-1',
        pool: q('#qcal-pool').value || 'gemini',
        window_type: q('#qcal-win').value || '5h',
        remaining_fraction: pct / 100,
        source: 'manual',
      };
      if (rawReset) payload.reset_time = rawReset;
      const res = await apiPost('/api/quota/calibrate', payload);
      if (res && res.snapshot && res.snapshot.inference_eval && res.snapshot.inference_eval.score != null) {
        lastManualCalEval = res.snapshot.inference_eval;
      }
      closeQuickCal();
      refreshAll();
    });
    const btnQcalResetOnly = q('#btn-qcal-reset-only');
    if (btnQcalResetOnly) {
      btnQcalResetOnly.addEventListener('click', async () => {
        const rawReset = String(q('#qcal-reset')?.value || '').trim();
        if (!rawReset) {
          q('#qcal-reset')?.focus();
          return;
        }
        await apiPost('/api/quota/calibrate', {
          account_id: q('#qcal-acc').value || lastGlobal?.active_account_id || 'acc-1',
          pool: q('#qcal-pool').value || 'gemini',
          window_type: q('#qcal-win').value || '5h',
          reset_time: rawReset,
          reset_only: true,
        });
        closeQuickCal();
        refreshAll();
      });
    }

    function applyOptimisticBadgeDelta() {
      const items = ((lastGlobal && lastGlobal.notifications && lastGlobal.notifications.items) || []).filter((x) => !optimisticDismissed.has(x.id));
      const unread = items.filter((x) => !x.read && !optimisticRead.has(x.id)).length;
      const badge = q('#notif-bell-badge');
      if (badge) {
        badge.textContent = String(unread);
        badge.classList.toggle('zero', unread <= 0);
      }
      const tAct = q('#btn-notif-tab-active');
      if (tAct) tAct.textContent = `Ativas (${items.length})`;
      const sub = q('#notif-drawer-sub');
      if (sub) sub.textContent = `${items.length} alertas ativos · ${unread} não lidos`;
    }

    function renderNotifChatRow(chat) {
      if (!chat || !chat.conversation_id) return '';
      const label = chat.label || chat.chat_title || chat.project_name || `Chat ${chat.short_id || ''}`;
      const proj = chat.project_name && chat.project_name !== label ? chat.project_name : '';
      const shortId = chat.short_id || String(chat.conversation_id).slice(0, 8);
      return (
        `<div class="notif-chat-row">` +
        `<button type="button" class="notif-chat-pill notif-copy-chat" title="Copiar nome do chat para buscar no Antigravity">` +
        `<span class="notif-chat-label">💬 ${esc(label)}</span>` +
        `${proj ? `<span class="notif-chat-proj">· ${esc(proj)}</span>` : ''}` +
        `<span class="notif-chat-id">${esc(shortId)}</span>` +
        `</button></div>`
      );
    }

    function openNotifChatInExplorer(chat) {
      if (!chat || !chat.conversation_id) return;
      const backdrop = q('#notif-drawer-backdrop');
      if (backdrop) backdrop.classList.remove('open');
      const queryEl = q('#exp-task-q');
      if (queryEl) queryEl.value = chat.short_id || String(chat.conversation_id).slice(0, 8);
      const periodEl = q('#exp-period');
      if (periodEl && periodEl.value === '24h') periodEl.value = '7d';
      switchTab('explore');
      loadExplorer();
    }

    function bindNotifChatControls(card, chat) {
      if (!card || !chat || !chat.conversation_id) return;
      const copyBtn = card.querySelector('.notif-copy-chat');
      if (copyBtn) {
        copyBtn.addEventListener('click', () => {
          const text = chat.chat_title || chat.label || chat.short_id || chat.conversation_id;
          if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(text).catch(() => {});
          }
          const lbl = copyBtn.querySelector('.notif-chat-label');
          if (lbl) {
            const orig = lbl.textContent;
            lbl.textContent = '✓ Copiado!';
            setTimeout(() => { lbl.textContent = orig; }, 1400);
          }
        });
      }
      const openBtn = card.querySelector('.notif-open-chat');
      if (openBtn) {
        openBtn.addEventListener('click', () => openNotifChatInExplorer(chat));
      }
    }

    function renderNotifDrawerBody() {
      const notif = (lastGlobal && lastGlobal.notifications) || {};
      const list = q('#notif-drawer-list');
      if (!list) return;
      const isHist = notifDrawerTab === 'history';
      const clrBtn = q('#btn-notif-clear-hist');
      if (clrBtn) clrBtn.style.display = isHist ? 'inline-flex' : 'none';

      if (isHist) {
        const hist = (Array.isArray(notif.history) ? notif.history : []).filter((h) => notifKindFilter === 'all' || (h.kind || 'reactive') === notifKindFilter);
        list.innerHTML = hist.length ? '' : '<div class="meta-label" style="padding:12px 0;">Nenhuma notificação registrada no histórico ainda.</div>';
        hist.forEach((h) => {
          const isPred = (h.kind || 'reactive') === 'predictive';
          const st = optimisticDismissed.has(h.id) ? 'dismissed' : optimisticRead.has(h.id) ? 'read' : (h.status || 'active');
          const stLbl = st === 'dismissed' ? 'Dispensada' : st === 'read' ? 'Lida' : 'Ativa';
          const stCls = st === 'dismissed' ? 'badge-subtle' : st === 'read' ? 'badge-info' : 'badge-ok';
          const card = document.createElement('div');
          card.className = `notif-card sev-${esc(h.severity || 'info')} ${isPred ? 'notif-predictive' : ''} ${st === 'active' ? 'unread' : 'read'}`;
          card.innerHTML =
            `<div class="notif-card-head"><span class="notif-card-title">${esc(h.title)}</span><span style="display:flex;gap:4px;align-items:center;"><span class="notif-kind-pill ${isPred ? 'predictive' : 'reactive'}">${isPred ? 'Previsão' : 'Reativa'}</span><span class="badge ${stCls}">${stLbl}</span></span></div>` +
            renderNotifChatRow(h.chat) +
            `<div class="notif-card-body">${esc(h.body)}</div>` +
            `<div class="notif-card-foot"><span class="notif-card-time">${esc(fmtSpDateTime(h.sent_at || h.timestamp))}</span>` +
            `${h.chat && h.chat.conversation_id ? '<button class="btn btn-xs notif-open-chat" type="button">Ver Chat</button>' : ''}` +
            `</div>`;
          bindNotifChatControls(card, h.chat);
          list.appendChild(card);
        });
        return;
      }

      const items = (Array.isArray(notif.items) ? notif.items : []).filter((x) => !optimisticDismissed.has(x.id) && (notifKindFilter === 'all' || (x.kind || 'reactive') === notifKindFilter));
      list.innerHTML = items.length ? '' : '<div class="meta-label" style="padding:12px 0;">Nenhum alerta ativo no momento.</div>';
      items.forEach((item) => {
        const isPred = (item.kind || 'reactive') === 'predictive';
        const isRead = Boolean(item.read) || optimisticRead.has(item.id);
        const card = document.createElement('div');
        card.className = `notif-card sev-${esc(item.severity || 'info')} ${isPred ? 'notif-predictive' : ''} ${isRead ? 'read' : 'unread'}`;
        card.innerHTML =
          `<div class="notif-card-head"><span class="notif-card-title">${esc(item.title)}</span>` +
          `<span style="display:flex;gap:4px;align-items:center;"><span class="notif-kind-pill ${isPred ? 'predictive' : 'reactive'}">${isPred ? 'Previsão' : 'Reativa'}</span><button class="btn btn-xs notif-dismiss" type="button" title="Dispensar">✕</button></span></div>` +
          renderNotifChatRow(item.chat) +
          `<div class="notif-card-body">${esc(item.body)}</div>` +
          `<div class="notif-card-foot"><span class="notif-card-time">${esc(fmtSpDateTime(item.timestamp))}</span>` +
          `<div style="display:flex;gap:4px;flex-wrap:wrap;justify-content:flex-end;">` +
          `${item.chat && item.chat.conversation_id ? '<button class="btn btn-xs notif-open-chat" type="button">Ver Chat</button>' : ''}` +
          `${!isRead ? '<button class="btn btn-xs notif-read" type="button">Lida</button>' : ''}` +
          `${item.action ? `<button class="btn btn-primary btn-xs notif-act" type="button">${esc(item.action.label || 'Abrir')}</button>` : ''}` +
          `</div></div>`;
        bindNotifChatControls(card, item.chat);
        card.querySelector('.notif-dismiss').addEventListener('click', () => {
          optimisticDismissed.add(item.id);
          optimisticRead.add(item.id);
          card.remove();
          applyOptimisticBadgeDelta();
          if (!list.children.length) list.innerHTML = '<div class="meta-label" style="padding:12px 0;">Nenhum alerta ativo no momento.</div>';
          apiPost('/api/notifications/action', { action: 'dismiss', id: item.id }).catch(() => {});
        });
        const rBtn = card.querySelector('.notif-read');
        if (rBtn) rBtn.addEventListener('click', () => {
          optimisticRead.add(item.id);
          card.classList.remove('unread');
          card.classList.add('read');
          rBtn.remove();
          applyOptimisticBadgeDelta();
          apiPost('/api/notifications/action', { action: 'mark_read', id: item.id }).catch(() => {});
        });
        const aBtn = card.querySelector('.notif-act');
        if (aBtn) aBtn.addEventListener('click', () => runNotifCardAction(item));
        list.appendChild(card);
      });
    }

    async function runNotifCardAction(item) {
      if (item && item.id && !item.read) {
        optimisticRead.add(item.id);
        applyOptimisticBadgeDelta();
        apiPost('/api/notifications/action', { action: 'mark_read', id: item.id }).catch(() => {});
      }
      const act = item && item.action;
      if (!act) return;
      q('#notif-drawer-backdrop').classList.remove('open');
      if (act.type === 'calibrate') {
        const p = act.payload || {};
        openQuickCal(lastGlobal?.active_account_id || 'acc-1', p.pool || 'gemini', p.window_type || '5h', 80);
      } else if (act.type === 'switch_tab') {
        switchTab((act.payload && act.payload.tab) || 'now');
      } else if (act.type === 'resolve_anomaly') {
        switchTab('now');
      }
    }

    function showToastCard(item, durationSec) {
      const stack = q('#toast-stack');
      if (!stack) return;
      const card = document.createElement('div');
      card.className = `toast-card sev-${esc(item.severity || 'info')}`;
      card.innerHTML =
        `<div class="notif-card-head"><span class="notif-card-title">${esc(item.title)}</span>` +
        `<button class="btn btn-xs toast-close" type="button" aria-label="Fechar">✕</button></div>` +
        renderNotifChatRow(item.chat) +
        `<div class="notif-card-body">${esc(item.body)}</div>` +
        `<div class="notif-card-foot"><span class="notif-card-time">${esc(fmtSpDateTime(item.timestamp))}</span>` +
        `<div style="display:flex;gap:4px;flex-wrap:wrap;justify-content:flex-end;">` +
        `${item.chat && item.chat.conversation_id ? '<button class="btn btn-xs notif-open-chat" type="button">Ver Chat</button>' : ''}` +
        `${item.action ? `<button class="btn btn-primary btn-xs toast-act" type="button">${esc(item.action.label || 'Abrir')}</button>` : ''}</div></div>`;
      bindNotifChatControls(card, item.chat);
      const toastChatBtn = card.querySelector('.notif-open-chat');
      if (toastChatBtn) toastChatBtn.addEventListener('click', () => card.remove());
      card.querySelector('.toast-close').addEventListener('click', () => {
        optimisticRead.add(item.id);
        card.remove();
        applyOptimisticBadgeDelta();
        apiPost('/api/notifications/action', { action: 'mark_read', id: item.id }).catch(() => {});
      });
      const actBtn = card.querySelector('.toast-act');
      if (actBtn) actBtn.addEventListener('click', () => { card.remove(); runNotifCardAction(item); });
      stack.appendChild(card);
      if (durationSec > 0) setTimeout(() => { if (card.parentNode) card.remove(); }, durationSec * 1000);
    }

    function renderNotifications(notif) {
      const items = (Array.isArray(notif.items) ? notif.items : []).filter((x) => !optimisticDismissed.has(x.id));
      const hist = Array.isArray(notif.history) ? notif.history : [];
      const unread = items.filter((x) => !x.read && !optimisticRead.has(x.id)).length;
      const badge = q('#notif-bell-badge');
      if (badge) {
        const reactiveUnread = items.filter((x) => !x.read && !optimisticRead.has(x.id) && (x.kind || 'reactive') !== 'predictive').length;
        const predUnread = items.filter((x) => !x.read && !optimisticRead.has(x.id) && (x.kind || 'reactive') === 'predictive').length;
        badge.textContent = predUnread > 0 && reactiveUnread > 0 ? `${reactiveUnread}+${predUnread}` : String(unread);
        badge.classList.toggle('zero', unread <= 0);
        badge.style.background = (reactiveUnread === 0 && predUnread > 0) ? 'var(--pred-accent)' : '';
        badge.title = `${reactiveUnread} reativa(s) · ${predUnread} previsão(ões)`;
      }
      const sub = q('#notif-drawer-sub');
      const rUnr = items.filter((x) => !x.read && !optimisticRead.has(x.id) && (x.kind || 'reactive') !== 'predictive').length;
      const pUnr = items.filter((x) => !x.read && !optimisticRead.has(x.id) && (x.kind || 'reactive') === 'predictive').length;
      if (sub) sub.textContent = `${items.length} alertas ativos · ${rUnr} reativas · ${pUnr} previsões${notif.quiet_active ? ' · Não Perturbe ativo' : ''}`;
      const tAct = q('#btn-notif-tab-active');
      const tHist = q('#btn-notif-tab-history');
      if (tAct) tAct.textContent = `Ativas (${items.length})`;
      if (tHist) tHist.textContent = `Histórico (${hist.length})`;

      renderNotifDrawerBody();

      const ncfg = notif.config || {};
      if (Date.now() > notifCfgLockUntil) {
        const cats = ncfg.categories || {};
        const thr = ncfg.thresholds || {};
        const setChk = (id, v) => { const el = q(`#${id}`); if (el) el.checked = Boolean(v); };
        const setVal = (id, v) => { const el = q(`#${id}`); if (el && v !== undefined && v !== null) el.value = String(v); };
        setChk('ncfg-enabled', ncfg.enabled !== false);
        setChk('ncfg-showToastCards', ncfg.showToastCards !== false);
        setChk('ncfg-soundEnabled', Boolean(ncfg.soundEnabled));
        setChk('ncfg-quietHoursEnabled', Boolean(ncfg.quietHoursEnabled));
        setVal('ncfg-soundPreset', ncfg.soundPreset || 'chime');
        const volPct = Math.round(Number(ncfg.soundVolume ?? 0.5) * 100);
        setVal('ncfg-soundVolume', volPct);
        const vLbl = q('#ncfg-soundVolume-lbl');
        if (vLbl) vLbl.textContent = `${volPct}%`;
        setVal('ncfg-toastDurationSec', ncfg.toastDurationSec ?? 8);
        setVal('ncfg-quietHoursStart', ncfg.quietHoursStart || '22:00');
        setVal('ncfg-quietHoursEnd', ncfg.quietHoursEnd || '08:00');
        setVal('ncfg-quota5hWarnPct', thr.quota5hWarnPct ?? 25);
        setVal('ncfg-quota5hCriticalPct', thr.quota5hCriticalPct ?? 10);
        setVal('ncfg-contextWarnPct', thr.contextWarnPct ?? 75);
        setChk('ncat-modelMismatch', cats.modelMismatch !== false);
        setChk('ncat-quotaLow', cats.quotaLow !== false);
        setChk('ncat-quotaAnomaly', cats.quotaAnomaly !== false);
        setChk('ncat-contextCompact', cats.contextCompact !== false);
        setChk('ncat-calibrationStale', cats.calibrationStale !== false);
        setChk('ncat-matrixExpired', Boolean(cats.matrixExpired));
        setChk('ncat-quotaRunwayRisk', cats.quotaRunwayRisk !== false);
        setChk('ncat-quotaSurplus', cats.quotaSurplus !== false);
        setChk('ncat-contextForecast', cats.contextForecast !== false);
        setChk('ncat-reworkLoopRisk', cats.reworkLoopRisk !== false);
        setChk('ncfg-predictiveSoundEnabled', Boolean(ncfg.predictiveSoundEnabled));
        setVal('ncfg-predictiveToastPolicy', ncfg.predictiveToastPolicy || 'high_only');
      }

      const canToast = Boolean(notif.enabled) && Boolean(ncfg.showToastCards !== false) && !notif.quiet_active;
      const predPolicy = String(ncfg.predictiveToastPolicy || 'high_only');
      let newReactiveCount = 0;
      let newPredCount = 0;
      items.forEach((item) => {
        if (!item.read && !optimisticRead.has(item.id) && !seenToastIds.has(item.id)) {
          seenToastIds.add(item.id);
          const isPred = (item.kind || 'reactive') === 'predictive';
          const predAllowed = !isPred || (predPolicy === 'all') || (predPolicy === 'high_only' && (item.severity === 'critical' || item.severity === 'warning' || item.severity === 'warn'));
          if (canToast && predAllowed && (notifInitialized || String(item.id).startsWith('test:') || item.severity === 'critical')) {
            showToastCard(item, Number(ncfg.toastDurationSec ?? 8));
            if (isPred) newPredCount += 1;
            else newReactiveCount += 1;
          }
        }
      });
      if ((newReactiveCount > 0 && ncfg.soundEnabled) || (newPredCount > 0 && ncfg.predictiveSoundEnabled)) {
        playNotifSound(ncfg.soundPreset || 'chime', ncfg.soundVolume ?? 0.5);
      }
      notifInitialized = true;
    }

    function renderRecommendation(rec, totalTasks) {
      const progress = q('#bandit-progress-badge');
      const isBandit = rec.mode === 'bandit';
      progress.textContent = isBandit
        ? `Bandit · ${Math.round((rec.confidence || 0) * 100)}%`
        : `Prior · ${Math.min(25, totalTasks || 0)}/25 tarefas`;
      progress.className = `badge tabular-nums ${isBandit ? 'badge-ok' : 'badge-subtle'}`;

      q('#rec-model-name').textContent = rec.recommended_model_id || '—';
      q('#rec-tier-badge').textContent = rec.recommended_tier || 'T2';
      q('#rec-pool-badge').textContent = rec.recommended_pool === 'claude_gpt' ? 'Pool Claude/GPT' : 'Pool Gemini';
      const mat = rec.maturity || 'learning';
      const matEl = q('#rec-maturity-badge');
      matEl.textContent = maturityLabel(mat);
      matEl.className = `badge ${maturityClass(mat)}`;

      const sav = Number(rec.estimated_savings_pct || 0);
      const qTask = Number(rec.estimated_quota_5h_per_unit_pct ?? rec.estimated_quota_5h_per_task_pct ?? 0);
      const unitLbl = rec.unit_label || 'tarefa';
      const qSrc = rec.quota_is_estimated ? 'Est.' : 'Cal.';
      const savEl = q('#rec-savings-badge');
      savEl.textContent = sav > 0 ? `-${sav.toFixed(1)}% · ${qTask.toFixed(2)}%/${unitLbl} (${qSrc})` : `${qTask.toFixed(2)}%/${unitLbl} (${qSrc})`;
      savEl.className = `badge tabular-nums ${sav > 0 ? 'badge-ok' : 'badge-subtle'}`;

      q('#rec-evidence-text').textContent = rec.evidence_summary || 'Sem evidência suficiente ainda.';
      const expBox = q('#rec-explain-box');
      if (expBox) {
        const ex = rec.explainability;
        if (ex && Array.isArray(ex.summary_bullets) && ex.summary_bullets.length) {
          const shrinkPct = Math.max(0, Math.min(100, Number(ex.parent_shrinkage_pct ?? 100)));
          const directPct = 100 - shrinkPct;
          expBox.style.display = 'flex';
          expBox.innerHTML =
            `<div class="row" style="gap:6px;">` +
              `<strong style="font-size:11px;text-transform:uppercase;letter-spacing:0.03em;color:var(--muted-fg);">De onde veio esta recomendação</strong>` +
              `<span class="badge badge-subtle tabular-nums" style="font-size:10px;">Direto ${directPct}% · Pai ${shrinkPct}% · BwK ${Number(ex.bwk_pressure || 1).toFixed(2)}x</span>` +
            `</div>` +
            `<div style="display:flex;height:5px;border-radius:999px;overflow:hidden;background:var(--card-muted);">` +
              `<div style="width:${directPct}%;background:var(--primary);" title="Peso da evidência direta (${directPct}%)"></div>` +
              `<div style="width:${shrinkPct}%;background:var(--status-warn);" title="Peso do shrinkage do nível pai (${shrinkPct}%)"></div>` +
            `</div>` +
            `<ul style="margin:2px 0 0 16px;padding:0;display:flex;flex-direction:column;gap:2px;color:var(--foreground);">` +
              ex.summary_bullets.map((b) => `<li>${esc(b)}</li>`).join('') +
            `</ul>`;
        } else {
          expBox.style.display = 'none';
          expBox.innerHTML = '';
        }
      }
      const cs = q('#rec-cold-start');
      if (rec.cold_start_candidate) {
        cs.innerHTML = `<strong>Teste opcional (poucas amostras):</strong> <span class="badge badge-info">${esc(rec.cold_start_candidate)}</span> ${rec.cold_start_reason ? `— ${esc(rec.cold_start_reason)}` : ''}`;
      } else {
        cs.textContent = '';
      }

      const tbody = q('#bandit-ranking-body');
      const ranks = rec.rankings || [];
      tbody.innerHTML = ranks.length ? '' : '<tr><td colspan="10" class="meta-label">Sem dados suficientes.</td></tr>';
      ranks.forEach((r, idx) => {
        const tr = document.createElement('tr');
        const nSamples = Number(r.direct_samples ?? r.sample_count ?? r.samples ?? 0);
        const succPct = r.success_rate_pct != null
          ? Number(r.success_rate_pct)
          : Math.round((Number(r.posterior_success_rate) || 0) * 100);
        const qTaskPct = Number(r.quota_5h_per_unit_pct ?? r.quota_5h_per_task_pct ?? r.quota_5h_per_turn_pct ?? 0);
        const qResPct = Number(r.quota_5h_per_resolved_unit_pct ?? r.quota_5h_per_resolved_task_pct ?? qTaskPct);
        const cycTasks = Number(r.resolved_tasks_per_5h_cycle ?? (qResPct > 0 ? Math.min(999, 100 / qResPct) : 0));
        const cycHrs = Number(r.autonomy_hours_per_5h_cycle ?? 0);
        const usdTask = Number(r.unit_usd ?? r.ewma_cost_per_task_usd ?? r.avg_task_usd ?? r.ewma_cost_per_turn_usd ?? r.avg_usd_per_turn ?? 0);
        const usdTurn = Number(r.ewma_cost_per_turn_usd ?? r.avg_usd_per_turn ?? 0);
        const shrinkTag = r.parent_shrinkage_pct != null ? ` · pai ${r.parent_shrinkage_pct}%` : '';
        const srcTag = r.quota_is_estimated ? 'Est.' : 'Cal.';
        tr.innerHTML =
          `<td class="tabular-nums">#${idx + 1}</td>` +
          `<td><strong>${esc(r.model_id)}</strong>${shrinkTag ? `<div class="meta-label" style="font-size:10px;">${esc(r.parent_source || 'pai')}${shrinkTag}</div>` : ''}</td>` +
          `<td><span class="badge badge-subtle">${esc(r.tier)}</span></td>` +
          `<td>${r.pool === 'claude_gpt' ? 'Claude/GPT' : 'Gemini'}</td>` +
          `<td class="tabular-nums">${nSamples}</td>` +
          `<td class="tabular-nums"><strong>${succPct.toFixed(0)}%</strong></td>` +
          `<td class="tabular-nums"><strong>${qTaskPct.toFixed(2)}%</strong> <span class="meta-label">${srcTag}</span></td>` +
          `<td class="tabular-nums">${qResPct.toFixed(2)}%</td>` +
          `<td class="tabular-nums"><strong>~${Math.round(cycTasks)}</strong>${cycHrs > 0 ? ` <span class="meta-label">(${cycHrs.toFixed(1)}h)</span>` : ''}</td>` +
          `<td class="tabular-nums">$${usdTask.toFixed(2)}${usdTurn > 0 ? ` <span class="meta-label">($${usdTurn.toFixed(3)}/t)</span>` : ''}</td>`;
        tbody.appendChild(tr);
      });
      renderParetoFrontier(rec);
    }

    function renderParetoFrontier(rec) {
      const card = q('#pareto-frontier-card');
      const svg = q('#pareto-svg');
      if (!card || !svg) return;
      const pts = Array.isArray(rec?.pareto_points) ? rec.pareto_points : [];
      if (pts.length < 2) {
        card.style.display = 'none';
        return;
      }
      card.style.display = '';
      const useQuota = pts.some((p) => Number(p.cost_quota_5h_pct || 0) > 0);
      const costOf = (p) => useQuota ? Number(p.cost_quota_5h_pct || 0) : Number(p.cost_usd || 0);
      const maxCost = Math.max(0.1, ...pts.map(costOf)) * 1.15;
      const minSucc = Math.max(0, Math.min(...pts.map((p) => Number(p.success_rate_pct || 0))) - 10);
      const maxSucc = Math.min(100, Math.max(...pts.map((p) => Number(p.success_rate_pct || 0))) + 6);
      const padL = 44, padR = 20, padT = 16, padB = 30;
      const W = 600, H = 200;
      const plotW = W - padL - padR;
      const plotH = H - padT - padB;
      const xOf = (c) => padL + (c / Math.max(0.01, maxCost)) * plotW;
      const yOf = (s) => padT + plotH - ((s - minSucc) / Math.max(1, maxSucc - minSucc)) * plotH;

      let out = '';
      for (let i = 0; i <= 4; i += 1) {
        const gy = padT + (plotH * i) / 4;
        const valY = maxSucc - ((maxSucc - minSucc) * i) / 4;
        out += `<line x1="${padL}" y1="${gy.toFixed(1)}" x2="${W - padR}" y2="${gy.toFixed(1)}" stroke="currentColor" opacity="0.10" />`;
        out += `<text x="${padL - 5}" y="${(gy + 3).toFixed(1)}" text-anchor="end" font-size="9.5" fill="currentColor" opacity="0.65">${valY.toFixed(0)}%</text>`;
      }
      for (let i = 0; i <= 4; i += 1) {
        const gx = padL + (plotW * i) / 4;
        const valX = (maxCost * i) / 4;
        out += `<text x="${gx.toFixed(1)}" y="${H - 12}" text-anchor="middle" font-size="9.5" fill="currentColor" opacity="0.65">${useQuota ? `${valX.toFixed(1)}%` : `$${valX.toFixed(2)}`}</text>`;
      }
      const front = pts.filter((p) => p.is_pareto_optimal).sort((a, b) => costOf(a) - costOf(b));
      if (front.length >= 2) {
        const d = front.map((p, idx) => `${idx === 0 ? 'M' : 'L'}${xOf(costOf(p)).toFixed(1)},${yOf(Number(p.success_rate_pct || 0)).toFixed(1)}`).join(' ');
        out += `<path d="${d}" fill="none" stroke="var(--primary)" stroke-width="2" stroke-dasharray="5 4" opacity="0.85" />`;
      }
      pts.forEach((p) => {
        const cx = xOf(costOf(p));
        const cy = yOf(Number(p.success_rate_pct || 0));
        const kind = String(p.arm_kind || 'single');
        const color = kind === 'orchestrator' ? '#f59e0b' : (kind === 'swarm' ? '#a855f7' : 'var(--primary)');
        const op = p.is_pareto_optimal ? '1' : '0.55';
        const lbl = String(p.display_label || p.model_id || '');
        const tip = `${lbl} · ${Number(p.success_rate_pct || 0).toFixed(1)}% acerto · ${useQuota ? `${Number(p.cost_quota_5h_pct || 0).toFixed(2)}% 5h` : `$${Number(p.cost_usd || 0).toFixed(2)}`}${p.is_pareto_optimal ? ' ★ Pareto' : ''}`;
        if (kind === 'orchestrator') {
          const ptsD = `${cx.toFixed(1)},${(cy - 6).toFixed(1)} ${(cx + 6).toFixed(1)},${cy.toFixed(1)} ${cx.toFixed(1)},${(cy + 6).toFixed(1)} ${(cx - 6).toFixed(1)},${cy.toFixed(1)}`;
          out += `<polygon points="${ptsD}" fill="${color}" opacity="${op}" stroke="#fff" stroke-width="${p.is_pareto_optimal ? '1.4' : '0.6'}"><title>${esc(tip)}</title></polygon>`;
        } else if (kind === 'swarm') {
          const ptsT = `${cx.toFixed(1)},${(cy - 6).toFixed(1)} ${(cx + 6).toFixed(1)},${(cy + 5).toFixed(1)} ${(cx - 6).toFixed(1)},${(cy + 5).toFixed(1)}`;
          out += `<polygon points="${ptsT}" fill="${color}" opacity="${op}" stroke="#fff" stroke-width="${p.is_pareto_optimal ? '1.4' : '0.6'}"><title>${esc(tip)}</title></polygon>`;
        } else {
          out += `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${p.is_pareto_optimal ? '5.5' : '4'}" fill="${color}" opacity="${op}" stroke="#fff" stroke-width="${p.is_pareto_optimal ? '1.4' : '0.6'}"><title>${esc(tip)}</title></circle>`;
        }
        if (p.is_pareto_optimal) {
          const shortLbl = lbl.replace('Orchestrator ', '◆ ').replace('gemini-4-', 'g4-').slice(0, 22);
          out += `<text x="${(cx + 7).toFixed(1)}" y="${(cy + 3).toFixed(1)}" font-size="9" fill="currentColor" opacity="0.88">${esc(shortLbl)}</text>`;
        }
      });
      svg.innerHTML = out;

      const sumEl = q('#pareto-orch-summary');
      const orchSum = lastGlobal?.hierarchical_guide?.orchestrator_summary;
      if (sumEl && orchSum && Array.isArray(orchSum.profiles) && orchSum.profiles.length > 0) {
        sumEl.style.display = '';
        const netSav = Number(orchSum.total_orch_net_savings_usd || 0);
        const tax = Number(orchSum.total_dual_cache_tax_usd || 0);
        sumEl.textContent = `Histórico Orchestrator: ${orchSum.counts?.orchestrator || 0} tarefas · Economia líquida: ${netSav >= 0 ? '+' : ''}$${netSav.toFixed(2)} (2º cache: $${tax.toFixed(2)}).`;
      } else if (sumEl) {
        sumEl.style.display = 'none';
      }
    }

    function renderTimeline(blocks, events) {
      const svg = q('#timeline-svg');
      if (!svg) return;
      const now = Date.now();
      const spanMs = currentZoom === '24h' ? 86400000 : currentZoom === '30d' ? 30 * 86400000 : 7 * 86400000;
      const startMs = now - spanMs;
      const xOf = (iso) => {
        const t = Date.parse(iso);
        if (!Number.isFinite(t)) return 0;
        return Math.max(0, Math.min(800, ((t - startMs) / spanMs) * 800));
      };
      let html = '<rect x="0" y="34" width="800" height="32" rx="10" fill="var(--card-muted)"></rect>';
      (blocks || []).forEach((b) => {
        const x1 = xOf(b.start);
        const x2 = Math.max(x1 + 4, xOf(b.end));
        html += `<rect x="${x1.toFixed(1)}" y="36" width="${(x2 - x1).toFixed(1)}" height="28" rx="6" fill="var(--primary)" opacity="0.82"><title>${esc(b.account_id)} · ${b.tasks} tarefas</title></rect>`;
      });
      (events || []).forEach((ev) => {
        const x = xOf(ev.ts);
        html += `<line x1="${x.toFixed(1)}" y1="22" x2="${x.toFixed(1)}" y2="78" stroke="var(--accent)" stroke-width="2" stroke-dasharray="3 2"></line>`;
      });
      svg.innerHTML = html;
    }

    function renderChatSection(chat, cfg) {
      const budget = Number(cfg?.contextBudgetTokens) || 256_000;
      const cr = chat?.contextReport || {};
      const hasCr = cr && !cr.error && Number(cr.used_tokens || 0) > 0;
      const lastT = chat?.last_task || null;
      const used = hasCr ? Number(cr.used_tokens) : Number(lastT?.context_after_tokens || 0);
      const maxWin = hasCr ? Number(cr.max_tokens || 1_000_000) : 1_000_000;
      const pctBudget = Math.min(100, Math.round((used / Math.max(1, budget)) * 100));
      const pctWin = Math.min(100, Math.round((used / Math.max(1, maxWin)) * 100));

      q('#chat-ctx-ratio').textContent = `${fmtK(used)} / ${fmtK(maxWin)} (${pctWin}%)`;
      q('#chat-ctx-sub').textContent = `Meta /compact: ${fmtK(Math.round(budget * 0.6))} · Teto: ${fmtK(budget)} (${pctBudget}%)`;
      const bar = q('#chat-ctx-bar');
      bar.style.width = `${pctBudget}%`;
      bar.style.background = pctBudget >= 75 ? 'var(--status-danger)' : pctBudget >= 50 ? 'var(--status-warn)' : 'var(--primary)';

      const dotGrid = q('#chat-dot-grid');
      dotGrid.innerHTML = '';
      const filled = Math.round((pctBudget / 100) * 100);
      for (let i = 0; i < 100; i += 1) {
        const cell = document.createElement('span');
        cell.className = 'dot-cell';
        if (i < filled) {
          cell.style.background = i >= 75 ? 'var(--status-danger)' : i >= 50 ? 'var(--status-warn)' : 'var(--primary)';
        }
        dotGrid.appendChild(cell);
      }

      const totals = chat?.totals || {};
      q('#chat-kpi-compactions').textContent = String(chat?.session?.compaction_count ?? totals.compactions ?? 0);
      q('#chat-kpi-cache').textContent = `${Math.round((Number(totals.avg_cache_hit_ratio ?? totals.cache_hit_ratio) || 0) * 100)}%`;
      const savUsd = Number(totals.total_savings_usd ?? totals.savings_usd ?? 0);
      const savQ = Number(totals.total_savings_quota_pct_5h ?? totals.savings_quota_pct_5h ?? 0);
      q('#chat-kpi-savings').textContent = `$${savUsd.toFixed(2)}${savQ > 0 ? ` (~${savQ.toFixed(1)}%)` : ''}`;
      const cMeta = chat?.chat_meta || {};
      const cBadge = q('#chat-conv-badge');
      const cIdent = q('#chat-ctx-identity');
      const chatSel = q('#chat-switcher-sel');
      const pinBtn = q('#chat-pin-btn');
      if (chatSel) {
        populateChatSelect(chatSel, lastGlobal?.recent_sessions || [], chat, pinnedConvId);
      }
      if (pinBtn) {
        updatePinButtonUi(pinBtn, pinnedConvId, chat);
      }
      if (chat?.conversation_id) {
        const sid = String(chat.conversation_id).slice(0, 8);
        const title = cMeta.chat_title || cMeta.chat_label || `Chat ${sid}`;
        const repoTag = cMeta.repo_name ? ` · ⎇ ${cMeta.repo_name}` : (cMeta.project_name ? ` · 📁 ${cMeta.project_name}` : '');
        const subTag = cMeta.has_subagents
          ? ` · Sub(${cMeta.subagent_count || 1}): ${(cMeta.subagent_models || []).join(', ') || 'ativo'}`
          : ' · Agente único';
        const fullTip = `Chat: ${cMeta.chat_title || '—'}\nProjeto: ${cMeta.project_name || '—'}\nRepo: ${cMeta.repo_name || '—'}\nID: ${chat.conversation_id}`;
        const chips = [];
        if (cMeta.project_name && cMeta.project_name.toLowerCase() !== title.toLowerCase()) {
          chips.push(`<span class="badge badge-subtle" style="font-size:10px;padding:1px 6px;">📁 ${esc(cMeta.project_name)}</span>`);
        }
        if (cMeta.repo_name && cMeta.repo_name.toLowerCase() !== String(cMeta.project_name || '').toLowerCase()) {
          chips.push(`<span class="badge badge-subtle" style="font-size:10px;padding:1px 6px;">⎇ ${esc(cMeta.repo_name)}</span>`);
        }
        chips.push(`<code style="font-size:10px;opacity:0.78;">${esc(sid)}</code>`);
        const subChip = cMeta.has_subagents
          ? `<span class="badge badge-info" style="font-size:10px;padding:1px 6px;">Sub(${cMeta.subagent_count || 1}): ${esc((cMeta.subagent_models || []).join(', ') || 'ativo')}</span>`
          : `<span class="badge badge-subtle" style="font-size:10px;padding:1px 6px;">Só principal</span>`;
        cBadge.title = fullTip;
        cBadge.innerHTML = `<strong style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:100%;">${esc(title)}</strong> ${chips.join(' ')} ${subChip}`;
        if (cIdent) {
          cIdent.title = fullTip;
          cIdent.innerHTML = `<strong style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:100%;">${esc(title)}</strong> ${chips.join(' ')}`;
        }
      } else {
        cBadge.innerHTML = '<span class="meta-label">—</span>';
        if (cIdent) cIdent.innerHTML = '<span class="meta-label">Nenhum chat ativo</span>';
      }

      if (chat && chat.step_advisory && chat.step_advisory.message) {
        const adv = chat.step_advisory;
        const advBanner = q('#live-advisory-banner');
        if (advBanner) {
          advBanner.style.display = 'flex';
          advBanner.className = `banner ${adv.should_notify ? 'banner-warn' : 'banner-ok'}`;
          const stepTag = `[Passo ${(adv.done_steps || 0) + 1}/${adv.total_steps || 1} · ${adv.active_step_short_label || adv.active_step_category}] `;
          q('#live-advisory-text').textContent = `${stepTag}${adv.message}`;
          q('#live-advisory-badge').textContent = adv.severity === 'keep_cache'
            ? 'Manter (Cache)'
            : (adv.recommended_model_id ? `Melhor: ${adv.recommended_model_id}` : 'Alinhado');
        }
      }

      const bdBox = q('#context-breakdown-box');
      const cats = Array.isArray(cr?.categories) ? cr.categories : [];
      bdBox.innerHTML = cats.length
        ? `<div class="meta-label" style="margin-top:4px;">Breakdown por Categoria</div>` +
          cats.slice(0, 8).map((c) => `<div class="row" style="font-size:11px;"><span>${esc(c.name || c.label)}</span><span class="tabular-nums">${fmtK(c.tokens)}</span></div>`).join('')
        : '';

      const hfBox = q('#context-heavy-files');
      const files = Array.isArray(cr?.top_files) ? cr.top_files : [];
      hfBox.innerHTML = files.length
        ? `<div class="meta-label" style="margin-top:4px;">Top Arquivos Pesados</div>` +
          files.slice(0, 5).map((f) => `<div class="row" style="font-size:11px;"><span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:75%;">${esc(f.name || f.path)}</span><span class="tabular-nums">${fmtK(f.tokens)}</span></div>`).join('')
        : '';

      const tList = q('#chat-task-list');
      const tasks = Array.isArray(chat?.tasks) ? chat.tasks.slice(-10).reverse() : [];
      tList.innerHTML = tasks.length
        ? tasks.map((t) => {
            const q5 = Number(t.quota_pct_5h ?? t.quota_pct_delta ?? 0);
            const pText = String(t.effective_prompt || t.prompt_preview || '').trim();
            const pPrefix = t.prompt_inherited
              ? `↳${t.parent_task_seq ? ` #${t.parent_task_seq}` : ''}: `
              : '';
            const promptLine = pText
              ? `<div class="task-item-prompt" title="${esc(pPrefix + pText)}">${esc(pPrefix + pText)}</div>`
              : '';
            return `<div class="task-item">
              <div class="row">
                <span style="display:flex;align-items:center;gap:5px;min-width:0;"><span class="badge badge-subtle" style="font-size:10px;padding:1px 6px;">${esc(t.task_archetype)}</span><span style="font-size:11px;color:var(--muted-fg);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${esc(t.model_id)}</span></span>
                <span class="tabular-nums" style="white-space:nowrap;"><strong>${q5.toFixed(2)}%</strong> · $${(Number(t.usd_equivalent) || 0).toFixed(2)}</span>
              </div>
              ${promptLine}
            </div>`;
          }).join('')
        : '<div class="meta-label">Nenhuma tarefa registrada ainda.</div>';
    }

    function applyUiPrefsToDom(prefs) {
      if (!prefs || typeof prefs !== 'object') return;
      if (prefs.timelineZoom) {
        currentZoom = String(prefs.timelineZoom);
        qa('.zoom-btn').forEach((b) => b.classList.toggle('btn-primary', b.dataset.zoom === currentZoom));
      }
      if (prefs.ltHorizon) {
        currentHorizon = String(prefs.ltHorizon);
        qa('.lt-horizon').forEach((b) => b.classList.toggle('btn-primary', b.dataset.horizon === currentHorizon));
      }
      if (typeof prefs.showLiveInferences === 'boolean') {
        showLiveInferences = prefs.showLiveInferences;
      }
      if (prefs.recScopeLevel) {
        recScopeLevel = String(prefs.recScopeLevel);
        qa('.rec-level-btn').forEach((b) => b.classList.toggle('active', b.dataset.recLevel === recScopeLevel));
      }
      if (typeof prefs.recSelectedKey === 'string') {
        recSelectedKey = prefs.recSelectedKey;
      }
      if (prefs.recArchetype && q('#rec-archetype')) q('#rec-archetype').value = String(prefs.recArchetype);
      if (prefs.recCtx && q('#rec-ctx')) q('#rec-ctx').value = String(prefs.recCtx);
      if (prefs.exploreViewMode) {
        exploreViewMode = prefs.exploreViewMode === 'flat' ? 'flat' : 'grouped';
        qa('.exp-view-btn').forEach((b) => b.classList.toggle('active', b.dataset.view === exploreViewMode));
      }
      if (prefs.expPeriod && q('#exp-period')) {
        q('#exp-period').value = String(prefs.expPeriod);
        qa('.exp-preset').forEach((b) => b.classList.toggle('active', b.dataset.period === String(prefs.expPeriod)));
      }
      if (prefs.expAccount !== undefined && q('#exp-account')) q('#exp-account').value = String(prefs.expAccount || '');
      if (prefs.expTier !== undefined && q('#exp-tier')) q('#exp-tier').value = String(prefs.expTier || '');
      if (prefs.expPool !== undefined && q('#exp-pool')) q('#exp-pool').value = String(prefs.expPool || '');
      if (prefs.expTaskQ !== undefined && q('#exp-task-q')) q('#exp-task-q').value = String(prefs.expTaskQ || '');
      if (typeof prefs.expErrors === 'boolean' && q('#exp-errors')) q('#exp-errors').checked = prefs.expErrors;
      if (prefs.notifDrawerTab) {
        notifDrawerTab = String(prefs.notifDrawerTab);
        if (q('#btn-notif-tab-active')) q('#btn-notif-tab-active').classList.toggle('active', notifDrawerTab !== 'history');
        if (q('#btn-notif-tab-history')) q('#btn-notif-tab-history').classList.toggle('active', notifDrawerTab === 'history');
      }
      if (prefs.notifKindFilter) {
        notifKindFilter = String(prefs.notifKindFilter);
        qa('.notif-filter-btn').forEach((b) => b.classList.toggle('active', b.dataset.kind === notifKindFilter));
      }
      if (prefs.predictSubMode) {
        predictSubMode = String(prefs.predictSubMode);
        qa('[data-sim-mode]').forEach((b) => b.classList.toggle('active', b.dataset.simMode === predictSubMode));
        if (typeof syncSimModeUi === 'function') syncSimModeUi();
      }
      if (prefs.predictContextPreset && q('#sim-context-preset')) {
        q('#sim-context-preset').value = String(prefs.predictContextPreset);
      }
      if (prefs.predictProject !== undefined && q('#sim-project')) {
        q('#sim-project').dataset.prefVal = String(prefs.predictProject || '');
        if (Array.from(q('#sim-project').options).some((o) => o.value === String(prefs.predictProject || ''))) {
          q('#sim-project').value = String(prefs.predictProject || '');
        }
      }
      if (surface !== 'aux' && prefs.pinnedConvId && !pinnedConvId) {
        pinnedConvId = String(prefs.pinnedConvId || '').trim();
      }
      if (prefs.activeTab) {
        switchTab(String(prefs.activeTab), false);
      }
    }

    function renderGlobal(state) {
      lastGlobal = state;
      renderPredictionStrip(state);
      if (!uiPrefsHydratedFromServer) {
        uiPrefsHydratedFromServer = true;
        const serverPrefs = state?.settings?.uiPrefs && state.settings.uiPrefs[surface];
        if (serverPrefs && typeof serverPrefs === 'object' && Object.keys(serverPrefs).length > 0) {
          uiPrefs = Object.assign({}, serverPrefs, uiPrefs);
          try {
            window.localStorage.setItem(UI_PREFS_LS_KEY, JSON.stringify(uiPrefs));
          } catch {
            // ignore
          }
          applyUiPrefsToDom(uiPrefs);
        }
      }
      const k = state.kpis || {};
      q('#kpi-hours').textContent = `${(Number(k.total_active_hours) || 0).toFixed(1)}h`;
      q('#kpi-sessions').textContent = `${k.total_sessions || 0} sessões`;
      q('#kpi-tasks').textContent = String(k.total_tasks || 0);
      const aut = state.autonomy || {};
      q('#kpi-autonomy').textContent = aut.avg_hours_per_cycle ? `Autonomia: ~${Number(aut.avg_hours_per_cycle).toFixed(1)}h/ciclo` : 'Autonomia: —';
      const savQ = Number(k.total_savings_quota_pct_5h || 0);
      q('#kpi-savings').textContent = `$${(Number(k.total_savings_usd) || 0).toFixed(2)}${savQ > 0 ? ` (~${savQ.toFixed(1)}%)` : ''}`;

      // Pool Concurrency & TTE Pacing Card (Phase A)
      const conc = state.pool_concurrency;
      const concCard = q('#pool-concurrency-card');
      if (conc && concCard) {
        const totalPrim = Number(conc.total_active_primary || 0);
        const totalWork = Number(conc.total_active_workers || 0);
        const poolsMap = conc.pools || {};
        const gemP = poolsMap.gemini || {};
        const claP = poolsMap.claude_gpt || {};
        const showConc = totalPrim > 0 || totalWork > 0 || (gemP.velocity_pct_per_hour || 0) > 0 || (claP.velocity_pct_per_hour || 0) > 0;
        if (showConc) {
          concCard.style.display = '';
          q('#pool-conc-summary').textContent = `${totalPrim} chat(s) primário(s) ativo(s)${totalWork > 0 ? ` + ${totalWork} sub` : ''}`;
          const worst = ['critical', 'pressure', 'elevated', 'calm'].find((st) => gemP.status === st || claP.status === st) || 'calm';
          const stMap = { critical: ['Crítico', 'badge-danger'], pressure: ['Pressão', 'badge-warn'], elevated: ['Elevado', 'badge-warn'], calm: ['Calmo', 'badge-ok'] };
          const [stLbl, stCls] = stMap[worst] || stMap.calm;
          const cBadge = q('#pool-conc-badge');
          cBadge.className = `badge ${stCls}`;
          cBadge.textContent = stLbl;

          const fmtDur = (m) => {
            if (m == null) return '—';
            const h = Math.floor(m / 60);
            const rm = Math.round(m % 60);
            return h > 0 ? `${h}h${String(rm).padStart(2, '0')}m` : `${rm}m`;
          };
          q('#pool-conc-grid').innerHTML = ['gemini', 'claude_gpt'].map((pKey) => {
            const p = poolsMap[pKey];
            if (!p || (!p.active_primary_count && !p.active_worker_count && !(p.velocity_pct_per_hour > 0))) return '';
            const pName = pKey === 'claude_gpt' ? 'Claude / GPT' : 'Gemini';
            const [pLbl, pCls] = stMap[p.status] || stMap.calm;
            const velTxt = `${Number(p.velocity_pct_per_hour || 0).toFixed(1)}%/h`;
            const tteTxt = p.tte_min != null ? `Esgota ~${fmtDur(p.tte_min)}` : 'TTE —';
            const rstTxt = p.time_to_reset_min != null ? `Reset ${fmtDur(p.time_to_reset_min)}` : 'Reset —';
            const rhoTxt = p.rho_conc != null ? ` · ρ=${Number(p.rho_conc).toFixed(2)}×` : '';
            const chatsHtml = (p.active_chats || []).slice(0, 4).map((ch) => {
              const aCls = ch.action_tone === 'warn' ? 'badge-warn' : (ch.action_tone === 'ok' ? 'badge-ok' : 'badge-subtle');
              const projTag = ch.project_scope && ch.project_scope !== 'Workspace avulso' && ch.project_scope !== ch.chat_label
                ? ` <span class="meta-label">[${esc(ch.project_scope)}]</span>`
                : '';
              return `<div class="row" style="font-size:10.5px;margin-top:4px;gap:4px;">
                <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:58%;" title="${esc(ch.chat_label)} · ${esc(ch.project_scope || '')} (${esc(ch.model_id)})">${ch.in_flight ? '● ' : ''}${esc(ch.chat_label)}${projTag}</span>
                <span class="badge ${aCls}" style="font-size:9.5px;padding:1px 5px;white-space:nowrap;">${esc(ch.recommended_action)}</span>
              </div>`;
            }).join('');
            return `<div class="quota-acc">
              <div class="row">
                <strong>${pName} · ${p.active_primary_count || 0} chat(s)${p.active_worker_count ? ` + ${p.active_worker_count} sub` : ''}</strong>
                <span class="badge ${pCls}" style="font-size:9.5px;">${pLbl}</span>
              </div>
              <div class="meta-label tabular-nums" style="margin-top:2px;">Ritmo: <strong>${velTxt}</strong> · ${tteTxt} · ${rstTxt}${rhoTxt}</div>
              ${chatsHtml}
            </div>`;
          }).join('');

          const isoEl = q('#pool-conc-isolation');
          const isoNote = conc.workspace_isolation && conc.workspace_isolation.isolation_note;
          if (isoEl) {
            if (isoNote) {
              isoEl.style.display = '';
              isoEl.textContent = `⊘ ${isoNote}`;
            } else {
              isoEl.style.display = 'none';
            }
          }
          const spEl = q('#pool-conc-spillover');
          if (conc.spillover_hint) {
            spEl.style.display = '';
            spEl.textContent = `⇄ ${conc.spillover_hint}`;
          } else {
            spEl.style.display = 'none';
          }
        } else {
          concCard.style.display = 'none';
        }
      }
      q('#kpi-usd').textContent = `Total eq.: $${(Number(k.total_usd_equivalent) || 0).toFixed(2)}`;
      q('#kpi-firstpass').textContent = `${Math.round((Number(k.first_pass_rate) || 0) * 100)}%`;
      q('#kpi-cache').textContent = `Cache hit: ${Math.round((Number(k.avg_cache_hit_ratio) || 0) * 100)}%`;

      const adv = (lastChat && lastChat.step_advisory) || state.live_advisory;
      const advBanner = q('#live-advisory-banner');
      if (adv && adv.message) {
        advBanner.style.display = 'flex';
        advBanner.className = `banner ${adv.should_notify ? 'banner-warn' : 'banner-ok'}`;
        const stepTag = adv.advisory_scope === 'step_category'
          ? `[Passo ${(adv.done_steps || 0) + 1}/${adv.total_steps || 1} · ${adv.active_step_short_label || adv.active_step_category}] `
          : '';
        const kv = adv.kv_breakeven;
        const kvNote = (kv && adv.severity === 'keep_cache')
          ? ` (Cache miss $${Number(kv.cache_miss_usd || 0).toFixed(2)} > econ. $${Number(kv.estimated_savings_usd || 0).toFixed(2)})`
          : '';
        q('#live-advisory-text').textContent = `${stepTag}${adv.message}${kvNote && !String(adv.message).includes('cache miss') ? kvNote : ''}`;
        q('#live-advisory-badge').textContent = adv.recommended_model_id
          ? (adv.severity === 'keep_cache' ? `Manter (Cache)` : `Melhor: ${adv.recommended_model_id}`)
          : 'Alinhado';
      } else {
        advBanner.style.display = 'none';
      }

      const anom = state.pending_quota_anomaly;
      const anomBanner = q('#quota-anomaly-banner');
      if (anom) {
        anomBanner.style.display = 'flex';
        q('#quota-anomaly-text').textContent = anom.message || 'Atividade após cota 0%.';
      } else {
        anomBanner.style.display = 'none';
      }

      const accountsArr = Array.isArray(state.accounts) ? state.accounts : [];
      const activeAccObj = accountsArr.find((a) => a.id === state.active_account_id)
        || accountsArr.find((a) => a.is_active)
        || accountsArr[0]
        || null;
      const activeAcc = (activeAccObj && activeAccObj.id) || state.active_account_id || 'acc-1';
      const activeAccLabel = (activeAccObj && activeAccObj.label) || activeAcc;
      q('#live-quota-acc').textContent = activeAccLabel;
      const accActiveBadge = q('#accounts-active-badge');
      if (accActiveBadge) accActiveBadge.textContent = `Ativa: ${activeAccLabel}`;
      const lqGrid = q('#live-quota-grid');
      lqGrid.innerHTML = '';
      const liveList = Array.isArray(state.live_quota) ? state.live_quota : [];
      liveList.forEach((accQ) => {
        const box = document.createElement('div');
        box.style.cssText = 'padding:10px;border:1px solid var(--border);border-radius:12px;background:var(--card-muted);display:flex;flex-direction:column;gap:7px;';
        const wins = Array.isArray(accQ.windows) ? accQ.windows : [];
        const calWins = wins.filter((w) => w.calibrated);
        const displayWins = calWins.length ? calWins : wins.filter((w) => w.pool === 'gemini');
        const isActiveCard = accQ.account_id === activeAcc;
        let html = `<div class="row"><strong style="font-size:12.5px;">${esc(accQ.label || accQ.account_id)}</strong>${isActiveCard ? '<span class="badge">Ativa</span>' : '<span class="badge badge-subtle">Standby</span>'}</div>`;
        displayWins.forEach((w) => {
          const pLbl = w.pool === 'claude_gpt' ? 'Claude' : 'Gemini';
          const wLbl = w.window_type === '5h' ? '5h' : 'Semanal';
          if (!w.calibrated) {
            html += `<div class="quota-clickable" data-qacc="${esc(accQ.account_id)}" data-qpool="${esc(w.pool)}" data-qwin="${esc(w.window_type)}" data-qpct="80" style="padding:4px 0;"><div class="row" style="font-size:11.5px;"><span>${pLbl} ${wLbl}</span><span class="meta-label">Sem calibração · Clique p/ calibrar</span></div><div class="progress-track"><div class="progress-fill" style="width:0%"></div></div></div>`;
          } else {
            const rem = Number(w.estimated_remaining_pct ?? w.snapshot_pct ?? 0);
            const barColor = rem <= 20 ? 'var(--status-danger)' : rem <= 45 ? 'var(--status-warn)' : 'var(--status-ok)';
            const isManual = w.origin_kind === 'manual';
            const badge = isManual
              ? `<span class="badge badge-ok" title="${esc(w.origin_label || 'Manual (você)')}">Manual</span>`
              : `<span class="badge badge-warn" title="${esc(w.origin_label || 'Inferida pelo algoritmo')}">Inferida</span>`;
            const resetPill = renderResetPillHtml(w);
            const resetHint = w.reset_remaining_sec != null && w.reset_remaining_sec > 0 ? fmtResetDuration(w.reset_remaining_sec) : '';
            html += `<div class="quota-clickable" data-qacc="${esc(accQ.account_id)}" data-qpool="${esc(w.pool)}" data-qwin="${esc(w.window_type)}" data-qpct="${Math.round(rem)}" data-qreset="${esc(resetHint)}" style="padding:4px 0;" title="Clique para calibrar cota ou informar reset"><div class="row" style="font-size:11.5px;"><span>${pLbl} ${wLbl} ${badge}</span><strong class="tabular-nums">${rem.toFixed(0)}% rest.</strong></div><div class="progress-track"><div class="progress-fill" style="width:${Math.max(0, Math.min(100, rem))}%;background:${barColor}"></div></div><div class="row" style="margin-top:3px;justify-content:flex-end;">${resetPill}</div></div>`;
          }
        });
        box.innerHTML = html;
        box.querySelectorAll('.quota-clickable').forEach((el) => {
          el.addEventListener('click', () => openQuickCal(el.dataset.qacc, el.dataset.qpool, el.dataset.qwin, el.dataset.qpct, el.dataset.qreset || ''));
        });
        lqGrid.appendChild(box);
      });

      // Accounts & calibration controls (kept directly in sync with activeAcc)
      const accList = q('#accounts-list');
      const swSel = q('#switch-target');
      const expAcc = q('#exp-account');
      const prevSwVal = swSel ? swSel.value : '';
      const prevExpAcc = expAcc ? expAcc.value : '';
      if (accList) accList.innerHTML = '';
      if (swSel) swSel.innerHTML = '';
      if (expAcc) expAcc.innerHTML = '<option value="">Todas contas</option>';
      accountsArr.forEach((a) => {
        if (accList) {
          const wrap = document.createElement('div');
          wrap.style.cssText = 'display:inline-flex;align-items:center;gap:2px;';
          const pill = document.createElement('button');
          pill.type = 'button';
          pill.className = `btn btn-xs ${a.id === activeAcc ? 'btn-primary' : ''}`;
          pill.textContent = `${a.label}${a.id === activeAcc ? ' (ativa)' : ''}`;
          pill.disabled = false;
          pill.addEventListener('click', async () => {
            if (a.id === activeAcc) return;
            await switchAccountTo(a.id, pill);
          });
          const editBtn = document.createElement('button');
          editBtn.type = 'button';
          editBtn.className = 'btn btn-xs';
          editBtn.title = `Renomear ${a.label}`;
          editBtn.textContent = '✎';
          editBtn.style.cssText = 'padding:2px 6px;opacity:0.8;';
          editBtn.addEventListener('click', () => {
            wrap.innerHTML = '';
            const inp = document.createElement('input');
            inp.type = 'text';
            inp.className = 'input';
            inp.value = a.label || a.id;
            inp.style.cssText = 'width:130px;padding:3px 7px;font-size:11.5px;height:26px;';
            inp.setAttribute('aria-label', `Novo nome para ${a.id}`);
            const saveBtn = document.createElement('button');
            saveBtn.type = 'button';
            saveBtn.className = 'btn btn-primary btn-xs';
            saveBtn.textContent = '✓';
            const cancelBtn = document.createElement('button');
            cancelBtn.type = 'button';
            cancelBtn.className = 'btn btn-xs';
            cancelBtn.textContent = '✕';
            const commitRename = async () => {
              const nextLabel = inp.value.trim();
              if (!nextLabel || nextLabel === a.label) {
                if (lastGlobal) renderGlobal(lastGlobal);
                return;
              }
              saveBtn.disabled = true;
              await apiPost('/api/accounts/upsert', {
                account_id: a.id,
                label: nextLabel,
                color_token: a.color_token || '',
                plan_tier: a.plan_tier || '',
              });
              refreshAll();
            };
            saveBtn.addEventListener('click', commitRename);
            cancelBtn.addEventListener('click', () => { if (lastGlobal) renderGlobal(lastGlobal); });
            inp.addEventListener('keydown', (ev) => {
              if (ev.key === 'Enter') { ev.preventDefault(); commitRename(); }
              if (ev.key === 'Escape') { ev.preventDefault(); if (lastGlobal) renderGlobal(lastGlobal); }
            });
            wrap.appendChild(inp);
            wrap.appendChild(saveBtn);
            wrap.appendChild(cancelBtn);
            inp.focus();
            inp.select();
          });
          wrap.appendChild(pill);
          wrap.appendChild(editBtn);
          accList.appendChild(wrap);
        }
        if (swSel) {
          const o1 = document.createElement('option');
          o1.value = a.id;
          o1.textContent = `${a.label}${a.id === activeAcc ? ' (ativa)' : ''}`;
          swSel.appendChild(o1);
        }
        if (expAcc) {
          const o2 = document.createElement('option');
          o2.value = a.id;
          o2.textContent = a.label;
          expAcc.appendChild(o2);
        }
      });
      if (swSel && accountsArr.length) {
        const hasPrev = prevSwVal && accountsArr.some((a) => a.id === prevSwVal);
        if (hasPrev && prevSwVal !== activeAcc) {
          swSel.value = prevSwVal;
        } else {
          const idx = accountsArr.findIndex((a) => a.id === activeAcc);
          const nextAcc = accountsArr[(idx + 1) % accountsArr.length];
          swSel.value = (nextAcc && nextAcc.id) || accountsArr[0].id;
        }
      }
      if (expAcc) expAcc.value = prevExpAcc;

      renderTimeline(state.timeline?.blocks || [], state.timeline?.events || []);

      function renderHierarchicalGuideGrid(stateObj) {
        const guideGrid = q('#archetype-guide-grid');
        if (!guideGrid) return;
        guideGrid.innerHTML = '';
        const hg = stateObj.hierarchical_guide || {};
        const subEl = q('#rec-guide-subtitle');

        if (recScopeLevel === 'task_category' || recScopeLevel === 'step_category') {
          const list = recScopeLevel === 'task_category'
            ? (hg.task_categories || [])
            : (hg.step_categories || []);
          const unitShort = recScopeLevel === 'task_category' ? 'tarefa' : 'passo';
          if (subEl) {
            subEl.textContent = recScopeLevel === 'task_category'
              ? 'Nível 1 (Tarefa Inteira): custo e acerto agregados de todos os passos e execuções. Clique para ver o breakdown HierTS.'
              : 'Nível 2 (Passo do Checklist): recomendação por tipo de passo detectado via update_steps. Clique para ver o breakdown HierTS.';
          }
          list.forEach((g) => {
            const card = document.createElement('button');
            card.type = 'button';
            card.className = 'glass-card hover-glow';
            const isSel = recSelectedKey && recSelectedKey === `${recScopeLevel}:${g.scope_key}`;
            card.style.cssText = `text-align:left;padding:10px;cursor:pointer;display:flex;flex-direction:column;gap:4px;color:var(--foreground);${isSel ? 'border-color:var(--primary);box-shadow:0 0 0 1px var(--primary);' : ''}`;
            const nSam = Number(g.arm_samples || 0);
            const qUnit = Number(g.estimated_quota_5h_per_unit_pct || 0);
            const uUsd = Number(g.estimated_unit_usd || 0);
            const extraMeta = recScopeLevel === 'task_category' && Number(g.avg_steps_per_unit || 0) > 1
              ? ` · ~${Number(g.avg_steps_per_unit).toFixed(1)} passos`
              : '';
            card.innerHTML =
              `<div class="row"><span class="meta-label" style="font-weight:700;color:var(--foreground);">${esc(g.scope_label || g.scope_key)}</span><span class="badge ${maturityClass(g.maturity)}">${esc(g.recommended_tier)}</span></div>` +
              `<strong style="font-size:12.5px;">${esc(g.recommended_model_id)}</strong>` +
              `<div class="meta-label tabular-nums">${qUnit.toFixed(2)}%/${unitShort} · $${uUsd.toFixed(2)} · N=${nSam}${extraMeta}</div>`;
            card.addEventListener('click', () => {
              recSelectedKey = `${recScopeLevel}:${g.scope_key}`;
              saveUiPrefs({ recSelectedKey });
              renderHierarchicalGuideGrid(lastGlobal || stateObj);
              renderRecommendation(g, Number(lastGlobal?.kpis?.total_tasks || 0));
            });
            guideGrid.appendChild(card);
          });
          return;
        }

        if (subEl) {
          subEl.textContent = 'Nível 3 (Arquétipo Granular): recomendação por arquétipo de execução e bucket de contexto.';
        }
        (stateObj.archetype_guide || []).forEach((g) => {
          const card = document.createElement('button');
          card.type = 'button';
          card.className = 'glass-card hover-glow';
          card.style.cssText = 'text-align:left;padding:10px;cursor:pointer;display:flex;flex-direction:column;gap:4px;color:var(--foreground);';
          card.innerHTML =
            `<div class="row"><span class="meta-label">${esc(g.task_archetype)}</span><span class="badge ${maturityClass(g.maturity)}">${esc(g.recommended_tier)}</span></div>` +
            `<strong style="font-size:12.5px;">${esc(g.recommended_model_id)}</strong>` +
            `<div class="meta-label tabular-nums">${Number(g.estimated_quota_5h_per_task_pct || 0).toFixed(2)}%/tarefa · $${Number(g.estimated_task_usd || 0).toFixed(2)}</div>`;
          card.addEventListener('click', () => {
            q('#rec-archetype').value = g.task_archetype;
            loadRecommendation();
          });
          guideGrid.appendChild(card);
        });
      }

      renderHierarchicalGuideGrid(state);

      if (recSelectedKey && state.hierarchical_guide) {
        const [selLvl, selKey] = recSelectedKey.split(':');
        const list = selLvl === 'task_category'
          ? (state.hierarchical_guide.task_categories || [])
          : (state.hierarchical_guide.step_categories || []);
        const found = list.find((x) => x.scope_key === selKey);
        if (found) renderRecommendation(found, Number(k.total_tasks) || 0);
        else renderRecommendation(state.recommendation || {}, Number(k.total_tasks) || 0);
      } else if (recScopeLevel !== 'archetype' && state.hierarchical_guide) {
        const list = recScopeLevel === 'task_category'
          ? (state.hierarchical_guide.task_categories || [])
          : (state.hierarchical_guide.step_categories || []);
        if (list.length) renderRecommendation(list[0], Number(k.total_tasks) || 0);
        else renderRecommendation(state.recommendation || {}, Number(k.total_tasks) || 0);
      } else {
        renderRecommendation(state.recommendation || {}, Number(k.total_tasks) || 0);
      }

      const calBody = q('#cal-history-body');
      const allCalRows = state.calibration_history || [];
      const liveInfRows = allCalRows.filter((r) => Boolean(r.is_live_inference));
      const closedCalRows = allCalRows.filter((r) => !r.is_live_inference);
      const toggleLiveBtn = q('#btn-toggle-live-inf');
      if (toggleLiveBtn) {
        if (liveInfRows.length > 0) {
          toggleLiveBtn.style.display = 'inline-flex';
          toggleLiveBtn.textContent = showLiveInferences
            ? `Ocultar inferências (${liveInfRows.length})`
            : `Ver inferências (${liveInfRows.length})`;
          toggleLiveBtn.classList.toggle('btn-primary', showLiveInferences);
        } else {
          toggleLiveBtn.style.display = 'none';
        }
      }
      renderInferenceEvalSummary(state.inference_accuracy_summary || {}, lastManualCalEval);
      const calRowRank = (r) => (r.source === 'live_inference' ? 2 : (!r.is_live_inference ? 1 : 0));
      const calRows = showLiveInferences
        ? [...allCalRows].sort((a, b) => {
            const cmp = String(b.ts || '').localeCompare(String(a.ts || ''));
            return cmp !== 0 ? cmp : calRowRank(b) - calRowRank(a);
          })
        : closedCalRows;
      calBody.innerHTML = calRows.length ? '' : '<tr><td colspan="11" class="meta-label">Nenhuma calibração registrada ainda.</td></tr>';
      calRows.forEach((c) => {
        const tr = document.createElement('tr');
        const isLiveInf = Boolean(c.is_live_inference);
        const isTaskInf = isLiveInf && c.source === 'task_inference';
        if (isLiveInf) {
          tr.style.background = 'color-mix(in srgb, var(--muted-fg) 6%, transparent)';
          tr.style.opacity = isTaskInf ? '0.82' : '0.92';
        }
        const pLbl = c.pool === 'claude_gpt' ? 'Claude' : 'Gemini';
        const wLbl = c.window_type === '5h' ? '5h' : 'Sem.';
        const isManual = !isLiveInf && (c.origin_kind === 'manual' || (!c.origin_kind && ['manual', 'manual_calibration', 'early_reset_confirmed'].includes(String(c.source || '').toLowerCase())));
        const originHtml = isLiveInf
          ? `<span class="badge badge-subtle" title="${esc(c.origin_label || (isTaskInf ? 'Inferência intermediária calculada ao final da tarefa (sincronizada com Agora)' : 'Estimativa em aberto (avaliada automaticamente no próximo registro manual)'))}">${isTaskInf ? 'Inferida · tarefa' : 'Inferida · ao vivo'}</span>`
          : isManual
            ? `<span class="badge badge-ok" title="${esc(c.origin_label || 'Manual (você)')}">Manual</span>${c.auto_adjusted ? '<div class="meta-label" style="margin-top:2px;font-size:10px;color:var(--accent);">Auto-ajuste</div>' : ''}`
            : `<span class="badge badge-warn" title="${esc(c.origin_label || 'Inferida pelo algoritmo')}">Inferida</span>`;
        const ev = !isLiveInf && c.inference_eval && typeof c.inference_eval === 'object' ? c.inference_eval : null;
        const hasInferredRef = !isLiveInf && !c.is_reset && (
          (ev && ev.inferred_pct != null && ev.error_pct != null) ||
          (c.inferred_remaining_pct != null && c.inferred_error_pct != null)
        );
        const intervalStr = c.prev_remaining_pct != null
          ? `${Number(c.prev_remaining_pct).toFixed(isLiveInf ? 1 : 0)}% → ${Number(c.remaining_pct).toFixed(isLiveInf ? 1 : 0)}% (${c.is_reset ? 'Reset' : `-${Number(c.delta_pct).toFixed(1)}%`})`
          : `${Number(c.remaining_pct).toFixed(0)}% (base)`;
        let deltaCellHtml = esc(intervalStr);
        let inferSubHtml = '';
        if (hasInferredRef) {
          const infPctVal = Number(ev && ev.inferred_pct != null ? ev.inferred_pct : c.inferred_remaining_pct);
          const errVal = Number(ev && ev.error_pct != null ? ev.error_pct : c.inferred_error_pct);
          const errSign = errVal > 0 ? '+' : '';
          const realPctVal = Number(c.remaining_pct);
          const prevPctVal = c.prev_remaining_pct != null ? Number(c.prev_remaining_pct) : null;
          // Show delta from last inference -> manual only when inference moved in the right direction without overshooting
          const infInRightDirection =
            prevPctVal != null && infPctVal <= prevPctVal + 0.05 && infPctVal >= realPctVal - 0.05;
          if (infInRightDirection) {
            deltaCellHtml = `<strong>Inf. ${infPctVal.toFixed(1)}% → ${realPctVal.toFixed(0)}%</strong> <span style="opacity:0.9;">(${errSign}${errVal.toFixed(1)} pp)</span>`;
          } else {
            deltaCellHtml = `<strong>${esc(intervalStr)}</strong>`;
          }
          const subNote = infInRightDirection
            ? `Intervalo: ${esc(intervalStr)}`
            : `Inf. ${infPctVal.toFixed(1)}% (${errSign}${errVal.toFixed(1)} pp ${errVal > 0 ? 'abaixo do real' : 'acima do manual ant.'})`;
          if (ev && ev.score != null) {
            const tip = String(ev.impact_tooltip || '');
            const bStyle = ev.tone === 'danger' ? 'background:color-mix(in srgb,var(--status-danger) 18%,transparent);color:var(--status-danger);border-color:color-mix(in srgb,var(--status-danger) 45%,transparent);' : '';
            inferSubHtml =
              `<div style="margin-top:3px;display:flex;align-items:center;gap:4px;flex-wrap:wrap;">` +
              `<span class="task-tip-wrap" tabindex="0">` +
              `<span class="badge ${toneBadgeClass(ev.tone)}" style="font-size:9.5px;padding:1px 5px;cursor:help;${bStyle}">${esc(ev.label)} · ${ev.score} ⓘ</span>` +
              `<span class="task-tip-pop" role="tooltip" style="max-width:320px;">` +
              `<div class="task-tip-pop-head">Impacto no algoritmo</div>` +
              `<div>${esc(tip)}</div>` +
              `</span></span>` +
              `<span class="meta-label" style="font-size:10px;">${subNote}</span>` +
              `</div>`;
          } else {
            inferSubHtml = `<div class="meta-label" style="font-size:10px;margin-top:2px;">${subNote}</div>`;
          }
        }
        const modelsStr = (c.models_used || []).map((m) => `${m.model_id} (${m.tasks})`).join(', ') || (c.tasks_in_interval ? `${c.tasks_in_interval} tarefas` : '—');
        let ewmaHtml = c.ewma_after_pct_per_usd != null ? `${Number(c.ewma_after_pct_per_usd).toFixed(2)}%/USD` : '—';
        if (c.auto_adjusted && c.rate_before_pct_per_usd != null && c.rate_after_pct_per_usd != null) {
          ewmaHtml = `${Number(c.rate_after_pct_per_usd).toFixed(2)}%/USD<div class="meta-label" style="font-size:10px;color:var(--accent);" title="Taxa ajustada automaticamente ao calibrar">${Number(c.rate_before_pct_per_usd).toFixed(2)} → ${Number(c.rate_after_pct_per_usd).toFixed(2)}</div>`;
        }
        const pc = c.primary_chat || (Array.isArray(c.chats_used) && c.chats_used[0]) || null;
        const extraChats = Array.isArray(c.chats_used) && c.chats_used.length > 1 ? c.chats_used.length - 1 : 0;
        const chatHtml = pc ? formatChatCell(pc, extraChats) : '<span class="meta-label">—</span>';
        const agentsHtml = formatAgentsCell(Boolean(c.has_subagents || pc?.has_subagents), Number(pc?.subagent_count || 0), c.subagent_models || pc?.subagent_models || []);
        const actionHtml = isLiveInf
          ? (isTaskInf
              ? '<span class="meta-label">—</span>'
              : `<button class="btn btn-xs btn-fix-inf" data-qacc="${esc(c.account_id)}" data-qpool="${esc(c.pool)}" data-qwin="${esc(c.window_type)}" data-qpct="${Math.round(Number(c.remaining_pct || 0))}" type="button" title="Opcional: registrar valor real diretamente para esta janela">Ajustar</button>`)
          : `<button class="btn btn-xs btn-del-cal" data-snap-id="${Number(c.id)}" type="button" title="Excluir registro">✕</button>`;
        tr.innerHTML =
          `<td class="tabular-nums">${esc(fmtSpDateTime(c.ts))}</td>` +
          `<td>${esc(c.account_label || c.account_id)}</td>` +
          `<td style="white-space:normal;">${chatHtml}</td>` +
          `<td style="max-width:180px;overflow:hidden;text-overflow:ellipsis;">${agentsHtml}</td>` +
          `<td>${pLbl} · ${wLbl}</td>` +
          `<td>${originHtml}</td>` +
          `<td class="tabular-nums">${deltaCellHtml}${inferSubHtml}</td>` +
          `<td style="max-width:180px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${esc(modelsStr)}">${esc(modelsStr)}</td>` +
          `<td class="tabular-nums">$${Number(c.interval_usd || 0).toFixed(3)}</td>` +
          `<td class="tabular-nums">${ewmaHtml}</td>` +
          `<td>${actionHtml}</td>`;
        calBody.appendChild(tr);
      });
      calBody.querySelectorAll('.btn-fix-inf').forEach((btn) => {
        btn.addEventListener('click', () => {
          openQuickCal(btn.dataset.qacc, btn.dataset.qpool, btn.dataset.qwin, btn.dataset.qpct);
        });
      });
      calBody.querySelectorAll('.btn-del-cal').forEach((btn) => {
        btn.addEventListener('click', async () => {
          const sid = Number(btn.dataset.snapId);
          if (!sid) return;
          await apiPost('/api/quota/delete-calibration', { snapshot_id: sid });
          refreshAll();
        });
      });

      const health = state.model_matrix_health || {};
      const daysOld = Number(health.days_old ?? health.days_since_verified ?? 0);
      const ttlBadge = q('#matrix-ttl-badge');
      const needsAtt = Boolean(health.needs_attention ?? health.ttl_expired);
      ttlBadge.className = `badge ${needsAtt ? 'badge-warn' : 'badge-ok'}`;
      ttlBadge.textContent = needsAtt ? `Atenção (${daysOld}d)` : `OK (${daysOld}d)`;

      const tiersList = q('#tiers-list');
      tiersList.innerHTML = '';
      Object.entries(state.tiers || {}).forEach(([tier, info]) => {
        const div = document.createElement('div');
        div.className = 'row';
        div.innerHTML = `<span><span class="badge badge-subtle">${esc(tier)}</span> ${esc(info.role || '')}</span><span class="tabular-nums">${esc(info.primary || '')}</span>`;
        tiersList.appendChild(div);
      });

      const archBody = q('#archetype-body');
      const archRows = state.archetype_matrix || [];
      archBody.innerHTML = archRows.length
        ? archRows.map((r) => {
            const nT = Number(r.task_count) || 0;
            const fpT = Number(r.first_pass_tasks ?? nT);
            const fpPct = Math.round(Number(r.first_pass_rate ?? 1) * 100);
            const qSrc = r.quota_is_estimated ? 'Est.' : 'Cal.';
            return `<tr>
              <td>${esc(r.task_archetype)}</td><td>${esc(r.model_id)}</td><td><span class="badge badge-subtle">${esc(r.tier)}</span></td>
              <td class="tabular-nums">${nT}</td>
              <td class="tabular-nums"><strong>${fpPct}%</strong> <span class="meta-label">(${fpT}/${nT})</span></td>
              <td class="tabular-nums"><strong>${Number(r.avg_quota_5h_pct || 0).toFixed(2)}%</strong> <span class="meta-label">${qSrc}</span></td>
              <td class="tabular-nums">$${(Number(r.avg_usd) || 0).toFixed(2)}</td>
            </tr>`;
          }).join('')
        : '<tr><td colspan="7" class="meta-label">Sem dados ainda.</td></tr>';

      const cfg = state.settings || {};
      q('#set-autoLaunchPopup').checked = Boolean(cfg.autoLaunchPopup);
      q('#set-globalHotkeyEnabled').checked = Boolean(cfg.globalHotkeyEnabled);
      q('#set-globalHotkey').value = cfg.globalHotkey || 'Ctrl+Alt+P';
      q('#set-inlineFooterMode').value = cfg.inlineFooterMode || 'alerts_only';
      q('#set-lambdaProfile').value = cfg.lambdaProfile || 'balanced';
      q('#set-proactiveNotificationMode').value = cfg.proactiveNotificationMode || 'strong_mismatch';
      const tMode = cfg.themeMode || 'system';
      q('#set-themeMode').value = tMode;
      applyThemeMode(tMode);

      const refCfg = cfg.predictor && cfg.predictor.llmRefiner;
      if (refCfg && (!document.activeElement || !String(document.activeElement.id || '').startsWith('predcfg-'))) {
        if (q('#predcfg-enabled')) q('#predcfg-enabled').checked = Boolean(refCfg.enabled);
        if (q('#predcfg-mode')) q('#predcfg-mode').value = refCfg.mode || 'on_demand';
        if (q('#predcfg-provider')) q('#predcfg-provider').value = refCfg.provider || 'ollama';
        if (q('#predcfg-endpoint')) q('#predcfg-endpoint').value = refCfg.endpoint || 'http://127.0.0.1:11434';
        if (q('#predcfg-model')) q('#predcfg-model').value = refCfg.model || 'qwen2.5:3b';
        if (q('#predcfg-apiKeyEnvVar')) q('#predcfg-apiKeyEnvVar').value = refCfg.apiKeyEnvVar || 'GEMINI_API_KEY';
        if (q('#predcfg-timeoutSec')) q('#predcfg-timeoutSec').value = String(refCfg.timeoutSec ?? 6);
      }

      renderNotifications(state.notifications || {});
      if (lastChat) renderChatSection(lastChat, cfg);
      else if (state.latest_chat) renderChatSection(state.latest_chat, cfg);
    }

    async function loadRecommendation() {
      const arch = q('#rec-archetype').value || 'code_edit';
      const ctx = Number(q('#rec-ctx').value || 30000);
      const rec = await apiPost('/api/recommendation', {
        task_archetype: arch,
        context_tokens: ctx,
        scope_level: recScopeLevel === 'archetype' ? 'archetype' : '',
        scope_key: arch,
      });
      renderRecommendation(rec, Number(lastGlobal?.kpis?.total_tasks || 0));
    }

    qa('.rec-level-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        recScopeLevel = btn.dataset.recLevel || 'step_category';
        recSelectedKey = '';
        saveUiPrefs({ recScopeLevel, recSelectedKey: '' });
        qa('.rec-level-btn').forEach((b) => b.classList.toggle('active', b === btn));
        if (lastGlobal) renderGlobal(lastGlobal);
      });
    });

    let exploreViewMode = String(uiPrefs.exploreViewMode || 'grouped');
    const expandedGroups = new Set();
    const expandedSteps = new Set();
    let expSearchTimer = null;

    function fmtRatingSourceBadge(effRating, directRating, source) {
      if (directRating === 1 || directRating === -1) {
        return `<span class="badge badge-subtle" style="font-size:9.5px;padding:1px 5px;color:var(--accent-primary);">Direto</span>`;
      }
      if (effRating === 1 || effRating === -1) {
        const lbl = source === 'checklist' ? 'Herdado passo' : (source === 'prompt' ? 'Herdado tarefa' : 'Herdado');
        const icon = effRating === 1 ? '👍' : '👎';
        return `<span class="badge badge-subtle" style="font-size:9.5px;padding:1px 5px;opacity:.82;" title="Calibração herdada do nível superior (clique em 👍/👎 para sobrescrever só este nível)">${icon} ${lbl}</span>`;
      }
      return '';
    }

    function stepStatusGlyph(status) {
      if (status === 'done') return '<span style="color:var(--accent-primary);" title="Concluído">✓</span>';
      if (status === 'in_progress') return '<span style="color:#f59e0b;" title="Em andamento">●</span>';
      if (status === 'failed') return '<span style="color:#ef4444;" title="Falhou">✕</span>';
      if (status === 'skipped') return '<span style="opacity:.55;" title="Pulado">↷</span>';
      return '<span style="opacity:.6;" title="Pendente">○</span>';
    }

    function renderFeedbackControls(directRating, effRating, source, onVote) {
      const wrap = document.createElement('div');
      wrap.style.cssText = 'display:flex;align-items:center;gap:4px;flex-shrink:0;flex-wrap:wrap;justify-content:flex-end;';
      const badgeHtml = fmtRatingSourceBadge(effRating, directRating, source);
      if (badgeHtml) {
        const sp = document.createElement('span');
        sp.innerHTML = badgeHtml;
        wrap.appendChild(sp);
      }
      const upBtn = document.createElement('button');
      upBtn.type = 'button';
      upBtn.className = `btn btn-xs ${Number(directRating) === 1 ? 'btn-primary' : ''}`;
      upBtn.textContent = '👍';
      upBtn.title = Number(directRating) === 1 ? 'Clique novamente para limpar voto direto' : 'Boa escolha';
      if (Number(directRating) !== 1 && Number(effRating) === 1) upBtn.style.opacity = '0.7';
      upBtn.addEventListener('click', (ev) => {
        ev.stopPropagation();
        onVote(Number(directRating) === 1 ? 0 : 1);
      });

      const dnBtn = document.createElement('button');
      dnBtn.type = 'button';
      dnBtn.className = `btn btn-xs ${Number(directRating) === -1 ? 'btn-accent' : ''}`;
      dnBtn.textContent = '👎';
      dnBtn.title = Number(directRating) === -1 ? 'Clique novamente para limpar voto direto' : 'Escolha ruim / cara';
      if (Number(directRating) !== -1 && Number(effRating) === -1) dnBtn.style.opacity = '0.7';
      dnBtn.addEventListener('click', (ev) => {
        ev.stopPropagation();
        onVote(Number(directRating) === -1 ? 0 : -1);
      });

      wrap.appendChild(upBtn);
      wrap.appendChild(dnBtn);
      return wrap;
    }

    function renderExecutionRowEl(t) {
      const el = document.createElement('div');
      el.style.cssText = 'display:flex;align-items:center;justify-content:space-between;gap:8px;padding:6px 10px;border-radius:8px;background:rgba(255,255,255,0.025);border:1px solid rgba(255,255,255,0.06);flex-wrap:wrap;';
      const q5 = Number(t.quota_pct_5h ?? t.quota_pct_delta ?? 0);
      const usd = Number(t.total_usd ?? t.usd_equivalent ?? 0);
      const left = document.createElement('div');
      left.style.cssText = 'display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0;flex:1;';
      left.innerHTML =
        `<span class="badge badge-subtle" style="font-size:10.5px;">${esc(t.task_archetype || 'chat')}</span>` +
        `<span style="font-size:11.5px;">${formatModelCell(t.model_id, t.models_sequence, t.distinct_model_count)}</span>` +
        `<span class="badge badge-subtle" style="font-size:9.5px;padding:1px 5px;">${esc(t.tier || '—')}</span>` +
        `<span class="meta-label tabular-nums" style="font-size:10.5px;">${esc(fmtSpDateTime(t.started_at || t.ended_at))} · <strong>${q5.toFixed(2)}%</strong> · $${usd.toFixed(2)}</span>`;
      const fb = renderFeedbackControls(
        t.user_rating != null ? Number(t.user_rating) : null,
        t.effective_rating != null ? Number(t.effective_rating) : null,
        t.rating_source || 'implicit',
        (rating) => apiPost('/api/tasks/feedback', { scope_level: 'task', task_id: t.id, rating }).then(() => loadExplorer()),
      );
      el.appendChild(left);
      el.appendChild(fb);
      return el;
    }

    function renderHierarchicalGroups(groups) {
      const rootEl = q('#explore-hier');
      if (!rootEl) return;
      rootEl.innerHTML = '';
      if (!groups.length) {
        rootEl.innerHTML = '<div class="meta-label" style="padding:12px 4px;">Nenhuma tarefa encontrada.</div>';
        return;
      }
      groups.forEach((g) => {
        const card = document.createElement('div');
        card.style.cssText = 'border:1px solid var(--border-subtle, rgba(255,255,255,0.09));border-radius:10px;background:rgba(255,255,255,0.02);overflow:hidden;';
        const isOpen = expandedGroups.has(g.group_key);

        const hdr = document.createElement('div');
        hdr.style.cssText = 'display:flex;align-items:flex-start;justify-content:space-between;gap:10px;padding:9px 11px;cursor:pointer;';
        hdr.addEventListener('click', () => {
          if (expandedGroups.has(g.group_key)) expandedGroups.delete(g.group_key);
          else expandedGroups.add(g.group_key);
          renderHierarchicalGroups(groups);
        });

        const left = document.createElement('div');
        left.style.cssText = 'display:flex;align-items:flex-start;gap:8px;min-width:0;flex:1;';
        const chev = `<span style="font-size:12px;opacity:.75;margin-top:2px;flex-shrink:0;">${isOpen ? '▾' : '▸'}</span>`;
        const metaParts = [];
        if (g.chat_title || g.chat_label) metaParts.push(esc(g.chat_title || g.chat_label));
        if (g.project_name) metaParts.push(`📁 ${esc(g.project_name)}`);
        if (g.checklist_count > 0) metaParts.push(`${g.checklist_count} passos`);
        metaParts.push(`${g.task_count} exec.`);
        const archChips = (g.archetypes || []).slice(0, 4).map((a) => `<span class="badge badge-subtle" style="font-size:9.5px;padding:1px 5px;">${esc(a)}</span>`).join(' ');
        left.innerHTML =
          `${chev}` +
          `<div style="min-width:0;flex:1;display:flex;flex-direction:column;gap:3px;">` +
          `  <div style="font-size:12.5px;font-weight:600;line-height:1.35;word-break:break-word;">${esc(g.prompt_title || 'Tarefa')}</div>` +
          `  <div class="meta-label" style="font-size:10.5px;display:flex;flex-wrap:wrap;gap:6px;align-items:center;">` +
          `    <span class="tabular-nums">${esc(fmtSpDateTime(g.ended_at || g.started_at))}</span>` +
          `    <span>· ${metaParts.join(' · ')}</span>` +
          `    <span>· <strong>${Number(g.quota_pct_5h || 0).toFixed(2)}%</strong> · $${Number(g.total_usd || 0).toFixed(2)}</span>` +
          `    ${archChips}` +
          `  </div>` +
          `</div>`;

        const fb = renderFeedbackControls(
          g.prompt_rating != null ? Number(g.prompt_rating) : null,
          g.effective_rating != null ? Number(g.effective_rating) : null,
          g.rating_source || 'implicit',
          (rating) => apiPost('/api/tasks/feedback', {
            scope_level: 'prompt',
            conversation_id: g.conversation_id,
            root_task_seq: g.root_task_seq,
            rating,
          }).then(() => loadExplorer()),
        );
        hdr.appendChild(left);
        hdr.appendChild(fb);
        card.appendChild(hdr);

        if (isOpen) {
          const body = document.createElement('div');
          body.style.cssText = 'border-top:1px solid rgba(255,255,255,0.07);padding:8px 10px 10px 22px;display:flex;flex-direction:column;gap:7px;';

          const steps = Array.isArray(g.checklist_steps) ? g.checklist_steps : [];
          steps.forEach((st) => {
            const skey = `${g.group_key}:s:${st.checklist_step_id}`;
            const sOpen = expandedSteps.has(skey);
            const sBox = document.createElement('div');
            sBox.style.cssText = 'border-left:2px solid var(--accent-primary, #2a9d8f);padding-left:9px;display:flex;flex-direction:column;gap:5px;';

            const sHdr = document.createElement('div');
            sHdr.style.cssText = 'display:flex;align-items:center;justify-content:space-between;gap:8px;cursor:pointer;padding:4px 6px;border-radius:7px;background:rgba(255,255,255,0.03);flex-wrap:wrap;';
            sHdr.addEventListener('click', () => {
              if (expandedSteps.has(skey)) expandedSteps.delete(skey);
              else expandedSteps.add(skey);
              renderHierarchicalGroups(groups);
            });

            const sLeft = document.createElement('div');
            sLeft.style.cssText = 'display:flex;align-items:center;gap:6px;min-width:0;flex:1;flex-wrap:wrap;';
            const sTasks = Array.isArray(st.tasks) ? st.tasks : [];
            const sCalls = Number(st.step_calls || 0);
            const sExecLbl = st.task_count > 0
              ? `${st.task_count} exec.${sCalls > 1 ? ` · ${sCalls} steps` : ''}`
              : (sCalls > 0 ? `${sCalls} steps` : '0 exec.');
            const sArch = Array.isArray(st.archetypes) && st.archetypes.length ? String(st.archetypes[0]) : '';
            const sMod = Array.isArray(st.models) && st.models.length ? String(st.models[0]) : '';
            const archBadge = sArch ? `<span class="badge badge-subtle" style="font-size:9.5px;padding:1px 5px;text-transform:uppercase;">${esc(sArch)}</span>` : '';
            const modBadge = sMod ? `<span class="meta-label" style="font-size:10px;">${esc(sMod)}</span>` : '';
            sLeft.innerHTML =
              `<span style="font-size:11px;opacity:.7;">${sTasks.length ? (sOpen ? '▾' : '▸') : '·'}</span>` +
              `${stepStatusGlyph(st.status)}` +
              `<span style="font-size:12px;font-weight:500;">${esc(st.title)}</span>` +
              `<span class="meta-label tabular-nums" style="font-size:10.5px;">(${sExecLbl} · ${Number(st.quota_pct_5h || 0).toFixed(2)}% · $${Number(st.total_usd || 0).toFixed(2)})</span>` +
              `${archBadge}${modBadge}`;

            const sFb = renderFeedbackControls(
              st.checklist_rating != null ? Number(st.checklist_rating) : null,
              st.effective_rating != null ? Number(st.effective_rating) : null,
              st.rating_source || 'implicit',
              (rating) => apiPost('/api/tasks/feedback', {
                scope_level: 'checklist',
                checklist_step_id: st.checklist_step_id,
                rating,
              }).then(() => loadExplorer()),
            );
            sHdr.appendChild(sLeft);
            sHdr.appendChild(sFb);
            sBox.appendChild(sHdr);

            if (sOpen && sTasks.length) {
              const tList = document.createElement('div');
              tList.style.cssText = 'display:flex;flex-direction:column;gap:4px;padding-left:14px;';
              sTasks.forEach((t) => tList.appendChild(renderExecutionRowEl(t)));
              sBox.appendChild(tList);
            }
            body.appendChild(sBox);
          });

          const unassigned = Array.isArray(g.unassigned_tasks) ? g.unassigned_tasks : [];
          if (unassigned.length) {
            const uWrap = document.createElement('div');
            uWrap.style.cssText = 'display:flex;flex-direction:column;gap:4px;';
            if (steps.length) {
              const uLbl = document.createElement('div');
              uLbl.className = 'meta-label';
              uLbl.style.fontSize = '10px';
              uLbl.textContent = 'Execuções fora de checklist:';
              uWrap.appendChild(uLbl);
            }
            unassigned.forEach((t) => uWrap.appendChild(renderExecutionRowEl(t)));
            body.appendChild(uWrap);
          }

          card.appendChild(body);
        }
        rootEl.appendChild(card);
      });
    }

    async function loadExplorer() {
      exploreLoaded = true;
      const res = await apiPost('/api/explore', {
        period: q('#exp-period').value,
        account_id: q('#exp-account').value,
        project_name: q('#exp-project').value,
        model_id: q('#exp-model').value,
        tier: q('#exp-tier').value,
        pool: q('#exp-pool').value,
        task_archetype: q('#exp-arch').value,
        task_query: q('#exp-task-q') ? q('#exp-task-q').value.trim() : '',
        errors_only: q('#exp-errors').checked,
        limit: 80,
      });
      const facets = res.facets || {};
      const fillFacet = (selId, defaultLbl, items, savedPrefKey) => {
        const el = q(selId);
        if (!el || !Array.isArray(items)) return;
        const cur = el.value || (savedPrefKey && uiPrefs[savedPrefKey] ? String(uiPrefs[savedPrefKey]) : '');
        el.innerHTML = `<option value="">${defaultLbl}</option>`;
        items.forEach((v) => {
          const o = document.createElement('option');
          o.value = v;
          o.textContent = v;
          el.appendChild(o);
        });
        el.value = cur;
      };
      fillFacet('#exp-project', 'Todos projetos', facets.projects, 'expProject');
      fillFacet('#exp-model', 'Todos modelos', facets.models, 'expModel');
      fillFacet('#exp-arch', 'Todos arq.', facets.archetypes, 'expArch');

      const rows = res.rows || res.tasks || res.items || [];
      const groups = res.groups || [];
      const totalExecs = res.total ?? res.total_count ?? rows.length;
      const totalGroups = res.total_groups ?? groups.length;
      q('#explore-summary').textContent = `${totalGroups} tarefas · ${totalExecs} exec.`;

      const hierEl = q('#explore-hier');
      const flatWrap = q('#explore-flat-wrap');
      if (hierEl && flatWrap) {
        hierEl.style.display = exploreViewMode === 'grouped' ? 'flex' : 'none';
        flatWrap.style.display = exploreViewMode === 'flat' ? 'block' : 'none';
      }

      if (exploreViewMode === 'grouped') {
        renderHierarchicalGroups(groups);
        return;
      }

      const tbody = q('#explore-body');
      tbody.innerHTML = rows.length ? '' : '<tr><td colspan="7" class="meta-label">Nenhuma tarefa encontrada.</td></tr>';
      rows.forEach((t) => {
        const tr = document.createElement('tr');
        const q5 = Number(t.quota_pct_5h ?? t.quota_pct_delta ?? 0);
        const qw = Number(t.quota_pct_weekly ?? 0);
        const chatHtml = formatChatCell(t, 0);
        const agentsHtml = formatAgentsCell(Boolean(t.has_subagents), Number(t.subagent_count || 0), t.subagent_models || [], Number(t.task_subagent_count || 0), t.task_subagent_models || []);
        const stepTag = t.checklist_step_title ? `<div class="meta-label" style="font-size:10px;margin-top:2px;">☑ ${esc(t.checklist_step_title)}</div>` : '';
        const taskHtml = formatTaskCell(t, t.task_archetype) + stepTag;
        const modelHtml = formatModelCell(t.model_id, t.models_sequence, t.distinct_model_count);
        const directR = t.user_rating != null ? Number(t.user_rating) : null;
        const effR = t.effective_rating != null ? Number(t.effective_rating) : null;
        const upCls = directR === 1 ? 'btn-primary' : '';
        const dnCls = directR === -1 ? 'btn-accent' : '';
        const srcBadge = fmtRatingSourceBadge(effR, directR, t.rating_source || 'implicit');
        tr.innerHTML =
          `<td class="tabular-nums" style="white-space:nowrap;font-size:11px;">${esc(fmtSpDateTime(t.started_at || t.ended_at))}</td>` +
          `<td style="white-space:normal;">${chatHtml}</td>` +
          `<td style="max-width:130px;">${agentsHtml}</td>` +
          `<td style="overflow:visible;">${taskHtml}</td>` +
          `<td style="white-space:normal;max-width:155px;"><div style="display:flex;align-items:center;gap:4px;flex-wrap:wrap;line-height:1.25;"><span>${modelHtml}</span><span class="badge badge-subtle" style="font-size:9.5px;padding:1px 5px;">${esc(t.tier)}</span></div></td>` +
          `<td class="tabular-nums" style="white-space:nowrap;line-height:1.3;"><div><strong>${q5.toFixed(2)}%</strong> · $${Number(t.total_usd ?? t.usd_equivalent ?? 0).toFixed(2)}</div><div class="meta-label" style="font-size:10px;">Sem ${qw.toFixed(2)}% · $${Number(t.usd_per_turn || 0).toFixed(3)}/t</div></td>` +
          `<td style="white-space:nowrap;"><div style="display:flex;align-items:center;gap:4px;">${srcBadge}<button class="btn btn-xs fb-up ${upCls}" type="button" title="Boa escolha">👍</button><button class="btn btn-xs fb-dn ${dnCls}" type="button" title="Escolha ruim / cara">👎</button></div></td>`;
        tr.querySelector('.fb-up').addEventListener('click', () => apiPost('/api/tasks/feedback', { scope_level: 'task', task_id: t.id, rating: directR === 1 ? 0 : 1 }).then(() => loadExplorer()));
        tr.querySelector('.fb-dn').addEventListener('click', () => apiPost('/api/tasks/feedback', { scope_level: 'task', task_id: t.id, rating: directR === -1 ? 0 : -1 }).then(() => loadExplorer()));
        tbody.appendChild(tr);
      });
    }

    async function loadLongTerm() {
      longTermLoaded = true;
      const res = await apiGet(`/api/long-term?horizon=${encodeURIComponent(currentHorizon)}`);
      const series = res.months || res.monthly || res.series || [];
      const tot = res.totals || {
        total_tasks: series.reduce((a, s) => a + (Number(s.task_count) || 0), 0),
        total_usd: series.reduce((a, s) => a + (Number(s.total_usd ?? s.usd_equivalent ?? s.usd) || 0), 0),
        total_savings_usd: series.reduce((a, s) => a + (Number(s.total_savings_usd) || 0), 0),
        first_pass_rate: series.length
          ? series.reduce((a, s) => a + (Number(s.first_pass_rate ?? 1) || 0), 0) / series.length
          : 1,
      };
      q('#lt-tasks').textContent = String(tot.total_tasks || 0);
      q('#lt-usd').textContent = `$${Number(tot.total_usd || 0).toFixed(2)}`;
      q('#lt-savings').textContent = `$${Number(tot.total_savings_usd || 0).toFixed(2)}`;
      q('#lt-fp').textContent = `${Math.round(Number(tot.first_pass_rate ?? 1) * 100)}%`;

      const tb = q('#lt-table-body');
      if (tb) {
        tb.innerHTML = series.length ? '' : '<tr><td colspan="6" class="meta-label">Sem histórico ainda.</td></tr>';
        series.slice().reverse().forEach((m) => {
          const tr = document.createElement('tr');
          const ex = (Number(m.exhaustions_5h) || 0) + (Number(m.exhaustions_weekly) || 0);
          tr.innerHTML =
            `<td class="tabular-nums">${esc(m.month_key || m.month || '—')}</td>` +
            `<td class="tabular-nums">${Number(m.task_count || 0)}</td>` +
            `<td class="tabular-nums">${Number(m.total_hours || 0).toFixed(1)}h</td>` +
            `<td class="tabular-nums">$${Number(m.total_usd ?? m.usd_equivalent ?? 0).toFixed(2)}</td>` +
            `<td class="tabular-nums">$${Number(m.total_savings_usd || 0).toFixed(2)}</td>` +
            `<td class="tabular-nums">${ex}</td>`;
          tb.appendChild(tr);
        });
      }

      const svg = q('#lt-chart-svg');
      if (!series.length) {
        svg.innerHTML = '<text x="16" y="70" fill="var(--muted-fg)" font-size="12">Sem dados mensais suficientes.</text>';
        return;
      }
      const maxUsd = Math.max(0.01, ...series.map((s) => Number(s.total_usd ?? s.usd_equivalent ?? s.usd ?? 0)));
      const w = 760 / series.length;
      svg.innerHTML = series
        .map((s, i) => {
          const val = Number(s.total_usd ?? s.usd_equivalent ?? s.usd ?? 0);
          const h = Math.max(6, (val / maxUsd) * 95);
          const x = 20 + i * w;
          const y = 115 - h;
          const label = String(s.month_key || s.month || '');
          const barW = Math.min(80, Math.max(12, w - 10));
          return `<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${h.toFixed(1)}" rx="4" fill="var(--primary)"><title>${esc(label)}: $${val.toFixed(2)} (${Number(s.task_count || 0)} tarefas)</title></rect>` +
            `<text x="${(x + 2).toFixed(1)}" y="132" fill="var(--muted-fg)" font-size="10">${esc(label)}</text>`;
        })
        .join('');
    }

    let activeConvId = '';
    let activeWorkspace = '';

    function populateChatSelect(selEl, recentSessions, currentChat, pinnedId) {
      if (!selEl) return;
      const sessions = Array.isArray(recentSessions) ? recentSessions : [];
      const curCid = String(currentChat?.conversation_id || '').trim();
      const hostCid = String(currentChat?.host_active_conversation_id || (surface === 'aux' ? activeConvId : '') || '').trim();
      const items = [];
      const seen = new Set();
      if (curCid) {
        const cm = currentChat?.chat_meta || {};
        seen.add(curCid);
        items.push({
          conversation_id: curCid,
          chat_title: cm.chat_title || cm.chat_label || '',
          project_name: cm.project_name || '',
          repo_name: cm.repo_name || '',
          chat_short_id: cm.chat_short_id || curCid.slice(0, 8),
        });
      }
      sessions.forEach((s) => {
        const cid = String(s?.conversation_id || '').trim();
        if (!cid || seen.has(cid)) return;
        seen.add(cid);
        items.push(s);
      });
      selEl.innerHTML = '';
      if (pinnedId) {
        const autoOpt = document.createElement('option');
        autoOpt.value = '';
        autoOpt.textContent = '↺ Acompanhar chat aberto (auto)';
        selEl.appendChild(autoOpt);
      }
      if (!items.length) {
        const emptyOpt = document.createElement('option');
        emptyOpt.value = '';
        emptyOpt.textContent = 'Nenhum chat recente';
        selEl.appendChild(emptyOpt);
        return;
      }
      items.forEach((item) => {
        const cid = String(item.conversation_id || '').trim();
        const sid = String(item.chat_short_id || cid.slice(0, 8));
        const title = String(item.chat_title || item.chat_label || `Chat ${sid}`).trim();
        const tag = String(item.repo_name || item.project_name || '').trim();
        const isHost = hostCid && cid === hostCid;
        const opt = document.createElement('option');
        opt.value = cid;
        const shortTitle = title.length > 42 ? `${title.slice(0, 40)}…` : title;
        opt.textContent = `${isHost ? '● ' : ''}${shortTitle}${tag && tag.toLowerCase() !== title.toLowerCase() ? ` · ${tag}` : ''} (${sid})`;
        selEl.appendChild(opt);
      });
      if (pinnedId && seen.has(pinnedId)) {
        selEl.value = pinnedId;
      } else if (curCid && seen.has(curCid)) {
        selEl.value = curCid;
      }
    }

    function updatePinButtonUi(btnEl, pinnedId, currentChat) {
      if (!btnEl) return;
      const isPinned = Boolean(pinnedId);
      btnEl.classList.toggle('btn-primary', isPinned);
      btnEl.setAttribute('aria-pressed', isPinned ? 'true' : 'false');
      if (isPinned) {
        const title = currentChat?.chat_meta?.chat_title || String(pinnedId).slice(0, 8);
        btnEl.textContent = '📌 Fixado';
        btnEl.title = `Chat "${title}" fixado apenas nesta tela. Clique para desmarcar e voltar a acompanhar o chat aberto.`;
      } else {
        btnEl.textContent = '📌 Fixar';
        btnEl.title = 'Acompanhando o chat aberto. Clique para fixar este chat apenas nesta tela.';
      }
    }

    function setPinnedChat(cid) {
      const next = String(cid || '').trim();
      pinnedConvId = next;
      const key = getPinStorageKey(activeConvId);
      try {
        if (next) window.sessionStorage.setItem(key, next);
        else window.sessionStorage.removeItem(key);
      } catch {
        // ignore storage errors
      }
      if (surface !== 'aux') {
        saveUiPrefs({ pinnedConvId: next });
      }
      updatePinButtonUi(q('#chat-pin-btn'), pinnedConvId, lastChat);
      refreshAll();
    }

    function togglePinChat() {
      if (pinnedConvId) {
        setPinnedChat('');
      } else {
        const curCid = String(lastChat?.conversation_id || activeConvId || '').trim();
        if (curCid) setPinnedChat(curCid);
      }
    }

    function readHostContext() {
      const params = new URLSearchParams(window.location.search);
      const rawCid = readRawHostCid();
      const cid = (rawCid || activeConvId || '').trim();
      const ws = (activeWorkspace || params.get('workspace') || '').trim();
      return { conversationId: cid, workspace: ws };
    }

    async function reportHostActiveChat(cid, ws, force = false) {
      if (surface !== 'aux') return;
      if (!force && document.visibilityState !== 'visible') return;
      const cleanCid = String(cid || '').trim();
      const cleanWs = String(ws || '').trim();
      if (!cleanCid) return;
      if (!force && cleanCid === lastReportedHostCid && cleanWs === lastReportedHostWs) return;
      lastReportedHostCid = cleanCid;
      lastReportedHostWs = cleanWs;
      try {
        await apiPost('/api/active-chat', { conversationId: cleanCid, workspace: cleanWs });
      } catch {
        // allow retry on next tick
        lastReportedHostCid = '';
      }
    }

    async function fetchChatState() {
      const hostCtx = readHostContext();
      if (pinnedConvId) {
        return apiPost('/api/chat', { conversationId: pinnedConvId, workspace: '' });
      }
      if (surface === 'aux' && hostCtx.conversationId) {
        return apiPost('/api/chat', {
          conversationId: hostCtx.conversationId,
          workspace: hostCtx.workspace,
        });
      }
      return apiPost('/api/chat', { conversationId: '', workspace: '' });
    }

    async function refreshAll() {
      try {
        const hostCtx = readHostContext();
        if (surface === 'aux' && hostCtx.conversationId) {
          reportHostActiveChat(hostCtx.conversationId, hostCtx.workspace);
        }
        const [g, c] = await Promise.all([apiGet('/api/global'), fetchChatState()]);
        lastChat = c;
        renderGlobal(g);
        if (onStateUpdate) onStateUpdate({ global: g, chat: c });
      } catch {
        // ignore transient refresh error
      }
    }

    const chatSwitcherSel = q('#chat-switcher-sel');
    if (chatSwitcherSel) {
      chatSwitcherSel.addEventListener('change', () => {
        const val = String(chatSwitcherSel.value || '').trim();
        setPinnedChat(val);
      });
    }
    const chatPinBtn = q('#chat-pin-btn');
    if (chatPinBtn) {
      chatPinBtn.addEventListener('click', togglePinChat);
    }

    // Event bindings
    q('#btn-refresh').addEventListener('click', refreshAll);
    const restartBtn = q('#btn-restart-plugin');
    if (restartBtn) {
      restartBtn.addEventListener('click', async () => {
        restartBtn.disabled = true;
        restartBtn.textContent = 'Reiniciando...';
        try {
          await apiPost('/api/plugin/restart', { hard: true });
        } catch {
          // Expected if sidecar exits immediately to restart
        }
        // Poll until sidecar is back up (restart_policy: always), then hard-reload UI with cache-busting
        const deadline = Date.now() + 6000;
        const waitBack = async () => {
          while (Date.now() < deadline) {
            await new Promise((r) => setTimeout(r, 300));
            try {
              const res = await fetch('/api/accounts', { cache: 'no-store' });
              if (res.ok) break;
            } catch {
              // still restarting
            }
          }
          const base = window.location.pathname || '/aux';
          const nextParams = new URLSearchParams(window.location.search);
          const preserveCid = readRawHostCid() || activeConvId;
          if (surface === 'aux' && preserveCid && !nextParams.get('conversationId')) {
            nextParams.set('conversationId', preserveCid);
          }
          if (surface === 'aux' && activeWorkspace && !nextParams.get('workspace')) {
            nextParams.set('workspace', activeWorkspace);
          }
          nextParams.set('v', String(Date.now()));
          window.location.replace(`${base}?${nextParams.toString()}`);
        };
        waitBack();
      });
    }
    const popupBtn = q('#btn-popup');
    if (popupBtn) popupBtn.addEventListener('click', () => apiPost('/api/popup/toggle', {}));

    qa('.zoom-btn').forEach((b) => b.addEventListener('click', () => {
      currentZoom = b.dataset.zoom;
      saveUiPrefs({ timelineZoom: currentZoom });
      qa('.zoom-btn').forEach((x) => x.classList.toggle('btn-primary', x === b));
      if (lastGlobal) renderTimeline(lastGlobal.timeline?.blocks || [], lastGlobal.timeline?.events || []);
    }));

    qa('.lt-horizon').forEach((b) => b.addEventListener('click', () => {
      currentHorizon = b.dataset.horizon;
      saveUiPrefs({ ltHorizon: currentHorizon });
      qa('.lt-horizon').forEach((x) => x.classList.toggle('btn-primary', x === b));
      loadLongTerm();
    }));

    q('#btn-run-rollup').addEventListener('click', async () => {
      const res = await apiPost('/api/maintenance/rollup', { days: 90 });
      q('#lt-rollup-status').textContent = `Rollup concluído (${res.archived_tasks ?? 0} tarefas arquivadas).`;
      loadLongTerm();
    });

    q('#btn-run-rec').addEventListener('click', loadRecommendation);
    q('#rec-archetype').addEventListener('change', () => {
      saveUiPrefs({ recArchetype: q('#rec-archetype').value });
      loadRecommendation();
    });
    q('#rec-ctx').addEventListener('change', () => {
      saveUiPrefs({ recCtx: q('#rec-ctx').value });
      loadRecommendation();
    });

    function persistExplorerPrefs() {
      saveUiPrefs({
        expPeriod: q('#exp-period') ? q('#exp-period').value : '7d',
        expAccount: q('#exp-account') ? q('#exp-account').value : '',
        expProject: q('#exp-project') ? q('#exp-project').value : '',
        expModel: q('#exp-model') ? q('#exp-model').value : '',
        expTier: q('#exp-tier') ? q('#exp-tier').value : '',
        expPool: q('#exp-pool') ? q('#exp-pool').value : '',
        expArch: q('#exp-arch') ? q('#exp-arch').value : '',
        expTaskQ: q('#exp-task-q') ? q('#exp-task-q').value : '',
        expErrors: q('#exp-errors') ? Boolean(q('#exp-errors').checked) : false,
        exploreViewMode,
      });
    }

    qa('.exp-preset').forEach((btn) => btn.addEventListener('click', () => {
      qa('.exp-preset').forEach((b) => b.classList.toggle('active', b === btn));
      q('#exp-period').value = btn.dataset.period;
      persistExplorerPrefs();
      loadExplorer();
    }));
    qa('.exp-view-btn').forEach((btn) => btn.addEventListener('click', () => {
      exploreViewMode = btn.dataset.view === 'flat' ? 'flat' : 'grouped';
      qa('.exp-view-btn').forEach((b) => b.classList.toggle('active', b === btn));
      persistExplorerPrefs();
      loadExplorer();
    }));
    if (q('#exp-task-q')) {
      q('#exp-task-q').addEventListener('input', () => {
        persistExplorerPrefs();
        if (expSearchTimer) clearTimeout(expSearchTimer);
        expSearchTimer = setTimeout(() => loadExplorer(), 180);
      });
    }
    ['#exp-period', '#exp-account', '#exp-project', '#exp-model', '#exp-tier', '#exp-pool', '#exp-arch', '#exp-errors']
      .forEach((id) => q(id).addEventListener('change', () => { persistExplorerPrefs(); loadExplorer(); }));

    async function switchAccountTo(targetId, triggerBtn, extraPayload) {
      if (!targetId) return;
      if (triggerBtn) triggerBtn.disabled = true;
      try {
        await apiPost('/api/accounts/switch', Object.assign({ target_account_id: targetId }, extraPayload || {}));
        if (lastGlobal) {
          lastGlobal.active_account_id = targetId;
          if (Array.isArray(lastGlobal.accounts)) {
            lastGlobal.accounts = lastGlobal.accounts.map((acc) => Object.assign({}, acc, { is_active: acc.id === targetId }));
          }
          if (Array.isArray(lastGlobal.live_quota)) {
            lastGlobal.live_quota = lastGlobal.live_quota.map((qItem) => Object.assign({}, qItem, { is_active: qItem.account_id === targetId }));
          }
          renderGlobal(lastGlobal);
        }
        await refreshAll();
      } catch (err) {
        console.error('[agy-pulse] switch account failed:', err);
      } finally {
        if (triggerBtn) triggerBtn.disabled = false;
      }
    }

    const btnSwitchAcc = q('#btn-switch-acc');
    if (btnSwitchAcc) {
      btnSwitchAcc.addEventListener('click', async () => {
        const targetId = q('#switch-target').value;
        await switchAccountTo(targetId, btnSwitchAcc);
      });
    }

    q('#btn-exhaust').addEventListener('click', async () => {
      await switchAccountTo(q('#switch-target').value, q('#btn-exhaust'), {
        exhausted_window: q('#exhaust-win').value,
        pool: q('#exhaust-pool').value,
      });
    });

    q('#btn-cal').addEventListener('click', async () => {
      const pct = Math.max(0, Math.min(100, Number(q('#cal-pct').value) || 0));
      const rawReset = String(q('#cal-reset')?.value || '').trim();
      const payload = {
        account_id: lastGlobal?.active_account_id || 'acc-1',
        pool: q('#exhaust-pool').value,
        window_type: q('#exhaust-win').value,
        remaining_fraction: pct / 100,
        source: 'manual',
      };
      if (rawReset) payload.reset_time = rawReset;
      const res = await apiPost('/api/quota/calibrate', payload);
      if (q('#cal-reset')) q('#cal-reset').value = '';
      if (res && res.snapshot && res.snapshot.inference_eval && res.snapshot.inference_eval.score != null) {
        lastManualCalEval = res.snapshot.inference_eval;
      }
      refreshAll();
    });

    q('#btn-anomaly-switch').addEventListener('click', async () => {
      const a = lastGlobal?.pending_quota_anomaly;
      if (!a) return;
      await apiPost('/api/quota/resolve-anomaly', {
        resolution: 'switch_account',
        account_id: a.account_id,
        pool: a.pool,
        window_type: a.window_type,
      });
      refreshAll();
    });
    q('#btn-anomaly-reset').addEventListener('click', async () => {
      const a = lastGlobal?.pending_quota_anomaly;
      if (!a) return;
      await apiPost('/api/quota/resolve-anomaly', {
        resolution: 'early_reset',
        account_id: a.account_id,
        pool: a.pool,
        window_type: a.window_type,
      });
      refreshAll();
    });

    q('#btn-refresh-models').addEventListener('click', async () => {
      const res = await apiPost('/api/models/refresh', {});
      lastRefreshPrompt = res.fallbackPrompt || '';
      q('#refresh-models-out').textContent = res.started ? 'Atualização iniciada.' : 'Use o botão Copiar Prompt para rodar --refresh-models manualmente.';
      q('#btn-copy-refresh').style.display = lastRefreshPrompt ? 'inline-flex' : 'none';
    });
    q('#btn-copy-refresh').addEventListener('click', () => {
      if (lastRefreshPrompt && navigator.clipboard) navigator.clipboard.writeText(lastRefreshPrompt);
    });

    const priceModal = q('#price-sync-modal');
    q('#btn-sync-prices').addEventListener('click', async () => {
      const res = await apiPost('/api/pricing/sync-preview', {});
      pendingPriceUpdates = res.updates || [];
      q('#price-sync-summary').textContent = `${pendingPriceUpdates.length} alterações`;
      q('#price-sync-diff-list').innerHTML = pendingPriceUpdates.length
        ? pendingPriceUpdates.map((u) => `<div><strong>${esc(u.model_id)}</strong>: in $${u.input_per_1m} · out $${u.output_per_1m}</div>`).join('')
        : '<div class="meta-label">Preços já estão sincronizados.</div>';
      q('#btn-confirm-price-sync').disabled = !pendingPriceUpdates.length;
      if (typeof priceModal.showModal === 'function') priceModal.showModal();
    });
    q('#btn-cancel-price-sync').addEventListener('click', () => priceModal.close());
    q('#btn-confirm-price-sync').addEventListener('click', async () => {
      await apiPost('/api/pricing/sync-apply', { updates: pendingPriceUpdates });
      priceModal.close();
      refreshAll();
    });

    function applyThemeMode(mode) {
      const m = (mode === 'light' || mode === 'dark') ? mode : 'system';
      const sysDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
      const resolved = m === 'system' ? (sysDark ? 'dark' : 'light') : m;
      document.documentElement.setAttribute('data-theme', resolved);
      const tBtn = q('#btn-theme-toggle');
      if (tBtn) tBtn.textContent = resolved === 'dark' ? '☀️' : '🌙';
    }

    q('#btn-theme-toggle').addEventListener('click', async () => {
      const cur = document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
      const next = cur === 'dark' ? 'light' : 'dark';
      applyThemeMode(next);
      q('#set-themeMode').value = next;
      await apiPost('/api/settings', { themeMode: next });
    });

    q('#btn-save-settings').addEventListener('click', async () => {
      const nextTheme = q('#set-themeMode').value || 'system';
      await apiPost('/api/settings', {
        autoLaunchPopup: q('#set-autoLaunchPopup').checked,
        globalHotkeyEnabled: q('#set-globalHotkeyEnabled').checked,
        globalHotkey: q('#set-globalHotkey').value.trim() || 'Ctrl+Alt+P',
        inlineFooterMode: q('#set-inlineFooterMode').value,
        lambdaProfile: q('#set-lambdaProfile').value,
        proactiveNotificationMode: q('#set-proactiveNotificationMode').value,
        themeMode: nextTheme,
      });
      applyThemeMode(nextTheme);
      q('#settings-status').textContent = 'Salvo.';
      setTimeout(() => { q('#settings-status').textContent = ''; }, 2000);
      refreshAll();
    });

    async function saveNotifConfig(silent) {
      notifCfgLockUntil = Date.now() + 2500;
      const vol = Math.max(0.1, Math.min(1.0, (Number(q('#ncfg-soundVolume').value) || 50) / 100));
      await apiPost('/api/settings', {
        notifications: {
          enabled: q('#ncfg-enabled').checked,
          showToastCards: q('#ncfg-showToastCards').checked,
          soundEnabled: q('#ncfg-soundEnabled').checked,
          predictiveSoundEnabled: q('#ncfg-predictiveSoundEnabled').checked,
          predictiveToastPolicy: q('#ncfg-predictiveToastPolicy').value || 'high_only',
          soundPreset: q('#ncfg-soundPreset').value || 'chime',
          soundVolume: vol,
          quietHoursEnabled: q('#ncfg-quietHoursEnabled').checked,
          toastDurationSec: Math.max(0, Math.min(60, Number(q('#ncfg-toastDurationSec').value) || 0)),
          quietHoursStart: q('#ncfg-quietHoursStart').value || '22:00',
          quietHoursEnd: q('#ncfg-quietHoursEnd').value || '08:00',
          categories: {
            modelMismatch: q('#ncat-modelMismatch').checked,
            quotaLow: q('#ncat-quotaLow').checked,
            quotaAnomaly: q('#ncat-quotaAnomaly').checked,
            contextCompact: q('#ncat-contextCompact').checked,
            calibrationStale: q('#ncat-calibrationStale').checked,
            matrixExpired: q('#ncat-matrixExpired').checked,
            quotaRunwayRisk: q('#ncat-quotaRunwayRisk').checked,
            quotaSurplus: q('#ncat-quotaSurplus').checked,
            contextForecast: q('#ncat-contextForecast').checked,
            reworkLoopRisk: q('#ncat-reworkLoopRisk').checked,
          },
          thresholds: {
            quota5hWarnPct: Math.max(5, Math.min(90, Number(q('#ncfg-quota5hWarnPct').value) || 25)),
            quota5hCriticalPct: Math.max(1, Math.min(50, Number(q('#ncfg-quota5hCriticalPct').value) || 10)),
            contextWarnPct: Math.max(30, Math.min(100, Number(q('#ncfg-contextWarnPct').value) || 75)),
          },
        },
      });
      q('#notif-settings-status').textContent = silent ? 'Salvo automaticamente.' : 'Configurações de notificações salvas.';
      setTimeout(() => { q('#notif-settings-status').textContent = ''; }, 2000);
    }

    // Notification drawer & config bindings
    const notifBackdrop = q('#notif-drawer-backdrop');
    q('#btn-notif-bell').addEventListener('click', () => notifBackdrop.classList.add('open'));
    q('#btn-notif-close').addEventListener('click', () => notifBackdrop.classList.remove('open'));
    notifBackdrop.addEventListener('click', (e) => { if (e.target === notifBackdrop) notifBackdrop.classList.remove('open'); });
    q('#btn-notif-tab-active').addEventListener('click', () => {
      notifDrawerTab = 'active';
      saveUiPrefs({ notifDrawerTab });
      q('#btn-notif-tab-active').classList.add('active');
      q('#btn-notif-tab-history').classList.remove('active');
      renderNotifDrawerBody();
    });
    q('#btn-notif-tab-history').addEventListener('click', () => {
      notifDrawerTab = 'history';
      saveUiPrefs({ notifDrawerTab });
      q('#btn-notif-tab-history').classList.add('active');
      q('#btn-notif-tab-active').classList.remove('active');
      renderNotifDrawerBody();
    });
    q('#btn-notif-go-cfg').addEventListener('click', () => { notifBackdrop.classList.remove('open'); switchTab('settings'); });
    q('#btn-notif-mark-all').addEventListener('click', () => {
      const ids = (lastGlobal?.notifications?.items || []).map((x) => x.id);
      ids.forEach((id) => optimisticRead.add(id));
      renderNotifDrawerBody();
      applyOptimisticBadgeDelta();
      apiPost('/api/notifications/action', { action: 'mark_all_read', ids }).catch(() => {});
    });
    q('#btn-notif-dismiss-all').addEventListener('click', () => {
      const ids = (lastGlobal?.notifications?.items || []).map((x) => x.id);
      ids.forEach((id) => { optimisticDismissed.add(id); optimisticRead.add(id); });
      const stack = q('#toast-stack');
      if (stack) stack.innerHTML = '';
      renderNotifDrawerBody();
      applyOptimisticBadgeDelta();
      apiPost('/api/notifications/action', { action: 'dismiss_all', ids }).catch(() => {});
    });
    q('#btn-notif-restore').addEventListener('click', async () => {
      optimisticDismissed.clear();
      await apiPost('/api/notifications/action', { action: 'clear_dismissed' });
      refreshAll();
    });
    q('#btn-notif-clear-hist').addEventListener('click', async () => {
      await apiPost('/api/notifications/action', { action: 'clear_history' });
      refreshAll();
    });
    q('#btn-notif-test').addEventListener('click', async () => {
      await apiPost('/api/notifications/action', { action: 'test' });
      refreshAll();
    });
    q('#btn-notif-play-sound').addEventListener('click', () => {
      const preset = q('#ncfg-soundPreset').value || 'chime';
      const vol = (Number(q('#ncfg-soundVolume').value) || 50) / 100;
      playNotifSound(preset, vol);
    });
    q('#ncfg-soundVolume').addEventListener('input', (e) => {
      const vLbl = q('#ncfg-soundVolume-lbl');
      if (vLbl) vLbl.textContent = `${e.target.value}%`;
    });
    q('#btn-save-notif').addEventListener('click', () => saveNotifConfig(false));
    [
      'ncfg-enabled', 'ncfg-showToastCards', 'ncfg-soundEnabled', 'ncfg-quietHoursEnabled',
      'ncfg-soundPreset', 'ncfg-soundVolume', 'ncfg-toastDurationSec', 'ncfg-quietHoursStart',
      'ncfg-quietHoursEnd', 'ncfg-quota5hWarnPct', 'ncfg-quota5hCriticalPct', 'ncfg-contextWarnPct',
      'ncat-modelMismatch', 'ncat-quotaLow', 'ncat-quotaAnomaly', 'ncat-contextCompact',
      'ncat-calibrationStale', 'ncat-matrixExpired',
      'ncat-quotaRunwayRisk', 'ncat-quotaSurplus', 'ncat-contextForecast', 'ncat-reworkLoopRisk',
      'ncfg-predictiveSoundEnabled', 'ncfg-predictiveToastPolicy',
    ].forEach((id) => {
      const el = q(`#${id}`);
      if (!el) return;
      el.addEventListener('change', () => {
        notifCfgLockUntil = Date.now() + 2500;
        clearTimeout(notifSaveTimer);
        notifSaveTimer = setTimeout(() => saveNotifConfig(true).catch(() => {}), 200);
      });
    });

    // Notification kind filter
    qa('.notif-filter-btn').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.kind === notifKindFilter);
      btn.addEventListener('click', () => {
        notifKindFilter = btn.dataset.kind || 'all';
        qa('.notif-filter-btn').forEach((b) => b.classList.toggle('active', b.dataset.kind === notifKindFilter));
        saveUiPrefs({ notifKindFilter });
        renderNotifDrawerBody();
      });
    });

    // Predictive Engine & Pre-Flight Simulator
    const btnOpenSim = q('#btn-agora-open-sim');
    if (btnOpenSim) btnOpenSim.addEventListener('click', () => switchTab('predict', true));

    function syncSimModeUi() {
      const concRow = q('#sim-conc-row');
      const promptEl = q('#sim-prompt-input');
      if (concRow) concRow.style.display = predictSubMode === 'concurrency' ? 'grid' : 'none';
      if (promptEl) {
        promptEl.placeholder = predictSubMode === 'batch'
          ? 'Cole uma tarefa por linha (ex.: Bloco A: schema SQL\nBloco B: endpoints API\nBloco C: testes E2E)...'
          : predictSubMode === 'concurrency'
            ? 'Opcional: descreva o cenário paralelo (ou ajuste +N Chats, Pool e Tier abaixo)...'
            : 'Cole seu prompt para estimar custo P50/P85, impacto na cota 5h e melhor modelo (0 tokens)...';
      }
    }
    syncSimModeUi();

    qa('[data-sim-mode]').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.simMode === predictSubMode);
      btn.addEventListener('click', () => {
        predictSubMode = btn.dataset.simMode || 'single';
        qa('[data-sim-mode]').forEach((b) => b.classList.toggle('active', b.dataset.simMode === predictSubMode));
        syncSimModeUi();
        saveUiPrefs({ predictSubMode });
      });
    });

    if (q('#sim-project')) {
      q('#sim-project').addEventListener('change', () => saveUiPrefs({ predictProject: q('#sim-project').value || '' }));
    }
    if (q('#sim-context-preset')) {
      q('#sim-context-preset').addEventListener('change', () => saveUiPrefs({ predictContextPreset: q('#sim-context-preset').value || 'fresh' }));
    }

    function fmtMinToHm(mins) {
      if (mins == null || !Number.isFinite(Number(mins))) return '—';
      const m = Math.max(0, Math.round(Number(mins)));
      if (m >= 60) return `${(m / 60).toFixed(1)}h`;
      return `${m}m`;
    }

    function contextPresetToTokens(preset) {
      if (preset === 'mid') return 115000;
      if (preset === 'heavy') return 205000;
      return 0;
    }

    function populateSimProjects(projects) {
      const sel = q('#sim-project');
      if (!sel) return;
      const cur = sel.value || sel.dataset.prefVal || '';
      const uniq = Array.from(new Set((Array.isArray(projects) ? projects : []).map((x) => String(x || '').trim()).filter(Boolean)));
      sel.innerHTML = '<option value="">Auto / Global</option>' + uniq.map((p) => `<option value="${esc(p)}">${esc(p)}</option>`).join('');
      if (cur && uniq.includes(cur)) sel.value = cur;
    }

    function renderPredictionStrip(gState) {
      const strip = q('#agora-pred-strip');
      if (!strip) return;
      const pred = (gState && gState.predictions) || null;
      if (!pred || !Object.keys(pred).length) { strip.style.display = 'none'; return; }
      strip.style.display = 'grid';

      const poolsObj = pred.runway_by_pool || (pred.forecast && pred.forecast.pools) || {};
      const poolEntries = Object.entries(poolsObj);
      // Prioritize calibrated pool with highest breach risk or gemini
      const primaryEntry = poolEntries.sort((a, b) => {
        const calDiff = Number(Boolean(b[1]?.calibrated_5h)) - Number(Boolean(a[1]?.calibrated_5h));
        if (calDiff !== 0) return calDiff;
        return Number(b[1]?.breach_prob_pct || 0) - Number(a[1]?.breach_prob_pct || 0);
      })[0] || ['gemini', {}];
      const [pKey, p0] = primaryEntry;
      const pName = pKey === 'claude_gpt' ? 'Claude' : 'Gemini';
      const p50 = fmtMinToHm(p0.exhaust_minutes_p50);
      const p85 = fmtMinToHm(p0.exhaust_minutes_p85);
      const breach = Number(p0.breach_prob_pct || 0);
      const pace = pred.pacing || {};
      const sMap = pace.surplus_by_pool || {};
      const sPool = sMap[pKey] || Object.values(sMap).find((x) => x && x.surplus_alert) || {};
      q('#agora-pred-runway').textContent = p0.exhaust_minutes_p50 != null ? `${p50} – ${p85}` : (p0.calibrated_5h ? `${Number(p0.remaining_5h_pct || 0).toFixed(0)}% livre` : 'Sem calibração');
      q('#agora-pred-runway-sub').textContent = sPool.surplus_alert
        ? `${pName}: Sobra +${Number(sPool.projected_remaining_at_reset_p50 || 0).toFixed(0)}%`
        : `${pName} · ${breach.toFixed(0)}% risco estouro`;

      const bind = String(p0.binding_constraint || 'none');
      const bindLabel = bind === '5h' ? 'Limitante: 5h' : bind === 'weekly' ? 'Limitante: Semanal' : 'Folga 5h & Semanal';
      const activePlans = Array.isArray(pred.active_plans_burndown)
        ? pred.active_plans_burndown
        : ((pred.forecast && pred.forecast.plan_burndown && pred.forecast.plan_burndown.active_plans) || []);
      const planSum = activePlans.reduce((acc, pl) => acc + Number(pl.total_remaining_plan_pct_p50 || 0), 0);
      q('#agora-pred-envelope').textContent = bindLabel;
      q('#agora-pred-envelope-sub').textContent = activePlans.length
        ? `${activePlans.length} plano(s): ~${planSum.toFixed(1)}% cota P50`
        : (pace.spillover && pace.spillover.needed ? `Spillover → ${pace.spillover.recommended_target_label || pace.spillover.recommended_target_pool || 'outra conta'}` : 'Sem planos pendentes');

      const chatBeh = (lastChat && lastChat.behavior_forecast) || pred.latest_chat_behavior || {};
      const turns = chatBeh.turns_to_150k != null
        ? (chatBeh.turns_to_150k === 0 ? 'Zona /compact agora' : `~${chatBeh.turns_to_150k} turno(s) p/ /compact`)
        : 'Contexto livre';
      const rw = chatBeh.rework_loop || {};
      q('#agora-pred-chat').textContent = turns;
      q('#agora-pred-chat-sub').textContent = rw.risk_score >= 45
        ? `Retrabalho ${rw.risk_score}/100 (${rw.status})`
        : 'Sem loop detectado';

      const sessProjs = (gState.recent_sessions || []).map((s) => s.repo_name || s.project_name).filter(Boolean);
      if (sessProjs.length) populateSimProjects(sessProjs);
    }

    async function loadPredictOverview() {
      try {
        const res = await fetch('/api/predict/overview');
        if (!res.ok) return;
        const data = await res.json();
        predictLoaded = true;
        if (Array.isArray(data.projects)) populateSimProjects(data.projects);

        const fc = data.forecast || {};
        const pools = fc.pools || {};
        const poolEntries = Object.entries(pools);
        q('#pred-runway-badge').textContent = `${poolEntries.length} pools · conf. ${Math.round(Number(fc.confidence || 0) * 100)}%`;
        const rwGrid = q('#pred-runway-grid');
        rwGrid.innerHTML = poolEntries.length ? poolEntries.map(([name, p]) => {
          const pLbl = name === 'claude_gpt' ? 'Claude / GPT' : 'Gemini';
          const p50m = p.exhaust_minutes_p50;
          const p85m = p.exhaust_minutes_p85;
          const resetH = p.hours_to_reset != null ? Number(p.hours_to_reset) : null;
          const breach = Number(p.breach_prob_pct || 0);
          const badgeCls = breach >= 85 ? 'badge-danger' : breach >= 65 ? 'badge-warn' : 'badge-subtle';
          const resetMin = resetH != null ? Math.max(30, resetH * 60) : 300;
          const maxSpan = Math.max(resetMin * 1.25, Number(p50m || 0) * 1.1, 60);
          const p50Pct = p50m != null ? Math.min(100, Math.max(4, (Number(p50m) / maxSpan) * 100)) : 100;
          const resetLeft = Math.min(96, Math.max(8, (resetMin / maxSpan) * 100));
          const bindTxt = p.binding_constraint === 'weekly' ? ' · Semanal limitante' : p.binding_constraint === '5h' ? ' · 5h limitante' : '';
          return `<div class="kpi-mini"><div class="row"><strong>${esc(pLbl)}</strong><span class="badge ${badgeCls}">${breach.toFixed(0)}% risco</span></div>` +
            `<div class="tabular-nums" style="font-size:11px;margin:3px 0;">P50: ${fmtMinToHm(p50m)} · P85: ${fmtMinToHm(p85m)} · Reset: ${resetH != null ? `${resetH.toFixed(1)}h` : '—'}${bindTxt}</div>` +
            `<div class="runway-range-bar" title="Barra P50 vs marcação de reset"><div class="runway-range-fill" style="width:${p50Pct.toFixed(0)}%;"></div><div class="runway-reset-marker" style="left:${resetLeft.toFixed(0)}%;" title="Reset"></div></div></div>`;
        }).join('') : '<div class="meta-label">Sem dados de runway ainda.</div>';

        const bdList = q('#pred-burndown-list');
        const bdObj = fc.plan_burndown || {};
        const plans = Array.isArray(bdObj.active_plans) ? bdObj.active_plans : [];
        bdList.innerHTML = plans.length ? plans.map((b) => {
          const exh = b.exhausts_at_step ? `<span class="badge badge-danger">Esgota passo #${esc(b.exhausts_at_step.step_order)}</span>` : '<span class="badge badge-ok">Cabe na cota</span>';
          const stepsHtml = (Array.isArray(b.steps) ? b.steps : []).slice(0, 5).map((st) =>
            `<div class="row" style="font-size:10.5px;color:var(--muted-fg);margin-top:2px;"><span>#${esc(st.step_order)} ${esc(st.title).slice(0, 42)}</span><span class="tabular-nums">${Number(st.est_quota_5h_p50 || 0).toFixed(1)}% (acum ${Number(st.cumulative_pct_p50 || 0).toFixed(1)}%)</span></div>`
          ).join('');
          return `<div class="kpi-mini"><div class="row"><strong>${esc(b.chat_label || b.project_scope || b.conversation_id)}</strong>${exh}</div>` +
            `<div class="tabular-nums" style="font-size:11px;color:var(--muted-fg);">${b.remaining_steps_count || 0} passos · P50: ${Number(b.total_remaining_plan_pct_p50 || 0).toFixed(1)}% · P85: ${Number(b.total_remaining_plan_pct_p85 || 0).toFixed(1)}% (${esc(b.pool)})</div>${stepsHtml}</div>`;
        }).join('') : '<div class="meta-label">Nenhum plano ativo em andamento.</div>';

        const paceBox = q('#pred-pacing-box');
        const pace = data.pacing || {};
        const sMap = pace.surplus_by_pool || {};
        const spill = pace.spillover || {};
        const hasSurplus = Object.values(sMap).some((s) => s && s.surplus_alert);
        q('#pred-pacing-badge').textContent = spill.needed ? 'Spillover' : hasSurplus ? 'Sobra' : 'Equilibrado';
        const surplusHtml = Object.entries(sMap).map(([pk, s]) => {
          const pLbl = pk === 'claude_gpt' ? 'Claude / GPT' : 'Gemini';
          const remR = s.projected_remaining_at_reset_p50 != null ? `${Number(s.projected_remaining_at_reset_p50).toFixed(0)}% no reset` : 'sem reset calibrado';
          return `<div class="kpi-mini"><div class="row"><strong>${esc(pLbl)}</strong><span class="badge ${s.surplus_alert ? 'badge-ok' : 'badge-subtle'}">${esc(remR)}</span></div>` +
            `<div style="font-size:11px;color:var(--muted-fg);margin-top:2px;">${esc(s.message || 'Ritmo estável')}</div></div>`;
        }).join('');
        const spillHtml = `<div class="kpi-mini"><div class="row"><strong>Spillover Multi-Conta</strong><span class="badge ${spill.needed ? 'badge-warn' : 'badge-subtle'}">${spill.needed ? 'Recomendado' : 'Não necessário'}</span></div>` +
          `<div style="font-size:11px;color:var(--muted-fg);margin-top:2px;">${esc(spill.reason || 'Sem pressão para troca de conta ou pool.')}${spill.recommended_target_label ? ` → <strong>${esc(spill.recommended_target_label)} (${esc(spill.recommended_target_pool || '')})</strong>` : ''}</div></div>`;
        paceBox.innerHTML = surplusHtml + spillHtml;

        const profs = Array.isArray(data.project_profiles) ? data.project_profiles : [];
        q('#pred-profiles-table').innerHTML = profs.length ? `<table class="sim-result-table"><thead><tr><th>Projeto</th><th>Categoria</th><th>N</th><th>P50 Cota</th><th>P85 Cota</th><th>P50 $</th><th>T3 vs T2</th></tr></thead><tbody>` +
          profs.slice(0, 12).map((r) => {
            const sav = r.t2_vs_t3 && r.t2_vs_t3.t3_savings_pct != null ? `${Number(r.t2_vs_t3.t3_savings_pct).toFixed(0)}%` : '—';
            return `<tr><td>${esc(r.repo_name)}</td><td>${esc(r.category_label || r.category)}</td><td class="tabular-nums">${r.n_tasks}</td><td class="tabular-nums">${Number(r.p50_quota_5h_pct || 0).toFixed(2)}%</td><td class="tabular-nums">${Number(r.p85_quota_5h_pct || 0).toFixed(2)}%</td><td class="tabular-nums">$${Number(r.p50_usd || 0).toFixed(2)}</td><td class="tabular-nums">${sav}</td></tr>`;
          }).join('') +
          `</tbody></table>` : '<div class="meta-label">Sem perfis por projeto ainda.</div>';

        const acc = data.accuracy || {};
        const maeTxt = acc.mae_quota_5h_pp != null ? `${Number(acc.mae_quota_5h_pp).toFixed(2)} pp` : '—';
        const p85Txt = acc.p85_coverage_pct != null ? `${Number(acc.p85_coverage_pct).toFixed(0)}%` : '—';
        q('#pred-accuracy-summary').textContent = `MAE Cota 5h: ${maeTxt} · Cobertura P85: ${p85Txt} · ${acc.resolved_count || 0} conciliadas (${acc.pending_count || 0} abertas)`;

        const accBox = q('#pred-accuracy-box');
        if (accBox) {
          const byMode = acc.by_classifier_mode || {};
          const modeEntries = Object.entries(byMode);
          const modeHtml = modeEntries.length
            ? `<div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:6px;">` + modeEntries.map(([m, s]) =>
                `<span class="pred-pill">${esc(m)}: N=${s.count} · MAE ${Number(s.mae_quota_5h_pp || 0).toFixed(2)}pp · P85 ${Number(s.p85_coverage_pct || 0).toFixed(0)}%</span>`
              ).join('') + `</div>`
            : '';
          const runs = Array.isArray(acc.recent_runs) ? acc.recent_runs : [];
          const runsHtml = runs.length
            ? `<table class="sim-result-table"><thead><tr><th>Modo</th><th>Categoria</th><th>Escala</th><th>Prev P50/P85</th><th>Real</th><th>Erro</th><th>P85</th></tr></thead><tbody>` +
              runs.slice(0, 15).map((r) =>
                `<tr><td>${esc(r.classifier_mode)}</td><td>${esc(r.inferred_category)}</td><td>${esc(r.complexity_scale)}</td><td class="tabular-nums">${Number(r.pred_quota_5h_p50 || 0).toFixed(2)}% / ${Number(r.pred_quota_5h_p85 || 0).toFixed(2)}%</td><td class="tabular-nums">${Number(r.actual_quota_5h_pct || 0).toFixed(2)}%</td><td class="tabular-nums">${Number(r.abs_error_quota_5h || 0).toFixed(2)}pp</td><td>${r.within_p85 ? '✓' : '✕'}</td></tr>`
              ).join('') + `</tbody></table>`
            : '<div class="meta-label">Aguardando conciliação automática dos hooks PreInvocation/Stop.</div>';
          accBox.innerHTML = modeHtml + runsHtml;
        }

        const refCfg = data.llm_refiner_config || {};
        setChk('predcfg-enabled', Boolean(refCfg.enabled));
        setVal('predcfg-mode', refCfg.mode || 'on_demand');
        setVal('predcfg-provider', refCfg.provider || 'ollama');
        setVal('predcfg-endpoint', refCfg.endpoint || 'http://127.0.0.1:11434');
        setVal('predcfg-model', refCfg.model || 'qwen2.5:3b');
        setVal('predcfg-apiKeyEnvVar', refCfg.apiKeyEnvVar || 'GEMINI_API_KEY');
        setVal('predcfg-timeoutSec', refCfg.timeoutSec ?? 6);
        const btnLlm = q('#btn-sim-llm');
        if (btnLlm) {
          btnLlm.title = refCfg.enabled
            ? `Camada C ativa (${refCfg.provider || 'ollama'}: ${refCfg.model || ''})`
            : 'Refinador LLM opt-in desligado em Configurações (cairá em fallback local)';
        }
      } catch (_) {}
    }

    function renderSimulationResult(box, res, mode) {
      box.style.display = 'flex';
      if (mode === 'batch') {
        const tot = res.totals || {};
        const items = Array.isArray(res.items) ? res.items : [];
        const split = Array.isArray(res.pool_split_suggestion) ? res.pool_split_suggestion : [];
        box.innerHTML =
          `<div class="kpi-mini"><div class="row"><strong>Bloco (${res.count || items.length} tarefas) · Soma por Variância</strong>` +
          `<span class="pred-pill">P50: ${Number(tot.quota_5h_p50 || 0).toFixed(2)}% · P85: ${Number(tot.quota_5h_p85 || 0).toFixed(2)}%</span></div>` +
          `<div style="font-size:11px;color:var(--muted-fg);margin-top:3px;">USD P50/P85: $${Number(tot.usd_p50 || 0).toFixed(2)} / $${Number(tot.usd_p85 || 0).toFixed(2)} (soma ingênua P85 seria ${Number(tot.naive_quota_5h_p85_sum || 0).toFixed(2)}%)</div>` +
          (split.length ? `<div style="font-size:11px;margin-top:3px;color:var(--pred-accent);">${esc(split.join(' · '))}</div>` : '') +
          `</div>` +
          (items.length ? `<table class="sim-result-table"><thead><tr><th>#</th><th>Categoria</th><th>Escala</th><th>Modelo</th><th>P50</th><th>P85</th><th>Status</th></tr></thead><tbody>` +
            items.map((it) => `<tr><td class="tabular-nums">${it.index}</td><td>${esc(it.category)}</td><td>${esc(it.complexity_scale)}</td><td>${esc(it.recommended_model_id)}</td><td class="tabular-nums">${Number(it.quota_5h_p50 || 0).toFixed(2)}%</td><td class="tabular-nums">${Number(it.quota_5h_p85 || 0).toFixed(2)}%</td><td>${esc(it.viability)}</td></tr>`).join('') +
            `</tbody></table>` : '');
        return;
      }
      if (mode === 'concurrency') {
        const pools = Object.values(res.pools || {});
        box.innerHTML =
          `<div class="kpi-mini"><div class="row"><strong>Cenário +${res.hypothetical_chat_count || 0} Chat(s) Paralelo(s)</strong><span class="pred-pill">What-If</span></div></div>` +
          (pools.length ? `<table class="sim-result-table"><thead><tr><th>Pool</th><th>+Chats</th><th>Ritmo Base → Proj</th><th>Runway P50 Base → Proj</th><th>Risco Estouro</th></tr></thead><tbody>` +
            pools.map((p) => `<tr><td>${esc(p.pool === 'claude_gpt' ? 'Claude / GPT' : 'Gemini')}</td><td class="tabular-nums">+${p.added_chats || 0}</td><td class="tabular-nums">${Number(p.baseline_velocity_p50 || 0).toFixed(1)} → ${Number(p.projected_velocity_p50 || 0).toFixed(1)}%/h</td><td class="tabular-nums">${fmtMinToHm(p.baseline_exhaust_minutes_p50)} → ${fmtMinToHm(p.projected_exhaust_minutes_p50)}</td><td class="tabular-nums">${Number(p.baseline_breach_prob_pct || 0).toFixed(0)}% → <strong>${Number(p.projected_breach_prob_pct || 0).toFixed(0)}%</strong></td></tr>`).join('') +
            `</tbody></table>` : '');
        return;
      }
      const cls = res.classification || {};
      const models = Array.isArray(res.models) ? res.models : [];
      const modes = Array.isArray(res.modes) ? res.modes : [];
      const sims = Array.isArray(res.similar_tasks) ? res.similar_tasks : [];
      const topM = models.find((m) => m.model_id === res.recommended_model_id) || models[0] || {};
      const kv = res.kv_breakeven;
      const simsHtml = sims.length
        ? `<div class="kpi-mini"><span class="meta-label">Vizinhos k-NN Similares (${sims.length})</span>` +
          sims.slice(0, 4).map((t) => `<div class="row" style="font-size:10.5px;margin-top:2px;"><span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:65%;" title="${esc(t.prompt_preview || '')}">${esc(t.repo_name ? `[${t.repo_name}] ` : '')}${esc((t.prompt_preview || t.category || 'tarefa').slice(0, 52))}</span><span class="tabular-nums">sim ${Math.round(Number(t.similarity || 0) * 100)}% · ${Number(t.quota_pct_delta || 0).toFixed(2)}%</span></div>`).join('') +
          `</div>`
        : '';
      const modelsHtml = models.length
        ? `<table class="sim-result-table"><thead><tr><th>Modelo</th><th>Tier</th><th>P50 Cota</th><th>P85 Cota</th><th>USD P50</th><th>Acerto</th><th>Rest. P50</th><th>Viab.</th></tr></thead><tbody>` +
          models.slice(0, 8).map((m) => {
            const isRec = m.model_id === res.recommended_model_id;
            const remTxt = m.remaining_5h_after_p50 != null ? `${Number(m.remaining_5h_after_p50).toFixed(0)}%` : '—';
            return `<tr${isRec ? ' style="font-weight:700;background:var(--pred-bg);"' : ''}><td>${isRec ? '★ ' : ''}${esc(m.display_name || m.model_id)}</td><td>${esc(m.tier)}</td><td class="tabular-nums">${Number(m.quota_5h_p50 || 0).toFixed(2)}%</td><td class="tabular-nums">${Number(m.quota_5h_p85 || 0).toFixed(2)}%</td><td class="tabular-nums">$${Number(m.usd_p50 || 0).toFixed(2)}</td><td class="tabular-nums">${Number(m.predicted_success_pct || 0).toFixed(0)}%</td><td class="tabular-nums">${remTxt}</td><td>${esc(m.viability)}</td></tr>`;
          }).join('') + `</tbody></table>`
        : '';
      const modesHtml = modes.length
        ? `<div style="display:flex;gap:5px;flex-wrap:wrap;">` + modes.map((md) =>
            `<span class="badge ${md.recommended ? 'badge-ok' : 'badge-subtle'}">${esc(md.mode)}: P50 ${Number(md.quota_5h_p50 || 0).toFixed(2)}% ($${Number(md.usd_p50 || 0).toFixed(2)})</span>`
          ).join('') + `</div>`
        : '';
      box.innerHTML =
        `<div class="kpi-mini"><div class="row"><strong>${esc(cls.category_label || cls.inferred_category || '—')} · Escala ${esc(cls.complexity_scale || '—')} · ${esc(cls.classifier_mode || 'local_hybrid')}</strong>` +
        `<span class="pred-pill">P50: ${Number(topM.quota_5h_p50 || 0).toFixed(2)}% · P85: ${Number(topM.quota_5h_p85 || 0).toFixed(2)}%</span></div>` +
        `<div style="font-size:11px;color:var(--muted-fg);margin-top:3px;">Recomendado: <strong>${esc(res.recommended_model_name || res.recommended_model_id || '—')}</strong> (${esc(res.recommended_mode || 'single')}) · ~${Number(cls.estimated_steps || 1).toFixed(0)} passos · Confiança ${Math.round(Number(res.confidence || 0) * 100)}% · Vizinhos k-NN: ${sims.length}</div>` +
        (cls.rationale ? `<div style="font-size:10.5px;color:var(--muted-fg);margin-top:2px;">${esc(cls.rationale)}</div>` : '') +
        (kv ? `<div style="font-size:10.5px;color:var(--pred-accent);margin-top:2px;">KV-Cache break-even: ${esc(kv.verdict || JSON.stringify(kv))}</div>` : '') +
        `</div>` + modesHtml + modelsHtml + simsHtml;
    }

    async function runSimulation(useLlm) {
      const rawText = (q('#sim-prompt-input').value || '').trim();
      if (predictSubMode !== 'concurrency' && !rawText) {
        q('#sim-status').textContent = 'Digite um prompt para simular.';
        return;
      }
      q('#sim-status').textContent = useLlm ? 'Refinando com LLM...' : 'Simulando...';
      try {
        const ctxTokens = contextPresetToTokens(q('#sim-context-preset').value || 'fresh');
        const projectName = q('#sim-project').value || '';
        const catOverride = q('#sim-category').value || '';
        const scaleOverride = q('#sim-scale').value || '';
        const execMode = q('#sim-mode').value || 'auto';
        const payload = {
          mode: predictSubMode,
          project_name: projectName,
          repo_name: projectName,
          context_tokens: ctxTokens,
          execution_mode: execMode,
          use_llm_refiner: Boolean(useLlm),
        };
        if (predictSubMode === 'batch') {
          payload.prompts = rawText.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
        } else if (predictSubMode === 'concurrency') {
          const nExtra = Math.max(1, Math.min(12, Number(q('#sim-extra-chats')?.value) || 2));
          const pool = q('#sim-conc-pool')?.value || 'gemini';
          const tier = q('#sim-conc-tier')?.value || 'T2';
          const cat = catOverride || 'backend_logic';
          payload.hypothetical_chats = Array.from({ length: nExtra }, () => ({ pool, tier, category: cat }));
        } else {
          payload.prompt_text = rawText;
          if (catOverride || scaleOverride || (execMode && execMode !== 'auto')) {
            const ov = {};
            if (catOverride) ov.category = catOverride;
            if (scaleOverride) ov.complexity_scale = scaleOverride;
            if (execMode && execMode !== 'auto') ov.execution_mode = execMode;
            payload.manual_override = ov;
          }
        }
        const res = await apiPost('/api/predict/simulate', payload);
        q('#sim-status').textContent = res.refiner_status === 'fallback'
          ? `Fallback local (${res.refiner_error || 'offline'})`
          : res.refiner_status === 'ok'
            ? 'Refinado via LLM.'
            : 'Concluído (0 tokens).';
        renderSimulationResult(q('#sim-result-box'), res, predictSubMode);
      } catch (err) {
        q('#sim-status').textContent = `Erro: ${err.message || err}`;
      }
    }

    const btnSimRun = q('#btn-sim-run');
    if (btnSimRun) btnSimRun.addEventListener('click', () => runSimulation(false));
    const btnSimLlm = q('#btn-sim-llm');
    if (btnSimLlm) btnSimLlm.addEventListener('click', () => runSimulation(true));

    const btnRefineHist = q('#btn-pred-refine-history');
    if (btnRefineHist) btnRefineHist.addEventListener('click', async () => {
      btnRefineHist.disabled = true;
      q('#pred-accuracy-summary').textContent = 'Refinando priors históricos...';
      try {
        await apiPost('/api/predict/refine-history', { limit: 15 });
        await loadPredictOverview();
      } finally { btnRefineHist.disabled = false; }
    });

    const btnPredTest = q('#btn-predcfg-test');
    if (btnPredTest) btnPredTest.addEventListener('click', async () => {
      q('#predcfg-status').textContent = 'Testando...';
      try {
        const res = await apiPost('/api/predict/test-refiner', {
          provider: q('#predcfg-provider').value || 'ollama',
          endpoint: q('#predcfg-endpoint').value || '',
          mode: q('#predcfg-mode').value || 'on_demand',
          model: q('#predcfg-model').value || '',
          apiKeyEnvVar: q('#predcfg-apiKeyEnvVar').value || 'GEMINI_API_KEY',
          timeoutSec: Math.max(1, Math.min(30, Number(q('#predcfg-timeoutSec').value) || 6)),
        });
        q('#predcfg-status').textContent = res.ok
          ? `Conectado (${res.provider || 'ok'} · ${Math.round(Number(res.latency_ms || 0))}ms)`
          : `Fallback/Offline: ${res.error || 'indisponível'}`;
      } catch (e) { q('#predcfg-status').textContent = `Erro: ${e.message || e}`; }
    });

    const btnPredSave = q('#btn-predcfg-save');
    if (btnPredSave) btnPredSave.addEventListener('click', async () => {
      await apiPost('/api/settings', {
        predictor: {
          llmRefiner: {
            enabled: q('#predcfg-enabled').checked,
            mode: q('#predcfg-mode').value || 'on_demand',
            provider: q('#predcfg-provider').value || 'ollama',
            endpoint: q('#predcfg-endpoint').value || '',
            model: q('#predcfg-model').value || '',
            apiKeyEnvVar: q('#predcfg-apiKeyEnvVar').value || 'GEMINI_API_KEY',
            timeoutSec: Math.max(1, Math.min(30, Number(q('#predcfg-timeoutSec').value) || 6)),
          },
        },
      });
      q('#predcfg-status').textContent = 'Salvo.';
      setTimeout(() => { q('#predcfg-status').textContent = ''; }, 2000);
    });

    // Instant Sidecar active-chat & workspace tracking (propagates to Popup HUD via loopback SSE)
    (async function initSidecarContext() {
      const initial = readHostContext();
      activeConvId = initial.conversationId;
      activeWorkspace = initial.workspace;
      if (surface === 'aux' && activeConvId) {
        reportHostActiveChat(activeConvId, activeWorkspace);
      }

      if (window.sidecar) {
        if (typeof window.sidecar.getWorkspaceUris === 'function') {
          try {
            const uris = await window.sidecar.getWorkspaceUris();
            if (Array.isArray(uris) && uris[0] && uris[0] !== activeWorkspace) {
              activeWorkspace = String(uris[0]);
              if (surface === 'aux' && activeConvId) reportHostActiveChat(activeConvId, activeWorkspace);
              if (!pinnedConvId) refreshAll();
            }
          } catch {
            // ignore
          }
        }
        if (typeof window.sidecar.onWorkspaceChange === 'function') {
          window.sidecar.onWorkspaceChange((next) => {
            const nextWs = (Array.isArray(next) && next[0]) ? String(next[0]) : '';
            if (nextWs !== activeWorkspace) {
              activeWorkspace = nextWs;
              if (surface === 'aux' && activeConvId) reportHostActiveChat(activeConvId, activeWorkspace);
              if (!pinnedConvId) refreshAll();
            }
          });
        }
        if (typeof window.sidecar.onConversationChange === 'function') {
          window.sidecar.onConversationChange((nextId) => {
            const nextCid = String(nextId || '').trim();
            if (nextCid && nextCid !== activeConvId) {
              activeConvId = nextCid;
              if (surface === 'aux') {
                pinnedConvId = loadPinnedForCurrentScope(nextCid);
              }
              reportHostActiveChat(activeConvId, activeWorkspace);
              refreshAll();
            }
          });
        }
      }

      if (surface === 'aux') {
        setInterval(() => {
          const curCid = readRawHostCid();
          if (curCid && curCid !== activeConvId) {
            activeConvId = curCid;
            pinnedConvId = loadPinnedForCurrentScope(curCid);
            reportHostActiveChat(activeConvId, activeWorkspace);
            refreshAll();
          }
        }, 350);
      }
    })();

    // Instant cross-surface SSE sync
    try {
      const es = new EventSource('/api/events');
      es.addEventListener('sync', () => refreshAll());
    } catch {
      // Fallback polling if SSE unavailable
    }
    window.addEventListener('focus', () => {
      if (surface === 'aux') {
        const hostCtx = readHostContext();
        if (hostCtx.conversationId) reportHostActiveChat(hostCtx.conversationId, hostCtx.workspace, true);
      }
      refreshAll();
    });
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'visible') {
        if (surface === 'aux') {
          const hostCtx = readHostContext();
          if (hostCtx.conversationId) reportHostActiveChat(hostCtx.conversationId, hostCtx.workspace, true);
        }
        refreshAll();
      }
    });
    setInterval(() => { if (document.visibilityState === 'visible') refreshAll(); }, 15000);

    applyUiPrefsToDom(uiPrefs);
    refreshAll();
    return {
      refreshAll,
      openQuickCal,
      openNotifications: () => notifBackdrop.classList.add('open'),
      switchTab,
      getState: () => ({ global: lastGlobal, chat: lastChat }),
      getPinnedChat: () => pinnedConvId,
      setPinnedChat,
      togglePinChat,
      populateChatSelect,
      updatePinButtonUi,
    };
  }

  window.AgyPulseApp = { mount, apiGet, apiPost, esc, fmtK, fmtSpDateTime };
})();
