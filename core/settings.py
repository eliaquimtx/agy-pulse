from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

from core.paths import get_settings_path

_SECRET_ENTROPY = b"agy-pulse-llm-refiner-v1"
_DPAPI_PREFIX = "dpapi:"
_KEYCHAIN_PREFIX = "keychain:"
_KEYCHAIN_SERVICE = "agy-pulse-llm-refiner"
_KEYCHAIN_ACCOUNT = "agy-pulse"
_OBF_PREFIX = "obf1:"


def mask_secret(secret: str) -> str:
    """Return a non-reversible visual hint like 'AIza••••wXYZ' for UI display."""
    clean = str(secret or "").strip()
    if not clean:
        return ""
    if len(clean) <= 8:
        return "••••"
    return f"{clean[:4]}••••{clean[-4:]}"


def _derive_obf_keystream(salt: bytes, length: int) -> bytes:
    user_seed = (
        os.environ.get("USERNAME")
        or os.environ.get("USER")
        or str(Path.home())
    ).encode("utf-8", errors="ignore")
    out = bytearray()
    counter = 0
    while len(out) < length:
        digest = hashlib.sha256(
            _SECRET_ENTROPY + user_seed + salt + counter.to_bytes(4, "big")
        ).digest()
        out.extend(digest)
        counter += 1
    return bytes(out[:length])


def _dpapi_protect(raw: bytes) -> bytes | None:
    if os.name != "nt":
        return None
    try:
        class _DATA_BLOB(ctypes.Structure):
            _fields_ = [
                ("cbData", ctypes.c_uint32),
                ("pbData", ctypes.POINTER(ctypes.c_char)),
            ]

        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        in_buf = ctypes.create_string_buffer(raw, len(raw))
        ent_buf = ctypes.create_string_buffer(_SECRET_ENTROPY, len(_SECRET_ENTROPY))
        in_blob = _DATA_BLOB(len(raw), ctypes.cast(in_buf, ctypes.POINTER(ctypes.c_char)))
        ent_blob = _DATA_BLOB(
            len(_SECRET_ENTROPY), ctypes.cast(ent_buf, ctypes.POINTER(ctypes.c_char))
        )
        out_blob = _DATA_BLOB()
        ok = crypt32.CryptProtectData(
            ctypes.byref(in_blob),
            "agy-pulse",
            ctypes.byref(ent_blob),
            None,
            None,
            0x01,  # CRYPTPROTECT_UI_FORBIDDEN
            ctypes.byref(out_blob),
        )
        if not ok:
            return None
        try:
            return ctypes.string_at(out_blob.pbData, out_blob.cbData)
        finally:
            kernel32.LocalFree(out_blob.pbData)
    except Exception:
        return None


def _dpapi_unprotect(cipher: bytes) -> bytes | None:
    if os.name != "nt":
        return None
    try:
        class _DATA_BLOB(ctypes.Structure):
            _fields_ = [
                ("cbData", ctypes.c_uint32),
                ("pbData", ctypes.POINTER(ctypes.c_char)),
            ]

        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        in_buf = ctypes.create_string_buffer(cipher, len(cipher))
        ent_buf = ctypes.create_string_buffer(_SECRET_ENTROPY, len(_SECRET_ENTROPY))
        in_blob = _DATA_BLOB(len(cipher), ctypes.cast(in_buf, ctypes.POINTER(ctypes.c_char)))
        ent_blob = _DATA_BLOB(
            len(_SECRET_ENTROPY), ctypes.cast(ent_buf, ctypes.POINTER(ctypes.c_char))
        )
        out_blob = _DATA_BLOB()
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(in_blob),
            None,
            ctypes.byref(ent_blob),
            None,
            None,
            0x01,  # CRYPTPROTECT_UI_FORBIDDEN
            ctypes.byref(out_blob),
        )
        if not ok:
            return None
        try:
            return ctypes.string_at(out_blob.pbData, out_blob.cbData)
        finally:
            kernel32.LocalFree(out_blob.pbData)
    except Exception:
        return None


