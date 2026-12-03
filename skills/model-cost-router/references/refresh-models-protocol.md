# Sub-Skill: Protocolo de Pesquisa e Recalibração de Modelos (`--refresh-models`)

Use este protocolo sempre que:
- Um novo modelo for lançado (Google Gemini, Anthropic Claude, OpenAI, etc.) ou passar a ficar disponível no Antigravity;
- Um modelo vigente entrar em depreciação/sunset (como ocorreu com o Argon);
- O campo `last_verified` em `references/model-matrix.md` tiver mais de `ttl_days` (30 dias);
- O usuário pedir explicitamente para reavaliar custo-benefício e atualizar a matriz.

---

## Passo 1 — Levantamento de Fontes Reais (Rodar buscas em paralelo)

Execute buscas web paralelas cobrindo obrigatoriamente **4 eixos** (nunca use memória estática do modelo para preços ou benchmarks!):

1. **Disponibilidade e Changelog do Antigravity:**
   - Buscar modelos ativos, esforços suportados (`low`/`medium`/`high`/`xhigh`), mudanças de cota (janela de 5h / semanal) e modelos em sunset no Antigravity (`antigravity.google/docs/changelog.md` + busca recente).
2. **Benchmarks Independentes (Artificial Analysis & Coding Leaderboards):**
   - Buscar no **Artificial Analysis** (Coding Agent Index, Intelligence Index, Cost per Task, Token Efficiency / Thinking Tokens, Speed) + SWE-bench / Terminal-Bench / LiveCodeBench.
3. **Custo Real por Tarefa Resolvida (Pareto Frontier):**
   - Comparar explicitamente **preço por token** vs. **custo real por tarefa resolvida** (incluindo *thinking tokens* e taxa de sucesso na 1ª tentativa).
   - Testar sempre a hipótese-chave: *"O modelo mais inteligente em `low` está mais barato e eficiente por tarefa do que o modelo menor em `medium`/`high`?"*
4. **Experiência Prática da Comunidade:**
   - Buscar relatos recentes em `r/google_antigravity`, fóruns de desenvolvedores e comparativos práticos sobre consumo real da janela de 5h, bugs de loop/alucinação em esforço baixo e retorno decrescente em esforços máximos (`xhigh`/`max`).

---

## Passo 2 — Síntese & Critérios de Alocação nos 4 Tiers

Mapeie os resultados encontrados para os **4 Tiers estáveis** sem alterar a definição dos Tiers em `SKILL.md`:

- **`T1` (Arquiteto & Revisor):** maior pontuação em raciocínio arquitetural e Coding Agent Index sem cair na zona de retorno decrescente extremo (`xhigh` só se houver ganho comprovado).
- **`T2` (Engenheiro Cirúrgico):** melhor ponto na fronteira de Pareto para **código multi-arquivo e alta confiabilidade** (priorizar modelo de alta inteligência em `low`/`medium` que minimize *retry tax*).
- **`T3` (Executor de Volume):** menor custo real por tarefa com taxa de acerto aceitável em **tarefas 100% especificadas** (CRUD, UI, testes, copy/minutas).
- **`T4` (Auxiliar / Subagente):** menor latência e menor impacto em cota para leitura, pesquisa e browser.

---

## Passo 3 — Validação com o Usuário e Atualização Cirúrgica

1. Apresente ao usuário um resumo enxuto contendo:
   - O que mudou desde a última `last_verified` (novos modelos, quedas de preço, modelos em sunset).
   - Tabela comparativa *Antes × Proposta Nova* para `T1..T4` com os números encontrados e justificativa por **Custo por Tarefa Resolvida**.
2. Com o OK do usuário (ou diretamente se ele já pediu *"pesquisa e já atualiza"*):
   - Atualize **em lockstep** tanto `references/model-matrix.md` quanto `references/model-matrix.json` (atualizando `last_verified` para a data atual, a tabela/mapa de Tiers, preços de referência e status `sunset`/`pareto_dominated`).
   - **Nunca** altere nomes de modelos dentro de `SKILL.md`, `writing-plans`, `brainstorming` ou `subagent-driven-development`.
