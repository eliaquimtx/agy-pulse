# Playbook Econômico de Modos Pesados (100% Opt-In do Usuário)

> **Regra de ouro:** Leia e aplique este guia **SOMENTE** quando o usuário invocar explicitamente uma das ferramentas abaixo ou perguntar qual modo pesado vale a pena usar. No dia a dia, permaneça no fluxo enxuto (`brainstorming` → `writing-plans` → Execução Nativa em Blocos).

---

## 1. Elephant-Goldfish Model (`EGM` — plugin `egm`)
- **Perfil de custo:** Alto no planejamento (5× a 12× o custo de `brainstorming` + 1 `builder-check`, pois `/egm-review` dispara 5 estágios com múltiplos subagentes *Goldfish* em contexto zero).
- **Quando compensa o ROI:** Arquitetura estrutural irreversível, domínios críticos (LGPD, billing, segurança clínica, motores multi-produto) onde um erro descoberto na implementação custaria dezenas de turnos de retrabalho.
- **Como economizar cota usando EGM:**
  1. **Modo Cirúrgico (Estágio Único):** em vez de rodar `/egm-brainstorm` → `/egm-draft` → `/egm-review` completo, faça o design no `brainstorming` normal e acione apenas **1 estágio** do `/egm-review` (ex.: `implementation` / Stage 9 *Implementation Readiness*) para estressar o doc antes do código.
  2. **Ponte para Execução Barata:** transforme a spec aprovada pelo EGM em um plano do `writing-plans` fatiado por Tiers (`T2`/`T3`) em sessão limpa — nunca execute a implementação dentro da mesma conversa gigante do Elephant!

## 2. `subagent-driven-development` (SDD)
- **Perfil de custo:** Alto (1 subagente implementador fresco + 1 subagente revisor por tarefa + review final da branch).
- **Quando compensa:** Planos grandes (6+ tarefas independentes) onde você precisa de isolamento estrito e gate de qualidade tarefa a tarefa sem intervenção manual.
- **Como economizar cota no SDD:**
  - Mapeie o `Model` do subagente conforme o Tier da tarefa (usando `references/model-matrix.md`): `T3`/`T2` para o implementador, `T4` (`flash`) para tarefas de leitura/pesquisa, e reserve `T1` apenas para o **review final da branch** (ou tarefas críticas de segurança/SQL).
  - Aplique o **Circuit Breaker de 2 falhas** no loop de correção antes de escalar o tier do implementador.

## 3. `/swarm` e `/teamwork`
- **Perfil de custo:** Muito Alto (*Quota Heavy*: N workers paralelos + verifier + narrator + monitor; cada post do board é lido por todos os membros).
- **Quando compensa:** Demandas grandes que paralelizam de verdade em **arquivos/repositórios sem colisão** (ex.: backend de um repo + frontend de outro, ou migração em lote de 10+ telas independentes). Nunca use para refactor acoplado num mesmo conjunto de funções.
- **Pulo do gato crítico de economia no `/swarm`:**
  - Por padrão, `native_swarm` roda **todos os workers no modelo da sessão** e proíbe o coordenador de trocar sem sua ordem. Se você abrir `/swarm` em `T1`, 6 workers em `T1` drenam a janela de 5h rapidamente.
  - **Diretiva recomendada para o usuário passar ao abrir o swarm:**
    > *"Use `T1`/`T2` (da model-matrix vigente) no coordenador e no verifier; fixe `T3` nos workers de UI, minutas e testes unitários; mantenha o swarm enxuto (1 worker por frente sem colisão) e mate cada worker assim que landar o trabalho."*

## 4. `/boost`
- **Perfil de custo:** Médio-Alto (raciocínio profundo + múltiplas perspectivas numa única conversa).
- **Quando compensa:** Destravar 1 problema técnico denso, bug cabeludo ou trade-off arquitetural complexo sem precisar coordenar vários agentes.
- **Como economizar:** Use `/boost` para fechar o diagnóstico/plano, grave a decisão em arquivo, e troque para `T2`/`T3` em chat limpo (ou após `/compact`) na hora de codar o resto.
