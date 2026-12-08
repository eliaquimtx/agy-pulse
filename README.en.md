<p align="center">
  <img src="assets/logo.svg" alt="Agy Pulse" width="84" />
</p>

<h1 align="center">Agy Pulse</h1>

<p align="center">
  <strong>Local telemetry, two-level context HUD, multi-account quota tracking, and smart model routing for Google Antigravity.</strong>
</p>

<p align="center">
  <a href="README.md">Português (Brasil)</a> · <strong>English</strong>
</p>

<p align="center">
  <a href="https://github.com/eliaquimtx/agy-pulse/releases"><img src="https://img.shields.io/github/v/release/eliaquimtx/agy-pulse?label=release" alt="Latest Release" /></a>
  <img src="https://img.shields.io/badge/platform-Windows%20%7C%20macOS-blue" alt="Windows and macOS" />
  <img src="https://img.shields.io/badge/privacy-100%25%20local-brightgreen" alt="100% Local" />
</p>

---

## What is Agy Pulse?

**Agy Pulse** is a **100% local** plugin for **Google Antigravity** that gives you a complete mission-control panel for your AI usage.

It tracks live context window occupancy per chat, forecasts when your 5-hour or weekly quota will run out, helps you manage up to **3 accounts** effortlessly, and recommends the best cost-effective model tier for each task — all running locally on your machine without ever sending prompts, code, or usage history to any external server.

---

## Key Features

### 1. Three Real-Time Synchronized Surfaces
- **Side Panel (`aux_pane`):** embedded directly inside Antigravity, following your active chat.
- **Floating HUD Popup (`Ctrl+Alt+P`):** compact or full floating window always one shortcut away for quick quota checks and 1-click account switches.
- **Global Dashboard:** full web/MCP app interface with **Simple** mode (customizable essential cards) and **Complete** mode across 6 tabs:
  - **Today:** daily KPIs, account runway, active chat context, recent tasks, and recommended next actions.
  - **Plan:** prompt cost/token/duration simulator, model Pareto frontier, enriched **Model Matrix** (benchmarks + real local telemetry with OTA-safe AI refresh), and analysis history.
  - **History:** spending trends, token usage, cache hit rates, and completed task explorer.
  - **Accounts:** multi-account switcher, 1-click quota calibration, cycle timeline, and autonomy forecasts.
  - **Diagnostics:** waste anatomy, model health/drift detection, chat consultant, and usage habits.
  - **Settings:** theme, alerts, audio presets, native OS notifications, optional LLM refiner, and OTA updates.

### 2. Two-Level Context Monitor & Zero-Token Inline Footer
- Tracks live context window usage for the active conversation and warns you before hitting the `/compact` zone.
- Optionally appends a compact summary footer after each response (`inlineFooterMode`) showing estimated cost, context health, and alerts — with `systemMessage: ""` (**0 extra LLM tokens**).

### 3. Passive Multi-Account & Quota Workflow (5h / Weekly)
- Tracks up to **3 accounts** passively without scraping auth tokens or calling private status endpoints.
- **1-Click Account Switching:** toggle your active account from the Floating HUD or Dashboard.
- **Quota Exhausted → Switch Account:** logs exhaustion for the active window and switches immediately to the next account.
- **1-Click Calibration:** record your current 5h or weekly percentage anytime; window resets are detected automatically.
- **Combined Autonomy:** computes active work hours per account and total combined runway across accounts.

