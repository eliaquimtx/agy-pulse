from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname

from core import counterfactual, orchestration, pricing, quota, taxonomy


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso_ts(ts: str | None) -> float | None:
    if not ts:
        return None
    try:
        normalized = ts.replace("Z", "+00:00")
        return datetime.fromisoformat(normalized).timestamp()
    except ValueError:
        return None


def _uri_to_path_str(uri_or_path: str) -> str:
    if uri_or_path.startswith("file://"):
        parsed = urlparse(uri_or_path)
        return url2pathname(parsed.path)
    return uri_or_path


def read_new_events(
    transcript_path: Path, byte_offset: int
) -> tuple[list[dict[str, object]], int]:
    """Read complete newline-terminated JSONL records from byte_offset.

    Never advances past an incomplete trailing line at EOF.
    """
    if not transcript_path.exists():
        return [], byte_offset

    file_size = transcript_path.stat().st_size
    start = byte_offset if 0 <= byte_offset <= file_size else 0
    if start >= file_size:
        return [], start

    with transcript_path.open("rb") as fh:
        fh.seek(start)
        chunk = fh.read()

    events: list[dict[str, object]] = []
    consumed = 0
    for raw_line in chunk.splitlines(keepends=True):
        if not raw_line.endswith(b"\n"):
            # Incomplete trailing line — leave offset before it
            break
        consumed += len(raw_line)
        stripped = raw_line.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(obj, dict):
            events.append(obj)

    return events, start + consumed


_EDIT_TOOLS = frozenset(
    {
        "edit_file",
        "write_file",
        "replace_content",
        "replace_in_files",
        "replace_symbol_body",
        "insert_after_symbol",
        "insert_before_symbol",
        "rename_symbol",
        "safe_delete_symbol",
    }
)
_RESEARCH_TOOLS = frozenset(
    {
        "read_file",
        "search_web",
        "grep_search",
        "find_by_name",
        "list_dir",
        "get_symbols_overview",
        "find_symbol",
        "find_referencing_symbols",
        "codegraph_explore",
        "search_for_pattern",
    }
)
_OPS_TOOLS = frozenset({"run_command", "manage_task"})
_PLAN_TOOLS = frozenset({"update_steps", "ask_question"})


def _normalize_step_title(title: str) -> str:
    return re.sub(r"\s+", " ", str(title or "").strip()).lower()


def _parse_update_steps_args(tc: dict[str, object]) -> list[dict[str, str]]:
    """Extract ordered [{title, status}] items from an update_steps tool call."""
    args = tc.get("args")
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            return []
    if not isinstance(args, dict):
        return []
    raw_steps = args.get("steps")
    if isinstance(raw_steps, str):
        try:
            raw_steps = json.loads(raw_steps)
        except json.JSONDecodeError:
            return []
    if not isinstance(raw_steps, list):
        return []
    out: list[dict[str, str]] = []
    for item in raw_steps:
        if not isinstance(item, dict):
            continue
        title = re.sub(r"\s+", " ", str(item.get("title") or "").strip())[:160]
        if not title:
            continue
        status = str(item.get("status") or "pending").strip().lower()
        if status not in ("pending", "in_progress", "done", "skipped", "failed"):
            status = "pending"
        out.append({"title": title, "status": status})
    return out


def _upsert_checklist_steps(
    conn: sqlite3.Connection,
    conversation_id: str,
    root_task_seq: int,
    steps: list[dict[str, str]],
    ts: str,
) -> tuple[int | None, str]:
    """Upsert checklist steps for (conversation_id, root_task_seq) and return active (id, title)."""
    if not steps or root_task_seq <= 0:
        return None, ""

    active_id: int | None = None
    active_title = ""
    last_done_id: int | None = None
    last_done_title = ""
    first_id: int | None = None
    first_title = ""

    for idx, item in enumerate(steps):
        title = item["title"]
        norm = _normalize_step_title(title)
        step_cat = taxonomy.classify_step_category(title)
        status = item["status"]
        conn.execute(
            """
            INSERT INTO checklist_steps(
                conversation_id, root_task_seq, step_order, title, normalized_title,
                step_category, status, first_seen_at, last_updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(conversation_id, root_task_seq, normalized_title) DO UPDATE SET
                step_order = excluded.step_order,
                title = excluded.title,
                step_category = CASE
                    WHEN excluded.step_category != '' THEN excluded.step_category
                    ELSE checklist_steps.step_category
                END,
                status = excluded.status,
                last_updated_at = excluded.last_updated_at
            """,
            (conversation_id, int(root_task_seq), idx, title, norm, step_cat, status, ts, ts),
        )
        row = conn.execute(
            "SELECT id, title FROM checklist_steps "
            "WHERE conversation_id = ? AND root_task_seq = ? AND normalized_title = ?",
            (conversation_id, int(root_task_seq), norm),
        ).fetchone()
        if row is None:
            continue
        sid = int(row["id"])
        stitle = str(row["title"])
        if first_id is None:
            first_id, first_title = sid, stitle
        if status == "in_progress":
            active_id, active_title = sid, stitle
        elif status == "done":
            last_done_id, last_done_title = sid, stitle

    if active_id is not None:
        return active_id, active_title
    if last_done_id is not None:
        return last_done_id, last_done_title
    return first_id, first_title


def _resolve_root_task_seq(
    conn: sqlite3.Connection,
    conversation_id: str,
    task_seq: int,
    has_own_prompt: bool,
) -> int:
    if has_own_prompt:
        return int(task_seq)
    prev = conn.execute(
        """
        SELECT root_task_seq, task_seq, prompt_preview
        FROM tasks
        WHERE conversation_id = ? AND task_seq < ?
        ORDER BY task_seq DESC
        LIMIT 1
        """,
        (conversation_id, int(task_seq)),
    ).fetchone()
    if prev is not None:
        rseq = int(prev["root_task_seq"] or 0)
        if rseq > 0:
            return rseq
        return int(prev["task_seq"])
    return int(task_seq)


def _lookup_active_checklist_step(
    conn: sqlite3.Connection,
    conversation_id: str,
    root_task_seq: int,
) -> tuple[int | None, str]:
    row = conn.execute(
        """
        SELECT id, title
        FROM checklist_steps
        WHERE conversation_id = ? AND root_task_seq = ? AND status = 'in_progress'
        ORDER BY last_updated_at DESC, step_order DESC
        LIMIT 1
        """,
        (conversation_id, int(root_task_seq)),
    ).fetchone()
    if row is not None:
        return int(row["id"]), str(row["title"])
    return None, ""


_DEBUG_INTENT_RE = re.compile(
    r"\b(debug|bug|erro|error|fix|corrig|falha|fail|crash|exception|traceback|stack\s*trace|quebr|broken|regress)\b",
    re.IGNORECASE,
)

_SEMANTIC_CORRECTION_RE = re.compile(
    r"\b("
    r"n[aã]o\s+funcionou|ainda\s+d[aá]\s+erro|ainda\s+est[aá]\s+quebr|ainda\s+falha|"
    r"deu\s+erro\s+de\s+novo|n[aã]o\s+era\s+isso|est[aá]\s+errado|fez\s+errado|"
    r"reverte|desfaz|voltou\s+a\s+falhar|continua\s+quebr|continua\s+dando\s+erro|"
    r"didn'?t\s+work|still\s+fails?|still\s+broken|still\s+getting\s+(?:an?\s+)?error|"
    r"wrong\s+(?:file|approach|fix)|that'?s\s+wrong|you\s+broke|revert\s+that|undo\s+that"
    r")\b",
    re.IGNORECASE,
)

_NEW_SPEC_HEADER_RE = re.compile(
    r"^\s*(?:#{1,3}\s+|Execute\s+o\s+Block\b|Task\s+\d+:|Block\s+[A-Z]\b)",
    re.IGNORECASE,
)


def detect_semantic_correction(prompt_text: str) -> bool:
    """In-memory PT-BR/EN semantic correction detector (never persists raw prompt text)."""
    text = str(prompt_text or "").strip()
    if not text:
        return False
    if len(text) > 600 and _NEW_SPEC_HEADER_RE.search(text):
        return False
    return bool(_SEMANTIC_CORRECTION_RE.search(text))


CAUSE_LABELS: dict[str, str] = {
    "model": "Modelo",
    "instruction": "Instrução / Prompt",
    "environment": "Ambiente / Testes",
    "infra": "Infra / Rede",
}

ADJUSTMENT_CATALOG: dict[str, dict[str, str]] = {
    "edit_target_mismatch": {
        "label": "Edição: trecho alvo não encontrado",
        "cause": "model",
        "tip": "Peça para ler o bloco exato antes de editar ou use modelo T2+ em arquivos extensos.",
    },
    "edit_overlap": {
        "label": "Edição: blocos sobrepostos",
        "cause": "model",
        "tip": "Agrupe alterações próximas em um único bloco; mais comum em modelos rápidos.",
    },
    "invalid_tool_args": {
        "label": "Argumentos inválidos na ferramenta",
        "cause": "model",
        "tip": "O modelo errou o esquema de parâmetros da tool; considere modelo mais preciso para muitas tools.",
    },
    "file_not_found": {
        "label": "Arquivo ou caminho inexistente",
        "cause": "instruction",
        "tip": "Informe caminhos exatos dos arquivos ou a pasta alvo já no prompt inicial.",
    },
    "command_failed": {
        "label": "Comando ou teste falhou",
        "cause": "environment",
        "tip": "Falha de execução (sintaxe, shell ou teste quebrado). Revise se o comando ou ambiente exige regra clara.",
    },
    "permission_denied": {
        "label": "Permissão ou arquivo bloqueado",
        "cause": "environment",
        "tip": "Arquivo em uso por outro processo ou sem permissão de escrita.",
    },
    "network_api_error": {
        "label": "Falha de rede / API (infra)",
        "cause": "infra",
        "tip": "Oscilação de rede ou API — não indica erro do modelo nem da instrução.",
    },
    "timeout": {
        "label": "Timeout / tempo excedido",
        "cause": "infra",
        "tip": "Comando ou chamada lenta excedeu o limite; quebre em etapas menores.",
    },
    "user_correction": {
        "label": "Correção do usuário no turno seguinte",
        "cause": "instruction",
        "tip": "Você precisou corrigir o resultado — adicione critérios de aceite claros no prompt.",
    },
    "file_rework": {
        "label": "Retrabalho repetido no mesmo arquivo",
        "cause": "model",
        "tip": "O agente editou/refez o mesmo arquivo várias vezes — revise clareza da spec ou suba 1 tier.",
    },
    "tool_error_other": {
        "label": "Outro erro de ferramenta",
        "cause": "model",
        "tip": "Verifique o detalhe do erro para decidir entre ajustar instruções ou trocar de modelo.",
    },
}

_ERR_IP_RE = re.compile(r"\[?[0-9a-fA-F:]{6,}\]?(?::\d+)?|\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b")
_ERR_WIN_PATH_RE = re.compile(r"[A-Za-z]:\\[^\s'\",;:)]+")
_ERR_POSIX_PATH_RE = re.compile(r"/(?:Users|home|var|tmp|etc|opt)/[^\s'\",;:)]+")


def _sanitize_error_hint(raw_text: str, max_len: int = 96) -> str:
    """Extract a short, privacy-safe one-line summary of an error (no IPs, full paths, or code)."""
    text = str(raw_text or "").strip()
    if not text:
        return ""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    first = lines[0] if lines else text
    if len(lines) > 1 and first.lower().startswith("no edits were applied"):
        first = lines[1].lstrip("- ").strip() or first
    elif len(lines) > 1 and first.lower().startswith("invalid arguments"):
        first = f"{first} {lines[1].lstrip('- ').strip()}"
    first = _ERR_IP_RE.sub("<host>", first)
    first = _ERR_WIN_PATH_RE.sub(lambda m: Path(m.group(0)).name or "<path>", first)
    first = _ERR_POSIX_PATH_RE.sub(lambda m: Path(m.group(0)).name or "<path>", first)
    first = " ".join(first.split())
    if len(first) > max_len:
        first = first[: max_len - 1].rstrip() + "…"
    return first


def classify_error_event(
    ev_type: str,
    error_text: str,
    tool_name: str = "",
) -> dict[str, object]:
    """Classify a raw transcript error event into a canonical adjustment record."""
    low = str(error_text or "").lower()
    ev_up = str(ev_type or "").upper()
    tname = str(tool_name or "").strip()

    if (
        "target content not found" in low
        or "target not found" in low
        or "must exactly match existing file text" in low
        or "could not find" in low and "target" in low
    ):
        adj_type = "edit_target_mismatch"
        tname = tname or "edit_file"
    elif (
        "target is inside" in low
        or "overlap" in low and "edit" in low
        or "multiple occurrences" in low
    ):
        adj_type = "edit_overlap"
        tname = tname or "edit_file"
    elif (
        "invalid arguments" in low
        or "additional properties" in low
        or "required property" in low
        or "schema" in low and "invalid" in low
        or "json" in low and "parse" in low and "arg" in low
    ):
        adj_type = "invalid_tool_args"
    elif (
        "file does not exist" in low
        or "no such file" in low
        or "cannot find the path" in low
        or "not found" in low and ("file" in low or "path" in low or "directory" in low)
        or "filenotfounderror" in low
    ):
        adj_type = "file_not_found"
    elif (
        "permission denied" in low
        or "winerror 5" in low
        or "access is denied" in low
        or "eacces" in low
        or "eperm" in low
        or "being used by another process" in low
    ):
        adj_type = "permission_denied"
    elif (
        "stream reading error" in low
        or "api error" in low
        or "wsarecv" in low
        or "connection reset" in low
        or "econnreset" in low
        or "rate limit" in low
        or "429" in low and ("quota" in low or "rate" in low or "api" in low)
        or "502" in low or "503" in low or "504" in low
        or ev_up in ("ERROR_MESSAGE", "PLANNER_RESPONSE")
    ):
        adj_type = "network_api_error"
    elif (
        "timeout" in low
        or "timed out" in low
        or "deadline exceeded" in low
    ):
        adj_type = "timeout"
    elif (
        "exit code" in low
        or "exited with" in low
        or "command failed" in low
        or "syntaxerror" in low
        or "traceback" in low
        or "assertionerror" in low
        or tname in ("run_command", "bash", "shell", "terminal")
    ):
        adj_type = "command_failed"
    else:
        adj_type = "tool_error_other"

    meta = ADJUSTMENT_CATALOG.get(adj_type, ADJUSTMENT_CATALOG["tool_error_other"])
    return {
        "type": adj_type,
        "label": meta["label"],
        "cause": meta["cause"],
        "tool": tname[:40],
        "count": 1,
        "hint": _sanitize_error_hint(error_text),
    }


