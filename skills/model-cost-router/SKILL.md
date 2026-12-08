---
name: model-cost-router
description: Otimiza custo-benefício real de tokens e cota (Cost per Resolved Task) no Antigravity usando 4 Tiers funcionais abstratos desacoplados de nomes de modelos. Use ao criar planos de implementação (writing-plans), executar ou concluir blocos de um plano (Bloco/Block) para emitir o handoff automático, decidir qual modelo/effort usar em cada bloco de tarefa, aplicar hand-off econômico entre planejamento e execução, gerenciar cache de prompt / limites de contexto (/compact vs. Novo Chat), ou quando o usuário pedir para pesquisar modelos recentes, avaliar custo-benefício (Artificial Analysis + comunidade) ou recalibrar/atualizar a matriz de modelos após novos lançamentos ou depreciações.
---

# Model Cost Router — Roteamento Econômico por Tarefa, Cache & Recalibração

## Princípio Central: Custo por Tarefa Resolvida (Pareto Frontier)

Nunca escolha modelo olhando apenas para o **preço por token**. Em agentes de código, tokens de raciocínio (`thinking`) contam como output (frequentemente **100×** o preço de input em cache e **5×** o de input frio), e cada erro força um novo turno reenviando todo o histórico (*Small Model Retry Tax*).

$$\text{Custo Real} = \frac{\sum (\text{Turnos} \times \text{Contexto} + \text{Thinking} + \text{Retries})}{\text{Tarefas Verificadas de 1ª}}$$

Um modelo mais inteligente em esforço `low` que acerta na 1ª tentativa frequentemente custa **menos** (em dinheiro e em % da janela de cota) do que um modelo menor em `medium`/`high` que entra em loop de correção — e **nunca** use uma combinação Pareto-dominada listada em `references/model-matrix.md`.

---

## Camada Estável: Os 4 Tiers Funcionais Abstratos

As regras abaixo **nunca** mencionam nomes de modelos específicos. Para mapear cada Tier ao modelo + effort vigente hoje:
1. **Camada 1 (Evidência Real do Projeto — preferencial quando disponível):** ao iniciar `writing-plans`, `brainstorming` ou escolha de bloco, chame a tool MCP `agy-pulse_get_routing_profile(project_name=...)` para obter recomendações empíricas do Bandit por arquétipo, maturidade (`learning`/`partial`/`reliable`) e estimativa de `% da cota 5h` por turno;
2. **Camada 2 (Prior / Fallback):** leia **`references/model-matrix.md`** sempre que a maturidade empírica for `learning` ou o MCP estiver indisponível.

| Tier | Papel Funcional | Quando usar |
| :---: | :--- | :--- |
| **`T1`** | **Arquiteto & Revisor** | Design Docs, Planos de Implementação cirúrgicos (`writing-plans`), auditoria de segurança/RLS, deadlocks algorítmicos e code review final do diff da branch. Usado **1× por fase**. Inclui rota **`T1-Escalação`** para segurança crítica ou deadlock após falha de `T1` padrão. |
| **`T2`** | **Engenheiro Cirúrgico** | Migrations SQL + rollbacks + triggers/RLS, auth/tokens S2S, máquinas de estado, integração multi-arquivo e debugging não-trivial. Zona onde **modelo forte em `low`/`medium`** vence modelo menor com retries. |
| **`T3`** | **Executor de Volume** | CRUD previsível com interface travada no plano, componentes React/UI bem especificados, testes unitários repetitivos, geração de minutas/copy/presets/fixtures. Zona de máxima velocidade e mínimo gasto de cota. |
| **`T4`** | **Auxiliar / Subagente** | Pesquisas read-only, leitura de documentação, inspeção de logs, automação de browser e verificações isoladas (`flash` / `flash_lite`). |

---

## Economia de Prompt Cache, Contexto & Handoff (`/compact` vs. Novo Chat)

### O que quebra o KV Prompt Cache (100% cache miss)
1. **Trocar de modelo** no meio da conversa.
2. **Trocar o `thinking_level`** (`low` ↔ `medium` ↔ `high`) **mesmo mantendo o mesmo modelo**.
3. **Executar `/compact`** (reescreve o prefixo do histórico em resumo, invalidando o cache + custo de sumarização).
4. **Ociosidade acima do TTL** do provedor.

