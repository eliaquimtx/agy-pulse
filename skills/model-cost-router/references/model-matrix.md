---
last_verified: 2026-12-13
ttl_days: 30
environment: Google Antigravity
sources:
  - Artificial Analysis (v5.0.2 Intelligence Index, Coding Agent Index v2.1, Cost per Task)
  - AI Coding Daily Leaderboard (aicodingdaily.com/leaderboard — projetos práticos reais no Antigravity)
  - Terminal-Bench 4.1 (DeepMind / tbench.ai) & OpenRouter/Vertex telemetry (error rates)
  - Google Antigravity changelog (v2.37.0–v2.38.0), pricing & deprecation schedule (Nov–Dez/2026)
  - Google AI Studio / Gemini API (Durable Implicit Caching SSD 04/12/2026) & Anthropic pricing (Dez/2026)
  - Comunidade prática (r/google_antigravity, discuss.ai.google.dev)
---

# Matriz Vigente de Modelos & Effort (Camada Volátil)

> **Regra de manutenção:** Este é o **único** arquivo editado (em lockstep com `model-matrix.json`) quando saem modelos novos, preços mudam ou modelos antigos entram em sunset. Nunca hardcode nomes de modelos em `SKILL.md` ou em outros prompts. Para atualizar, execute `references/refresh-models-protocol.md`.

## Mapeamento Oficial de Tiers (Pool Principal Google — Gemini 4)

