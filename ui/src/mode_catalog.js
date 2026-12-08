/* Declarative 3-Mode Block Catalog with Layperson Guides and Presets */
(function () {
  'use strict';
  const ns = (window.__AgyPulseInternal = window.__AgyPulseInternal || {});

  const GROUPS = ['Hoje', 'Planejar', 'Histórico', 'Contas', 'Diagnóstico'];

  const BLOCKS = [
    {
      id: 'hoje_accounts_runway',
      group: 'Hoje',
      title: 'Cota e tempo restante',
      shortDesc: 'Mostra quanto de cota ainda resta na conta ativa e quando ela renova.',
      hasCompact: true,
      defaultEnabledInSimples: true,
      defaultVariant: 'compact',
      portalSource: { tab: 'hoje', selector: '[data-module-id="hoje_accounts_runway"]' },
      guide: {
        what: 'Painel que acompanha a cota de 5 horas e a cota semanal da sua conta.',
        purpose: 'Ajuda a decidir se você pode continuar na mesma conta ou se vale trocar antes de bater no limite.',
        whyItMatters: 'Evita ser bloqueado no meio de uma tarefa importante por falta de cota.',
        howToRead: 'Olhe primeiro a porcentagem restante e o horário exato do próximo reset.',
        whyEnableInSimples: 'Essencial para qualquer pessoa: é o termômetro principal do dia a dia.',
      },
    },
    {
      id: 'hoje_chat_context',
      group: 'Hoje',
      title: 'Memória do chat atual e ações rápidas',
      shortDesc: 'Indica o peso da conversa atual e oferece atalhos para /compact e silenciar avisos.',
      hasCompact: true,
      defaultEnabledInSimples: true,
      defaultVariant: 'compact',
      portalSource: { tab: 'hoje', selector: '[data-module-id="hoje_chat_context"]' },
      guide: {
        what: 'Medidor de quanto da memória do chat atual já foi preenchido, com botões rápidos de ação.',
        purpose: 'Mostra a hora certa de resumir o chat com /compact ou abrir uma nova conversa.',
        whyItMatters: 'Chats muito cheios consomem mais cota em cada turno e fazem o modelo errar com mais frequência.',
        howToRead: 'Acompanhe a barra de preenchimento; acima de 70% vale copiar /compact.',
        whyEnableInSimples: 'Indispensável para manter chats leves e baratos sem precisar caçar comandos.',
      },
    },
    {
      id: 'planejar_simulator',
      group: 'Planejar',
      title: 'Testar prompt antes de enviar',
      shortDesc: 'Estima o custo na cota e sugere o melhor modelo antes de rodar o pedido.',
      hasCompact: true,
      defaultEnabledInSimples: true,
      defaultVariant: 'compact',
      portalSource: { tab: 'planejar', subTab: 'sim', selector: '[data-module-id="planejar_simulator"]' },
      guide: {
        what: 'Simulador pré-voo que calcula o gasto provável do seu pedido sem consumir tokens.',
        purpose: 'Permite escolher o modelo com melhor custo-benefício antes de enviar a tarefa.',
        whyItMatters: 'Evita gastar cota premium em tarefas simples ou subdimensionar tarefas complexas.',
        howToRead: 'Digite ou cole o pedido, clique em Estimar agora e veja o modelo recomendado e o custo esperado.',
        whyEnableInSimples: 'Muito útil para quem quer economizar cota sem abrir a aba Planejar toda hora.',
      },
    },
    {
      id: 'hoje_actions_now',
      group: 'Hoje',
      title: 'O que melhorar agora',
      shortDesc: 'Lista direta das recomendações mais urgentes para o momento atual.',
      hasCompact: true,
      defaultEnabledInSimples: true,
      defaultVariant: 'compact',
      portalSource: { tab: 'hoje', selector: '[data-module-id="hoje_actions_now"]' },
      guide: {
        what: 'Cartão de recomendações práticas geradas automaticamente a partir da sua sessão atual.',
        purpose: 'Aponta ajustes imediatos como trocar modelo, compactar contexto ou rodar conferência de cota.',
        whyItMatters: 'Transforma números técnicos em próximos passos claros para agir em segundos.',
        howToRead: 'Leia os itens de cima para baixo: os mais importantes aparecem primeiro.',
        whyEnableInSimples: 'Ótimo para receber orientação objetiva sem precisar interpretar gráficos.',
      },
    },
    {
      id: 'hoje_kpis',
      group: 'Hoje',
      title: 'Resumo geral (4 indicadores)',
      shortDesc: 'Visão rápida de tarefas feitas, taxa de acerto, economia estimada e ritmo recente.',
      hasCompact: true,
      defaultEnabledInSimples: false,
      defaultVariant: 'compact',
      portalSource: { tab: 'hoje', selector: '[data-module-id="hoje_kpis"]' },
      guide: {
        what: 'Bloco com quatro números-chave sobre o seu uso recente no Antigravity.',
        purpose: 'Dá uma fotografia imediata da sua produtividade e eficiência sem abrir relatórios longos.',
        whyItMatters: 'Ajuda a perceber rapidamente se a qualidade ou o gasto saiu do padrão normal.',
        howToRead: 'Compare cada número com o subtítulo de tendência logo abaixo dele.',
        whyEnableInSimples: 'Ative se você gosta de acompanhar indicadores resumidos logo ao abrir o painel.',
      },
    },
    {
      id: 'hoje_concurrency',
      group: 'Hoje',
      title: 'Chats simultâneos no pool',
      shortDesc: 'Mostra quantas conversas estão rodando ao mesmo tempo no mesmo pool de cota.',
      hasCompact: false,
      defaultEnabledInSimples: false,
      defaultVariant: 'full',
      portalSource: { tab: 'hoje', selector: '[data-module-id="hoje_concurrency"]' },
      guide: {
        what: 'Monitor de conversas abertas em paralelo que compartilham a mesma cota.',
        purpose: 'Avisa quando vários chats ativos estão acelerando o consumo do pool.',
        whyItMatters: 'Rodar muitos chats simultâneos pode esgotar a janela de 5 horas muito mais rápido que o esperado.',
        howToRead: 'Veja a contagem de chats ativos por pool e o alerta de pressão de consumo.',
        whyEnableInSimples: 'Vale ativar se você costuma trabalhar com vários chats ou subagentes ao mesmo tempo.',
      },
    },
    {
      id: 'hoje_recent_tasks',
      group: 'Hoje',
      title: 'Últimas tarefas deste chat',
      shortDesc: 'Tabela recente das tarefas executadas na conversa ativa e seu impacto.',
      hasCompact: false,
      defaultEnabledInSimples: false,
      defaultVariant: 'full',
      portalSource: { tab: 'hoje', selector: '[data-module-id="hoje_recent_tasks"]' },
      guide: {
        what: 'Lista cronológica das últimas ações feitas no chat atual com modelo e gasto.',
        purpose: 'Ajuda a conferir qual pedido pesou mais e se houve retrabalho recente.',
        whyItMatters: 'Identificar tarefas que exigiram várias tentativas ajuda a mudar de abordagem cedo.',
        howToRead: 'Observe o modelo usado, o consumo relativo e o resultado de cada linha.',
        whyEnableInSimples: 'Útil quando você quer auditar passo a passo o que aconteceu na conversa atual.',
      },
    },
    {
      id: 'planejar_pareto',
      group: 'Planejar',
      title: 'Mapa de eficiência (Custo x Acerto)',
      shortDesc: 'Gráfico interativo comparando custo real e taxa de acerto entre modelos.',
      hasCompact: false,
      defaultEnabledInSimples: false,
      defaultVariant: 'full',
      portalSource: { tab: 'planejar', subTab: 'models', selector: '[data-module-id="planejar_pareto"]' },
      guide: {
        what: 'Mapa visual que cruza quanto cada modelo custa com a chance de acertar de primeira.',
        purpose: 'Permite descobrir quais modelos entregam mais resultado gastando menos cota no seu histórico.',
        whyItMatters: 'Modelos na fronteira eficiente economizam cota sem sacrificar qualidade.',
        howToRead: 'Prefira pontos mais à esquerda (mais baratos) e mais acima (maior acerto).',
        whyEnableInSimples: 'Ative se você compara modelos com frequência antes de começar blocos de trabalho.',
      },
    },
    {
      id: 'planejar_cycles',
      group: 'Planejar',
      title: 'Previsão dos ciclos (5h e semanal)',
      shortDesc: 'Projeção de sobra ou risco de esgotamento até o próximo reset.',
      hasCompact: true,
      defaultEnabledInSimples: false,
      defaultVariant: 'compact',
      portalSource: { tab: 'planejar', subTab: 'runway', selector: '[data-module-id="planejar_cycles"]' },
      guide: {
        what: 'Previsão de como sua cota vai se comportar até o fim da janela de 5 horas e da semana.',
        purpose: 'Ajuda a planejar tarefas pesadas sem correr risco de travar antes do reset.',
        whyItMatters: 'Mostra se há folga para usar modelos mais fortes ou se é melhor economizar.',
        howToRead: 'Confira a probabilidade de estourar o ciclo e quanto tempo falta para a renovação.',
        whyEnableInSimples: 'Excelente para quem faz sessões longas e quer enxergar folga ou aperto com antecedência.',
      },
    },
    {
      id: 'planejar_ai_history',
      group: 'Planejar',
      title: 'Histórico de análises da IA',
      shortDesc: 'Registro das análises profundas feitas pelo refinador de IA no simulador.',
      hasCompact: false,
      defaultEnabledInSimples: false,
      defaultVariant: 'full',
      portalSource: { tab: 'planejar', subTab: 'ai_history', selector: '[data-module-id="planejar_ai_history"]' },
      guide: {
        what: 'Arquivo das simulações aprofundadas já rodadas com auxílio de IA.',
        purpose: 'Permite revisitar recomendações anteriores sem precisar rodar a análise novamente.',
        whyItMatters: 'Poupa tempo e chamadas externas quando você repete tipos parecidos de tarefa.',
        howToRead: 'Veja o resumo de cada análise, o modelo sugerido e a data em que foi executada.',
        whyEnableInSimples: 'Ative se você usa bastante o botão de Análise profunda com IA.',
      },
    },
    {
      id: 'historico_evolution',
      group: 'Histórico',
      title: 'Histórico e evolução de uso',
      shortDesc: 'Linha do tempo de tarefas, consumo acumulado e tendência ao longo dos dias.',
      hasCompact: false,
      defaultEnabledInSimples: false,
      defaultVariant: 'full',
      portalSource: { tab: 'historico', selector: '[data-module-id="historico_evolution"]' },
      guide: {
        what: 'Visão histórica do seu volume de tarefas, uso por modelo e evolução ao longo do tempo.',
        purpose: 'Mostra padrões de consumo por período e permite comparar dias ou semanas.',
        whyItMatters: 'Ajuda a entender se seus hábitos estão ficando mais econômicos com o passar do tempo.',
        howToRead: 'Use os filtros de período no topo do bloco e observe os picos de consumo.',
        whyEnableInSimples: 'Ative se você acompanha métricas semanais diretamente no seu painel diário.',
      },
    },
    {
      id: 'contas_timeline',
      group: 'Contas',
      title: 'Contas e linha do tempo de uso',
      shortDesc: 'Gerenciamento das contas cadastradas e distribuição do consumo entre elas.',
      hasCompact: false,
      defaultEnabledInSimples: false,
      defaultVariant: 'full',
      portalSource: { tab: 'contas', selector: '[data-module-id="contas_timeline"]' },
      guide: {
        what: 'Painel completo das suas contas com linha do tempo de consumo e troca rápida.',
        purpose: 'Facilita balancear o trabalho entre contas quando você usa mais de uma assinatura.',
        whyItMatters: 'Evita deixar uma conta parada enquanto outra chega perto do limite.',
        howToRead: 'Compare as barras e horários de reset entre contas para escolher a mais folgada.',
        whyEnableInSimples: 'Recomendado se você alterna entre duas ou mais contas durante o dia.',
      },
    },
    {
      id: 'contas_calibrations',
      group: 'Contas',
      title: 'Histórico de conferências de cota',
      shortDesc: 'Registro das calibrações manuais feitas para manter a estimativa alinhada.',
      hasCompact: false,
      defaultEnabledInSimples: false,
      defaultVariant: 'full',
      portalSource: { tab: 'contas', selector: '[data-module-id="contas_calibrations"]' },
      guide: {
        what: 'Lista das conferências de cota que você registrou para calibrar o Agy Pulse.',
        purpose: 'Mostra há quanto tempo a estimativa foi conferida e quão precisa ela está.',
        whyItMatters: 'Quanto mais recente a conferência, mais confiáveis ficam as previsões de tempo restante.',
        howToRead: 'Verifique a data da última conferência e a diferença registrada.',
        whyEnableInSimples: 'Ative se você faz conferências frequentes e quer acompanhar a precisão de perto.',
      },
    },
    {
      id: 'diag_chat_consultant',
      group: 'Diagnóstico',
      title: 'Consultor do chat atual',
      shortDesc: 'Diagnóstico detalhado da saúde, eficiência e gargalos da conversa aberta.',
      hasCompact: false,
      defaultEnabledInSimples: false,
      defaultVariant: 'full',
      portalSource: { tab: 'diagnostico', selector: '[data-module-id="diag_chat_consultant"]' },
      guide: {
        what: 'Análise aprofundada do chat aberto, destacando pontos fortes e desperdícios.',
        purpose: 'Explica por que uma conversa está consumindo muito e sugere correções específicas.',
        whyItMatters: 'Ajuda a corrigir problemas na conversa antes que virem retrabalho caro.',
        howToRead: 'Leia o veredito principal no topo e depois os detalhes listados abaixo.',
        whyEnableInSimples: 'Vale ativar quando estiver depurando chats longos ou complexos.',
      },
    },
    {
      id: 'diag_quota_breakdown',
      group: 'Diagnóstico',
      title: 'Para onde foi sua cota e peso inicial',
      shortDesc: 'Decompõe o consumo por tipo de tarefa e mostra o peso fixo de início de chat.',
      hasCompact: false,
      defaultEnabledInSimples: false,
      defaultVariant: 'full',
      portalSource: { tab: 'diagnostico', selector: '[data-module-id="diag_quota_breakdown"]' },
      guide: {
        what: 'Raio-X que separa onde a sua cota foi gasta e quanto pesa o contexto fixo inicial.',
        purpose: 'Revela quais projetos, ferramentas ou regras estão puxando mais tokens.',
        whyItMatters: 'Permite cortar desperdícios silenciosos que se repetem em todo turno.',
        howToRead: 'Procure as maiores fatias da tabela e o peso do contexto inicial.',
        whyEnableInSimples: 'Ative se você quer investigar onde sua cota está indo sem sair do painel principal.',
      },
    },
    {
      id: 'diag_performance',
      group: 'Diagnóstico',
      title: 'Radar de desempenho e arquivos pesados',
      shortDesc: 'Aponta sinais de lentidão, loops de retrabalho e arquivos que inflaram o contexto.',
      hasCompact: false,
      defaultEnabledInSimples: false,
      defaultVariant: 'full',
      portalSource: { tab: 'diagnostico', selector: '[data-module-id="diag_performance"]' },
      guide: {
        what: 'Detector de gargalos que destaca arquivos grandes e ciclos repetitivos de erro.',
        purpose: 'Mostra quais arquivos ou padrões estão encarecendo suas sessões.',
        whyItMatters: 'Evita ler repetidamente arquivos gigantes que drenam a janela de contexto.',
        howToRead: 'Veja os alertas destacados e os arquivos no topo da lista de impacto.',
        whyEnableInSimples: 'Útil em projetos grandes onde poucos arquivos consomem boa parte do contexto.',
      },
    },
    {
      id: 'diag_habits',
      group: 'Diagnóstico',
      title: 'Ritmo, placar de recomendações e horários',
      shortDesc: 'Mostra horários de pico, taxa de adoção das dicas e ritmo das suas sessões.',
      hasCompact: false,
      defaultEnabledInSimples: false,
      defaultVariant: 'full',
      portalSource: { tab: 'diagnostico', selector: '[data-module-id="diag_habits"]' },
      guide: {
        what: 'Resumo dos seus hábitos de uso, horários mais ativos e impacto das recomendações seguidas.',
        purpose: 'Ajuda a enxergar quando você rende melhor e quanto economizou seguindo os avisos.',
        whyItMatters: 'Pequenos ajustes de hábito geram grande economia acumulada ao longo da semana.',
        howToRead: 'Observe o placar de economia e os horários com maior volume de trabalho.',
        whyEnableInSimples: 'Ative se você gosta de acompanhar evolução de hábitos no dia a dia.',
      },
    },
  ];

  const AJUSTES_MODULES = ['ajustes_general', 'ajustes_alerts', 'ajustes_ai_refiner'];

  const BLOCK_MAP = Object.create(null);
  for (let i = 0; i < BLOCKS.length; i += 1) {
    BLOCK_MAP[BLOCKS[i].id] = BLOCKS[i];
  }

  const PRESETS = {
    essencial: {
      id: 'essencial',
      label: 'Essencial (Padrão)',
      description: 'Os 4 blocos enxutos mais úteis para o dia a dia.',
      blocks: [
        { id: 'hoje_accounts_runway', enabled: true, variant: 'compact' },
        { id: 'hoje_chat_context', enabled: true, variant: 'compact' },
        { id: 'planejar_simulator', enabled: true, variant: 'compact' },
        { id: 'hoje_actions_now', enabled: true, variant: 'compact' },
      ],
    },
    planejamento: {
      id: 'planejamento',
      label: 'Foco em Planejamento',
      description: 'Simulador, mapa de eficiência e previsão de ciclos em destaque.',
      blocks: [
        { id: 'planejar_simulator', enabled: true, variant: 'compact' },
        { id: 'planejar_pareto', enabled: true, variant: 'full' },
        { id: 'planejar_cycles', enabled: true, variant: 'compact' },
        { id: 'hoje_accounts_runway', enabled: true, variant: 'compact' },
        { id: 'hoje_chat_context', enabled: true, variant: 'compact' },
      ],
    },
    contas_cota: {
      id: 'contas_cota',
      label: 'Foco em Cota & Contas',
      description: 'Acompanhamento de contas, KPIs gerais e linha do tempo de uso.',
      blocks: [
        { id: 'hoje_accounts_runway', enabled: true, variant: 'compact' },
        { id: 'hoje_kpis', enabled: true, variant: 'compact' },
        { id: 'contas_timeline', enabled: true, variant: 'full' },
        { id: 'planejar_cycles', enabled: true, variant: 'compact' },
        { id: 'hoje_chat_context', enabled: true, variant: 'compact' },
      ],
    },
  };

  function getBlock(id) {
    const key = String(id || '').trim();
    return key && BLOCK_MAP[key] ? BLOCK_MAP[key] : null;
  }

  function sanitizeVariant(meta, rawVariant) {
    if (!meta || !meta.hasCompact) return 'full';
    const v = String(rawVariant || '').trim().toLowerCase();
    if (v === 'compact' || v === 'full') return v;
    return meta.defaultVariant === 'compact' ? 'compact' : 'full';
  }

  function getDefaultBlocks() {
    return BLOCKS.map(function (b) {
      return {
        id: b.id,
        enabled: Boolean(b.defaultEnabledInSimples),
        variant: sanitizeVariant(b, b.defaultVariant),
      };
    });
  }

  function normalizeBlocks(rawBlocks) {
    const input = Array.isArray(rawBlocks) ? rawBlocks : [];
    const out = [];
    const seen = Object.create(null);

    for (let i = 0; i < input.length; i += 1) {
      const item = input[i];
      if (!item || typeof item !== 'object') continue;
      const id = String(item.id || '').trim();
      const meta = getBlock(id);
      if (!meta || seen[id]) continue;
      seen[id] = true;
      out.push({
        id: id,
        enabled: Boolean(item.enabled),
        variant: sanitizeVariant(meta, item.variant),
      });
    }

    for (let j = 0; j < BLOCKS.length; j += 1) {
      const b = BLOCKS[j];
      if (seen[b.id]) continue;
      seen[b.id] = true;
      out.push({
        id: b.id,
        enabled: Boolean(b.defaultEnabledInSimples),
        variant: sanitizeVariant(b, b.defaultVariant),
      });
    }

    return out;
  }

  function applyPreset(presetId) {
    const preset = PRESETS[String(presetId || '').trim()] || PRESETS.essencial;
    const enabledMap = Object.create(null);
    const out = [];

    for (let i = 0; i < preset.blocks.length; i += 1) {
      const item = preset.blocks[i];
      const meta = getBlock(item.id);
      if (!meta || enabledMap[meta.id]) continue;
      enabledMap[meta.id] = true;
      out.push({
        id: meta.id,
        enabled: Boolean(item.enabled),
        variant: sanitizeVariant(meta, item.variant),
      });
    }

    for (let j = 0; j < BLOCKS.length; j += 1) {
      const b = BLOCKS[j];
      if (enabledMap[b.id]) continue;
      out.push({
        id: b.id,
        enabled: false,
        variant: sanitizeVariant(b, b.defaultVariant),
      });
    }

    return out;
  }

  ns.modeCatalog = {
    GROUPS: GROUPS,
    BLOCKS: BLOCKS,
    AJUSTES_MODULES: AJUSTES_MODULES,
    PRESETS: PRESETS,
    getBlock: getBlock,
    getDefaultBlocks: getDefaultBlocks,
    normalizeBlocks: normalizeBlocks,
    applyPreset: applyPreset,
  };
})();
