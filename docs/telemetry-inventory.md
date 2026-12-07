# Levantamento Completo — Telemetria, Recomendações, Predições e Bugs (`agy-pulse`)

> [!NOTE]
> **Escopo:** Inventário vivo de `C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse` (branch `feat/agy-pulse-phase3`, base `bcdf99e`, atualizado após remediação integral dos 41 itens na **Parte 5** e Revisão Final).

## Visão Geral da Arquitetura

```mermaid
flowchart LR
    subgraph Collect["1. Fontes de Coleta"]
        H["Hooks (Pre / Post / Stop)"]
        TR["transcript.jsonl"]
        LS["Antigravity LS HTTP (chat_meta / catalog)"]
        PB["conversations/*.db (context_report.py)"]
        CLI["CLI Statusline (bridge/cli_statusline.py)"]
        GP["genai-prices (sync catálogo)"]
    end

    subgraph Store["2. Persistência Local"]
        DB[("SQLite WAL: telemetry.db (15 tabelas)")]
        JS["JSONs: settings, live_advisory, notification_state, runtime_state"]
    end

    subgraph Brain["3. Motores de Inteligência"]
        Q["Cotas & Concorrência (quota.py / accounts.py)"]
        T["Taxonomia & Intenção (taxonomy.py / intent.py)"]
        B["Bandit & HierTS + BwK (bandit.py)"]
        P["Preditor & Simulador (predictor.py / llm_refiner.py)"]
        I["Insights & Alertas (insights.py / notifications.py)"]
    end

    subgraph Surfaces["4. Superfícies & Exposição"]
        MCP["MCP Server (31 tools + Dashboard HTML)"]
        SID["Sidecar HTTP/SSE (Side Panel + HUD Popup)"]
        CHAT["Chat Inline (PreInvocation + Stop Footer)"]
    end

    H --> DB
    H --> JS
    TR --> DB
    LS --> DB
    PB --> SID
    CLI --> DB
    GP --> JS

    DB --> Q & T & B & P & I
    JS --> Q & T & B & P & I

    Q & T & B & P & I --> MCP & SID
    T & Q --> CHAT
```

### Resumo Quantitativo do Inventário

| Dimensão | Quantidade | Principais Módulos |
| :--- | :---: | :--- |
| Hooks registrados | 3 (`PreInvocation`, `PostInvocation`, `Stop`) | [hooks.json](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/hooks.json), [collect.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/hooks/collect.py) |
| Tabelas SQLite | 15 tabelas + 15 índices (0 views) | [db.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/db.py) |
| Taxonomia & Intenção | 8 categorias canônicas (L1/L2) · 8 arquétipos (L3) | [taxonomy.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/taxonomy.py), [intent.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/intent.py) |
| Motores de Recomendação | 6 camadas (Bandit L3, HierTS L1/L2/L3 + BwK, Live/Step Advisory, Insights, LLM Refiner, Skill `model-cost-router`) | [bandit.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/bandit.py), [insights.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/insights.py) |
| Motores de Predição | 7 famílias (Simulador Single/Batch/Concurrency, Runway 5h/Semanal, Surplus/Spillover, Compactação, Rework Loop, Plan Burndown, Project Profiles + Auto-Validação) | [predictor.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/predictor.py) |
| Alertas / Notificações | 13 tipos (9 reativos + 4 preditivos) | [notifications.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/notifications.py) |
| Tools MCP & Rotas Sidecar | 31 tools MCP (8 públicas + 23 `app_*`) · 27+ rotas HTTP/SSE | [server.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/mcp/server.py), [main.mjs](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/sidecars/hud/main.mjs) |
| Bugs concretos identificados | **41 bugs/inconsistências verificados e resolvidos** (ver Parte 5) | Backend, Sidecar e UI |

---

# Parte 1 — Levantamento Completo de Telemetria

## 1.1 Fontes de Coleta

### A. Hooks do Antigravity ([hooks.json](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/hooks.json) → [collect.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/hooks/collect.py))
Todos os 3 hooks ativos (`PreInvocation`, `PostInvocation`, `Stop`; `SessionStart` ocioso removido em `ecc8c79`) executam `python ./hooks/collect.py` com timeout de 5s (modo fail-safe: qualquer exceção retorna `{}` sem travar o agente). Campos comuns lidos do `stdin`: `hookEventName`, `conversationId`, `transcriptPath`, `cwd` (`project_name = Path(cwd).name`).

| Hook | O que coleta / executa | Persistência / Saída |
| :--- | :--- | :--- |
| **`PreInvocation`** | Checa schema de forma leve (<1ms); lê `lastUserInput` e `modelName`; obtém contexto atual (`tasks.context_after_tokens` ou `sessions.peak_context_tokens`); roda `intent.evaluate_live_advisory(...)` e `predictor.record_pre_invocation_prediction(...)` (Camada A local, sem rede). | Grava `live_advisory.json` e insere run em `prediction_runs`. Se `should_notify=True`, injeta dica via `systemMessage.metadata.user_markdown`. |
| **`PostInvocation`** | Exige `transcriptPath`. Executa `transcript.ingest_delta(..., finalize_task=False)` (leitura incremental por offset em bytes) + `intent.evaluate_step_advisory(...)`. | Atualiza `sessions`, `tasks`, `steps_rollup`, `checklist_steps` e `live_advisory.json`. |
| **`Stop`** | Executa `transcript.ingest_delta(..., finalize_task=True)`; `evaluate_step_advisory`; reconcilia `prediction_runs` via `reconcile_prediction_run`; busca título via `ConversationService` (timeout 80ms) e `repo_name` via `.git` ou transcript; detecta erro de cota 0% (`detect_quota_error_from_stop`); gera inline footer conforme `inlineFooterMode`. | Atualiza `tasks.ended_at`, `prediction_runs`, `sessions.{chat_title,repo_name}`, `account_events`/`quota_snapshots` (se 429/0%). Injeta footer no chat se aplicável. |

### B. Coleta Passiva & Fontes Auxiliares
1. **Transcript JSONL** ([transcript.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/transcript.py)): lê incrementalmente `<brain_dir>/<conversation_id>/.system_generated/logs/transcript.jsonl` usando `sessions.transcript_offset`. Consome `USER_INPUT`, `SYSTEM_MESSAGE`, `PLANNER_RESPONSE`, `TOOL_RESULT`/`TOOL_RESPONSE`/`COMMAND_RESULT`.
2. **Antigravity Language Server HTTP** ([chat_meta.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/chat_meta.py) e [main.mjs](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/sidecars/hud/main.mjs)):
   - `POST /product.v1.ConversationService/{GetConversation,ListConversations}` → extrai `annotations.title` ou primeira linha de `state.summary` (<=140 chars).
   - `GetAvailableModels` (TTL 10 min no sidecar) → grava `maxTokens` e `displayName` em `model-catalog.json` (nunca chama `GetUserStatus`).
3. **Filesystem / Git Worktrees** ([chat_meta.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/chat_meta.py)): sobe até 10 diretórios buscando `.git` (pasta ou arquivo `gitdir:` de worktree) para resolver `repo_name`, com fallback por regex de caminhos no transcript.
4. **Protobuf de Conversa** ([context_report.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/sidecars/hud/context_report.py)): decodifica diretamente `~/.gemini/antigravity/conversations/<uuid>.db` (`steps` + `gen_metadata`) e reidrata steps `GENERIC`, extraindo breakdown real de **14 categorias de contexto**, 5 `grid_segments`, checkpoints, arquivos de knowledge/artifacts/skills/system (`.gemini`, `.agents`, `_agents`). Invocado por `/api/chat` com cache por `mtimeMs:size`.
5. **CLI Statusline** ([cli_statusline.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/bridge/cli_statusline.py)): lê JSON via `stdin` (`email`, `quota`, `model`, `context_window`, `cost`), mapeia `sha256(email)[:12]` via `cliEmailAccountMap`, grava snapshots em `quota_snapshots` (`source="cli_statusline"`) e imprime linha compacta no `stdout`.
6. **Catálogo de Preços** ([pricing.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/pricing.py)): lê [model-matrix.json](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/skills/model-cost-router/references/model-matrix.json) e opcionalmente faz diff não-destrutivo contra `pydantic/genai-prices` (`data_slim.json`).

---

## 1.2 Schema Completo de Persistência ([db.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/db.py))

Banco SQLite em `%USERPROFILE%\.gemini\antigravity\plugin_data\agy-pulse\telemetry.db` (`WAL`, `busy_timeout=3000`, `synchronous=NORMAL`, `foreign_keys=ON`). Arquivos irmãos no mesmo diretório: `settings.json`, `live_advisory.json`, `notification_state.json`, `runtime_state.json`, `model-catalog.json`.

