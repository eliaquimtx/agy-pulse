<p align="center">
  <img src="assets/logo.svg" alt="Agy Pulse" width="84" />
</p>

<h1 align="center">Agy Pulse</h1>

<p align="center">
  <strong>Telemetria local, HUD de contexto em 2 níveis, controle de cota multi-conta e roteamento inteligente de modelos para o Google Antigravity.</strong>
</p>

<p align="center">
  <strong>Português (Brasil)</strong> · <a href="README.en.md">English</a>
</p>

<p align="center">
  <a href="https://github.com/eliaquimtx/agy-pulse/releases"><img src="https://img.shields.io/github/v/release/eliaquimtx/agy-pulse?label=release" alt="Última Release" /></a>
  <img src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS-blue" alt="Windows e macOS" />
  <img src="https://img.shields.io/badge/privacy-100%25%20local-brightgreen" alt="100% Local" />
</p>

---

## O que é o Agy Pulse?

O **Agy Pulse** é um plugin **100% local** para o **Google Antigravity** que funciona como o painel de controle completo do seu uso de IA.

Ele acompanha automaticamente quanto contexto cada chat está consumindo, prevê quando sua cota de 5 horas ou semanal vai acabar, ajuda você a gerenciar até **3 contas** sem precisar ficar adivinhando qual usar, e recomenda o modelo com melhor custo-benefício para cada tarefa — tudo rodando direto na sua máquina, sem enviar seus prompts, projetos ou histórico para nenhum servidor externo.

---

## O que ele faz

### 1. Três interfaces sincronizadas em tempo real
- **Painel Lateral (`aux_pane`):** integrado dentro do próprio Antigravity, acompanhando o chat ativo.
- **Popup HUD Flutuante (`Ctrl+Alt+P`):** janela compacta ou completa sempre à mão para checar cota, contexto e trocar de conta em 1 clique.
- **Dashboard Global:** painel completo com modo **Simples** (cartões essenciais personalizáveis) e modo **Completo** com 6 abas:
  - **Hoje:** resumo do dia, autonomia das contas, contexto do chat ativo, tarefas recentes e ações recomendadas.
  - **Planejar:** simulador de custo/tokens/duração antes de enviar um prompt, fronteira de Pareto, **Matriz de Modelos** enriquecida (catálogo + dados reais com atualização por IA segura para OTA) e histórico de análises.
  - **Histórico:** evolução de gastos, tokens, cache hit e tarefas concluídas ao longo do tempo.
  - **Contas:** controle multi-conta, calibração de cota em 1 clique, linha do tempo de ciclos e previsão de autonomia.
  - **Diagnóstico:** anatomia de desperdício, saúde/drift dos modelos, consultor de chat e hábitos de uso.
  - **Ajustes:** tema, alertas, sons, notificações do sistema, refinador opcional de IA e atualizações do plugin.

### 2. Monitor de Contexto e Rodapé Inline (Zero Tokens Extras)
- Mostra em tempo real o nível de ocupação da janela de contexto do chat aberto e avisa antes de atingir a faixa ideal de `/compact`.
- Opcionalmente exibe um rodapé discreto ao final de cada resposta no chat (`inlineFooterMode`) com resumo de custo, contexto e alertas — sem injetar nada no prompt do modelo (`systemMessage: ""`, **0 tokens extras**).

### 3. Gestão Passiva de Múltiplas Contas e Cota (5h / Semanal)
- Acompanha até **3 contas** de forma passiva, sem capturar tokens de autenticação nem consultar endpoints privados.
- **Troca rápida:** alternância de conta ativa em 1 clique no Popup ou Dashboard.
- **Cota acabou → Trocar conta:** registra o esgotamento da janela atual e muda automaticamente para a próxima conta disponível.
- **Calibração em 1 clique:** informe sua porcentagem atual de cota (5h ou semanal) quando quiser; resets de janela são detectados e tratados automaticamente.
- **Autonomia combinada:** estima horas ativas de trabalho por conta e autonomia total combinada.

### 4. Simulador de Prompt, Matriz de Modelos & Suíte Integrada de Skills
- Estima custo equivalente em USD, tokens, duração e risco de retrabalho **antes** de rodar uma tarefa.
- **Matriz de Modelos Enriquecida (`Planejar → Matriz de Modelos`):** combina preços e priors de benchmark com sua telemetria real local (taxa de acerto de 1ª, `% cota 5h / turno`, teto empírico de contexto e amostras) e suporta atualização guiada por IA segura para OTA (`user_override`).
- **Suíte Integrada de 3 Skills:** embute `model-cost-router`, `brainstorming` e `writing-plans` (redigidas em inglês com resposta no idioma do usuário), conectadas ao roteamento unificado `HierTS + Viterbi DP` com fallback offline seguro.
- **Aprendizado local com partida calibrada (Warm-Start):** já vem com priors Bayesianos anonimizados embutidos (`assets/priors.json`) para recomendar bem desde o primeiro dia, adaptando-se automaticamente ao seu perfil conforme você usa o Antigravity.
- **Refinador LLM opcional:** permite conectar uma API key própria para análises mais profundas de prompts; a chave é protegida nativamente por **Windows DPAPI** ou **macOS Keychain** (e `settings.json` salvo com permissão `0o600` no macOS/Linux).