def merge_adjustments(
    existing: object,
    incoming: list[dict[str, object]],
    max_items: int = 12,
) -> list[dict[str, object]]:
    """Merge and deduplicate adjustment records by (type, tool, hint)."""
    merged: dict[tuple[str, str, str], dict[str, object]] = {}
    for src in (existing if isinstance(existing, list) else []):
        if not isinstance(src, dict) or not src.get("type"):
            continue
        k = (
            str(src.get("type") or ""),
            str(src.get("tool") or ""),
            str(src.get("hint") or ""),
        )
        merged[k] = {
            "type": k[0],
            "label": str(src.get("label") or ADJUSTMENT_CATALOG.get(k[0], {}).get("label", k[0])),
            "cause": str(src.get("cause") or ADJUSTMENT_CATALOG.get(k[0], {}).get("cause", "model")),
            "tool": k[1],
            "count": max(1, int(src.get("count") or 1)),
            "hint": k[2],
        }
    for item in incoming:
        if not isinstance(item, dict) or not item.get("type"):
            continue
        k = (
            str(item.get("type") or ""),
            str(item.get("tool") or ""),
            str(item.get("hint") or ""),
        )
        if k in merged:
            merged[k]["count"] = int(merged[k]["count"]) + max(1, int(item.get("count") or 1))
        else:
            merged[k] = {
                "type": k[0],
                "label": str(item.get("label") or ADJUSTMENT_CATALOG.get(k[0], {}).get("label", k[0])),
                "cause": str(item.get("cause") or ADJUSTMENT_CATALOG.get(k[0], {}).get("cause", "model")),
                "tool": k[1],
                "count": max(1, int(item.get("count") or 1)),
                "hint": k[2],
            }
    ordered = sorted(merged.values(), key=lambda x: (-int(x.get("count") or 0), str(x.get("type") or "")))
    return ordered[:max_items]


def backfill_task_adjustments(
    conn: sqlite3.Connection,
    max_conversations: int = 25,
) -> dict[str, int]:
    """Lazily populate extra_json['adjustments'] for historical tasks with tool errors."""
    rows = conn.execute(
        """
        SELECT id, conversation_id, task_seq, started_at, ended_at, tool_error_count, extra_json
        FROM tasks
        WHERE tool_error_count > 0
          AND (extra_json IS NULL OR extra_json NOT LIKE '%"adjustments_checked": true%')
        ORDER BY id DESC
        LIMIT 250
        """
    ).fetchall()
    if not rows:
        return {"conversations_scanned": 0, "tasks_updated": 0}

    by_conv: dict[str, list[sqlite3.Row]] = {}
    for r in rows:
        cid = str(r["conversation_id"] or "")
        if not cid:
            continue
        if cid not in by_conv and len(by_conv) >= max_conversations:
            continue
        by_conv.setdefault(cid, []).append(r)

    brain_root = Path.home() / ".gemini" / "antigravity" / "brain"
    tasks_updated = 0

    with conn:
        for cid, conv_tasks in by_conv.items():
            t_path = brain_root / cid / ".system_generated" / "logs" / "transcript.jsonl"
            err_events: list[tuple[str, dict[str, object]]] = []
            if t_path.exists():
                try:
                    last_tool = ""
                    with t_path.open("r", encoding="utf-8", errors="replace") as fh:
                        for line in fh:
                            line = line.strip()
                            if not line:
                                continue
                            try:
                                ev = json.loads(line)
                            except json.JSONDecodeError:
                                continue
                            if not isinstance(ev, dict):
                                continue
                            ev_type = str(ev.get("type") or "")
                            if ev_type == "PLANNER_RESPONSE":
                                tcalls = ev.get("tool_calls") or []
                                if isinstance(tcalls, list) and tcalls:
                                    last_tc = tcalls[-1]
                                    if isinstance(last_tc, dict):
                                        last_tool = str(last_tc.get("name") or last_tc.get("tool_name") or last_tool)
                            elif ev.get("tool_name") or ev.get("name"):
                                last_tool = str(ev.get("tool_name") or ev.get("name") or last_tool)
                            if ev.get("is_error") or ev.get("error"):
                                ev_ts = str(ev.get("created_at") or "")
                                rec = classify_error_event(
                                    ev_type,
                                    str(ev.get("error") or ev.get("content") or ""),
                                    str(ev.get("tool_name") or last_tool),
                                )
                                err_events.append((ev_ts, rec))
                except OSError:
                    err_events = []

            for tr in conv_tasks:
                extra: dict[str, object] = {}
                if tr["extra_json"]:
                    try:
                        parsed = json.loads(str(tr["extra_json"]))
                        if isinstance(parsed, dict):
                            extra = parsed
                    except json.JSONDecodeError:
                        extra = {}
                t_start = str(tr["started_at"] or "")
                t_end = str(tr["ended_at"] or "")
                matched: list[dict[str, object]] = []
                for ev_ts, rec in err_events:
                    if ev_ts and t_start and t_end:
                        if t_start <= ev_ts <= t_end:
                            matched.append(rec)
                    elif ev_ts and t_start and ev_ts >= t_start:
                        matched.append(rec)
                if matched:
                    extra["adjustments"] = merge_adjustments(extra.get("adjustments"), matched)
                extra["adjustments_checked"] = True
                conn.execute(
                    "UPDATE tasks SET extra_json = ? WHERE id = ?",
                    (json.dumps(extra, ensure_ascii=False), int(tr["id"])),
                )
                tasks_updated += 1

    return {"conversations_scanned": len(by_conv), "tasks_updated": tasks_updated}


def to_repo_relative_path(raw_path: str, project_name: str = "") -> str:
    """Normalize Windows/POSIX paths to a short repo-relative path (max 120 chars)."""
    p = str(raw_path or "").strip().replace("\\", "/")
    if not p:
        return ""
    # Strip Windows drive prefix (e.g. C:/)
    if len(p) >= 2 and p[1] == ":":
        p = p[2:]
    p = p.lstrip("/")
    parts = [seg for seg in p.split("/") if seg and seg != "."]
    if not parts:
        return ""
    proj = str(project_name or "").strip().lower()
    if proj:
        for idx, seg in enumerate(parts):
            if seg.lower() == proj and idx + 1 < len(parts):
                parts = parts[idx + 1 :]
                break
    elif len(parts) > 4:
        parts = parts[-4:]
    rel = "/".join(parts)
    if len(rel) > 120:
        rel = rel[-120:]
    return rel


_KNOWN_MCP_SERVERS: tuple[str, ...] = (
    "agy-pulse_telemetry",
    "context7_context7",
    "cloudflare_cloudflare",
    "notion_notion",
    "trello_trello",
    "agent-memory",
    "local-docs",
    "codegraph",
    "context7",
    "serena",
    "supabase",
    "firebase",
    "playwright",
    "deepwiki",
    "cloudflare",
    "notion",
    "trello",
)

_RESULT_STEP_TYPES = frozenset({"GENERIC", "TOOL_RESULT", "TOOL_RESPONSE", "COMMAND_RESULT"})
_READ_RANGE_RE = re.compile(r"(?:Showing lines|Partial read \(lines)\s+(\d+)-(\d+)\s+of\s+(\d+)")
_SHOWING_BYTES_RE = re.compile(r"Showing bytes\s+\d+-\d+\s+of\s+(\d+)")
_TRUNCATED_BYTES_RE = re.compile(r"<truncated\s+(\d+)\s+bytes>", re.IGNORECASE)
_HOOK_REWRITE_MARKER = "A pre-tool hook changed the arguments of this tool call before it ran."
_RTK_BYPASS_RE = re.compile(r"(?:^|[;&|]\s*)rtk\s+(?:bypass|proxy)\b", re.IGNORECASE)
_RTK_EXPLICIT_RE = re.compile(r"(?:^|[;&|]\s*)rtk\s+(?!bypass\b|proxy\b)[a-z0-9_.-]+", re.IGNORECASE)


def bare_tool_name(name: str) -> str:
    raw = str(name or "").strip()
    if ":" in raw:
        return raw.rsplit(":", 1)[-1]
    return raw


def _unquote_arg(val: object) -> object:
    if not isinstance(val, str):
        return val
    s = val.strip()
    if len(s) >= 2 and (
        (s[0] == '"' and s[-1] == '"')
        or (s[0] == "{" and s[-1] == "}")
        or (s[0] == "[" and s[-1] == "]")
    ):
        try:
            return json.loads(s)
        except (json.JSONDecodeError, ValueError, TypeError):
            return val
    return val


def _normalize_mcp_server(server: str) -> str:
    s = str(server or "").strip()
    if "_" in s:
        parts = s.split("_")
        if len(parts) == 2 and parts[0] == parts[1]:
            return parts[0]
    return s


def unwrap_tool_call(tc: dict[str, object]) -> tuple[str, str, dict[str, object]]:
    """Unwrap native, lazy call_mcp_tool, or eager mcp_<server>_<tool> invocations."""
    raw_name = str(tc.get("name") or "unknown").strip()
    raw_args = tc.get("arguments") or tc.get("args") or tc.get("input")
    if isinstance(raw_args, str):
        decoded = _unquote_arg(raw_args)
        args_dict: dict[str, object] = decoded if isinstance(decoded, dict) else {}
    elif isinstance(raw_args, dict):
        args_dict = {str(k): _unquote_arg(v) for k, v in raw_args.items()}
    else:
        args_dict = {}

    if raw_name == "call_mcp_tool":
        server = _normalize_mcp_server(str(args_dict.get("ServerName") or args_dict.get("server_name") or ""))
        tool = str(args_dict.get("ToolName") or args_dict.get("tool_name") or "").strip()
        inner = args_dict.get("Arguments") or args_dict.get("arguments")
        if isinstance(inner, str):
            inner = _unquote_arg(inner)
        inner_dict: dict[str, object] = inner if isinstance(inner, dict) else {}
        if server and tool:
            return server, f"{server}:{tool}", inner_dict
        if tool:
            return server, tool, inner_dict
        return server, raw_name, inner_dict

    if raw_name.startswith("mcp_"):
        rest = raw_name[4:]
        for prefix in _KNOWN_MCP_SERVERS:
            if rest.startswith(prefix + "_"):
                server = _normalize_mcp_server(prefix)
                tool = rest[len(prefix) + 1 :]
                return server, f"{server}:{tool}", args_dict
        if "_" in rest:
            first, tail = rest.split("_", 1)
            server = _normalize_mcp_server(first)
            return server, f"{server}:{tail}", args_dict

    return "", raw_name, args_dict


def classify_archetype(
    tool_counts: dict[str, int],
    tool_error_count: int = 0,
    *,
    prompt_preview: str = "",
    checklist_step_title: str = "",
) -> str:
    intent_text = f"{prompt_preview or ''} {checklist_step_title or ''}".strip()
    if intent_text and _DEBUG_INTENT_RE.search(intent_text):
        return "debug"
    if not tool_counts:
        return "chat"

    edit_n = sum(v for k, v in tool_counts.items() if bare_tool_name(k) in _EDIT_TOOLS)
    research_n = sum(v for k, v in tool_counts.items() if bare_tool_name(k) in _RESEARCH_TOOLS)
    ops_n = sum(v for k, v in tool_counts.items() if bare_tool_name(k) in _OPS_TOOLS)
    plan_n = sum(v for k, v in tool_counts.items() if bare_tool_name(k) in _PLAN_TOOLS)

    if edit_n >= 4 and ops_n == 0:
        return "refactor"
    if edit_n >= 1:
        return "code_edit"
    if ops_n >= 1 and research_n == 0:
        return "ops"
    if plan_n >= 1 and research_n == 0:
        return "plan"
    if research_n >= 1:
        return "research"
    return "chat"


_TEST_CMD_RE = re.compile(
    r"\b(pytest|unittest|vitest|jest|playwright|tsc|cargo\s+test|go\s+test|pnpm\s+test|npm\s+test|node\s+--test)\b",
    re.IGNORECASE,
)
_COMMIT_CMD_RE = re.compile(r"\bgit\s+commit\b", re.IGNORECASE)
_FAIL_TEXT_RE = re.compile(
    r"(\bFAILED\b|\bERROR\b|Command exited with code [1-9]|AssertionError|Traceback)",
    re.IGNORECASE,
)
_PASS_TEXT_RE = re.compile(
    r"(\bOK\b|\bpassed\b|Command exited with code 0|\bpass\s+[1-9]\d*\b)",
    re.IGNORECASE,
)


def _extract_tool_target_path(
    tc: dict[str, object],
    unwrapped_args: dict[str, object] | None = None,
) -> str | None:
    args: object = unwrapped_args
    if args is None:
        args = tc.get("arguments") or tc.get("args") or tc.get("input")
        if isinstance(args, str):
            args = _unquote_arg(args)
    if isinstance(args, dict):
        for k in ("Path", "path", "file_path", "TargetFile", "relative_path"):
            v = _unquote_arg(args.get(k))
            if isinstance(v, str) and v.strip():
                return v.strip().lower()
    return None


def _classify_tool_error_class(ev: dict[str, object], content: str) -> tuple[int, str]:
    status_err = str(ev.get("status") or "").upper() == "ERROR"
    is_err = bool(ev.get("is_error") or ev.get("error") or status_err)
    low = (str(ev.get("error") or "") + " " + content).lower()
    if not is_err:
        if "command exited with code " in low and "command exited with code 0" not in low:
            return 1, "nonzero_exit"
        return 0, ""
    if "does not exist" in low or "no such file" in low or "file not found" in low or "cannot find the path" in low:
        return 1, "file_not_found"
    if "target not found" in low or "did not match" in low or "edit_target_mismatch" in low or "failed to match" in low:
        return 1, "edit_mismatch"
    if "lsp" in low or "symbol not found" in low or "language server" in low:
        return 1, "lsp_error"
    if "rate limit" in low or "429" in low or "too many requests" in low:
        return 1, "rate_limit"
    if "timed out" in low or "timeout" in low:
        return 1, "timeout"
    if "command exited with code " in low and "command exited with code 0" not in low:
        return 1, "nonzero_exit"
    return 1, "tool_error"


_CODE_EXTENSIONS = frozenset(
    {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".go", ".rs", ".java", ".cs", ".cpp", ".c", ".h", ".rb", ".php"}
)