| # | Tabela | Chave / Índices | Campos de Telemetria Armazenados |
| :-: | :--- | :--- | :--- |
| 1 | `schema_migrations` | PK `version` | `version` (`1`), `applied_at`. |
| 2 | `accounts` | PK `id` | `id` (`acc-1..3` default), `label`, `color_token`, `plan_tier` (`pro`), `is_active`, `created_at`. |
| 3 | `sessions` | PK `conversation_id` | `is_subagent`, `parent_conversation_id`, `account_id`, `project_name`, `chat_title`, `repo_name`, `compaction_count`, `peak_context_tokens`, `transcript_offset`, `last_active_at`. |
| 4 | `tasks` | PK `id`; `UNIQUE(conversation_id, task_seq)`; 4 índices (`conv_seq`, `conv_root`, `account_started`, `exec_mode`) | **Vínculo:** `conversation_id`, `task_seq`, `root_task_seq`, `account_id`, `project_name`, `prompt_preview` (sanitizado <=280 chars), `checklist_step_id`, `checklist_step_title`. **Tempo:** `started_at`, `ended_at`, `duration_sec`. **Modelo/Classe:** `model_id`, `model_family`, `effort`, `tier`, `task_archetype`, `task_category`, `execution_mode`, `orchestrator_profile`, `model_matrix_version`. **Tokens/Contexto:** `input_tokens`, `cache_read_tokens`, `output_tokens`, `cache_hit_ratio`, `cache_miss_events`, `context_before_tokens`, `context_after_tokens`, `context_delta_tokens`, `compaction_epoch`, `context_growth_per_turn`. **Ferramentas/Qualidade:** `inference_calls`, `tool_calls`, `tool_error_count`, `inference_to_tool_ratio`, `user_correction_flag`, `top_heavy_tools_json`. **Custo/Cota/Subagentes:** `usd_equivalent`, `quota_pct_delta`, `quota_source`, `subagent_count`, `subagent_usd_equivalent`, `baseline_model_id`, `savings_usd_vs_baseline`. **Auxiliares:** `step_latencies_ms_json` *(não populado)*, `category_tokens_json` *(não populado)*, `extra_json` (`quota_pct_weekly_delta`, `tasks_per_5h_cycle`, `exec_outcome`, `file_thrash`, `committed`, `pool`, `orchestration`). |
| 5 | `steps_rollup` | PK `id`; 4 índices (`conv_step`, `conv_task`, `ts_pool`, `checklist`) | `conversation_id`, `task_seq`, `step_index`, `ts`, `model_id`, `input_tokens`, `cache_read_tokens`, `output_tokens`, `context_tokens`, `cache_miss`, `tool_name` (1ª tool não-meta), `tool_error` (atualizado em `TOOL_RESULT` com erro), `latency_ms` (delta de timestamps entre steps), `step_usd`, `pool`, `account_id`, `checklist_step_id`. |
| 6 | `account_events` | PK `id`; idx `ts` | `ts`, `account_id`, `event_type` (`switch`, `quota_exhausted_5h`, `quota_exhausted_weekly`, `quota_refreshed`, `quota_refreshed_early`), `pool`, `note`. |
| 7 | `quota_snapshots` | PK `id`; idx `(account_id, pool, window_type, ts)` | `ts`, `account_id`, `pool`, `window_type` (`5h` \| `weekly`), `remaining_fraction` (`0..1`), `reset_time`, `source` (`manual`, `manual_calibration`, `early_reset_confirmed`, `auto_stop_hook`, `cli_statusline`), `inferred_remaining_fraction`, `inferred_error_pct`, `rate_before_pct_per_usd`, `rate_after_pct_per_usd`, `auto_adjusted`. |
| 8 | `model_catalog` | PK `model_id` | Definida no schema (`display_name`, preços, `context_window`, `status`, `pareto_dominated`), **nunca populada nem lida** (catálogo vem de `model-matrix.json`). |
| 9 | `bandit_state` | PK `(task_archetype, context_bucket, tier, model_id)` | `alpha`, `beta`, `ewma_cost_usd`, `ewma_duration_sec`, `sample_count`, `updated_at`. |
| 10 | `monthly_rollups` | PK `(month_key, account_id, model_id, task_archetype)` | `task_count`, `total_input_tokens`, `total_cache_read_tokens`, `total_output_tokens`, `total_usd_equivalent`, `total_savings_usd`, `total_duration_sec`. Populada por `run_90d_rollup` (exclui `is_subagent=1`). |
| 11 | `checklist_steps` | PK `id`; `UNIQUE(conversation_id, root_task_seq, normalized_title)` | `step_order`, `title`, `normalized_title`, `step_category`, `status`, `first_seen_at`, `last_updated_at`. Capturada de chamadas `update_steps`. |
| 12 | `bandit_hierarchy_state` | PK `(scope_level, scope_key, context_bucket, model_id)` | `tier`, `alpha`, `beta`, `n_samples`, `n_direct_votes`, `n_inherited_votes`, `ewma_cost_usd`, `ewma_quota_5h_pct`, `avg_steps_per_unit`, `avg_turns_per_unit`, `updated_at`. |
| 13 | `hierarchical_feedback` | PK `id`; `UNIQUE(scope_level, conversation_id, root_task_seq, checklist_step_id)` | Votos explícitos `rating` (`+1`/`-1`) em níveis `prompt` (L1) e `checklist_step` (L2). |
| 14 | `prediction_runs` | PK `id`; 3 índices (`conv_seq`, `created_at`, `resolved_at`) | `source`, `classifier_mode`, `prompt_hash` (nunca texto bruto), `conversation_id`, `task_seq`, `account_id`, `project_name`, `repo_name`, `pool`, `model_id`, `execution_mode`, `inferred_archetype`, `inferred_category`, `complexity_scale`, `context_tokens`, predições `pred_{usd_p50,usd_p85,quota_5h_p50,quota_5h_p85,quota_weekly_p50,steps_p50,duration_sec_p50}`, `confidence`, e reconciliação `resolved_at`, `actual_{usd,quota_5h_pct,steps,duration_sec}`, `abs_error_quota_5h`, `within_p85`. |
| 15 | `task_refined_labels` | PK `(conversation_id, task_seq)` | `refined_category`, `refined_archetype`, `complexity_scale`, `confidence`, `provider`, `model_used`, `updated_at`. |

---

## 1.3 Métricas Derivadas

### A. Transcript, Contexto, Qualidade e Subagentes ([transcript.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/transcript.py))
- **Tokens & Cache Hit:** por `PLANNER_RESPONSE`, `ctx = input_tokens + cache_read_tokens`; `cache_hit_ratio = cache_read / (input + cache_read)`; `context_delta = context_after - context_before`; `context_growth_per_turn = ctx_delta / inference_calls`.
- **Cache Miss & Compactação:**
  - Troca de modelo com `cache_read == 0` e `input >= 5_000` marca `cache_miss = 1` (se o modelo já foi visto no turno com `cache_read > 0`, reconhece dual KV-cache de Orquestrador).
  - Mesmo modelo com queda abrupta `ctx < 0.6 * last_ctx_by_model[model_id]` incrementa `cache_miss_events` e `compaction_count`.
- **Duração Ativa vs Ociosa:** `_compute_active_duration_sec` limita cada intervalo entre eventos a `600s` (10 min). Em [accounts.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/accounts.py), `_merge_intervals` funde janelas de tasks primárias com `idle_cutoff_minutes` (padrão `10` min) para horas ativas reais.
- **Sinais de Retrabalho & Qualidade:**
  - `tool_error_count`: eventos com `is_error` ou `error`.
  - `file_thrash`: máximo de edições repetidas sobre o mesmo arquivo (`_EDIT_TOOLS`).
  - `exec_outcome` (`pass`/`fail`/`unknown`): regex sobre comandos de teste (`pytest`, `jest`, `vitest`, etc.) e `git commit` sem salvar stdout.
  - `user_correction_flag`: `1` se houve escalação de tier após erro na mesma task, ou follow-up com tier maior / em `<= 45s` após task com erro.
  - `top_heavy_tools_json`: top 5 ferramentas por bytes JSON.
- **Privacidade:** `sanitize_prompt_preview` extrai apenas `<USER_REQUEST>`, remove `<ADDITIONAL_METADATA|CONTEXT_SUMMARY|USER_SETTINGS_CHANGE>` e redige JWTs, `sk-`, `gh*_`, `AIza`, `xox*`, Bearer tokens e `password/secret=...`.
- **Subagentes:** detecta `is_subagent = 1` via `SYSTEM_MESSAGE` inicial com `sender=<uuid>`, vincula filhos por `conversationId`/`logAbsoluteUri` e soma `_compute_transcript_usd` em `subagent_usd_equivalent`.

### B. Orquestração & Concorrência ([orchestration.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/orchestration.py), [quota.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/quota.py))
- **Modos detectados** (prioridade): `swarm` > `workflow` (`run_workflow`) > `teamwork` (`/teamwork`) > `orchestrator` (`exit_plan_mode`/`enter_plan_mode` com `>= 2` modelos ou `handoff_count >= 1`) > `single`.
- **Métricas de Orquestrador:** `planner_model_id`, `executor_model_id`, `handoff_count`, `dual_cache_tax_usd` (primeira entrada fria `>= 5k` tokens: `(inp/1M) * (input_per_1m - cached_per_1m)`), `planner_share_pct`, `executor_share_pct`, `is_cross_pool`, contrafactual `usd_if_planner_only` e `orchestrator_net_savings_usd`.
- **Métricas de Swarm:** `role` (`coordinator`/`worker`), `coordination_overhead_usd` e `coordination_overhead_pct` (steps só de tools de coordenação).
- **Concorrência por Pool (`compute_pool_concurrency`, janela de 15 min + in-flight 60 min):** `active_primary_count`, `active_worker_count`, `effective_streams = primary + 0.5 * workers`, `inflight_reserved_pct` (cap 15%), `recent_usd_15m`, `velocity_pct_per_hour`, `tte_min`, `rho_conc = time_to_reset_min / tte_min`, `status` (`calm`/`elevated`/`pressure`/`critical`), `recommended_action` por chat, `workspace_isolation` e `spillover_hint`.

