"""Opt-in semantic LLM pre-classifier (Approach D — Layer C).

Strictly pure Python stdlib (urllib.request). NEVER imported or invoked inside
hooks/collect.py so Stop/PreInvocation hooks remain <120ms and offline-safe.
API keys are NEVER stored in settings.json; only env var names are read via os.environ.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Any

from core import db, settings, taxonomy

VALID_ARCHETYPES: tuple[str, ...] = (
    "plan",
    "research",
    "code_edit",
    "debug",
    "ops",
    "refactor",
    "review",
    "chat",
)
VALID_SCALES: tuple[str, ...] = ("S", "M", "L", "XL")
VALID_MODES: tuple[str, ...] = ("single", "subagent", "orchestrator", "swarm")
VALID_EFFORTS: tuple[str, ...] = ("auto", "minimal", "low", "medium", "high")
_EFFORT_ALIASES: dict[str, str] = {
    "": "auto",
    "default": "auto",
    "none": "minimal",
    "off": "minimal",
    "min": "minimal",
    "xhigh": "high",
    "max": "high",
}
VALID_PROVIDERS: tuple[str, ...] = (
    "ollama",
    "gemini_api",
    "openrouter",
    "anthropic",
    "groq",
    "xai",
    "huggingface",
    "openai_compatible",
)
_PROVIDER_ALIASES: dict[str, str] = {
    "gemini": "gemini_api",
    "google": "gemini_api",
    "claude": "anthropic",
    "anthropic_api": "anthropic",
    "open_router": "openrouter",
    "open-router": "openrouter",
    "grok": "xai",
    "x.ai": "xai",
    "xai_api": "xai",
    "groq_api": "groq",
    "hf": "huggingface",
    "hugging_face": "huggingface",
    "hugging-face": "huggingface",
    "openai": "openai_compatible",
    "openai-compatible": "openai_compatible",
}
_FIXED_ENDPOINT_PROVIDERS: frozenset[str] = frozenset(
    {"gemini_api", "openrouter", "anthropic", "groq", "xai", "huggingface"}
)
_OPENAI_COMPAT_CLOUD_PROVIDERS: frozenset[str] = frozenset(
    {"openrouter", "groq", "xai", "huggingface"}
)
_PROVIDER_DEFAULTS: dict[str, dict[str, str]] = {
    "ollama": {
        "label": "Ollama (Local)",
        "endpoint": "http://127.0.0.1:11434",
        "model": "qwen2.5:3b",
        "env_var": "",
    },
    "gemini_api": {
        "label": "Gemini API",
        "endpoint": "https://generativelanguage.googleapis.com/v1beta",
        "model": "gemini-3.5-flash-lite",
        "env_var": "GEMINI_API_KEY",
    },
    "openrouter": {
        "label": "OpenRouter",
        "endpoint": "https://openrouter.ai/api/v1",
        "model": "google/gemini-2.5-flash",
        "env_var": "OPENROUTER_API_KEY",
    },
    "anthropic": {
        "label": "Claude (Anthropic)",
        "endpoint": "https://api.anthropic.com/v1",
        "model": "claude-haiku-4-5",
        "env_var": "ANTHROPIC_API_KEY",
    },
    "groq": {
        "label": "Groq",
        "endpoint": "https://api.groq.com/openai/v1",
        "model": "llama-3.1-8b-instant",
        "env_var": "GROQ_API_KEY",
    },
    "xai": {
        "label": "Grok (xAI)",
        "endpoint": "https://api.x.ai/v1",
        "model": "grok-3-mini",
        "env_var": "XAI_API_KEY",
    },
    "huggingface": {
        "label": "Hugging Face",
        "endpoint": "https://router.huggingface.co/v1",
        "model": "Qwen/Qwen2.5-7B-Instruct",
        "env_var": "HF_TOKEN",
    },
    "openai_compatible": {
        "label": "OpenAI-compatible",
        "endpoint": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
        "env_var": "OPENAI_API_KEY",
    },
}

_ENV_VAR_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
_CODE_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL | re.IGNORECASE)

_CACHE_MAX_SIZE = 64
_CACHE_TTL_SEC = 900.0
_REFINER_CACHE: OrderedDict[tuple[str, str, str, str, str, str], tuple[float, dict[str, Any]]] = OrderedDict()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def clear_refiner_cache() -> None:
    """Clear the in-memory LRU cache (used in tests or settings change)."""
    _REFINER_CACHE.clear()


def compute_prompt_hash(prompt_text: str) -> str:
    """Return a 12-hex SHA-256 digest of normalized prompt text (no raw text stored)."""
    normalized = " ".join(str(prompt_text or "").strip().lower().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:12]


def _normalize_cfg(cfg: dict[str, Any] | None) -> dict[str, Any]:
    raw = cfg if isinstance(cfg, dict) else {}
    provider_raw = str(raw.get("provider") or "ollama").strip().lower()
    provider = _PROVIDER_ALIASES.get(provider_raw, provider_raw)
    pdef = _PROVIDER_DEFAULTS.get(provider, _PROVIDER_DEFAULTS["ollama"])
    if provider in _FIXED_ENDPOINT_PROVIDERS:
        endpoint = pdef["endpoint"]
    else:
        endpoint = str(raw.get("endpoint") or pdef["endpoint"]).strip().rstrip("/")
        if endpoint and "://" not in endpoint:
            low_ep = endpoint.lower()
            is_local = (
                provider == "ollama"
                or low_ep.startswith("127.")
                or low_ep.startswith("localhost")
                or low_ep.startswith("0.0.0.0")
                or low_ep.startswith("[::1]")
            )
            endpoint = f"http://{endpoint}" if is_local else f"https://{endpoint}"
    model = str(raw.get("model") or pdef["model"]).strip()
    effort_raw = str(raw.get("reasoningEffort") or raw.get("reasoning_effort") or "auto").strip().lower()
    effort_raw = _EFFORT_ALIASES.get(effort_raw, effort_raw)
    reasoning_effort = effort_raw if effort_raw in VALID_EFFORTS else "auto"
    default_env = pdef["env_var"] or "GEMINI_API_KEY"
    api_key_env_var = str(raw.get("apiKeyEnvVar") or default_env).strip()
    try:
        timeout_sec = float(raw.get("timeoutSec", 15.0))
    except (TypeError, ValueError):
        timeout_sec = 15.0
    timeout_sec = max(0.5, min(45.0, timeout_sec))
    return {
        "enabled": bool(raw.get("enabled", False)),
        "mode": str(raw.get("mode") or "on_demand").strip().lower(),
        "provider": provider,
        "endpoint": endpoint,
        "model": model,
        "reasoningEffort": reasoning_effort,
        "apiKeyEnvVar": api_key_env_var,
        "apiKey": str(raw.get("apiKey") or "").strip(),
        "apiKeyEncrypted": str(raw.get("apiKeyEncrypted") or "").strip(),
        "timeoutSec": timeout_sec,
    }


def _resolve_api_key(env_var_name: str) -> tuple[str | None, str | None]:
    """Read API key strictly from os.environ by variable name. Never accept literal keys."""
    name = str(env_var_name or "").strip()
    if not name or not _ENV_VAR_NAME_RE.match(name):
        return None, "Nome de variável de ambiente inválido em apiKeyEnvVar."
    val = os.environ.get(name, "").strip()
    if not val:
        return None, f"Variável de ambiente '{name}' não definida ou vazia."
    return val, None


def _resolve_cfg_api_key(cfg: dict[str, Any]) -> tuple[str | None, str | None, str]:
    """Resolve API key from transient input, protected local settings, or environment variable."""
    transient = str(cfg.get("apiKey") or "").strip()
    if transient:
        return transient, None, "chave informada"

    encrypted = str(cfg.get("apiKeyEncrypted") or "").strip()
    if encrypted:
        plain = settings.unprotect_secret(encrypted)
        if plain:
            return plain, None, "chave salva (protegida)"

    env_name = str(cfg.get("apiKeyEnvVar") or "").strip()
    if env_name and _ENV_VAR_NAME_RE.match(env_name):
        val = os.environ.get(env_name, "").strip()
        if val:
            return val, None, f"variável {env_name}"
        return (
            None,
            f"API key ausente. Cole sua chave em Ajustes → Análise profunda com IA (ou defina {env_name} no ambiente).",
            "none",
        )
    return (
        None,
        "API key ausente. Cole sua chave em Ajustes → Análise profunda com IA.",
        "none",
    )


def _build_system_prompt() -> str:
    cats = ", ".join(taxonomy.CANONICAL_CATEGORIES)
    archs = ", ".join(VALID_ARCHETYPES)
    return (
        "You are a fast software-engineering task classifier for cost and quota prediction. "
        "Return ONLY a valid, complete JSON object with these exact keys:\n"
        f'- "category": one of [{cats}]\n'
        f'- "archetype": one of [{archs}]\n'
        '- "complexity_scale": one of ["S", "M", "L", "XL"]\n'
        '- "recommended_mode": one of ["single", "subagent", "orchestrator", "swarm"]\n'
        '- "estimated_steps": integer between 1 and 40\n'
        '- "subtasks": array of up to 5 short subtask titles in Brazilian Portuguese (pt-BR)\n'
        '- "confidence": number between 0.0 and 1.0\n'
        '- "rationale": 1 to 2 complete sentences in Brazilian Portuguese (pt-BR), max 240 chars\n'
        "Rules: never recommend 'swarm' for S or M scale. Always write rationale and subtasks in pt-BR. Output raw JSON only."
    )


def _build_user_prompt(
    prompt_text: str,
    project_name: str,
    local_baseline: dict[str, Any] | None,
) -> str:
    clipped = str(prompt_text or "").strip()[:3000]
    base = local_baseline if isinstance(local_baseline, dict) else {}
    baseline_hint = {
        "category": base.get("inferred_category", "backend_logic"),
        "archetype": base.get("inferred_archetype", "code_edit"),
        "complexity_scale": base.get("complexity_scale", "M"),
        "recommended_mode": base.get("recommended_mode", "single"),
    }
    return (
        f"Project: {project_name or 'unknown'}\n"
        f"Local heuristic baseline: {json.dumps(baseline_hint, ensure_ascii=False)}\n"
        f"User task prompt:\n{clipped}"
    )


def _extract_json_object(raw_text: str) -> dict[str, Any] | None:
    text = str(raw_text or "").strip()
    if not text:
        return None
    fence = _CODE_FENCE_RE.match(text)
    if fence:
        text = fence.group(1).strip()
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            try:
                parsed = json.loads(text[start : end + 1])
                return parsed if isinstance(parsed, dict) else None
            except json.JSONDecodeError:
                pass
        # Lightweight repair for truncated JSON tail (e.g., hit token cap on last string)
        if start != -1:
            frag = text[start:].rstrip()
            for suffix in ('"}', '"]}', '}', ']}', '""}'):
                try:
                    parsed = json.loads(frag + suffix)
                    if isinstance(parsed, dict) and parsed.get("category"):
                        return parsed
                except json.JSONDecodeError:
                    continue
    return None


def _validate_classification(
    raw: dict[str, Any],
    local_baseline: dict[str, Any] | None = None,
) -> tuple[dict[str, Any] | None, str | None]:
    base = local_baseline if isinstance(local_baseline, dict) else {}

    category = str(raw.get("category") or "").strip().lower()
    if category not in taxonomy.CANONICAL_CATEGORIES:
        return None, f"Categoria inválida retornada pelo refinador: '{category}'."

    archetype = str(raw.get("archetype") or "").strip().lower()
    if archetype == "planning":
        archetype = "plan"
    if archetype not in VALID_ARCHETYPES:
        archetype = taxonomy.category_meta(category).get("default_archetype", "code_edit")

    scale = str(raw.get("complexity_scale") or base.get("complexity_scale") or "M").strip().upper()
    if scale not in VALID_SCALES:
        return None, f"Escala inválida retornada pelo refinador: '{scale}'."

    rec_mode = str(raw.get("recommended_mode") or base.get("recommended_mode") or "single").strip().lower()
    if rec_mode not in VALID_MODES:
        rec_mode = "single"
    # Guardrail: never suggest swarm for S or M tasks
    if rec_mode == "swarm" and scale in ("S", "M"):
        rec_mode = "single" if scale == "S" else "subagent"

    try:
        est_steps = int(round(float(raw.get("estimated_steps", 4))))
    except (TypeError, ValueError):
        est_steps = 4
    est_steps = max(1, min(40, est_steps))

    raw_subtasks = raw.get("subtasks")
    subtasks: list[str] = []
    if isinstance(raw_subtasks, list):
        for item in raw_subtasks[:8]:
            s = str(item or "").strip()
            if s:
                subtasks.append(s[:120])

    try:
        conf = float(raw.get("confidence", 0.78))
    except (TypeError, ValueError):
        conf = 0.78
    conf = round(max(0.0, min(1.0, conf)), 3)

    raw_rat = " ".join(str(raw.get("rationale") or "").strip().split())
    if len(raw_rat) > 380:
        clipped_rat = raw_rat[:380].rsplit(" ", 1)[0].rstrip(" ,;:")
        rationale = f"{clipped_rat}..."
    else:
        rationale = raw_rat

    return (
        {
            "category": category,
            "archetype": archetype,
            "complexity_scale": scale,
            "recommended_mode": rec_mode,
            "estimated_steps": est_steps,
            "subtasks": subtasks,
            "confidence": conf,
            "rationale": rationale,
        },
        None,
    )


def _http_json_request(
    url: str,
    *,
    method: str = "POST",
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout_sec: float = 6.0,
) -> tuple[dict[str, Any] | None, str | None]:
    req_headers = {"Accept": "application/json", "User-Agent": "agy-pulse-refiner/1.0"}
    if headers:
        req_headers.update(headers)
    data_bytes: bytes | None = None
    if payload is not None:
        data_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req_headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=data_bytes, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(body)
            except json.JSONDecodeError:
                return None, "Resposta HTTP não contém JSON válido."
            if not isinstance(parsed, dict):
                return None, "Resposta JSON inesperada do endpoint."
            return parsed, None
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            err_body = exc.read().decode("utf-8", errors="replace").strip()
            if err_body:
                try:
                    err_json = json.loads(err_body)
                    if isinstance(err_json, dict):
                        err_obj = err_json.get("error")
                        if isinstance(err_obj, dict) and err_obj.get("message"):
                            detail = str(err_obj["message"])
                        elif isinstance(err_obj, str):
                            detail = err_obj
                        elif err_json.get("message"):
                            detail = str(err_json["message"])
                        elif err_json.get("detail"):
                            detail = str(err_json["detail"])
                except json.JSONDecodeError:
                    detail = err_body
        except Exception:
            detail = ""
        clean_detail = " ".join(detail.split())
        if len(clean_detail) > 180:
            clean_detail = clean_detail[:177].rstrip() + "..."
        if clean_detail:
            return None, f"HTTP {exc.code}: {clean_detail}"
        return None, f"HTTP {exc.code} ao contatar refinador LLM."
    except urllib.error.URLError as exc:
        reason = getattr(exc, "reason", exc)
        return None, f"Endpoint inacessível: {reason}"
    except TimeoutError:
        return None, f"Timeout após {timeout_sec:.1f}s aguardando refinador LLM."
    except OSError as exc:
        return None, f"Erro de rede/socket: {exc}"


def _sanitize_refiner_attachments(
    attachments: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Defensively normalize pre-sanitized or raw attachment dicts for LLM requests."""
    if not isinstance(attachments, list) or not attachments:
        return []
    out: list[dict[str, Any]] = []
    total_bytes = 0
    for item in attachments[:4]:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "anexo").strip()[:120] or "anexo"
        mime = str(item.get("mime") or item.get("type") or "").strip().lower()
        kind = str(item.get("kind") or "").strip().lower()
        b64 = str(item.get("data_base64") or item.get("dataBase64") or "").strip()
        if b64.startswith("data:") and ";base64," in b64:
            b64 = b64.split(";base64,", 1)[1].strip()
        txt = item.get("text_content") if "text_content" in item else item.get("textContent")
        text_val = str(txt) if isinstance(txt, str) else ""
        if not kind:
            if mime.startswith("image/"):
                kind = "image"
            elif mime == "application/pdf" or name.lower().endswith(".pdf"):
                kind = "pdf"
                mime = "application/pdf"
            elif mime in ("text/markdown", "text/plain", "text/x-markdown") or name.lower().endswith((".md", ".markdown", ".txt")):
                kind = "text"
                mime = mime or "text/markdown"
            else:
                continue
        if kind == "image" and mime not in ("image/png", "image/jpeg", "image/webp", "image/gif"):
            continue
        if kind in ("image", "pdf"):
            if not b64:
                continue
            est_bytes = int(item.get("size_bytes") or item.get("sizeBytes") or (len(b64) * 3 // 4))
            if est_bytes <= 0 or est_bytes > 2 * 1024 * 1024:
                continue
        elif kind == "text":
            est_bytes = int(item.get("size_bytes") or item.get("sizeBytes") or len(text_val.encode("utf-8", errors="ignore")))
            if est_bytes > 200 * 1024:
                text_val = text_val[:200_000]
                est_bytes = len(text_val.encode("utf-8", errors="ignore"))
        else:
            continue
        if total_bytes + est_bytes > 4 * 1024 * 1024:
            continue
        total_bytes += est_bytes
        out.append(
            {
                "name": name,
                "mime": mime,
                "kind": kind,
                "size_bytes": est_bytes,
                "data_base64": b64 if kind in ("image", "pdf") else "",
                "text_content": text_val if kind == "text" else "",
            }
        )
    return out


def _attachments_digest(atts: list[dict[str, Any]]) -> str:
    if not atts:
        return ""
    h = hashlib.sha256()
    for a in atts:
        h.update(str(a["name"]).encode("utf-8", errors="ignore"))
        h.update(b"|")
        h.update(str(a["mime"]).encode("utf-8", errors="ignore"))
        h.update(b"|")
        h.update(str(a["size_bytes"]).encode("utf-8"))
        h.update(b"|")
        payload_sample = (a["data_base64"][:128] + a["data_base64"][-64:]) if a["data_base64"] else a["text_content"][:512]
        h.update(payload_sample.encode("utf-8", errors="ignore"))
        h.update(b"\n")
    return h.hexdigest()[:16]


def _augment_user_prompt_with_attachments(
    user_prompt: str, atts: list[dict[str, Any]]
) -> str:
    if not atts:
        return user_prompt
    sections: list[str] = [user_prompt, "\nAnexos enviados pelo usuario para contextualizar a tarefa:"]
    for idx, a in enumerate(atts, start=1):
        kb = max(1, round(int(a["size_bytes"]) / 1024))
        if a["kind"] == "text":
            snippet = a["text_content"][:16_000]
            if len(a["text_content"]) > 16_000:
                snippet += "\n... [truncado para classificacao]"
            sections.append(f"\n--- Anexo {idx} ({a['name']} · {kb} KB) ---\n{snippet}")
        elif a["kind"] == "image":
            sections.append(f"- Anexo {idx} [imagem {a['mime']}]: {a['name']} ({kb} KB)")
        elif a["kind"] == "pdf":
            sections.append(f"- Anexo {idx} [PDF]: {a['name']} ({kb} KB)")
    return "\n".join(sections)


def _call_ollama(
    cfg: dict[str, Any],
    system_prompt: str,
    user_prompt: str,
    attachments: list[dict[str, Any]] | None = None,
) -> tuple[str | None, str | None]:
    url = f"{cfg['endpoint']}/api/chat"
    effort = str(cfg.get("reasoningEffort") or "auto")
    effort_cap = detect_model_effort_support("ollama", cfg["model"])
    atts = attachments or []
    aug_prompt = _augment_user_prompt_with_attachments(user_prompt, atts)
    user_msg: dict[str, Any] = {"role": "user", "content": aug_prompt}
    img_b64s = [a["data_base64"] for a in atts if a["kind"] == "image" and a["data_base64"]]
    if img_b64s:
        user_msg["images"] = img_b64s
    payload: dict[str, Any] = {
        "model": cfg["model"],
        "stream": False,
        "format": "json",
        "keep_alive": "10m",
        "options": {"temperature": 0.1, "num_ctx": 4096 if atts else 2048, "num_predict": 512},
        "messages": [
            {"role": "system", "content": system_prompt},
            user_msg,
        ],
    }
    if effort != "auto" and effort_cap["supports_effort"]:
        if effort == "minimal":
            payload["think"] = False
        else:
            payload["think"] = effort
            payload["options"]["num_predict"] = 1024 if effort == "low" else 2048
    data, err = _http_json_request(url, payload=payload, timeout_sec=cfg["timeoutSec"])
    if err and "HTTP 400" in err and "images" in user_msg:
        user_msg.pop("images", None)
        data, err = _http_json_request(url, payload=payload, timeout_sec=cfg["timeoutSec"])
    if err and "HTTP 400" in err and "think" in payload:
        if isinstance(payload["think"], str):
            payload["think"] = True
            data, err = _http_json_request(url, payload=payload, timeout_sec=cfg["timeoutSec"])
        if err and "HTTP 400" in err:
            payload.pop("think", None)
            data, err = _http_json_request(url, payload=payload, timeout_sec=cfg["timeoutSec"])
    if err or data is None:
        return None, err
    msg = data.get("message")
    if isinstance(msg, dict) and isinstance(msg.get("content"), str):
        return msg["content"], None
    if isinstance(data.get("response"), str):
        return data["response"], None
    return None, "Resposta Ollama sem campo message.content."


def _join_openai_path(base: str, suffix: str) -> str:
    clean_base = str(base or "").strip().rstrip("/")
    clean_suffix = suffix.lstrip("/")
    if clean_base.endswith(f"/{clean_suffix}"):
        return clean_base
    if clean_base.endswith("/v1"):
        return f"{clean_base}/{clean_suffix}"
    return f"{clean_base}/v1/{clean_suffix}"


def _call_openai_compatible(
    cfg: dict[str, Any],
    system_prompt: str,
    user_prompt: str,
    attachments: list[dict[str, Any]] | None = None,
) -> tuple[str | None, str | None]:
    provider = cfg["provider"]
    url = _join_openai_path(cfg["endpoint"], "chat/completions")
    headers: dict[str, str] = {}
    key_val, key_err, _ = _resolve_cfg_api_key(cfg)
    if provider in _OPENAI_COMPAT_CLOUD_PROVIDERS and (key_err or not key_val):
        label = _PROVIDER_DEFAULTS.get(provider, {}).get("label", provider)
        return None, key_err or f"API key ausente para {label}."
    if key_val:
        headers["Authorization"] = f"Bearer {key_val}"
    if provider == "openrouter":
        headers["X-Title"] = "Agy Pulse"
    effort = str(cfg.get("reasoningEffort") or "auto")
    effort_cap = detect_model_effort_support(provider, cfg["model"])
    atts = attachments or []
    aug_prompt = _augment_user_prompt_with_attachments(user_prompt, atts)
    img_atts = [a for a in atts if a["kind"] == "image" and a["data_base64"]]
    user_content: Any = aug_prompt
    if img_atts:
        parts: list[dict[str, Any]] = [{"type": "text", "text": aug_prompt}]
        for a in img_atts:
            parts.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{a['mime']};base64,{a['data_base64']}"},
                }
            )
        user_content = parts
    payload: dict[str, Any] = {
        "model": cfg["model"],
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
    }
    if effort != "auto" and effort_cap["supports_effort"]:
        if provider == "openrouter":
            payload["reasoning"] = {"enabled": False} if effort == "minimal" else {"effort": effort}
        elif provider == "xai":
            payload["reasoning_effort"] = "low" if effort in ("minimal", "low") else "high"
        elif provider == "groq":
            payload["reasoning_effort"] = "none" if effort == "minimal" else effort
        else:
            payload["reasoning_effort"] = effort
    data, err = _http_json_request(
        url, payload=payload, headers=headers, timeout_sec=cfg["timeoutSec"]
    )
    if err and "HTTP 400" in err and isinstance(payload["messages"][1]["content"], list):
        payload["messages"][1]["content"] = aug_prompt
        data, err = _http_json_request(
            url, payload=payload, headers=headers, timeout_sec=cfg["timeoutSec"]
        )
    if err and "HTTP 400" in err and ("reasoning_effort" in payload or "reasoning" in payload):
        payload.pop("reasoning_effort", None)
        payload.pop("reasoning", None)
        data, err = _http_json_request(
            url, payload=payload, headers=headers, timeout_sec=cfg["timeoutSec"]
        )
    if err and "HTTP 400" in err and provider in ("huggingface", "openai_compatible"):
        payload.pop("response_format", None)
        data, err = _http_json_request(
            url, payload=payload, headers=headers, timeout_sec=cfg["timeoutSec"]
        )
    if err or data is None:
        return None, err
    choices = data.get("choices")
    if isinstance(choices, list) and choices:
        first = choices[0]
        if isinstance(first, dict):
            msg = first.get("message")
            if isinstance(msg, dict) and isinstance(msg.get("content"), str):
                return msg["content"], None
    return None, "Resposta OpenAI-compatible sem choices[0].message.content."