### 5. Alertas Proativos, Notificações Nativas e Sons CC0
- Alerta sobre cota baixa, necessidade de `/compact`, uso de modelo acima do necessário (*overkill*), risco de retrabalho, drift de modelo e recomendação de troca de conta.
- **Notificações nativas do SO:** Windows Toast (`winsound` + WinRT) e macOS (`osascript` + `afplay`), com suporte a horário de **Não Perturbe** (`quietHours`) e deduplicação automática para evitar spam ou som duplicado.
- **6 sons open-source embutidos** (`assets/sounds/` — Kenney.nl CC0): `soft`, `chime`, `double`, `glass`, `bong` e `urgent` (ou silencioso), sem depender de internet.

### 6. Atualizações Automáticas (OTA) via GitHub Releases
- Verifica novas versões automaticamente neste repositório (cache de 6h, funciona perfeitamente offline).
- Quando sai versão nova, exibe um banner discreto no topo e permite atualizar em 1 clique em **Ajustes → Atualizações do plugin**.
- O atualizador substitui apenas os arquivos do plugin e **nunca** altera nem apaga seu banco de dados (`telemetry.db`), suas configurações (`settings.json`) ou seu `.venv`.

### 7. Privacidade por Design
- Todos os seus dados ficam **exclusivamente na sua máquina**, em `~/.gemini/antigravity/plugin_data/agy-pulse/`.
- Nenhuma telemetria pessoal, código, prompt, e-mail ou nome de repositório é enviado para fora.

---

## Pré-requisitos

- **Google Antigravity** instalado
- **Python 3.12+**
- **Node.js 18+**
- **Git**

---

## Instalação Rápida

### Windows (PowerShell)

Abra o PowerShell e rode o comando abaixo (clona o projeto, cria um `.venv` isolado sem mexer no seu Python global, instala o plugin em `~/.gemini/config/plugins/agy-pulse` e inicializa o banco local):

```powershell
git clone https://github.com/eliaquimtx/agy-pulse.git "$env:USERPROFILE\.agy-pulse-src"; powershell -NoProfile -ExecutionPolicy Bypass -File "$env:USERPROFILE\.agy-pulse-src\scripts\install.ps1"
```

Se preferir clonar manualmente e testar antes de instalar:

```powershell
git clone https://github.com/eliaquimtx/agy-pulse.git
cd agy-pulse
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install.ps1 -DryRun
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install.ps1
```

### macOS / Linux (Terminal / Bash)

```bash
git clone https://github.com/eliaquimtx/agy-pulse.git "$HOME/.agy-pulse-src" && bash "$HOME/.agy-pulse-src/scripts/install.sh"
```

> **Segurança da instalação:** `install.ps1` e `install.sh` **nunca** editam seu `~/.gemini/config/config.json` e **nunca** apagam outros plugins ou skills que você já tenha instalados.

### Ativando no Antigravity

1. Reinicie ou recarregue o **Plugins Manager** no Google Antigravity.
2. Abra `customization://agy-pulse` para confirmar que o plugin está ativo.
3. Pronto! O painel lateral, o Popup HUD (`Ctrl+Alt+P`), os hooks de telemetria e as ferramentas MCP já estarão funcionando.

---

## Primeiros Passos (Guia Rápido)

1. **Abrir o HUD flutuante:** pressione `Ctrl+Alt+P` (ou clique em **Popup HUD** no topo do painel).
2. **Acompanhar sua cota:** na aba **Contas** (ou no Popup), cadastre o apelido das suas contas (ex.: Principal / Backup) e calibre a % atual da janela de 5h ou semanal em 1 clique.
3. **Simular antes de gastar cota:** abra a aba **Planejar**, cole um prompt que você pretende enviar e veja o custo/tokens estimados e qual modelo entrega melhor retorno.
4. **Personalizar alertas e sons:** em **Ajustes → Alertas e notificações**, escolha o som (`Duplo`, `Cristal`, `Chime suave`, etc.), configure notificações nativas do Windows/macOS e teste com **Testar notificação do sistema**.
5. **Manter atualizado:** quando houver nova release, clique em **Atualizar** no banner superior ou em **Ajustes → Atualizações do plugin → Verificar agora**.

---

## Ferramentas MCP Incluídas