def _initial_tool_event_record(
    *,
    conversation_id: str,
    task_seq: int,
    step_index: int,
    call_index: int,
    ts: str,
    account_id: str,
    project_name: str,
    model_id: str,
    raw_tool_name: str,
    canonical_tool: str,
    mcp_server: str,
    unwrapped_args: dict[str, object],
) -> dict[str, object]:
    target_raw = _extract_tool_target_path({}, unwrapped_args=unwrapped_args) or ""
    rel_target = to_repo_relative_path(target_raw, project_name=project_name or "") if target_raw else ""
    target_ext = Path(rel_target).suffix.lower() if rel_target else ""

    execution_mode = "raw"
    optimizer_id = ""
    cmd_line = ""
    if mcp_server:
        optimizer_id = mcp_server
        execution_mode = "optimized"
    elif bare_tool_name(canonical_tool) == "run_command":
        cmd_line = str(_unquote_arg(unwrapped_args.get("CommandLine") or unwrapped_args.get("command") or "") or "").strip()
        if _RTK_BYPASS_RE.search(cmd_line):
            execution_mode = "bypass"
            optimizer_id = "rtk"
        elif _RTK_EXPLICIT_RE.search(cmd_line):
            execution_mode = "optimized"
            optimizer_id = "rtk"

    budget_tokens = 0
    raw_budget = unwrapped_args.get("tokens") or unwrapped_args.get("max_tokens")
    if isinstance(raw_budget, (int, float)):
        budget_tokens = int(raw_budget)

    return {
        "conversation_id": conversation_id,
        "task_seq": task_seq,
        "step_index": step_index,
        "call_index": call_index,
        "ts": ts,
        "account_id": account_id,
        "project_name": project_name,
        "model_id": model_id,
        "raw_tool_name": raw_tool_name,
        "canonical_tool": canonical_tool,
        "mcp_server": mcp_server,
        "optimizer_id": optimizer_id,
        "execution_mode": execution_mode,
        "target_path": rel_target,
        "target_ext": target_ext,
        "file_total_lines": 0,
        "lines_shown": 0,
        "result_bytes": 0,
        "truncated_bytes": 0,
        "estimated_result_tokens": 0,
        "estimated_raw_tokens": 0,
        "saved_tokens": 0,
        "savings_confidence": "none",
        "avoidable_raw_tokens": 0,
        "missed_optimizer_id": "",
        "is_error": 0,
        "error_class": "",
        "rtk_command_id": None,
        "_raw_target_path": target_raw,
        "_cmd_line": cmd_line,
        "_budget_tokens": budget_tokens,
    }


