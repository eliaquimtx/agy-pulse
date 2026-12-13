---
name: writing-plans
description: Creates executable, TDD-ready implementation plans (Compact Single-File or Longitudinal Multi-File) grounded in live Agy Pulse telemetry (HierTS + Viterbi DP, empirical context ceilings, ACE/Reflexion error guardrails). Works 100% standalone from any spec, issue, or prompt without requiring prior brainstorming.
---

> **Language Rule:** Follow these instructions internally in English, but **always communicate with the user in the language the user writes in**.

# Writing Plans — Scale-Adaptive, Pulse-Grounded Implementation Planning

## Decoupled Standalone Entry

This skill is **100% standalone**:
- Never require or demand prior `brainstorming`.
- Accept any starting input: an approved design doc, a GitHub issue, existing code + requirements, or a direct user prompt.

---

## Step 1 — Closed-Loop Pulse Integration (Online-First, Offline-Safe)

At the start of planning, call **`agy-pulse_telemetry:get_planning_context(project_name=..., steps=...)`** with the candidate tasks:

- **Offline Fallback:** If `agy-pulse_telemetry` is unavailable or returns an error, emit one brief line:
  `[agy-pulse offline — static fallback]`
  and read `skills/model-cost-router/references/model-matrix.md` for tier mappings and static `140k–150k` context ceilings.

Use the returned planning context to ground every decision:

1. **Canonical 8-Category Tagging:** Tag every task with exactly one canonical Agy Pulse category so the HUD / DecisionEngine checklist aligns 1:1 with the plan:
   - `plan_design`
   - `ui_frontend`
   - `backend_logic`
   - `db_schema`
   - `deploy_infra`
   - `test_verify`
   - `git_release`
   - `debug_fix`
2. **Viterbi-Optimized Execution Blocks, Workload Split & Horizon Cliff Sizing:**
   - Group contiguous tasks into Execution Blocks using the plugin's live **HierTS** recommendations + **Viterbi DP** block grouping (never breaking KV cache for tiny savings).
   - **Workload Split (`T2` Execution vs Deep Reasoning/Debug):** Assign well-specified implementation blocks with locked interfaces/tests (`backend_logic`, `ui_frontend`, `db_schema`, `deploy_infra`) to the `T2` workhorse (`Hydrogen High/Xhigh` when active in `model-matrix.md`), and keep `plan_design`, dense `debug_fix`, `security_audit`, and open-ended refactors on `Neon Medium/High` (`T2`/`T1`).
   - **Horizon Cliff Block Sizing:** Keep any block assigned to `Hydrogen` bounded (`<= 6` focused tasks, `< 100k` context, explicit file paths & signatures). If a block exceeds `>= 8` tasks, `>= 100k` context, or requires open exploration/debugging, either split it or route it to `Neon Medium/High`.
   - Size each block safely below the target model's **empirical safe context ceiling** (`context_rot_ceilings`, falling back to `140k–150k` if unavailable).
   - Include the estimated **`% 5h quota`** per block in the **Execution Blocks & Tiers** table.
3. **ACE / Reflexion Error-Guided Guardrails (`adjustment_insights`):**
   - For recurring **`cause == "instruction"`** items (e.g., shell syntax traps, missing asset rebuilds, imprecise edit targets, unverified paths): synthesize **concise, actionable preventive rules** into **Global Constraints**, **Review Focus**, and the relevant **block handoff prompts** (only where prompt guidance prevents the error — never bloat with irrelevant history).
   - For recurring **`cause == "model"`** items in a category: respect the elevated tier/model floor recommended by HierTS and include the **Think-Then-Escalate (Stop & Escalate) Circuit Breaker** explicitly (`Hydrogen Low -> Hydrogen High / Neon Medium`; `Hydrogen High -> Neon Medium / High`; `Neon Medium -> Neon High`): after 2 identical failures or horizon degradation, stop tool calls, report root error + touched files, and emit a copyable handoff prompt for a New Chat or post-`/compact` escalation.
   - Ignore **`cause == "infra"`** and transient **`cause == "environment"`** noise in prompt rules (optionally noting a 1-line preflight check if persistent).
4. **Repo Friction Hotspots (`repo_friction_hotspots`):**
   - Flag any target file appearing in `repo_friction_hotspots` with extra boundary-test scrutiny in **Review Focus**.

---

## Step 2 — Scale-Adaptive & Longitudinal Plan Topology

Choose the plan format based on task scope and time horizon (or user preference):

### A. Compact Single-File Plan
- **Path:** `docs/superpowers/plans/YYYY-MM-DD-<topic>.md`
- **When to use:** Contained work (~1–4 execution blocks, completed in hours / 1–2 sessions).
- **Contents:** Goal, Architecture, Global Constraints (including ACE guardrails), Execution Blocks & Tiers table (`Block | Tasks | Category | Tier | Recommended Model | Est. % 5h Quota`), bite-sized TDD tasks with exact files & interfaces, Review Focus, Final Review (`T1`), and copy-pasteable `text` Block Transition Handoff Templates.

### B. Longitudinal Multi-File Plan
- **Path:** `docs/superpowers/plans/YYYY-MM-DD-<topic>/`
- **When to use:** Large, multi-day or multi-week initiatives spanning multiple macro-stages.
- **Structure:**
  - **`INDEX.md`**: Goal, Architecture, Global Constraints (including ACE guardrails), **Macro-Stage Dependency DAG**, **Master Execution Blocks & Quota Table**, **Living Progress & Checkpoint Ledger** (tracks stage status, completed commit SHAs, locked API/schema contracts from finished stages, open risks/decisions across days), and Next Handoff Pointer.
  - **`stage-01-<slug>.md`**, **`stage-02-<slug>.md`**, ... (`stage-NN-<slug>.md`): self-contained stage plans with exact files, interfaces (`Consumes` from prior stages / `Produces` for downstream stages), bite-sized TDD steps, stage-level verification exit gate, and copy-pasteable handoff blocks.
- **Context Hygiene Benefit:** Workers executing Stage N load only `INDEX.md` + `stage-0N-<slug>.md`, preventing context bloat on weeks-long roadmaps.

---

## Step 3 — Pre-Flight File & Symbol Verification

Before finalizing self-review:
1. Verify that **every existing file path** listed under "Modify" actually exists in the workspace.
2. Verify that **every existing symbol signature** referenced under "Consumes" or "Modify" matches the real codebase (preventing hallucinated targets during execution).

---

## Step 4 — Execution Hygiene & Automatic Handoffs

- **Default Execution Mode:** **Native by Blocks** (`1 Feature = 1 Worktree + 1 Branch + 1 PR`). Heavy modes (`EGM`, `subagent-driven-development`, `/swarm`, `/teamwork`, `/boost`) are **100% opt-in** — never push them unprompted.
- **TDD Granularity:** Every code task starts with a failing test, verifies failure, implements the minimal change, verifies pass, and commits with explicit `git add <files>`.
- **Automatic Handoff Block:** End every plan with a copy-pasteable `text` handoff block for the first execution block (grounded in live `agy-pulse_telemetry` model + effort recommendations, worktree path, branch, plan path + line range/stage file, base SHA, Horizon Cliff boundary if applicable, and Stop & Escalate fallback target).
