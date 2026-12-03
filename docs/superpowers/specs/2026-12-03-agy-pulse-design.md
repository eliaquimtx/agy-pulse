# Design Doc — `agy-pulse`: Plugin Unificado de Telemetria, Contexto, Multi-Conta e Roteamento

> **Status:** Pronto para aprovação do usuário (revisado via *Builder Check*).  
> **Abordagem escolhida:** **Abordagem B** — Sidecar (`aux_pane` + API loopback) + Hooks (`<150 ms`) + Popup WebView2 flutuante (*always-on-top*) + MCP App (`global` na barra lateral esquerda) + Skill `model-cost-router` embarcada.  
> **Escopo do plano seguinte (`writing-plans`):** **Macro-Fase 1 + Macro-Fase 2 no mesmo plano**, estruturadas para execução em momentos distintos (Marco 1 funcional de ponta a ponta → coleta de ~25–30 tarefas reais → Marco 2 ativando o motor de recomendação adaptativo).

---

## 1. Intenção e Por Quê

Hoje a visibilidade de contexto, consumo de cota, troca entre contas e escolha de modelos no Google Antigravity está fragmentada:
1. O plugin `desktop-context` mostra o uso atual da janela no painel lateral direito, mas não acompanha histórico, não separa delta por tarefa, não estima custo/cota nem existe fora do sidepanel.
2. A skill `model-cost-router` (`~/.gemini/config/skills/model-cost-router/`) já define 4 Tiers funcionais (`T1–T4`), regras de cache/handoff e o protocolo de pesquisa de novos modelos (`refresh-models-protocol.md`), mas não consome a telemetria real do usuário.
3. Ao alternar manualmente entre **3 contas** quando uma cota esgota, hoje não há registro consolidado de quanto tempo ativo cada cota realmente sustenta, quantas horas efetivas de trabalho estão sendo entregues no agregado, nem uma linha do tempo unificada sem perder o histórico.

**Objetivo central:** unificar tudo no plugin **`agy-pulse`** em `C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse` (conectado via NTFS junction em `~/.gemini/config/plugins/agy-pulse`), entregando:
- **Visibilidade contínua fora do sidepanel** via **Popup WebView2 flutuante (*always-on-top*)** + **Visão do Chat Atual** (`aux_pane`) + **Visão Global de Todos os Chats** (`global` na barra lateral esquerda e acessível direto pelo Popup), tudo com identidade visual fluida baseada no **Laudei Design System**;
- **Contexto em 2 níveis exatos:** (a) chat inteiro até `/compact` (reaproveitando o parser MIT e a leitura local `GetAvailableModels` do `desktop-context`) e (b) delta entre mensagens por tarefa;
- **Telemetria priorizada (P0 / P1 / P2)** em SQLite WAL local sem salvar código-fonte nem texto bruto de prompts;
- **Rastreamento passivo multi-conta (3 contas)** com **Timeline contínua**, duração média real de cota por conta e total de horas efetivas de trabalho no agregado geral — sem resetar dados e 100% conforme os ToS;
- **Skill `model-cost-router` embarcada** + tabela estruturada `model-matrix.json` + sync opcional `pydantic/genai-prices` para nunca ficar órfão quando modelos como o `Gemini 4 Neon` forem deprecados;
- **Motor de recomendação (Macro-Fase 2)** baseado em *Discounted Thompson Sampling* desacoplado por `(task_archetype, tier, model_id)`.

---

## 2. Goals, Non-Goals e Anti-Goals

### Goals
- **Plugin único integrado (`agy-pulse`):** absorve `desktop-context`, `model-cost-router`, telemetria P0/P1/P2, timeline multi-conta e recomendação.
- **Visão Dual Completa:**
  - *Visão do Chat Atual:* contexto total até `/compact`, breakdown exato do `/context`, delta por tarefa, linha do tempo dos turnos, conta ativa e economia/cota da conversa.
  - *Visão Global de Todos os Chats:* agregado contínuo de todos os chats e das 3 contas, timeline de sessões/trocas/esgotamentos, horas efetivas trabalhadas, duração média de cota por conta, matriz *Arquétipo × Modelo/Tier*, contrafactual de economia, saúde da `model-matrix` + TTL/sunset e painel completo de configurações.