### C. Contas, Cotas (5h e Semanal), Calibração e Preços ([accounts.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/accounts.py), [quota.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/quota.py), [pricing.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/pricing.py))
- **Hierarquia de Taxa de Queima (`%/USD`):**
  1. `calibrated_model`: Regressão Ridge Não-Negativa por modelo (`lambda=2.0`, decaimento `0.88`, bounds `[0.25*mu0, 3.5*mu0]`, min. 2 intervalos).
  2. `calibrated_est`: EWMA do pool (`alpha=0.4`, acelera até `0.65` se erro relativo > 25%, agrupa micro-intervalos < 3pp, clamp `[0.20x, 3.5x]` da taxa global, cap `0.45%` para UI plana com gasto >= `\$0.25`).
  3. `plan_shared_est`: média EWMA de outras contas com mesmo `plan_tier`.
  4. `fallback_est`: `gemini` (`0.8%/USD` 5h, `0.18%/USD` semanal) · `claude_gpt` (`2.5%/USD` 5h, `0.65%/USD` semanal).
- **Acurácia de Inferência:** a cada calibração manual com gasto > `\$0.001` e sem reset, grava `inferred_error_pct = real - inferred`, `rate_before/after`, `auto_adjusted` (`|err| >= 1.5pp`), nota `0–100` (`excellent` <=1pp, `good` <=2.5pp, `fair` <=5pp, `poor` >5pp), viés (`aligned`/`conservative`/`optimistic`), `mae_pct` e `good_rate_pct`.
- **Relógio de Reset & 100%:** detecta roll-over natural (`now >= reset_time` ou >= 5h/7d); quando em 100% sem reset manual, adia o início do relógio até o primeiro gasto real (`awaiting_first_drop` → `auto_first_drop`).
- **Auto-detecção 0% & Anomalia pós-0%:** no `Stop`, regex `_QUOTA_ERROR_RE` (`429`, `resource_exhausted`, `rate limit`) registra exaustão + snapshot `0.0` (deduplicado 10 min). Se surgir nova task no mesmo `(account, pool)` antes do reset, dispara anomalia sugerindo `switch_account` (< 20 min) ou `early_reset` (>= 20 min).
- **Autonomia:** média de horas ativas e tarefas entre eventos `quota_exhausted_{5h|weekly}` por conta e combinada.
- **Precificação USD:** `(input/1M)*input_per_1m + (cache_read/1M)*cached_per_1m + (output/1M)*output_per_1m`, normalizando nomes (`5-5` → `5.5`, removendo `-tiered/-thinking/-preview`).

---

# Parte 2 — Levantamento Completo de Recomendações

## 2.1 Taxonomia Canônica & Classificação de Intenção

### A. Taxonomia 3 Níveis ([taxonomy.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/taxonomy.py))
- **8 Categorias Canônicas (L1 `task_category` e L2 `step_category`):**
  1. `plan_design` ("Planejamento & Arquitetura", peso `1.05`)
  2. `ui_frontend` ("UI & Frontend", peso `1.20`)
  3. `backend_logic` ("Backend & Lógica", peso `1.05`)
  4. `db_schema` ("Banco & Migrações", peso `1.20`)
  5. `deploy_infra` ("Deploy & Infraestrutura", peso `1.25`)
  6. `test_verify` ("Testes & Validação", peso `1.15`)
  7. `git_release` ("Git & Release", peso `1.15`)
  8. `debug_fix` ("Debug & Correção", peso `1.10`)
- Pontuação com retorno decrescente: `weight * (1 + 0.35 * (hits - 1))`. Em L1, votos de passos de housekeeping (`git_release`, `test_verify`) recebem peso reduzido `0.45` quando há categoria substantiva presente.

### B. Classificação de Intenção ([intent.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/intent.py))
- Extrai sem persistir texto bruto: `char_len_bucket` (`short <140`, `medium <700`, `long >=700`), `has_error_trace`, `file_ref_count`, `session_mode` (`planned` vs `adhoc`), `is_mixed_scope` (`adhoc` com `>=2` domínios ou refactor+UI) e `inferred_archetype` em ordem de prioridade: `review > plan > debug > refactor > code_edit > ops > research > chat`.

## 2.2 Motor Multi-Armed Bandit, HierTS & BwK ([bandit.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/bandit.py))

| Componente | Detalhamento Técnico |
| :--- | :--- |
| **Perfis de Preferência ($\lambda$)** | `economic = 0.60`, `balanced = 0.35`, `max_quality = 0.15`. |
| **Cold-Start Priors** | `recommend_model` exige `min_tasks=25` primárias; `recommend_hierarchical` exige `min_tasks=10`. Priors por arquétipo: `plan/review → T1`; `debug/code_edit/refactor → T2`; `ops/chat → T3`; `research → T4`. Escopo misto ad-hoc força `T2`. |
| **Elegibilidade de Braços** | `priced=True`, `status in ("active", "restricted")`, `pareto_dominated=False`. Braços compostos `orch:<planner>+<executor>` exigem ambos elegíveis; `swarm:*` sempre elegível. |
| **Função de Recompensa** | Base `1.0`; penalidades: `user_correction_flag (-0.40)`, `tool_errors (-min(0.45, 0.15*n))`, `exec_outcome=="fail" (-0.35)`, `file_thrash>=3 (-min(0.25, 0.08*(thrash-2)))`; bônus `exec_outcome=="pass"` sem correção (`+0.10`, cap `1.0`). Voto explícito aplica piso/teto com precedência L3 (`0.95`/`0.15`) > L2 (`0.90`/`0.22`) > L1 (`0.88`/`0.25`). |
| **Decaimento Temporal & EWMA** | Meia-vida de `21 dias` (`0.5 ** (age/21)`) + desconto por passo `gamma = 0.95`. Custo normalizado por turno (`raw_cost / max(1, inference_calls)`). |
| **Algoritmo de Decisão (Beta LCB)** | Embora o docstring mencione Thompson Sampling, a decisão principal é **determinística via Beta LCB**: `conservative_success = mean - k * std` (`k=0.85` em L3; `k=0.50` em HierTS), penalizado por `lam_eff * norm_resolved_cost` (`eff_cost / max(0.25, mean_success)`), multiplicador de pool (`gemini=1.0`, `claude_gpt=1.45`), penalidade de contexto longo (`-0.12` para T3/T4 em `>=150k`) e escopo misto (`-0.12`). Thompson Sampling estocástico (`betavariate`) é usado apenas para sugerir `cold_start_candidate`. |
| **Pacer BwK + Concorrência** | `compute_bwk_pacer` / `compute_concurrent_bwk_pacer` combinam `pace_ratio` (queima vs tempo decorrido) com `rho_conc = mins_left / TTE` e boost multi-chat (`concurrency_n >= 2`). Modos: `surplus_near_reset` (`pressure` até `0.65`, libera T1), `on_pace` (`1.0`), `caution`/`ahead_of_pace`/`concurrent_pressure`/`critical` (`2.2..3.5`, pressiona para T3/T4). |
| **HierTS (Shrinkage Bayesiano)** | `recommend_hierarchical` usa $\kappa = 6.0$ (`w_parent = 6 / (d_n + 6)`) combinando evidência direta com nível pai (`step_category ↔ task_category → archetype → tier`). Injeta warm-start de Orquestradores (`orch:gemini-4-neon-high+gemini-4-hydrogen-low` e `orch:claude-opus-5.5-high+gemini-4-hydrogen-low`) em categorias multi-passo com custo `30/70 + dual_tax` e pressão BwK ponderada cross-pool. |
| **Fronteira de Pareto & Guia** | `compute_pareto_frontier` marca modelos dominados no plano (custo × acerto); `build_hierarchical_guide` monta recomendações completas para L1 (8 categorias), L2 (8 categorias) e L3 (arquétipos) + `orchestrator_summary` + `explainability`. |

## 2.3 Análise Contrafactual & Economia ([counterfactual.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/counterfactual.py))
- `compute_savings`: recalcula o custo do mesmo volume de tokens no `baseline_model_id` (padrão `gemini-4-neon-high`), retornando `baseline_usd`, `savings_usd = baseline - actual` e `savings_pct`.
- A conversão da economia para `%` de cota 5h é feita em [queries.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/queries.py), e o contrafactual de Orquestrador (`usd_if_planner_only - total_usd`) em [orchestration.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/orchestration.py).

## 2.4 Live Advisory & Step Advisory ([intent.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/intent.py))
- **`evaluate_live_advisory` (`PreInvocation`):**
  - `ctx >= 150k` → `compact_handoff` (recomenda `/compact` ou Novo Chat).
  - `rec_tier > curr_tier` → `underpowered` (recomenda escalar modelo).
  - `curr_tier > rec_tier` com `25k <= ctx < 150k` e modo `!= "always"` → `keep_cache` (`should_notify=False`, protege KV-cache).
  - Caso contrário, em `always` ou `strong_mismatch` (economia >= 30% ou saindo de T1) → `overkill`.
