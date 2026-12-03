# `agy-pulse` Implementation Plan (Macro-Fase 1 + Macro-Fase 2)

> **For agentic workers:** Follow the **Execution Blocks & Tiers** table below (via `model-cost-router`). Default day-to-day execution is **Native by Block** in a clean session (prefer **New Chat** over `/compact` at block/repo boundaries), always keeping **1 Feature = 1 Worktree + 1 Branch + 1 PR** across sequential blocks; whenever a block ends and the next block requires a Tier/model switch or a New Chat, **automatically emit a copy-pasteable `text` handoff codeblock** (per `model-cost-router` rule #4) with the target model+effort, **exact absolute worktree path + branch name** (so an auto-created worktree never splits the PR), absolute doc/plan paths + line range, completed commits, and required guardrails. Only use `subagent-driven-development`, `EGM`, `/swarm`, `/teamwork`, or `/boost` when explicitly requested by the user. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build `agy-pulse`, a unified local Antigravity plugin combining two-level context monitoring (chat-wide up to `/compact` + per-task delta), prioritized P0/P1/P2 SQLite telemetry, passive 3-account timeline & active work hours tracking, embedded `model-cost-router` + machine-readable `model-matrix.json`, a WebView2 floating HUD popup + `aux_pane` + `global` MCP App styled with the Laudei Design System, and a Phase 2 Discounted Thompson Sampling recommendation engine.

**Architecture:** All 4 runtime processes (stdlib-only Hooks `<120 ms`, Node/Python Sidecar owning `aux_pane` + loopback HTTP + `context_report.py` + `GetAvailableModels`, WebView2 Popup daemon with optional Win32 hotkey, and stdio MCP Server owning the `global` MCP App sidebar + agent tools) share one canonical SQLite WAL database (`~/.gemini/antigravity/plugin_data/agy-pulse/telemetry.db`) and one atomic `settings.json`. Execution is split into **Macro-Fase 1** (Blocks A–E, full usable plugin) followed by an operational data-collection pause (~25–30 real tasks) and **Macro-Fase 2** (Blocks F–G, adaptive Bandit + `genai-prices` sync + 90-day rollups).

**Tech Stack:** Windows 11 · Python `3.12.10` (stdlib for `core/` & `hooks/`; isolated `.venv` with `pywebview==6.2.1`, `mcp==2.3.0`, `pytest==9.2.0`) · Node `v24.13.0` (Antigravity `sidecar_sdk`) · SQLite WAL · Single-file HTML/CSS/SVG (Laudei Design System tokens, CSP `default-src 'none'`).

**Spec:** [2026-12-03-agy-pulse-design.md](file:///C:/Users/eliaq/.gemini/antigravity/scratch/agy-pulse/docs/superpowers/specs/2026-12-03-agy-pulse-design.md)

---

## Execution Blocks & Tiers (via `model-cost-router`)

> Consult `model-cost-router/references/model-matrix.md` to map `T1..T4` to current models (never hardcode model names inside task steps). Group contiguous tasks of the same tier into blocks to preserve prompt cache and avoid switching penalties.

### Macro-Fase 1 — Plugin Unificado Completo (Execução Imediata)

| Block | Tasks | Tier | Current Model (from `model-matrix.md`) | Session Hygiene |
| :--- | :--- | :---: | :--- | :--- |
| **Block A** | Tasks 1–2 (Repo/DB/Settings + `model-cost-router` & Pricing) | `T2` | `Gemini 4 Neon (Low)` | Clean chat in `C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse` (`feat/agy-pulse-phase1`) |
| **Block B** | Tasks 3–5 (Transcript Parser + Multi-Account/Quota + Fast Hooks & CLI Bridge) | `T2` | `Gemini 4 Neon (Low)` | Clean chat (same repo/branch) |
| **Block C** | Tasks 6–8 (Sidecar + WebView2 Popup/Hotkey + MCP Server `global`) | `T2` | `Gemini 4 Neon (Medium)` | Clean chat (dense multi-process IPC/concurrency) |
| **Block D** | Tasks 9–10 (Laudei DS UI: `tokens.css`, `hud.html`, `aux.html`, `dashboard.html`, `logo.svg`) | `T3` | `Gemini 4 Hydrogen (Low)` | Clean chat; escalate to `T2` after 2 identical failures |
| **Block E** | Task 11 (Windows Installer `.venv` + NTFS Junction, README, E2E Smoke) | `T3` | `Gemini 4 Hydrogen (Low)` | Same or clean chat; escalate to `T2` after 2 identical failures |
| **Review 1** | Macro-Fase 1 Diff + Full Test Suite + Live Discovery | `T1` | `Gemini 4 Neon (High)` | Clean chat reading only the diff + test results |

> **Pausa Operacional entre Macro-Fase 1 e Macro-Fase 2:** usar o `agy-pulse` no dia a dia até acumular **~25–30 tarefas reais** e os primeiros ciclos de troca/esgotamento das 3 contas antes de iniciar o Block F.

### Macro-Fase 2 — Motor Adaptativo & Manutenção de Longo Prazo (Execução Posterior)

| Block | Tasks | Tier | Current Model (from `model-matrix.md`) | Session Hygiene |
| :--- | :--- | :---: | :--- | :--- |
| **Block F** | Tasks 12–13 (Discounted Thompson Sampling Bandit + `genai-prices` Sync + 90d Rollup) | `T2` | `Gemini 4 Neon (Low)` | Clean chat (`feat/agy-pulse-phase2` from `main`) |
| **Block G** | Task 14 (Wire Bandit Evidence & Pricing Sync UI across Popup, `aux_pane`, Dashboard, MCP) | `T3` | `Gemini 4 Hydrogen (Low)` | Clean chat; escalate to `T2` after 2 identical failures |
| **Review 2** | Macro-Fase 2 Diff + Full Test Suite | `T1` | `Gemini 4 Neon (High)` | Clean chat reading only the diff + test results |

---

## Global Constraints

- **Runtime floors:** Windows 11, Python `3.12+` on `PATH`, Node `24+` (or Antigravity bundled Node for sidecars).
- **Pinned external packages (isolated in plugin `.venv` only):** `pywebview==6.2.1`, `mcp==2.3.0`, `pytest==9.2.0`. `core/` and `hooks/` MUST remain 100% Python stdlib with zero third-party imports.
- **Canonical DB & Config paths:** `~/.gemini/antigravity/plugin_data/agy-pulse/telemetry.db` (overridable via `AGY_PULSE_DB`), `settings.json` (overridable via `AGY_PULSE_SETTINGS`), `runtime_state.json` (overridable via `AGY_PULSE_RUNTIME_STATE`). SQLite MUST use `WAL`, `busy_timeout=3000`, `synchronous=NORMAL`.
- **Hook latency budgets:** `PreInvocation < 30 ms`, `PostInvocation < 80 ms`, `Stop < 120 ms`. Never perform network I/O or run `context_report.py` inside a hook.
- **Zero context bloat & ToS compliance:** UI-only MCP tools MUST set `_meta: {"ui": {"visibility": ["app"]}}`; inline chat footers MUST use `metadata.user_markdown` with `systemMessage: ""`; never store raw prompts, source code, diffs, or terminal output in SQLite; never read/store OAuth tokens, automate account switching, or call `GetUserStatus`; never hand-edit `~/.gemini/config/config.json`.
- **Surface ownership:** Sidecar (`sidecars/hud/`) is the SOLE owner of `aux_pane` (`SIDECAR_UI_ENTRYPOINT_AUX_PANE`) + loopback HTTP + Popup; MCP App (`mcp/server.py`) is the SOLE owner of `global` sidebar (`com.google.antigravity/ui.entrypoints: [{"type": "global", "title": "Agy Pulse"}]`).
- **Manifest validity:** `plugin.json` MUST only contain documented top-level keys (`name`, `displayName`, `description`, `version`, `logo`, `suggestedPrompts`, `author`). MCP server name in `mcp_config.json` is `telemetry` (namespaced by Antigravity as `agy-pulse_telemetry`).
- **Laudei Design System:** Light (`#fcfcfc`, `#1a2c38`, `#2A9D8F`, `#2d3e47`, `#C59D5F`) & Dark (`#0f1419`, `#e8ecef`, `#34d1bf`, `#94a3b4`, `#d4ad6f`, `#1a2332`) synced to host theme; `.glass-card` over `radial-gradient(ellipse at top right, ...)`; `.hover-glow`; never hardcode white text on colored badges; `Inter` + `tabular-nums`; CSP `default-src 'none'` (all SVG/CSS/JS self-contained in single-file HTML).

---

## Review Focus

1. **Concurrent SQLite WAL writes (Hooks + Sidecar + MCP + CLI Bridge):** Two overlapping writers must never fail with `OperationalError: database is locked` — pinned by `test_concurrent_wal_writes` in **Task 1**.
2. **Unknown / newly released `model_id` in `transcript.jsonl`:** A model not yet listed in `model-matrix.json` must resolve gracefully (`tier="unknown"`, family/catalog fallback pricing or `$0` flagged as unpriced, never `KeyError`/`NaN`) — pinned by `test_unknown_model_graceful_fallback` in **Task 2**.
3. **Partial / truncated trailing line in `transcript.jsonl` during concurrent Antigravity write:** The incremental tail reader must ignore an incomplete JSON line at EOF without crashing or advancing `transcript_offset` past the incomplete line — pinned by `test_partial_jsonl_line_preserves_offset` in **Task 3**.
4. **Child subagent (`invoke_subagent`) deduplication & Popup focus isolation:** Subagent spend must roll into the parent task without being double-counted in global totals, and the Popup's "most recently modified chat" fallback must skip `is_subagent=1` sessions — pinned by `test_subagent_dedup_and_popup_isolation` in **Task 3**.
5. **Quota 5h/weekly reset jump during calibration:** When a new snapshot has `remaining_fraction` higher than the previous snapshot (window reset), EWMA calibration must reset cleanly instead of computing a negative `pct_per_usd` — pinned by `test_quota_reset_does_not_poison_calibration` in **Task 4**.

---

## File Structure

```text
C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse\
├── plugin.json
├── requirements.txt
├── hooks.json
├── mcp_config.json
├── README.md
├── assets/logo.svg
├── scripts/
│   ├── install.ps1
│   └── uninstall.ps1
├── core/
│   ├── __init__.py
│   ├── paths.py
│   ├── settings.py
│   ├── db.py
│   ├── pricing.py
│   ├── counterfactual.py
│   ├── transcript.py
│   ├── accounts.py
│   ├── quota.py
│   └── bandit.py                  # Macro-Fase 2
├── hooks/
│   └── collect.py
├── bridge/
│   └── cli_statusline.py
├── sidecars/hud/
│   ├── sidecar.json
│   ├── package.json
│   ├── main.mjs
│   ├── context_report.py          # MIT port from desktop-context
│   └── hud_popup.py
├── mcp/
│   └── server.py
├── ui/
│   ├── tokens.css
│   ├── hud.html
│   ├── aux.html
│   └── dashboard.html
├── skills/model-cost-router/
│   ├── SKILL.md
│   └── references/
│       ├── model-matrix.md
│       ├── model-matrix.json
│       ├── refresh-models-protocol.md
│       └── heavy-modes-playbook.md
└── tests/
    ├── test_db_settings.py
    ├── test_pricing_counterfactual.py
    ├── test_transcript.py
    ├── test_accounts_quota.py
    ├── test_hooks_bridge.py
    ├── test_sidecar_api.mjs
    ├── test_hud_popup.py
    ├── test_mcp_server.py
    ├── test_ui_assets.py
    ├── test_dashboard_contract.py
    ├── test_install_smoke.py
    ├── test_bandit.py             # Macro-Fase 2
    ├── test_sync_rollup.py        # Macro-Fase 2
    └── test_phase2_ui_integration.py # Macro-Fase 2
```

---

## MACRO-FASE 1 — Block A: Foundation, Schema, Settings & Pricing (`T2`)

### Task 1: Repo Scaffold, Canonical Paths, Settings & SQLite WAL Schema

**Tier:** `T2` *(mapped via `model-cost-router/references/model-matrix.md`)*

**Files:**
- Create: `plugin.json`, `requirements.txt`, `core/__init__.py`, `core/paths.py`, `core/settings.py`, `core/db.py`
- Test: `tests/test_db_settings.py`

**Interfaces:**
- Consumes: Python 3.12 stdlib (`sqlite3`, `json`, `os`, `pathlib`, `tempfile`, `datetime`).
- Produces:
  - `core.paths.get_data_dir() -> Path`
  - `core.paths.get_db_path() -> Path` (honors `AGY_PULSE_DB` else `~/.gemini/antigravity/plugin_data/agy-pulse/telemetry.db`)
  - `core.paths.get_settings_path() -> Path` (honors `AGY_PULSE_SETTINGS`)
  - `core.paths.get_runtime_state_path() -> Path` (honors `AGY_PULSE_RUNTIME_STATE`)
  - `core.settings.DEFAULT_SETTINGS: dict[str, object]`
  - `core.settings.load_settings(path: Path | None = None) -> dict[str, object]`
  - `core.settings.save_settings(patch: dict[str, object], path: Path | None = None) -> dict[str, object]` (atomic temp-file + `os.replace`)
  - `core.db.connect(db_path: Path | None = None) -> sqlite3.Connection` (WAL, `busy_timeout=3000`, `row_factory=sqlite3.Row`)
  - `core.db.init_db(db_path: Path | None = None) -> int` (runs numbered migrations up to `SCHEMA_VERSION = 1`, seeds 3 default accounts `acc-1`, `acc-2`, `acc-3` if `accounts` is empty)

- [ ] **Step 1: Initialize Git repo & branch in `C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse`**

Run: `git init -b main && git checkout -b feat/agy-pulse-phase1`
Expected: branch `feat/agy-pulse-phase1` active (docs in `docs/superpowers/` preserved).

- [ ] **Step 2: Write the failing tests in `tests/test_db_settings.py`**

```python
import multiprocessing
import os
import tempfile
import unittest
from pathlib import Path
from core import db, paths, settings

def _worker_insert(db_path_str: str, worker_id: int) -> None:
    conn = db.connect(Path(db_path_str))
    for i in range(25):
        conn.execute(
            "INSERT INTO account_events(ts, account_id, event_type, pool, note) VALUES (?, ?, ?, ?, ?)",
            (f"2026-12-03T10:00:{i:02d}Z", "acc-1", "switch", "gemini", f"w{worker_id}"),
        )
        conn.commit()
    conn.close()

class TestDbAndSettings(unittest.TestCase):
    def test_init_db_creates_all_tables_and_three_default_accounts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "telemetry.db"
            version = db.init_db(db_path)
            self.assertEqual(version, 1)
            conn = db.connect(db_path)
            tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            expected = {
                "schema_migrations", "sessions", "tasks", "steps_rollup",
                "accounts", "account_events", "quota_snapshots",
                "model_catalog", "bandit_state", "monthly_rollups",
            }
            self.assertTrue(expected.issubset(tables))
            accounts = conn.execute("SELECT id, is_active FROM accounts ORDER BY id").fetchall()
            self.assertEqual(len(accounts), 3)
            self.assertEqual(sum(a["is_active"] for a in accounts), 1)
            conn.close()

    def test_settings_roundtrip_and_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sp = Path(tmp) / "settings.json"
            s = settings.load_settings(sp)
            self.assertEqual(s["inlineFooterMode"], "alerts_only")
            self.assertFalse(s["autoLaunchPopup"])
            self.assertFalse(s["globalHotkeyEnabled"])
            self.assertEqual(s["globalHotkey"], "Ctrl+Alt+P")
            self.assertEqual(s["idleCutoffMinutes"], 10)
            updated = settings.save_settings({"inlineFooterMode": "always", "globalHotkeyEnabled": True}, sp)
            self.assertEqual(updated["inlineFooterMode"], "always")
            self.assertTrue(settings.load_settings(sp)["globalHotkeyEnabled"])

    def test_concurrent_wal_writes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "telemetry.db"
            db.init_db(db_path)
            p1 = multiprocessing.Process(target=_worker_insert, args=(str(db_path), 1))
            p2 = multiprocessing.Process(target=_worker_insert, args=(str(db_path), 2))
            p1.start(); p2.start(); p1.join(15); p2.join(15)
            self.assertEqual(p1.exitcode, 0)
            self.assertEqual(p2.exitcode, 0)
            conn = db.connect(db_path)
            count = conn.execute("SELECT COUNT(*) AS c FROM account_events").fetchone()["c"]
            self.assertEqual(count, 50)
            conn.close()
```

- [ ] **Step 3: Run test to verify it fails**

Run: `python -m unittest tests/test_db_settings.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'core'`.

- [ ] **Step 4: Create `plugin.json`, `requirements.txt`, `core/__init__.py`, `core/paths.py`, `core/settings.py`, `core/db.py`**

- `plugin.json`: valid keys only (`name: "agy-pulse"`, `displayName: "Agy Pulse"`, `description`, `version: "1.0.0"`, `logo: "assets/logo.svg"`, 3 `suggestedPrompts`).
- `requirements.txt`: exact pinned versions:
  ```text
  pywebview==6.2.1
  mcp==2.3.0
  pytest==9.2.0
  ```
- `core/db.py`: implement `connect()` with `PRAGMA journal_mode=WAL; PRAGMA busy_timeout=3000; PRAGMA synchronous=NORMAL; PRAGMA foreign_keys=ON;` and `init_db()` creating all 9 domain tables matching Spec §5.2 (`sessions`, `tasks`, `steps_rollup`, `accounts`, `account_events`, `quota_snapshots`, `model_catalog`, `bandit_state`, `monthly_rollups`) plus `schema_migrations`, seeding 3 default accounts (`acc-1` "Conta 1" `#2A9D8F` active=1, `acc-2` "Conta 2" `#C59D5F` active=0, `acc-3` "Conta 3" `#3B82F6` active=0).

- [ ] **Step 5: Run tests to verify pass & commit**

Run: `python -m unittest tests/test_db_settings.py -v`
Expected: PASS (3 tests).

```bash
git add plugin.json requirements.txt core/ tests/test_db_settings.py docs/
git commit -m "feat(core): add canonical paths, atomic settings, and SQLite WAL schema"
```

---

### Task 2: Embedded `model-cost-router` Skill, Machine-Readable `model-matrix.json` & Counterfactual Pricing

**Tier:** `T2` *(mapped via `model-cost-router/references/model-matrix.md`)*

**Files:**
- Create: `skills/model-cost-router/SKILL.md`, `skills/model-cost-router/references/model-matrix.md`, `skills/model-cost-router/references/model-matrix.json`, `skills/model-cost-router/references/refresh-models-protocol.md`, `skills/model-cost-router/references/heavy-modes-playbook.md`, `core/pricing.py`, `core/counterfactual.py`
- Test: `tests/test_pricing_counterfactual.py`

**Interfaces:**
- Consumes: `core.paths`, `core.db`, existing files from `C:\Users\eliaq\.gemini\config\skills\model-cost-router\`.
- Produces:
  - `core.pricing.ModelSpec` (dataclass: `model_id`, `display_name`, `model_family`, `effort`, `tier`, `pool`, `input_per_1m`, `cached_per_1m`, `output_per_1m`, `context_window`, `status`, `pareto_dominated`, `priced: bool`)
  - `core.pricing.load_matrix(matrix_json_path: Path | None = None, live_catalog_path: Path | None = None) -> dict[str, object]`
  - `core.pricing.resolve_model(raw_model_id: str, matrix: dict[str, object]) -> ModelSpec`
  - `core.pricing.compute_cost_usd(spec: ModelSpec, input_tokens: int, cache_read_tokens: int, output_tokens: int) -> float`
  - `core.pricing.check_matrix_health(matrix: dict[str, object], today_iso: str | None = None) -> dict[str, object]` (returns `ttl_expired`, `days_old`, `sunset_models`, `pareto_dominated_models`)
  - `core.counterfactual.compute_savings(actual_usd: float, input_tokens: int, cache_read_tokens: int, output_tokens: int, baseline_model_id: str, matrix: dict[str, object]) -> dict[str, float]` (returns `baseline_usd`, `savings_usd`, `savings_pct`)

- [ ] **Step 1: Write the failing tests in `tests/test_pricing_counterfactual.py`**

```python
import unittest
from pathlib import Path
from core import counterfactual, pricing

class TestPricingAndCounterfactual(unittest.TestCase):
    def test_known_model_pricing_with_cache_discount(self) -> None:
        matrix = pricing.load_matrix()
        spec = pricing.resolve_model("gemini-4-neon-low", matrix)
        self.assertEqual(spec.tier, "T2")
        self.assertEqual(spec.effort, "low")
        self.assertTrue(spec.priced)
        # 100k cold ($0.30) + 900k cached ($0.135) + 10k output ($0.15) = $0.585
        usd = pricing.compute_cost_usd(spec, 100_000, 900_000, 10_000)
        self.assertAlmostEqual(usd, 0.585, places=4)

    def test_pareto_dominated_and_sunset_flags(self) -> None:
        matrix = pricing.load_matrix()
        self.assertTrue(pricing.resolve_model("gemini-4-hydrogen-medium", matrix).pareto_dominated)
        self.assertEqual(pricing.resolve_model("gemini-4-argon-high", matrix).status, "sunset")

    def test_unknown_model_graceful_fallback(self) -> None:
        matrix = pricing.load_matrix()
        spec = pricing.resolve_model("gemini-5-quantum-high", matrix)
        self.assertEqual(spec.tier, "unknown")
        self.assertEqual(spec.effort, "high")
        self.assertFalse(spec.priced)
        self.assertEqual(pricing.compute_cost_usd(spec, 10_000, 5_000, 1_000), 0.0)

    def test_counterfactual_savings_positive_for_cheaper_model(self) -> None:
        matrix = pricing.load_matrix()
        actual = pricing.compute_cost_usd(pricing.resolve_model("gemini-4-hydrogen-low", matrix), 100_000, 0, 10_000)
        res = counterfactual.compute_savings(actual, 100_000, 0, 10_000, "gemini-4-neon-high", matrix)
        self.assertGreater(res["savings_usd"], 0.0)
        self.assertAlmostEqual(res["savings_pct"], 50.0, places=1)

    def test_ttl_health_flags_expired_matrix(self) -> None:
        matrix = pricing.load_matrix()
        health = pricing.check_matrix_health(matrix, today_iso="2027-01-15")
        self.assertTrue(health["ttl_expired"])
        self.assertGreater(health["days_old"], 30)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests/test_pricing_counterfactual.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'core.pricing'`.

- [ ] **Step 3: Copy & adapt `skills/model-cost-router/` + create `references/model-matrix.json`, `core/pricing.py`, `core/counterfactual.py`**

- Copy `SKILL.md`, `references/model-matrix.md`, `references/refresh-models-protocol.md`, `references/heavy-modes-playbook.md` from `C:\Users\eliaq\.gemini\config\skills\model-cost-router\`.
- Update `references/refresh-models-protocol.md` Step 3 to require updating **both** `references/model-matrix.md` and `references/model-matrix.json` in lockstep, and note `SKILL.md` integrates live telemetry from `agy-pulse_get_usage_summary` / `agy-pulse_get_recommendation`.
- Create `references/model-matrix.json` encoding `last_verified: "2026-12-03"`, `ttl_days: 30`, `tiers` (`T1..T4`), `models` (explicit entries for `gemini-4-hydrogen-{low,medium,high,xhigh}`, `gemini-4-neon-{low,medium,high,xhigh}`, `gemini-4-carbon-{low,medium,high,xhigh}`, `gemini-4-argon-*` as `sunset`, `gemini-3.8-flash-*` as `sunset`, `claude-*-5.5-*` on pool `claude_gpt`) with exact prices from `model-matrix.md`.
- Implement `core/pricing.py` and `core/counterfactual.py`: merge optional `live_catalog_path` (`GetAvailableModels` JSON) for `context_window` / `display_name`; parse trailing `-(low|medium|high|xhigh)$` on unknown models cleanly without raising.

- [ ] **Step 4: Run tests to verify pass & commit**

Run: `python -m unittest tests/test_pricing_counterfactual.py -v`
Expected: PASS (5 tests).

```bash
git add skills/model-cost-router/ core/pricing.py core/counterfactual.py tests/test_pricing_counterfactual.py
git commit -m "feat(pricing): embed model-cost-router, model-matrix.json, and counterfactual calculator"
```

### Block A → Block B Handoff (`text` codeblock)

```text
Execute Block B (Tasks 3–5) of the agy-pulse Implementation Plan.
Model + Effort: Gemini 4 Neon (Low) [T2 via model-matrix.md]
Worktree (exact absolute path): C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse
Branch: feat/agy-pulse-phase1 (continue on this exact worktree & branch — do NOT create a new branch)
Spec: C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse\docs\superpowers\specs\2026-12-03-agy-pulse-design.md
Plan: C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse\docs\superpowers\plans\2026-12-03-agy-pulse-implementation-plan.md (Block B: Tasks 3–5)
Completed state: Block A committed (Tasks 1–2 passing: core/paths, core/settings, core/db WAL, skills/model-cost-router, core/pricing, core/counterfactual).
Guardrails: 100% Python stdlib in core/ and hooks/; hooks must stay <120ms; zero raw prompt/code stored in SQLite; pin Review Focus tests #3, #4, #5.
```

---

## MACRO-FASE 1 — Block B: Telemetry Collector, Multi-Account, Quota & Hooks (`T2`)

### Task 3: Incremental `transcript.jsonl` Parser, Archetype Classifier & Subagent Deduplication

**Tier:** `T2` *(mapped via `model-cost-router/references/model-matrix.md`)*

**Files:**
- Create: `core/transcript.py`
- Test: `tests/test_transcript.py`

**Interfaces:**
- Consumes: `core.db`, `core.pricing`, `core.counterfactual`.
- Produces:
  - `core.transcript.read_new_events(transcript_path: Path, byte_offset: int) -> tuple[list[dict[str, object]], int]` (returns parsed JSONL objects and new safe `byte_offset`; stops before any incomplete trailing line without advancing past it)
  - `core.transcript.classify_archetype(tool_counts: dict[str, int], tool_error_count: int) -> str` (returns one of `research`, `plan`, `code_edit`, `debug`, `review`, `refactor`, `ops`, `chat`)
  - `core.transcript.extract_subagent_refs(events: list[dict[str, object]]) -> list[tuple[str, str]]` (list of `(child_conv_id, child_transcript_path)` from `invoke_subagent` tool results)
  - `core.transcript.ingest_delta(conn: sqlite3.Connection, conversation_id: str, transcript_path: Path, matrix: dict[str, object], baseline_model_id: str, account_id: str, project_name: str, finalize_task: bool = False) -> dict[str, object]`
  - `core.transcript.get_latest_primary_conversation_id(conn: sqlite3.Connection) -> str | None` (excludes `is_subagent = 1`)

- [ ] **Step 1: Write the failing tests in `tests/test_transcript.py`**

```python
import json
import tempfile
import unittest
from pathlib import Path
from core import db, pricing, transcript

class TestTranscriptIngest(unittest.TestCase):
    def test_partial_jsonl_line_preserves_offset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "transcript.jsonl"
            line1 = json.dumps({"step_index": 0, "type": "USER_INPUT", "created_at": "2026-12-03T10:00:00Z"}) + "\n"
            partial = '{"step_index": 1, "type": "PLANNER_RESPO'
            p.write_text(line1 + partial, encoding="utf-8")
            events, new_offset = transcript.read_new_events(p, 0)
            self.assertEqual(len(events), 1)
            self.assertEqual(new_offset, len(line1.encode("utf-8")))

    def test_subagent_dedup_and_popup_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            matrix = pricing.load_matrix()
            child_tr = Path(tmp) / "child.jsonl"
            child_tr.write_text(
                json.dumps({"step_index": 0, "type": "PLANNER_RESPONSE", "model": "gemini-4-hydrogen-low",
                            "input_tokens": 10000, "cache_read_tokens": 0, "output_tokens": 500,
                            "created_at": "2026-12-03T10:00:05Z"}) + "\n", encoding="utf-8"
            )
            parent_tr = Path(tmp) / "parent.jsonl"
            parent_lines = [
                {"step_index": 0, "type": "USER_INPUT", "created_at": "2026-12-03T10:00:00Z"},
                {"step_index": 1, "type": "PLANNER_RESPONSE", "model": "gemini-4-neon-low",
                 "input_tokens": 20000, "cache_read_tokens": 10000, "output_tokens": 1000,
                 "created_at": "2026-12-03T10:00:02Z", "tool_calls": [{"name": "invoke_subagent"}]},
                {"step_index": 2, "type": "GENERIC", "created_at": "2026-12-03T10:00:03Z",
                 "content": json.dumps({"conversationId": "child-uuid-1", "logAbsoluteUri": child_tr.as_uri()})},
            ]
            parent_tr.write_text("\n".join(json.dumps(x) for x in parent_lines) + "\n", encoding="utf-8")
            summary = transcript.ingest_delta(conn, "parent-uuid-1", parent_tr, matrix, "gemini-4-neon-high", "acc-1", "proj", finalize_task=True)
            self.assertEqual(summary["subagent_count"], 1)
            self.assertGreater(summary["subagent_usd_equivalent"], 0.0)
            # Mark child ingest too — must remain is_subagent=1 and not hijack primary focus
            transcript.ingest_delta(conn, "child-uuid-1", child_tr, matrix, "gemini-4-neon-high", "acc-1", "proj", finalize_task=True)
            self.assertEqual(transcript.get_latest_primary_conversation_id(conn), "parent-uuid-1")
            conn.close()

    def test_archetype_classification_and_cache_miss_detection(self) -> None:
        self.assertEqual(transcript.classify_archetype({"read_file": 4, "search_web": 2}, 0), "research")
        self.assertEqual(transcript.classify_archetype({"edit_file": 3, "run_command": 2}, 2), "debug")
        self.assertEqual(transcript.classify_archetype({"edit_file": 5}, 0), "refactor")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests/test_transcript.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'core.transcript'`.

- [ ] **Step 3: Implement `core/transcript.py`**

- Use binary `rb` file reading from `byte_offset`, splitting only complete `\n`-terminated lines so `new_offset` never skips a partial line.
- Detect `cache_miss_events` whenever `model` changes from the previous `PLANNER_RESPONSE` in the same session or `input + cache_read` drops by `> 40%` (which also increments `compaction_epoch`).
- Never persist `content`, `thinking`, or `args` text into SQLite — store only tool names, counts, byte sizes (`top_heavy_tools_json`), token integers, and timestamps.

- [ ] **Step 4: Run tests to verify pass & commit**

Run: `python -m unittest tests/test_transcript.py -v`
Expected: PASS (3 tests).

```bash
git add core/transcript.py tests/test_transcript.py
git commit -m "feat(transcript): add incremental JSONL parser, archetype classifier, and subagent dedup"
```

---

### Task 4: Passive Multi-Account Timeline, Active Work Hours & 5h/Weekly Quota Calibration

**Tier:** `T2` *(mapped via `model-cost-router/references/model-matrix.md`)*

**Files:**
- Create: `core/accounts.py`, `core/quota.py`
- Test: `tests/test_accounts_quota.py`

**Interfaces:**
- Consumes: `core.db`, `core.settings`.
- Produces:
  - `core.accounts.list_accounts(conn: sqlite3.Connection) -> list[dict[str, object]]`
  - `core.accounts.upsert_account(conn: sqlite3.Connection, account_id: str, label: str, color_token: str, plan_tier: str = "Pro") -> dict[str, object]`
  - `core.accounts.switch_account(conn: sqlite3.Connection, target_account_id: str, exhausted_window: str | None = None, pool: str = "gemini", note: str = "", ts: str | None = None) -> dict[str, object]` (if `exhausted_window` is `"5h"` or `"weekly"`, logs `quota_exhausted_<window>` on the previous active account before logging `switch` to target — never resets history)
  - `core.accounts.compute_active_work_hours(conn: sqlite3.Connection, idle_cutoff_minutes: int = 10, since_iso: str | None = None) -> dict[str, object]` (returns `total_hours`, `by_account`, `timeline_blocks`)
  - `core.accounts.compute_quota_autonomy_stats(conn: sqlite3.Connection, idle_cutoff_minutes: int = 10) -> dict[str, object]` (average active hours & tasks per exhausted quota cycle per account + combined 3-account autonomy)
  - `core.quota.record_snapshot(conn: sqlite3.Connection, account_id: str, pool: str, window_type: str, remaining_fraction: float, source: str, reset_time: str | None = None, ts: str | None = None) -> dict[str, object]`
  - `core.quota.estimate_task_quota_pct(conn: sqlite3.Connection, account_id: str, pool: str, usd_equivalent: float) -> tuple[float | None, str]` (returns `(pct_delta, quota_source)`)

- [ ] **Step 1: Write the failing tests in `tests/test_accounts_quota.py`**

```python
import tempfile
import unittest
from pathlib import Path
from core import accounts, db, quota

class TestAccountsAndQuota(unittest.TestCase):
    def test_switch_with_exhaustion_preserves_aggregate_and_computes_hours(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            # Two contiguous tasks on acc-1 (10:00-10:30, 10:35-11:05 -> 65 min active; gap 5m <= 10m)
            # One task after 45m break (11:50-12:20 -> 30 min active) -> total 95 min on acc-1
            for seq, (s, e) in enumerate([
                ("2026-12-03T10:00:00Z", "2026-12-03T10:30:00Z"),
                ("2026-12-03T10:35:00Z", "2026-12-03T11:05:00Z"),
                ("2026-12-03T11:50:00Z", "2026-12-03T12:20:00Z"),
            ], 1):
                conn.execute(
                    "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, model_id, tier, usd_equivalent) "
                    "VALUES ('c1', ?, 'acc-1', ?, ?, 1800, 'gemini-4-neon-low', 'T2', 0.20)", (seq, s, e)
                )
            conn.commit()
            accounts.switch_account(conn, "acc-2", exhausted_window="5h", ts="2026-12-03T12:21:00Z")
            work = accounts.compute_active_work_hours(conn, idle_cutoff_minutes=10)
            self.assertAlmostEqual(work["total_hours"], 95.0 / 60.0, places=2)
            autonomy = accounts.compute_quota_autonomy_stats(conn, idle_cutoff_minutes=10)
            self.assertAlmostEqual(autonomy["by_account"]["acc-1"]["avg_5h_hours"], 95.0 / 60.0, places=2)
            conn.close()

    def test_quota_reset_does_not_poison_calibration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            quota.record_snapshot(conn, "acc-1", "gemini", "5h", 0.50, "manual_calibration", ts="2026-12-03T10:00:00Z")
            conn.execute(
                "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, model_id, tier, usd_equivalent) "
                "VALUES ('c1', 1, 'acc-1', '2026-12-03T10:05:00Z', '2026-12-03T10:15:00Z', 600, 'gemini-4-neon-low', 'T2', 1.00)"
            )
            conn.commit()
            quota.record_snapshot(conn, "acc-1", "gemini", "5h", 0.30, "manual_calibration", ts="2026-12-03T10:20:00Z")
            # Now simulate 5h reset jumping from 0.30 -> 1.00
            quota.record_snapshot(conn, "acc-1", "gemini", "5h", 1.00, "manual_calibration", ts="2026-12-03T15:05:00Z")
            pct, source = quota.estimate_task_quota_pct(conn, "acc-1", "gemini", 0.50)
            self.assertEqual(source, "calibrated_est")
            self.assertAlmostEqual(pct, 10.0, places=1)  # 20% per $1.00 -> $0.50 = 10%
            conn.close()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests/test_accounts_quota.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'core.accounts'`.

- [ ] **Step 3: Implement `core/accounts.py` and `core/quota.py`**

- In `compute_active_work_hours`: sort task `[started_at, ended_at]` intervals, merge adjacent intervals on the same account when gap `<= idle_cutoff_minutes * 60` seconds; never double-count overlapping tasks.
- In `quota.record_snapshot`: compute `pct_per_usd` only when `prev.remaining_fraction > curr.remaining_fraction` and interval USD `> 0.001`; ignore positive jumps (window resets) so calibration stays positive and accurate via EWMA (`alpha = 0.4`).

- [ ] **Step 4: Run tests to verify pass & commit**

Run: `python -m unittest tests/test_accounts_quota.py -v`
Expected: PASS (2 tests).

```bash
git add core/accounts.py core/quota.py tests/test_accounts_quota.py
git commit -m "feat(accounts,quota): add passive multi-account timeline, active hours, and reset-safe quota calibration"
```

---

### Task 5: Fast Stdlib Hooks (`hooks/collect.py` + `hooks.json`) & Optional `agy` CLI `statusLine` Bridge

**Tier:** `T2` *(mapped via `model-cost-router/references/model-matrix.md`)*

**Files:**
- Create: `hooks/collect.py`, `hooks.json`, `bridge/cli_statusline.py`
- Test: `tests/test_hooks_bridge.py`

**Interfaces:**
- Consumes: `core.paths`, `core.settings`, `core.db`, `core.pricing`, `core.transcript`, `core.quota`, `core.accounts`.
- Produces:
  - `hooks/collect.py` CLI reading Antigravity hook JSON on `stdin` and emitting valid hook JSON on `stdout` (`{}` or `{"injectSteps": [{"systemMessage": {"systemMessage": "", "metadata": {"user_markdown": "..."}}}]}`).
  - `hooks.json` registering `SessionStart`, `PreInvocation`, `PostInvocation`, `Stop` pointing to `python ./hooks/collect.py` with `timeout: 5`.
  - `bridge/cli_statusline.py` CLI reading Antigravity CLI `statusLine` JSON on `stdin`, recording exact `quota.<bucket>.remaining_fraction` snapshots + reconciling account label by SHA-256 hash of `email`, and printing a compact one-line status string to `stdout`.

- [ ] **Step 1: Write the failing tests in `tests/test_hooks_bridge.py`**

```python
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class TestHooksAndCliBridge(unittest.TestCase):
    def test_stop_hook_latency_and_user_markdown_modes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "AGY_PULSE_DB": str(Path(tmp) / "t.db"), "AGY_PULSE_SETTINGS": str(Path(tmp) / "s.json")}
            tr = Path(tmp) / "transcript.jsonl"
            lines = [
                json.dumps({"step_index": i, "type": "PLANNER_RESPONSE", "model": "gemini-4-neon-low",
                            "input_tokens": 1000 + i * 200, "cache_read_tokens": 160000, "output_tokens": 200,
                            "created_at": f"2026-12-03T10:{i // 60:02d}:{i % 60:02d}Z"})
                for i in range(200)
            ]
            tr.write_text("\n".join(lines) + "\n", encoding="utf-8")
            payload = {
                "hookEventName": "Stop", "conversationId": "conv-1",
                "transcriptPath": str(tr), "modelName": "gemini-4-neon-low",
                "cwd": tmp, "terminationReason": "NO_TOOL_CALL", "fullyIdle": True,
            }
            t0 = time.perf_counter()
            proc = subprocess.run([sys.executable, str(ROOT / "hooks" / "collect.py")],
                                  input=json.dumps(payload), text=True, capture_output=True, env=env, check=True)
            elapsed_ms = (time.perf_counter() - t0) * 1000
            out = json.loads(proc.stdout)
            # Default inlineFooterMode="alerts_only" triggers on >150k context with systemMessage=""
            self.assertIn("injectSteps", out)
            sm = out["injectSteps"][0]["systemMessage"]
            self.assertEqual(sm["systemMessage"], "")
            self.assertIn("user_markdown", sm["metadata"])
            self.assertLess(elapsed_ms, 500)  # includes Python subprocess spawn on Windows; internal ingest <120ms

    def test_cli_statusline_bridge_records_exact_quota_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            env = {**os.environ, "AGY_PULSE_DB": str(db_path), "AGY_PULSE_SETTINGS": str(Path(tmp) / "s.json")}
            payload = {
                "conversation_id": "conv-cli-1", "email": "dev@example.com",
                "model": {"id": "gemini-4-neon-low", "display_name": "Gemini 4 Neon (Low)", "effort": "low"},
                "context_window": {"used_percentage": 12.5, "total_input_tokens": 50000, "total_output_tokens": 4000, "context_window_size": 1048576},
                "quota": {"gemini-weekly": {"remaining_fraction": 0.875, "reset_time": "2026-12-10T00:00:00Z", "reset_in_seconds": 600000}},
                "cost": {"total_usd": 0.12},
            }
            proc = subprocess.run([sys.executable, str(ROOT / "bridge" / "cli_statusline.py")],
                                  input=json.dumps(payload), text=True, capture_output=True, env=env, check=True)
            self.assertIn("87.5%", proc.stdout)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests/test_hooks_bridge.py -v`
Expected: FAIL because `hooks/collect.py` and `bridge/cli_statusline.py` do not exist.

- [ ] **Step 3: Implement `hooks/collect.py`, `hooks.json`, and `bridge/cli_statusline.py`**

- `hooks/collect.py`: fail-safe wrapper (never exits non-zero on transient IO issues so it never blocks the agent loop); logs internal timing; honors `inlineFooterMode` (`off`, `alerts_only` firing when context `>= 150_000` OR `cache_miss_events > 0` OR `tool_error_count >= 2`, or `always`).
- `hooks.json`: exact camelCase event keys (`SessionStart`, `PreInvocation`, `PostInvocation`, `Stop`) per `agy-customizations/docs/hooks.md`.
- `bridge/cli_statusline.py`: maps `quota.<bucket>` keys (`*5h*` -> `"5h"`, `*weekly*` -> `"weekly"`; `*claude*`/`*gpt*` -> `"claude_gpt"`, else `"gemini"`).

- [ ] **Step 4: Run tests to verify pass & commit**

Run: `python -m unittest tests/test_hooks_bridge.py -v`
Expected: PASS (2 tests).

```bash
git add hooks/collect.py hooks.json bridge/cli_statusline.py tests/test_hooks_bridge.py
git commit -m "feat(hooks,bridge): add fast stdlib telemetry hooks and official CLI statusLine bridge"
```

### Block B → Block C Handoff (`text` codeblock)

```text
Execute Block C (Tasks 6–8) of the agy-pulse Implementation Plan.
Model + Effort: Gemini 4 Neon (Medium) [T2-dense via model-matrix.md]
Worktree (exact absolute path): C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse
Branch: feat/agy-pulse-phase1 (continue on this exact worktree & branch — do NOT create a new branch)
Spec: C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse\docs\superpowers\specs\2026-12-03-agy-pulse-design.md
Plan: C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse\docs\superpowers\plans\2026-12-03-agy-pulse-implementation-plan.md (Block C: Tasks 6–8)
Completed state: Blocks A–B committed (Tasks 1–5 passing: core DB/settings/pricing/transcript/accounts/quota + fast hooks + CLI bridge).
Guardrails: Sidecar is SOLE owner of aux_pane; MCP App is SOLE owner of global sidebar (no duplicate aux_pane); pin pywebview==6.2.1 and mcp==2.3.0 in plugin .venv; keep GetAvailableModels (read-only) from desktop-context and NEVER call GetUserStatus.
```

---

## MACRO-FASE 1 — Block C: Sidecar, Floating WebView2 Popup & MCP Server (`T2`)

### Task 6: Unified Sidecar (`sidecars/hud/main.mjs` + MIT `context_report.py` + `sidecar.json`)

**Tier:** `T2` *(mapped via `model-cost-router/references/model-matrix.md`)*

**Files:**
- Create: `sidecars/hud/sidecar.json`, `sidecars/hud/package.json`, `sidecars/hud/context_report.py`, `sidecars/hud/main.mjs`, `core/queries.py`
- Test: `tests/test_sidecar_api.mjs`

**Interfaces:**
- Consumes: `core.db`, `core.settings`, `core.pricing`, `core.accounts`, `core.quota`, `core.transcript`, `sidecar_sdk` (Antigravity bundled).
- Produces:
  - `core/queries.py` CLI (`python core/queries.py <cmd> [json-args]`) returning JSON for `chat-state`, `global-state`, `switch-account`, `calibrate-quota`, `update-settings`, `accounts-list`.
  - Loopback HTTP API (`127.0.0.1:<ephemeral-port>`, written to `runtime_state.json`) & SidecarApp routes:
    - `GET /hud`, `GET /aux`, `GET /tokens.css`
    - `GET /api/chat?conversationId=<uuid>&workspace=<uri>` (combines `context_report.py --json` + `core/queries.py chat-state`; falls back to `get_latest_primary_conversation_id` when `conversationId` is omitted or closed)
    - `GET /api/global` (aggregated stats across all chats + 3-account timeline + active hours + quota autonomy + model matrix health + settings)
    - `POST /api/accounts/switch`, `POST /api/accounts/upsert`, `POST /api/quota/calibrate`, `POST /api/settings`, `POST /api/popup/toggle`
  - `sidecars/hud/sidecar.json` declaring `SIDECAR_UI_ENTRYPOINT_AUX_PANE` at path `/aux`.

- [ ] **Step 1: Write the failing test in `tests/test_sidecar_api.mjs`**

Test starting the loopback HTTP server exported by `sidecars/hud/main.mjs` (`startLoopbackServer({ port: 0, dbPath, settingsPath, uiDir })`), calling `GET /api/global`, `POST /api/accounts/switch`, `POST /api/quota/calibrate`, and `POST /api/settings`, asserting HTTP `200`, valid JSON structure, and persisted state.

- [ ] **Step 2: Run test to verify it fails**

Run: `node --test tests/test_sidecar_api.mjs`
Expected: FAIL because `sidecars/hud/main.mjs` does not exist.

- [ ] **Step 3: Implement `core/queries.py`, port `context_report.py` (preserving MIT header), and implement `sidecars/hud/main.mjs` + `sidecar.json`**

- Copy `context_report.py` from `C:\Users\eliaq\.gemini\config\plugins\desktop-context\sidecars\context\context_report.py` (retaining MIT license notice).
- Keep `GetAvailableModels` live catalog refresh (10-minute TTL, read-only `maxTokens`/`displayName`) with local fallback.
- Export `startLoopbackServer` cleanly so `node --test` can run without `sidecar_sdk` present, and only instantiate `SidecarApp` when running under Antigravity (`if (isMain)`).
- On `autoLaunchPopup: true`, spawn `hud_popup.py` automatically; `/api/popup/toggle` launches or signals show/hide via loopback control.

- [ ] **Step 4: Run tests to verify pass & commit**

Run: `node --test tests/test_sidecar_api.mjs`
Expected: PASS.

```bash
git add core/queries.py sidecars/hud/ tests/test_sidecar_api.mjs
git commit -m "feat(sidecar): add unified aux_pane sidecar, context_report integration, and loopback API"
```

---

### Task 7: Floating WebView2 Popup Daemon (`sidecars/hud/hud_popup.py`) + Configurable Win32 Hotkey

**Tier:** `T2` *(mapped via `model-cost-router/references/model-matrix.md`)*

**Files:**
- Create: `sidecars/hud/hud_popup.py`
- Test: `tests/test_hud_popup.py`

**Interfaces:**
- Consumes: `core.paths`, `core.settings`, `runtime_state.json` (`port`), `pywebview==6.2.1` (from `.venv`), Windows `ctypes.windll.user32` (`RegisterHotKey` / `UnregisterHotKey`).
- Produces:
  - `parse_hotkey(spec: str) -> tuple[int, int]` (parses e.g. `"Ctrl+Alt+P"` into `(modifiers_bitmask, vk_code)`)
  - `build_edge_fallback_cmd(url: str, width: int, height: int) -> list[str]`
  - `PopupBridge` JS-to-Python API exposed to WebView2 (`set_mode("pill"|"expanded")`, `set_always_on_top(bool)`, `save_position(x, y)`, `hide_window()`, `quit_popup()`)
  - CLI entrypoint `python sidecars/hud/hud_popup.py --url http://127.0.0.1:<port>/hud`

- [ ] **Step 1: Write the failing tests in `tests/test_hud_popup.py`**

```python
import unittest
from sidecars.hud import hud_popup

class TestHudPopupHelpers(unittest.TestCase):
    def test_parse_hotkey_ctrl_alt_p(self) -> None:
        mods, vk = hud_popup.parse_hotkey("Ctrl+Alt+P")
        self.assertEqual(mods, hud_popup.MOD_CONTROL | hud_popup.MOD_ALT)
        self.assertEqual(vk, ord("P"))

    def test_parse_hotkey_rejects_invalid(self) -> None:
        with self.assertRaises(ValueError):
            hud_popup.parse_hotkey("NotAKey+???")

    def test_edge_fallback_cmd_contains_app_url(self) -> None:
        cmd = hud_popup.build_edge_fallback_cmd("http://127.0.0.1:45123/hud", 360, 54)
        self.assertTrue(any("--app=http://127.0.0.1:45123/hud" in a for a in cmd))
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests/test_hud_popup.py -v`
Expected: FAIL with `ModuleNotFoundError`.

- [ ] **Step 3: Implement `sidecars/hud/hud_popup.py`**

- Use `webview.create_window("Agy Pulse", url, width=360, height=54, on_top=True, frameless=False, easy_drag=True, js_api=bridge)` with pill `(360, 54)` ↔ expanded `(420, 560)` dynamic resizing and position persistence in `settings.json`.
- If `settings["globalHotkeyEnabled"]` is `True`, start a lightweight daemon thread registering the hotkey via `ctypes.windll.user32.RegisterHotKey` that toggles `window.show()` / `window.hide()`, dynamically re-registering if `globalHotkey` changes.
- If `import webview` raises `ImportError`, fall back gracefully to `subprocess.Popen(build_edge_fallback_cmd(...))`.

- [ ] **Step 4: Run tests to verify pass & commit**

Run: `python -m unittest tests/test_hud_popup.py -v`
Expected: PASS (3 tests).

```bash
git add sidecars/hud/hud_popup.py tests/test_hud_popup.py
git commit -m "feat(popup): add WebView2 floating HUD daemon with configurable Win32 hotkey and Edge fallback"
```

---

### Task 8: MCP Server & `global` MCP App Backend (`mcp/server.py` + `mcp_config.json`)

**Tier:** `T2` *(mapped via `model-cost-router/references/model-matrix.md`)*

**Files:**
- Create: `mcp/server.py`, `mcp_config.json`
- Test: `tests/test_mcp_server.py`

**Interfaces:**
- Consumes: `core.queries`, `core.paths`, `core.settings`, `core.pricing`, `core.accounts`, `core.quota`, `ui/dashboard.html`, `mcp==2.3.0` (from `.venv`), official `ConversationService/CreateConversation` HTTP+JSON API.
- Produces:
  - Resource `ui://agy-pulse/dashboard.html` (`mime_type="text/html;profile=mcp-app"`, `_meta={"ui": {"prefersBorder": False}}`).
  - Tool `open_dashboard` with `_meta={"ui": {"resourceUri": "ui://agy-pulse/dashboard.html"}, "com.google.antigravity/ui": {"entrypoints": [{"type": "global", "title": "Agy Pulse"}]}}` (NO `aux_pane` entrypoint; handles `{}` input).
  - Agent-visible tools: `get_usage_summary`, `audit_session`, `get_recommendation` (returns deterministic `model-matrix.json` recommendation in Phase 1; upgraded to Bandit in Phase 2), `sync_catalog` (placeholder status in Phase 1; full `genai-prices` sync in Phase 2).
  - App-only tools (`_meta={"ui": {"visibility": ["app"]}}`): `app_get_dashboard`, `app_switch_account`, `app_upsert_account`, `app_calibrate_quota`, `app_update_settings`, `app_toggle_popup`, `app_start_model_refresh` (calls `ConversationService/CreateConversation` with `--refresh-models` prompt; falls back to returning `{"fallbackPrompt": "..."}` if LS env vars are absent).
  - `mcp_config.json` launching `${PLUGIN_ROOT}/.venv/Scripts/python.exe` with `${PLUGIN_ROOT}/mcp/server.py`.

- [ ] **Step 1: Write the failing tests in `tests/test_mcp_server.py`**

Verify:
1. `open_dashboard` declares ONLY `global` entrypoint and `ui://agy-pulse/dashboard.html` (never `aux_pane`).
2. All `app_*` tools declare `visibility: ["app"]` so they are hidden from the LLM context.
3. `app_get_dashboard()` returns complete structured JSON (`kpis`, `timeline`, `accounts`, `autonomy`, `archetype_matrix`, `model_matrix_health`, `settings`).
4. `app_start_model_refresh()` returns a clean `fallbackPrompt` referencing `refresh-models-protocol.md` when `ANTIGRAVITY_LS_ADDRESS` is unset.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests/test_mcp_server.py -v`
Expected: FAIL because `mcp/server.py` does not exist.

- [ ] **Step 3: Implement `mcp/server.py` and `mcp_config.json`**

- Keep pure tool handler functions importable and testable with stdlib (`core/*`), wrapping them with FastMCP (`mcp.server.fastmcp`) when running the stdio server.
- Enforce `< 1 MiB` result size on `open_dashboard` (return compact summary; full dataset served via `app_get_dashboard`).

- [ ] **Step 4: Run tests to verify pass & commit**

Run: `python -m unittest tests/test_mcp_server.py -v`
Expected: PASS.

```bash
git add mcp/server.py mcp_config.json tests/test_mcp_server.py
git commit -m "feat(mcp): add global MCP App server, agent audit tools, and app-only dashboard API"
```

### Block C → Block D Handoff (`text` codeblock)

```text
Execute Block D (Tasks 9–10) of the agy-pulse Implementation Plan.
Model + Effort: Gemini 4 Hydrogen (Low) [T3 via model-matrix.md — escalate to T2 after 2 identical failures]
Worktree (exact absolute path): C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse
Branch: feat/agy-pulse-phase1 (continue on this exact worktree & branch — do NOT create a new branch)
Spec: C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse\docs\superpowers\specs\2026-12-03-agy-pulse-design.md
Plan: C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse\docs\superpowers\plans\2026-12-03-agy-pulse-implementation-plan.md (Block D: Tasks 9–10)
Completed state: Blocks A–C committed (Tasks 1–8 passing: core, hooks, CLI bridge, sidecar API, WebView2 popup daemon, MCP server).
Guardrails: Follow Laudei Design System tokens strictly (Spec §5.5: Light #fcfcfc/#2A9D8F/#C59D5F, Dark #0f1419/#34d1bf/#d4ad6f/#1a2332, .glass-card, .hover-glow, never hardcode white text on colored badges, tabular-nums, Gradient Text); single-file HTML with CSP default-src 'none' (no external CDN scripts/fonts).
```

---

## MACRO-FASE 1 — Block D: Laudei Design System UI (`T3`)

### Task 9: Laudei Design Tokens, Floating Popup UI (`ui/hud.html`) & Side Panel (`ui/aux.html`)

**Tier:** `T3` *(mapped via `model-cost-router/references/model-matrix.md`)*

**Files:**
- Create: `ui/tokens.css`, `ui/hud.html`, `ui/aux.html`
- Test: `tests/test_ui_assets.py`

**Interfaces:**
- Consumes: Sidecar loopback HTTP API (`/api/chat`, `/api/global`, `/api/accounts/switch`, `/api/accounts/upsert`, `/api/quota/calibrate`, `/api/settings`, `/api/popup/toggle`) + `window.pywebview.api` (`PopupBridge`).
- Produces:
  - `ui/tokens.css`: exact Light & `[data-theme="dark"]` Laudei tokens, `.glass-card`, `.hover-glow`, radial-gradient canvas, typography helpers, atomic roundness, tabular-nums, micro-transitions (`180ms cubic-bezier(0.22, 1, 0.36, 1)`).
  - `ui/hud.html`: compact pill (`~360x54`) showing active account chip, model, context progress bar (green/amber/red zones at 120k/150k/180k), last task delta & expand toggle; expanded (`~420x560`) with 3 tabs (**Chat**, **Global**, **Config**) covering every toggle (global hotkey + keybind, auto-launch, inline footer mode `off`/`alerts_only`/`always`, 3 accounts switcher + "Cota acabou → Trocar conta", 1-click 5h/weekly quota calibration, `λ` profile & baseline).
  - `ui/aux.html`: Antigravity `aux_pane` view showing full `/context` proportional dot grid, category breakdown, active checkpoint/compactions, task delta timeline, top heavy files, and "Abrir/Fixar Popup HUD" CTA.

- [ ] **Step 1: Write the failing tests in `tests/test_ui_assets.py`**

Assert:
1. `ui/tokens.css` defines `#fcfcfc`, `#0f1419`, `#2A9D8F`, `#34d1bf`, `#C59D5F`, `#d4ad6f`, `.glass-card`, `.hover-glow`, and `tabular-nums`.
2. Neither `ui/hud.html` nor `ui/aux.html` references external `http://` or `https://` `<script>` or `<link>` tags (100% CSP/offline safe).
3. `ui/hud.html` contains controls for all required toggles (`inlineFooterMode`, `autoLaunchPopup`, `globalHotkeyEnabled`, `globalHotkey`, `lambdaProfile`, account switch & exhaustion trigger, quota calibration).

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests/test_ui_assets.py -v`
Expected: FAIL because `ui/` files do not exist.

- [ ] **Step 3: Implement `ui/tokens.css`, `ui/hud.html`, and `ui/aux.html`**

Inline `tokens.css` (or serve via `/tokens.css` on Sidecar) with smooth theme detection (`prefers-color-scheme` + Antigravity host theme sync) and accessible ARIA labels/keyboard focus rings.

- [ ] **Step 4: Run tests to verify pass & commit**

Run: `python -m unittest tests/test_ui_assets.py -v`
Expected: PASS.

```bash
git add ui/tokens.css ui/hud.html ui/aux.html tests/test_ui_assets.py
git commit -m "feat(ui): implement Laudei Design System tokens, floating HUD popup, and aux_pane view"
```

---

### Task 10: Single-File `global` MCP App Dashboard (`ui/dashboard.html`) & Plugin Logo (`assets/logo.svg`)

**Tier:** `T3` *(mapped via `model-cost-router/references/model-matrix.md`)*

**Files:**
- Create: `ui/dashboard.html`, `assets/logo.svg`
- Test: `tests/test_dashboard_contract.py`

**Interfaces:**
- Consumes: MCP App JSON-RPC over `postMessage` (`ui/initialize`, `ui/notifications/initialized`, `onhostcontextchanged`, `tools/call` against `app_*` tools) + Laudei Design System tokens.
- Produces:
  - Self-contained single-file `ui/dashboard.html` (`< 200 KiB`, zero external scripts/CSS, works inside Antigravity's `default-src 'none'` CSP iframe) rendering:
    - Hero header with Laudei Gradient Text (`Agy Pulse` — `from-primary to-secondary` light / `from-primary to-accent` dark);
    - Global KPIs across all chats & 3 accounts (active work hours, accumulated counterfactual savings, average cache hit, first-try success rate);
    - Interactive SVG **Multi-Account Timeline** (colored blocks per account, switch & quota-exhausted markers, zoom `24h` / `7d` / `30d`, average quota duration per account + combined 3-account autonomy);
    - **Task Archetype × Model/Tier** efficiency matrix;
    - **Model Matrix & TTL Panel** (`T1–T4`, days since `last_verified`, sunset/Pareto alerts + **"Pesquisar modelos novos (`--refresh-models`)"** button calling `app_start_model_refresh`);
    - **Recommendations** panel (shows Phase 1 progress bar `N / 25 tarefas coletadas` and unlocks Bandit cards in Phase 2);
    - **Settings** panel mirroring all configurable toggles + "Abrir Popup HUD".
  - `assets/logo.svg`: high-contrast square SVG (`>= 128x128`, transparent background, ~10% margin, Teal `#2A9D8F` + Gold `#C59D5F` pulse glyph legible on both light & dark themes).

- [ ] **Step 1: Write the failing tests in `tests/test_dashboard_contract.py`**

Assert:
1. `ui/dashboard.html` is `< 1 MiB`, has zero external `http(s)` script/stylesheet references, implements `ui/initialize` handshake, handles `hostContext.theme` to toggle `data-theme="dark"`, and wires `app_get_dashboard`, `app_switch_account`, `app_calibrate_quota`, `app_update_settings`, `app_toggle_popup`, and `app_start_model_refresh`.
2. `assets/logo.svg` is valid SVG with square `viewBox`.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests/test_dashboard_contract.py -v`
Expected: FAIL because `ui/dashboard.html` and `assets/logo.svg` do not exist.

- [ ] **Step 3: Implement `ui/dashboard.html` and `assets/logo.svg`**

- [ ] **Step 4: Run tests to verify pass & commit**

Run: `python -m unittest tests/test_dashboard_contract.py -v`
Expected: PASS.

```bash
git add ui/dashboard.html assets/logo.svg tests/test_dashboard_contract.py
git commit -m "feat(dashboard): add single-file Laudei global MCP App dashboard and plugin logo"
```

### Block D → Block E Handoff (`text` codeblock)

```text
Execute Block E (Task 11) of the agy-pulse Implementation Plan.
Model + Effort: Gemini 4 Hydrogen (Low) [T3 via model-matrix.md — escalate to T2 after 2 identical failures]
Worktree (exact absolute path): C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse
Branch: feat/agy-pulse-phase1 (continue on this exact worktree & branch — do NOT create a new branch)
Spec: C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse\docs\superpowers\specs\2026-12-03-agy-pulse-design.md
Plan: C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse\docs\superpowers\plans\2026-12-03-agy-pulse-implementation-plan.md (Block E: Task 11)
Completed state: Blocks A–D committed (Tasks 1–10 passing).
Guardrails: install.ps1 must create plugin-local .venv (never touch global Python) and NTFS junction without requiring admin; NEVER edit ~/.gemini/config/config.json; NEVER delete existing desktop-context or loose model-cost-router automatically (only document safe post-validation deactivation steps).
```

---

## MACRO-FASE 1 — Block E: Packaging, Windows Installer & E2E Smoke (`T3`)

### Task 11: Windows Installer (`.venv` + NTFS Junction), README & Manifest/E2E Smoke Tests

**Tier:** `T3` *(mapped via `model-cost-router/references/model-matrix.md`)*

**Files:**
- Create: `scripts/install.ps1`, `scripts/uninstall.ps1`, `README.md`
- Test: `tests/test_install_smoke.py`

**Interfaces:**
- Consumes: `requirements.txt`, `plugin.json`, `hooks.json`, `mcp_config.json`, `sidecars/hud/sidecar.json`.
- Produces:
  - `scripts/install.ps1` (supports `-DryRun` and `-TargetDir`): creates `.venv`, installs pinned `requirements.txt`, creates NTFS junction `~/.gemini/config/plugins/agy-pulse` → repo root, initializes `telemetry.db`.
  - `scripts/uninstall.ps1`: removes junction only, preserving `~/.gemini/antigravity/plugin_data/agy-pulse/`.
  - `README.md`: installation, Popup/Hotkey/Inline Footer configuration, passive 3-account workflow, optional `agy` CLI `statusLine` setup, and post-validation safe deactivation of `desktop-context` (`customization://desktop-context`) + archival of loose `model-cost-router`.

- [ ] **Step 1: Write the failing tests in `tests/test_install_smoke.py`**

Validate JSON schemas of `plugin.json` (only allowed top-level fields from `plugin/SKILL.md`), `hooks.json`, `mcp_config.json`, and `sidecars/hud/sidecar.json` (only `sidecar.json` declares `AUX_PANE`), plus run `scripts/install.ps1 -DryRun` verifying exit code `0`.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests/test_install_smoke.py -v`
Expected: FAIL because installer/README do not exist.

- [ ] **Step 3: Implement `scripts/install.ps1`, `scripts/uninstall.ps1`, and `README.md`**

- [ ] **Step 4: Run full Macro-Fase 1 test suite & commit**

Run: `python -m unittest discover -s tests -v && node --test tests/test_sidecar_api.mjs`
Expected: ALL PASS.

```bash
git add scripts/ README.md tests/test_install_smoke.py
git commit -m "feat(packaging): add Windows .venv + NTFS junction installer, docs, and manifest smoke tests"
```

### Block E → Final Review 1 Handoff (`text` codeblock)

```text
Execute Final Review (Macro-Fase 1) of the agy-pulse Implementation Plan.
Model + Effort: Gemini 4 Neon (High) [T1 via model-matrix.md]
Worktree (exact absolute path): C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse
Branch: feat/agy-pulse-phase1
Spec: C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse\docs\superpowers\specs\2026-12-03-agy-pulse-design.md
Plan: C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse\docs\superpowers\plans\2026-12-03-agy-pulse-implementation-plan.md (Review 1)
Task: Review full diff against Spec & Review Focus #1–#5, verify all Python & Node tests pass, run scripts/install.ps1 (after user OK), verify plugin discovery via GetAllPlugins, and hand back customization://agy-pulse link + safe deactivation guide for desktop-context.
```

---

> ### Pausa Operacional (Entre Macro-Fase 1 e Macro-Fase 2)
> Utilize o **`agy-pulse`** no dia a dia durante alguns dias até acumular **~25–30 tarefas reais** no `telemetry.db` e os primeiros ciclos de troca/esgotamento das 3 contas. Quando estiver pronto para ativar o motor adaptativo de recomendação, inicie o **Block F** abaixo.

---

## MACRO-FASE 2 — Block F: Adaptive Bandit Engine, `genai-prices` Sync & 90-Day Rollup (`T2`)

### Task 12: `core/bandit.py` — Discounted Thompson Sampling (EWMA) + Tier Cold-Start

**Tier:** `T2` *(mapped via `model-cost-router/references/model-matrix.md`)*

**Files:**
- Create: `core/bandit.py`
- Test: `tests/test_bandit.py`

**Interfaces:**
- Consumes: `core.db`, `core.pricing`, `core.settings`.
- Produces:
  - `core.bandit.LAMBDA_PROFILES: dict[str, float]` (`{"economic": 0.60, "balanced": 0.35, "max_quality": 0.15}`)
  - `core.bandit.compute_task_reward(task: dict[str, object], max_cost_ref: float, lam: float) -> tuple[float, float]` (returns `(estimated_success_0_1, pareto_reward)`)
  - `core.bandit.update_bandit_state(conn: sqlite3.Connection, matrix: dict[str, object], gamma: float = 0.95) -> int` (recomputes discounted posteriors in `bandit_state` with exponential decay `γ = 0.95` and 21-day half-life)
  - `core.bandit.recommend_model(conn: sqlite3.Connection, task_archetype: str, context_tokens: int, matrix: dict[str, object], lambda_profile: str = "balanced", min_tasks: int = 25, rng_seed: int | None = None) -> dict[str, object]` (returns `mode: "prior"|"bandit"`, `recommended_tier`, `recommended_model_id`, `confidence`, `evidence_summary`, `estimated_savings_pct`, `cold_start_candidate: str | None`)

- [ ] **Step 1: Write the failing tests in `tests/test_bandit.py`**

```python
import tempfile
import unittest
from pathlib import Path
from core import bandit, db, pricing

class TestBanditRecommendation(unittest.TestCase):
    def test_falls_back_to_matrix_prior_under_25_tasks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            matrix = pricing.load_matrix()
            rec = bandit.recommend_model(conn, "debug", 40_000, matrix, min_tasks=25)
            self.assertEqual(rec["mode"], "prior")
            self.assertEqual(rec["recommended_tier"], "T2")
            conn.close()

    def test_bandit_prefers_high_success_cheaper_model_and_inherits_tier_cold_start(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            matrix = pricing.load_matrix()
            # Insert 20 clean Neon Low ($0.08) + 10 clean Neon High ($0.32) debug tasks
            for i in range(20):
                conn.execute(
                    "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, "
                    "model_id, tier, task_archetype, context_after_tokens, tool_error_count, user_correction_flag, usd_equivalent) "
                    "VALUES ('c', ?, 'acc-1', '2026-12-03T10:00:00Z', '2026-12-03T10:02:00Z', 120, 'gemini-4-neon-low', 'T2', 'debug', 50000, 0, 0, 0.08)", (i,)
                )
            for i in range(20, 30):
                conn.execute(
                    "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, "
                    "model_id, tier, task_archetype, context_after_tokens, tool_error_count, user_correction_flag, usd_equivalent) "
                    "VALUES ('c', ?, 'acc-1', '2026-12-03T10:00:00Z', '2026-12-03T10:02:00Z', 120, 'gemini-4-neon-high', 'T1', 'debug', 50000, 0, 0, 0.32)", (i,)
                )
            conn.commit()
            bandit.update_bandit_state(conn, matrix)
            rec = bandit.recommend_model(conn, "debug", 50_000, matrix, lambda_profile="balanced", min_tasks=25, rng_seed=42)
            self.assertEqual(rec["mode"], "bandit")
            self.assertEqual(rec["recommended_model_id"], "gemini-4-neon-low")
            self.assertGreater(rec["estimated_savings_pct"], 50.0)
            conn.close()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests/test_bandit.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'core.bandit'`.

- [ ] **Step 3: Implement `core/bandit.py`**

- Context buckets: `small` (`< 60k`), `medium` (`60k–150k`), `large` (`>= 150k`).
- Never recommend a `sunset` or `pareto_dominated` model.
- When a new active model appears in `model-matrix.json` with `< 10` observed tasks, initialize its posterior from its Tier's aggregate mean with weak pseudo-count (`n0 = 3`) and expose it as `cold_start_candidate` when exploration is worthwhile.

- [ ] **Step 4: Run tests to verify pass & commit**

Run: `python -m unittest tests/test_bandit.py -v`
Expected: PASS (2 tests).

```bash
git add core/bandit.py tests/test_bandit.py
git commit -m "feat(bandit): add Discounted Thompson Sampling recommendation engine with Tier cold-start"
```

---

### Task 13: On-Demand `pydantic/genai-prices` Sync & Automatic 90-Day Monthly Rollup

**Tier:** `T2` *(mapped via `model-cost-router/references/model-matrix.md`)*

**Files:**
- Modify: `core/pricing.py`, `core/db.py`, `core/queries.py`, `mcp/server.py`, `sidecars/hud/main.mjs`
- Test: `tests/test_sync_rollup.py`

**Interfaces:**
- Consumes: `core.db`, `core.pricing`, `urllib.request` (explicit user trigger only — NEVER invoked from hooks).
- Produces:
  - `core.pricing.fetch_genai_prices_diff(matrix: dict[str, object], source_url: str = "https://raw.githubusercontent.com/pydantic/genai-prices/main/prices/new_data/v2/data_slim.json", raw_payload: dict | None = None) -> dict[str, object]` (returns `added`, `price_changes`, `unchanged_count` — reviewable before applying)
  - `core.pricing.apply_price_updates(matrix_json_path: Path, updates: list[dict[str, object]]) -> dict[str, object]`
  - `core.db.run_90d_rollup(conn: sqlite3.Connection, cutoff_iso: str) -> dict[str, int]` (idempotently aggregates `tasks` older than `cutoff_iso` into `monthly_rollups` by `(year_month, account_id, task_archetype, tier, model_id)` and prunes rolled-up `steps_rollup` / old raw `tasks`)

- [ ] **Step 1: Write the failing tests in `tests/test_sync_rollup.py`**

Verify:
1. `fetch_genai_prices_diff` with a mocked `data_slim.json` payload detects both a newly added Gemini model and a price drop without mutating `model-matrix.json` until `apply_price_updates` is called.
2. `run_90d_rollup` aggregates old tasks (> 90d) into `monthly_rollups`, preserves recent tasks (<= 90d), and is idempotent when executed twice.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests/test_sync_rollup.py -v`
Expected: FAIL.

- [ ] **Step 3: Implement sync & rollup in `core/pricing.py` and `core/db.py`, and expose via `core/queries.py`, `mcp/server.py`, and `sidecars/hud/main.mjs`**

- [ ] **Step 4: Run tests to verify pass & commit**

Run: `python -m unittest tests/test_sync_rollup.py -v`
Expected: PASS.

```bash
git add core/pricing.py core/db.py core/queries.py mcp/server.py sidecars/hud/main.mjs tests/test_sync_rollup.py
git commit -m "feat(phase2): add reviewable genai-prices sync and idempotent 90-day monthly rollup"
```

### Block F → Block G Handoff (`text` codeblock)

```text
Execute Block G (Task 14) of the agy-pulse Implementation Plan.
Model + Effort: Gemini 4 Hydrogen (Low) [T3 via model-matrix.md — escalate to T2 after 2 identical failures]
Worktree (exact absolute path): C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse
Branch: feat/agy-pulse-phase2 (continue on this exact worktree & branch)
Spec: C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse\docs\superpowers\specs\2026-12-03-agy-pulse-design.md
Plan: C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse\docs\superpowers\plans\2026-12-03-agy-pulse-implementation-plan.md (Block G: Task 14)
Completed state: Block F committed (Tasks 12–13 passing: core/bandit.py, genai-prices sync diff/apply, 90-day monthly_rollups).
Guardrails: Preserve Laudei Design System tokens & CSP default-src 'none'; render transparent evidence for every Bandit recommendation; require explicit preview confirmation before applying genai-prices diff.
```

---

## MACRO-FASE 2 — Block G: Adaptive UI Integration (`T3`)

### Task 14: Wire Bandit Recommendations & Pricing Sync Preview into Popup, `aux_pane`, Dashboard & Agent Tool

**Tier:** `T3` *(mapped via `model-cost-router/references/model-matrix.md`)*

**Files:**
- Modify: `ui/hud.html`, `ui/aux.html`, `ui/dashboard.html`, `mcp/server.py`, `sidecars/hud/main.mjs`
- Test: `tests/test_phase2_ui_integration.py`

**Interfaces:**
- Consumes: `core.bandit.recommend_model`, `core.pricing.fetch_genai_prices_diff`, `core.pricing.apply_price_updates`, `core.db.run_90d_rollup`.
- Produces:
  - Live recommendation badge + evidence card in `ui/hud.html` (Global tab & pill hint), `ui/aux.html`, and `ui/dashboard.html` (replaces Phase 1 `N/25` progress bar once `>= 25` tasks exist).
  - **"Sincronizar Preços (`genai-prices`)"** button + preview-diff modal in `ui/dashboard.html` (calls app-only `app_preview_price_sync` → user confirms → `app_apply_price_sync`).
  - Upgraded `agy-pulse_get_recommendation` agent tool returning full Bandit evidence and cold-start candidate when applicable.

- [ ] **Step 1: Write the failing tests in `tests/test_phase2_ui_integration.py`**

Assert `get_recommendation` returns `mode == "bandit"` after 25+ seeded tasks, and that `ui/dashboard.html` / `ui/hud.html` contain the Bandit evidence container and price-sync diff confirmation handlers with zero external scripts.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m unittest tests/test_phase2_ui_integration.py -v`
Expected: FAIL.

- [ ] **Step 3: Wire Bandit & Price Sync into UIs, MCP Server, and Sidecar**

- [ ] **Step 4: Run full Macro-Fase 1 + 2 test suite & commit**

Run: `python -m unittest discover -s tests -v && node --test tests/test_sidecar_api.mjs`
Expected: ALL PASS.

```bash
git add ui/ mcp/server.py sidecars/hud/main.mjs tests/test_phase2_ui_integration.py
git commit -m "feat(phase2-ui): integrate adaptive Bandit recommendations and genai-prices sync preview"
```

### Block G → Final Review 2 Handoff (`text` codeblock)

```text
Execute Final Review (Macro-Fase 2) of the agy-pulse Implementation Plan.
Model + Effort: Gemini 4 Neon (High) [T1 via model-matrix.md]
Worktree (exact absolute path): C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse
Branch: feat/agy-pulse-phase2
Spec: C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse\docs\superpowers\specs\2026-12-03-agy-pulse-design.md
Plan: C:\Users\eliaq\.gemini\antigravity\scratch\agy-pulse\docs\superpowers\plans\2026-12-03-agy-pulse-implementation-plan.md (Review 2)
Task: Review full Macro-Fase 2 diff, verify Bandit cold-start/decay/evidence behavior, verify 90-day rollup idempotency and genai-prices diff safety, and confirm full test suite passes.
```
