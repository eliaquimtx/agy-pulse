# Heavy Modes Economic Playbook (100% User Opt-In)

> **Language Rule:** Follow these instructions internally in English, but **always communicate with the user in the language the user writes in**.
>
> **Golden Rule:** Read and apply this playbook **ONLY** when the user explicitly invokes one of the tools below or asks which heavy mode is worth using. In everyday work, stay on the lean default flow (Native Execution by Blocks).

---

## 1. Elephant-Goldfish Model (`EGM` — `egm` plugin)
- **Cost profile:** High during planning (5x to 12x the cost of `brainstorming` + 1 `builder-check`, because `/egm-review` launches 5 stages with multiple zero-context *Goldfish* subagents).
- **When ROI pays off:** Irreversible structural architecture or critical domains (compliance, billing, clinical safety, multi-product engines) where a design flaw discovered mid-build would cost dozens of rework turns.
- **How to save quota with EGM:**
  1. **Surgical Single-Stage Mode:** Do the design in normal `brainstorming` and invoke only **1 stage** of `/egm-review` (e.g., `implementation` / Stage 9 *Implementation Readiness*) to stress-test the spec before coding.
  2. **Bridge to Lean Execution:** Turn the EGM-approved spec into a `writing-plans` plan sliced by Tiers (`T2`/`T3`) in a clean session — never implement inside the giant Elephant conversation.

## 2. `subagent-driven-development` (SDD)
- **Cost profile:** High (1 fresh implementer subagent + 1 reviewer subagent per task + final branch review).
- **When ROI pays off:** Large plans (6+ independent tasks) requiring strict isolation and per-task quality gates without manual intervention.
- **How to save quota in SDD:**
  - Map each subagent's `Model` to the task's Tier (resolved via `agy-pulse_telemetry` or `references/model-matrix.md`): `T3`/`T2` for implementers, `T4` (`flash`) for research/read tasks, and reserve `T1` strictly for the **final branch review** (or critical security/SQL tasks).
  - Apply the **2-Failure Circuit Breaker** in the fix loop before escalating the implementer tier.

## 3. `/swarm` and `/teamwork`
- **Cost profile:** Very High (*Quota Heavy*: N parallel workers + verifier + narrator + monitor; every board post is read by all members).
- **When ROI pays off:** Large initiatives that genuinely parallelize across **non-overlapping files or repositories** (e.g., backend in repo A + frontend in repo B, or batch migration of 10+ independent screens). Never use for tightly coupled refactors on the same functions.
- **Critical quota-saving tip for `/swarm`:**
  - By default, `native_swarm` runs **all workers on the session model**. Launching `/swarm` on `T1` with 6 workers drains the 5h quota rapidly.
  - **Recommended directive for the user when launching `/swarm`:**
    > *"Use `T1`/`T2` (from the active matrix) on the coordinator and verifier; pin `T3` on UI, copy, and unit-test workers; keep the swarm lean (1 worker per non-overlapping front) and kill each worker as soon as its work lands."*

## 4. `/boost`
- **Cost profile:** Medium-High (deep reasoning + multiple perspectives in a single conversation).
- **When ROI pays off:** Unblocking 1 dense technical problem, gnarly bug, or complex architectural trade-off without multi-agent coordination overhead.
- **How to save quota:** Use `/boost` to close the diagnosis/plan, persist the decision to a file, and switch to `T2`/`T3` in a clean chat for the remaining implementation.