- **`evaluate_step_advisory` (`PostInvocation`/`Stop` com checklist ativo):**
  - Consulta `recommend_hierarchical(scope_level="step_category")` para o passo atual.
  - Calcula `compute_kv_cache_breakeven`: exige `per_step_savings * remaining_steps > cache_miss_usd + max(0.05, 0.15 * cache_miss_usd)` (penalidade de miss = 0 abaixo de `15k`).
  - Emite **`swarm_advisory`** (`avoid` se pool `pressure`/`critical`, `rho_conc >= 0.85` ou `rem_5h < 35%`; `caution` se `>= 2` chats primários).
  - Emite **`orchestrator_hint`** (se `>= 3` passos restantes, categoria de código/debug, `ctx < 150k`, tier `T1/T2` e pool sob pressão ou `spillover_hint`).

## 2.5 Motor de Insights Acionáveis ([insights.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/insights.py))
`build_actionable_insights(state, max_items=4)` gera até 4 cards ordenados por severidade (`danger < warn < pred < ok`):

| ID | Condição / Limiar | Severidade | CTA / Destino |
| :--- | :--- | :---: | :--- |
| `insight-overkill-model` | `live_advisory.should_notify` e `severity` em `overkill/warn/warning/danger` | `warn` / `danger` | `Ver guia de modelos` → `tab:planejar:models` |
| `insight-chat-context` | `current_context_tokens >= 100k` ou `turns_to_150k <= 5` | `warn` / `danger` (`>=140k` ou `<=2` turnos) | `Ver contexto do chat` → `scroll:hoje-chat` |
| `insight-runway-{pool}` | `breach_prob_pct >= 55%` ou (`0 < exhaust_p50 <= 90m` e `rem <= 45%`) | `pred` / `danger` (`>=75%` ou `<=20%`) | `Ver previsão do ciclo` → `tab:planejar:runway` |
| `insight-idle-claude-gpt` / `insight-idle-gemini` | Um pool `<= 45%` e o outro `>= 85%` | `pred` | `Focar em Claude / GPT` ou `Gemini` |
| `insight-surplus-account` | Outra conta com Gemini `>= 75%` enquanto ativa `<= 40%` (quando não há folga ociosa no outro pool da conta ativa) | `pred` | `Gerenciar contas` → `tab:contas` |
| `insight-rework-loop` | Chat ativo com `rework_loop.risk_score >= 60` | `warn` | `Simular outro modelo` → `tab:planejar` |
| `insight-high-concurrency` | `total_active_primary >= 3` (se não houve rework) | `warn` | `Ver contas e ritmo` → `tab:contas` |
| `insight-balanced-usage` | Fallback quando nenhum alerta acima disparou | `ok` | `Simular próxima tarefa` → `tab:planejar` |

## 2.6 LLM Refiner Opcional ([llm_refiner.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/llm_refiner.py))
- Opt-in (nunca chamado em hooks). Provedores: `ollama` (default `http://127.0.0.1:11434`, `qwen2.5:3b`), `openai_compatible` e `gemini_api`.
- Refina JSON validado: `category`, `archetype`, `complexity_scale (S/M/L/XL)`, `recommended_mode (single/subagent/orchestrator/swarm)`, `estimated_steps (1..40)`, `subtasks (<=8)`, `confidence`, `rationale`.
- Guardrails: API keys lidas **exclusivamente** de `os.environ` (nunca gravadas em JSON), cache LRU 64 entradas / TTL 15 min por `prompt_hash`, truncamento a 3.000 chars, timeout `0.5..30s`, e bloqueio de `swarm` em escalas `S`/`M`.

## 2.7 Skill `model-cost-router` & Matriz de Tiers ([SKILL.md](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/skills/model-cost-router/SKILL.md), [model-matrix.json](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/skills/model-cost-router/references/model-matrix.json))
- **4 Tiers desacoplados:** `T1` (`gemini-4-neon-high`, escalação `carbon-high`/`neon-xhigh`), `T2` (`gemini-4-neon-low`, escalação `neon-medium`), `T3` (`gemini-4-hydrogen-low`, escalação `neon-low`), `T4` (`gemini-4-hydrogen-low` / `flash_lite`/`flash`). Pool `claude_gpt` marcado `status: "restricted"`; variantes dominadas marcadas `pareto_dominated: true`.
- **Regras procedurais:** proteção de KV-cache (break-even `≳ 0.18×C` ou >6–8 turnos), zonas `/compact` (`<150k` Verde, `150–180k` Amarela, `>180k` Vermelha, máx. 2 compactações), handoff obrigatório por bloco (`1 Feature = 1 Worktree + 1 Branch + 1 PR`), Circuit Breaker de 2 falhas, playbook de modos pesados ([heavy-modes-playbook.md](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/skills/model-cost-router/references/heavy-modes-playbook.md)) e protocolo `--refresh-models` ([refresh-models-protocol.md](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/skills/model-cost-router/references/refresh-models-protocol.md)).
- Integra-se ao backend consultando `get_routing_profile`, `get_usage_summary` e `get_recommendation` via MCP.

---

# Parte 3 — Levantamento Completo de Predições, Simulações e Alertas

## 3.1 Classificação Híbrida & k-NN Histórico ([predictor.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/predictor.py))
- **Camada A (Local):** features estruturais (`len`, `file_ref_count`, `list_item_count`, `is_mixed_scope`, `high_scope_hits`) → escala `S/M/L/XL`, modo recomendado (`single/subagent/orchestrator/swarm`) e `estimated_steps_heuristic` (bases `2.5 / 5.5 / 10.5 / 18.0`).
- **Camada B (k-NN TF-IDF):** cosseno de unigramas + bigramas sobre até 500 tarefas primárias concluídas (`prompt_preview` + títulos de `checklist_steps`), com boost `×1.35` mesmo repo e `×1.15` mesma categoria (`min_sim=0.15`, `top_k=8`). Sobrescreve categoria se `>=2` vizinhos (`sim >= 0.35`) atingirem consenso `>=65%`.
- **Camada C (LLM Refiner opcional)** + **Manual Override**.

## 3.2 Simulador Pré-Voo (3 Modos em [predictor.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/predictor.py))

| Modo | Função | Entradas | Fórmulas & Saídas |
| :--- | :--- | :--- | :--- |
| **1. Prompt Único** | `simulate_prompt` | `prompt_text`, `account_id`, `project/repo`, `context_tokens`, `execution_mode`, `current_model_id`, `use_llm_refiner`, `manual_override` | Mistura prior de tokens por categoria × escala (`S=0.55..XL=2.85`) + inflação de contexto (`max(0, ctx-30k)*3`) com histórico da categoria/repo + k-NN (`blend_w` até `0.75`). Multiplica por modo (`single 1.0`, `subagent 1.25`, `orchestrator 1.45`, `swarm 2.15`). Calcula **bandas P50 / P85 / P95** em USD e cota 5h/semanal, `duration_sec_p50`, `predicted_success_pct`, veredito (`safe`/`tight`/`breach`), comparativo de modelos e de 4 modos, `kv_breakeven` e `confidence` (`<=0.28` cold-start até `0.94`). |
| **2. Lista / Plano** | `simulate_batch` | Lista de prompts | Simula cada item e soma **variâncias independentes**: $\sigma_{total} = \sqrt{\sum \sigma_i^2}$ (evitando superestimativa da soma linear de P85), devolvendo P50/P85/P95 combinados + `naive_p85_sum`, consumo por pool e `pool_split_suggestion` se exceder a cota 5h restante. |
| **3. Chats Paralelos** | `simulate_concurrency_what_if` | Lista de `{pool, tier, count}` | Soma à velocidade base atual o prior horário por tier (`T1=\$2.8/h, T2=\$1.4/h, T3=\$0.45/h, T4=\$0.20/h`) × `burn_rate` com $\sigma_{chat} = 0.35 v_{chat}$ e soma de variâncias, projetando novas bandas de velocidade, `exhaust_minutes_{p50,p85,p95}` e `projected_breach_prob_pct`. |

## 3.3 Previsões Contínuas (Ciclos, Sobra, Comportamento, Burndown e Auto-Validação)

1. **Autonomia & Risco de Ciclo (`compute_quota_forecast`):**
   - Combina velocidade de 15 min (`0.6`) e 60 min (`0.4`) × inflação de contexto (`1 + clamp((max_ctx - 80k)/400k, 0, 0.35)`).
   - Calcula `exhaust_minutes_{p50,p85,p95}` e probabilidade normal de estourar antes do reset:
     $$\text{breach\_prob\_pct} = \Phi\!\left(\frac{\mu \cdot h - \text{rem}}{\max(1.0,\; \sigma \sqrt{\max(h, 0.25)})}\right) \times 100$$
   - Projeta envelope **semanal** (consumo 7d vs taxa atual extrapolada), `weekly_days_to_exhaust_p50`, `weekly_breach_prob_pct` e `binding_constraint` (`5h` \| `weekly` \| `none`).
2. **Sobra ("Use or Lose") & Spillover (`compute_pacing_and_spillover`):**
   - `surplus_alert = True` se `0 < hours_to_reset <= 2.0h` e `projected_remaining_at_reset_p50 >= 20%`.
   - `spillover`: quando um pool está em pressão (`breach_prob >= 55%` ou `rem <= 25%`), sugere melhor `(account_id, pool)` livre com `rem >= 30%` (+5pp tie-break para outro pool da mesma conta).
