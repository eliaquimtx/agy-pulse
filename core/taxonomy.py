"""Canonical 3-level task & checklist step taxonomy for hierarchical routing (HierTS).

Pure-Python, deterministic, <0.3ms per call — safe for the Stop hook hot path.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

CANONICAL_CATEGORIES: tuple[str, ...] = (
    "plan_design",
    "ui_frontend",
    "backend_logic",
    "db_schema",
    "deploy_infra",
    "test_verify",
    "git_release",
    "debug_fix",
)

CATEGORY_META: dict[str, dict[str, str]] = {
    "plan_design": {
        "label": "Planejamento & Arquitetura",
        "short_label": "Planejamento",
        "description": "Specs, design, pesquisa técnica, mapeamento e planos de implementação.",
        "default_archetype": "plan",
    },
    "ui_frontend": {
        "label": "UI & Frontend",
        "short_label": "UI / Frontend",
        "description": "Layout, CSS, componentes, modais, dashboard, HUD e interações visuais.",
        "default_archetype": "code_edit",
    },
    "backend_logic": {
        "label": "Backend & Lógica",
        "short_label": "Backend / Lógica",
        "description": "APIs, endpoints, serviços, Bandit, sidecar, MCP e regras de negócio.",
        "default_archetype": "code_edit",
    },
    "db_schema": {
        "label": "Banco & Migrações",
        "short_label": "Banco / SQL",
        "description": "Migrations, schemas, SQL, tabelas, backfill, índices e RLS.",
        "default_archetype": "code_edit",
    },
    "deploy_infra": {
        "label": "Deploy & Infraestrutura",
        "short_label": "Deploy / Infra",
        "description": "Provisionamento, deploy, segredos, rotas, Docker, DNS, workers e servidores.",
        "default_archetype": "ops",
    },
    "test_verify": {
        "label": "Testes & Validação",
        "short_label": "Testes / Validação",
        "description": "Smoke tests, pytest, auditoria, checagem de saúde e validação de contratos.",
        "default_archetype": "ops",
    },
    "git_release": {
        "label": "Git & Release",
        "short_label": "Git / Release",
        "description": "Commits, sincronização de plugin, merge, PRs, branches e publicação.",
        "default_archetype": "ops",
    },
    "debug_fix": {
        "label": "Debug & Correção",
        "short_label": "Debug / Fix",
        "description": "Investigação de causa-raiz, correção de bugs, falhas de sincronia e regressões.",
        "default_archetype": "debug",
    },
}

_CATEGORY_PATTERNS: tuple[tuple[str, re.Pattern[str], float], ...] = (
    (
        "deploy_infra",
        re.compile(
            r"\b(deploy|provision\w*|segred\w*|secret\w*|rotas?|docker|dns|cloudflare|worker\w*|"
            r"nginx|systemd|staging|produc\w*|prod|infra\w*|vps|servidor\w*|host|r2|bucket|"
            r"tunnel|certificad\w*|ssh|ssl|tls|gateway|steward|proof\s*bundle)\b"
        ),
        1.25,
    ),
    (
        "db_schema",
        re.compile(
            r"\b(migrat\w*|migra[cç]\w*|sql|sqlite|postgres\w*|schema|tabel\w*|table\w*|"
            r"backfill|rls|roles?|bootstrap\s+de\s+roles|index\w*|indic\w*|banco\s+de\s+dados|"
            r"colun\w*|query|queries|telemetry\.db)\b"
        ),
        1.20,
    ),
    (
        "ui_frontend",
        re.compile(
            r"\b(ui|css|html|layout|modal|popup|dashboard|hud|painel|sidepanel|bot[aã]o|"
            r"tooltip|component\w*|frontend|front-end|tela\w*|aba\w*|visual|tema|theme|"
            r"seletor|dropdown|badge|card|tabela\s+de\s+explorar|arvore|filtros?\s+na\s+ui|"
            r"scroll|hover|render\w*|pulse_app)\b"
        ),
        1.20,
    ),
    (
        "test_verify",
        re.compile(
            r"\b(valid\w*|smoke|pytest|test\w*|audit\w*|chec\w*|verific\w*|lint|typecheck|"
            r"e2e|benchmark|latenc\w*|contract\w*|saude|health\s*check|privilegi\w*)\b"
        ),
        1.15,
    ),
    (
        "git_release",
        re.compile(
            r"\b(commit\w*|sincroniz\w*\s+plugin|sync\s+plugin|merge\w*|pr\s*#?\d*|pull\s+request|"
            r"release|branch\w*|git\b|push|tag|changelog|publica\w*|empacot\w*|instal\w*\s+artefat\w*)\b"
        ),
        1.15,
    ),
    (
        "debug_fix",
        re.compile(
            r"\b(corrig\w*|fix\w*|bug\w*|erro\w*|falha\w*|investig\w*|debug\w*|quebr\w*|"
            r"regress\w*|pulo|pulando|nao\s+esta\s+dando|sumindo|desalinh\w*|trava\w*|timeout)\b"
        ),
        1.10,
    ),
    (
        "plan_design",
        re.compile(
            r"\b(planej\w*|plano\w*|arquitet\w*|spec\w*|design|mapea\w*|pesquis\w*|revis\w*|"
            r"analis\w*|propost\w*|literatur\w*|protocol\w*|consultar\s+docs|documenta\w*|roadmap)\b"
        ),
        1.05,
    ),
    (
        "backend_logic",
        re.compile(
            r"\b(api\w*|endpoint\w*|bandit|hierts|hook\w*|service\w*|sidecar|mcp|backend|"
            r"back-end|motor|algoritm\w*|rotea\w*|calcul\w*|regra\w*|sse|loopback|"
            r"telemetri\w*|calibr\w*|cota|quota|recomend\w*|ingest\w*|transcript|feedback)\b"
        ),
        1.05,
    ),
)

_ARCHETYPE_TO_CATEGORY: dict[str, str] = {
    "plan": "plan_design",
    "planning": "plan_design",
    "research": "plan_design",
    "review": "plan_design",
    "debug": "debug_fix",
    "ops": "deploy_infra",
    "code_edit": "backend_logic",
    "refactor": "backend_logic",
    "chat": "plan_design",
}


def _strip_accents_lower(text: str) -> str:
    raw = str(text or "").strip().lower()
    if not raw:
        return ""
    decomposed = unicodedata.normalize("NFKD", raw)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def classify_step_category(
    title: str,
    archetypes: list[str] | None = None,
) -> str:
    """Classify a checklist step title into one of the 8 canonical categories."""
    norm = _strip_accents_lower(title)
    scores: dict[str, float] = {}
    if norm:
        for cat, pattern, weight in _CATEGORY_PATTERNS:
            hits = pattern.findall(norm)
            if hits:
                # Diminishing returns for repeated hits, first hit carries full weight
                scores[cat] = scores.get(cat, 0.0) + weight * (1.0 + 0.35 * (len(hits) - 1))

    if scores:
        # Tie-break using dominant archetype if provided
        dom_arch = ""
        if archetypes:
            dom_arch = Counter(a for a in archetypes if a).most_common(1)[0][0]
        arch_cat = _ARCHETYPE_TO_CATEGORY.get(dom_arch, "")
        best_cat = max(
            scores.items(),
            key=lambda kv: (kv[1], 1 if kv[0] == arch_cat else 0),
        )[0]
        return best_cat

    if archetypes:
        valid = [a for a in archetypes if a]
        if valid:
            dom_arch = Counter(valid).most_common(1)[0][0]
            return _ARCHETYPE_TO_CATEGORY.get(dom_arch, "backend_logic")

    return "backend_logic"


def classify_task_category(
    root_prompt: str,
    step_categories: list[str] | None = None,
    archetypes: list[str] | None = None,
) -> str:
    """Classify a Level 1 root task/prompt into one of the 8 canonical categories.

    Combines prompt keyword signals with any checklist step categories (excluding
    trailing housekeeping steps like git_release/test_verify when a substantive
    domain category is present) so a UI or Deploy task doesn't get misclassified
    as git_release just because its last checklist step is "Commit and sync".
    """
    prompt_norm = _strip_accents_lower(root_prompt)
    prompt_scores: dict[str, float] = {}
    if prompt_norm:
        for cat, pattern, weight in _CATEGORY_PATTERNS:
            hits = pattern.findall(prompt_norm)
            if hits:
                prompt_scores[cat] = weight * (1.0 + 0.35 * (len(hits) - 1))

    # Add step-category votes (substantive domain steps weighted higher than trailing housekeeping)
    housekeeping = {"git_release", "test_verify"}
    if step_categories:
        valid_steps = [c for c in step_categories if c in CATEGORY_META]
        has_substantive = any(c not in housekeeping for c in valid_steps)
        for c in valid_steps:
            w = 0.45 if (has_substantive and c in housekeeping) else 0.90
            prompt_scores[c] = prompt_scores.get(c, 0.0) + w

    if prompt_scores:
        return max(prompt_scores.items(), key=lambda kv: kv[1])[0]

    if archetypes:
        valid = [a for a in archetypes if a]
        if valid:
            dom_arch = Counter(valid).most_common(1)[0][0]
            return _ARCHETYPE_TO_CATEGORY.get(dom_arch, "backend_logic")

    return "backend_logic"


def category_meta(category: str) -> dict[str, str]:
    return CATEGORY_META.get(
        category,
        {
            "label": category or "Geral",
            "short_label": category or "Geral",
            "description": "",
            "default_archetype": "code_edit",
        },
    )
