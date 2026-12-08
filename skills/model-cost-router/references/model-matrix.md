---
last_verified: 2026-11-27
ttl_days: 30
environment: Google Antigravity
sources:
  - Artificial Analysis (v5.0.1 Intelligence Index, Coding Agent Index, Cost per Task)
  - Google Antigravity docs, pricing & deprecation schedule (Nov/2026)
  - Comunidade prática (r/google_antigravity, discuss.ai.google.dev, OrcaRouter benchmarks)
---

# Matriz Vigente de Modelos & Effort (Camada Volátil)

> **Regra de manutenção:** Este é o **único** arquivo editado quando saem modelos novos, preços mudam ou modelos antigos entram em sunset. Nunca hardcode nomes de modelos em `SKILL.md` ou em outros prompts. Para atualizar, execute `references/refresh-models-protocol.md`.

## Mapeamento Oficial de Tiers (Pool Principal Google — Gemini 4)

| Tier | Papel | Modelo + Effort Principal | Alternativa / Escalação | AA Intel. / Custo Ref.* | Notas de Uso |
| :---: | :--- | :--- | :--- | :---: | :--- |
| **`T1`** | **Arquiteto & Revisor** | **Gemini 4 Neon (High)** | **`T1-Escalação`:** **Gemini 4 Carbon (High)** *(segurança/RLS/vulnerabilidades, migração Classe C ou deadlock após falha do Neon)* · **Neon (Xhigh)** *(teto de raciocínio geral: 61–62 pts / ~\$6,44)* | 60 pts · ~\$3,74 (`Neon High`)<br>60 pts · ~\$7,76 (`Carbon High`) | `Neon High` empata no índice geral com `Carbon High` pela **metade do custo** e vence no Coding Agents Index (~59). Reserve `Carbon High` para auditoria de segurança (88,2% SEC-bench Pro / 71% CWE-bench) ou causa-raiz profunda quando `Neon` falhar. |
| **`T2`** | **Engenheiro Cirúrgico** | **Gemini 4 Neon (Low)** | **Gemini 4 Neon (Medium)** para lógica multi-arquivo densa, RLS/auth ou debugging complexo | 44 pts · ~\$0,75 (`Low`)<br>55 pts · ~\$1,90 (`Med`) | **Pontos ótimos da fronteira de Pareto:** `Neon Low` vence `Hydrogen Med` (44/\$0,75 vs 41/\$0,80); `Neon Medium` vence `Hydrogen High`, `Hydrogen Xhigh` e `Carbon Low` em score, velocidade e custo. |
| **`T3`** | **Executor de Volume** | **Gemini 4 Hydrogen (Low)** | Se a tarefa exigir mais raciocínio, **pule direto para `T2` (`Neon Low`)** — não use `Hydrogen Med/High/Xhigh` | 27 pts · ~\$0,29 (`Low`) | Usar **somente** quando o plano já travar caminhos, assinaturas, minutas/copy, UI previsível ou testes boilerplate. Se errar 2× o mesmo teste, escale para `T2`. |
| **`T4`** | **Auxiliar / Subagente** | **UI/Chats:** `Gemini 4 Hydrogen (Low)`<br>**`invoke_subagent`:** alias `flash_lite` *(varreduras/leitura)* | **`invoke_subagent`:** alias `flash` *(browser / pesquisa média)* | Mínimo | Na geração Gemini 4, a linha "Flash" foi substituída pelo **Gemini 4 Hydrogen** (`3.8 Flash` encerra em 30/11/2026). Os nomes `flash_lite`/`flash` existem apenas como aliases legados do enum `Model` na tool `invoke_subagent` e já roteiam internamente para o **Gemini 4 Hydrogen**. |

*\*Referência Artificial Analysis v5.0.1 (Nov/2026). No Antigravity, o consumo na janela móvel de 5h + teto semanal é proporcional a tokens de output (`thinking`) + contexto reenviado; implicit caching no Gemini 4 dá **95% de desconto** no input em cache (mínimo 4.096 tokens, mantendo modelo + `thinking_level` idênticos).*