3. **Comportamento de Chat (`compute_chat_behavior_forecast`):**
   - **Previsão de Compactação:** média ponderada linearmente (`1..6`) dos últimos 6 deltas positivos de contexto → `turns_to_150k`, `turns_to_180k` e `projected_extra_cost_pct_after_150k`.
   - **Detector de Loop de Retrabalho (`rework_loop`, últimos 4 turnos, 0–100 pts):** razão de passos vs P85 (até 35 pts) + taxa/contagem de erros de tool (até 30 pts) + correções do usuário (até 25 pts) + razão inferência/tool >= 2.2 (até 15 pts). Status: `>=70 loop_risk`, `>=45 watch`, `<45 ok`.
   - **KV-cache break-even** para troca de modelo no chat atual.
4. **Burndown de Planos Ativos (`_compute_active_plans_burndown`):**
   - Projeta custo `%5h` restante por passo (`in_progress`/`pending`, atualizados < 2h) com soma de variâncias, identifica `exhausts_at_step` e avalia `shared_orchestrator_eligible` (bloqueado se houver projetos distintos).
5. **Perfis por Projeto (`compute_project_cost_profiles`):**
   - Agrega P50/P85 de cota 5h, P50 USD, passos médios e economia `T2 vs T3` por `(repo_name, category)` nos últimos 60 dias.
6. **Auto-Validação Contínua (`prediction_runs` + `compute_prediction_accuracy`):**
   - Compara cada predição `PreInvocation` contra o real no `Stop`, reportando `mae_quota_5h_pp`, `mae_usd`, `p85_coverage_pct`, breakdown por `classifier_mode` e últimos 15 runs.

## 3.4 Catálogo Completo de Notificações e Alertas ([notifications.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/notifications.py))

Deduplicação baseada em `id` determinístico contra `notification_state.json` (`dismissed` máx. 200, `history` máx. 150). Horário Silencioso (`quiet_active`): `22:00–08:00` (UTC-3), respeitado no frontend para áudio.

### Alertas Reativos (`kind = "reactive"`)

| Categoria | `id` (Deduplicação) | Condição Exata (defaults em `settings.py`) | Severidade |
| :--- | :--- | :--- | :---: |
| `custom` / teste | `test:<epoch_ms>` | Injetado via ação `test` ou `notification_state.custom` | `success` |
| `quotaAnomaly` | `anomaly:<acc>:<pool>:<win>:<ts_key>` | `pending_quota_anomaly` presente (atividade após 0%, com discriminador temporal) | `critical` |
| `quotaLow` (5h crit) | `quota-5h-crit:<acc>:<pool>:<rem//2>` | 5h calibrada `<= 10%` | `critical` |
| `quotaLow` (5h warn) | `quota-5h-warn:<acc>:<pool>:<rem//5>` | 5h calibrada entre `10%` e `25%` | `warning` |
| `quotaLow` (semanal) | `quota-wk-warn:<acc>:<pool>:<wk//5>` | Semanal calibrada `<= 20%` | `warning` |
| `calibrationStale` | `cal-stale:<acc>:<pool>:<YYYY-MM-DD>` | Última calibração há `>= 12h` | `info` |
| `modelMismatch` | `advisory:<cid12>:<sev>:<rec_model>` | `live_advisory.should_notify == True` | `warning` / `info` |
| `contextCompact` | `context-compact:<cid12>:<pct//10*10>` | Em `latest_chat` e todos os chats ativos, `ctx >= min(150k, budget * warn_pct)` | `warning` / `critical` (`>=95%`) |
| `matrixExpired` | `matrix-ttl:<days_old>` | `cats.matrixExpired` *(default `False`)* e `ttl_expired == True` | `info` |

### Alertas Preditivos (`kind = "predictive"`)

| Categoria | `id` (Deduplicação) | Condição Exata (defaults) | Severidade |
| :--- | :--- | :--- | :---: |
| `quotaRunwayRisk` | `pred-runway:<acc>:<pool>:<prob//10*10>` | `breach_prob_pct >= 65%` | `warning` / `critical` (`>=85%`) |
| `quotaSurplus` | `pred-surplus:<acc>:<pool>:<surplus//10>` | `surplus >= 20%` e `0 < hours_to_reset <= 2.0h` | `info` |
| `contextForecast` | `pred-ctx-forecast:<cid12>:<turns>` | `ctx < 150k` e `1 <= turns_to_150k <= 3` (sem alerta reativo no mesmo chat) | `info` / `warning` (`<=2` turnos) |
| `reworkLoopRisk` | `pred-rework:<cid12>:<score//10*10>` | `rework_loop.risk_score >= 70` | `warning` / `critical` (`>=80`) |

---

# Parte 4 — Exposição (MCP, Sidecar, Superfícies) & Dados Não Exibidos

## 4.1 Camadas de Exposição
- **MCP Server ([server.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/mcp/server.py)):**
  - **8 Tools Públicas (LLM):** `open_dashboard`, `get_usage_summary`, `audit_session`, `get_recommendation`, `get_routing_profile`, `sync_catalog`, `simulate_prompt_cost`, `get_quota_forecast`.
  - **23 Tools App-Only (`app_*`):** `app_get_dashboard`, `app_switch_account`, `app_upsert_account`, `app_calibrate_quota`, `app_update_settings`, `app_toggle_popup`, `app_start_model_refresh`, `app_get_recommendation`, `app_explore_tasks`, `app_long_term_analytics`, `app_get_sync_version`, `app_notification_action`, `app_delete_calibration`, `app_resolve_quota_anomaly`, `app_task_feedback`, `app_preview_price_sync`, `app_apply_price_sync`, `app_run_rollup`, `app_reload_plugin`, `app_get_prediction_overview`, `app_simulate_prompt`, `app_test_llm_refiner`, `app_refine_history`.
- **Sidecar ([main.mjs](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/sidecars/hud/main.mjs) + [hud_popup.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/sidecars/hud/hud_popup.py)):**
  - Servidor loopback HTTP + SSE (`GET /api/events` a cada 350ms) + `SidecarApp` (SDK do Side Panel) + Popup WebView2/Edge com 3 modos (`compact`, `essential`, `full`), persistência multi-monitor/maximizado e hotkey global Win32 (`Ctrl+Alt+P`).

## 4.2 Matriz de Exibição por Superfície

| Bloco | Dashboard / Side Panel / HUD Completo | HUD Essencial | HUD Compacto | Chat Inline |
| :--- | :--- | :--- | :--- | :--- |
| Cotas 5h & Semanal | Aba `Hoje` (3 contas, `Gemini` e `Claude / GPT`) | Aba `Resumo` (**só Gemini 5h** + % semanal) | Pill (conta ativa + **só Gemini 5h**) | — |
| Autonomia / Runway | `Hoje` (texto) + `Planejar > Previsão dos ciclos` | — | — | — |
| Live Advisory & Anomalia | Banners em `Hoje` | — | — | `PreInvocation` (Advisory) |
| Insights Acionáveis | Até 3 cards em `Hoje` | 1 dica (`insights[0]`) em `Resumo` | — | — |
| 4 KPIs + Concorrência | `Hoje` (horas 30d, economia, cache, 1ª tentativa, chats ativos) | — | — | — |
| Memória do Chat + Tarefas | `Hoje` (seletor/pin, 20 células, compactações, cache, economia, 4 tarefas) | `Resumo` (barra vs 150k) | Pill (`#cmp-ctx`) | `Stop` Footer (`alerts_only`/`always`) |
| Simulador + Guia + Pareto | `Planejar` (`Single`/`Batch`/`Concurrency`, Guia, SVG Pareto) | `Modelo` (1 linha de `recommendation`) | — | — |
| Evolução & Histórico | `Histórico` (3 gráficos + tabela até 60 linhas) | — | — | — |
| Contas & Calibração | `Contas` (chips, timeline SVG, calibração rápida, conferências) | `Rápido` (`Cota acabou`, `Atualizar`, `Reiniciar`) | — | — |
| Alertas & Ajustes | Header + Drawer + Toasts + Aba `Ajustes` + Modal Preços | Aba `Alertas` (até 5, somente leitura) | Badge clicável | — |

## 4.3 Telemetria, Recomendações e Predições Coletadas mas NÃO Exibidas (ou Subaproveitadas)