- **Configurabilidade total pela UI:** o usuário liga/desliga e configura livremente:
  - **Atalho global do Windows** para mostrar/esconder o Popup de qualquer tela (liga/desliga + combinação editável);
  - **Auto-launch do Popup** ao iniciar o Antigravity (liga/desliga);
  - **Rodapé inline no chat** via `metadata.user_markdown` (`0 tokens`): `off` | `alerts_only` | `always`;
  - **Perfil do motor de recomendação** (`λ`: *Econômico*, *Equilibrado*, *Qualidade Máxima*) e **baseline contrafactual**;
  - **Gestão das contas** (apelidos/cores das 3 contas, ex.: `Conta 1`, `Conta 2`, `Conta 3`).
- **UI moderna e fluida no Laudei Design System:** glassmorphism sobre radial-gradient, paleta Teal/Slate/Gold em Light e Dark mode sincronizados com o tema do host, *Gradient Text*, *Atomic Roundness* e micro-animações funcionais.
- **Conformidade estrita com os ToS do Antigravity:** apenas leitura local, hooks oficiais, MCP Apps (SEP-1865), sidecar oficial (`GetAvailableModels` somente leitura herdado do `desktop-context`) e `statusLine` oficial do CLI `agy`.

### Non-Goals
- **Zero automação ou manipulação de autenticação:** o plugin **nunca** extrai tokens OAuth, nunca faz proxy de inferência, nunca faz rotação automática de contas e nunca chama endpoints internos de cota (`GetUserStatus`). O rastreamento multi-conta é estritamente um **diário/cronômetro passivo local** acionado pelo usuário (ou conciliado pelo campo oficial `email` do `statusLine` do `agy` CLI).
- Não enviar dados para a nuvem (100% local).
- Não trocar automaticamente o modelo selecionado na UI do Antigravity (apenas recomenda e gera handoff).
- Não suportar macOS/Linux no Popup WebView2/hotkey da Fase 1 (alvo primário: Windows 11).

### Anti-Goals
- **Hooks lentos:** hooks rodam sincronamente e bloqueiam o loop do agente; qualquer hook > **150 ms** é inaceitável.
- **Consumo oculto de contexto:** ferramentas exclusivas de UI usam `visibility: ["app"]`; o rodapé inline usa `metadata.user_markdown` com `systemMessage: ""` (**0 tokens** enviados ao modelo).
- **Dupla contagem de subagentes ou pulo do Popup para subagente:** o sistema deve deduplicar transcripts filhos de `invoke_subagent` e impedir que o fallback de "conversa mais recente" do Popup pule para subagentes em background.
- **Vazamento de código/segredos no banco:** nenhum texto bruto de prompt, código ou saída de terminal é salvo no SQLite.
- **Duplicação de painéis laterais:** apenas 1 componente pode registrar `aux_pane`.

---

## 3. Restrições Técnicas e Contratos Verificados

- **Ambiente local verificado:** Windows 11, Python `3.12.10` no `PATH`, Node `v24.13.0` + Node embarcado do Antigravity.
- **Empacotamento de dependências *(decisão do autor)*:**
  - `core/` e `hooks/collect.py` usam **100% Python stdlib** (`sqlite3`, `json`, `pathlib`, `urllib`) executando direto no Python `3.12` do sistema → cold-start ultrarrápido garantido (`< 30 ms` em `PreInvocation`, `< 80 ms` em `PostInvocation`, `< 120 ms` em `Stop`).
  - Dependências externas com versão travada (`pywebview` para WebView2 e `mcp` SDK para o servidor MCP) ficam isoladas em um **`.venv` local dentro da pasta do plugin** (criado pelo script de instalação `scripts/install.ps1`, sem poluir o Python global). Caso `.venv`/`pywebview` falhe, o launcher faz fallback gracioso para `msedge --app=http://127.0.0.1:<port>/hud`.