No chat do Antigravity, o agente também ganha acesso direto às ferramentas locais do servidor `agy-pulse_telemetry`:

| Ferramenta | O que faz |
| :--- | :--- |
| `open_dashboard` | Abre o Dashboard Global interativo direto no Antigravity |
| `get_usage_summary` | Resumo de uso, gastos equivalentes, tokens e autonomia das contas |
| `audit_session` | Audita a sessão/chat atual (eficiência, cache hit, alertas) |
| `get_recommendation` | Recomenda o melhor Tier/modelo para a próxima tarefa |
| `get_routing_profile` | Mostra o perfil empírico aprendido pelo roteador por categoria |
| `get_planning_context` | Retorna contexto fechado de planejamento (HierTS + Viterbi DP, tetos empíricos, hotspots e guardrails) |
| `get_model_matrix` | Retorna a Matriz de Modelos enriquecida (priors + telemetria local real e origem ativa) |
| `update_model_matrix` | Valida e persiste atualizações da Matriz de Modelos em override seguro para OTA |
| `simulate_prompt_cost` | Simula custo, tokens e modelo recomendado para um prompt |
| `get_quota_forecast` | Previsão de autonomia (runway) e ritmo de consumo de cota |
| `get_diagnostics` | Diagnóstico de desperdício, drift de modelos e agendamento de contas |
| `sync_catalog` | Sincroniza o catálogo local de modelos disponíveis |

---

## Configurações Principais

Todas as preferências ficam em `~/.gemini/antigravity/plugin_data/agy-pulse/settings.json` e podem ser alteradas pela interface em **Ajustes**:

| Configuração | Padrão | Descrição |
| :--- | :--- | :--- |
| `themeMode` | `"dark"` | Tema visual (`"dark"` \| `"light"` \| `"system"`). |
| `uiPrefs.appMode` | `"completo"` | Modo da interface (`"simples"` \| `"completo"`). |
| `autoLaunchPopup` | `true` | Abre automaticamente o Popup HUD flutuante quando o sidecar inicia. |
| `popupMode` | `"full"` | Tamanho inicial do Popup HUD (`"compact"` \| `"full"`). |
| `globalHotkeyEnabled` | `true` | Ativa o atalho global nativo para mostrar/ocultar o Popup HUD. |
| `globalHotkey` | `"Ctrl+Alt+P"` | Atalho configurável do Popup HUD. |
| `inlineFooterMode` | `"always"` | Rodapé no chat ao final do turno (`"off"` \| `"alerts_only"` \| `"always"`). |
| `lambdaProfile` | `"auto"` | Equilíbrio custo vs. qualidade nas recomendações (`"auto"` \| `"economic"` \| `"balanced"` \| `"max_quality"`). |
| `notifications.soundPreset` | `"double"` | Som dos alertas (`"soft"` \| `"chime"` \| `"double"` \| `"glass"` \| `"bong"` \| `"urgent"` \| `"none"`). |
| `notifications.osNotificationsEnabled` | `true` | Ativa notificações nativas do Windows / macOS. |
| `notifications.osSoundEnabled` | `true` | Toca o som CC0 embutido junto com a notificação nativa do SO. |

---

## Desinstalação

A desinstalação remove **apenas** o diretório gerenciado do plugin em `~/.gemini/config/plugins/agy-pulse`. Seu histórico (`telemetry.db`), configurações (`settings.json`) e o código clonado permanecem intactos.

**Windows (PowerShell):**
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File "$env:USERPROFILE\.agy-pulse-src\scripts\uninstall.ps1"
```

**macOS / Linux (Bash):**
```bash
bash "$HOME/.agy-pulse-src/scripts/uninstall.sh"
```

---

<details>
<summary><strong>Avançado: Integração opcional com <code>agy</code> CLI, Testes e Release (Mantenedor)</strong></summary>

### Bridge opcional do `statusLine` no `agy` CLI

Se você usa o `agy` CLI, pode conectar o JSON do `statusLine` ao `bridge/cli_statusline.py` para registrar snapshots exatos de `quota.<bucket>.remaining_fraction`:

```json
{
  "statusLine": {
    "type": "command",
    "command": "node ~/.gemini/config/plugins/agy-pulse/scripts/run_python.mjs ~/.gemini/config/plugins/agy-pulse/bridge/cli_statusline.py"
  }
}
```

### Testes locais

```powershell
.\.venv\Scripts\python.exe -m pytest -q
node tests/test_sidecar_api.mjs
```

### Fluxo de Release (Mantenedor)

Antes de publicar uma nova tag, rode o gate automatizado (destila priors anonimizados com gate anti-PII, valida bundle da UI e executa toda a suíte de testes):

```powershell
.\.venv\Scripts\python.exe scripts/prepare_release.py --bump 1.1.0
```

</details>
