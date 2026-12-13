---
name: model-cost-router
description: Optimizes real Cost per Resolved Task and 5h/weekly quota usage in Antigravity using 4 abstract functional Tiers decoupled from model names, backed by live Agy Pulse telemetry (HierTS + Viterbi DP) with static offline fallback. Use when planning implementations, executing or finishing plan blocks to emit automatic handoffs, choosing model/effort per task, managing KV prompt cache and context ceilings (/compact vs. New Chat), or refreshing/recalibrating the model matrix.
---

> **Language Rule:** Follow these instructions internally in English, but **always communicate with the user in the language the user writes in**.

# Model Cost Router — Task Routing, KV-Cache Economics & Matrix Calibration

## Core Principle: Cost per Resolved Task (Pareto Frontier)

Never choose a model by raw **price per token** alone. In coding agents, reasoning tokens (`thinking`) are billed as output (often **100x** cached input and **5x** cold input), and every failure forces a retry turn that resends the entire conversation history (*Small Model Retry Tax*).

$$\text{Real Cost} = \frac{\sum (\text{Turns} \times \text{Context} + \text{Thinking} + \text{Retries})}{\text{First-Pass Verified Tasks}}$$

A stronger model at `low` effort that succeeds on the first pass frequently costs **less** (in dollars and in `% 5h quota`) than a smaller model at `medium` stuck in a fix loop; conversely, on **well-specified coding tasks**, a fast workhorse model at `high` effort with near-zero tool-call error rate can beat heavier models on real cost and weekly quota when thinking-token inflation stays bounded. **Never** select a Pareto-dominated or sunset configuration from the active matrix.

---

## Mandatory Online-First Protocol (`agy-pulse_telemetry`)

Whenever selecting a model/tier, sizing context blocks, checking quota risk, or emitting a handoff block:

1. **Online-First (Primary):** Call the `agy-pulse_telemetry` MCP server **before** picking models or sizing blocks:
   - Multi-step / project planning or block sizing: `get_planning_context(project_name=..., steps=...)`
   - Single-turn model selection: `get_recommendation(...)` or `get_routing_profile(project_name=...)`
   - Quota & prompt cost checks: `get_quota_forecast()`, `simulate_prompt_cost(...)`, `get_usage_summary()`, `audit_session()`, `get_diagnostics()`
   - Matrix inspection & OTA-safe updates: `get_model_matrix()`, `update_model_matrix(...)`
2. **Respect Live Telemetry:** Never silently override the live plugin recommendation (`HierTS` + `Viterbi DP`) with static `references/model-matrix.md` when `agy-pulse_telemetry` is online. If the user asks to compare against the benchmark prior, show both (`Live Bandit` vs. `Matrix Prior`).
3. **Explicit Offline Fallback:** If `agy-pulse_telemetry` is unavailable or returns an error, emit one brief line:
   `[agy-pulse offline — static fallback]`
   and fall back to `references/model-matrix.md` plus static KV-cache and `140k–150k` context heuristics.

---

## Stable Layer: The 4 Abstract Functional Tiers

These rules **never** hardcode model names. Resolve each Tier to the active `model + effort` via `agy-pulse_telemetry` first (or `references/model-matrix.md` on offline fallback):

| Tier | Functional Role | When to Use |
| :---: | :--- | :--- |
| **`T1`** | **Architect & Reviewer** | Design Docs, surgical Implementation Plans (`writing-plans`), security/RLS audits, algorithmic deadlocks, and final branch diff review. Used **1x per phase**. Includes **`T1-Escalation`** for critical security or deadlocks after standard `T1` fails. |
| **`T2`** | **Surgical Engineer** | SQL migrations + rollbacks + triggers/RLS, auth/S2S tokens, state machines, multi-file integration, and non-trivial debugging. Uses either a **strong model at `low`/`medium`** (for dense debugging/bug-finding) or a **high-efficiency workhorse at `high`/`xhigh`** (for well-specified coding blocks with low retry risk), guided by live telemetry. |
| **`T3`** | **Volume Executor** | Predictable CRUD with locked interfaces, well-specified UI components, repetitive unit tests, copy/presets/fixtures. Maximum speed and minimum quota burn. |
| **`T4`** | **Helper / Subagent** | Read-only codebase research, documentation reading, log inspection, browser automation, and isolated checks (`flash` / `flash_lite`). |

---

## KV Prompt Cache, Context Ceilings & Handoff (`/compact` vs. New Chat)

### What Breaks KV Prompt Cache (100% Cache Miss)
1. **Switching models** mid-conversation.
2. **Switching `thinking_level`** (`low` <-> `medium` <-> `high`) **even on the same model**.
3. **Running `/compact`** (rewrites the history prefix into a summary, invalidating cache + paying summarization cost).
4. **Idle timeout** past the provider's cache TTL.

### Operational Cache & Context Rules