1. **`contextReport` completo ([context_report.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/sidecars/hud/context_report.py)):** já decodificado em toda chamada `/api/chat` com breakdown real de **14 categorias** (`system_prompt`, `system_tools`, `rules`, `skills`, `subagents`, `workflows`, `plugins`, `mcp_tools`, etc.), `checkpoints`, `knowledge_files`, `artifact_files`, `skill_files` e `system_files` — **0% consumido pela UI**.
2. **`predict/overview` (`app_get_prediction_overview`):** nunca chamado na UI. Ficam invisíveis `project_profiles` (custo/cota por repo+categoria e economia `T2 vs T3`), `accuracy.recent_runs` (últimas 15 conciliações predito vs real), `accuracy.by_classifier_mode`, `mae_quota_5h_pp` e `p85_coverage_pct`.
3. **`predictions.pacing` (`surplus_by_pool` e `spillover`):** calculados em `get_global_state`, mas `views_planejar.js` exibe apenas texto fixo da % de `claude_gpt` sem usar `pacing`.
4. **Sinais comportamentais de chat:** `rework_loop` (`risk_score`, `signals`), `turns_to_180k`, `projected_extra_cost_pct_after_150k`, `kv_breakeven`, `step_advisory.orchestrator_hint` e `step_advisory.swarm_advisory` só aparecem indiretamente se virarem alerta.
5. **Regressão Ridge por modelo (`model_burn_rates`):** taxas individuais `%/USD`, `fit_mae_pct` e nº de intervalos nunca são exibidos.
6. **Concorrência detalhada (`pool_concurrency`):** `rho_conc`, `tte_min`, `inflight_reserved_pct`, `active_chats[].recommended_action` e `workspace_isolation.isolation_note` não aparecem na UI.
7. **Orquestração & Explicabilidade HierTS:** `orchestrator_summary` (`total_orch_net_savings_usd`, `total_dual_cache_tax_usd`), `explainability.summary_bullets`, `bwk_pressure`, `parent_shrinkage_pct` e `cold_start_candidate` não têm tela.
8. **Saídas ricas do Simulador:** `similar_tasks` (k-NN), comparativo dos 4 modos (`single/subagent/orchestrator/swarm`), `classification.{subtasks,rationale,complexity_scale}`, `kv_breakeven`, `pool_split_suggestion` e `quota_5h_p85/p95` no batch são descartados pela UI.
9. **Hierarquia 3-níveis & Votos 👍/👎:** `groups[].checklist_steps`, `models_sequence` e botões de feedback (`app_task_feedback`) não são renderizados em `views_historico.js` (embora o listener `[data-fb-id]` exista).
10. **Métricas mensais de `long-term` e ações sem UI:** `exhaustions_5h`, `exhaustions_weekly`, `hours_by_account`, `pool_counts`, `first_pass_rate` mensal, além de `app_refine_history`, `app_run_rollup` e edição de `plan_tier`/`color_token`.

---

# Parte 5 — Relatório Separado de Bugs, Inconsistências e Lacunas Verificados

> [!NOTE]
> **Remediação concluída (branch `feat/agy-pulse-phase3`):** Todos os **41 itens** (BUG-01–BUG-41) foram corrigidos com testes de regressão.

## 5.1 Críticos (Quebram Funcionalidade ou Geram Exceção em Runtime)