### Regras Operacionais de Cache & Janela de Contexto

1. **Imutabilidade dentro do bloco (Anti-Switching-Penalty):**
   - Agrupe tarefas contíguas do mesmo Tier em blocos (ex.: `Bloco 1 [T2]` → `Bloco 2 [T3]` → `Bloco 3 [T1]`).
   - **Nunca** alterne modelo nem `thinking_level` entre tarefas curtas no meio de um mesmo chat quente.
   - **Break-even de troca para baixo no mesmo chat** (`T2` → `T3` sem compactar): só compensa se o bloco restante gerar output+thinking relevante (\(\gtrsim 0{,}18 \times C\), na prática **> 6–8 turnos** de volume) **sem** risco de retries extras. Para blocos curtos (< 5–6 turnos), **mantenha o modelo atual no cache**.
   - **Nunca suba de Tier em chat inchado** (`T3` → `T2`/`T1` com contexto grande): você pagaria *cold prefill* caro em cima de logs sujos do executor. Abra **Novo Chat**.

2. **Limites práticos da janela de contexto (Cache vs. *Context Rot*):**
   - **Zona Verde (`< 120k–150k tokens` ou 1 bloco médio de ~10–20 tool calls):** **mantenha o chat quente no cache. NÃO dê `/compact` cedo** (compactar antes da hora desperdiça o desconto de cache de 90%–95% e gera regressão comportamental nos ~5 turnos seguintes).
   - **Zona Amarela (`150k–180k tokens` ou ~25–35 turnos pesados):** finalize a tarefa atômica atual e prepare handoff limpo.
   - **Zona Vermelha (`> 180k–220k tokens` ou sinais de *context rot* — esquecer regras, repetir erros simples):** **pare de esticar o chat**; custo cresce em \(C^{2.5}\) e a taxa de retries dispara.
   - **Monitoramento visual de contexto (opcional, 0 tokens por refresh):**
     - **Antigravity CLI (`agy`):** nativo via `/context` e `/usage`.
     - **Antigravity 2.0 Desktop (App):** plugin sidecar comunitário **`Context Usage`** ([dimitr-io/antigravity-desktop-context](https://github.com/dimitr-io/antigravity-desktop-context)) — exibe o breakdown exato de tokens na barra lateral direita lendo apenas o banco local (sem patch no Electron, sem CDP e sem OAuth):
       - **Windows (PowerShell):** `git clone https://github.com/dimitr-io/antigravity-desktop-context.git "$HOME\.gemini\config\plugins\desktop-context"`
       - **macOS / Linux:** `git clone https://github.com/dimitr-io/antigravity-desktop-context.git ~/.gemini/config/plugins/desktop-context`
       - Requer Python 3 no `PATH`. Após clonar, reinicie o Antigravity 2.0 e ative **Context Usage** em **Customizations → Installed**. Para acompanhar a cota oficial de 5h/semanal, use **Settings → Quotas**.

3. **Novo Chat com Arquivo de Plano > `/compact` em fronteiras:**
   - **Fronteira de fase, bloco independente ou mudança de repositório** (ex.: `T1` Design/Plano → `T2` Execução; ou Repo A → Repo B): **SEMPRE abra Novo Chat** com um mini-prompt copiável apontando para Design Doc + Plano + Bloco alvo + Tier. Custa ~\$0,02–\$0,04 de *cold prefill*, tem **zero *context rot***, zero perda silenciosa por resumo e **penalidade zero** ao trocar de modelo/effort.
   - **Quando usar `/compact`:** apenas no **meio de um mesmo bloco inseparável** que bateu na zona amarela/vermelha antes de terminar.
   - **Regra dos 2 `/compact`:** nunca encadeie mais de **2 `/compact`** no mesmo chat — no 3º o resumo cumulativo já degradou detalhes críticos; migre para **Novo Chat**.

4. **Emissão Automática de Codeblock de Handoff (obrigatório em toda troca de modelo/chat):**
   - **Regra de 1 Feature = 1 Worktree + 1 Branch + 1 PR:** Novo Chat **não** significa novo worktree nem nova branch. Todos os blocos sequenciais de uma mesma feature no mesmo repositório devem continuar no **mesmo worktree** e empilhar commits na **mesma branch** (gerando 1 única PR no final). Só use worktree separado para features rodando **em paralelo** simultaneamente.
   - Sempre que você **finalizar um plano**, **concluir um Bloco** cujo próximo passo pede troca de Tier/modelo ou Novo Chat, **atingir a Zona Amarela/Vermelha (`150k+`)**, ou **acionar o Circuit Breaker de 2 falhas**, emita **automaticamente** ao final da resposta:
     1. Uma linha indicando o **Modelo + Effort** recomendado (mapeado na hora via `references/model-matrix.md`); e
     2. Um **bloco de código `text` copiável** (6–10 linhas) pronto para colar no Novo Chat contendo obrigatoriamente:
        - **Worktree (caminho absoluto exato)** e **Branch** da feature — deixando explícito se o agente deve **criar a branch** (1º bloco) ou **continuar na mesma worktree/branch** (blocos seguintes, nunca criar branch/PR paralela para a mesma feature; se o Antigravity auto-abrir outro worktree novo, operar no caminho do worktree indicado ou avisar em 1 linha caso o sandbox bloqueie acesso fora do workspace);
        - Bloco e Tasks alvo + repositório;
        - Caminhos absolutos do **Design Doc** e do **Plano** (com intervalo de linhas do bloco, se aplicável);
        - **Estado já pronto:** commits/SHAs recentes ou pré-requisitos já validados;
        - **Guardrails/skills obrigatórios** daquele bloco (ex.: migration + rollback, boundary tests).

5. **Circuit Breaker de 2 Falhas (Anti-Retry-Tax):**
   - Se um executor em `T3` falhar **2 vezes seguidas** no mesmo erro de tipo, teste ou SQL, **pare imediatamente**, recomende escalar aquele bloco para `T2` em chat limpo (ou `T1` se for falha de design) e já entregue o **codeblock `text` de handoff** com o erro exato e os arquivos tocados.

6. **Verificação de Obsolescência (TTL de 30 dias):**
   - Sempre que ler `references/model-matrix.md`, confira `last_verified`.
   - Se passaram mais de `ttl_days` (30 dias) ou se um modelo listado entrou em sunset, avise em **1 linha** e ofereça rodar `references/refresh-models-protocol.md`.

---

## Regra Estrita Anti-Intrusão (Dia a Dia vs. Modos Pesados)

- **Padrão do dia a dia (sempre):** `brainstorming` → `writing-plans` (com Blocos por Tier) → **Execução Nativa por Blocos** (1 bloco relevante = 1 chat limpo) → revisão final `T1`.
- **Modos pesados são 100% OPT-IN do usuário:** **NUNCA** invoque nem fique empurrando automaticamente **EGM (`egm`)**, **`subagent-driven-development`**, **`/swarm`**, **`/teamwork`** ou **`/boost`** no dia a dia.
- Só consulte **`references/heavy-modes-playbook.md`** quando o **usuário pedir explicitamente** um desses modos (ou perguntar qual ferramenta pesada vale a pena usar em uma demanda grande).

---

## Sub-Skill Interna: Pesquisar Modelos Recentes & Recalibrar Matriz

Acione este fluxo sempre que o usuário pedir:
- *"pesquisa modelos recentes"* / *"saiu modelo novo da Google/Anthropic/OpenAI"*
- *"atualiza/recalibra a matriz de modelos"* / *"reavalia custo-benefício dos modelos"*
- ou quando o usuário aceitar o aviso de TTL expirado (> 30 dias).

**Procedimento obrigatório:** Leia e execute integralmente **`references/refresh-models-protocol.md`**, atualizando em lockstep `references/model-matrix.md` e `references/model-matrix.json` após aprovação do resumo comparativo pelo usuário.

> **Telemetria ao vivo (`agy-pulse`):** Quando disponíveis via MCP, consulte `agy-pulse_get_usage_summary` e `agy-pulse_get_recommendation` para enriquecer o roteamento de Tiers com dados reais de custo, cache hit e cota ativa.