def _apply_result_to_tool_event(
    rec: dict[str, object],
    ev: dict[str, object],
    *,
    healthy_optimizers: set[str] | None = None,
    rtk_dir: Path | None = None,
) -> dict[str, object]:
    content = str(ev.get("content") or "")
    raw_bytes = len(content.encode("utf-8"))
    truncated_bytes = 0

    m_trunc = _TRUNCATED_BYTES_RE.search(content)
    if m_trunc:
        truncated_bytes = int(m_trunc.group(1))

    true_bytes = raw_bytes + truncated_bytes
    m_show_bytes = _SHOWING_BYTES_RE.search(content)
    if m_show_bytes:
        total_reported = int(m_show_bytes.group(1))
        if total_reported > true_bytes:
            true_bytes = total_reported
        if total_reported > raw_bytes:
            truncated_bytes = max(truncated_bytes, total_reported - raw_bytes)

    est_result_tokens = max(1, true_bytes // 4) if true_bytes > 0 else 0
    is_err, err_class = _classify_tool_error_class(ev, content)

    canonical = str(rec.get("canonical_tool") or "")
    bare = bare_tool_name(canonical)
    exec_mode = str(rec.get("execution_mode") or "raw")
    opt_id = str(rec.get("optimizer_id") or "")
    file_total_lines = int(rec.get("file_total_lines") or 0)
    lines_shown = int(rec.get("lines_shown") or 0)
    est_raw_tokens = est_result_tokens
    saved_tokens = 0
    savings_conf = str(rec.get("savings_confidence") or "none")
    avoidable_raw_tokens = int(rec.get("avoidable_raw_tokens") or 0)
    missed_optimizer_id = str(rec.get("missed_optimizer_id") or "")
    rtk_command_id = rec.get("rtk_command_id")
    healthy = healthy_optimizers or set()

    if bare == "read_file":
        m_range = _READ_RANGE_RE.search(content)
        if m_range:
            s_line = int(m_range.group(1))
            e_line = int(m_range.group(2))
            tot_lines = int(m_range.group(3))
            file_total_lines = tot_lines
            lines_shown = max(0, e_line - s_line + 1)
            is_partial_byte = "Partial read (lines" in content and m_show_bytes is not None
            if (s_line > 1 or e_line < tot_lines) and not is_partial_byte and tot_lines > 0:
                opt_id = "native_read_slice"
                exec_mode = "optimized"
                savings_conf = "exact"
                est_raw_tokens = int(round(est_result_tokens * (tot_lines / max(1, lines_shown))))
                saved_tokens = max(0, est_raw_tokens - est_result_tokens)
            else:
                exec_mode = "raw"
                target_ext = str(rec.get("target_ext") or "").lower()
                if tot_lines >= 300 and target_ext in _CODE_EXTENSIONS and "serena" in healthy:
                    missed_optimizer_id = "serena"
                    avoidable_raw_tokens = max(0, int(est_result_tokens * 0.7))
    elif bare == "run_command":
        if _HOOK_REWRITE_MARKER in content:
            exec_mode = "hook_rewritten"
            if not opt_id:
                opt_id = "hook_unknown"
        if exec_mode in ("hook_rewritten", "optimized") and (rtk_dir is not None or "rtk" in healthy):
            from core import rtk_adapter

            cmd_line = str(rec.get("_cmd_line") or "")
            match = rtk_adapter.correlate_command(
                str(rec.get("ts") or ""),
                str(rec.get("project_name") or ""),
                cmd_line,
                rtk_dir=rtk_dir,
            )
            if match is not None:
                opt_id = "rtk"
                rtk_command_id = int(match["id"])
                saved_tokens = int(match["saved_tokens"])
                savings_conf = "exact"
                est_raw_tokens = int(match["input_tokens"])
                est_result_tokens = int(match["output_tokens"])
    elif opt_id == "serena" and not is_err:
        raw_path = str(rec.get("_raw_target_path") or "")
        if raw_path:
            try:
                p = Path(raw_path)
                if p.exists() and p.is_file():
                    f_bytes = p.stat().st_size
                    est_raw_tokens = max(est_result_tokens, f_bytes // 4)
                    saved_tokens = max(0, est_raw_tokens - est_result_tokens)
                    if saved_tokens > 0:
                        savings_conf = "estimated"
            except OSError:
                pass
    elif opt_id in ("local-docs", "qmd") and not is_err:
        budget = int(rec.get("_budget_tokens") or 1500)
        est_raw_tokens = max(est_result_tokens, budget * 3)
        saved_tokens = max(0, est_raw_tokens - est_result_tokens)
        if saved_tokens > 0:
            savings_conf = "estimated"

    rec["optimizer_id"] = opt_id
    rec["execution_mode"] = exec_mode
    rec["file_total_lines"] = file_total_lines
    rec["lines_shown"] = lines_shown
    rec["result_bytes"] = true_bytes
    rec["truncated_bytes"] = truncated_bytes
    rec["estimated_result_tokens"] = est_result_tokens
    rec["estimated_raw_tokens"] = est_raw_tokens
    rec["saved_tokens"] = saved_tokens
    rec["savings_confidence"] = savings_conf
    rec["avoidable_raw_tokens"] = avoidable_raw_tokens
    rec["missed_optimizer_id"] = missed_optimizer_id
    rec["is_error"] = is_err
    rec["error_class"] = err_class
    rec["rtk_command_id"] = rtk_command_id
    return rec


def _has_tool_events_table(conn: sqlite3.Connection) -> bool:
    return (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='tool_events'"
        ).fetchone()
        is not None
    )


def _upsert_tool_event(conn: sqlite3.Connection, rec: dict[str, object]) -> None:
    conn.execute(
        """
        INSERT INTO tool_events(
            conversation_id, task_seq, step_index, call_index, ts,
            account_id, project_name, model_id,
            raw_tool_name, canonical_tool, mcp_server, optimizer_id, execution_mode,
            target_path, target_ext, file_total_lines, lines_shown,
            result_bytes, truncated_bytes, estimated_result_tokens, estimated_raw_tokens,
            saved_tokens, savings_confidence, avoidable_raw_tokens, missed_optimizer_id,
            is_error, error_class, rtk_command_id
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(conversation_id, step_index, call_index) DO UPDATE SET
            optimizer_id = excluded.optimizer_id,
            execution_mode = excluded.execution_mode,
            file_total_lines = excluded.file_total_lines,
            lines_shown = excluded.lines_shown,
            result_bytes = excluded.result_bytes,
            truncated_bytes = excluded.truncated_bytes,
            estimated_result_tokens = excluded.estimated_result_tokens,
            estimated_raw_tokens = excluded.estimated_raw_tokens,
            saved_tokens = excluded.saved_tokens,
            savings_confidence = excluded.savings_confidence,
            avoidable_raw_tokens = excluded.avoidable_raw_tokens,
            missed_optimizer_id = excluded.missed_optimizer_id,
            is_error = excluded.is_error,
            error_class = excluded.error_class,
            rtk_command_id = excluded.rtk_command_id
        WHERE tool_events.result_bytes = 0
        """,
        (
            rec["conversation_id"],
            rec["task_seq"],
            rec["step_index"],
            rec["call_index"],
            rec["ts"],
            rec["account_id"],
            rec["project_name"],
            rec["model_id"],
            rec["raw_tool_name"],
            rec["canonical_tool"],
            rec["mcp_server"],
            rec["optimizer_id"],
            rec["execution_mode"],
            rec["target_path"],
            rec["target_ext"],
            rec["file_total_lines"],
            rec["lines_shown"],
            rec["result_bytes"],
            rec["truncated_bytes"],
            rec["estimated_result_tokens"],
            rec["estimated_raw_tokens"],
            rec["saved_tokens"],
            rec["savings_confidence"],
            rec["avoidable_raw_tokens"],
            rec["missed_optimizer_id"],
            rec["is_error"],
            rec["error_class"],
            rec.get("rtk_command_id"),
        ),
    )


def _pair_orphan_tool_result(
    conn: sqlite3.Connection,
    conversation_id: str,
    res_step_idx: int,
    ev: dict[str, object],
    *,
    healthy_optimizers: set[str] | None = None,
    rtk_dir: Path | None = None,
) -> None:
    if res_step_idx <= 0:
        return
    row = conn.execute(
        """
        SELECT * FROM tool_events
        WHERE conversation_id = ?
          AND step_index < ?
          AND call_index = (? - step_index - 1)
          AND result_bytes = 0
        ORDER BY step_index DESC
        LIMIT 1
        """,
        (conversation_id, res_step_idx, res_step_idx),
    ).fetchone()
    if row is None:
        return
    rec = dict(row)
    _apply_result_to_tool_event(rec, ev, healthy_optimizers=healthy_optimizers, rtk_dir=rtk_dir)
    _upsert_tool_event(conn, rec)
_TIER_RANK: dict[str, int] = {"T4": 1, "T3": 2, "T2": 3, "T1": 4}
_QUICK_CORRECTION_SEC = 45.0
_MAX_STEP_GAP_SEC = 600.0

_USER_REQUEST_RE = re.compile(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", re.DOTALL | re.IGNORECASE)
_META_BLOCK_RE = re.compile(
    r"<(?:ADDITIONAL_METADATA|CONTEXT_SUMMARY|USER_SETTINGS_CHANGE)>.*?</(?:ADDITIONAL_METADATA|CONTEXT_SUMMARY|USER_SETTINGS_CHANGE)>",
    re.DOTALL | re.IGNORECASE,
)
_SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"), "[REDACTED_JWT]"),
    (re.compile(r"\b(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{20,}|xox[baprs]-[0-9A-Za-z-]{10,})\b"), "[REDACTED]"),
    (re.compile(r"(?i)\b(Bearer\s+)[A-Za-z0-9._\-]{16,}"), r"\1[REDACTED]"),
    (re.compile(r"(?i)\b(api[_-]?key|token|secret|password|passwd|pwd)(\s*[:=]\s*['\"]?)[^\s'\"]{8,}(['\"]?)"), r"\1\2[REDACTED]\3"),
]


def sanitize_prompt_preview(raw: str, max_len: int = 280) -> str:
    """Extract clean user prompt text, redact common secrets, and truncate for compact UI display."""
    text = str(raw or "").strip()
    if not text:
        return ""
    matches = _USER_REQUEST_RE.findall(text)
    if matches:
        text = matches[-1].strip()
    else:
        text = _META_BLOCK_RE.sub(" ", text).strip()
    for pat, repl in _SECRET_PATTERNS:
        text = pat.sub(repl, text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > max_len:
        text = text[: max_len - 1].rstrip() + "…"
    return text


def _split_into_turn_segments(
    events: list[dict[str, object]],
) -> list[list[dict[str, object]]]:
    """Split a chronological event batch into per-turn segments on USER_INPUT."""
    if not events:
        return [[]]
    segments: list[list[dict[str, object]]] = []
    current: list[dict[str, object]] = []
    for ev in events:
        if str(ev.get("type") or "") == "USER_INPUT" and current:
            segments.append(current)
            current = [ev]
        else:
            current.append(ev)
    if current:
        segments.append(current)
    return segments


def _compute_active_duration_sec(
    timestamps: list[str],
    prev_ts: str | None = None,
    max_step_gap_sec: float = _MAX_STEP_GAP_SEC,
) -> float:
    """Sum consecutive timestamp deltas clamped at max_step_gap_sec so idle breaks never inflate duration."""
    parsed = [t for t in (_parse_iso_ts(s) for s in timestamps) if t is not None]
    if not parsed:
        return 0.0
    total = 0.0
    if prev_ts:
        t_prev = _parse_iso_ts(prev_ts)
        if t_prev is not None:
            gap = parsed[0] - t_prev
            if 0.0 < gap <= max_step_gap_sec:
                total += gap
    for i in range(1, len(parsed)):
        delta = parsed[i] - parsed[i - 1]
        if delta > 0.0:
            total += min(delta, max_step_gap_sec)
    return round(max(0.0, total), 2)


def _merge_step_tools(
    conn: sqlite3.Connection,
    conversation_id: str,
    task_seq: int,
    delta_tool_counts: dict[str, int],
    before_step_id: int | None = None,
) -> dict[str, int]:
    """Combine tool counts from prior persisted steps_rollup with current delta."""
    merged = dict(delta_tool_counts)
    if before_step_id is not None:
        if before_step_id <= 0:
            return merged
        rows = conn.execute(
            """
            SELECT tool_name, COUNT(*) AS c
            FROM steps_rollup
            WHERE conversation_id = ? AND task_seq = ? AND id <= ?
              AND tool_name IS NOT NULL AND tool_name != ''
            GROUP BY tool_name
            """,
            (conversation_id, task_seq, before_step_id),
        ).fetchall()
        for r in rows:
            name = str(r["tool_name"])
            merged[name] = merged.get(name, 0) + int(r["c"])
        return merged

    rows = conn.execute(
        """
        SELECT tool_name, COUNT(*) AS c
        FROM steps_rollup
        WHERE conversation_id = ? AND task_seq = ? AND tool_name IS NOT NULL AND tool_name != ''
        GROUP BY tool_name
        """,
        (conversation_id, task_seq),
    ).fetchall()
    for r in rows:
        name = str(r["tool_name"])
        merged[name] = max(merged.get(name, 0), int(r["c"]))
    return merged


def _refresh_parent_subagent_spend(
    conn: sqlite3.Connection,
    parent_conversation_id: str,
) -> None:
    """Recompute total subagent spend & per-pool breakdown for parent's latest task."""
    if not parent_conversation_id:
        return
    parent_task = conn.execute(
        "SELECT id, task_seq, extra_json FROM tasks "
        "WHERE conversation_id = ? ORDER BY task_seq DESC LIMIT 1",
        (parent_conversation_id,),
    ).fetchone()
    if parent_task is None:
        return

    pool_rows = conn.execute(
        """
        SELECT sr.pool AS pool, COALESCE(SUM(sr.step_usd), 0.0) AS usd
        FROM steps_rollup sr
        JOIN sessions s ON s.conversation_id = sr.conversation_id
        WHERE s.is_subagent = 1
          AND s.parent_conversation_id = ?
          AND sr.step_usd > 0.0
        GROUP BY sr.pool
        """,
        (parent_conversation_id,),
    ).fetchall()
    by_pool: dict[str, float] = {}
    total_sub_usd = 0.0
    for r in pool_rows:
        p = str(r["pool"] or "gemini")
        u = round(float(r["usd"] or 0.0), 6)
        if u > 0.0:
            by_pool[p] = round(by_pool.get(p, 0.0) + u, 6)
            total_sub_usd += u

    if total_sub_usd <= 0.0:
        # Fallback to child tasks table if steps_rollup has no priced steps
        t_row = conn.execute(
            """
            SELECT COALESCE(SUM(t.usd_equivalent), 0.0) AS usd
            FROM tasks t
            JOIN sessions s ON s.conversation_id = t.conversation_id
            WHERE s.is_subagent = 1 AND s.parent_conversation_id = ?
            """,
            (parent_conversation_id,),
        ).fetchone()
        total_sub_usd = round(float(t_row["usd"] or 0.0), 6) if t_row else 0.0

    extra: dict[str, object] = {}
    if parent_task["extra_json"]:
        try:
            parsed = json.loads(str(parent_task["extra_json"]))
            if isinstance(parsed, dict):
                extra = parsed
        except json.JSONDecodeError:
            extra = {}
    if by_pool:
        extra["subagent_usd_by_pool"] = by_pool

    conn.execute(
        "UPDATE tasks SET subagent_usd_equivalent = ?, extra_json = ? WHERE id = ?",
        (round(total_sub_usd, 6), json.dumps(extra), int(parent_task["id"])),
    )


def _build_task_summary_from_db(
    conn: sqlite3.Connection,
    conversation_id: str,
    task_seq: int,
    is_subagent: int,
    events_ingested: int,
    new_offset: int,
    matrix: dict[str, object],
    fallback_model: str = "",
    fallback_ctx: int = 0,
) -> dict[str, object]:
    """Read accumulated task metrics from DB so Stop/delta summaries never return stale zeros."""
    row = conn.execute(
        """
        SELECT
            task_seq, model_id, tier, task_archetype, context_after_tokens,
            cache_miss_events, tool_error_count, usd_equivalent,
            savings_usd_vs_baseline, subagent_count, subagent_usd_equivalent,
            quota_pct_delta, inference_calls, duration_sec
        FROM tasks
        WHERE conversation_id = ? AND task_seq = ?
        """,
        (conversation_id, task_seq),
    ).fetchone()
    if row is not None:
        return {
            "conversation_id": conversation_id,
            "task_seq": int(row["task_seq"]),
            "is_subagent": is_subagent,
            "events_ingested": events_ingested,
            "new_offset": new_offset,
            "model_id": str(row["model_id"] or fallback_model),
            "tier": str(row["tier"] or pricing.resolve_model(fallback_model, matrix).tier),
            "task_archetype": str(row["task_archetype"] or "chat"),
            "context_after_tokens": int(row["context_after_tokens"] or 0),
            "cache_miss_events": int(row["cache_miss_events"] or 0),
            "tool_error_count": int(row["tool_error_count"] or 0),
            "usd_equivalent": float(row["usd_equivalent"] or 0.0),
            "savings_usd_vs_baseline": float(row["savings_usd_vs_baseline"] or 0.0),
            "subagent_count": int(row["subagent_count"] or 0),
            "subagent_usd_equivalent": float(row["subagent_usd_equivalent"] or 0.0),
            "quota_pct_delta": float(row["quota_pct_delta"] or 0.0),
            "inference_calls": int(row["inference_calls"] or 0),
            "duration_sec": float(row["duration_sec"] or 0.0),
        }
    return {
        "conversation_id": conversation_id,
        "task_seq": task_seq,
        "is_subagent": is_subagent,
        "events_ingested": events_ingested,
        "new_offset": new_offset,
        "model_id": fallback_model,
        "tier": pricing.resolve_model(fallback_model, matrix).tier,
        "task_archetype": "chat",
        "context_after_tokens": fallback_ctx,
        "cache_miss_events": 0,
        "tool_error_count": 0,
        "usd_equivalent": 0.0,
        "savings_usd_vs_baseline": 0.0,
        "subagent_count": 0,
        "subagent_usd_equivalent": 0.0,
        "quota_pct_delta": 0.0,
        "inference_calls": 0,
        "duration_sec": 0.0,
    }


_SUBAGENT_CONV_RE = re.compile(
    r'"conversationId"\s*:\s*"([0-9a-fA-F-]{8,64})"'
)
_SUBAGENT_URI_RE = re.compile(
    r'"(?:logAbsoluteUri|transcriptPath)"\s*:\s*"([^"]+)"'
)
_SENDER_UUID_RE = re.compile(
    r'\bsender=([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})\b'
)


def detect_parent_from_events(events: list[dict[str, object]]) -> str | None:
    """Detect if a transcript belongs to a subagent from its initial SYSTEM_MESSAGE sender."""
    for ev in events[:5]:
        ev_type = str(ev.get("type") or "")
        if ev_type == "USER_INPUT":
            return None
        if ev_type == "SYSTEM_MESSAGE" and int(ev.get("step_index") or 0) == 0:
            content = str(ev.get("content") or "")
            m = _SENDER_UUID_RE.search(content)
            if m:
                return m.group(1)
    return None


def extract_subagent_refs(events: list[dict[str, object]]) -> list[tuple[str, str]]:
    refs: list[tuple[str, str]] = []
    seen: set[str] = set()

    for ev in events:
        content = ev.get("content")
        parsed: dict[str, object] | None = None
        if isinstance(content, dict):
            parsed = content
        elif isinstance(content, str) and "conversationId" in content:
            try:
                candidate = json.loads(content)
                if isinstance(candidate, dict):
                    parsed = candidate
            except json.JSONDecodeError:
                parsed = None
            if parsed is None:
                # Embedded JSON after text header (e.g. "Created the following subagent:\n{...}")
                brace_start = content.find("{")
                brace_end = content.rfind("}")
                if brace_start != -1 and brace_end > brace_start:
                    try:
                        candidate = json.loads(content[brace_start : brace_end + 1])
                        if isinstance(candidate, dict):
                            parsed = candidate
                    except json.JSONDecodeError:
                        parsed = None
            if parsed is None:
                # Regex fallback when multiple lines or extra text surround the subagent block
                for m in _SUBAGENT_CONV_RE.finditer(content):
                    cid = m.group(1)
                    if cid and cid not in seen:
                        seen.add(cid)
                        tail = content[m.start() : m.start() + 600]
                        um = _SUBAGENT_URI_RE.search(tail)
                        path_str = _uri_to_path_str(um.group(1)) if um else ""
                        refs.append((cid, path_str))
                continue

        if parsed is None:
            continue

        conv_id = parsed.get("conversationId")
        uri = parsed.get("logAbsoluteUri") or parsed.get("transcriptPath") or ""
        if isinstance(conv_id, str) and conv_id and conv_id not in seen:
            seen.add(conv_id)
            path_str = _uri_to_path_str(str(uri)) if uri else ""
            refs.append((conv_id, path_str))

    return refs


def _compute_transcript_usd(transcript_path: Path, matrix: dict[str, object]) -> float:
    events, _ = read_new_events(transcript_path, 0)
    total_usd = 0.0
    for ev in events:
        if ev.get("type") != "PLANNER_RESPONSE":
            continue
        model_id = str(ev.get("model") or "")
        spec = pricing.resolve_model(model_id, matrix)
        inp = int(ev.get("input_tokens") or 0)
        cache_r = int(ev.get("cache_read_tokens") or 0)
        out = int(ev.get("output_tokens") or 0)
        total_usd += pricing.compute_cost_usd(spec, inp, cache_r, out)
    return round(total_usd, 6)


def ingest_delta(
    conn: sqlite3.Connection,
    conversation_id: str,
    transcript_path: Path,
    matrix: dict[str, object],
    baseline_model_id: str,
    account_id: str,
    project_name: str,
    finalize_task: bool = False,
    *,
    healthy_optimizers: set[str] | None = None,
    rtk_dir: Path | None = None,
) -> dict[str, object]:
    now = _utc_now_iso()

    sess_row = conn.execute(
        "SELECT is_subagent, parent_conversation_id, compaction_count, peak_context_tokens, transcript_offset "
        "FROM sessions WHERE conversation_id = ?",
        (conversation_id,),
    ).fetchone()

    if sess_row is None:
        conn.execute(
            """
            INSERT INTO sessions(
                conversation_id, is_subagent, parent_conversation_id, account_id,
                project_name, compaction_count, peak_context_tokens, transcript_offset, last_active_at
            ) VALUES (?, 0, NULL, ?, ?, 0, 0, 0, ?)
            """,
            (conversation_id, account_id, project_name, now),
        )
        is_subagent = 0
        compaction_count = 0
        peak_context_tokens = 0
        byte_offset = 0
    else:
        is_subagent = int(sess_row["is_subagent"])
        compaction_count = int(sess_row["compaction_count"])
        peak_context_tokens = int(sess_row["peak_context_tokens"])
        byte_offset = int(sess_row["transcript_offset"])
    parent_conv_id = str(sess_row["parent_conversation_id"] or "") if sess_row is not None else ""

    events, new_offset = read_new_events(transcript_path, byte_offset)

    # Auto-detect subagent session from initial SYSTEM_MESSAGE sender=<parent_uuid>
    if is_subagent == 0 and byte_offset == 0 and events:
        detected_parent = detect_parent_from_events(events)
        if detected_parent and detected_parent != conversation_id:
            is_subagent = 1
            parent_conv_id = detected_parent
            conn.execute(
                "UPDATE sessions SET is_subagent = 1, parent_conversation_id = ? WHERE conversation_id = ?",
                (detected_parent, conversation_id),
            )

    # Previous step state for cache miss, compaction detection & incremental duration
    last_step = conn.execute(
        "SELECT model_id, context_tokens, ts FROM steps_rollup "
        "WHERE conversation_id = ? ORDER BY id DESC LIMIT 1",
        (conversation_id,),
    ).fetchone()
    prev_model = str(last_step["model_id"]) if last_step else ""
    prev_context = int(last_step["context_tokens"]) if last_step else 0
    prev_step_ts = str(last_step["ts"]) if last_step else None

    # Determine current task_seq
    last_task = conn.execute(
        "SELECT task_seq, ended_at, inference_calls FROM tasks "
        "WHERE conversation_id = ? ORDER BY task_seq DESC LIMIT 1",
        (conversation_id,),
    ).fetchone()
    if last_task is None:
        task_seq = 1
        open_task_has_steps = False
    elif last_task["ended_at"] is not None:
        task_seq = int(last_task["task_seq"]) + 1
        open_task_has_steps = False
    else:
        task_seq = int(last_task["task_seq"])
        open_task_has_steps = int(last_task["inference_calls"] or 0) > 0

    # O QUE FAZ: Quando Stop chega sem eventos novos, fecha ended_at sem sobrescrever metricas acumuladas
    if not events:
        target_seq = int(last_task["task_seq"]) if last_task is not None else task_seq
        if finalize_task and last_task is not None and last_task["ended_at"] is None:
            conn.execute(
                "UPDATE tasks SET ended_at = COALESCE(ended_at, ?) WHERE conversation_id = ? AND task_seq = ?",
                (now, conversation_id, target_seq),
            )
        if finalize_task and is_subagent == 1 and parent_conv_id:
            _refresh_parent_subagent_spend(conn, parent_conv_id)
        conn.execute(
            "UPDATE sessions SET transcript_offset = ?, last_active_at = ? WHERE conversation_id = ?",
            (new_offset, now, conversation_id),
        )
        conn.commit()
        return _build_task_summary_from_db(
            conn=conn,
            conversation_id=conversation_id,
            task_seq=target_seq,
            is_subagent=is_subagent,
            events_ingested=0,
            new_offset=new_offset,
            matrix=matrix,
            fallback_model=prev_model,
            fallback_ctx=prev_context,
        )

    segments = _split_into_turn_segments(events)
    last_summary: dict[str, object] | None = None
    total_events_ingested = len(events)

    for seg_idx, seg_events in enumerate(segments):
        is_last_seg = seg_idx == len(segments) - 1
        seg_finalize = finalize_task if is_last_seg else True
        starts_with_user = bool(seg_events) and str(seg_events[0].get("type") or "") == "USER_INPUT"

        # If a new USER_INPUT arrives while the prior task row is still open with steps, close it first
        if starts_with_user and open_task_has_steps:
            close_ts = prev_step_ts or now
            conn.execute(
                "UPDATE tasks SET ended_at = COALESCE(ended_at, ?) WHERE conversation_id = ? AND task_seq = ?",
                (close_ts, conversation_id, task_seq),
            )
            task_seq += 1
            open_task_has_steps = False
            prev_step_ts = None

        total_input = 0
        total_cache_read = 0
        total_output = 0
        seg_usd = 0.0
        seg_savings = 0.0
        model_usd: dict[str, float] = {}
        model_calls: dict[str, int] = {}
        inference_calls = 0
        tool_calls_count = 0
        tool_error_count = 0
        cache_miss_events = 0
        context_before = prev_context
        context_after = prev_context
        last_model_id = prev_model
        tool_counts: dict[str, int] = {}
        tool_bytes: dict[str, int] = {}
        file_edit_counts: dict[str, int] = {}
        timestamps: list[str] = []
        exec_outcome = "unknown"
        committed = False
        saw_test_cmd = False
        had_edit_since_test = False
        test_outcomes: list[tuple[str, bool]] = []
        tdd_red_errors = 0
        seg_prompt_preview = ""
        seg_checklist_updates: list[tuple[list[dict[str, str]], str]] = []
        seg_step_records: list[dict[str, object]] = []
        seg_system_hints: list[str] = []
        seg_adjustments: list[dict[str, object]] = []
        last_tool_name = ""
        last_ctx_by_model: dict[str, int] = {}
        seen_models_seg: set[str] = set()
        if prev_model:
            seen_models_seg.add(prev_model)
            if prev_context > 0:
                last_ctx_by_model[prev_model] = prev_context

        # Resolve root_task_seq early so each PLANNER_RESPONSE in steps_rollup gets the exact active checklist_step_id
        seg_has_user_input = any(
            str(e.get("type") or "") == "USER_INPUT" and sanitize_prompt_preview(str(e.get("content") or ""))
            for e in seg_events
        )
        early_root_row = conn.execute(
            "SELECT root_task_seq, prompt_preview FROM tasks WHERE conversation_id = ? AND task_seq = ?",
            (conversation_id, task_seq),
        ).fetchone()
        if early_root_row is not None and int(early_root_row["root_task_seq"] or 0) > 0:
            early_root_seq = int(early_root_row["root_task_seq"])
        else:
            early_has_prompt = seg_has_user_input or bool(
                early_root_row is not None and str(early_root_row["prompt_preview"] or "").strip()
            )
            early_root_seq = _resolve_root_task_seq(
                conn, conversation_id, task_seq, has_own_prompt=early_has_prompt
            )
        live_checklist_step_id, _ = _lookup_active_checklist_step(
            conn, conversation_id, early_root_seq
        )

        # Snapshot max step id before this delta inserts rows so multi-delta merges don't double-count
        pre_step_row = conn.execute(
            "SELECT COALESCE(MAX(id), 0) AS max_id FROM steps_rollup WHERE conversation_id = ? AND task_seq = ?",
            (conversation_id, task_seq),
        ).fetchone()
        pre_delta_max_step_id = int(pre_step_row["max_id"] or 0) if pre_step_row else 0
        last_planner_step_index: int | None = None
        last_planner_ts: float | None = _parse_iso_ts(prev_step_ts) if prev_step_ts else None
        has_tool_events = _has_tool_events_table(conn)
        pending_tool_events: dict[int, dict[str, object]] = {}
        pending_tool_seq_idx = 0

        for ev in seg_events:
            ev_ts = str(ev.get("created_at") or now)
            timestamps.append(ev_ts)
            step_index = int(ev.get("step_index") or 0)
            ev_type = str(ev.get("type") or "")

            if ev_type == "USER_INPUT" and not seg_prompt_preview:
                seg_prompt_preview = sanitize_prompt_preview(str(ev.get("content") or ""))
            if ev_type in ("SYSTEM_MESSAGE", "USER_INPUT"):
                raw_hint = str(ev.get("content") or "")
                if raw_hint and any(k in raw_hint.lower() for k in ("[swarm]", "sender=", "recorded on the board", "/teamwork")):
                    seg_system_hints.append(raw_hint[:400])

            if ev.get("tool_name") or ev.get("name"):
                last_tool_name = str(ev.get("tool_name") or ev.get("name") or last_tool_name)

            if ev.get("is_error") or ev.get("error"):
                tool_error_count += 1
                seg_adjustments.append(
                    classify_error_event(
                        ev_type,
                        str(ev.get("error") or ev.get("content") or ""),
                        str(ev.get("tool_name") or last_tool_name),
                    )
                )
                if last_planner_step_index is not None:
                    conn.execute(
                        "UPDATE steps_rollup SET tool_error = 1 "
                        "WHERE conversation_id = ? AND task_seq = ? AND step_index = ?",
                        (conversation_id, task_seq, last_planner_step_index),
                    )
                else:
                    conn.execute(
                        "UPDATE steps_rollup SET tool_error = 1 WHERE id = ("
                        "SELECT id FROM steps_rollup WHERE conversation_id = ? AND task_seq = ? "
                        "ORDER BY step_index DESC, id DESC LIMIT 1)",
                        (conversation_id, task_seq),
                    )

            # Implicit execution feedback from tool results (no raw stdout persisted)
            if ev_type in _RESULT_STEP_TYPES or "result" in ev_type.lower():
                content_str = str(ev.get("content") or "")
                if has_tool_events and ev_type in _RESULT_STEP_TYPES:
                    matched_rec: dict[str, object] | None = None
                    if last_planner_step_index is not None and pending_tool_events:
                        if step_index > last_planner_step_index:
                            cidx = step_index - last_planner_step_index - 1
                            matched_rec = pending_tool_events.get(cidx)
                        if matched_rec is None and pending_tool_seq_idx in pending_tool_events:
                            matched_rec = pending_tool_events.get(pending_tool_seq_idx)
                        pending_tool_seq_idx += 1
                    if matched_rec is not None:
                        _apply_result_to_tool_event(
                            matched_rec, ev, healthy_optimizers=healthy_optimizers, rtk_dir=rtk_dir
                        )
                        _upsert_tool_event(conn, matched_rec)
                    else:
                        _pair_orphan_tool_result(
                            conn,
                            conversation_id,
                            step_index,
                            ev,
                            healthy_optimizers=healthy_optimizers,
                            rtk_dir=rtk_dir,
                        )

                if saw_test_cmd or _TEST_CMD_RE.search(content_str):
                    if ev.get("is_error") or _FAIL_TEXT_RE.search(content_str):
                        test_outcomes.append(("fail", had_edit_since_test))
                        if ev.get("is_error") or ev.get("error"):
                            tdd_red_errors += 1
                    elif _PASS_TEXT_RE.search(content_str):
                        test_outcomes.append(("pass", had_edit_since_test))
                    had_edit_since_test = False
                    saw_test_cmd = False

            if ev_type == "PLANNER_RESPONSE":
                inference_calls += 1
                model_id = str(ev.get("model") or last_model_id)
                inp = int(ev.get("input_tokens") or 0)
                cache_r = int(ev.get("cache_read_tokens") or 0)
                out = int(ev.get("output_tokens") or 0)
                ctx = inp + cache_r

                # Price each step by its own exact model (prevents cross-model mispricing)
                step_spec = pricing.resolve_model(model_id, matrix)
                step_usd = pricing.compute_cost_usd(step_spec, inp, cache_r, out)
                step_cf = counterfactual.compute_savings(
                    step_usd, inp, cache_r, out, baseline_model_id, matrix
                )
                seg_usd += step_usd
                seg_savings += float(step_cf["savings_usd"])
                if model_id:
                    model_usd[model_id] = model_usd.get(model_id, 0.0) + step_usd
                    model_calls[model_id] = model_calls.get(model_id, 0) + 1

                cache_miss = 0
                if prev_model and model_id and model_id != prev_model:
                    # Dual-KV-cache aware (Orchestrator): returning to a warm model with cache_read > 0 is NOT a cache miss
                    if model_id in seen_models_seg and cache_r > 0:
                        cache_miss = 0
                    elif cache_r == 0 and inp >= 5_000:
                        cache_miss = 1
                        cache_miss_events += 1
                elif prev_model == model_id and last_ctx_by_model.get(model_id, 0) > 0 and ctx < int(last_ctx_by_model[model_id] * 0.6):
                    cache_miss = 1
                    cache_miss_events += 1
                    compaction_count += 1
                elif not prev_model and prev_context > 0 and ctx < int(prev_context * 0.6):
                    cache_miss = 1
                    cache_miss_events += 1
                    compaction_count += 1
                if model_id:
                    seen_models_seg.add(model_id)
                    if ctx > 0:
                        last_ctx_by_model[model_id] = ctx

                if context_before == 0 and ctx > 0:
                    context_before = ctx
                if ctx > 0:
                    context_after = ctx
                if ctx > peak_context_tokens:
                    peak_context_tokens = ctx

                total_input += inp
                total_cache_read += cache_r
                total_output += out

                raw_tcs = ev.get("tool_calls")
                first_tool: str | None = None
                first_non_meta_tool: str | None = None
                step_tool_names: list[str] = []
                pending_tool_events = {}
                pending_tool_seq_idx = 0
                if isinstance(raw_tcs, list):
                    for call_idx, tc in enumerate(raw_tcs):
                        if isinstance(tc, dict):
                            raw_tname = str(tc.get("name") or "unknown")
                            mcp_srv, canonical_tname, unwrapped_args = unwrap_tool_call(tc)
                            bare_tname = bare_tool_name(canonical_tname)
                            step_tool_names.append(canonical_tname)
                            if first_tool is None:
                                first_tool = canonical_tname
                            if first_non_meta_tool is None and bare_tname not in ("update_steps", "update_focus"):
                                first_non_meta_tool = canonical_tname
                            tool_calls_count += 1
                            tool_counts[canonical_tname] = tool_counts.get(canonical_tname, 0) + 1
                            tc_json = json.dumps(tc)
                            tool_bytes[canonical_tname] = tool_bytes.get(canonical_tname, 0) + len(tc_json)
                            if has_tool_events:
                                te_rec = _initial_tool_event_record(
                                    conversation_id=conversation_id,
                                    task_seq=task_seq,
                                    step_index=step_index,
                                    call_index=call_idx,
                                    ts=ev_ts,
                                    account_id=account_id,
                                    project_name=project_name or "",
                                    model_id=model_id,
                                    raw_tool_name=raw_tname,
                                    canonical_tool=canonical_tname,
                                    mcp_server=mcp_srv,
                                    unwrapped_args=unwrapped_args,
                                )
                                _upsert_tool_event(conn, te_rec)
                                pending_tool_events[call_idx] = te_rec
                            if bare_tname in _EDIT_TOOLS:
                                had_edit_since_test = True
                                fpath = _extract_tool_target_path(tc, unwrapped_args=unwrapped_args)
                                if fpath:
                                    rel_path = to_repo_relative_path(fpath, project_name=project_name or "")
                                    if rel_path:
                                        file_edit_counts[rel_path] = file_edit_counts.get(rel_path, 0) + 1
                            if bare_tname in _OPS_TOOLS:
                                if _TEST_CMD_RE.search(tc_json):
                                    saw_test_cmd = True
                                if _COMMIT_CMD_RE.search(tc_json):
                                    committed = True
                            if bare_tname == "update_steps":
                                parsed_steps = _parse_update_steps_args(tc)
                                if parsed_steps:
                                    seg_checklist_updates.append((parsed_steps, ev_ts))
                                    act_id_now, _ = _upsert_checklist_steps(
                                        conn, conversation_id, early_root_seq, parsed_steps, ev_ts
                                    )
                                    if act_id_now is not None:
                                        live_checklist_step_id = act_id_now

                stored_tool = first_non_meta_tool or first_tool
                ev_ts_parsed = _parse_iso_ts(ev_ts)
                step_latency_ms = 0.0
                if last_planner_ts is not None and ev_ts_parsed is not None:
                    delta_ms = (ev_ts_parsed - last_planner_ts) * 1000.0
                    step_latency_ms = round(max(0.0, min(600_000.0, delta_ms)), 1)
                conn.execute(
                    """
                    INSERT INTO steps_rollup(
                        conversation_id, task_seq, step_index, ts, model_id,
                        input_tokens, cache_read_tokens, output_tokens, context_tokens,
                        cache_miss, tool_name, tool_error, latency_ms,
                        step_usd, pool, account_id, checklist_step_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?)
                    """,
                    (
                        conversation_id,
                        task_seq,
                        step_index,
                        ev_ts,
                        model_id,
                        inp,
                        cache_r,
                        out,
                        ctx,
                        cache_miss,
                        stored_tool,
                        step_latency_ms,
                        round(step_usd, 6),
                        step_spec.pool,
                        account_id,
                        live_checklist_step_id,
                    ),
                )
                last_planner_step_index = step_index
                if ev_ts_parsed is not None:
                    last_planner_ts = ev_ts_parsed
                seg_step_records.append(
                    {
                        "model_id": model_id,
                        "input_tokens": inp,
                        "cache_read_tokens": cache_r,
                        "output_tokens": out,
                        "step_usd": round(step_usd, 6),
                        "tool_names": step_tool_names,
                    }
                )
                prev_model = model_id
                prev_context = ctx
                last_model_id = model_id

        # Skip empty intermediate USER_INPUT-only turns (e.g. cancelled prompt before next USER_INPUT)
        if not is_last_seg and inference_calls == 0 and tool_calls_count == 0:
            if timestamps:
                prev_step_ts = timestamps[-1]
            continue

        # Subagent discovery & deduplicated rollup
        subagent_refs = extract_subagent_refs(seg_events)
        subagent_count = len(subagent_refs)
        subagent_usd = 0.0
        for child_conv_id, child_path_str in subagent_refs:
            conn.execute(
                """
                INSERT INTO sessions(
                    conversation_id, is_subagent, parent_conversation_id, account_id,
                    project_name, compaction_count, peak_context_tokens, transcript_offset, last_active_at
                ) VALUES (?, 1, ?, ?, ?, 0, 0, 0, ?)
                ON CONFLICT(conversation_id) DO UPDATE SET
                    is_subagent = 1,
                    parent_conversation_id = excluded.parent_conversation_id
                """,
                (child_conv_id, conversation_id, account_id, project_name, now),
            )
            if child_path_str:
                subagent_usd += _compute_transcript_usd(Path(child_path_str), matrix)

        subagent_usd = round(subagent_usd, 6)

        dominant_model_id = (
            max(model_usd.items(), key=lambda kv: (kv[1], model_calls.get(kv[0], 0)))[0]
            if model_usd
            else last_model_id
        )
        spec = pricing.resolve_model(dominant_model_id, matrix)
        usd_equiv = round(seg_usd, 6)
        savings_usd = round(seg_savings, 6)

        denom = total_input + total_cache_read
        cache_hit_ratio = round(total_cache_read / denom, 4) if denom > 0 else 0.0
        inf_to_tool = (
            round(inference_calls / tool_calls_count, 4) if tool_calls_count > 0 else 0.0
        )

        existing_task = conn.execute(
            "SELECT task_archetype, tool_error_count, tier, extra_json, usd_equivalent, "
            "subagent_usd_equivalent, top_heavy_tools_json, "
            "prompt_preview, root_task_seq, checklist_step_id, checklist_step_title FROM tasks "
            "WHERE conversation_id = ? AND task_seq = ?",
            (conversation_id, task_seq),
        ).fetchone()
        existing_has_prompt = bool(
            existing_task is not None and str(existing_task["prompt_preview"] or "").strip()
        )
        if existing_task is not None and int(existing_task["root_task_seq"] or 0) > 0:
            root_task_seq = int(existing_task["root_task_seq"])
        else:
            root_task_seq = _resolve_root_task_seq(
                conn,
                conversation_id,
                task_seq,
                has_own_prompt=bool(seg_prompt_preview) or existing_has_prompt,
            )

        seg_checklist_step_id: int | None = (
            int(existing_task["checklist_step_id"])
            if existing_task is not None and existing_task["checklist_step_id"] is not None
            else None
        )
        seg_checklist_step_title = (
            str(existing_task["checklist_step_title"] or "")
            if existing_task is not None
            else ""
        )
        for steps_list, upd_ts in seg_checklist_updates:
            act_id, act_title = _upsert_checklist_steps(
                conn, conversation_id, root_task_seq, steps_list, upd_ts
            )
            if act_id is not None:
                seg_checklist_step_id = act_id
                seg_checklist_step_title = act_title
        if seg_checklist_step_id is None:
            seg_checklist_step_id, seg_checklist_step_title = _lookup_active_checklist_step(
                conn, conversation_id, root_task_seq
            )
        existing_extra: dict[str, object] = {}
        if existing_task is not None and existing_task["extra_json"]:
            try:
                parsed_ex = json.loads(str(existing_task["extra_json"]))
                if isinstance(parsed_ex, dict):
                    existing_extra = parsed_ex
            except json.JSONDecodeError:
                existing_extra = {}

        cum_usd = usd_equiv + (
            float(existing_task["usd_equivalent"]) if existing_task is not None else 0.0
        )
        cum_subagent_usd = subagent_usd + (
            float(existing_task["subagent_usd_equivalent"]) if existing_task is not None else 0.0
        )
        q_deltas = quota.estimate_task_quota_deltas(
            conn, account_id, spec.pool, cum_usd + cum_subagent_usd, model_id=dominant_model_id
        )
        # Derive TDD-aware exec_outcome & non_tdd_tool_errors
        non_tdd_tool_errors = tool_error_count
        if test_outcomes:
            last_outcome = test_outcomes[-1][0]
            if last_outcome == "fail":
                exec_outcome = "fail"
            else:
                saw_fail_then_edit = False
                had_fail = False
                for out_val, edited_before in test_outcomes:
                    if out_val == "fail":
                        had_fail = True
                    elif out_val == "pass" and had_fail and edited_before:
                        saw_fail_then_edit = True
                if saw_fail_then_edit:
                    exec_outcome = "tdd_pass"
                    non_tdd_tool_errors = max(0, tool_error_count - tdd_red_errors)
                else:
                    exec_outcome = "pass"

        # Merge edited_files_json (capped at 20 files)
        merged_edited_files: dict[str, int] = {}
        if existing_task is not None and "edited_files_json" in existing_task.keys():
            try:
                prev_ef = json.loads(str(existing_task["edited_files_json"] or "{}"))
                if isinstance(prev_ef, dict):
                    for k, v in prev_ef.items():
                        merged_edited_files[str(k)] = int(v or 0)
            except (json.JSONDecodeError, TypeError, ValueError):
                pass
        for k, v in file_edit_counts.items():
            merged_edited_files[k] = merged_edited_files.get(k, 0) + v
        if len(merged_edited_files) > 20:
            merged_edited_files = dict(
                sorted(merged_edited_files.items(), key=lambda kv: kv[1], reverse=True)[:20]
            )

        file_thrash = max(
            int(existing_extra.get("file_thrash") or 0),
            max(merged_edited_files.values(), default=0),
        )
        final_exec_outcome = (
            exec_outcome
            if exec_outcome != "unknown"
            else str(existing_extra.get("exec_outcome") or "unknown")
        )
        final_committed = bool(existing_extra.get("committed")) or committed
        if final_committed and final_exec_outcome == "unknown":
            final_exec_outcome = "pass"
        cum_non_tdd_errors = non_tdd_tool_errors + int(existing_extra.get("non_tdd_tool_errors") or 0)

        merged_tools = _merge_step_tools(
            conn, conversation_id, task_seq, tool_counts, before_step_id=pre_delta_max_step_id
        )

        # Load prior persisted steps for this task so multi-delta orchestration detection sees full history
        all_step_records: list[dict[str, object]] = []
        if pre_delta_max_step_id > 0:
            prior_step_rows = conn.execute(
                """
                SELECT model_id, input_tokens, cache_read_tokens, output_tokens, step_usd, tool_name
                FROM steps_rollup
                WHERE conversation_id = ? AND task_seq = ? AND id <= ?
                ORDER BY id ASC
                """,
                (conversation_id, task_seq, pre_delta_max_step_id),
            ).fetchall()
            for pr in prior_step_rows:
                all_step_records.append(
                    {
                        "model_id": str(pr["model_id"] or ""),
                        "input_tokens": int(pr["input_tokens"] or 0),
                        "cache_read_tokens": int(pr["cache_read_tokens"] or 0),
                        "output_tokens": int(pr["output_tokens"] or 0),
                        "step_usd": float(pr["step_usd"] or 0.0),
                        "tool_names": [str(pr["tool_name"])] if pr["tool_name"] else [],
                    }
                )
        all_step_records.extend(seg_step_records)

        # Classify execution mode (single | orchestrator | swarm | workflow | teamwork) & cost decomposition
        orch_info = orchestration.classify_execution_from_steps(
            all_step_records,
            merged_tools,
            matrix=matrix,
            system_hints="\n".join(seg_system_hints),
            prompt_preview=seg_prompt_preview
            or (str(existing_task["prompt_preview"] or "") if existing_task is not None else ""),
        )
        seg_exec_mode = str(orch_info.get("execution_mode") or "single")
        seg_orch_profile = str(orch_info.get("orchestrator_profile") or "")
        if seg_exec_mode == "swarm" and orch_info.get("swarm_parent_conversation_id"):
            sw_parent = str(orch_info["swarm_parent_conversation_id"])
            if sw_parent and sw_parent != conversation_id:
                conn.execute(
                    """
                    UPDATE sessions
                    SET is_subagent = 1,
                        parent_conversation_id = COALESCE(NULLIF(parent_conversation_id, ''), ?)
                    WHERE conversation_id = ?
                    """,
                    (sw_parent, conversation_id),
                )

        merged_extra: dict[str, object] = {
            **existing_extra,
            "quota_pct_weekly_delta": q_deltas["pct_weekly"],
            "tasks_per_5h_cycle": q_deltas["tasks_per_5h_cycle"],
            "exec_outcome": final_exec_outcome,
            "file_thrash": file_thrash,
            "committed": final_committed,
            "pool": spec.pool,
            "adjustments_checked": True,
        }
        if seg_adjustments or existing_extra.get("adjustments"):
            merged_extra["adjustments"] = merge_adjustments(
                existing_extra.get("adjustments"), seg_adjustments
            )
        if seg_exec_mode != "single":
            merged_extra["orchestration"] = orch_info
        cum_tool_errors = tool_error_count + (
            int(existing_task["tool_error_count"]) if existing_task is not None else 0
        )
        effective_prompt_for_cat = seg_prompt_preview or (
            str(existing_task["prompt_preview"] or "") if existing_task is not None else ""
        )
        effective_checklist_title = seg_checklist_step_title or (
            str(existing_task["checklist_step_title"] or "") if existing_task is not None else ""
        )
        archetype = classify_archetype(
            merged_tools,
            cum_tool_errors,
            prompt_preview=effective_prompt_for_cat,
            checklist_step_title=effective_checklist_title,
        )
        if (
            archetype == "chat"
            and existing_task is not None
            and str(existing_task["task_archetype"] or "chat") != "chat"
        ):
            archetype = str(existing_task["task_archetype"])
        task_category = taxonomy.classify_task_category(
            root_prompt=effective_prompt_for_cat,
            archetypes=[archetype],
        )

        # Detect implicit rework/correction without storing prompt text:
        # 1) Upward tier escalation mid-task after tool errors
        user_correction_flag = 0
        if existing_task is not None and cum_tool_errors > 0:
            prev_rank = _TIER_RANK.get(str(existing_task["tier"] or ""), 0)
            curr_rank = _TIER_RANK.get(spec.tier, 0)
            if prev_rank > 0 and curr_rank > prev_rank:
                user_correction_flag = 1

        merged_tool_bytes: dict[str, int] = dict(tool_bytes)
        if existing_task is not None and existing_task["top_heavy_tools_json"]:
            try:
                prev_heavy = json.loads(str(existing_task["top_heavy_tools_json"]))
                if isinstance(prev_heavy, list):
                    for item in prev_heavy:
                        if isinstance(item, dict) and item.get("tool"):
                            t_k = str(item["tool"])
                            merged_tool_bytes[t_k] = merged_tool_bytes.get(t_k, 0) + int(item.get("bytes") or 0)
            except (json.JSONDecodeError, TypeError, ValueError):
                pass
        top_heavy = sorted(
            [{"tool": k, "bytes": v} for k, v in merged_tool_bytes.items()],
            key=lambda x: int(x["bytes"]),
            reverse=True,
        )[:5]

        started_at = timestamps[0] if timestamps else now
        ended_at = (timestamps[-1] if timestamps else now) if seg_finalize else None

        # 2) Cross-turn backtrack, real-failure tier escalation, and unbiased semantic correction
        file_backtrack = bool(existing_extra.get("file_backtrack", False))
        if existing_task is None and task_seq > 1:
            prev_task_row = conn.execute(
                "SELECT id, ended_at, tier, tool_error_count, extra_json, edited_files_json FROM tasks "
                "WHERE conversation_id = ? AND task_seq = ?",
                (conversation_id, task_seq - 1),
            ).fetchone()
            if prev_task_row is not None:
                prev_extra: dict[str, object] = {}
                try:
                    parsed_pe = json.loads(str(prev_task_row["extra_json"] or "{}"))
                    if isinstance(parsed_pe, dict):
                        prev_extra = parsed_pe
                except (json.JSONDecodeError, TypeError, ValueError):
                    pass

                t_prev_end = _parse_iso_ts(str(prev_task_row["ended_at"])) if prev_task_row["ended_at"] else None
                t_curr_start = _parse_iso_ts(started_at)
                elapsed_since_prev = (
                    (t_curr_start - t_prev_end)
                    if (t_prev_end is not None and t_curr_start is not None)
                    else None
                )

                # File backtrack: previous task uncommitted, <= 5min, overlapping edited file + error/fail
                if (
                    not bool(prev_extra.get("committed", False))
                    and elapsed_since_prev is not None
                    and 0.0 <= elapsed_since_prev <= 300.0
                    and merged_edited_files
                    and (cum_non_tdd_errors > 0 or final_exec_outcome == "fail")
                ):
                    try:
                        prev_files = json.loads(str(prev_task_row["edited_files_json"] or "{}"))
                        if isinstance(prev_files, dict) and (set(prev_files.keys()) & set(merged_edited_files.keys())):
                            file_backtrack = True
                    except (json.JSONDecodeError, TypeError, ValueError):
                        pass

                prev_non_tdd_err = int(
                    prev_extra.get("non_tdd_tool_errors", prev_task_row["tool_error_count"] or 0) or 0
                )
                prev_had_real_failure = (
                    str(prev_extra.get("exec_outcome") or "") == "fail"
                    or prev_non_tdd_err > 0
                    or int(prev_extra.get("file_thrash") or 0) >= 3
                    or bool(prev_extra.get("file_backtrack", False))
                )
                prev_rank = _TIER_RANK.get(str(prev_task_row["tier"] or ""), 0)
                curr_rank = _TIER_RANK.get(spec.tier, 0)
                escalated = prev_rank > 0 and curr_rank > prev_rank
                quick_followup = (
                    elapsed_since_prev is not None and 0.0 <= elapsed_since_prev <= _QUICK_CORRECTION_SEC
                )
                if (escalated and prev_had_real_failure) or (quick_followup and prev_non_tdd_err > 0):
                    conn.execute(
                        "UPDATE tasks SET user_correction_flag = 1 WHERE id = ?",
                        (int(prev_task_row["id"]),),
                    )
                if detect_semantic_correction(seg_prompt_preview):
                    conn.execute(
                        "UPDATE tasks SET semantic_correction_flag = 1 WHERE id = ?",
                        (int(prev_task_row["id"]),),
                    )

        merged_extra["non_tdd_tool_errors"] = cum_non_tdd_errors
        merged_extra["file_backtrack"] = file_backtrack

        duration_sec = _compute_active_duration_sec(
            timestamps,
            prev_ts=prev_step_ts if existing_task is not None else None,
        )
        ctx_delta = context_after - context_before
        ctx_growth = round(ctx_delta / inference_calls, 2) if inference_calls > 0 else 0.0

        # Upsert task row (never storing raw prompt/code)
        conn.execute(
            """
            INSERT INTO tasks(
                conversation_id, task_seq, account_id, started_at, ended_at, duration_sec,
                model_id, model_family, effort, tier,
                input_tokens, cache_read_tokens, output_tokens,
                cache_hit_ratio, cache_miss_events,
                context_before_tokens, context_after_tokens, context_delta_tokens,
                task_archetype, inference_calls, tool_calls, tool_error_count,
                inference_to_tool_ratio, usd_equivalent, quota_pct_delta, quota_source,
                compaction_epoch,
                context_growth_per_turn, subagent_count, subagent_usd_equivalent,
                user_correction_flag,
                edited_files_json,
                top_heavy_tools_json, baseline_model_id, savings_usd_vs_baseline,
                project_name, prompt_preview, root_task_seq,
                checklist_step_id, checklist_step_title, task_category,
                execution_mode, orchestrator_profile,
                model_matrix_version, extra_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(conversation_id, task_seq) DO UPDATE SET
                ended_at = COALESCE(excluded.ended_at, tasks.ended_at),
                duration_sec = ROUND(tasks.duration_sec + excluded.duration_sec, 2),
                model_id = CASE WHEN excluded.model_id != '' THEN excluded.model_id ELSE tasks.model_id END,
                model_family = excluded.model_family,
                effort = excluded.effort,
                tier = excluded.tier,
                input_tokens = tasks.input_tokens + excluded.input_tokens,
                cache_read_tokens = tasks.cache_read_tokens + excluded.cache_read_tokens,
                output_tokens = tasks.output_tokens + excluded.output_tokens,
                cache_hit_ratio = CASE
                    WHEN (tasks.input_tokens + excluded.input_tokens + tasks.cache_read_tokens + excluded.cache_read_tokens) > 0
                    THEN ROUND(
                        CAST(tasks.cache_read_tokens + excluded.cache_read_tokens AS REAL)
                        / (tasks.input_tokens + excluded.input_tokens + tasks.cache_read_tokens + excluded.cache_read_tokens),
                        4
                    )
                    ELSE tasks.cache_hit_ratio
                END,
                cache_miss_events = tasks.cache_miss_events + excluded.cache_miss_events,
                context_after_tokens = CASE WHEN excluded.context_after_tokens > 0 THEN excluded.context_after_tokens ELSE tasks.context_after_tokens END,
                context_delta_tokens = tasks.context_delta_tokens + excluded.context_delta_tokens,
                task_archetype = CASE
                    WHEN excluded.task_archetype != 'chat' THEN excluded.task_archetype
                    ELSE tasks.task_archetype
                END,
                task_category = CASE
                    WHEN excluded.task_category != '' THEN excluded.task_category
                    ELSE tasks.task_category
                END,
                inference_calls = tasks.inference_calls + excluded.inference_calls,
                tool_calls = tasks.tool_calls + excluded.tool_calls,
                tool_error_count = tasks.tool_error_count + excluded.tool_error_count,
                inference_to_tool_ratio = CASE
                    WHEN (tasks.tool_calls + excluded.tool_calls) > 0
                    THEN ROUND(
                        CAST(tasks.inference_calls + excluded.inference_calls AS REAL)
                        / (tasks.tool_calls + excluded.tool_calls),
                        4
                    )
                    ELSE 0.0
                END,
                usd_equivalent = ROUND(tasks.usd_equivalent + excluded.usd_equivalent, 6),
                quota_pct_delta = excluded.quota_pct_delta,
                quota_source = excluded.quota_source,
                compaction_epoch = excluded.compaction_epoch,
                context_growth_per_turn = CASE
                    WHEN (tasks.inference_calls + excluded.inference_calls) > 0
                    THEN ROUND(
                        CAST(
                            (CASE WHEN excluded.context_after_tokens > 0 THEN excluded.context_after_tokens ELSE tasks.context_after_tokens END)
                            - tasks.context_before_tokens
                            AS REAL
                        ) / (tasks.inference_calls + excluded.inference_calls),
                        2
                    )
                    ELSE tasks.context_growth_per_turn
                END,
                subagent_count = tasks.subagent_count + excluded.subagent_count,
                subagent_usd_equivalent = ROUND(tasks.subagent_usd_equivalent + excluded.subagent_usd_equivalent, 6),
                user_correction_flag = MAX(tasks.user_correction_flag, excluded.user_correction_flag),
                edited_files_json = CASE
                    WHEN excluded.edited_files_json != '{}' THEN excluded.edited_files_json
                    ELSE tasks.edited_files_json
                END,
                top_heavy_tools_json = CASE
                    WHEN excluded.top_heavy_tools_json != '[]' THEN excluded.top_heavy_tools_json
                    ELSE tasks.top_heavy_tools_json
                END,
                savings_usd_vs_baseline = ROUND(tasks.savings_usd_vs_baseline + excluded.savings_usd_vs_baseline, 6),
                prompt_preview = CASE
                    WHEN excluded.prompt_preview != '' THEN excluded.prompt_preview
                    ELSE tasks.prompt_preview
                END,
                root_task_seq = CASE
                    WHEN tasks.root_task_seq > 0 THEN tasks.root_task_seq
                    ELSE excluded.root_task_seq
                END,
                checklist_step_id = COALESCE(excluded.checklist_step_id, tasks.checklist_step_id),
                checklist_step_title = CASE
                    WHEN excluded.checklist_step_title != '' THEN excluded.checklist_step_title
                    ELSE tasks.checklist_step_title
                END,
                execution_mode = CASE
                    WHEN excluded.execution_mode != 'single' THEN excluded.execution_mode
                    ELSE tasks.execution_mode
                END,
                orchestrator_profile = CASE
                    WHEN excluded.orchestrator_profile != '' THEN excluded.orchestrator_profile
                    ELSE tasks.orchestrator_profile
                END,
                extra_json = excluded.extra_json
            """,
            (
                conversation_id,
                task_seq,
                account_id,
                started_at,
                ended_at,
                duration_sec,
                spec.model_id,
                spec.model_family,
                spec.effort,
                spec.tier,
                total_input,
                total_cache_read,
                total_output,
                cache_hit_ratio,
                cache_miss_events,
                context_before,
                context_after,
                ctx_delta,
                archetype,
                inference_calls,
                tool_calls_count,
                tool_error_count,
                inf_to_tool,
                usd_equiv,
                float(q_deltas["pct_5h"]),
                str(q_deltas["source"]),
                compaction_count,
                ctx_growth,
                subagent_count,
                subagent_usd,
                user_correction_flag,
                json.dumps(merged_edited_files),
                json.dumps(top_heavy),
                baseline_model_id,
                savings_usd,
                project_name,
                seg_prompt_preview,
                root_task_seq,
                seg_checklist_step_id,
                seg_checklist_step_title,
                task_category,
                seg_exec_mode,
                seg_orch_profile,
                str(matrix.get("last_verified") or ""),
                json.dumps(merged_extra),
            ),
        )

        if timestamps:
            prev_step_ts = timestamps[-1]

        last_summary = _build_task_summary_from_db(
            conn=conn,
            conversation_id=conversation_id,
            task_seq=task_seq,
            is_subagent=is_subagent,
            events_ingested=total_events_ingested,
            new_offset=new_offset,
            matrix=matrix,
            fallback_model=spec.model_id,
            fallback_ctx=context_after,
        )

        if seg_finalize:
            task_seq += 1
            open_task_has_steps = False
        elif inference_calls > 0:
            open_task_has_steps = True

    if finalize_task and is_subagent == 1 and parent_conv_id:
        _refresh_parent_subagent_spend(conn, parent_conv_id)

    conn.execute(
        """
        UPDATE sessions
        SET transcript_offset = ?, compaction_count = ?, peak_context_tokens = ?, last_active_at = ?
        WHERE conversation_id = ?
        """,
        (new_offset, compaction_count, peak_context_tokens, now, conversation_id),
    )
    conn.commit()

    return last_summary or {
        "conversation_id": conversation_id,
        "task_seq": task_seq,
        "is_subagent": is_subagent,
        "events_ingested": total_events_ingested,
        "new_offset": new_offset,
        "model_id": prev_model,
        "tier": pricing.resolve_model(prev_model, matrix).tier,
        "task_archetype": "chat",
        "context_after_tokens": prev_context,
        "cache_miss_events": 0,
        "tool_error_count": 0,
        "usd_equivalent": 0.0,
        "savings_usd_vs_baseline": 0.0,
        "subagent_count": 0,
        "subagent_usd_equivalent": 0.0,
    }


def reconcile_from_transcripts(
    db_path: Path,
    brain_dir: Path,
    matrix: dict[str, object],
    baseline_model_id: str = "gemini-4-neon-high",
    create_backup: bool = True,
) -> dict[str, object]:
    """Safely rebuild tasks and steps_rollup from transcript.jsonl using per-turn/per-step accounting.

    Preserves accounts, account_events, quota_snapshots, model_catalog, and monthly_rollups.
    """
    from core import bandit, db as core_db

    backup_path: Path | None = None
    if create_backup and db_path.exists():
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        backup_path = db_path.with_name(f"{db_path.name}.bak-{stamp}")
        src = core_db.connect(db_path)
        dst = sqlite3.connect(str(backup_path))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()

    conn = core_db.connect(db_path)
    try:
        sess_rows = conn.execute(
            "SELECT conversation_id, account_id, project_name, last_active_at FROM sessions"
        ).fetchall()
        saved_sessions = [
            (
                str(r["conversation_id"]),
                str(r["account_id"] or "acc-1"),
                str(r["project_name"] or ""),
                str(r["last_active_at"] or _utc_now_iso()),
            )
            for r in sess_rows
        ]

        conn.execute("DELETE FROM steps_rollup")
        conn.execute("DELETE FROM tasks")
        conn.execute(
            "UPDATE sessions SET transcript_offset = 0, compaction_count = 0, "
            "peak_context_tokens = 0, is_subagent = 0, parent_conversation_id = NULL"
        )
        conn.commit()

        replayed = 0
        missing = 0
        for conv_id, acc_id, proj_name, orig_last_active in saved_sessions:
            tr_path = brain_dir / conv_id / ".system_generated" / "logs" / "transcript.jsonl"
            if not tr_path.is_file():
                missing += 1
                continue
            ingest_delta(
                conn=conn,
                conversation_id=conv_id,
                transcript_path=tr_path,
                matrix=matrix,
                baseline_model_id=baseline_model_id,
                account_id=acc_id,
                project_name=proj_name,
                finalize_task=True,
            )
            conn.execute(
                "UPDATE sessions SET last_active_at = ? WHERE conversation_id = ?",
                (orig_last_active, conv_id),
            )
            replayed += 1
        conn.commit()

        core_db.backfill_task_quota(conn, matrix)
        bandit_arms = bandit.update_bandit_state(conn, matrix)
        tasks_total = int(
            conn.execute(
                "SELECT COUNT(*) AS c FROM tasks t LEFT JOIN sessions s "
                "ON s.conversation_id = t.conversation_id WHERE COALESCE(s.is_subagent, 0) = 0"
            ).fetchone()["c"]
        )
        return {
            "backup_path": str(backup_path) if backup_path else None,
            "sessions_replayed": replayed,
            "sessions_missing_transcript": missing,
            "tasks_total": tasks_total,
            "bandit_arms": bandit_arms,
        }
    finally:
        conn.close()


def sync_subagent_links(
    conn: sqlite3.Connection,
    brain_dir: Path,
) -> dict[str, int]:
    """Lightweight backfill that links existing subagent sessions to their parent conversations."""
    rows = conn.execute(
        "SELECT conversation_id, account_id, project_name, is_subagent, parent_conversation_id FROM sessions"
    ).fetchall()
    linked = 0
    for r in rows:
        conv_id = str(r["conversation_id"])
        tr_path = brain_dir / conv_id / ".system_generated" / "logs" / "transcript.jsonl"
        if not tr_path.is_file():
            continue
        # 1) Check if this session itself is a subagent (inspect first 3 lines only)
        if int(r["is_subagent"] or 0) == 0 or not r["parent_conversation_id"]:
            head_events: list[dict[str, object]] = []
            try:
                with tr_path.open("r", encoding="utf-8", errors="ignore") as fh:
                    for _ in range(3):
                        line = fh.readline()
                        if not line:
                            break
                        try:
                            obj = json.loads(line)
                            if isinstance(obj, dict):
                                head_events.append(obj)
                        except json.JSONDecodeError:
                            continue
            except OSError:
                pass
            parent_id = detect_parent_from_events(head_events)
            if parent_id and parent_id != conv_id:
                conn.execute(
                    "UPDATE sessions SET is_subagent = 1, parent_conversation_id = ? WHERE conversation_id = ?",
                    (parent_id, conv_id),
                )
                linked += 1
                continue

        # 2) Scan parent transcript for "Created the following subagent" references
        try:
            text = tr_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if "Created the following subagent" not in text:
            continue
        now = _utc_now_iso()
        for line in text.splitlines():
            if "Created the following subagent" not in line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(ev, dict):
                continue
            for child_id, _ in extract_subagent_refs([ev]):
                if child_id == conv_id:
                    continue
                conn.execute(
                    """
                    INSERT INTO sessions(
                        conversation_id, is_subagent, parent_conversation_id, account_id,
                        project_name, compaction_count, peak_context_tokens, transcript_offset, last_active_at
                    ) VALUES (?, 1, ?, ?, ?, 0, 0, 0, ?)
                    ON CONFLICT(conversation_id) DO UPDATE SET
                        is_subagent = 1,
                        parent_conversation_id = excluded.parent_conversation_id
                    """,
                    (
                        child_id,
                        conv_id,
                        str(r["account_id"] or "acc-1"),
                        str(r["project_name"] or ""),
                        now,
                    ),
                )
                linked += 1
    conn.commit()
    return {"linked_subagents": linked}


def backfill_prompt_previews(
    conn: sqlite3.Connection,
    brain_dir: Path | None = None,
) -> dict[str, int]:
    """Backfill sanitized prompt_preview for existing tasks from local transcript.jsonl files."""
    if brain_dir is None:
        brain_dir = Path.home() / ".gemini" / "antigravity" / "brain"
    if not brain_dir.exists():
        return {"updated_tasks": 0}

    conv_rows = conn.execute(
        """
        SELECT DISTINCT t.conversation_id
        FROM tasks t
        LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
        WHERE COALESCE(s.is_subagent, 0) = 0
          AND COALESCE(t.prompt_preview, '') = ''
        """
    ).fetchall()

    updated = 0
    for cr in conv_rows:
        cid = str(cr["conversation_id"])
        tr_path = brain_dir / cid / ".system_generated" / "logs" / "transcript.jsonl"
        if not tr_path.exists():
            continue
        events, _ = read_new_events(tr_path, 0)
        if not events:
            continue
        segments = _split_into_turn_segments(events)
        # Collect (started_ts_epoch, prompt_preview) for non-empty segments with USER_INPUT
        seg_prompts: list[tuple[float | None, str]] = []
        for seg in segments:
            prompt = ""
            seg_ts: float | None = None
            has_activity = False
            for ev in seg:
                et = str(ev.get("type") or "")
                if et == "USER_INPUT" and not prompt:
                    prompt = sanitize_prompt_preview(str(ev.get("content") or ""))
                    if seg_ts is None:
                        seg_ts = _parse_iso_ts(str(ev.get("created_at") or ""))
                elif et == "PLANNER_RESPONSE":
                    has_activity = True
                    if seg_ts is None:
                        seg_ts = _parse_iso_ts(str(ev.get("created_at") or ""))
            if prompt and has_activity:
                seg_prompts.append((seg_ts, prompt))

        if not seg_prompts:
            continue

        task_rows = conn.execute(
            """
            SELECT id, task_seq, started_at
            FROM tasks
            WHERE conversation_id = ? AND COALESCE(prompt_preview, '') = ''
            ORDER BY task_seq ASC
            """,
            (cid,),
        ).fetchall()

        used_indices: set[int] = set()
        for tr in task_rows:
            t_ts = _parse_iso_ts(str(tr["started_at"] or ""))
            best_idx = -1
            if t_ts is not None:
                best_diff = 300.0  # within 5 min
                for idx, (s_ts, _) in enumerate(seg_prompts):
                    if idx in used_indices or s_ts is None:
                        continue
                    diff = abs(t_ts - s_ts)
                    if diff <= best_diff:
                        best_diff = diff
                        best_idx = idx
            if best_idx < 0:
                seq_idx = int(tr["task_seq"]) - 1
                if 0 <= seq_idx < len(seg_prompts) and seq_idx not in used_indices:
                    best_idx = seq_idx
            if best_idx >= 0:
                used_indices.add(best_idx)
                conn.execute(
                    "UPDATE tasks SET prompt_preview = ? WHERE id = ?",
                    (seg_prompts[best_idx][1], int(tr["id"])),
                )
                updated += 1

    conn.commit()
    return {"updated_tasks": updated}


def backfill_checklist_steps(
    conn: sqlite3.Connection,
    brain_dir: Path | None = None,
    force: bool = False,
) -> dict[str, int]:
    """Backfill root_task_seq, checklist_steps, and task checklist links from local transcripts."""
    if brain_dir is None:
        brain_dir = Path.home() / ".gemini" / "antigravity" / "brain"

    # 1) Ensure root_task_seq is populated for all tasks
    root_updated = 0
    zero_convs = conn.execute(
        "SELECT DISTINCT conversation_id FROM tasks WHERE COALESCE(root_task_seq, 0) = 0"
    ).fetchall()
    for cr in zero_convs:
        cid = str(cr["conversation_id"])
        trows = conn.execute(
            "SELECT id, task_seq, prompt_preview, root_task_seq FROM tasks "
            "WHERE conversation_id = ? ORDER BY task_seq ASC",
            (cid,),
        ).fetchall()
        cur_root = 0
        for tr in trows:
            tseq = int(tr["task_seq"])
            has_prompt = bool(str(tr["prompt_preview"] or "").strip())
            if has_prompt or cur_root <= 0:
                cur_root = tseq
            if int(tr["root_task_seq"] or 0) != cur_root:
                conn.execute(
                    "UPDATE tasks SET root_task_seq = ? WHERE id = ?",
                    (cur_root, int(tr["id"])),
                )
                root_updated += 1

    if not brain_dir.exists():
        conn.commit()
        return {"root_updated": root_updated, "steps_upserted": 0, "tasks_linked": 0}

    # 2) Extract update_steps from transcript.jsonl for conversations not yet scanned
    if force:
        conv_rows = conn.execute(
            """
            SELECT DISTINCT t.conversation_id
            FROM tasks t
            LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
            WHERE COALESCE(s.is_subagent, 0) = 0
            """
        ).fetchall()
    else:
        conv_rows = conn.execute(
            """
            SELECT DISTINCT t.conversation_id
            FROM tasks t
            LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
            WHERE COALESCE(s.is_subagent, 0) = 0
              AND NOT EXISTS (
                  SELECT 1 FROM checklist_steps cs
                  WHERE cs.conversation_id = t.conversation_id
              )
            """
        ).fetchall()

    steps_upserted = 0
    tasks_linked = 0
    for cr in conv_rows:
        cid = str(cr["conversation_id"])
        tr_path = brain_dir / cid / ".system_generated" / "logs" / "transcript.jsonl"
        if not tr_path.exists():
            continue
        try:
            raw_text = tr_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if "update_steps" not in raw_text:
            continue

        trows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT id, task_seq, root_task_seq, started_at, ended_at, checklist_step_id
                FROM tasks
                WHERE conversation_id = ?
                ORDER BY task_seq ASC
                """,
                (cid,),
            ).fetchall()
        ]
        if not trows:
            continue

        task_windows: list[tuple[int, int, int, float, float]] = []
        for tr in trows:
            t_start = _parse_iso_ts(str(tr.get("started_at") or "")) or 0.0
            t_end = _parse_iso_ts(str(tr.get("ended_at") or "")) or (t_start + 30.0)
            if t_end < t_start:
                t_end = t_start
            task_windows.append(
                (
                    int(tr["id"]),
                    int(tr["task_seq"]),
                    int(tr["root_task_seq"] or tr["task_seq"]),
                    t_start,
                    t_end,
                )
            )

        def _match_root_for_ts(ts_epoch: float) -> tuple[int, int]:
            # Returns (task_id, root_task_seq)
            for tid, _tseq, rseq, ts0, ts1 in task_windows:
                if (ts0 - 5.0) <= ts_epoch <= (ts1 + 5.0):
                    return tid, rseq
            best_tid, best_rseq, best_diff = task_windows[0][0], task_windows[0][2], float("inf")
            for tid, _tseq, rseq, ts0, ts1 in task_windows:
                mid = (ts0 + ts1) * 0.5
                diff = abs(ts_epoch - mid)
                if diff < best_diff:
                    best_diff = diff
                    best_tid, best_rseq = tid, rseq
            return best_tid, best_rseq

        # Timeline per root_task_seq: [(ts_epoch, step_id, step_title)]
        timeline_by_root: dict[int, list[tuple[float, int, str]]] = {}
        direct_task_step: dict[int, tuple[int, str]] = {}

        for line in raw_text.splitlines():
            if "update_steps" not in line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(ev, dict) or ev.get("type") != "PLANNER_RESPONSE":
                continue
            raw_tcs = ev.get("tool_calls")
            if not isinstance(raw_tcs, list):
                continue
            ev_ts_str = str(ev.get("created_at") or _utc_now_iso())
            ev_ts_epoch = _parse_iso_ts(ev_ts_str) or 0.0
            for tc in raw_tcs:
                if not isinstance(tc, dict) or str(tc.get("name") or "") != "update_steps":
                    continue
                parsed = _parse_update_steps_args(tc)
                if not parsed:
                    continue
                matched_tid, matched_rseq = _match_root_for_ts(ev_ts_epoch)
                act_id, act_title = _upsert_checklist_steps(
                    conn, cid, matched_rseq, parsed, ev_ts_str
                )
                steps_upserted += len(parsed)
                if act_id is not None:
                    timeline_by_root.setdefault(matched_rseq, []).append(
                        (ev_ts_epoch, act_id, act_title)
                    )
                    direct_task_step[matched_tid] = (act_id, act_title)

        for tid, _tseq, rseq, ts0, ts1 in task_windows:
            chosen = direct_task_step.get(tid)
            if chosen is None:
                tl = timeline_by_root.get(rseq)
                if tl:
                    # Pick most recent active checklist step at or before task end
                    for ev_e, sid, stitle in tl:
                        if ev_e <= ts1 + 5.0:
                            chosen = (sid, stitle)
                        else:
                            break
                    if chosen is None:
                        chosen = (tl[0][1], tl[0][2])
            if chosen is not None:
                conn.execute(
                    "UPDATE tasks SET checklist_step_id = ?, checklist_step_title = ? WHERE id = ?",
                    (chosen[0], chosen[1], tid),
                )
                tasks_linked += 1

    tax_stats = backfill_taxonomy_categories(conn, force=force)
    conn.commit()
    return {
        "root_updated": root_updated,
        "steps_upserted": steps_upserted,
        "tasks_linked": tasks_linked,
        "steps_categorized": tax_stats["steps_categorized"],
        "tasks_categorized": tax_stats["tasks_categorized"],
    }


def backfill_taxonomy_categories(
    conn: sqlite3.Connection,
    force: bool = False,
) -> dict[str, int]:
    """Populate step_category on checklist_steps and task_category on tasks."""
    steps_categorized = 0
    tasks_categorized = 0

    where_steps = "" if force else "WHERE COALESCE(step_category, '') = ''"
    step_rows = conn.execute(
        f"SELECT id, title FROM checklist_steps {where_steps}"
    ).fetchall()
    if step_rows:
        arch_by_step: dict[int, list[str]] = {}
        for r in conn.execute(
            "SELECT checklist_step_id, task_archetype FROM tasks WHERE checklist_step_id IS NOT NULL"
        ).fetchall():
            sid = int(r["checklist_step_id"])
            arch_by_step.setdefault(sid, []).append(str(r["task_archetype"] or ""))
        for sr in step_rows:
            sid = int(sr["id"])
            cat = taxonomy.classify_step_category(
                str(sr["title"] or ""),
                archetypes=arch_by_step.get(sid),
            )
            conn.execute(
                "UPDATE checklist_steps SET step_category = ? WHERE id = ?",
                (cat, sid),
            )
            steps_categorized += 1

    where_tasks = "" if force else "WHERE COALESCE(task_category, '') = ''"
    pending_groups = conn.execute(
        f"""
        SELECT DISTINCT conversation_id,
               CASE WHEN COALESCE(root_task_seq, 0) > 0 THEN root_task_seq ELSE task_seq END AS eff_root
        FROM tasks
        {where_tasks}
        """
    ).fetchall()
    if pending_groups:
        step_cats_by_root: dict[tuple[str, int], list[str]] = {}
        for r in conn.execute(
            "SELECT conversation_id, root_task_seq, step_category FROM checklist_steps "
            "WHERE COALESCE(step_category, '') != ''"
        ).fetchall():
            key = (str(r["conversation_id"]), int(r["root_task_seq"]))
            step_cats_by_root.setdefault(key, []).append(str(r["step_category"]))

        for gr in pending_groups:
            cid = str(gr["conversation_id"])
            rseq = int(gr["eff_root"])
            t_rows = conn.execute(
                """
                SELECT id, task_seq, prompt_preview, task_archetype
                FROM tasks
                WHERE conversation_id = ?
                  AND (CASE WHEN COALESCE(root_task_seq, 0) > 0 THEN root_task_seq ELSE task_seq END) = ?
                ORDER BY task_seq ASC
                """,
                (cid, rseq),
            ).fetchall()
            if not t_rows:
                continue
            root_prompt = ""
            archs: list[str] = []
            for tr in t_rows:
                pp = str(tr["prompt_preview"] or "").strip()
                if pp and not root_prompt:
                    root_prompt = pp
                archs.append(str(tr["task_archetype"] or ""))
            t_cat = taxonomy.classify_task_category(
                root_prompt,
                step_categories=step_cats_by_root.get((cid, rseq)),
                archetypes=archs,
            )
            conn.execute(
                """
                UPDATE tasks
                SET task_category = ?
                WHERE conversation_id = ?
                  AND (CASE WHEN COALESCE(root_task_seq, 0) > 0 THEN root_task_seq ELSE task_seq END) = ?
                """,
                (t_cat, cid, rseq),
            )
            tasks_categorized += len(t_rows)

    conn.commit()
    return {
        "steps_categorized": steps_categorized,
        "tasks_categorized": tasks_categorized,
    }


def backfill_step_checklist_attribution(
    conn: sqlite3.Connection,
    *,
    force: bool = False,
) -> dict[str, int]:
    """Backfill steps_rollup.checklist_step_id for historical multi-step turns using
    checklist_steps.last_updated_at / step_order boundaries (and task.checklist_step_id fallback).
    """
    groups = conn.execute(
        "SELECT DISTINCT conversation_id, root_task_seq FROM checklist_steps ORDER BY conversation_id, root_task_seq"
    ).fetchall()
    steps_updated = 0
    groups_processed = 0

    for g in groups:
        cid = str(g["conversation_id"])
        rseq = int(g["root_task_seq"])
        cs_rows = conn.execute(
            """
            SELECT id, step_order, first_seen_at, last_updated_at, status
            FROM checklist_steps
            WHERE conversation_id = ? AND root_task_seq = ?
            ORDER BY step_order ASC, id ASC
            """,
            (cid, rseq),
        ).fetchall()
        if not cs_rows:
            continue

        null_filter = "" if force else "AND sr.checklist_step_id IS NULL"
        sr_rows = conn.execute(
            f"""
            SELECT sr.id, sr.ts, sr.step_index, sr.tool_name, t.checklist_step_id AS task_csid
            FROM steps_rollup sr
            JOIN tasks t
              ON t.conversation_id = sr.conversation_id AND t.task_seq = sr.task_seq
            WHERE sr.conversation_id = ?
              AND (CASE WHEN COALESCE(t.root_task_seq, 0) > 0 THEN t.root_task_seq ELSE t.task_seq END) = ?
              {null_filter}
            ORDER BY sr.step_index ASC, sr.id ASC
            """,
            (cid, rseq),
        ).fetchall()
        if not sr_rows:
            continue

        groups_processed += 1
        ordered_ids = [int(r["id"]) for r in cs_rows]
        upd_indices = [
            idx for idx, sr in enumerate(sr_rows)
            if str(sr["tool_name"] or "").strip().lower() == "update_steps"
        ]
        distinct_ts = {str(r["last_updated_at"] or "") for r in cs_rows if r["last_updated_at"]}
        updates: list[tuple[int, int]] = []

        if len(upd_indices) >= 2 and len(ordered_ids) >= 2:
            # Exact step transitions from update_steps markers inside the turn
            cur_step_pos = 0
            seen_first_upd = False
            for idx, sr in enumerate(sr_rows):
                if str(sr["tool_name"] or "").strip().lower() == "update_steps":
                    if seen_first_upd:
                        cur_step_pos = min(len(ordered_ids) - 1, cur_step_pos + 1)
                    else:
                        seen_first_upd = True
                updates.append((ordered_ids[cur_step_pos], int(sr["id"])))
        elif len(distinct_ts) >= 2:
            ordered_cs = [
                (int(r["id"]), str(r["last_updated_at"] or ""))
                for r in cs_rows
            ]
            for sr in sr_rows:
                sr_ts = str(sr["ts"] or "")
                chosen_id = ordered_cs[-1][0]
                for csid, bound_ts in ordered_cs:
                    if bound_ts and sr_ts <= bound_ts:
                        chosen_id = csid
                        break
                updates.append((chosen_id, int(sr["id"])))
        else:
            fallback_id = ordered_ids[0]
            for sr in sr_rows:
                chosen_id = int(sr["task_csid"]) if sr["task_csid"] is not None else fallback_id
                updates.append((chosen_id, int(sr["id"])))

        if updates:
            conn.executemany(
                "UPDATE steps_rollup SET checklist_step_id = ? WHERE id = ?",
                updates,
            )
            steps_updated += len(updates)

    conn.commit()
    return {"groups_processed": groups_processed, "steps_updated": steps_updated}


def get_latest_primary_conversation_id(conn: sqlite3.Connection) -> str | None:
    row = conn.execute(
        "SELECT conversation_id FROM sessions WHERE is_subagent = 0 ORDER BY last_active_at DESC LIMIT 1"
    ).fetchone()
    return str(row["conversation_id"]) if row is not None else None