| ID | Localização | Causa-Raiz & Impacto | Status / Commit / Teste |
| :--- | :--- | :--- | :--- |
| **BUG-01** | [main.mjs](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/sidecars/hud/main.mjs#L487) | `GET /favicon.ico` referencia `pluginRoot` (camelCase indefinido) em vez de `PLUGIN_ROOT` (L16) → **`ReferenceError` (HTTP 500)** em toda requisição de favicon no loopback. | Resolvido (`bc38404`) · `test_sidecar_api.mjs` |
| **BUG-02** | [main.mjs](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/sidecars/hud/main.mjs#L838-L865) | `SidecarApp` (`/aux` Side Panel) **não registra** `/api/events` (SSE), `/api/accounts` nem `/api/plugin/restart` (só existem no `startLoopbackServer`) → Side Panel não recebe push SSE em tempo real e o botão `↻ Reiniciar` + polling de reconexão batem em rotas ausentes no `SidecarApp`. | Resolvido (`bc38404`) · `test_sidecar_app_registers_accounts_and_restart_routes` |
| **BUG-03** | [queries.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/queries.py#L1442), [L1517](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/queries.py#L1517) | Dois `NameError` latentes em `query_tasks_explorer`: `sqlite3` nunca é importado no módulo (`except sqlite3.OperationalError:` em L1442 falha com `NameError`) e `active_acc_id` não existe no escopo da função (L1517). | Resolvido (`e0223e7`) · `test_phase3_features.py` |
| **BUG-04** | [overlays.js](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/overlays.js#L332-L334), [L391](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/overlays.js#L391) vs [notifications.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/notifications.py#L748-L763) | Botões da Central de Alertas incompatíveis com o backend: **"Marcar lido"** envia `action: "read"` (backend exige `"mark_read"`), **"Restaurar"** envia `"restore"` (inexistente) e **"Marcar tudo como lido"** envia `mark_all_read` sem `ids` (backend itera `payload.get("ids") or []`). Nenhum dos 3 altera o estado no backend. | Resolvido (`e37eb1b`) · `test_views_contas_ajustes_overlays_backend_contract` |
| **BUG-05** | [views_ajustes.js](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/views_ajustes.js#L62-L73), [L120-L130](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/views_ajustes.js#L120-L130), [L222-L225](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/views_ajustes.js#L222-L225) | **Ajustes quebrados:** (a) os 9 checkboxes de categorias de alerta (`#set-notif-*`, `#set-pred-*`) nunca são lidos ao salvar nem sincronizados no render; (b) Refinador LLM salva/lê em `predictor.llmRefinerEnabled/llmProvider/llmEndpoint/llmModel`, enquanto o backend lê `predictor.llmRefiner.{enabled,provider,endpoint,model}` → configurar Ollama/Gemini em Ajustes não tem efeito algum; (c) 3 IDs (`#set-proactiveNotificationMode`, `#set-globalHotkeyEnabled`, `#set-soundVolume`) não existem no DOM. | Resolvido (`e37eb1b`) · `test_views_contas_ajustes_overlays_backend_contract` |
| **BUG-06** | [overlays.js](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/overlays.js#L224-L241) vs [pricing.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/pricing.py#L454) | Modal de **Sincronização de Preços** lê `diffData.changes \|\| updates \|\| diffs`, mas o backend retorna `{added, price_changes, unchanged_count}` com objetos `old`/`new` → modal exibe sempre `"0 alterações"` e impede aplicar atualizações de preço pela UI. | Resolvido (`e37eb1b`) · `test_views_contas_ajustes_overlays_backend_contract` |
| **BUG-07** | [views_historico.js](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/views_historico.js#L161) vs [queries.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/queries.py#L1065) | Checkbox `"Mostrar apenas tarefas com retrabalho ou erro"` envia `only_errors: true`, mas o backend lê `errors_only` → filtro não faz nada. | Resolvido (`8223ecd`) · `test_views_hoje_planejar_historico_backend_contract` |
| **BUG-08** | [collect.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/hooks/collect.py#L49-L50), [cli_statusline.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/bridge/cli_statusline.py#L32-L33) | Só executam `db.init_db()` quando o arquivo `.db` **não existe**. Em DBs pré-existentes sem migrations aditivas (`task_category`, `execution_mode`, `checklist_steps`, `prediction_runs`), `collect.py` sofre `OperationalError` e engole silenciosamente retornando `{}`. | Resolvido (`ecc8c79`) · `test_hooks_bridge.py` / `test_db_settings.py` |
| **BUG-09** | [hud.html](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/hud.html#L110-L141) | Ao entrar no modo **HUD Completo (`full`)**, não há botão/controle para voltar aos modos `Compacto` ou `Essencial`. | Resolvido (`bc38404`) · `test_hud_full_mode_has_mode_switcher_and_preserves_restored_size` |

## 5.2 Altos (Dados Corrompidos, Cálculos Errados ou Aprendizado Inoperante)

| ID | Localização | Causa-Raiz & Impacto | Status / Commit / Teste |
| :--- | :--- | :--- | :--- |
| **BUG-10** | [transcript.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/transcript.py#L342-L343), [L801](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/transcript.py#L801), [L1053](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/transcript.py#L1053), [L1058](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/transcript.py#L1058) | **Segmento vazio no `Stop` após `PostInvocation`:** `_split_into_turn_segments([])` retorna `[[]]`; como `is_last_seg=True`, a guarda L801 não pula. O `ON CONFLICT DO UPDATE` sobrescreve `inference_to_tool_ratio` e `context_growth_per_turn` para `0.0`, faz `Stop` reconciliar `prediction_runs.actual_usd = 0.0` e zera alertas/USD do inline footer. | Resolvido (`6c8dd0b`) · `test_transcript.py` |
| **BUG-11** | [collect.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/hooks/collect.py#L165-L181) vs [transcript.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/transcript.py#L1140-L1156) | **Reconciliação de `prediction_runs` incompleta:** `ingest_delta` não retorna `quota_pct_delta`, `inference_calls` nem `duration_sec` em `last_summary` → toda predição reconciliada no `Stop` grava `actual_steps = 0`, `actual_duration_sec = 0.0`, e calcula `actual_quota_5h_pct` sem `model_id` nem `subagent_usd`. | Resolvido (`6c8dd0b`) · `test_transcript.py` |
| **BUG-12** | [bandit.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/bandit.py#L1930-L1936) vs [L1060-L1086](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/bandit.py#L1060-L1086) | **Corrupção do prior de Tier em `recommend_hierarchical`:** `_tier_aggregate_priors` retorna `(mean_success, avg_cost_usd)`, mas L1930–1936 desempacotam como `(tp_a, tp_b)` e calculam `tp_a / (tp_a + tp_b)`, misturando taxa de sucesso com USD no denominador. | Resolvido (`f9a124e`) · `test_hierarchical_recommendation.py` |
| **BUG-13** | [predictor.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/predictor.py#L701-L726) vs [bandit.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/bandit.py#L803-L806) | **`_model_success_posterior` sempre falha em achar dados:** consulta `bandit_hierarchy_state` com `(category, context_bucket='small'|'medium'|'large')`, mas `task_category`/`step_category` são gravados exclusivamente com `context_bucket = 'all'` → o simulador ignora 100% do aprendizado empírico do Bandit e usa sempre `_TIER_PRIOR_SUCCESS`. | Resolvido (`6771306`) · `test_predictor.py` |
| **BUG-14** | [views_planejar.js](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/views_planejar.js#L301-L311) vs [predictor.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/predictor.py#L927) | Simulador Single lê `first_pass_rate`, mas o backend retorna **`predicted_success_pct`** → UI exibe sempre **`90%`** no card resumo e **`85%`** em todos os modelos da tabela comparativa. | Resolvido (`8223ecd`) · `test_views_hoje_planejar_historico_backend_contract` |
| **BUG-15** | [bandit.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/bandit.py#L17), [L2269](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/bandit.py#L2269) vs [taxonomy.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/taxonomy.py#L28) | **Split `"plan"` vs `"planning"`:** `transcript.py` e `intent.py` gravam `"plan"`, enquanto `taxonomy.py`, `llm_refiner.py` e `build_hierarchical_guide` (L2269) consultam `"planning"` → `build_hierarchical_guide` encontra **0 amostras** para `planning`, `ARCHETYPE_DEFAULT_TIER.get("planning")` cai em `"T2"` (em vez de `"T1"`), e `"refactor"`/`"review"` ficam omitidos do guia L3. | Resolvido (`f9a124e`) · `test_hierarchical_recommendation.py` |
| **BUG-16** | [views_hoje.js](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/views_hoje.js#L687-L693) e [views_historico.js](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/views_historico.js#L330-L338) | **Campos de tarefa com nomes errados em `Hoje` e `Histórico`:** (a) leem `quota_5h_pct`/`total_quota_5h_pct`, mas o backend retorna **`quota_pct_5h`** → cota 5h por tarefa nunca aparece; (b) leem `tool_errors`/`is_error`, mas o backend retorna **`tool_error_count`** e **`user_correction_flag`** → toda tarefa aparece como `"1ª tentativa"`; (c) em `Histórico` agrupado (`groups[]`), o backend retorna `models` (array) e a UI lê `model_id` → coluna `Modelo` exibe `"—"` em todas as linhas agrupadas; (d) `Hoje` ignora `effective_prompt`/`prompt_preview`. | Resolvido (`8223ecd`) · `test_views_hoje_planejar_historico_backend_contract` |
| **BUG-17** | [views_planejar.js](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/views_planejar.js#L438-L497) | **Guia de Modelos quebrado em `Por tarefa` / `Por etapa`:** filtra `archetype_matrix` (`code_edit`, `debug`) usando `activeGuide.key` taxonômico (`backend_logic`, `ui_frontend`), sempre caindo no fallback global; lê `g.first_pass_rate` (ausente) e `g.estimated_quota_5h_per_task_pct` (em L1/L2 o campo é `estimated_quota_5h_per_unit_pct`). | Resolvido (`8223ecd`) · `test_views_hoje_planejar_historico_backend_contract` |
| **BUG-18** | [views_planejar.js](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/views_planejar.js#L716-L734) vs [queries.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/queries.py#L1994-L2009) | No Simulador Single, `"Tipo de tarefa"` (`category`) é enviado na raiz do payload, mas `handle_simulate_prompt` só lê `manual_override.category` → seleção manual de tipo de tarefa é ignorada. | Resolvido (`8223ecd`) · `test_views_hoje_planejar_historico_backend_contract` |
| **BUG-19** | [transcript.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/transcript.py#L764-L766) | `steps_rollup.tool_error` e `steps_rollup.latency_ms` são gravados com literais `0` e `0.0` (erros chegam depois em `TOOL_RESULT` e nunca atualizam `steps_rollup`) → agregações por passo (`bandit.py:734`, `queries.py:1403`) leem sempre `0` erros. | Resolvido (`6c8dd0b`) · `test_transcript.py` |
| **BUG-20** | [transcript.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/transcript.py#L910-L916), [L1053-L1065](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/transcript.py#L1053-L1065), [L380-L400](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/transcript.py#L380-L400) | **Ingestão multi-delta distorcida:** (a) `classify_execution_from_steps` vê apenas `seg_events` (delta atual), classificando Orquestradores que cruzam `PostInvocation` como `single`; (b) `DO UPDATE` sobrescreve `inference_to_tool_ratio`, `context_growth_per_turn` e `top_heavy_tools_json` com valores só do último delta; (c) `_merge_step_tools` usa `max(delta, db)` em vez de somar, subestimando edições para `refactor`. | Resolvido (`6c8dd0b`) · `test_transcript.py` |
| **BUG-21** | [transcript.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/transcript.py#L807-L826), [quota.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/quota.py#L552-L583) | **Custo e pool de subagentes distorcidos:** `subagent_usd_equivalent` só é lido no instante da criação do subagente (antes de ele terminar) e não é re-atualizado ao concluir; além disso, `quota.py` atribui `subagent_usd_equivalent` ao pool da **task-mãe** em vez do modelo do subagente. | Resolvido (`6c8dd0b`) · `test_chat_subagents_tracking.py` |
| **BUG-22** | [quota.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/quota.py#L429-L451) | Cache `_CONN_CACHE` usa `conn.total_changes`, que não detecta escritas feitas por processos externos (`hooks/collect.py`, `cli_statusline.py`) no SQLite WAL → conexões persistentes servem intervalos de calibração obsoletos. | Resolvido (`e02f324`) · `test_accounts_quota.py` |
| **BUG-23** | [quota.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/quota.py#L882-L897), [L1491-L1511](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/quota.py#L1491-L1511), [L2572-L2590](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/quota.py#L2572-L2590) | **Inconsistências de janela/reset em `quota.py`:** (a) `compute_pool_concurrency` não aplica roll-over sobre snapshots antigos (mantém status `"critical"` após reset 5h); (b) `_collect_calibration_intervals` só detecta reset se `curr_rem > prev_rem`, ignorando `reset_time`/5h quando a nova janela já caiu abaixo da anterior; (c) loop `range(16)` (>80h sem snapshot) não atualiza `effective_since_ts` na última iteração; (d) `compute_live_quota_status` ordena por `MAX(id)` enquanto outros usam `ts DESC, id DESC`. | Resolvido (`e02f324`) · `test_accounts_quota.py` |
| **BUG-24** | [predictor.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/predictor.py#L887-L888), [L1332-L1333](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/predictor.py#L1332-L1333), [L2072-L2073](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/predictor.py#L2072-L2073) | `simulate_prompt`, `_compute_active_plans_burndown` e `record_pre_invocation_prediction` chamam `quota.estimate_task_quota_deltas` **sem passar `model_id`**, ignorando completamente a Regressão Ridge calibrada por modelo e usando só a média EWMA do pool. | Resolvido (`6771306`) · `test_predictor.py` |
| **BUG-25** | [insights.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/insights.py#L226-L264) | (a) Pool não calibrado (`None`) é convertido para `100.0` → falsos positivos de `"Folga parada"` (`insight-idle-*`); (b) como ambos os pools sempre vêm no payload, o `if gem_pct is not None and cg_pct is not None` é sempre `True`, tornando o `elif` de `insight-surplus-account` **inalcançável**. | Resolvido (`6771306`) · `test_insights.py` |
| **BUG-26** | [notifications.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/notifications.py#L164), [L413](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/notifications.py#L413) vs [intent.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/intent.py#L319) | `live_advisory` grava timestamp em `"ts"`, mas `notifications.py` lê `"updated_at"` → filtro de expiração de **6 horas** nunca funciona e advisories antigos disparam indefinidamente. | Resolvido (`e0223e7`) · `test_predictive_notifications_and_api.py` |
| **BUG-27** | [views_hoje.js](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/views_hoje.js#L258-L267) vs [quota.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/quota.py#L1341-L1392) | Botões de resolução de anomalia pós-0% enviam apenas `{ resolution }` sem `account_id`, `pool`, `window_type` nem `since_ts` (`anom.exhausted_ts`) → nunca reatribui tasks para a conta de destino e assume sempre `gemini` + `5h`. | Resolvido (`8223ecd`) · `test_views_hoje_planejar_historico_backend_contract` |

## 5.3 Médios (Inconsistências de Contrato, Sincronismo e UX)

| ID | Localização | Causa-Raiz & Impacto | Status / Commit / Teste |
| :--- | :--- | :--- | :--- |
| **BUG-28** | [main.mjs](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/sidecars/hud/main.mjs#L389-L391), [L512-L517](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/sidecars/hud/main.mjs#L512-L517), [queries.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/queries.py#L2077-L2078) | `GET /api/global` ignora `?conversation_id=` enviado pelo frontend (ao contrário do MCP `app_get_dashboard`) → no Side Panel/HUD, `live_advisory` e `latest_chat_behavior` em `globalState` ficam presos ao último chat do DB mesmo quando outro chat está selecionado/fixado. | Resolvido (`bc38404`) · `test_sidecar_api.mjs` |
| **BUG-29** | [views_hoje.js](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/views_hoje.js#L657-L658) | `turns_to_150k` exibido no card do chat atual lê sempre `globalState.predictions.latest_chat_behavior` em vez de `chatState.behavior_forecast` → ao trocar/fixar chat, a estimativa de turnos para `/compact` pertence a outro chat. | Resolvido (`8223ecd`) · `test_views_hoje_planejar_historico_backend_contract` |
| **BUG-30** | [notifications.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/notifications.py#L427-L463), [L596-L605](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/notifications.py#L596-L605) | **Zona cega de contexto (`150k`–`192k`):** `contextForecast` exige `ctx < 150k`, enquanto `contextCompact` exige `>= 75%` de `256k` (`192k`) e só olha `latest_chat` → entre 150k e 192k nenhum alerta de contexto dispara, e chats concorrentes secundários nunca disparam `contextCompact`. | Resolvido (`e0223e7`) · `test_predictive_notifications_and_api.py` |
| **BUG-31** | [notifications.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/notifications.py#L237) | ID `anomaly:<acc>:<pool>:<win>` não tem discriminador temporal → dispensar uma anomalia suprime permanentemente qualquer futura anomalia na mesma conta/pool/janela. | Resolvido (`e0223e7`) · `test_predictive_notifications_and_api.py` |
| **BUG-32** | [bandit.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/bandit.py#L1004-L1057) | `_load_arms_for_query` aplica shrinkage de `context_bucket` apenas a `ewma_cost_usd`, deixando `alpha`/`beta` agregados sobre todos os buckets → falhas em contexto `large` (`>=150k`) ficam diluídas por sucessos em contexto pequeno. | Resolvido (`f9a124e`) · `test_bandit.py` |
| **BUG-33** | [llm_refiner.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/llm_refiner.py#L286), [L531](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/llm_refiner.py#L531) | Para `openai_compatible`, concatena `/v1/chat/completions` e `/v1/models` mesmo quando `endpoint` já termina em `/v1` → gera `/v1/v1/...` (HTTP 404). | Resolvido (`6771306`) · `test_phase3_features.py` |
| **BUG-34** | [views_planejar.js](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/views_planejar.js#L291), [L569](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/views_planejar.js#L569), [L609](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/views_planejar.js#L609) | Simulador Single usa sempre saldo `gemini` hardcoded (mesmo quando recomenda `claude_gpt`); tracks de runway em `Previsão dos ciclos` ignoram `claude_gpt` e fixam o marcador de reset semanal em `left: 90%`. | Resolvido (`8223ecd`) · `test_views_hoje_planejar_historico_backend_contract` |
| **BUG-35** | [views_contas.js](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/views_contas.js#L282), [L343-L345](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/views_contas.js#L343-L345), [L353](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/views_contas.js#L353) | Na aba `Contas`: (a) zoom `24h/7d/30d` muda só o título, sem filtrar blocos do SVG; (b) coluna `Chat / Projeto` não lê `c.primary_chat` (exibe `"—"` na maioria das linhas); (c) sinal de `delta_pct` sai invertido (`80% → 65% (+15.0%)`). | Resolvido (`e37eb1b`) · `test_views_contas_ajustes_overlays_backend_contract` |
| **BUG-36** | [views_ajustes.js](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/views_ajustes.js#L32), [L161](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/views_ajustes.js#L161), [L214](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/views_ajustes.js#L214), [L228-L231](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/views_ajustes.js#L228-L231) | (a) `"Pesquisar modelos novos"` lê `res.prompt` em vez de `res.fallbackPrompt` (nunca copia prompt); (b) badge do catálogo lê `mh.stale` em vez de `mh.ttl_expired` (sempre `"Atualizado"`); (c) `<select id="set-inlineFooterMode">` não tem `<option value="alerts_only">` (padrão do backend fica em branco). | Resolvido (`e37eb1b`) · `test_views_contas_ajustes_overlays_backend_contract` |
| **BUG-37** | [hud.html](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/hud.html#L351) vs [hud_popup.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/sidecars/hud/hud_popup.py#L450), [L589-L599](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/sidecars/hud/hud_popup.py#L589-L599) | No load de `hud.html`, `setMode(currentMode)` chama `pywebview.api.set_mode(...)`, que executa `window.resize()` com as dimensões padrão do modo, sobrescrevendo largura/altura customizadas recém-restauradas de `popupPosition`. | Resolvido (`bc38404`) · `test_hud_full_mode_has_mode_switcher_and_preserves_restored_size` |
| **BUG-38** | [queries.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/queries.py#L165), [L330-L332](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/queries.py#L330-L332), [L1374](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/queries.py#L1374), [L1446](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/queries.py#L1446), [L1892](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/queries.py#L1892) | Inconsistências em `queries.py`: (a) `get_chat_state`/`recent_sessions`/`latest_chat` excluem `subagent_usd_equivalent` do total USD; (b) `kpis.total_savings_quota_pct_5h` converte toda a economia no pool fixo `gemini` com clamp em `100%`; (c) `query_tasks_explorer` não seleciona `step_category` e ignora `offset` em `groups`; (d) `get_prediction_overview` não filtra `is_subagent = 0` ao escolher chat padrão. | Resolvido (`e0223e7`) · `test_phase3_features.py` |

## 5.4 Baixos (Edge Cases, Discrepâncias Menores e Dead Code)

| ID | Localização | Causa-Raiz & Impacto | Status / Commit / Teste |
| :--- | :--- | :--- | :--- |
| **BUG-39** | [insights.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/insights.py#L168), [L316](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/insights.py#L316); [views_hoje.js](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/views_hoje.js#L569); [views_planejar.js](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/views_planejar.js#L276-L277) | (a) `active_chats_behavior` não tem campo `title` → cards de contexto/rework em `insights.py` exibem sempre `"Chat atual"`; (b) KPI `"Acerto de primeira"` usa `first_pass_tasks \|\| total_tasks` (quando `0`, exibe total de tarefas como `"sem retrabalho"`); (c) tabela Batch lê `prompt_preview`/`recommended_model_name` inexistentes (exibe `"Tarefa 1"`, `"Tarefa 2"`). | Resolvido (`6771306`, `8223ecd`) · `test_insights.py`, `test_ui_assets.py` |
| **BUG-40** | [quota.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/quota.py#L1305-L1318), [L2016 vs L1795](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/quota.py#L2016); [accounts.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/accounts.py#L70-L111), [L212-L217](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/accounts.py#L212-L217); [pricing.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/pricing.py#L149) | (a) `detect_post_exhaustion_anomaly` mistura `COUNT(*)` sem `GROUP BY` nem filtro de sucesso; (b) `get_calibration_history` soma `input+output` enquanto inferências ao vivo somam `input+cache_read+output`; (c) `accounts.switch_account` não atualiza `settings.json["activeAccountId"]` e `compute_quota_autonomy_stats` mistura pools `gemini` e `claude_gpt`; (d) `pricing.resolve_model` devolve ID bruto (`normalized`) em vez da chave canônica casada (`cand`), podendo gerar falsos handoffs. | Resolvido (`e02f324`) · `test_accounts_quota.py`, `test_pricing_counterfactual.py` |
| **BUG-41** | [bandit.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/bandit.py#L397-L421), [L1745](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/bandit.py#L1745); [predictor.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/predictor.py#L1727-L1734); [transport.js](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/ui/src/transport.js#L167-L168); [cli_statusline.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/bridge/cli_statusline.py#L15-L73); [db.py](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/db.py#L76-L77), [L497-L622](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/core/db.py#L497-L622) | (a) `update_bandit_state` omite `prompt_preview` no SELECT (fallback L851 morto) e warm-start `orch:claude-opus-5.5+...` não traz effort (resolve para `-low`); (b) `compute_chat_behavior_forecast` passa `rec_unit_usd=0.0` em `compute_kv_cache_breakeven`; (c) `mcpApi.getChat` retorna `globalState` em vez de `chatState`; (d) `cli_statusline` grava snapshot repetido a cada renderização sem deduplicar e classifica `o1/o3/o4` como `gemini`; (e) `SessionStart` ocioso em `hooks.json`; tabela `model_catalog` e colunas `step_latencies_ms_json`/`category_tokens_json` sem uso; `run_90d_rollup` não poda `prediction_runs`/`task_refined_labels`/`checklist_steps`/`hierarchical_feedback`. | Resolvido (`ecc8c79`, `a30829c`, `f9a124e`, `6771306`, `bc38404`) · `test_hooks_bridge.py`, `test_sync_rollup.py`, `test_ui_assets.py` |

## Telemetry Intelligence v2 (2026-12-07)
- **Schema v2**: Added `task_outcome_signals`, `turn_metrics`, `model_health_snapshots`, `account_schedule`, `chat_snoozes`, `file_health_stats`, and `policy_logs`.
- **Core Engines**: `core/diagnostics.py`, `core/scheduler.py`, `core/bandit.py`, `core/context_xray.py`, `core/model_health.py`.
- **UI v2**: Zero-dependency Lucide inline SVG library (`ui/src/icons.js`), 6th dedicated `Diagnóstico` tab (`ui/src/views_diagnostico.js`), surgical enhancements to all 5 existing tabs, zero emojis, zero external URLs, bundle < 1 MiB.