| Tier | Papel | Modelo + Effort Principal | Alternativa / Escalação | AA Intel. / Custo Ref.* | Notas de Uso |
| :---: | :--- | :--- | :--- | :---: | :--- |
| **`T1`** | **Arquiteto & Revisor** | **Gemini 4 Neon (High)** | **`T1-Escalação`:** **Gemini 4 Carbon (High)** *(segurança/RLS/vulnerabilidades, migração Classe C ou deadlock após falha do Neon)* · **Neon (Xhigh)** *(teto de raciocínio geral: 61–61,4 pts / ~\$6,44–\$6,86; #3 geral AA v5.0.2 e #1 no Coding Agent Index v2.1)* | 60 pts · ~\$3,74 (`Neon High`)<br>60 pts · ~\$7,76 (`Carbon High`) | `Neon High` empata no índice geral com `Carbon High` pela **metade do custo**. No Coding Agent Index v2.1, `Neon (Xhigh)` lidera (#1 geral: **58,6**; Terminal-Bench 4.1 **65,2%** vs Carbon **55** / **66,2%** e Hydrogen **52**). Reserve `Carbon High` (~37–39,6 min/task, peso ~6× de cota vs Hydrogen) para auditoria de segurança ou causa-raiz profunda quando `Neon` falhar. |
| **`T2`** | **Engenheiro Cirúrgico** | **Gemini 4 Neon (Low)** | **Gemini 4 Hydrogen (High)** para execução de código/features bem especificadas *(84,82 pts, ~\$0,45/prompt, ~8% cota semanal, ~0,10% erro de tool-call)* · **Gemini 4 Neon (Medium)** para debugging denso, RLS/auth ou raciocínio multi-arquivo · **Hydrogen (Xhigh)** *(86,55 pts, ~\$0,87/prompt)* | 44,1 pts · ~\$0,75–\$0,88 (`Neon Low`)<br>51 pts AA / 84,82 Coding · ~\$0,45 (`Hydrogen High`)<br>55 pts · ~\$1,90 (`Neon Med`) | **Separação por tipo de workload:** em **coding prático com spec clara** (AI Coding Daily no Antigravity), `Hydrogen High` entrega score igual/superior ao `Neon Medium` por **~25% menos custo/cota** (~3m41s, 18,75/20 em edge-cases, ~0,00% erro de structured output). Já em **debugging profundo, bug-finding e Terminal-Bench 4.1** (61,2–65,2% vs 57,0%), `Neon Medium/High` continua líder. |
| **`T3`** | **Executor de Volume** | **Gemini 4 Hydrogen (Low)** | Se a tarefa exigir mais fôlego de código, escale para **`T2` (`Hydrogen High` ou `Neon Low`)** — evite `Hydrogen Medium` | 27 pts · ~\$0,29–\$0,37 (`Low`) | Usar **somente** quando o plano já travar caminhos, assinaturas, minutas/copy, UI previsível ou testes boilerplate (~1,3–1,6 min/task). Alinhado ao modo **Orchestrator** do Antigravity (Neon planeja → Hydrogen executa, ~24% menos consumo de cota). Se errar 2× o mesmo teste, escale para `T2`. |
| **`T4`** | **Auxiliar / Subagente** | **UI/Chats:** `Gemini 4 Hydrogen (Low)`<br>**`invoke_subagent`:** alias `flash_lite` *(varreduras/leitura)* | **`invoke_subagent`:** alias `flash` *(browser / pesquisa média)* | Mínimo | Na geração Gemini 4, a linha "Flash" foi substituída pelo **Gemini 4 Hydrogen** (`3.8 Flash` removido em 30/11/2026). Os nomes `flash_lite`/`flash` existem apenas como aliases legados do enum `Model` na tool `invoke_subagent` e já roteiam internamente para o **Gemini 4 Hydrogen**. |

*\*Referência Artificial Analysis v5.0.2 / Coding Agent Index v2.1 (Nov–Dez/2026). No Antigravity, o consumo na janela móvel de 5h + teto semanal é proporcional a tokens de output (`thinking`) + contexto reenviado; o Gemini 4 suporta **apenas cache implícito** (sem cache explícito), dando **95% de desconto** no input em cache (mínimo 4.096 tokens, mantendo modelo + `thinking_level` idênticos). Em **04/12/2026**, o Google lançou **Durable Implicit Caching (SSD)** para Gemini 4: prefixos evictados da RAM persistem em SSD criptografado por até **12h** sem taxa extra (projetos ZDR ficam opt-out). Em **01–03/12/2026** (v2.38.0), o Antigravity executou reset global com pool unificado Gemini 4, liberou Carbon no plano Google AI Pro (\$20/mês) e adicionou medidor de contexto/cota no input; relatos (`r/google_antigravity`, `discuss.ai.google.dev`) ainda apontam drenagem acelerada em sessões longas de Carbon — reforçando `Neon Low`/`Hydrogen Low` e disciplina estrita de cache.*

## Preços Base de Referência (Dez/2026)

- **Gemini 4 Hydrogen:** \$1,50 / 1M input · **\$0,075** cached · \$7,50 / 1M output (incl. thinking) · 1M ctx *(único Gemini 4 com free tier)*
- **Gemini 4 Neon:** \$3,00 / 1M input *(non-global \$3,30)* · **\$0,15** cached · \$15,00 / 1M output (incl. thinking) · 1M ctx
- **Gemini 4 Carbon:** \$4,00 / 1M input · **\$0,20** cached · \$20,00 / 1M output (incl. thinking) · 1M ctx *(preço cheio vigente desde **01/12/2026** após fim do introdutório \$2/\$10; suporta apenas `low`/`medium`/`high` — **sem `xhigh`**)*
- **Claude Sonnet 5.5 (pool parceiro):** \$2,00 / 1M input · **\$0,10** cached · \$10,00 / 1M output (incl. adaptive thinking) · 1M ctx *(AA Intel: ~55–56 max / ~41 base)*
- **Claude Opus 5.5 (pool parceiro):** \$4,00 / 1M input · **\$0,20** cached · \$20,00 / 1M output (incl. adaptive thinking) · 1M ctx *(AA Intel: ~59 max)*

## Combinações Pareto-Dominadas (NÃO recomendar)

Estes pares gastam mais (ou igual) entregando **menos inteligência** que outro ponto da tabela acima:
- **`Hydrogen Medium`** (41 pts, ~\$0,80, ~4,0 min) → substituído por **`Neon Low`** (44,1 pts, ~\$0,75–\$0,88, ~3,7 min) ou **`Hydrogen High`** em coding prático.
- **`Carbon Low`** (54 pts, **~\$7,19** a preço cheio \$4/\$20 [antes ~\$2,94], ~29,9 min) → substituído por **`Neon Medium`** (54,9–55 pts, ~\$1,90, ~8,3 min) ou **`Hydrogen High/Xhigh`**.
- **`Carbon Medium`** (58 pts, ~\$6,59, ~28,1 min) → substituído por **`Neon High`** (59,6–60 pts, ~\$3,74).

> **Nota sobre `Hydrogen High` e `Hydrogen Xhigh`:** Em benchmarks acadêmicos de raciocínio puro (AA Intelligence Index), o excesso de *thinking tokens* torna ambos próximos/inferiores ao `Neon Medium` (51/54 pts vs 55 pts). Porém, em **coding prático no Antigravity** (AI Coding Daily: 84,82 pts / \$0,45 e 86,55 pts / \$0,87; ~0,10% erro de tool-call), ambos superam a fronteira de custo-benefício do `Neon Medium/High` — por isso foram promovidos a ativos em **`T2`** para coleta empírica no bandit `HierTS`.

## Pool Restrito de Parceiros, Modelos Externos & Depreciação (Sunset)

- **Claude Opus / Sonnet 5.5 (Anthropic):** operam em **pool semanal separado e muito restrito** no Antigravity (relatos de comunidade na v2.37.0 apontam drenagem de até 100% da cota de 5h e ~50% da semanal em um único turno ao trocar de modelo no meio da sessão, com erro `Third-party quota reached`). **Não incluir na rota padrão** — usar apenas sob pedido explícito do usuário ou como *second opinion* pontual em sessão limpa.
- **Lançamentos externos de Nov/2026 ausentes no seletor nativo do Antigravity:** **Claude Fable 5.2** (AA Intel até **65**; \$8 / \$0,20 cached / \$40 out · 1M ctx; Coding Agent ~58+) e **GPT-6.2 Astra/Sol** (AA Intel **57–62**) competem no topo do ranking, mas **não** integram o seletor nativo do Antigravity em 05/12/2026 (uso apenas via API/harnesses externos).
- **Legado Google / Claude (mantido apenas em `model-matrix.json` com `status: "legacy"`/`"sunset"` para telemetria histórica de custos):** `Gemini 3.5 Flash-Lite/Flash`, `Gemini 3.1 Pro`, `Gemini 3 Flash/Pro`, `Gemini 2.5 Flash-Lite/Flash/Pro`, `Claude Haiku 4.5`.
- **Sunset concluído no Antigravity em 30/11–01/12/2026 (removidos do seletor; não usar):**
  - **Gemini 4 Argon** *(removido do seletor em 30/11/2026; depreciado em 01/12/2026; a partir de 15/12/2026 chamadas na Gemini API serão roteadas automaticamente para `gemini-4-carbon` com cobrança de Carbon — migre manualmente para `gemini-4-carbon` ou `gemini-4-neon`)*
  - **Gemini 3.8 Flash**
  - **Claude Opus 4.6 / Sonnet 4.6**
  - **GPT-OSS-120b**
- **`T1` em execução mecânica:** não rodar minutas, JSX repetitivo ou testes boilerplate em `Neon High` ou `Carbon High`.