- **Caminho canônico único do SQLite *(decisão do autor)*:**
  - Como Hooks/MCP recebem `PLUGIN_DATA`, Sidecars recebem `ANTIGRAVITY_EXECUTABLE_DATA_DIR` e o `agy` CLI roda fora do plugin, **todos os 4 processos** usam o mesmo caminho canônico determinístico:
    `~/.gemini/antigravity/plugin_data/agy-pulse/telemetry.db` (sobrescrevível via env var `AGY_PULSE_DB` para testes).
  - SQLite configurado com `PRAGMA journal_mode=WAL; PRAGMA busy_timeout=3000; PRAGMA synchronous=NORMAL;`.
- **Contratos exatos do Antigravity (verificados nas docs locais):**
  - **Hooks (`hooks.json`):** eventos `SessionStart`, `PreInvocation`, `PostInvocation`, `Stop`. `stdin` em camelCase (`conversationId`, `workspacePaths`, `transcriptPath`, `artifactDirectoryPath`, `modelName`, `lastUserInput`, `hookEventName`, `cwd`, `invocationNum`, `initialNumSteps`, `terminationReason`, `fullyIdle`). Para rodapé inline sem gastar tokens:
    `{"injectSteps": [{"systemMessage": {"systemMessage": "", "metadata": {"user_markdown": "..."}}}]}`.
  - **`transcript.jsonl`:** cada linha `PLANNER_RESPONSE` expõe exatamente `model` (ex.: `gemini-4-neon-high`, contendo modelo + *effort*), `input_tokens`, `cache_read_tokens`, `output_tokens`, `created_at` e `tool_calls`. Chamadas `invoke_subagent` gravam o `conversationId` filho e `logAbsoluteUri` no step de resultado, permitindo somar o custo do subagente na tarefa-mãe e marcar o filho como `is_subagent = 1` (evitando dupla contagem e impedindo o Popup de trocar para o subagente).
  - **Propriedade única das superfícies de UI *(decisão do autor)*:**
    - **Sidecar (`sidecars/hud/`)** é o **único dono de `aux_pane`** (`SIDECAR_UI_ENTRYPOINT_AUX_PANE`) — porque recebe live `conversationId` e `workspace` do bridge do Antigravity — e também hospeda o servidor HTTP loopback (`127.0.0.1`, porta efêmera publicada em `runtime_state.json`) que alimenta o **Popup WebView2** e recebe ações de UI.
    - **MCP App (`mcp/`)** é o **único dono de `global`** (`com.google.antigravity/ui.entrypoints: [{"type": "global", "title": "Agy Pulse"}]`) — **sem** registrar `aux_pane` duplicado — além de expor tools para o agente (`agy-pulse_get_usage_summary`, `agy-pulse_audit_session`, `agy-pulse_get_recommendation`, `agy-pulse_sync_catalog`) e tools `visibility: ["app"]` para o Dashboard Global.
    - **Limitação da superfície `global` resolvida:** na view `global` do MCP App não existe conversa vinculada (`app.sendMessage` fica ausente). Por isso, o botão **"Pesquisar modelos novos (`--refresh-models`)"** no Dashboard Global chama uma app-only tool que dispara `ConversationService/CreateConversation` (API oficial documentada em `conversations/SKILL.md`) para abrir uma conversa limpa já com o prompt de recalibração (com fallback de copiar prompt pronto caso o endpoint esteja indisponível).
- **Instalação e migração segura:**
  - Código-fonte em `C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse` (repo Git) + `scripts/install.ps1` criando NTFS directory junction (`New-Item -ItemType Junction`, sem exigir privilégios de administrador no Windows) em `~/.gemini/config/plugins/agy-pulse`.
  - Nunca editar `~/.gemini/config/config.json` manualmente; após validar o `agy-pulse`, guiar o usuário via link `customization://desktop-context` para desativar o antigo `desktop-context` e só arquivar `~/.gemini/config/skills/model-cost-router/` após confirmação explícita.

---

