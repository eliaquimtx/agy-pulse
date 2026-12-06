from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import accounts, db, paths, quota, settings

_O_SERIES_RE = re.compile(r"(?:^|[^a-z0-9])o[134](?:$|[^a-z0-9])")


def _classify_bucket(bucket_key: str) -> tuple[str, str]:
    lower = bucket_key.lower()
    is_claude_gpt = (
        "claude" in lower
        or "gpt" in lower
        or "openai" in lower
        or "anthropic" in lower
        or bool(_O_SERIES_RE.search(lower))
    )
    pool = "claude_gpt" if is_claude_gpt else "gemini"
    if "5h" in lower:
        window_type = "5h"
    elif "week" in lower or "7d" in lower:
        window_type = "weekly"
    else:
        window_type = "weekly"
    return pool, window_type


def main() -> None:
    try:
        raw = sys.stdin.read()
        if not raw.strip():
            return
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            return

        db_path = paths.get_db_path()
        db.init_db(db_path)

        cfg = settings.load_settings()
        email_map = cfg.get("cliEmailAccountMap")
        conn = db.connect(db_path)
        try:
            # App Desktop owns active account; CLI maps its email hash without switching App account.
            email = str(payload.get("email") or "").strip().lower()
            email_hash = (
                hashlib.sha256(email.encode("utf-8")).hexdigest()[:12]
                if email
                else ""
            )
            mapped_acc = (
                str(email_map.get(email_hash) or "").strip()
                if isinstance(email_map, dict) and email_hash
                else ""
            )
            if mapped_acc:
                acc_exists = conn.execute(
                    "SELECT 1 FROM accounts WHERE id = ?",
                    (mapped_acc,),
                ).fetchone()
                if not acc_exists:
                    mapped_acc = ""
            account_id = mapped_acc or accounts.get_active_account_id(conn)

            quota_map = payload.get("quota")
            quota_parts: list[str] = []
            if isinstance(quota_map, dict):
                for bucket_key, bucket_val in quota_map.items():
                    if not isinstance(bucket_val, dict):
                        continue
                    rem = bucket_val.get("remaining_fraction")
                    if rem is None:
                        continue
                    rem_f = float(rem)
                    reset_time_str = str(bucket_val.get("reset_time")) if bucket_val.get("reset_time") else None
                    pool, window_type = _classify_bucket(str(bucket_key))
                    # O QUE FAZ: Deduplica snapshots identicos consecutivos do mesmo (account, pool, window)
                    last_snap = conn.execute(
                        "SELECT remaining_fraction, reset_time FROM quota_snapshots "
                        "WHERE account_id = ? AND pool = ? AND window_type = ? "
                        "ORDER BY ts DESC, id DESC LIMIT 1",
                        (account_id, pool, window_type),
                    ).fetchone()
                    is_dup = (
                        last_snap is not None
                        and abs(float(last_snap["remaining_fraction"]) - rem_f) < 0.0005
                        and (last_snap["reset_time"] or None) == reset_time_str
                    )
                    if not is_dup:
                        quota.record_snapshot(
                            conn=conn,
                            account_id=account_id,
                            pool=pool,
                            window_type=window_type,
                            remaining_fraction=rem_f,
                            source="cli_statusline",
                            reset_time=reset_time_str,
                        )
                    quota_parts.append(f"{bucket_key}:{rem_f * 100:.1f}%")

            model_info = payload.get("model")
            model_label = (
                str(model_info.get("display_name") or model_info.get("id") or "")
                if isinstance(model_info, dict)
                else ""
            )
            ctx_info = payload.get("context_window")
            ctx_pct = (
                float(ctx_info.get("used_percentage") or 0.0)
                if isinstance(ctx_info, dict)
                else 0.0
            )
            cost_info = payload.get("cost")
            cost_usd = (
                float(cost_info.get("total_usd") or 0.0)
                if isinstance(cost_info, dict)
                else 0.0
            )

            parts = [p for p in [model_label, f"ctx {ctx_pct:.1f}%", *quota_parts] if p]
            if cost_usd > 0:
                parts.append(f"${cost_usd:.2f}")
            if email_hash:
                parts.append(f"#{email_hash[:6]}")
            print(" | ".join(parts))
        finally:
            conn.close()
    except Exception:
        print("agy-pulse: statusline unavailable")


if __name__ == "__main__":
    main()
