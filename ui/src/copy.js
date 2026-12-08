/* Human-friendly copy dictionary & legacy tab migration map */
(function () {
  'use strict';
  const ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});

  const TAB_MIGRATION = {
    now: { tab: 'hoje' },
    agora: { tab: 'hoje' },
    hoje: { tab: 'hoje' },
    predict: { tab: 'planejar', sub: 'sim' },
    simulador: { tab: 'planejar', sub: 'sim' },
    rec: { tab: 'planejar', sub: 'models' },
    roteamento: { tab: 'planejar', sub: 'models' },
    previsoes: { tab: 'planejar', sub: 'runway' },
    matrix: { tab: 'planejar', sub: 'matrix' },
    matriz: { tab: 'planejar', sub: 'matrix' },
    planejar: { tab: 'planejar', sub: 'sim' },
    explore: { tab: 'historico' },
    longterm: { tab: 'historico' },
    explorador: { tab: 'historico' },
    historico: { tab: 'historico' },
    accounts: { tab: 'contas' },
    contas: { tab: 'contas' },
    diagnostico: { tab: 'diagnostico' },
    diagnostics: { tab: 'diagnostico' },
    settings: { tab: 'ajustes' },
    config: { tab: 'ajustes' },
    ajustes: { tab: 'ajustes' },
    methodology: { tab: 'hoje', openHow: true },
    metodologia: { tab: 'hoje', openHow: true },
  };

  const ARCHETYPE_LABELS = {
    architecture_and_planning: 'Arquitetura e planejamento',
    planning_and_design: 'Planejamento e design',
    debugging_and_root_cause: 'Depuração e causa-raiz',
    bugfix_and_debugging: 'Correção de bugs',
    feature_implementation: 'Implementação de feature',
    refactoring: 'Refatoração',
    code_review_and_audit: 'Revisão e auditoria',
    testing_and_qa: 'Testes e QA',
    docs_and_copy: 'Documentação e texto',
    exploration_and_research: 'Pesquisa no código',
    mechanical_edit: 'Edição mecânica',
    devops_and_infra: 'Infra e deploy',
    general: 'Uso geral',
  };

  const TIER_LABELS = {
    T1: 'Máxima precisão',
    T2: 'Equilibrado',
    T3: 'Econômico rápido',
    T4: 'Ultra leve',
  };

  const LAMBDA_LABELS = {
    economico: 'Máxima economia',
    equilibrado: 'Equilibrado',
    qualidade: 'Máxima qualidade',
  };

  const CATEGORY_LABELS = {
    plan_design: 'Planejamento',
    ui_frontend: 'Interface / Frontend',
    backend_logic: 'Backend / Lógica',
    debug_fix: 'Correção de bugs',
    db_schema: 'Banco / Schema',
    test_verify: 'Testes e QA',
    deploy_infra: 'Infra / Deploy',
    docs_copy: 'Documentação',
    code_review: 'Revisão de código',
    research_explore: 'Pesquisa',
    general: 'Uso geral',
  };

  function humanizeCategory(key) {
    const k = String(key || '').trim().toLowerCase();
    if (!k) return 'Uso geral';
    if (CATEGORY_LABELS[k]) return CATEGORY_LABELS[k];
    if (ARCHETYPE_LABELS[k]) return ARCHETYPE_LABELS[k];
    return k
      .replace(/[_-]+/g, ' ')
      .replace(/\b\w/g, (m) => m.toUpperCase());
  }

  function humanizeArchetype(key) {
    const k = String(key || '').trim().toLowerCase();
    if (!k) return 'Uso geral';
    if (ARCHETYPE_LABELS[k]) return ARCHETYPE_LABELS[k];
    return k
      .replace(/[_-]+/g, ' ')
      .replace(/\b\w/g, (m) => m.toUpperCase());
  }

  function humanizeTier(tier) {
    const t = String(tier || '').trim().toUpperCase();
    return TIER_LABELS[t] || (t ? `Nível ${t}` : 'Equilibrado');
  }

  function humanizeLambda(profile) {
    const p = String(profile || '').trim().toLowerCase();
    return LAMBDA_LABELS[p] || 'Equilibrado';
  }

  function _fmtSecShort(sec) {
    const s = Math.max(0, Math.round(Number(sec) || 0));
    if (s >= 86400) {
      const d = Math.floor(s / 86400);
      const h = Math.floor((s % 86400) / 3600);
      if (h > 0) return `${d}d ${h}h`;
      return `${d}d`;
    }
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    if (h <= 0 && m <= 0) return '< 1min';
    if (h <= 0) return `${m}min`;
    if (m <= 0) return `${h}h`;
    return `${h}h ${String(m).padStart(2, '0')}m`;
  }

  function humanizeReset(win) {
    if (!win || typeof win !== 'object') {
      return { text: 'A calibrar', tone: 'neutral', awaiting: false };
    }
    const source = String(win.reset_source || '').toLowerCase();
    const pct = Number(win.estimated_remaining_pct);
    if (source === 'awaiting_first_drop' || (pct >= 99.9 && !win.reset_remaining_sec)) {
      return { text: 'Inicia no 1º uso', tone: 'ok', awaiting: true };
    }
    if (!win.calibrated && !Number.isFinite(Number(win.reset_remaining_sec))) {
      return { text: 'A calibrar', tone: 'neutral', awaiting: false };
    }
    const sec = Number(win.reset_remaining_sec);
    if (Number.isFinite(sec) && sec > 0) {
      const tone = sec <= 1800 ? 'ok' : 'neutral';
      const core = ns.core;
      const targetIso = win.reset_time || win.reset_at || null;
      const when = core && core.fmtResetTarget
        ? core.fmtResetTarget(targetIso || sec)
        : '';
      const base = `Renova em ${_fmtSecShort(sec)}`;
      return { text: when ? `${base} (${when})` : base, tone, awaiting: false };
    }
    if (win.reset_at || win.reset_time) {
      return { text: 'Renovação iminente', tone: 'ok', awaiting: false };
    }
    return { text: 'A calibrar', tone: 'neutral', awaiting: false };
  }

  function humanizeRunway(runwayObj, win) {
    if (!win || typeof win !== 'object') {
      return { text: 'Sem dados ainda', tone: 'neutral' };
    }
    if (win.blocked_by_weekly) {
      return { text: 'Bloqueada (semanal 0%)', tone: 'danger' };
    }
    if (win.estimated_remaining_pct != null && Number(win.estimated_remaining_pct) <= 0) {
      return { text: 'Esgotada (0%)', tone: 'danger' };
    }
    const source = String(win.reset_source || '').toLowerCase();
    if (source === 'awaiting_first_drop') {
      return { text: 'Cheia (100%)', tone: 'ok' };
    }
    if (!runwayObj || typeof runwayObj !== 'object') {
      return { text: 'Estável', tone: 'ok' };
    }
    const breach = Number(runwayObj.breach_prob_pct || 0);
    const exhaustMin = Number(runwayObj.exhaust_minutes_p50 || 0);
    if (exhaustMin > 0) {
      const core = ns.core;
      const sec = Math.max(60, Math.round(exhaustMin * 60));
      const dur = core && core.fmtResetDuration
        ? `~${core.fmtResetDuration(sec)}`
        : (() => {
            const h = Math.floor(exhaustMin / 60);
            const m = Math.round(exhaustMin % 60);
            return h > 0 ? `~${h}h ${String(m).padStart(2, '0')}m` : `~${Math.max(1, m)}m`;
          })();
      const when = core && core.fmtResetTarget ? core.fmtResetTarget(sec) : '';
      if (breach >= 50) {
        return {
          text: when ? `Acaba em ${dur} (${when})` : `Dura ${dur} neste ritmo`,
          tone: breach >= 75 ? 'danger' : 'warn',
        };
      }
      return {
        text: when ? `Dura ${dur} (até ${when})` : `Dura ${dur} neste ritmo`,
        tone: 'ok',
      };
    }
    return { text: 'Dura até renovar', tone: 'ok' };
  }

  function humanizeWeeklyRunway(runwayObj, winW, fallbackDaysPer100Pct) {
    if (!winW || typeof winW !== 'object') {
      return { text: '', tone: 'neutral' };
    }
    const pct = winW.estimated_remaining_pct != null ? Number(winW.estimated_remaining_pct) : NaN;
    if (!Number.isFinite(pct)) {
      return { text: '', tone: 'neutral' };
    }
    if (pct <= 0) {
      return { text: 'Esgotada (0%)', tone: 'danger' };
    }
    let days = runwayObj && Number(runwayObj.weekly_days_to_exhaust_p50) > 0
      ? Number(runwayObj.weekly_days_to_exhaust_p50)
      : 0;
    if (days <= 0 && fallbackDaysPer100Pct > 0) {
      days = (pct / 100) * fallbackDaysPer100Pct;
    }
    if (days <= 0) {
      return { text: '', tone: 'neutral' };
    }
    const core = ns.core;
    const sec = Math.max(60, Math.round(days * 86400));
    const dur = core && core.fmtResetDuration ? `~${core.fmtResetDuration(sec)}` : `~${days.toFixed(1)}d`;
    const when = core && core.fmtResetTarget ? core.fmtResetTarget(sec) : '';
    const resetSec = Number(winW.reset_remaining_sec || 0);
    const breachesBeforeReset = resetSec > 0 && sec < resetSec;
    const tone = pct <= 15 || (breachesBeforeReset && pct <= 25)
      ? 'danger'
      : (breachesBeforeReset ? 'warn' : 'ok');
    return {
      text: when ? `Dura ${dur} (até ${when})` : `Dura ${dur}`,
      tone,
    };
  }

  function humanizeAccuracy(maePp, evalCount) {
    const count = Number(evalCount || 0);
    const mae = Number(maePp);
    if (!count || !Number.isFinite(mae)) {
      return 'Aprendendo com seu uso';
    }
    const accPct = Math.max(0, Math.min(100, 100 - Math.abs(mae))).toFixed(1);
    if (mae <= 4) {
      return `Alta precisão (~${accPct}% em ${count} conferências)`;
    }
    if (mae <= 9) {
      return `Boa precisão (~${accPct}% em ${count} conferências)`;
    }
    return `Calibrando estimativa (~${accPct}% em ${count} conferências)`;
  }

  const TOOLTIPS = {
    kpi_active_hours: {
      title: 'Horas ativas (30d)',
      what: 'Tempo real em que você esteve interagindo com os agentes nos últimos 30 dias. Pausas maiores que 10 minutos entre mensagens não entram na conta.',
      why: 'Ajuda a medir seu ritmo real de trabalho (quanto você consome por hora efetiva) sem distorções por ficar longe do teclado.',
      how: 'Use junto com a economia acumulada e as contas livres para ter noção de quantas horas de uso intenso sua cota sustenta.',
    },
    kpi_savings: {
      title: 'Economia acumulada',
      what: 'Quanto de cota (e valor equivalente em dólar) você deixou de gastar ao usar modelos mais leves nas tarefas certas e aproveitar o cache, comparado a rodar tudo no modelo mais caro.',
      why: 'Mostra na prática quanto fôlego extra você ganhou dentro da sua assinatura antes de bater no limite de 5h ou semanal.',
      how: 'Quanto maior a porcentagem e o número de ciclos de 5h poupados, melhor está sua escolha de modelos e gestão de chats.',
    },
    kpi_cache: {
      title: 'Reaproveitamento de cache',
      what: 'Porcentagem do histórico que a IA conseguiu reler da memória rápida (prompt cache) em vez de reprocessar tudo do zero.',
      why: 'Ler do cache custa até 75% a 90% menos cota e deixa as respostas bem mais rápidas.',
      how: 'Acima de 80% está ótimo. Abaixo de 50% costuma indicar trocas frequentes de modelo no meio do chat ou longas pausas entre turnos.',
    },
    kpi_first_pass: {
      title: 'Acerto de primeira',
      what: 'Porcentagem de tarefas concluídas sem erros de ferramenta, falhas repetidas ou retrabalho no meio do caminho.',
      why: 'Cada tentativa falha consome cota duas ou três vezes para resolver o mesmo problema.',
      how: 'Acima de 85% é excelente. Se cair muito, vale checar no Histórico quais tipos de erro mais se repetem ou subir o nível do modelo em tarefas complexas.',
    },
    chat_context: {
      title: 'Chat atual · Memória de contexto',
      what: 'Quanto texto (suas mensagens, respostas da IA, arquivos lidos e saídas de comandos) já está acumulado na memória desta conversa.',
      why: 'A cada nova mensagem, a IA relê quase tudo o que está aqui. Quanto maior o chat, mais cota cada turno gasta e maior a chance de o modelo se perder.',
      how: 'Verde (até 150k tokens) é a faixa ideal. Perto ou acima de 150k, rode /compact se continuar no mesmo assunto, ou abra um Novo Chat se mudou de tarefa.',
    },
    chat_compactions: {
      title: 'Compactações',
      what: 'Quantas vezes o histórico deste chat já foi resumido (/compact) para liberar memória.',
      why: 'Compactar 1 vez economiza muita cota sem perder o fio da meada. Mas compactar muitas vezes seguidas vira "resumo do resumo" e detalhes importantes podem sumir.',
      how: '0 ou 1 compactação é saudável. A partir de 2 ou 3, se a tarefa ainda for longa, prefira abrir um Novo Chat limpo.',
    },
    chat_cache: {
      title: 'Cache deste chat',
      what: 'Quanto do contexto desta conversa específica está sendo aproveitado direto do cache rápido.',
      why: 'Enquanto este número estiver alto, continuar no mesmo chat com o mesmo modelo sai bem mais barato por turno.',
      how: 'Acima de 80% indica cache quente. Se caiu bruscamente, o cache esfriou (pausa longa) ou o modelo foi trocado.',
    },
    chat_savings: {
      title: 'Economia deste chat',
      what: 'Quanto de cota de 5h (e valor equivalente em dólar) foi economizado nesta conversa graças ao cache e à escolha de modelo.',
      why: 'Permite ver o retorno real de manter o cache quente e não usar um modelo superpesado à toa.',
      how: 'Valores maiores significam que este chat aproveitou bem a cota; se estiver muito baixo num chat longo, o contexto provavelmente está sendo reprocessado sem cache.',
    },
    chat_recent_impact: {
      title: 'Impacto na cota 5h',
      what: 'Estimativa de quantos pontos percentuais da sua barra de 5 horas cada tarefa recente consumiu (e o custo equivalente em dólar).',
      why: 'Mostra rapidamente quais pedidos pesaram mais na sua cota e se houve retrabalho ("Com ajuste") encarecendo a tarefa.',
      how: 'Números menores (ex.: -0.5% a -2%) são leves. Se uma tarefa simples passar de -5%, veja se o chat está muito longo ou se o modelo está forte demais para ela.',
    },
    chat_turn0: {
      title: 'Contexto fixo inicial (antes da 1ª mensagem)',
      what: 'Quantidade fixa de texto que o Antigravity já carrega automaticamente no início do chat (instruções do sistema, regras, skills, ferramentas e plugins MCP) — antes mesmo de você digitar a primeira mensagem.',
      why: 'Esse bloco fixo é reenviado junto com todas as suas mensagens. Mesmo com cache quente, quanto maior esse peso inicial, menos espaço livre sobra na memória do chat.',
      how: 'Abaixo de 35k é leve e saudável. Se passar de 50k, vale revisar se há muitos plugins MCP ou regras globais ativas sem necessidade.',
    },
    chat_copy_compact: {
      title: 'Copiar comando /compact',
      what: 'Copia o texto "/compact" para a sua área de transferência para você colar direto no campo de mensagem do Antigravity.',
      why: 'Rodar /compact faz o Antigravity resumir o histórico antigo da conversa, reduzindo o tamanho do contexto e barateando as próximas mensagens sem precisar trocar de chat.',
      how: 'Use quando a barra de memória acima chegar perto ou passar da meta de 150k e você ainda quiser continuar trabalhando no mesmo assunto.',
    },
    chat_snooze_model: {
      title: 'Silenciar avisos de troca de modelo (4h)',
      what: 'Pausa por 4 horas os alertas automáticos do agy-pulse sugerindo trocar para um modelo mais leve ou mais forte apenas nesta conversa.',
      why: 'Útil quando você escolheu propositalmente um modelo específico para este chat (por exemplo, um modelo forte para uma tarefa delicada) e não quer ser interrompido por recomendações.',
      how: 'Clique para silenciar por 4 horas. Se mudar de ideia antes disso, clique novamente no botão para reativar os avisos imediatamente.',
    },
    plan_cost_5h: {
      title: 'Custo esperado na cota 5h',
      what: 'Quanto esta tarefa deve consumir da sua cota de 5 horas usando o modelo recomendado. O primeiro número é o cenário normal (típico) e o segundo ("se complicar") é a margem caso precise de ajustes extras.',
      why: 'Evita iniciar uma tarefa pesada achando que é barata e acabar zerando a cota no meio do trabalho.',
      how: 'Compare o valor com a cota que você ainda tem livre. Se o cenário "se complicar" passar da sua sobra, considere aliviar o modelo ou trocar de conta.',
    },
    plan_after_quota: {
      title: 'Cota depois de rodar',
      what: 'Previsão de quantos porcento da sua barra de 5 horas ainda vão sobrar na conta ativa após concluir esta tarefa.',
      why: 'Garante que você não fique sem saldo antes do próximo horário de renovação.',
      how: 'Acima de 20% significa folga confortável. Abaixo disso (amarelo/vermelho), vale usar um modelo mais econômico ou alternar para outra conta com folga.',
    },
    plan_first_pass: {
      title: 'Chance de acertar de 1ª',
      what: 'Probabilidade estimada de o modelo recomendado resolver esta tarefa sem erros ou retrabalho, baseada no seu histórico real e na complexidade do pedido.',
      why: 'Um modelo barato que erra muito acaba saindo mais caro do que um modelo intermediário que acerta logo na primeira tentativa.',
      how: 'Acima de 85% (verde) é bem confiável. Se ficar abaixo de 75%, pode compensar escolher um modelo de precisão mais alta na tabela abaixo.',
    },
    plan_sim_refiner_model: {
      title: 'Modelo da Análise profunda com IA',
      what: 'Qual modelo externo (e nível de esforço, quando suportado) será usado ao clicar em "Análise profunda com IA". A escolha fica sincronizada automaticamente com Ajustes e entre todas as telas.',
      why: 'Permite trocar rapidamente entre modelos gratuitos, mais rápidos ou mais profundos sem sair do simulador.',
      how: 'Selecione o modelo (e o esforço, se disponível) e clique em "Análise profunda com IA". A mudança já é salva na hora.',
    },
    th_model: {
      title: 'Modelo',
      what: 'Nome do modelo de IA e nível de esforço/raciocínio avaliado para esta tarefa.',
      why: 'Cada modelo equilibra inteligência, velocidade e gasto de cota de um jeito diferente.',
      how: 'A linha destacada com "Melhor escolha" é a recomendação atual para o perfil de prioridade que você escolheu.',
    },
    th_profile: {
      title: 'Perfil',
      what: 'Categoria prática do modelo: Econômico rápido (tarefas diretas), Equilibrado (dia a dia) ou Máxima precisão (arquitetura, bugs difíceis e planos complexos).',
      why: 'Facilita escolher sem precisar decorar siglas técnicas ou nomes de versões.',
      how: 'Use Econômico para tarefas simples/repetitivas, Equilibrado para a maioria das edições e Máxima precisão quando errar custaria caro.',
    },
    th_cost_typical: {
      title: 'Custo típico',
      what: 'Consumo esperado na sua cota de 5 horas quando a tarefa corre normalmente (mediana / 50% dos casos).',
      why: 'Serve para comparar lado a lado o peso real de cada modelo na sua barra de cota.',
      how: 'Quanto menor o percentual, mais tarefas parecidas cabem antes de a cota de 5h acabar.',
    },
    th_cost_p85: {
      title: 'Se complicar',
      what: 'Estimativa conservadora de gasto na cota de 5 horas caso a tarefa exija mais idas e vindas, testes extras ou correções (faixa dos 85% mais pesados).',
      why: 'Mostra o "pior cenário realista" para você não ser pego de surpresa se o problema for mais espinhoso do que parece.',
      how: 'Se a diferença entre o Custo típico e "Se complicar" for grande, a tarefa tem mais incerteza — garanta que sua cota aguenta esse teto.',
    },
    th_first_pass: {
      title: 'Acerto 1ª',
      what: 'Taxa estimada de acerto na primeira tentativa para este modelo neste tipo de tarefa.',
      why: 'Equilibra a comparação de preço: não adianta custar metade se precisar rodar duas vezes.',
      how: 'Verde (85%+) indica alta confiabilidade. Compare se pagar 2x ou 3x mais cota realmente traz um ganho real de acerto aqui.',
    },
    th_verdict: {
      title: 'Veredito',
      what: 'Resumo direto comparando cada opção contra o modelo vencedor para esta tarefa.',
      why: 'Traduz a tabela inteira em uma decisão rápida sem você precisar fazer contas.',
      how: '"Melhor escolha" indica o vencedor no perfil atual; "Custa Nx mais" mostra quantas vezes mais cota aquele modelo gastaria pelo mesmo serviço.',
    },
    th_quota_per_task: {
      title: 'Cota por tarefa',
      what: 'Porcentagem média da barra de 5 horas que este modelo costuma gastar para concluir uma tarefa deste tipo.',
      why: 'Ajuda a enxergar a diferença real de custo entre modelos no seu uso diário.',
      how: 'Quanto menor o percentual, mais leve é o modelo para a sua assinatura.',
    },
    th_yield_5h: {
      title: 'Rendimento / ciclo 5h',
      what: 'Quantas tarefas parecidas com esta você conseguiria rodar com uma barra completa (100%) de 5 horas.',
      why: 'Transforma porcentagens abstratas em volume prático de trabalho que você consegue entregar.',
      how: 'Ex.: "~40 tarefas" significa que esse modelo rende muito mais volume por ciclo do que um modelo que entrega "~12 tarefas".',
    },
    th_pool: {
      title: 'Pool',
      what: 'Qual grupo de cota está sendo simulado (Gemini ou Claude / GPT). Cada pool tem sua própria barra de 5h e semanal.',
      why: 'Usar modelos de pools separados não consome a mesma barra de cota.',
      how: 'Se um pool estiver apertado, você pode mover novos chats para o outro pool sem travar.',
    },
    th_runway_now: {
      title: 'Autonomia atual',
      what: 'Quanto tempo a sua cota de 5h deve durar mantendo o ritmo atual de uso.',
      why: 'É a linha de base antes de abrir chats adicionais em paralelo.',
      how: 'Compare este tempo com o horário de renovação do ciclo para saber se você já está no limite.',
    },
    th_runway_proj: {
      title: 'Autonomia projetada',
      what: 'Quanto tempo a cota passa a durar se você abrir os chats extras simulados ao mesmo tempo.',
      why: 'Chats paralelos multiplicam a velocidade de consumo — aqui você vê o impacto antes de abrir.',
      how: 'Se cair para muito antes do próximo reset, reduza o paralelismo ou divida entre duas contas.',
    },
    th_breach_risk: {
      title: 'Risco antes do reset',
      what: 'Chance estimada de a cota zerar antes de o relógio de 5 horas renovar.',
      why: 'Alerta com antecedência quando o ritmo paralelo vai causar bloqueio temporário.',
      how: 'Abaixo de 25% é seguro; acima de 60% é quase certo que a cota acabará antes do reset.',
    },
    th_cost_est: {
      title: 'Custo est.',
      what: 'Valor equivalente estimado em dólar (preço de tabela da API) para executar cada tarefa do lote.',
      why: 'Serve como referência universal para comparar o peso entre tarefas pequenas e grandes.',
      how: 'Mesmo em plano por assinatura, tarefas com dólar equivalente maior consomem mais da sua cota.',
    },
    th_impact_5h: {
      title: 'Impacto 5h',
      what: 'Porcentagem estimada da sua cota de 5 horas que cada tarefa do lote deve consumir.',
      why: 'Permite somar o lote inteiro e ver se todas as tarefas cabem na sua barra atual.',
      how: 'Se a soma passar da sua sobra atual, priorize as mais urgentes ou rode parte em outra conta.',
    },
    plan_ai_total: {
      title: 'Análises registradas',
      what: 'Total de pedidos já analisados pela IA auxiliar para estimar complexidade e risco com mais precisão.',
      why: 'Quanto mais análises reais registradas, melhor o sistema conhece seu estilo de tarefas.',
      how: 'Fique de olho na taxa de concluídas: se muitas falharem, cheque sua chave ou provedor em Ajustes.',
    },
    plan_ai_calibrating: {
      title: 'Calibrando o estimador local',
      what: 'Quantas análises da IA auxiliar estão sendo usadas para ajustar o estimador rápido local (que não gasta tokens extras).',
      why: 'Com o tempo, o estimador local aprende com a IA e fica preciso quase instantaneamente e de graça.',
      how: 'Quanto mais categorias calibradas, menos você depende de rodar análise profunda em toda tarefa.',
    },
    plan_ai_votes: {
      title: 'Suas avaliações',
      what: 'Resumo dos seus votos (útil vs. imprecisa) nas análises feitas pela IA auxiliar.',
      why: 'Votos negativos impedem que uma estimativa ruim contamine a calibração do estimador local.',
      how: 'Marque sempre que notar uma previsão fora da realidade — isso limpa o aprendizado automaticamente.',
    },
    hist_chart_hours: {
      title: 'Cota 5h e horas ativas',
      what: 'Evolução diária de quanto você consumiu da cota de 5h junto com as horas em que realmente esteve ativo no período.',
      why: 'Mostra seus dias de pico e se o consumo está crescendo mais rápido do que o tempo trabalhado.',
      how: 'Barras muito altas em dias com poucas horas ativas sinalizam uso intenso de modelos pesados ou chats muito longos.',
    },
    hist_chart_savings: {
      title: 'Economia acumulada no período',
      what: 'Quanto de cota foi economizado dia a dia graças ao cache e à escolha adequada de modelos.',
      why: 'Confirma se suas mudanças de hábito (como usar /compact e modelos econômicos) estão dando resultado.',
      how: 'Quanto mais constante e alta a curva verde, melhor você está esticando sua assinatura.',
    },
    hist_chart_mix: {
      title: 'Mix de modelos e 1ª tentativa',
      what: 'Distribuição entre modelos leves, intermediários e pesados no período, junto com a taxa de acerto de primeira.',
      why: 'Mostra o equilíbrio entre economia e qualidade — usar só modelo pesado gasta muito; usar só leve pode gerar retrabalho.',
      how: 'O ponto doce é ter boa parte em modelos econômicos/intermediários mantendo o acerto de 1ª acima de 80–85%.',
    },
    hist_adj_patterns: {
      title: 'Ajustes e erros mais comuns',
      what: 'Agrupamento automático do que causou retrabalho nas tarefas marcadas "Com ajuste" — separando erro de modelo, falta de instrução, ambiente ou rede.',
      why: 'Nem todo erro é culpa do modelo: muitas vezes uma regra mais clara no prompt ou um ajuste no ambiente elimina o problema de vez.',
      how: 'Abra o painel para ver os motivos mais frequentes e descobrir se vale melhorar uma instrução ou trocar o modelo.',
    },
    th_hist_cost: {
      title: 'Cota 5h / $',
      what: 'Quanto aquela tarefa consumiu da sua barra de 5 horas (em %) e o valor equivalente em dólar.',
      why: 'Ajuda a identificar rapidamente quais tarefas foram caras e por quê.',
      how: 'Clique na linha para expandir os detalhes de contexto, duração, chamadas e eventuais erros.',
    },
    th_hist_result: {
      title: 'Resultado',
      what: 'Indica se a tarefa terminou limpa ("1ª tentativa") ou se precisou de correções/erros no meio ("Com ajuste").',
      why: 'Permite separar o que fluiu bem do que gerou desperdício de cota.',
      how: 'Use os botões de positivo/negativo ao lado para ensinar o sistema se a escolha de modelo funcionou bem para você.',
    },
    th_cal_pool: {
      title: 'Pool / Ciclo',
      what: 'Indica qual barra foi conferida: Gemini ou Claude/GPT, e se foi o ciclo curto (5h) ou o semanal (7 dias).',
      why: 'Cada barra se renova e consome de forma independente.',
      how: 'Conferir ambas de vez em quando mantém as previsões de autonomia muito mais exatas.',
    },
    th_cal_source: {
      title: 'Origem',
      what: 'Como o registro entrou no sistema: conferência manual sua, leitura automática ou reset detectado.',
      why: 'Permite rastrear o que foi medido direto no painel oficial vs. estimado automaticamente.',
      how: 'Registros manuais funcionam como âncora para calibrar o motor de estimativa.',
    },
    th_cal_before_after: {
      title: 'Antes → Agora',
      what: 'Compara quanto o AGY Pulse achava que você tinha de cota antes da conferência com o valor real que você informou.',
      why: 'Mostra na hora o tamanho da diferença para que o sistema corrija a calibração.',
      how: 'Quanto mais próximos forem os dois números, mais afiado está o cálculo automático.',
    },
    th_cal_accuracy: {
      title: 'Acertividade',
      what: 'Quão perto a estimativa automática chegou do valor real que você conferiu (100% = cravou exatamente).',
      why: 'Serve para você saber se pode confiar de olhos fechados na barra estimada entre uma conferência e outra.',
      how: 'Acima de 90% está muito preciso. Se aparecer baixa após uma mudança de plano, mais 1 ou 2 conferências realinham o cálculo.',
    },
    diag_waste: {
      title: 'Desperdício de cota (30d)',
      what: 'Parcela da sua cota nos últimos 30 dias que foi gasta em retrabalho, erros de ferramentas, contexto inchado ou modelo forte demais para tarefa simples.',
      why: 'Mostra quanto de cota você pode "ganhar de graça" apenas ajustando hábitos, sem pagar plano maior.',
      how: 'Abaixo de 20% é muito eficiente. Acima de 30% (amarelo), veja em Contexto onde exatamente a cota está vazando.',
    },
    diag_model_health: {
      title: 'Saúde dos modelos',
      what: 'Monitoramento automático de latência, taxa de erros e calibração dos modelos que você mais usa.',
      why: 'Avisa rapidamente se algum modelo começou a falhar mais do que o normal ou ficou lento.',
      how: '"Estável" significa tudo normal. Se aparecer alerta, abra a subaba Saúde dos Modelos para ver qual modelo piorou.',
    },
    diag_current_chat: {
      title: 'Chat atual (Consultor)',
      what: 'Recomendação prática para a conversa que você está usando agora: Continuar, rodar /compact ou abrir Novo Chat.',
      why: 'Evita tanto compactar cedo demais (sem necessidade) quanto estourar o contexto e perder qualidade.',
      how: 'Olhe o selo colorido e o tamanho em tokens logo abaixo para decidir na hora.',
    },
    diag_turn0_fixed: {
      title: 'Custo fixo inicial (Turn-0)',
      what: 'Quantidade de tokens carregada automaticamente em toda conversa antes mesmo de você mandar a primeira mensagem (regras, skills e ferramentas).',
      why: 'Esse peso fixo vai junto em todos os turnos; se estiver gigante, todo chat já nasce caro.',
      how: 'Quanto menor melhor. Se ocupar uma fatia muito grande do chat, vale desativar MCPs ou regras que você quase não usa.',
    },
    diag_turn0_mcp: {
      title: 'Ferramentas & MCP',
      what: 'Espaço de memória ocupado pelas descrições de ferramentas e servidores MCP ativos neste chat.',
      why: 'Cada servidor MCP conectado adiciona dezenas de definições que consomem tokens de entrada.',
      how: 'Se estiver muito alto (ex.: >20k tokens), manter só os MCPs essenciais no dia a dia economiza cota em todo chat.',
    },
    diag_turn0_rules: {
      title: 'Regras, Skills & Sistema',
      what: 'Tokens usados pelas instruções globais, regras do projeto (AGENTS.md) e catálogo de skills carregadas.',
      why: 'Instruções claras reduzem erros, mas regras gigantes e redundantes pesam em todas as mensagens.',
      how: 'Mantenha instruções enxutas e diretas: melhor qualidade com menos custo fixo.',
    },
    th_rot_limit: {
      title: 'Limite seguro',
      what: 'Tamanho de contexto até onde este modelo mantém taxa baixa de erros no seu próprio histórico.',
      why: 'Mesmo que um modelo aceite 1 milhão de tokens, a qualidade costuma cair bem antes disso.',
      how: 'Use este número como referência prática para rodar /compact ou iniciar chat novo.',
    },
    th_rot_err_low: {
      title: 'Erros/100 tools ≤150k',
      what: 'Taxa de falhas em chamadas de ferramentas enquanto o chat ainda está leve (até 150 mil tokens).',
      why: 'Serve de referência base para saber como o modelo se comporta com a cabeça "fresca".',
      how: 'Quanto mais próximo de 0%, melhor.',
    },
    th_rot_err_high: {
      title: 'Erros/100 tools >150k',
      what: 'Taxa de falhas em chamadas de ferramentas quando o chat passa de 150 mil tokens.',
      why: 'Comprova na prática se aquele modelo perde precisão quando a conversa fica muito comprida (context rot).',
      how: 'Se este número for bem maior que o da coluna ≤150k, compacte antes de 150k sempre que usar esse modelo.',
    },
    th_rot_samples: {
      title: 'Amostras',
      what: 'Quantas tarefas reais entram no cálculo desta linha.',
      why: 'Poucas amostras (ex.: 1–3) ainda podem oscilar bastante; muitas amostras dão um retrato fiel.',
      how: 'Acima de 10 amostras o indicador já é bem confiável.',
    },
    diag_commit_rate: {
      title: 'Entregas com commit',
      what: 'Porcentagem das tarefas que resultaram em código salvo (commit no Git).',
      why: 'Ajuda a separar sessões de exploração/dúvidas das sessões que viraram entrega concreta.',
      how: 'Não precisa ser 100% (pesquisa e planejamento não geram commit), mas quedas bruscas podem sinalizar tarefas travadas.',
    },
    diag_quota_commit: {
      title: 'Cota por commit',
      what: 'Quanto de cota de 5h você gastou, em média, para produzir cada commit entregue.',
      why: 'É um ótimo termômetro de eficiência real: custo por entrega pronta.',
      how: 'Se cair ao longo das semanas mantendo a qualidade, seu fluxo com os agentes está ficando mais produtivo.',
    },
    diag_fatigue: {
      title: 'Fadiga na sessão atual',
      what: 'Indicador estimado de desgaste na sessão contínua atual, combinando tempo seguido trabalhando e aumento recente de erros.',
      why: 'Em sessões muito longas sem pausa, prompts ficam menos claros e a taxa de retrabalho sobe.',
      how: '"Baixa" = ritmo fresco; "Alta" = vale fazer uma pausa curta ou abrir um chat limpo antes de encarar algo complexo.',
    },
    diag_adherence: {
      title: 'Aderência / Uso de modelos econômicos',
      what: 'Porcentagem de tarefas em que você seguiu a recomendação do roteador ou usou modelos mais econômicos em vez de ir direto no topo.',
      why: 'Mostra o quanto você está aproveitando o roteamento inteligente no dia a dia.',
      how: 'Quanto maior, mais você protege sua cota semanal sem abrir mão de qualidade.',
    },
    diag_observed_quota: {
      title: 'Cota observada / Baseline T1',
      what: 'Total de cota consumida nas tarefas analisadas (ou quanto teria custado se tudo tivesse sido feito no modelo mais caro).',
      why: 'Serve de base de comparação para medir a economia real logo ao lado.',
      how: 'Compare diretamente com o card de Economia ao lado para ver o tamanho do ganho.',
    },
    diag_potential_savings: {
      title: 'Cota economizada / Economia potencial',
      what: 'Quanto de cota você já poupou (ou ainda pode poupar) seguindo as sugestões de modelo mais adequadas a cada tarefa.',
      why: 'Transforma as recomendações do Pulse em ganho concreto de tempo livre na sua assinatura.',
      how: 'Se houver muita economia potencial sobrando, dê uma olhada no Guia de Modelos na aba Planejar.',
    },
    planejar_pareto: {
      title: 'Mapa de eficiência (Custo × Acerto)',
      what: 'Compara todos os modelos lado a lado cruzando quanto cada tarefa custa (eixo horizontal) com a chance de acertar de primeira (eixo vertical).',
      why: 'Mostra de relance se um modelo caro realmente acerta mais — ou se existe um mais barato na linha pontilhada (fronteira ideal) que entrega quase o mesmo resultado.',
      how: 'Busque pontos no canto superior esquerdo (Zona ideal). Passe o mouse ou clique em um ponto para comparar com o recomendado, filtre pela legenda ou alterne entre Zoom e escala 0–100%.',
    },
    matrix_tier_T1: {
      title: 'Tier T1 · Máxima precisão',
      what: 'Nível reservado para decisões de alto impacto: arquitetura, planos complexos, revisões finais e bugs difíceis de causa-raiz.',
      why: 'Garante maior taxa de acerto de primeira onde um erro custaria caro em retrabalho.',
      how: 'O nome em destaque é o modelo padrão do catálogo; abaixo você vê a taxa real de acerto e cota 5h no seu histórico.',
    },
    matrix_tier_T2: {
      title: 'Tier T2 · Equilibrado',
      what: 'Nível principal para o dia a dia: implementação de features, edição cirúrgica de código, refatoração e depuração comum.',
      why: 'Entrega o melhor equilíbrio entre qualidade técnica e consumo de cota na maioria das tarefas.',
      how: 'Se o seu histórico indicar um modelo mais leve com acerto igual ou maior, o aviso de preferência aparece logo abaixo.',
    },
    matrix_tier_T3: {
      title: 'Tier T3 · Econômico rápido',
      what: 'Nível otimizado para alto volume: ajustes diretos, tarefas bem definidas, testes repetitivos e entregas rápidas.',
      why: 'Consome uma fração da cota de 5h mantendo alta velocidade de resposta.',
      how: 'Ideal para maximizar quantas tarefas cabem em cada ciclo de 5 horas sem comprometer entregas simples.',
    },
    matrix_tier_T4: {
      title: 'Tier T4 · Ultra leve / Auxiliar',
      what: 'Nível mais barato para subagentes de leitura, buscas amplas no repositório, resumos e checagens mecânicas.',
      why: 'Mantém o chat principal limpo e poupa a cota nobre para decisões complexas.',
      how: 'Deixe subagentes de exploração neste nível para reduzir o custo total da sessão.',
    },
    matrix_tier_divergence: {
      title: 'Preferência do seu histórico vs. Catálogo padrão',
      what: 'O card mostra o modelo padrão do catálogo (Prior), mas o roteador local comparou suas tarefas reais e encontrou outro modelo com melhor relação entre acerto de primeira e gasto de cota nessas categorias.',
      why: 'Cada projeto e estilo de trabalho responde diferente: quando você já tem histórico suficiente, o aprendizado local supera a recomendação genérica.',
      how: 'Nas categorias listadas, o Agy Pulse prioriza automaticamente o modelo vencedor no seu histórico ao recomendar ou planejar.',
    },
    matrix_tab_active: {
      title: 'Sub-aba · Ativos',
      what: 'Modelos atualmente recomendados para uso no dia a dia (exclui modelos obsoletos e os superados por alternativas melhores).',
      why: 'Mantém a tabela limpa focada apenas nas opções que valem a pena escolher hoje.',
      how: 'Use esta visão como referência principal ao comparar custo e desempenho real.',
    },
    matrix_tab_pareto: {
      title: 'Sub-aba · Pareto-dominados',
      what: 'Modelos que, segundo benchmarks ou custo, são superados por outra opção igualmente boa ou melhor custando menos.',
      why: 'Ajuda a identificar onde você pode estar pagando mais cota sem ganhar precisão real.',
      how: 'Consulte esta aba apenas para entender por que determinado modelo saiu da lista ativa principal.',
    },
    matrix_tab_restricted: {
      title: 'Sub-aba · Pool restrito',
      what: 'Modelos ligados a pools secundários ou com cota separada/mais apertada (como Claude e OpenAI).',
      why: 'Usar modelos de outro pool não consome a barra principal do Gemini, mas exige atenção ao limite próprio desse pool.',
      how: 'Útil para comparar alternativas quando você quer alternar pools ou preservar a barra do Gemini.',
    },
    matrix_tab_legacy: {
      title: 'Sub-aba · Sunset / Legado',
      what: 'Versões antigas, descontinuadas ou em processo de encerramento (sunset) mantidas apenas para histórico.',
      why: 'Evita recomendar modelos ultrapassados preservando os dados de tarefas antigas que você rodou neles.',
      how: 'Se ainda usar algum modelo desta lista em scripts ou ajustes, considere migrar para um modelo da aba Ativos.',
    },
    th_matrix_model: {
      title: 'Modelo / Família',
      what: 'Nome legível do modelo, identificador técnico usado na API/IDE e nível de esforço de raciocínio (low, medium, high, xhigh).',
      why: 'O mesmo modelo base pode ter perfis de esforço diferentes com custo e profundidade distintos.',
      how: 'Use a busca acima para filtrar rapidamente por nome, família (Gemini, Claude, GPT) ou pool.',
    },
    th_matrix_prior: {
      title: 'Tier / Pool (Catálogo)',
      what: 'Classificação inicial do modelo (T1 a T4) e qual pool de cota ele consome (gemini ou claude_gpt).',
      why: 'Define o papel esperado do modelo enquanto o seu histórico pessoal ainda tem poucas amostras e mostra qual barra de cota será usada.',
      how: 'Compare com a coluna Desempenho Real para ver se o modelo performa acima ou abaixo do tier esperado.',
    },
    th_matrix_real: {
      title: 'Desempenho Real (Telemetria)',
      what: 'Taxa de acerto de primeira, gasto médio da cota de 5h, quantidade de tarefas observadas e categorias onde este modelo lidera no seu histórico.',
      why: 'Mostra o comportamento real nos seus projetos, que ganha peso crescente sobre o catálogo padrão conforme você trabalha.',
      how: 'Modelos com mais amostras e selo "Líder em" são escolhas comprovadas pelo seu próprio uso.',
    },
    th_matrix_ceiling: {
      title: 'Teto Seguro de Contexto',
      what: 'Limite seguro de tokens no chat antes de o modelo começar a perder qualidade (context rot) — medido no seu histórico ("tok") ou pela janela nominal ("janela").',
      why: 'Mesmo modelos com janela de 1M costumam degradar bem antes; respeitar o teto seguro reduz retrabalho e gasto de cota.',
      how: 'Quando um chat se aproximar deste limite, use /compact ou abra um novo chat.',
    },
    th_matrix_status: {
      title: 'Status na Matriz',
      what: 'Situação operacional do modelo no catálogo: Ativo, Pareto-dominado ou Legado.',
      why: 'Evita gastar cota em modelos obsoletos ou dominados por alternativas mais econômicas e igualmente precisas.',
      how: 'Alterne entre as sub-abas acima da tabela para explorar cada grupo separadamente.',
    },
    th_matrix_cost: {
      title: 'Preço API (Entrada / Saída / Cache)',
      what: 'Tarifa de referência em dólar por 1 milhão de tokens de entrada, saída e leitura de cache.',
      why: 'Permite comparar o peso real entre modelos mesmo em planos por assinatura, já que a cota acompanha o custo computacional.',
      how: 'Use "Sincronizar Preços" para atualizar as tarifas por provedor sem perder seu histórico.',
    },
    th_matrix_aa: {
      title: 'Intelligence Index e Custo por Tarefa',
      what: 'Combina o Intelligence Index (e Coding Index) da API gratuita do Artificial Analysis com o custo médio por tarefa (real do seu histórico ou estimativa de referência).',
      why: 'Permite comparar inteligência geral versus quanto cada tarefa resolvida custa de verdade, além do preço bruto por token.',
      how: 'Clique em "Benchmarks AA" para informar sua API key gratuita do artificialanalysis.ai e preencher os índices.',
    },
  };

  const TOOLTIP_GROUPS = [
    {
      id: 'hoje',
      label: 'Hoje e Chat atual',
      keys: [
        'kpi_active_hours', 'kpi_savings', 'kpi_cache', 'kpi_first_pass',
        'chat_context', 'chat_compactions', 'chat_cache', 'chat_savings',
        'chat_recent_impact', 'chat_turn0', 'chat_copy_compact', 'chat_snooze_model',
      ],
    },
    {
      id: 'planejar',
      label: 'Planejar e Simulador',
      keys: [
        'plan_cost_5h', 'plan_after_quota', 'plan_first_pass', 'plan_sim_refiner_model',
        'planejar_pareto', 'plan_ai_total', 'plan_ai_calibrating', 'plan_ai_votes',
        'th_model', 'th_profile', 'th_cost_typical', 'th_cost_p85', 'th_first_pass',
        'th_verdict', 'th_quota_per_task', 'th_yield_5h', 'th_pool', 'th_runway_now',
        'th_runway_proj', 'th_breach_risk', 'th_cost_est', 'th_impact_5h',
        'matrix_tier_T1', 'matrix_tier_T2', 'matrix_tier_T3', 'matrix_tier_T4', 'matrix_tier_divergence',
        'matrix_tab_active', 'matrix_tab_pareto', 'matrix_tab_restricted', 'matrix_tab_legacy',
        'th_matrix_model', 'th_matrix_prior', 'th_matrix_cost', 'th_matrix_aa',
        'th_matrix_real', 'th_matrix_ceiling', 'th_matrix_status',
      ],
    },
    {
      id: 'historico',
      label: 'Histórico',
      keys: [
        'hist_chart_hours', 'hist_chart_savings', 'hist_chart_mix',
        'hist_adj_patterns', 'th_hist_cost', 'th_hist_result',
      ],
    },
    {
      id: 'contas',
      label: 'Contas e Calibração',
      keys: [
        'th_cal_pool', 'th_cal_source', 'th_cal_before_after', 'th_cal_accuracy',
      ],
    },
    {
      id: 'diagnostico',
      label: 'Diagnóstico',
      keys: [
        'diag_waste', 'diag_model_health', 'diag_current_chat',
        'diag_turn0_fixed', 'diag_turn0_mcp', 'diag_turn0_rules',
        'th_rot_limit', 'th_rot_err_low', 'th_rot_err_high', 'th_rot_samples',
        'diag_commit_rate', 'diag_quota_commit', 'diag_fatigue',
        'diag_adherence', 'diag_observed_quota', 'diag_potential_savings',
      ],
    },
  ];

  ns.copy = {
    TAB_MIGRATION,
    TOOLTIPS,
    TOOLTIP_GROUPS,
    humanizeCategory,
    humanizeArchetype,
    humanizeTier,
    humanizeLambda,
    humanizeReset,
    humanizeRunway,
    humanizeWeeklyRunway,
    humanizeAccuracy,
  };
})();