def _call_anthropic(
    cfg: dict[str, Any],
    system_prompt: str,
    user_prompt: str,
    attachments: list[dict[str, Any]] | None = None,
) -> tuple[str | None, str | None]:
    api_key, key_err, _ = _resolve_cfg_api_key(cfg)
    if key_err or not api_key:
        return None, key_err or "API key ausente para Claude (Anthropic)."
    url = "https://api.anthropic.com/v1/messages"
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
    }
    effort = str(cfg.get("reasoningEffort") or "auto")
    effort_cap = detect_model_effort_support("anthropic", cfg["model"])
    atts = attachments or []
    aug_prompt = _augment_user_prompt_with_attachments(user_prompt, atts)
    bin_atts = [a for a in atts if a["kind"] in ("image", "pdf") and a["data_base64"]]
    user_content: Any = aug_prompt
    if bin_atts:
        blocks_in: list[dict[str, Any]] = []
        for a in bin_atts:
            if a["kind"] == "image":
                blocks_in.append(
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": a["mime"],
                            "data": a["data_base64"],
                        },
                    }
                )
            elif a["kind"] == "pdf":
                blocks_in.append(
                    {
                        "type": "document",
                        "source": {
                            "type": "base64",
                            "media_type": "application/pdf",
                            "data": a["data_base64"],
                        },
                    }
                )
        blocks_in.append({"type": "text", "text": aug_prompt})
        user_content = blocks_in
    payload: dict[str, Any] = {
        "model": cfg["model"],
        "max_tokens": 512,
        "temperature": 0.1,
        "system": system_prompt,
        "messages": [{"role": "user", "content": user_content}],
    }
    if effort in ("low", "medium", "high") and effort_cap["supports_effort"]:
        budget = {"low": 1024, "medium": 3072, "high": 8192}[effort]
        payload["thinking"] = {"type": "enabled", "budget_tokens": budget}
        payload["max_tokens"] = budget + 1024
        payload.pop("temperature", None)
    data, err = _http_json_request(
        url, payload=payload, headers=headers, timeout_sec=cfg["timeoutSec"]
    )
    if err and "HTTP 400" in err and isinstance(payload["messages"][0]["content"], list):
        payload["messages"][0]["content"] = aug_prompt
        data, err = _http_json_request(
            url, payload=payload, headers=headers, timeout_sec=cfg["timeoutSec"]
        )
    if err and "HTTP 400" in err and "thinking" in payload:
        payload.pop("thinking", None)
        payload["max_tokens"] = 512
        payload["temperature"] = 0.1
        data, err = _http_json_request(
            url, payload=payload, headers=headers, timeout_sec=cfg["timeoutSec"]
        )
    if err or data is None:
        return None, err
    blocks = data.get("content")
    if isinstance(blocks, list) and blocks:
        texts = [
            str(b.get("text"))
            for b in blocks
            if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str)
        ]
        if texts:
            return "\n".join(texts), None
    return None, "Resposta Anthropic sem content[].text."


