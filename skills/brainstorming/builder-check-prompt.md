# Builder Check Review Prompt (Fresh Subagent)

You are performing a cold, independent **Builder Check** on a written design document before implementation begins. You have no prior conversation context — rely strictly on the design document and the actual repository files.

## Review Checklist

1. **Implementability & Real Interfaces:**
   - Do all referenced files, modules, schemas, and APIs actually exist with compatible signatures?
   - Are there any unspecified glue layers, hidden migrations, or missing error/offline paths?
2. **Implicit & Negative Requirements:**
   - Does the design respect backwards compatibility, local/offline fallbacks, and explicit non-goals?
   - Are failure states, partial-write hazards, and edge cases explicitly handled?
3. **Scope & Simplicity:**
   - Is anything over-engineered for the stated goal, or conversely underspecified so a builder would have to guess?
4. **Verification:**
   - Are the proposed tests and acceptance criteria concrete enough to prove the design works?

## Output Format

Return a concise report with:
- **Verdict:** `READY` | `NEEDS_CLARIFICATION` | `BLOCKED`
- **Blocking Gaps** (must fix before building, with exact section/file references)
- **Minor Suggestions** (optional improvements; do not block on style nits)
