---
name: brainstorming
description: Turns rough ideas into clear, pressure-tested designs through Frontier-Based Grill Mode, Unconstrained Divergent Option Generation, and Agy Pulse repo-friction awareness before writing code or committing to a plan. Use before any creative work — new features, architecture changes, components, or non-trivial refactors.
---

> **Language Rule:** Follow these instructions internally in English, but **always communicate with the user in the language the user writes in**.

# Brainstorming — From Idea to Pressure-Tested Design

Help the user turn an idea into a clear, verified design before writing code. Stay collaborative, Socratic, and grounded in the actual codebase.

<HARD-GATE>
Do NOT write production code, create project scaffolds, or invoke implementation tools until you have presented a design and the user has explicitly approved it (or explicitly opted out of brainstorming).
</HARD-GATE>

---

## Step 1 — Look Before You Ask (Codebase + Pulse Context)

Before asking the user questions:
1. **Inspect the workspace** quickly (files, docs, recent commits) so you never ask questions the codebase already answers.
2. **Pulse-Informed Exploration (Online-First, Offline-Safe):** On an existing software repository, call `agy-pulse_telemetry:get_planning_context(project_name=...)` to surface:
   - `repo_friction_hotspots`: brittle or high-thrash files that may warrant decoupling or extra design care;
   - recurring `instruction` or `model` failure patterns relevant to the subsystem;
   - current context and `quota_headroom` (warn in 1 line if a fresh chat is advisable before heavy planning/execution).
   - **Offline Fallback:** If `agy-pulse_telemetry` is unavailable or errors, emit `[agy-pulse offline — static fallback]` once and continue normally without blocking.

---

## Step 2 — Frontier-Based Grill Mode (Adaptive Interrogation Depth)

Adapt interrogation depth to the real ambiguity of the request:

- **Fast-Path & Opt-Out Respect:** If the request is trivial or already fully specified, state your understanding briefly and confirm rather than dragging out questions. Always respect an immediate opt-out (*"Or if you'd rather I just dive in, say so"*).
- **Frontier-Based Interrogation (Non-Trivial Work):** Interrogate in **frontiers** — lock high-level intent, user workflow, and system boundaries before drilling into storage, APIs, or implementation details:
  - Actively hunt for **implicit & negative requirements**: *what must NOT change, backwards-compatibility guarantees, offline/failure states, anti-goals, security/privacy boundaries, scale and time horizon*.
  - Ask sharp, high-value-of-information Socratic questions: **1 crisp question per turn** by default, or a **tight thematic frontier of 2–3 closely coupled questions** when grilling a complex spec so the conversation reaches real depth without stalling on trivia.
  - Do **not** stop after 1–2 surface questions if material ambiguities remain that would force guessing during implementation.

---

## Step 3 — Unconstrained Divergent Option Generation

Once requirements and user constraints are clear:

- **No Arbitrary Cap:** Do **not** artificially limit yourself to "2 or 3 approaches" (never apply a rigid 2–3 cap).
- **Explore the Full Non-Dominated Spectrum:** Generate the full meaningful set of genuinely distinct architectural options permitted by the user's constraints (commonly 3–6+ options across axes such as simplicity vs. extensibility, quota/cost vs. power, reuse vs. greenfield, synchronous vs. asynchronous, single-file vs. longitudinal).
- **Prune Strictly:** Drop only options that violate a stated constraint or are strictly Pareto-dominated by another option.
- **Present Trade-offs & Recommend:** Compare the surviving options clearly (including real Agy Pulse quota/cost or friction implications when relevant) and give a concrete recommendation with your reasoning.

---

## Step 4 — Play It Back, Size the Work & Written Design

1. **Play It Back in Chunks:** Once the user picks a direction, walk through the design in digestible sections (architecture, data/interfaces, edge cases & failure modes, verification), confirming alignment as you go.
2. **Size the Work:** Match doc weight to scope:
   - *Small / contained:* a short, crisp design summary.
   - *Multi-component / project:* a full Written Design saved to `docs/superpowers/specs/YYYY-MM-DD-<topic>-design.md` (or a user-chosen path) with explicit file/interface contracts so downstream well-specified implementation blocks can safely execute on `T2` workhorse models (`Hydrogen High/Xhigh`, `<= 6` tasks / `< 100k` ctx) while reserving `Neon` for open-ended design, debugging, and long horizons.
3. **Builder Check (for multi-step projects):** Spawn a fresh subagent using `builder-check-prompt.md` to review the written design for hidden assumptions, missing failure modes, or unimplementable gaps, and resolve any real blockers before final sign-off.

---

## Step 5 — Decoupled Exit (Never Force `writing-plans`)

This skill is **decoupled** from downstream skills:

- Never assume or mandate that the user must run `writing-plans` after brainstorming.
- Once the design is approved, offer only the next steps that fit the user's goal:
  - Stop here with the approved design / ADR;
  - Hand off to `writing-plans` if the user wants a structured multi-block implementation plan;
  - Proceed directly to implementation if the change is small and self-contained.