## Preços Base de Referência (Nov/2026 → Dez/2026)

- **Gemini 4 Hydrogen:** \$1,50 / 1M input · **\$0,075** cached · \$7,50 / 1M output (incl. thinking)
- **Gemini 4 Neon:** \$3,00 / 1M input · **\$0,15** cached · \$15,00 / 1M output (incl. thinking)
- **Gemini 4 Carbon:** \$4,00 / 1M input · **\$0,20** cached · \$20,00 / 1M output *(preço introdutório \$2/\$10 encerra em **30/11/2026**; preço cheio vigora em **01/12/2026**)*

## Combinações Pareto-Dominadas (NÃO recomendar)

Estes pares gastam mais (ou igual) entregando **menos inteligência** que outro ponto da tabela acima:
- **`Hydrogen Medium`** (41 pts, \$0,80, 4,0 min) → substituído por **`Neon Low`** (44 pts, \$0,75, 3,7 min).
- **`Hydrogen High`** (51 pts, \$1,87, 9,0 min) → substituído por **`Neon Medium`** (55 pts, \$1,90, 8,3 min).
- **`Hydrogen Xhigh`** (54 pts, \$3,16, 14,7 min) → substituído por **`Neon Medium`** (55 pts, \$1,90, 8,3 min).
- **`Carbon Low`** (54 pts, \$2,94, 29,9 min) → substituído por **`Neon Medium`** (55 pts, \$1,90, 8,3 min).
- **`Carbon Medium`** (58 pts, \$6,59, 28,1 min) → substituído por **`Neon High`** (60 pts, \$3,74).

## Pool Restrito de Parceiros, Outros Modelos Google & Depreciação (Sunset)

- **Claude (Anthropic — pool `claude_gpt`, catalogados em Tiers para telemetria/custo):**
  - **`T1`:** `Claude Opus 5.5` (Low/Med/High/Xhigh — \$15/\$1,50/\$75 por 1M) e `Claude Sonnet 5.5` (High/Xhigh — \$3/\$0,30/\$15 por 1M).
  - **`T2`:** `Claude Sonnet 5.5` (Low/Medium — \$3/\$0,30/\$15 por 1M).
  - **`T3`:** `Claude Haiku 4.5` (\$1/\$0,10/\$5 por 1M).
  - *Nota de cota:* operam em **pool semanal separado e mais restrito** no Antigravity; continuam contabilizados em custo/tier/Bandit quando usados, mas a rota padrão continua priorizando o pool Google Gemini.
- **Outros modelos Google (catalogados em Tiers para telemetria/custo — janela oficial 1.048.576 tokens):**
  - **`T4`:** `Gemini 3.5 Flash-Lite` (\$0,30/\$0,03/\$2,50 por 1M, lançado Jul/2026) e `Gemini 2.5 Flash-Lite` (\$0,10/\$0,01/\$0,40).
  - **`T3`:** `Gemini 3.5 Flash` (\$1,50/\$0,15/\$9,00 por 1M, lançado Mai/2026), `Gemini 3 Flash` (\$0,50/\$0,05/\$3,00) e `Gemini 2.5 Flash` (\$0,30/\$0,03/\$2,50).
  - **`T2` / `T1`:** `Gemini 3.1 Pro` / `Gemini 3 Pro` (`T2` padrão, `T1` em `high` — \$2,00/\$0,20/\$12,00) e `Gemini 2.5 Pro` (`T2` — \$1,25/\$0,125/\$10,00). *(Nota: a Google pulou `Gemini 3.5 Pro` e foi direto para `Gemini 4`.)*
- **Sunset oficial no Antigravity em 30/11/2026 (não usar em novos planos; mantidos precificados apenas para histórico):**
  - **Gemini 4 Argon**
  - **Gemini 3.8 Flash**
  - **Claude Opus 4.6 / Sonnet 4.6**
  - **GPT-OSS-120b**
- **`T1` em execução mecânica:** não rodar minutas, JSX repetitivo ou testes boilerplate em `Neon High` ou `Carbon High`.
