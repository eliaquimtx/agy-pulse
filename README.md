# Agy Pulse

Unified local telemetry, two-level context HUD, multi-account quota timeline, and `model-cost-router` plugin for **Google Antigravity**.

## Installation (Windows & macOS)

### Windows (PowerShell)

Run the PowerShell installer from the repository root (or 1-line clone + install). It creates a plugin-local `.venv` (never touching global Python), installs pinned dependencies from `requirements.txt`, syncs runtime plugin files into a managed real directory at `~/.gemini/config/plugins/agy-pulse` (required on Windows because Antigravity's directory scanner skips top-level NTFS junctions) with a `.venv` NTFS junction back to the repo (no Administrator privileges required), and initializes `~/.gemini/antigravity/plugin_data/agy-pulse/telemetry.db`:

```powershell
# 1-line install
git clone https://github.com/eliaquimtx/agy-pulse.git "$env:USERPROFILE\.agy-pulse-src"; powershell -NoProfile -ExecutionPolicy Bypass -File "$env:USERPROFILE\.agy-pulse-src\scripts\install.ps1"

# Preview actions without modifying the filesystem
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install.ps1 -DryRun

# Install from local clone
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\install.ps1
```

### macOS / Linux (Bash)

```bash
# 1-line install
git clone https://github.com/eliaquimtx/agy-pulse.git "$HOME/.agy-pulse-src" && bash "$HOME/.agy-pulse-src/scripts/install.sh"

# Uninstall (preserves plugin_data/)
bash "$HOME/.agy-pulse-src/scripts/uninstall.sh"
```

On macOS, API keys for the optional LLM Refiner are stored natively in **macOS Keychain** (`keychain:agy-pulse-llm-refiner`) with automatic fallback to local obfuscation, and `settings.json` is written with `0o600` permissions.

> **Note:** `install.ps1` and `install.sh` never edit `~/.gemini/config/config.json` and never delete existing plugins or skills.

After installation, reload the Antigravity Plugins Manager and open `customization://agy-pulse` to verify discovery.

### Uninstallation

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\uninstall.ps1
```

`uninstall.ps1` removes **only** the managed plugin installation at `~/.gemini/config/plugins/agy-pulse` (safely unlinking `.venv` first). Your SQLite database and settings in `~/.gemini/antigravity/plugin_data/agy-pulse/` and your source repository are preserved.

## Configuration (Popup, Hotkey & Inline Footer)

All runtime preferences are stored in `~/.gemini/antigravity/plugin_data/agy-pulse/settings.json` and can be toggled from the **Config** tab in the Floating HUD Popup or the **Settings** panel in the Global Dashboard:

| Setting | Values / Default | Description |
| --- | --- | --- |
| `autoLaunchPopup` | `true` / `false` (`false`) | Automatically opens the floating WebView2 HUD pill when the sidecar starts. |
| `globalHotkeyEnabled` | `true` / `false` (`false`) | Registers a native Win32 global hotkey to show/hide the floating popup. |
| `globalHotkey` | e.g. `"Ctrl+Alt+P"` | Configurable shortcut parsed by `sidecars/hud/hud_popup.py`. |
| `inlineFooterMode` | `"off"` \| `"alerts_only"` \| `"always"` (`"alerts_only"`) | Controls `user_markdown` feedback injected by `hooks/collect.py` on `Stop` (with `systemMessage: ""`, zero LLM token overhead). |
| `lambdaProfile` | `"economic"` \| `"balanced"` \| `"max_quality"` (`"balanced"`) | Trade-off weight for model recommendations. |

## Passive 3-Account Workflow

Agy Pulse tracks up to 3 accounts passively without scraping auth tokens or calling `GetUserStatus`:

1. **Account Switcher:** Select the active account chip in the Floating Popup or Global Dashboard whenever you switch Antigravity accounts.
2. **Quota Exhaustion:** Click **"Cota acabou → Trocar conta"** to log a `quota_exhausted` event on the current account and immediately switch to the next account.
3. **1-Click Quota Calibration:** Record your current 5h or weekly remaining percentage at any time. Window resets (upward jumps) are ignored automatically so calibration stays accurate.
4. **Timeline & Autonomy:** The Global Dashboard displays active work hours (with idle-gap merging), per-account 5h/weekly autonomy averages, and combined 3-account autonomy.

## Optional `agy` CLI `statusLine` Bridge

If you also use the `agy` CLI, you can pipe its `statusLine` JSON into `bridge/cli_statusline.py` to record exact `quota.<bucket>.remaining_fraction` snapshots and reconcile account labels by SHA-256 email hash:

```json
{
  "statusLine": {
    "type": "command",
    "command": "python C:/Users/<you>/.gemini/config/plugins/agy-pulse/bridge/cli_statusline.py"
  }
}
```

## Post-Validation Safe Deactivation (Migration)

Once you have validated that `agy-pulse` is running cleanly (Sidecar `aux_pane`, Global MCP App dashboard, Floating HUD, and hooks):

1. **Disable `desktop-context` (do not delete immediately):**
   - Open `customization://desktop-context` in Antigravity and toggle it **Disabled** so there is no duplicate `aux_pane` context panel.
2. **Archive loose `model-cost-router` skill:**
   - `agy-pulse` bundles `model-cost-router` under `skills/model-cost-router/`.
   - Move (rather than delete) any loose copy at `~/.gemini/config/skills/model-cost-router` to a backup folder outside `~/.gemini/config/skills/` (for example `~/.gemini/archive/model-cost-router`) so Antigravity loads the plugin-bundled skill without ambiguity.

## OTA Updates (GitHub Releases)

Agy Pulse checks `eliaquimtx/agy-pulse` GitHub Releases (6h TTL cache, offline-safe) and displays a non-blocking banner in the header when a newer version is available.

- Open **Ajustes → Atualizações do plugin** (`#ajustes-updates-panel`) to check manually (**Verificar agora**) or apply an update in-place (**Atualizar agora**).
- The atomic updater replaces only allowlisted runtime files/directories and **never** touches `plugin_data/` or `.venv/`.

## Audio & Native OS Notifications

- Bundled CC0/synthetic WAV presets live in `assets/sounds/` (`soft.wav`, `chime.wav`, `double.wav`, `glass.wav`, `bong.wav`, `urgent.wav`) with zero external network dependencies.
- Native OS notifications work on **Windows** (Toast / WinRT) and **macOS** (`osascript` + `afplay`), configurable under **Ajustes → Alertas e notificações**.

## Maintainer Release & Distilled Priors Workflow

Before tagging a public release, run the automated release gate (exports anonymized priors from local telemetry with strict anti-PII validation, verifies UI bundle sync, runs `pytest` and `test_sidecar_api.mjs`):

```powershell
.\.venv\Scripts\python.exe scripts/prepare_release.py --bump 1.1.0
```

## Testing

```powershell
.\.venv\Scripts\python.exe -m pytest -q
node tests/test_sidecar_api.mjs
```