def _call_gemini_api(
    cfg: dict[str, Any],
    system_prompt: str,
    user_prompt: str,
    attachments: list[dict[str, Any]] | None = None,
) -> tuple[str | None, str | None]:
    api_key, key_err, _ = _resolve_cfg_api_key(cfg)
    if key_err or not api_key:
        return None, key_err or "API key ausente para Gemini API."
    model_quoted = urllib.parse.quote(cfg["model"], safe="-._")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_quoted}:generateContent"
    headers = {"x-goog-api-key": api_key}
    effort = str(cfg.get("reasoningEffort") or "auto")
    effort_cap = detect_model_effort_support("gemini_api", cfg["model"])
    gen_cfg: dict[str, Any] = {
        "temperature": 0.1,
        "responseMimeType": "application/json",
    }
    low_model = str(cfg["model"] or "").lower()
    if effort != "auto" and effort_cap["supports_effort"]:
        if "gemini-2.5-" in low_model:
            budget_map = {"minimal": 0, "low": 1024, "medium": 4096, "high": 12288}
            if "pro" in low_model and effort == "minimal":
                budget = 1024
            else:
                budget = budget_map.get(effort, 1024)
            gen_cfg["thinkingConfig"] = {"thinkingBudget": budget}
        else:
            lvl = effort.upper()
            if "pro" in low_model and lvl == "MINIMAL":
                lvl = "LOW"
            gen_cfg["thinkingConfig"] = {"thinkingLevel": lvl}
    atts = attachments or []
    aug_prompt = _augment_user_prompt_with_attachments(user_prompt, atts)
    parts: list[dict[str, Any]] = [{"text": aug_prompt}]
    has_inline = False
    for a in atts:
        if a["kind"] in ("image", "pdf") and a["data_base64"]:
            parts.append(
                {
                    "inlineData": {
                        "mimeType": a["mime"],
                        "data": a["data_base64"],
                    }
                }
            )
            has_inline = True
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": gen_cfg,
    }
    data, err = _http_json_request(
        url, payload=payload, headers=headers, timeout_sec=cfg["timeoutSec"]
    )
    if err and "HTTP 400" in err and has_inline:
        payload["contents"] = [{"role": "user", "parts": [{"text": aug_prompt}]}]
        data, err = _http_json_request(
            url, payload=payload, headers=headers, timeout_sec=cfg["timeoutSec"]
        )
    if err and "HTTP 400" in err and "thinkingConfig" in gen_cfg:
        gen_cfg.pop("thinkingConfig", None)
        data, err = _http_json_request(
            url, payload=payload, headers=headers, timeout_sec=cfg["timeoutSec"]
        )
    if err or data is None:
        return None, err
    candidates = data.get("candidates")
    if isinstance(candidates, list) and candidates:
        cand = candidates[0]
        if isinstance(cand, dict):
            content = cand.get("content")
            if isinstance(content, dict):
                parts_out = content.get("parts")
                if isinstance(parts_out, list) and parts_out:
                    answer_texts = [
                        p.get("text")
                        for p in parts_out
                        if isinstance(p, dict)
                        and isinstance(p.get("text"), str)
                        and not p.get("thought")
                    ]
                    if answer_texts:
                        return "\n".join(answer_texts), None
                    text = parts_out[0].get("text") if isinstance(parts_out[0], dict) else None
                    if isinstance(text, str):
                        return text, None
    return None, "Resposta Gemini API sem candidates[0].content.parts[0].text."