## 4. Abordagens Consideradas

| Abordagem | Resumo | Trade-offs | Decisão |
| :--- | :--- | :--- | :---: |
| **A — Sidecar Único + Popup `tkinter`** | 1 backend, popup em `tkinter` (zero deps), painel no `aux_pane`. | Menor complexidade, mas popup visualmente limitado e sem tela `global` na barra esquerda. | Descartada |
| **B — Sidecar + MCP App (`global`) + Popup WebView2** | Sidecar (`aux_pane` + loopback HTTP + parser `desktop-context`) + Popup WebView2 (`pywebview`) com UI Laudei + MCP App (`global` na barra esquerda) + Hooks stdlib + `model-cost-router` embarcada. | Visual moderno e unificado no Popup, `aux_pane` e `global`; exige `.venv` local para `pywebview`/`mcp` e coordenação limpa via SQLite WAL canônico. | **Escolhida pelo usuário** |
| **C — 100% Nativo (sem popup do SO)** | Apenas rodapé inline + MCP App (`aux_pane` + `global`). | Zero janela externa, mas não entrega visibilidade contínua fora do sidepanel. | Descartada |

---

## 5. Arquitetura e Módulos

```mermaid
flowchart TB
    subgraph AGY["Google Antigravity Runtime"]
        HK["hooks.json (SessionStart, Pre/PostInvocation, Stop)"]
        TR["transcript.jsonl (pai + subagentes)"]
        CDB["conversations/id.db (read-only)"]
        LS["LS Local: GetAvailableModels + ConversationService"]
        CLI["Opcional: agy CLI statusLine"]
    end

    subgraph DATA["~/.gemini/antigravity/plugin_data/agy-pulse/"]
        DB[("telemetry.db (SQLite WAL)")]
        CFG["settings.json (preferências UI, contas, hotkeys)"]
        RT["runtime_state.json (PID + porta 127.0.0.1)"]
    end

    subgraph SC["Sidecar (sidecars/hud/)"]
        NODE["main.mjs (AUX_PANE + HTTP API loopback)"]
        CTX["context_report.py (MIT port /context)"]
        POP["hud_popup.py (pywebview WebView2 + Win32 Hotkey opcional)"]
    end

    subgraph MCP["MCP Server + MCP App (mcp/)"]
        SRV["server.py (tools agente + app-only tools)"]
        GLOB["dashboard.html (global sidebar, Laudei DS)"]
    end

    subgraph SK["Skill Embarcada"]
        MCR["skills/model-cost-router/ (SKILL + model-matrix.md/.json + refresh protocol)"]
    end

    HK -->|"tail incremental (<120ms)"| TR
    HK -->|"grava P0/P1/P2"| DB
    HK -.->|"configurável: user_markdown (0 tok)"| AGY
    CLI -->|"quota real + email label"| DB
    NODE --> CTX --> CDB
    NODE -->|"maxTokens / displayName"| LS
    NODE <--> DB
    NODE <--> CFG
    NODE -->|"serve /hud, /aux, /global + /api/*"| POP
    SRV <--> DB
    SRV <--> CFG
    SRV -->|"CreateConversation (--refresh-models)"| LS
    SRV -->|"ui://agy-pulse/dashboard.html"| GLOB
    MCR <-->|"fonte de verdade Tiers/preços"| DB
```

### 5.1 Estrutura de Diretórios