def _keychain_set(secret: str) -> bool:
    if sys.platform != "darwin":
        return False
    try:
        proc = subprocess.run(
            [
                "/usr/bin/security",
                "add-generic-password",
                "-U",
                "-a",
                _KEYCHAIN_ACCOUNT,
                "-s",
                _KEYCHAIN_SERVICE,
                "-w",
                secret,
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return proc.returncode == 0
    except Exception:
        return False


def _keychain_get() -> str | None:
    if sys.platform != "darwin":
        return None
    try:
        proc = subprocess.run(
            [
                "/usr/bin/security",
                "find-generic-password",
                "-a",
                _KEYCHAIN_ACCOUNT,
                "-s",
                _KEYCHAIN_SERVICE,
                "-w",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode != 0:
            return None
        return (proc.stdout or "").strip()
    except Exception:
        return None


def _keychain_delete() -> None:
    if sys.platform != "darwin":
        return
    try:
        subprocess.run(
            [
                "/usr/bin/security",
                "delete-generic-password",
                "-a",
                _KEYCHAIN_ACCOUNT,
                "-s",
                _KEYCHAIN_SERVICE,
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except Exception:
        pass


def protect_secret(plaintext: str) -> str:
    """Encrypt (Windows DPAPI / macOS Keychain) or obfuscate a local user API key before saving."""
    clean = str(plaintext or "").strip()
    if not clean:
        return ""
    if sys.platform == "darwin":
        if _keychain_set(clean):
            return _KEYCHAIN_PREFIX + _KEYCHAIN_SERVICE
    elif sys.platform == "win32":
        raw = clean.encode("utf-8")
        dpapi_bytes = _dpapi_protect(raw)
        if dpapi_bytes is not None:
            return _DPAPI_PREFIX + base64.b64encode(dpapi_bytes).decode("ascii")
    raw = clean.encode("utf-8")
    salt = secrets.token_bytes(12)
    ks = _derive_obf_keystream(salt, len(raw))
    xored = bytes(a ^ b for a, b in zip(raw, ks))
    return _OBF_PREFIX + base64.b64encode(salt + xored).decode("ascii")


def unprotect_secret(encoded: str) -> str:
    """Decrypt/de-obfuscate a secret previously protected with protect_secret."""
    token = str(encoded or "").strip()
    if not token:
        return ""
    try:
        if token.startswith(_KEYCHAIN_PREFIX):
            plain_kc = _keychain_get()
            return plain_kc if plain_kc is not None else ""
        if token.startswith(_DPAPI_PREFIX):
            raw_cipher = base64.b64decode(token[len(_DPAPI_PREFIX) :].encode("ascii"))
            plain = _dpapi_unprotect(raw_cipher)
            return plain.decode("utf-8").strip() if plain is not None else ""
        if token.startswith(_OBF_PREFIX):
            blob = base64.b64decode(token[len(_OBF_PREFIX) :].encode("ascii"))
            if len(blob) <= 12:
                return ""
            salt, cipher = blob[:12], blob[12:]
            ks = _derive_obf_keystream(salt, len(cipher))
            plain = bytes(a ^ b for a, b in zip(cipher, ks))
            return plain.decode("utf-8").strip()
    except Exception:
        return ""
    return ""


def sanitize_settings_for_ui(cfg: dict[str, object]) -> dict[str, object]:
    """Return a deep copy of settings with API key secrets stripped and replaced by safe metadata."""
    safe = _deep_merge_dict(cfg, {})
    pred = safe.get("predictor")
    if isinstance(pred, dict):
        ref = pred.get("llmRefiner")
        if isinstance(ref, dict):
            enc = str(ref.pop("apiKeyEncrypted", "") or "").strip()
            ref.pop("apiKey", None)
            ref.pop("clearApiKey", None)
            hint = str(ref.get("apiKeyHint") or "").strip()
            env_name = str(ref.get("apiKeyEnvVar") or "GEMINI_API_KEY").strip()
            env_present = bool(env_name and os.environ.get(env_name, "").strip())
            has_saved = bool(enc)
            if has_saved:
                if enc.startswith(_DPAPI_PREFIX):
                    storage = "dpapi"
                elif enc.startswith(_KEYCHAIN_PREFIX):
                    storage = "keychain"
                else:
                    storage = "obfuscated"
            elif env_present:
                storage = "env"
            else:
                storage = "none"
            ref["hasApiKey"] = has_saved
            ref["apiKeyHint"] = hint if has_saved else ""
            ref["apiKeyStorage"] = storage
            ref["envKeyPresent"] = env_present
    bench = safe.get("benchmarks")
    if isinstance(bench, dict):
        aa_enc = str(bench.pop("artificialAnalysisApiKeyEncrypted", "") or "").strip()
        bench.pop("artificialAnalysisApiKey", None)
        bench.pop("clearArtificialAnalysisApiKey", None)
        aa_hint = str(bench.get("artificialAnalysisApiKeyHint") or "").strip()
        aa_env = bool(os.environ.get("ARTIFICIAL_ANALYSIS_API_KEY", "").strip())
        aa_has = bool(aa_enc)
        bench["hasArtificialAnalysisKey"] = aa_has
        bench["artificialAnalysisApiKeyHint"] = aa_hint if aa_has else ""
        bench["artificialAnalysisEnvPresent"] = aa_env
    return safe


def resolve_artificial_analysis_api_key(cfg: dict[str, object] | None = None) -> str:
    """Resolve user Artificial Analysis API key (encrypted settings first, then env var)."""
    loaded = cfg if isinstance(cfg, dict) else load_settings()
    bench = loaded.get("benchmarks")
    if isinstance(bench, dict):
        enc = str(bench.get("artificialAnalysisApiKeyEncrypted") or "").strip()
        if enc:
            dec = unprotect_secret(enc)
            if dec:
                return dec
    return os.environ.get("ARTIFICIAL_ANALYSIS_API_KEY", "").strip()

DEFAULT_NOTIFICATION_SETTINGS: dict[str, object] = {
    "enabled": True,
    "showToastCards": True,
    "toastDurationSec": 8,
    "soundEnabled": False,
    "soundPreset": "double",
    "soundVolume": 0.55,
    "osNotificationsEnabled": True,
    "osSoundEnabled": True,
    "quietHoursEnabled": False,
    "quietHoursStart": "22:00",
    "quietHoursEnd": "08:00",
    "categories": {
        "modelMismatch": True,
        "quotaLow": True,
        "quotaAnomaly": True,
        "contextCompact": True,
        "calibrationStale": True,
        "matrixExpired": False,
        "quotaRunwayRisk": True,
        "quotaSurplus": True,
        "contextForecast": True,
        "reworkLoopRisk": True,
        "modelHealthDrift": True,
        "accountRotation": True,
    },
    "toastCategories": [
        "quotaAnomaly",
        "quotaLow",
        "reworkLoopRisk",
        "modelHealthDrift",
        "accountRotation",
    ],
    "thresholds": {
        "quota5hWarnPct": 25,
        "quota5hCriticalPct": 10,
        "quotaWeeklyWarnPct": 20,
        "contextWarnPct": 75,
        "calibrationStaleHours": 12,
        "runwayBreachProbWarnPct": 65,
        "surplusMinPct": 20,
        "surplusMaxHoursToReset": 2.0,
        "contextForecastTurns": 3,
        "reworkRiskWarnScore": 70,
    },
    "predictiveToastPolicy": "high_only",
    "predictiveSoundEnabled": False,
}

VALID_APP_MODES: tuple[str, ...] = ("simples", "completo", "avancado")
VALID_BLOCK_VARIANTS: tuple[str, ...] = ("compact", "full")
VALID_TOOLTIP_TRIGGERS: tuple[str, ...] = ("card_hover", "icon_hover", "icon_click")


def normalize_ui_prefs(raw: object) -> dict[str, object]:
    """Normalize uiPrefs (appMode + simples.blocks + tooltips) while preserving unrelated keys."""
    src: dict[str, object] = dict(raw) if isinstance(raw, dict) else {}
    mode_raw = str(src.get("appMode") or "").strip().lower()
    src["appMode"] = mode_raw if mode_raw in VALID_APP_MODES else "simples"

    simples_raw = src.get("simples")
    simples: dict[str, object] = dict(simples_raw) if isinstance(simples_raw, dict) else {}
    blocks_raw = simples.get("blocks")
    clean_blocks: list[dict[str, object]] = []
    seen: set[str] = set()
    if isinstance(blocks_raw, list):
        for item in blocks_raw:
            if not isinstance(item, dict):
                continue
            bid = str(item.get("id") or "").strip()
            if not bid or bid in seen:
                continue
            seen.add(bid)
            variant_raw = str(item.get("variant") or "").strip().lower()
            variant = variant_raw if variant_raw in VALID_BLOCK_VARIANTS else "full"
            clean_blocks.append(
                {
                    "id": bid,
                    "enabled": bool(item.get("enabled", True)),
                    "variant": variant,
                }
            )
    simples["blocks"] = clean_blocks
    src["simples"] = simples

    tt_raw = src.get("tooltips")
    tt_src: dict[str, object] = dict(tt_raw) if isinstance(tt_raw, dict) else {}
    trig_raw = str(tt_src.get("trigger") or "").strip().lower()
    trigger = trig_raw if trig_raw in VALID_TOOLTIP_TRIGGERS else "card_hover"
    disabled_raw = tt_src.get("disabledKeys")
    clean_disabled: list[str] = []
    seen_tt: set[str] = set()
    if isinstance(disabled_raw, list):
        for k in disabled_raw:
            ks = str(k or "").strip()
            if not ks or ks in seen_tt:
                continue
            seen_tt.add(ks)
            clean_disabled.append(ks)
    src["tooltips"] = {
        "enabled": bool(tt_src.get("enabled", True)),
        "trigger": trigger,
        "disabledKeys": clean_disabled,
    }
    return src


DEFAULT_SETTINGS: dict[str, object] = {
    "inlineFooterMode": "always",
    "autoLaunchPopup": True,
    "globalHotkeyEnabled": True,
    "globalHotkey": "Ctrl+Alt+P",
    "idleCutoffMinutes": 10,
    "activeAccountId": None,
    "baselineModelId": "gemini-4-neon-high",
    "contextBudgetTokens": 256_000,
    "lambdaProfile": "auto",
    "poolPreference": "gemini_first",
    "circuitBreakerAgentNudge": True,
    "stopEscalateNudgeEnabled": False,
    "snoozedConversations": {},
    "proactiveNotificationMode": "always",
    "cliEmailAccountMap": {},
    "popupMode": "full",
    "popupPosition": {},
    "themeMode": "dark",
    "notifications": DEFAULT_NOTIFICATION_SETTINGS,
    "predictor": {
        "llmRefiner": {
            "enabled": False,
            "mode": "on_demand",
            "provider": "ollama",
            "endpoint": "http://127.0.0.1:11434",
            "model": "qwen2.5:3b",
            "reasoningEffort": "auto",
            "apiKeyEnvVar": "GEMINI_API_KEY",
            "apiKeyEncrypted": "",
            "apiKeyHint": "",
            "timeoutSec": 15.0,
        },
    },
    "benchmarks": {
        "artificialAnalysisEnabled": True,
        "artificialAnalysisApiKeyEncrypted": "",
        "artificialAnalysisApiKeyHint": "",
    },
    "uiPrefs": {
        "appMode": "completo",
        "simples": {
            "blocks": [
                {"id": "hoje_accounts_runway", "enabled": True, "variant": "full"},
                {"id": "hoje_chat_context", "enabled": True, "variant": "compact"},
                {"id": "planejar_simulator", "enabled": True, "variant": "full"},
                {"id": "hoje_actions_now", "enabled": True, "variant": "full"},
                {"id": "hoje_kpis", "enabled": False, "variant": "compact"},
                {"id": "hoje_concurrency", "enabled": False, "variant": "full"},
                {"id": "hoje_recent_tasks", "enabled": False, "variant": "full"},
                {"id": "planejar_pareto", "enabled": False, "variant": "full"},
                {"id": "planejar_cycles", "enabled": False, "variant": "compact"},
                {"id": "planejar_ai_history", "enabled": False, "variant": "full"},
                {"id": "historico_evolution", "enabled": False, "variant": "full"},
                {"id": "contas_timeline", "enabled": False, "variant": "full"},
                {"id": "contas_calibrations", "enabled": False, "variant": "full"},
                {"id": "diag_chat_consultant", "enabled": False, "variant": "full"},
                {"id": "diag_quota_breakdown", "enabled": False, "variant": "full"},
                {"id": "diag_performance", "enabled": False, "variant": "full"},
                {"id": "diag_habits", "enabled": False, "variant": "full"},
            ],
        },
        "tooltips": {
            "enabled": True,
            "trigger": "icon_hover",
            "disabledKeys": [],
        },
    },
}


def _deep_merge_dict(base: dict[str, object], override: dict[str, object]) -> dict[str, object]:
    out: dict[str, object] = {}
    for k, v in base.items():
        if isinstance(v, dict):
            out[k] = _deep_merge_dict(v, {})
        else:
            out[k] = v
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge_dict(out[k], v)  # type: ignore[arg-type]
        else:
            out[k] = v
    return out


def load_settings(path: Path | None = None) -> dict[str, object]:
    target = path if path is not None else get_settings_path()
    merged = _deep_merge_dict(DEFAULT_SETTINGS, {})
    if not target.exists():
        merged["uiPrefs"] = normalize_ui_prefs(merged.get("uiPrefs"))
        return merged
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            merged = _deep_merge_dict(merged, raw)
    except (OSError, json.JSONDecodeError):
        merged["uiPrefs"] = normalize_ui_prefs(merged.get("uiPrefs"))
        return merged
    merged["uiPrefs"] = normalize_ui_prefs(merged.get("uiPrefs"))
    return merged


def _prepare_patch_secrets(patch: dict[str, object]) -> dict[str, object]:
    """Intercept llmRefiner.apiKey / clearApiKey so raw keys are never written to disk."""
    clean = _deep_merge_dict(patch, {})
    pred = clean.get("predictor")
    if isinstance(pred, dict):
        ref = pred.get("llmRefiner")
        if isinstance(ref, dict):
            clear_flag = bool(ref.pop("clearApiKey", False))
            raw_key = ref.pop("apiKey", None)
            # Strip read-only UI metadata if echoed back
            ref.pop("hasApiKey", None)
            ref.pop("apiKeyStorage", None)
            ref.pop("envKeyPresent", None)
            if clear_flag:
                _keychain_delete()
                ref["apiKeyEncrypted"] = ""
                ref["apiKeyHint"] = ""
            elif isinstance(raw_key, str) and raw_key.strip():
                secret_val = raw_key.strip()
                ref["apiKeyEncrypted"] = protect_secret(secret_val)
                ref["apiKeyHint"] = mask_secret(secret_val)
    bench = clean.get("benchmarks")
    if isinstance(bench, dict):
        clear_aa = bool(bench.pop("clearArtificialAnalysisApiKey", False))
        raw_aa = bench.pop("artificialAnalysisApiKey", None)
        bench.pop("hasArtificialAnalysisKey", None)
        bench.pop("artificialAnalysisEnvPresent", None)
        if clear_aa:
            bench["artificialAnalysisApiKeyEncrypted"] = ""
            bench["artificialAnalysisApiKeyHint"] = ""
        elif isinstance(raw_aa, str) and raw_aa.strip():
            aa_val = raw_aa.strip()
            bench["artificialAnalysisApiKeyEncrypted"] = protect_secret(aa_val)
            bench["artificialAnalysisApiKeyHint"] = mask_secret(aa_val)
    return clean


def save_settings(
    patch: dict[str, object], path: Path | None = None
) -> dict[str, object]:
    target = path if path is not None else get_settings_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    current = load_settings(target)
    safe_patch = _prepare_patch_secrets(patch)
    current = _deep_merge_dict(current, safe_patch)
    # Normalize uiPrefs defensively without touching popupMode
    current["uiPrefs"] = normalize_ui_prefs(current.get("uiPrefs"))
    # Remove cleared entries (empty/None) from snoozedConversations map
    if isinstance(current.get("snoozedConversations"), dict):
        current["snoozedConversations"] = {
            str(k): v
            for k, v in current["snoozedConversations"].items()  # type: ignore[union-attr]
            if v
        }
    # Guarantee no plaintext apiKey ever remains in current
    pred_cur = current.get("predictor")
    if isinstance(pred_cur, dict) and isinstance(pred_cur.get("llmRefiner"), dict):
        pred_cur["llmRefiner"].pop("apiKey", None)  # type: ignore[union-attr]
        pred_cur["llmRefiner"].pop("clearApiKey", None)  # type: ignore[union-attr]
    bench_cur = current.get("benchmarks")
    if isinstance(bench_cur, dict):
        bench_cur.pop("artificialAnalysisApiKey", None)
        bench_cur.pop("clearArtificialAnalysisApiKey", None)

    fd, tmp_name = tempfile.mkstemp(
        prefix=".settings-", suffix=".tmp", dir=str(target.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(current, handle, indent=2, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        last_err: OSError | None = None
        for attempt in range(5):
            try:
                os.replace(tmp_name, target)
                last_err = None
                break
            except PermissionError as exc:
                last_err = exc
                if attempt < 4:
                    import time
                    time.sleep(0.04 * (attempt + 1))
        if last_err is not None:
            raise last_err
        if os.name != "nt":
            try:
                os.chmod(target, 0o600)
            except OSError:
                pass
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return current