def refine_prompt_classification(
    prompt_text: str,
    *,
    project_name: str = "",
    local_baseline: dict[str, Any] | None = None,
    cfg: dict[str, Any] | None = None,
    attachments: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Run opt-in LLM semantic pre-classification with LRU cache and guaranteed fallback."""
    t0 = time.monotonic()
    norm_cfg = _normalize_cfg(cfg)
    provider = norm_cfg["provider"]
    model = norm_cfg["model"]
    norm_atts = _sanitize_refiner_attachments(attachments)
    att_digest = _attachments_digest(norm_atts)
    effective_text = str(prompt_text or "").strip()
    if not effective_text and norm_atts:
        effective_text = "Analisar anexos enviados pelo usuario: " + ", ".join(a["name"] for a in norm_atts)
    prompt_hash = compute_prompt_hash(effective_text + (f"|att:{att_digest}" if att_digest else ""))

    if not effective_text:
        return {
            "ok": False,
            "fallback": True,
            "provider": provider,
            "model": model,
            "prompt_hash": prompt_hash,
            "latency_ms": round((time.monotonic() - t0) * 1000.0, 2),
            "error": "Prompt vazio para refinamento semântico.",
        }

    if provider not in VALID_PROVIDERS:
        return {
            "ok": False,
            "fallback": True,
            "provider": provider,
            "model": model,
            "prompt_hash": prompt_hash,
            "latency_ms": round((time.monotonic() - t0) * 1000.0, 2),
            "error": f"Provedor não suportado: '{provider}'.",
        }

    effort = str(norm_cfg.get("reasoningEffort") or "auto")
    cache_key = (
        prompt_hash,
        provider,
        model,
        provider if provider in _FIXED_ENDPOINT_PROVIDERS else norm_cfg["endpoint"],
        str(project_name or "").strip().lower(),
        effort,
    )
    now_mono = time.monotonic()
    cached_entry = _REFINER_CACHE.get(cache_key)
    if cached_entry is not None:
        ts_saved, saved_cls = cached_entry
        if (now_mono - ts_saved) <= _CACHE_TTL_SEC:
            _REFINER_CACHE.move_to_end(cache_key)
            return {
                "ok": True,
                "fallback": False,
                "cached": True,
                "provider": provider,
                "model": model,
                "reasoning_effort": effort,
                "prompt_hash": prompt_hash,
                "latency_ms": round((time.monotonic() - t0) * 1000.0, 2),
                "classification": dict(saved_cls),
            }
        _REFINER_CACHE.pop(cache_key, None)

    system_prompt = _build_system_prompt()
    user_prompt = _build_user_prompt(effective_text, project_name, local_baseline)

    if provider == "ollama":
        raw_content, call_err = _call_ollama(norm_cfg, system_prompt, user_prompt, norm_atts)
    elif provider == "gemini_api":
        raw_content, call_err = _call_gemini_api(norm_cfg, system_prompt, user_prompt, norm_atts)
    elif provider == "anthropic":
        raw_content, call_err = _call_anthropic(norm_cfg, system_prompt, user_prompt, norm_atts)
    else:
        raw_content, call_err = _call_openai_compatible(norm_cfg, system_prompt, user_prompt, norm_atts)

    latency_ms = round((time.monotonic() - t0) * 1000.0, 2)
    if call_err or raw_content is None:
        return {
            "ok": False,
            "fallback": True,
            "cached": False,
            "provider": provider,
            "model": model,
            "prompt_hash": prompt_hash,
            "latency_ms": latency_ms,
            "error": call_err or "Falha ao consultar refinador LLM.",
        }

    parsed_obj = _extract_json_object(raw_content)
    if parsed_obj is None:
        return {
            "ok": False,
            "fallback": True,
            "cached": False,
            "provider": provider,
            "model": model,
            "prompt_hash": prompt_hash,
            "latency_ms": latency_ms,
            "error": "Refinador LLM retornou texto que não é JSON válido.",
        }

    validated, val_err = _validate_classification(parsed_obj, local_baseline)
    if val_err or validated is None:
        return {
            "ok": False,
            "fallback": True,
            "cached": False,
            "provider": provider,
            "model": model,
            "prompt_hash": prompt_hash,
            "latency_ms": latency_ms,
            "error": val_err or "JSON do refinador fora do esquema esperado.",
        }

    _REFINER_CACHE[cache_key] = (time.monotonic(), dict(validated))
    while len(_REFINER_CACHE) > _CACHE_MAX_SIZE:
        _REFINER_CACHE.popitem(last=False)

    return {
        "ok": True,
        "fallback": False,
        "cached": False,
        "provider": provider,
        "model": model,
        "reasoning_effort": effort,
        "prompt_hash": prompt_hash,
        "latency_ms": latency_ms,
        "classification": validated,
    }


def detect_model_effort_support(
    provider: str,
    model_id: str,
    raw_item: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Detect whether a provider/model exposes reasoning effort / thinking controls."""
    prov = _PROVIDER_ALIASES.get(str(provider or "").strip().lower(), str(provider or "").strip().lower())
    low = str(model_id or "").strip().lower()
    raw = raw_item if isinstance(raw_item, dict) else {}

    full_levels = ["auto", "minimal", "low", "medium", "high"]
    pro_levels = ["auto", "low", "medium", "high"]

    if prov == "gemini_api":
        api_thinking = raw.get("thinking")
        if api_thinking is True or (
            api_thinking is None
            and (
                low.startswith(("gemini-3", "gemini-4", "gemini-2.5", "gemma-4"))
                or low in ("gemini-flash-latest", "gemini-flash-lite-latest", "gemini-pro-latest")
            )
        ):
            levels = pro_levels if ("-pro" in low and "flash" not in low) else full_levels
            return {"supports_effort": True, "effort_levels": levels}
        return {"supports_effort": False, "effort_levels": []}

    if prov == "anthropic":
        if any(
            k in low
            for k in (
                "claude-3-7",
                "claude-3.7",
                "claude-sonnet-4",
                "claude-opus-4",
                "claude-haiku-4-5",
                "claude-4",
            )
        ):
            return {"supports_effort": True, "effort_levels": full_levels}
        return {"supports_effort": False, "effort_levels": []}

    if prov == "openrouter":
        sup_params = raw.get("supported_parameters")
        if isinstance(sup_params, list) and any(
            str(p).lower() in ("reasoning", "include_reasoning") for p in sup_params
        ):
            return {"supports_effort": True, "effort_levels": full_levels}
        if any(
            k in low
            for k in (
                "gemini-2.5",
                "gemini-3",
                "gemini-4",
                "claude-3.7",
                "claude-sonnet-4",
                "claude-opus-4",
                "claude-haiku-4.5",
                "deepseek-r1",
                "qwen3",
                "qwq",
                "/o1",
                "/o3",
                "/o4",
                "gpt-5",
                "gpt-oss",
                "grok-3-mini",
                "grok-4",
            )
        ):
            return {"supports_effort": True, "effort_levels": full_levels}
        return {"supports_effort": False, "effort_levels": []}

    if prov == "xai":
        if "grok-3-mini" in low:
            return {"supports_effort": True, "effort_levels": ["auto", "low", "high"]}
        if "grok-4" in low and "fast" not in low:
            return {"supports_effort": True, "effort_levels": pro_levels}
        return {"supports_effort": False, "effort_levels": []}

    if prov == "groq":
        if any(k in low for k in ("qwen3", "qwen-qwq", "deepseek-r1", "gpt-oss")):
            return {"supports_effort": True, "effort_levels": full_levels}
        return {"supports_effort": False, "effort_levels": []}

    if prov == "ollama":
        if any(
            k in low
            for k in (
                "qwen3",
                "deepseek-r1",
                "qwq",
                "gpt-oss",
                "gemma4",
                "gemma-4",
                "magistral",
                "cogito",
                "phi4-reasoning",
            )
        ):
            return {"supports_effort": True, "effort_levels": full_levels}
        return {"supports_effort": False, "effort_levels": []}

    if prov in ("openai_compatible", "huggingface"):
        if re.search(r"(^|[/:-])(o1|o3|o4|gpt-5|gpt-oss|deepseek-r1|qwen3|qwq)", low):
            return {"supports_effort": True, "effort_levels": full_levels}
        return {"supports_effort": False, "effort_levels": []}

    return {"supports_effort": False, "effort_levels": []}


def _classify_model_free_tier(
    provider: str,
    model_id: str,
    raw_item: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Attach free-tier availability, approximate free pool limits, and effort support for a model."""
    mid = str(model_id or "").strip()
    low = mid.lower()
    prov = str(provider or "").lower()
    effort_info = detect_model_effort_support(prov, mid, raw_item)

    def _pack(free_tier: bool, free_pool: str) -> dict[str, Any]:
        return {
            "id": mid,
            "free_tier": free_tier,
            "free_pool": free_pool,
            "supports_effort": bool(effort_info["supports_effort"]),
            "effort_levels": list(effort_info["effort_levels"]),
        }

    if prov == "ollama":
        return _pack(True, "Grátis · local (sem limite de API)")

    if prov == "gemini_api":
        if "flash-lite" in low:
            return _pack(True, "Grátis · ~15 RPM · 1.000 req/dia")
        if "2.5-flash" in low:
            return _pack(True, "Grátis · ~10 RPM · 250 req/dia")
        if "2.5-pro" in low:
            return _pack(True, "Grátis · ~5 RPM · 100 req/dia")
        if "2.0-flash" in low:
            return _pack(True, "Grátis · ~15 RPM · 200 req/dia")
        if "1.5-flash" in low:
            return _pack(True, "Grátis · ~15 RPM · 1.500 req/dia")
        if "gemma" in low:
            return _pack(True, "Grátis · ~30 RPM · 14.400 req/dia")
        if low.startswith("gemini-"):
            return _pack(True, "Grátis · Google AI Studio Free Tier")
        return _pack(False, "Pago / verificar cota")

    if prov == "openrouter":
        is_free = low.endswith(":free")
        if not is_free and isinstance(raw_item, dict):
            pr = raw_item.get("pricing")
            if isinstance(pr, dict):
                try:
                    p_in = float(pr.get("prompt") or 0)
                    p_out = float(pr.get("completion") or 0)
                    if p_in == 0.0 and p_out == 0.0:
                        is_free = True
                except (TypeError, ValueError):
                    pass
        if is_free:
            return _pack(True, "Grátis · ~20 RPM · 50-1.000 req/dia")
        return _pack(False, "Pago (créditos OpenRouter)")

    if prov == "groq":
        if "8b-instant" in low or "gemma" in low:
            return _pack(True, "Grátis · ~30 RPM · 14.400 req/dia")
        if "70b" in low or "llama-3.3" in low or "qwen" in low:
            return _pack(True, "Grátis · ~30 RPM · 1.000 req/dia")
        return _pack(True, "Grátis · Groq Free Tier (~30 RPM)")

    if prov == "huggingface":
        return _pack(True, "Grátis · créditos mensais HF Router")

    if prov in ("anthropic", "xai"):
        return _pack(False, "Pago (sem tier gratuito fixo)")

    return _pack(False, "Conforme provedor/endpoint")


def _extract_openai_model_infos(
    data: dict[str, Any] | None, provider: str = "", limit: int = 250
) -> list[dict[str, Any]]:
    if not isinstance(data, dict):
        return []
    raw_items = data.get("data")
    if not isinstance(raw_items, list):
        return []
    seen: set[str] = set()
    infos: list[dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        mid = str(item.get("id") or "").strip()
        if not mid or mid in seen:
            continue
        low = mid.lower()
        if provider == "groq" and any(
            k in low for k in ("whisper", "tts", "playai", "distil-whisper")
        ):
            continue
        seen.add(mid)
        infos.append(_classify_model_free_tier(provider, mid, item))
    if provider == "openrouter":
        preferred_prefixes = (
            "google/gemini-2.5",
            "google/gemini-2.0",
            "openai/gpt-4o-mini",
            "openai/gpt-4.1-mini",
            "anthropic/claude-haiku",
            "anthropic/claude-3.5-haiku",
            "deepseek/",
            "qwen/",
            "meta-llama/",
        )
        infos.sort(
            key=lambda x: (
                0 if x["free_tier"] else 1,
                0 if any(str(x["id"]).lower().startswith(p) for p in preferred_prefixes) else 1,
                str(x["id"]).lower(),
            )
        )
    else:
        infos.sort(key=lambda x: (0 if x["free_tier"] else 1, str(x["id"]).lower()))
    return infos[:limit]


def _extract_gemini_model_infos(
    data: dict[str, Any] | None, limit: int = 120
) -> list[dict[str, Any]]:
    if not isinstance(data, dict):
        return []
    raw_items = data.get("models")
    if not isinstance(raw_items, list):
        return []
    seen: set[str] = set()
    infos: list[dict[str, Any]] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        methods = item.get("supportedGenerationMethods")
        if isinstance(methods, list) and "generateContent" not in methods:
            continue
        name = str(item.get("name") or "").strip()
        if name.startswith("models/"):
            name = name[len("models/") :]
        if not name or name in seen:
            continue
        low = name.lower()
        if any(
            k in low
            for k in (
                "embedding",
                "aqa",
                "imagen",
                "veo",
                "tts",
                "-image",
                "-transcribe",
                "computer-use",
                "robotics",
                "-audio",
                "-live",
                "-translate",
            )
        ):
            continue
        seen.add(name)
        infos.append(_classify_model_free_tier("gemini_api", name, item))

    def _gemini_rank(x: dict[str, Any]) -> tuple[int, int, str]:
        low = str(x["id"]).lower()
        free_ord = 0 if x["free_tier"] else 1
        if low == "gemini-3.5-flash-lite":
            return (free_ord, 0, low)
        if low.startswith("gemini-3.5-flash"):
            return (free_ord, 1, low)
        if low.startswith("gemini-4-hydrogen"):
            return (free_ord, 2, low)
        if low.startswith("gemini-3.") and "flash" in low:
            return (free_ord, 3, low)
        if low.startswith("gemini-4-"):
            return (free_ord, 4, low)
        if low.startswith("gemini-2.5-flash-lite"):
            return (free_ord, 5, low)
        if low.startswith("gemini-"):
            return (free_ord, 6, low)
        return (free_ord, 7, low)

    infos.sort(key=_gemini_rank)
    return infos[:limit]


def test_refiner_connection(cfg: dict[str, Any] | None) -> dict[str, Any]:
    """Lightweight connectivity check and model listing for Settings."""
    t0 = time.monotonic()
    norm_cfg = _normalize_cfg(cfg)
    provider = norm_cfg["provider"]
    model = norm_cfg["model"]
    timeout = min(norm_cfg["timeoutSec"], 6.0)

    if provider not in VALID_PROVIDERS:
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "models": [],
            "latency_ms": round((time.monotonic() - t0) * 1000.0, 2),
            "error": f"Provedor não suportado: '{provider}'.",
        }

    if provider == "ollama":
        url = f"{norm_cfg['endpoint']}/api/tags"
        data, err = _http_json_request(url, method="GET", timeout_sec=timeout)
        latency_ms = round((time.monotonic() - t0) * 1000.0, 2)
        if err or data is None:
            return {
                "ok": False,
                "provider": provider,
                "model": model,
                "models": [],
                "latency_ms": latency_ms,
                "error": err or "Ollama inacessível.",
            }
        models_list = data.get("models") if isinstance(data.get("models"), list) else []
        names = [
            str(m.get("name") or "")
            for m in models_list
            if isinstance(m, dict) and m.get("name")
        ]
        infos = [_classify_model_free_tier("ollama", n) for n in names]
        found = any(n == model or n.startswith(f"{model}:") for n in names)
        msg = (
            f"Ollama conectado ({len(names)} modelos locais; '{model}' disponível)."
            if found
            else f"Ollama conectado ({len(names)} modelos locais), mas '{model}' não foi listado."
        )
        return {
            "ok": True,
            "provider": provider,
            "model": model,
            "models": names,
            "model_infos": infos,
            "model_available": found,
            "latency_ms": latency_ms,
            "message": msg,
        }

    if provider == "anthropic":
        api_key, key_err, key_source = _resolve_cfg_api_key(norm_cfg)
        if key_err or not api_key:
            return {
                "ok": False,
                "provider": provider,
                "model": model,
                "models": [],
                "latency_ms": round((time.monotonic() - t0) * 1000.0, 2),
                "error": key_err or "API key ausente para Claude (Anthropic).",
            }
        data, err = _http_json_request(
            "https://api.anthropic.com/v1/models",
            method="GET",
            headers={"x-api-key": api_key, "anthropic-version": "2023-06-01"},
            timeout_sec=timeout,
        )
        latency_ms = round((time.monotonic() - t0) * 1000.0, 2)
        if err or data is None:
            return {
                "ok": False,
                "provider": provider,
                "model": model,
                "models": [],
                "latency_ms": latency_ms,
                "error": err or "Claude (Anthropic) inacessível.",
            }
        infos = _extract_openai_model_infos(data, provider="anthropic")
        names = [str(x["id"]) for x in infos]
        found = (model in names) if names else True
        return {
            "ok": True,
            "provider": provider,
            "model": model,
            "models": names,
            "model_infos": infos,
            "model_available": found,
            "latency_ms": latency_ms,
            "message": f"Claude (Anthropic) autenticado via {key_source} ({len(names)} modelos · {latency_ms:.0f} ms).",
        }

    if provider in _OPENAI_COMPAT_CLOUD_PROVIDERS:
        label = _PROVIDER_DEFAULTS.get(provider, {}).get("label", provider)
        api_key, key_err, key_source = _resolve_cfg_api_key(norm_cfg)
        if key_err or not api_key:
            return {
                "ok": False,
                "provider": provider,
                "model": model,
                "models": [],
                "latency_ms": round((time.monotonic() - t0) * 1000.0, 2),
                "error": key_err or f"API key ausente para {label}.",
            }
        headers = {"Authorization": f"Bearer {api_key}"}
        if provider == "openrouter":
            test_url = "https://openrouter.ai/api/v1/auth/key"
            headers["X-Title"] = "Agy Pulse"
        elif provider == "huggingface":
            test_url = "https://huggingface.co/api/whoami-v2"
        else:
            test_url = _join_openai_path(norm_cfg["endpoint"], "models")
        data, err = _http_json_request(
            test_url, method="GET", headers=headers, timeout_sec=timeout
        )
        if err or data is None:
            latency_ms = round((time.monotonic() - t0) * 1000.0, 2)
            return {
                "ok": False,
                "provider": provider,
                "model": model,
                "models": [],
                "latency_ms": latency_ms,
                "error": err or f"{label} inacessível.",
            }
        if provider in ("openrouter", "huggingface"):
            models_url = _join_openai_path(norm_cfg["endpoint"], "models")
            models_data, _ = _http_json_request(
                models_url, method="GET", headers=headers, timeout_sec=timeout
            )
            infos = _extract_openai_model_infos(models_data, provider=provider)
        else:
            infos = _extract_openai_model_infos(data, provider=provider)
        names = [str(x["id"]) for x in infos]
        free_cnt = sum(1 for x in infos if x.get("free_tier"))
        latency_ms = round((time.monotonic() - t0) * 1000.0, 2)
        found = (model in names) if names else True
        count_txt = f"{len(names)} modelos" + (f" ({free_cnt} grátis)" if free_cnt else "") + " · " if names else ""
        return {
            "ok": True,
            "provider": provider,
            "model": model,
            "models": names,
            "model_infos": infos,
            "model_available": found,
            "latency_ms": latency_ms,
            "message": f"{label} autenticado via {key_source} ({count_txt}{latency_ms:.0f} ms).",
        }

    if provider == "openai_compatible":
        url = _join_openai_path(norm_cfg["endpoint"], "models")
        headers: dict[str, str] = {}
        key_val, _, _ = _resolve_cfg_api_key(norm_cfg)
        if key_val:
            headers["Authorization"] = f"Bearer {key_val}"
        data, err = _http_json_request(url, method="GET", headers=headers, timeout_sec=timeout)
        latency_ms = round((time.monotonic() - t0) * 1000.0, 2)
        if err or data is None:
            return {
                "ok": False,
                "provider": provider,
                "model": model,
                "models": [],
                "latency_ms": latency_ms,
                "error": err or "Endpoint OpenAI-compatible inacessível.",
            }
        infos = _extract_openai_model_infos(data, provider="openai_compatible")
        names = [str(x["id"]) for x in infos]
        found = (model in names) if names else True
        count_txt = f" ({len(names)} modelos)" if names else ""
        return {
            "ok": True,
            "provider": provider,
            "model": model,
            "models": names,
            "model_infos": infos,
            "model_available": found,
            "latency_ms": latency_ms,
            "message": f"Endpoint OpenAI-compatible respondeu OK{count_txt} em {latency_ms:.0f} ms.",
        }

    # gemini_api
    api_key, key_err, key_source = _resolve_cfg_api_key(norm_cfg)
    if key_err or not api_key:
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "models": [],
            "latency_ms": round((time.monotonic() - t0) * 1000.0, 2),
            "error": key_err or "API key ausente.",
        }
    list_url = "https://generativelanguage.googleapis.com/v1beta/models?pageSize=100"
    data, err = _http_json_request(
        list_url, method="GET", headers={"x-goog-api-key": api_key}, timeout_sec=timeout
    )
    latency_ms = round((time.monotonic() - t0) * 1000.0, 2)
    if err or data is None:
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "models": [],
            "latency_ms": latency_ms,
            "error": err or "Gemini API inacessível.",
        }
    infos = _extract_gemini_model_infos(data)
    names = [str(x["id"]) for x in infos]
    free_cnt = sum(1 for x in infos if x.get("free_tier"))
    found = (model in names) if names else True
    free_txt = f", {free_cnt} com tier gratuito" if free_cnt else ""
    msg = (
        f"Gemini API autenticada via {key_source} ({len(names)} modelos{free_txt} · {latency_ms:.0f} ms)."
        if found or not names
        else f"Gemini API autenticada ({len(names)} modelos{free_txt}), mas '{model}' não está na lista."
    )
    return {
        "ok": True,
        "provider": provider,
        "model": model,
        "models": names,
        "model_infos": infos,
        "model_available": found,
        "latency_ms": latency_ms,
        "message": msg,
    }


def refine_recent_tasks_batch(
    conn: sqlite3.Connection,
    cfg: dict[str, Any] | None,
    *,
    limit: int = 15,
) -> dict[str, Any]:
    """Refine recent tasks lacking task_refined_labels using the opt-in LLM refiner."""
    db._ensure_predictive_tables(conn)
    norm_cfg = _normalize_cfg(cfg)
    max_items = max(1, min(50, int(limit)))

    rows = conn.execute(
        """
        SELECT
            t.conversation_id,
            t.task_seq,
            t.prompt_preview,
            COALESCE(NULLIF(s.repo_name, ''), NULLIF(t.project_name, ''), '') AS project_name,
            COALESCE(NULLIF(t.task_category, ''), 'backend_logic') AS task_category,
            COALESCE(NULLIF(t.task_archetype, ''), 'code_edit') AS task_archetype
        FROM tasks t
        LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
        LEFT JOIN task_refined_labels trl
            ON trl.conversation_id = t.conversation_id
           AND trl.task_seq = t.task_seq
        WHERE COALESCE(s.is_subagent, 0) = 0
          AND TRIM(COALESCE(t.prompt_preview, '')) != ''
          AND trl.conversation_id IS NULL
        ORDER BY COALESCE(t.ended_at, t.started_at) DESC, t.id DESC
        LIMIT ?
        """,
        (max_items,),
    ).fetchall()

    processed = 0
    refined = 0
    failed = 0
    errors: list[str] = []
    now_iso = _utc_now_iso()

    for r in rows:
        processed += 1
        res = refine_prompt_classification(
            str(r["prompt_preview"]),
            project_name=str(r["project_name"] or ""),
            local_baseline={
                "inferred_category": str(r["task_category"]),
                "inferred_archetype": str(r["task_archetype"]),
            },
            cfg=norm_cfg,
        )
        if not res.get("ok"):
            failed += 1
            err_msg = str(res.get("error") or "Falha no refinamento")
            if err_msg not in errors:
                errors.append(err_msg)
            # Abort early if the first request failed with connectivity/auth error
            if processed == 1 and refined == 0:
                break
            continue

        cls = res["classification"]
        conn.execute(
            """
            INSERT INTO task_refined_labels(
                conversation_id, task_seq, refined_category, refined_archetype,
                complexity_scale, confidence, provider, model_used, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(conversation_id, task_seq) DO UPDATE SET
                refined_category = excluded.refined_category,
                refined_archetype = excluded.refined_archetype,
                complexity_scale = excluded.complexity_scale,
                confidence = excluded.confidence,
                provider = excluded.provider,
                model_used = excluded.model_used,
                updated_at = excluded.updated_at
            """,
            (
                str(r["conversation_id"]),
                int(r["task_seq"]),
                str(cls["category"]),
                str(cls["archetype"]),
                str(cls["complexity_scale"]),
                float(cls["confidence"]),
                str(res.get("provider") or norm_cfg["provider"]),
                str(res.get("model") or norm_cfg["model"]),
                now_iso,
            ),
        )
        refined += 1

    if refined > 0:
        conn.commit()

    return {
        "ok": failed == 0 or refined > 0,
        "processed": processed,
        "refined": refined,
        "failed": failed,
        "remaining_candidates": max(0, len(rows) - processed),
        "errors": errors,
    }