```text
C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse\
├── plugin.json
├── README.md
├── hooks.json
├── mcp_config.json
├── requirements.txt              # Versões exatas travadas: pywebview==..., mcp==...
├── assets/
│   └── logo.svg
├── scripts/
│   ├── install.ps1               # Cria .venv local + NTFS junction em ~/.gemini/config/plugins/agy-pulse
│   └── uninstall.ps1             # Remove junction mantendo dados em plugin_data/
├── core/                         # 100% Python stdlib (zero deps externas)
│   ├── paths.py                  # Caminho canônico telemetry.db, settings.json, runtime_state.json
│   ├── settings.py               # Leitura/escrita atômica de settings.json (hotkeys, inline mode, contas, λ)
│   ├── db.py                     # Schema SQLite WAL, migrações numeradas e rollup 90d (Fase 2)
│   ├── pricing.py                # Lê model-matrix.json + fallback model-matrix.md + sync genai-prices
│   ├── transcript.py             # Leitor incremental de transcript.jsonl + classificação P0/P1/P2 + subagentes
│   ├── counterfactual.py         # Economia/gasto extra vs. baseline configurável
│   ├── quota.py                  # Calibração 5h/semanal por pool + duração média de cota
│   ├── accounts.py               # Timeline multi-conta, eventos de troca/esgotamento, horas ativas (idle cutoff)
│   └── bandit.py                 # [Macro-Fase 2] Discounted Thompson Sampling + cold-start por Tier
├── hooks/
│   └── collect.py                # Entrypoint CLI (<120ms) para SessionStart / PreInvocation / PostInvocation / Stop
├── sidecars/
│   └── hud/
│       ├── sidecar.json          # Registra SIDECAR_UI_ENTRYPOINT_AUX_PANE
│       ├── main.mjs              # SidecarApp + servidor HTTP loopback + GetAvailableModels + gerenciador Popup
│       ├── context_report.py     # Adaptado (MIT) de desktop-context
│       └── hud_popup.py          # Janela WebView2 always-on-top + listener Win32 RegisterHotKey opcional
├── ui/                           # Frontend compartilhado (Laudei Design System — Light & Dark)
│   ├── tokens.css                # Tokens Laudei (#2A9D8F / #34d1bf, #C59D5F / #d4ad6f, glass-card, hover-glow)
│   ├── hud.html                  # Popup flutuante (Pílula compacta <-> Expandido Chat + aba Global + Config)
│   ├── aux.html                  # Visão do Chat Atual no AUX_PANE
│   └── dashboard.html            # MCP App single-file para a barra lateral esquerda (global)
├── mcp/
│   └── server.py                 # MCP Server (stdio) + recurso ui://agy-pulse/dashboard.html
├── bridge/
│   └── cli_statusline.py         # Script opcional para ~/.gemini/antigravity-cli/settings.json
├── skills/
│   └── model-cost-router/        # Skill absorvida (SKILL.md + references/model-matrix.md + model-matrix.json + refresh-models-protocol.md + heavy-modes-playbook.md)
└── tests/
```

---

### 5.2 Telemetria Priorizada (P0 / P1 / P2) e Schema SQLite

Sem armazenar texto bruto de prompts, código ou saídas de terminal:

- **P0 (Motor de decisão e custo):** `conversation_id`, `task_seq`, `account_id`, `started_at`, `ended_at`, `duration_sec`, `model_id`, `model_family`, `effort`, `tier` (`T1–T4`), `input_tokens`, `cache_read_tokens`, `output_tokens` (incl. *thinking*), `cache_hit_ratio`, `cache_miss_events`, `context_before_tokens`, `context_after_tokens`, `context_delta_tokens`, `task_archetype` (`research`/`plan`/`code_edit`/`debug`/`review`/`refactor`/`ops`/`chat`), `inference_calls`, `tool_calls`, `tool_error_count`, `inference_to_tool_ratio`, `usd_equivalent`, `quota_pct_delta`, `quota_source`.
- **P1 (Contexto, retries e economia):** `compaction_epoch`, `context_growth_per_turn`, `subagent_count`, `subagent_usd_equivalent`, `user_correction_flag`, `top_heavy_tools_json`, `baseline_model_id`, `savings_usd_vs_baseline`.
- **P2 (Auditoria profunda, extensível via `extra_json`):** `step_latencies_ms_json`, `category_tokens_json` (breakdown `/context`), `project_name`, `model_matrix_version`.