### 4. Prompt Simulator, Enriched Model Matrix & Integrated Skill Suite
- Estimates USD-equivalent cost, token usage, duration, and rework risk **before** running a task.
- **Enriched Model Matrix (`Plan → Model Matrix`):** combines benchmark priors and pricing with your real local telemetry (first-pass rate, `% 5h quota / turn`, empirical safe context ceilings, and sample counts) with OTA-safe AI refresh (`user_override`).
- **Integrated 3-Skill Suite:** bundles `model-cost-router`, `brainstorming`, and `writing-plans` (authored in English while communicating in the user's language), wired to unified `HierTS + Viterbi DP` routing with explicit offline fallback.
- **Warm-Start Local Learning:** ships with anonymized, damped Bayesian priors (`assets/priors.json`) so recommendations are calibrated from day one and continuously personalize locally as you work.
- **Optional LLM Refiner:** plug in your own API key for deeper prompt analysis; credentials are protected natively via **Windows DPAPI** or **macOS Keychain** (with `0o600` permissions on `settings.json` on POSIX).

### 5. Proactive Alerts, Native OS Notifications & Bundled CC0 Audio
- Warns about low quota, `/compact` thresholds, model overkill, rework risk, model drift, and account rotation opportunities.
- **Native OS Notifications:** Windows Toast (`winsound` + WinRT) and macOS (`osascript` + `afplay`), with **Quiet Hours** support and automatic deduplication to prevent spam or double audio.
- **6 Bundled Open-Source Sounds** (`assets/sounds/` — Kenney.nl CC0): `soft`, `chime`, `double`, `glass`, `bong`, and `urgent` (or silent), with zero external network dependencies.

### 6. GitHub Releases OTA Updates
- Checks this repository for new releases automatically (6h TTL cache, offline-safe).
- Displays a non-blocking header banner when a newer version is available and supports 1-click updates under **Settings → Plugin Updates**.
- Replaces only allowlisted plugin runtime files and **never** touches your local database (`telemetry.db`), settings (`settings.json`), or `.venv`.

### 7. Privacy by Design
- All personal telemetry stays strictly on your machine at `~/.gemini/antigravity/plugin_data/agy-pulse/`.
- Zero cloud sync, zero prompt exfiltration, zero external URLs in the UI.

---

## Prerequisites

- **Google Antigravity**
- **Python 3.12+**
- **Node.js 18+**
- **Git**

---

## Quick Installation

### Windows (PowerShell)

Run the 1-line installer in PowerShell (clones the repo, creates an isolated `.venv` without touching global Python, installs runtime files into `~/.gemini/config/plugins/agy-pulse`, and initializes the local SQLite database):

```powershell
git clone https://github.com/eliaquimtx/agy-pulse.git "$env:USERPROFILE\.agy-pulse-src"; powershell -NoProfile -ExecutionPolicy Bypass -File "$env:USERPROFILE\.agy-pulse-src\scripts\install.ps1"
```

Or clone locally and preview with `-DryRun`:

```powershell
git clone https://github.com/eliaquimtx/agy-pulse.git
cd agy-pulse
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install.ps1 -DryRun
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install.ps1
```

### macOS / Linux (Bash)

```bash
git clone https://github.com/eliaquimtx/agy-pulse.git "$HOME/.agy-pulse-src" && bash "$HOME/.agy-pulse-src/scripts/install.sh"
```

> **Safe by default:** `install.ps1` and `install.sh` **never** edit `~/.gemini/config/config.json` and **never** delete existing plugins or skills.

### Enabling in Antigravity

1. Reload or restart the **Plugins Manager** in Google Antigravity.
2. Open `customization://agy-pulse` to verify discovery.
3. Done — the side panel, Floating HUD (`Ctrl+Alt+P`), hooks, and MCP tools are ready to use.

---

## Quickstart

1. **Open the Floating HUD:** press `Ctrl+Alt+P` (or click **Popup HUD** in the header).
2. **Track your quota:** open the **Accounts** tab (or Popup), label your accounts, and calibrate your 5h or weekly percentage in 1 click.
3. **Simulate before spending quota:** open the **Plan** tab, paste a draft prompt, and inspect estimated cost/tokens and the recommended model tier.
4. **Customize notifications:** under **Settings → Alerts & notifications**, pick a sound preset, toggle Windows/macOS native notifications, and test with the native OS test button.
5. **Stay up to date:** click **Update** on the header banner or check manually under **Settings → Plugin Updates**.

---

## Included MCP Tools

The local `agy-pulse_telemetry` MCP server exposes the following tools directly to Antigravity agents:

| Tool | Description |
| :--- | :--- |
| `open_dashboard` | Opens the interactive Global Dashboard inside Antigravity |
| `get_usage_summary` | Usage totals, USD-equivalent cost, token counts, and account runway |
| `audit_session` | Audits the current session (efficiency, cache hit rate, advisories) |
| `get_recommendation` | Recommends the best model tier for an upcoming task |
| `get_routing_profile` | Returns the empirically learned routing profile per category |
| `get_planning_context` | Returns closed-loop planning context (HierTS + Viterbi DP, empirical ceilings, hotspots, and guardrails) |
| `get_model_matrix` | Returns the Enriched Model Matrix (priors + real local telemetry and active source) |
| `update_model_matrix` | Validates and persists Model Matrix updates to an OTA-safe user override |
| `simulate_prompt_cost` | Simulates cost, tokens, and recommended model for a draft prompt |
| `get_quota_forecast` | Quota runway and consumption pacing forecast |
| `get_diagnostics` | Waste anatomy, model drift detection, and account rotation schedule |
| `sync_catalog` | Syncs the local available-models catalog |

---

## Key Configuration Settings

Runtime preferences live in `~/.gemini/antigravity/plugin_data/agy-pulse/settings.json` and can be changed in **Settings**:

| Setting | Default | Description |
| :--- | :--- | :--- |
| `themeMode` | `"dark"` | Visual theme (`"dark"` \| `"light"` \| `"system"`). |
| `uiPrefs.appMode` | `"completo"` | UI layout mode (`"simples"` \| `"completo"`). |
| `autoLaunchPopup` | `true` | Automatically launches the Floating HUD when the sidecar starts. |
| `popupMode` | `"full"` | Initial Floating HUD size (`"compact"` \| `"full"`). |
| `globalHotkeyEnabled` | `true` | Registers the native global hotkey to toggle the Floating HUD. |
| `globalHotkey` | `"Ctrl+Alt+P"` | Configurable Floating HUD shortcut. |
| `inlineFooterMode` | `"always"` | End-of-turn chat footer (`"off"` \| `"alerts_only"` \| `"always"`). |
| `lambdaProfile` | `"auto"` | Cost vs. quality weight (`"auto"` \| `"economic"` \| `"balanced"` \| `"max_quality"`). |
| `notifications.soundPreset` | `"double"` | Alert sound (`"soft"` \| `"chime"` \| `"double"` \| `"glass"` \| `"bong"` \| `"urgent"` \| `"none"`). |
| `notifications.osNotificationsEnabled` | `true` | Enables native Windows / macOS notifications. |
| `notifications.osSoundEnabled` | `true` | Plays bundled CC0 audio alongside native OS notifications. |

---

## Uninstallation

Uninstalling removes **only** the managed plugin installation at `~/.gemini/config/plugins/agy-pulse`. Your SQLite database (`telemetry.db`), settings (`settings.json`), and source clone are always preserved.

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
<summary><strong>Advanced: Optional <code>agy</code> CLI Bridge, Testing & Maintainer Release Workflow</strong></summary>

### Optional `agy` CLI `statusLine` Bridge

If you also use the `agy` CLI, pipe its `statusLine` JSON into `bridge/cli_statusline.py` to record exact `quota.<bucket>.remaining_fraction` snapshots:

```json
{
  "statusLine": {
    "type": "command",
    "command": "node ~/.gemini/config/plugins/agy-pulse/scripts/run_python.mjs ~/.gemini/config/plugins/agy-pulse/bridge/cli_statusline.py"
  }
}
```

### Running Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
node tests/test_sidecar_api.mjs
```

### Maintainer Release & Distilled Priors Workflow

Before tagging a new release, run the automated release gate (exports anonymized priors with strict anti-PII validation, checks UI bundle sync, and runs `pytest` + `test_sidecar_api.mjs`):

```powershell
.\.venv\Scripts\python.exe scripts/prepare_release.py --bump 1.1.0
```

</details>