1. **Block Immutability (Anti-Switching-Penalty):**
   - Group contiguous tasks into blocks using `get_planning_context` (Viterbi DP) so you never break KV cache for tiny theoretical savings (e.g., `Block A [T2]` -> `Block B [T3]` -> `Final Review [T1]`).
   - **Never** flip models or `thinking_level` between short tasks inside a warm chat.
   - **Downshift break-even in the same chat** (`T2` -> `T3` without compacting): only pays off if the remaining block generates substantial output+thinking (~`> 6–8` heavy volume turns) with low retry risk. For short blocks (`< 5–6` turns), **keep the current model warm in cache**.
   - **Never upshift in a bloated chat** (`T3` -> `T2`/`T1` with large context): you pay expensive cold prefill on noisy executor logs. Open a **New Chat**.

2. **Empirical Safe Context Ceilings (Cache vs. *Context Rot*):**
   - **Primary:** Use the target model's **empirical safe context ceiling** from `get_planning_context` (`context_rot_ceilings`) and monitor live context/quota via Agy Pulse's built-in **HUD / Side Panel / Dashboard** (or `/context` and `/usage` in `agy` CLI).
   - **Static Fallback (when offline or no empirical curve yet):**
     - **Green Zone (`< 120k–150k tokens`):** keep the chat warm in cache. **Do NOT `/compact` early** (premature compaction destroys the 90%–95% cache discount and causes behavioral drift).
     - **Yellow Zone (`140k–180k tokens`):** finish the current atomic task and prepare a clean handoff.
     - **Red Zone (`> 180k–220k tokens` or visible *context rot* — forgetting rules, repeating simple mistakes):** stop stretching the chat; open a **New Chat**.

3. **New Chat + Plan File > `/compact` at Boundaries:**
   - At any **phase boundary, independent block, or repo switch**, **always open a New Chat** with a copy-pasteable handoff block pointing to Design Doc + Plan + target Block + Tier. Zero *context rot*, zero summary loss, zero model-switch penalty.
   - Use **`/compact`** only mid-block when an indivisible task hits Yellow/Red before completion.
   - **2-`/compact` Rule:** Never chain more than **2 `/compact`** calls in the same chat; migrate to a **New Chat** before a 3rd.

4. **Automatic Copy-Pasteable Handoff Block (Mandatory on Every Model/Chat Switch):**
   - **1 Feature = 1 Worktree + 1 Branch + 1 PR:** A New Chat does **not** mean a new worktree or branch. All sequential blocks of the same feature in the same repo continue in the **same worktree** and stack commits on the **same branch** (1 single PR). Only create a separate worktree for features running **in parallel**.
   - Whenever you **finish a plan**, **complete a Block** whose next step needs a Tier/model switch or New Chat, **hit Yellow/Red context**, or **trigger the 2-Failure Circuit Breaker**, automatically emit at the end of your reply:
     1. One line naming the recommended **Model + Effort** (from `agy-pulse_telemetry`, or `references/model-matrix.md` on offline fallback); and
     2. A copy-pasteable **`text` codeblock** (6–10 lines) ready to paste into a New Chat containing:
        - Exact **Worktree absolute path** and **Branch** (explicitly stating whether to create the branch or continue in the same worktree/branch);
        - Target Block, Tasks, and repository;
        - Absolute paths to the **Design Doc** and **Plan** (with line range or stage file);
        - **Base state:** latest commit SHA and verified test status;
        - **Mandatory guardrails/skills** for that block.

5. **2-Failure Circuit Breaker (Anti-Retry-Tax):**
   - If a `T3` executor fails **2 consecutive times** on the same type, test, or SQL error, **stop immediately**, recommend escalating that block to `T2` in a clean chat (or `T1` if it is a design flaw), and emit the **`text` handoff block** with the exact error and touched files.

6. **30-Day TTL Obsolescence Check:**
   - Check `last_verified` (from `get_model_matrix()` or `references/model-matrix.md`).
   - If more than `ttl_days` (30 days) have elapsed or a listed model entered sunset, warn in **1 line** and offer to run `references/refresh-models-protocol.md`.

---

## Strict Anti-Intrusion Rule (Everyday Flow vs. Heavy Modes)

- **Everyday default (always):** Native execution by Blocks (1 relevant block = 1 clean chat) -> final `T1` review.
- **Heavy modes are 100% user OPT-IN:** **NEVER** invoke or push **EGM (`egm`)**, **`subagent-driven-development`**, **`/swarm`**, **`/teamwork`**, or **`/boost`** automatically in everyday work.
- Consult **`references/heavy-modes-playbook.md`** **only** when the user explicitly requests one of those modes or asks which heavy mode is worth using.

---

## Internal Sub-Skill: Research Recent Models & Recalibrate Matrix

Trigger when the user asks to research new models, re-evaluate model cost-effectiveness, refresh/recalibrate the matrix, or accepts a 30-day TTL warning.

**Mandatory procedure:** Read and follow **`references/refresh-models-protocol.md`** in full, cross-checking live telemetry via `agy-pulse_telemetry:get_model_matrix()` and persisting the approved update via `agy-pulse_telemetry:update_model_matrix(...)`.