**Tabelas no `telemetry.db`:**
1. `sessions` — uma linha por conversa (`conversation_id`, `is_subagent`, `parent_conversation_id`, `account_id`, `project_name`, `compaction_count`, `peak_context_tokens`, `transcript_offset`, `last_active_at`).
2. `tasks` — uma linha por tarefa do usuário (`USER_INPUT → Stop`) com todos os campos P0/P1/P2.
3. `steps_rollup` — delta por invocação (`PostInvocation`), para gráfico de evolução de contexto turno a turno e detecção de saltos / `cache_miss`.
4. `accounts` — cadastro local das 3 contas (`id`, `label`, `color_token`, `plan_tier`, `is_active`, `created_at`) — **apenas rótulos locais, nunca credenciais**.
5. `account_events` — eventos da timeline (`ts`, `account_id`, `event_type`: `switch` | `quota_exhausted_5h` | `quota_exhausted_weekly` | `quota_refreshed`, `pool`: `gemini` | `claude_gpt`, `note`).
6. `quota_snapshots` — medições reais ou calibradas (`ts`, `account_id`, `pool`, `window_type`: `5h` | `weekly`, `remaining_fraction`, `reset_time`, `source`: `cli_statusline` | `manual_calibration`).
7. `model_catalog` — espelho operacional de `model-matrix.json` + `GetAvailableModels` + sync opcional `pydantic/genai-prices`.
8. `bandit_state` *(Macro-Fase 2)* — estado bayesiano EWMA por `(task_archetype, context_bucket, tier, model_id)`.
9. `monthly_rollups` *(Macro-Fase 2)* — retenção permanente após agregação de eventos > 90 dias.

---

### 5.3 Rastreamento Passivo Multi-Conta, Timeline e Horas de Trabalho

- **Como funciona sem violar ToS:**
  - Você cadastra suas 3 contas com apelidos e cores próprias (ex.: `Conta 1 [Teal]`, `Conta 2 [Gold]`, `Conta 3 [Blue]`).
  - Toda tarefa gravada pelos hooks herda automaticamente a `account_id` marcada como ativa em `settings.json` / `accounts` (e, quando o `agy` CLI estiver em uso, o `cli_statusline.py` reconcilia automaticamente via hash/mapeamento local do campo oficial `email`).
  - **Troca com 1 clique (sem resetar nada):** no Popup ou no Dashboard Global, ao trocar de conta no Antigravity, você clica na conta nova (ou em **"Cota acabou → Trocar conta"**, escolhendo se bateu limite de `5h` ou `semanal`). Isso grava um marco exato em `account_events` e continua acumulando tudo no **agregado geral**.
- **Métricas calculadas automaticamente (`core/accounts.py`):**
  - **Timeline contínua:** faixa cronológica mostrando blocos de atividade por conta, marcadores exatos de troca e de esgotamento de cota, zoom por dia / semana / 30 dias.
  - **Horas efetivas de trabalho *(decisão do autor — idle cutoff de 10 min)*:** soma os intervalos entre início e fim das tarefas agrupando sessões com lacunas `<= 10 min` (pausas longas de almoço/reunião não inflam o relógio), exibindo horas trabalhadas **por conta** e no **agregado geral**.
  - **Duração média real de cada cota:** mede quanto tempo de trabalho ativo (e quantas tarefas / USD eq.) cada conta sustentou entre o início de uma janela de 5h (ou semanal) e o marcador `quota_exhausted_*`, gerando a média real por conta e a **autonomia combinada das 3 contas** em horas de trabalho.

---

### 5.4 Integração com `model-cost-router` e Blindagem de Modelos

- **Formato híbrido da matriz *(decisão do autor)*:**
  - `skills/model-cost-router/references/model-matrix.md` continua sendo a referência legível para humanos/agente.
  - Adiciona-se um arquivo companheiro estruturado **`references/model-matrix.json`** (mantido sincronizado pelo `refresh-models-protocol.md`) mapeando `model_id` brutos do `transcript.jsonl` → `{ tier, model_family, effort, pricing_per_1m, context_window, status, pareto_dominated, last_verified }`. Isso elimina parsing frágil de Markdown em português.
