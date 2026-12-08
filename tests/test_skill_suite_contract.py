"""Contract tests for the integrated English skill suite in skills/."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = REPO_ROOT / "skills"

EXPECTED_FILES = [
    SKILLS_DIR / "model-cost-router" / "SKILL.md",
    SKILLS_DIR / "model-cost-router" / "references" / "refresh-models-protocol.md",
    SKILLS_DIR / "model-cost-router" / "references" / "heavy-modes-playbook.md",
    SKILLS_DIR / "brainstorming" / "SKILL.md",
    SKILLS_DIR / "brainstorming" / "builder-check-prompt.md",
    SKILLS_DIR / "writing-plans" / "SKILL.md",
]

SKILL_MD_FILES = [
    ("model-cost-router", SKILLS_DIR / "model-cost-router" / "SKILL.md"),
    ("brainstorming", SKILLS_DIR / "brainstorming" / "SKILL.md"),
    ("writing-plans", SKILLS_DIR / "writing-plans" / "SKILL.md"),
]


def _parse_frontmatter(text: str) -> dict[str, str]:
    match = re.match(r"^---\r?\n(.*?)\r?\n---", text, re.DOTALL)
    assert match, "Missing YAML frontmatter block"
    fm: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" in line:
            key, val = line.split(":", 1)
            fm[key.strip()] = val.strip()
    return fm


@pytest.mark.parametrize("path", EXPECTED_FILES, ids=lambda p: str(p.relative_to(REPO_ROOT)))
def test_expected_skill_files_exist(path: Path) -> None:
    assert path.is_file(), f"Missing skill file: {path.relative_to(REPO_ROOT)}"
    assert path.read_text(encoding="utf-8").strip(), f"Empty skill file: {path.relative_to(REPO_ROOT)}"


@pytest.mark.parametrize("expected_name,path", SKILL_MD_FILES, ids=lambda x: str(x))
def test_skill_md_frontmatter_and_language_rule(expected_name: str, path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    fm = _parse_frontmatter(text)
    assert fm.get("name") == expected_name
    assert len(fm.get("description", "")) >= 30
    lower = text.lower()
    assert "always communicate" in lower
    assert "language the user writes in" in lower or "user's language" in lower


def test_model_cost_router_contract() -> None:
    text = (SKILLS_DIR / "model-cost-router" / "SKILL.md").read_text(encoding="utf-8")
    for token in (
        "agy-pulse_telemetry",
        "get_planning_context",
        "get_recommendation",
        "get_model_matrix",
        "update_model_matrix",
        "[agy-pulse offline — static fallback]",
    ):
        assert token in text, f"model-cost-router/SKILL.md missing required token: {token}"

    for forbidden in (
        "antigravity-desktop-context",
        "agy-pulse_get_routing_profile",
        "agy-pulse_get_usage_summary",
        "agy-pulse_get_recommendation",
    ):
        assert forbidden not in text, f"model-cost-router/SKILL.md must not contain legacy token: {forbidden}"


def test_refresh_models_protocol_contract() -> None:
    text = (SKILLS_DIR / "model-cost-router" / "references" / "refresh-models-protocol.md").read_text(
        encoding="utf-8"
    )
    assert "get_model_matrix" in text
    assert "update_model_matrix" in text


def test_brainstorming_contract() -> None:
    text = (SKILLS_DIR / "brainstorming" / "SKILL.md").read_text(encoding="utf-8")
    lower = text.lower()
    assert "frontier-based grill mode" in lower
    assert "unconstrained divergent option generation" in lower
    assert "2–3" in text or "2-3" in text or "2 or 3" in lower
    assert "get_planning_context" in text
    assert "[agy-pulse offline — static fallback]" in text
    assert "decoupled" in lower
    assert "writing-plans" in text
    assert "<HARD-GATE>" in text


def test_writing_plans_contract() -> None:
    text = (SKILLS_DIR / "writing-plans" / "SKILL.md").read_text(encoding="utf-8")
    lower = text.lower()
    assert "standalone" in lower
    assert "brainstorming" in text
    assert "INDEX.md" in text
    assert "stage-01-" in text or "stage-NN-" in text
    assert "adjustment_insights" in text
    assert "instruction" in lower
    assert "model" in lower
    assert "infra" in lower
    assert "viterbi" in lower
    assert "context_rot_ceilings" in text
    assert "pre-flight" in lower or "preflight" in lower
    assert "[agy-pulse offline — static fallback]" in text

    for cat in (
        "plan_design",
        "ui_frontend",
        "backend_logic",
        "db_schema",
        "deploy_infra",
        "test_verify",
        "git_release",
        "debug_fix",
    ):
        assert cat in text, f"writing-plans/SKILL.md missing canonical category: {cat}"
