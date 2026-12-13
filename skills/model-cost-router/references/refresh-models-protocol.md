# Sub-Skill: Model Research & Matrix Recalibration Protocol (`--refresh-models`)

> **Language Rule:** Follow these instructions internally in English, but **always communicate with the user in the language the user writes in**.

Use this protocol whenever:
- A new model is released (Google Gemini, Anthropic Claude, OpenAI, etc.) or becomes available in Antigravity;
- An active model enters deprecation/sunset;
- `last_verified` in the active matrix is older than `ttl_days` (30 days);
- The user explicitly asks to re-evaluate cost-per-task and refresh the model matrix.

---

## Step 1 — Gather Live Evidence (4 Parallel Web Research Axes + Local Telemetry)

Never rely on static model memory for prices, availability, or benchmarks. Run parallel web searches covering all **4 axes**:

1. **Antigravity Availability & Changelog:**
   - Check active models, supported effort levels (`low`/`medium`/`high`/`xhigh`), 5h/weekly quota policy changes, and sunset/deprecated models (`antigravity.google/docs/changelog.md` + recent search).
2. **Independent Benchmarks (Artificial Analysis, Practical Coding Leaderboards & Reliability):**
   - Check **Artificial Analysis** (Coding Agent Index, Intelligence Index, Cost per Task, Token Efficiency / Thinking Tokens, Speed) plus SWE-bench / Terminal-Bench / LiveCodeBench.
   - Cross-check **practical real-world coding leaderboards** (such as **AI Coding Daily** `aicodingdaily.com/leaderboard` for real Antigravity workflows: score, cost/prompt, weekly allowance %, edge-case testing, bug-finding) and **provider reliability telemetry** (OpenRouter / Vertex structured-output and tool-call error rates).
3. **Real Cost per Resolved Task (Workload-Split Pareto Frontier):**
   - Explicitly compare **raw token price** vs. **real cost per resolved task** (including thinking tokens, tool-call error rate, and first-pass success rate).
   - **Separate workload regimes before flagging `pareto_dominated`:**
     - *Deep Reasoning / Architecture / Bug-Finding / Hard Debugging* (governed by AA Intelligence Index, Coding Agent Index, Terminal-Bench, and bug-finding scores).
     - *Well-Specified Coding Execution* (governed by practical coding leaderboards like AI Coding Daily, cost/prompt, weekly allowance %, and tool-call error rate).
   - Never mark a fast/workhorse model at `high`/`xhigh` as `pareto_dominated` solely from academic reasoning evals if it beats heavier models on practical coding cost-per-task and quota efficiency; promote it to `T2` so local `HierTS` telemetry can verify its real first-pass rate and quota burn.
4. **Community Field Reports:**
   - Check recent reports (`r/google_antigravity`, developer forums) on actual 5h quota burn, low-effort loop/hallucination bugs, and diminishing returns at maximum effort (`xhigh`/`max`).

**In parallel, inspect local telemetry:**
- Call `agy-pulse_telemetry:get_model_matrix()` to retrieve the user's current active matrix, real empirical first-pass rates, observed `% 5h quota / turn`, safe context ceilings (`context_rot_ceilings`), and sample counts per model.

---

## Step 2 — Synthesize & Allocate Across the 4 Abstract Tiers

Map findings to the **4 stable Tiers** without changing tier definitions in `SKILL.md`:

- **`T1` (Architect & Reviewer):** Highest architectural reasoning & Coding Agent Index without falling into extreme diminishing returns (`xhigh` only with proven gain).
- **`T2` (Surgical Engineer):** Best Pareto frontier points for **multi-file code and high reliability** — distinguish **deep debugging / dense multi-file reasoning** (strong model at `low`/`medium` minimizing *retry tax*) from **well-specified coding execution** (where a high-efficiency workhorse at `high`/`xhigh` with low tool-call error rate can beat heavier models on cost and weekly quota).
- **`T3` (Volume Executor):** Lowest real cost per task with acceptable first-pass rate on **100% specified tasks** (CRUD, UI, repetitive tests, copy/fixtures).
- **`T4` (Helper / Subagent):** Lowest latency and quota footprint for read-only research, docs, and browser tasks.

Cross-check every proposed change against the user's live empirical metrics from `get_model_matrix()`. Flag any mismatch between external benchmarks and the user's real local first-pass rate or quota burn.

---

## Step 3 — User Approval & OTA-Safe Persistence

1. Present a concise **Before x Proposed** comparison table covering:
   - What changed since `last_verified` (new models, price drops, sunset models, Pareto-dominated entries).
   - `T1..T4` primary + escalation assignments with Cost-per-Task justification and local telemetry alignment.
2. Upon user approval (or immediately if the user explicitly requested *"research and update now"*):
   - **Primary (Online — OTA-safe):** Call **`agy-pulse_telemetry:update_model_matrix(matrix_json=..., markdown_summary=...)`** with the validated JSON (updating `last_verified` to today's ISO date, tier mappings, reference prices, and `sunset`/`pareto_dominated` statuses). Never guess filesystem paths when the MCP tool is available — this writes atomically to the user's OTA-safe override path and refreshes the UI immediately.
   - **Offline / Repo Maintainer Fallback:** If maintaining the plugin repository directly while offline, update `references/model-matrix.json` and `references/model-matrix.md` in lockstep.
   - **Never** hardcode model names inside `SKILL.md`, `writing-plans`, `brainstorming`, or `subagent-driven-development`.