- **Resolução de catálogo em 3 camadas (do mais específico ao fallback):**
  1. `model-matrix.json` (Tiers, preços vigentes, Pareto-dominados, sunset);
  2. `GetAvailableModels` local (herdado do `desktop-context`, atualiza `maxTokens` e `displayName` ao vivo para modelos recém-lançados no app);
  3. Sync sob demanda de `pydantic/genai-prices` (`data_slim.json`) para preços de modelos novos ainda não catalogados na matriz.
- **Alarme de obsolescência:** quando `last_verified` passar de `30 dias` ou um modelo ativo estiver em *sunset*/*Pareto-dominado*, o Popup e o Dashboard exibem um badge Gold/Warning com botão **"Atualizar Matriz (`--refresh-models`)"**, que dispara uma nova conversa executando o protocolo de 4 eixos do `refresh-models-protocol.md`.

---

### 5.5 Design System da UI — Inspirado no Laudei

Toda a interface (`ui/tokens.css`, Popup WebView2, `aux_pane` e Dashboard `global`) segue os 4 pilares do **Laudei Design System** ([UI_PRINCIPLES.md](file:///D:/Biblioteca/OneDrive/Documentos/Sinapses/Laudei/laudei/.gsd/UI_PRINCIPLES.md) e [globals.css](file:///D:/Biblioteca/OneDrive/Documentos/Sinapses/Laudei/laudei/app/globals.css)):

- **Sincronia automática Light/Dark:** acompanha o tema do Antigravity (`data-theme="dark"` / `light`) com os tokens exatos do Laudei:
  - **Light:** fundo `#fcfcfc`, texto `#1a2c38`, primária Teal `#2A9D8F`, secundária Slate `#2d3e47`, destaque Gold `#C59D5F`, cards `#f0f0f0`/`#ffffff`, status `#10B981` / `#F59E0B` / `#E63946` / `#3B82F6`.
  - **Dark:** fundo `#0f1419`, texto `#e8ecef`, primária Teal luminosa `#34d1bf`, secundária `#94a3b4`, destaque Gold `#d4ad6f`, cards `#1a2332`, popover `#1e2a3a`, status `#34d399` / `#fbbf24` / `#f87171` / `#60a5fa`, texto escuro `#0f1419` sobre badges coloridos (regra absoluta: nunca hardcodar branco sobre cor).
- **Glassmorphism sobre Radial Gradient:** fundo com `radial-gradient(ellipse at top right, color-mix(in srgb, var(--primary) 7%, transparent), var(--background) 60%)` + superfícies `.glass-card` (com `backdrop-filter: blur(12px)`, borda luminosa sutil e `.hover-glow` em dark mode).
- **Gradient Identity & Tipografia:** fonte `Inter` (fallback system-ui), números sempre em `font-variant-numeric: tabular-nums`, títulos `font-black` com a palavra-chave final em gradiente (`primary → secondary` no light; `primary → accent` Gold no dark), labels meta em `10px font-black uppercase tracking-widest`.
- **Atomic Roundness & Fluidez:** `8–12px` para badges/chips de conta e modelo, `16px` para botões/inputs, `20–28px` para cards e container do Popup; transições suaves (`180–240ms cubic-bezier`) ao expandir/recolher o Popup ou alternar abas **Chat Atual ↔ Global ↔ Config**.

#### Mapa das Superfícies de UI
1. **Popup WebView2 Flutuante (`hud_popup.py` + `ui/hud.html`):**
   - *Always-on-top*, sem chrome pesado, arrastável, salva posição/modo em `settings.json`.
   - **Modo Pílula (~360×54 px):** badge da conta ativa + modelo atual + barra fina de contexto (`chat / 256k budget`) + delta da última tarefa + semáforo (Verde/Amarelo/Vermelho) + botão expandir.
   - **Modo Expandido (~420×560 px) com 3 abas rápidas:**
     - **Chat:** contexto total até `/compact`, grid proporcional + categorias, última tarefa (tokens/cache/tempo/economia), botão rápido de troca/esgotamento de conta;
     - **Global:** resumo agregado de todos os chats e das 3 contas, mini-timeline multi-conta, horas trabalhadas hoje/semana, duração média de cota e recomendação ativa;
     - **Config:** todos os toggles (atalho global do Windows + campo de tecla, auto-launch do Popup, modo do rodapé inline `off`/`alerts_only`/`always`, gestão das 3 contas, calibração rápida de cota, perfil `λ` e baseline).
2. **Painel Lateral (`aux_pane` — `ui/aux.html`):** visão completa da conversa aberta (contexto detalhado do `context_report.py` + tabela de tarefas/turnos + arquivos pesados + botão "Abrir/Fixar Popup").
3. **Dashboard Global (`global` na barra lateral esquerda — `ui/dashboard.html` via MCP App):** tela ampla com:
   - KPIs agregados de todos os chats (horas trabalhadas, economia acumulada vs. baseline, *cache hit* médio, acerto de 1ª);
   - **Timeline Multi-Conta interativa** (blocos coloridos por conta, marcos de troca/esgotamento, estatística de duração média por cota);
   - Matriz **Arquétipo de Tarefa × Modelo/Tier** (custo, duração, retries);
   - Painel **Matriz de Modelos** (`T1–T4`, TTL 30d, sunset + botão `--refresh-models`);
   - Painel **Recomendações (Macro-Fase 2)** + **Configurações completas**.

---

## 6. Fases no Mesmo Plano (Execução em Momentos Diferentes)

- **Macro-Fase 1 — Plugin Unificado Completo (executada imediatamente após aprovação do plano):**
  - Fundação `core/` (SQLite WAL canônico, `settings.py`, `pricing.py` com `model-matrix.json`, `transcript.py` com P0/P1/P2 + subagentes, `counterfactual.py`, `quota.py`, `accounts.py`).
  - Hooks `<120 ms` (`hooks/collect.py` + `hooks.json` + rodapé inline configurável).
  - Sidecar (`main.mjs` + `context_report.py` MIT + `GetAvailableModels` + HTTP API loopback).
  - Popup WebView2 (`hud_popup.py` + Win32 `RegisterHotKey` configurável + fallback `msedge --app`) com Laudei Design System (`Chat` + `Global` + `Config`).
  - MCP Server + MCP App `global` (`mcp/server.py` + `dashboard.html` com Timeline multi-conta, horas trabalhadas, calibração de cota, `--refresh-models`).
  - Skill `model-cost-router` embarcada + atualização de `refresh-models-protocol.md` para sincronizar `model-matrix.json`.
  - Ponte opcional `bridge/cli_statusline.py` + `scripts/install.ps1` (`.venv` + NTFS junction) + guia de desativação segura de `desktop-context` e `model-cost-router` soltos.
- **Pausa Operacional (Coleta Real):** uso normal do plugin no dia a dia até acumular **~25–30 tarefas reais** e os primeiros ciclos das 3 contas.
- **Macro-Fase 2 — Motor Adaptativo & Manutenção de Longo Prazo (no mesmo plano, executada depois):**
  - `core/bandit.py` (*Discounted Thompson Sampling* com EWMA `γ = 0.95`, perfis `λ`, *cold-start* por Tier para novos modelos).
  - Exposição das recomendações com evidência no Popup, `aux_pane`, Dashboard Global e tool `agy-pulse_get_recommendation`.
  - Sync sob demanda de `pydantic/genai-prices` (`data_slim.json`) com diff revisável.
  - Job leve de rollup automático para `monthly_rollups` de eventos > 90 dias.

---

## 7. Decisões Deixadas ao Construtor (*Left to the Builder*)

- Implementação dos micro-gráficos SVG puros (timeline, sparkline de contexto, barras de categorias) dentro dos HTMLs single-file sem violar CSP `default-src 'none'`.
- Estrutura interna exata das migrations SQL numeradas (`v1`, `v2`...) e geração de fixtures sintéticas de `transcript.jsonl` e `conversations/<id>.db` para a suíte de testes (`pytest`/`unittest` + testes Node).
- Detalhes de debounce do watcher de arquivo/WAL e reconciliação de janela WebView2 quando há múltiplos monitores.
