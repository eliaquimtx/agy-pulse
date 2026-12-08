from __future__ import annotations

import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

from core import paths

_WINDOW_DAYS: dict[str, int] = {
    "24h": 1,
    "1d": 1,
    "7d": 7,
    "30d": 30,
    "90d": 90,
}

_FRAC_RE = re.compile(r"(\.\d{6})\d+")


def normalize_rtk_path(path_str: str) -> str:
    """Normalize Windows UNC (\\\\?\\) and POSIX paths for cross-DB comparison."""
    s = str(path_str or "").strip()
    if not s:
        return ""
    if s.startswith("\\\\?\\") or s.startswith("//?/"):
        s = s[4:]
    s = os.path.normcase(s).replace("\\", "/")
    return s.rstrip("/")


def _parse_ts_epoch(ts_str: str) -> float | None:
    s = str(ts_str or "").strip()
    if not s:
        return None
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    s = _FRAC_RE.sub(r"\1", s)
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return None


def _format_rtk_utc_bound(dt_or_iso: datetime | str) -> str:
    """Format UTC bound as YYYY-MM-DDTHH:MM:SS.000000+00:00 (no trailing Z)."""
    if isinstance(dt_or_iso, str):
        ep = _parse_ts_epoch(dt_or_iso)
        if ep is None:
            return "1970-01-01T00:00:00.000000+00:00"
        dt = datetime.fromtimestamp(ep, tz=timezone.utc)
    else:
        dt = dt_or_iso.astimezone(timezone.utc) if dt_or_iso.tzinfo else dt_or_iso.replace(tzinfo=timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000000+00:00")


def _resolve_rtk_paths(rtk_dir: Path | None = None) -> dict[str, Path]:
    if rtk_dir is not None:
        base = Path(rtk_dir).expanduser()
        return {"history": base / "history.db", "recall": base / "recall.db"}
    return paths.get_rtk_db_paths()


def _connect_ro(db_path: Path) -> sqlite3.Connection | None:
    if not db_path.exists() or not db_path.is_file():
        return None
    try:
        posix = db_path.resolve().as_posix()
        encoded = quote(posix, safe="/:")
        uri = f"file:{encoded}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=0.5)
        conn.row_factory = sqlite3.Row
        return conn
    except sqlite3.Error:
        return None


def _table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    try:
        rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
        return {str(r["name"]) for r in rows}
    except sqlite3.Error:
        return set()


def _cmd_family(cmd: str) -> str:
    parts = str(cmd or "").strip().split()
    if not parts:
        return "unknown"
    if parts[0].lower() == "rtk" and len(parts) > 1:
        parts = parts[1:]
    if len(parts) >= 2 and parts[0].lower() in ("git", "npm", "pnpm", "yarn", "cargo", "docker", "kubectl", "gh", "python", "pytest"):
        return f"{parts[0].lower()} {parts[1].lower()}"
    return parts[0].lower()


def get_rtk_summary(
    window: str = "7d",
    *,
    since_iso: str | None = None,
    rtk_dir: Path | None = None,
) -> dict[str, object]:
    """Read-only summary of RTK history.db and recall.db with honest net accounting."""
    db_paths = _resolve_rtk_paths(rtk_dir)
    hist_conn = _connect_ro(db_paths["history"])
    if hist_conn is None:
        return {
            "available": False,
            "commands_count": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "net_saved_tokens": 0,
            "positive_saved_tokens": 0,
            "negative_saved_tokens": 0,
            "negative_commands_count": 0,
            "top_negative_families": [],
            "parse_failures_count": 0,
            "recall_stats": [],
        }

    bound_iso: str | None = None
    if since_iso:
        bound_iso = _format_rtk_utc_bound(since_iso)
    elif window in _WINDOW_DAYS:
        dt = datetime.now(timezone.utc) - timedelta(days=_WINDOW_DAYS[window])
        bound_iso = _format_rtk_utc_bound(dt)

    commands_count = 0
    input_tokens = 0
    output_tokens = 0
    net_saved_tokens = 0
    positive_saved_tokens = 0
    negative_saved_tokens = 0
    negative_commands_count = 0
    neg_by_family: dict[str, list[int]] = {}
    parse_failures_count = 0

    try:
        cmd_cols = _table_columns(hist_conn, "commands")
        if {"timestamp", "saved_tokens"}.issubset(cmd_cols):
            has_orig = "original_cmd" in cmd_cols
            has_inp = "input_tokens" in cmd_cols
            has_out = "output_tokens" in cmd_cols
            orig_col = "original_cmd" if has_orig else "'' AS original_cmd"
            inp_col = "input_tokens" if has_inp else "0 AS input_tokens"
            out_col = "output_tokens" if has_out else "0 AS output_tokens"
            sel = f"SELECT {orig_col}, {inp_col}, {out_col}, saved_tokens FROM commands"
            params: tuple[object, ...] = ()
            if bound_iso is not None:
                sel += " WHERE timestamp >= ?"
                params = (bound_iso,)
            for row in hist_conn.execute(sel, params).fetchall():
                commands_count += 1
                inp = int(row["input_tokens"] or 0)
                out = int(row["output_tokens"] or 0)
                sav = int(row["saved_tokens"] or 0)
                input_tokens += inp
                output_tokens += out
                net_saved_tokens += sav
                if sav >= 0:
                    positive_saved_tokens += sav
                else:
                    negative_saved_tokens += sav
                    negative_commands_count += 1
                    fam = _cmd_family(str(row["original_cmd"] or ""))
                    if fam not in neg_by_family:
                        neg_by_family[fam] = [0, 0]
                    neg_by_family[fam][0] += 1
                    neg_by_family[fam][1] += sav

        pf_cols = _table_columns(hist_conn, "parse_failures")
        if "timestamp" in pf_cols:
            if bound_iso is not None:
                parse_failures_count = int(
                    hist_conn.execute(
                        "SELECT COUNT(*) FROM parse_failures WHERE timestamp >= ?",
                        (bound_iso,),
                    ).fetchone()[0]
                )
            else:
                parse_failures_count = int(
                    hist_conn.execute("SELECT COUNT(*) FROM parse_failures").fetchone()[0]
                )
    except sqlite3.Error:
        pass
    finally:
        hist_conn.close()

    top_negative = [
        {"family": fam, "count": cnt, "net_saved_tokens": net_sav}
        for fam, (cnt, net_sav) in sorted(
            neg_by_family.items(), key=lambda kv: kv[1][1]
        )[:8]
    ]

    recall_stats: list[dict[str, object]] = []
    rec_conn = _connect_ro(db_paths["recall"])
    if rec_conn is not None:
        try:
            rs_cols = _table_columns(rec_conn, "recall_stats")
            if {"slug", "elisions", "recalls"}.issubset(rs_cols):
                mode_col = "mode" if "mode" in rs_cols else "'' AS mode"
                for r in rec_conn.execute(
                    f"SELECT slug, {mode_col}, elisions, recalls FROM recall_stats ORDER BY recalls DESC"
                ).fetchall():
                    elisions = int(r["elisions"] or 0)
                    recalls = int(r["recalls"] or 0)
                    recall_stats.append(
                        {
                            "slug": str(r["slug"]),
                            "mode": str(r["mode"] or ""),
                            "elisions": elisions,
                            "recalls": recalls,
                            "recall_pct": round(100.0 * recalls / max(1, elisions), 1),
                        }
                    )
        except sqlite3.Error:
            pass
        finally:
            rec_conn.close()

    return {
        "available": True,
        "commands_count": commands_count,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "net_saved_tokens": net_saved_tokens,
        "positive_saved_tokens": positive_saved_tokens,
        "negative_saved_tokens": negative_saved_tokens,
        "negative_commands_count": negative_commands_count,
        "top_negative_families": top_negative,
        "parse_failures_count": parse_failures_count,
        "recall_stats": recall_stats,
    }


def correlate_command(
    ts_iso: str,
    project_path: str,
    cmd_head: str,
    *,
    exec_hint_sec: float | None = None,
    rtk_dir: Path | None = None,
) -> dict[str, object] | None:
    """Correlate a transcript run_command with an exact row in rtk/history.db."""
    planner_ep = _parse_ts_epoch(ts_iso)
    if planner_ep is None:
        return None
    db_paths = _resolve_rtk_paths(rtk_dir)
    conn = _connect_ro(db_paths["history"])
    if conn is None:
        return None

    norm_proj = normalize_rtk_path(project_path)
    head_low = str(cmd_head or "").strip().lower().split()[0] if str(cmd_head or "").strip() else ""
    lo_bound = _format_rtk_utc_bound(datetime.fromtimestamp(planner_ep - 5.0, tz=timezone.utc))
    hi_sec = max(300.0, float(exec_hint_sec or 0.0) + 30.0)
    hi_bound = _format_rtk_utc_bound(datetime.fromtimestamp(planner_ep + hi_sec, tz=timezone.utc))

    try:
        cols = _table_columns(conn, "commands")
        if not {"id", "timestamp", "original_cmd", "saved_tokens"}.issubset(cols):
            return None
        has_exec = "exec_time_ms" in cols
        has_proj = "project_path" in cols
        has_inp = "input_tokens" in cols
        has_out = "output_tokens" in cols
        rows = conn.execute(
            f"""
            SELECT id, timestamp, original_cmd, saved_tokens,
                   {'exec_time_ms' if has_exec else '0 AS exec_time_ms'},
                   {'project_path' if has_proj else "'' AS project_path"},
                   {'input_tokens' if has_inp else '0 AS input_tokens'},
                   {'output_tokens' if has_out else '0 AS output_tokens'}
            FROM commands
            WHERE timestamp >= ? AND timestamp <= ?
            ORDER BY timestamp ASC
            LIMIT 50
            """,
            (lo_bound, hi_bound),
        ).fetchall()

        best: tuple[float, dict[str, object]] | None = None
        for r in rows:
            end_ep = _parse_ts_epoch(str(r["timestamp"]))
            if end_ep is None:
                continue
            exec_ms = int(r["exec_time_ms"] or 0)
            est_start_ep = end_ep - (exec_ms / 1000.0)
            delta = abs(est_start_ep - planner_ep)
            if delta > 20.0:
                continue
            orig = str(r["original_cmd"] or "").strip().lower()
            if head_low and not (orig.startswith(head_low) or f" {head_low}" in orig):
                continue
            if norm_proj:
                r_proj = normalize_rtk_path(str(r["project_path"] or ""))
                if r_proj and norm_proj not in r_proj and r_proj not in norm_proj:
                    # Also allow basename match when transcript only has project_name
                    if Path(norm_proj).name != Path(r_proj).name:
                        continue
            cand = {
                "id": int(r["id"]),
                "timestamp": str(r["timestamp"]),
                "original_cmd": str(r["original_cmd"]),
                "input_tokens": int(r["input_tokens"] or 0),
                "output_tokens": int(r["output_tokens"] or 0),
                "saved_tokens": int(r["saved_tokens"] or 0),
                "exec_time_ms": exec_ms,
                "project_path": str(r["project_path"] or ""),
            }
            if best is None or delta < best[0]:
                best = (delta, cand)
        return best[1] if best is not None else None
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def count_recent_recalls(since_epoch: int, *, rtk_dir: Path | None = None) -> int:
    """Count time-windowed recalls in rtk/recall.db (for N6 anti-nudge)."""
    db_paths = _resolve_rtk_paths(rtk_dir)
    conn = _connect_ro(db_paths["recall"])
    if conn is None:
        return 0
    try:
        cols = _table_columns(conn, "recall")
        if not {"recalled", "created_at"}.issubset(cols):
            return 0
        row = conn.execute(
            "SELECT COUNT(*) FROM recall WHERE recalled > 0 AND created_at >= ?",
            (int(since_epoch),),
        ).fetchone()
        return int(row[0]) if row is not None else 0
    except sqlite3.Error:
        return 0
    finally:
        conn.close()


def get_rtk_health(*, rtk_dir: Path | None = None) -> dict[str, object]:
    """Compute RTK health status from read-only DB readability and parse_failures ratio."""
    db_paths = _resolve_rtk_paths(rtk_dir)
    hist_path = db_paths["history"]
    if not hist_path.exists():
        return {
            "available": False,
            "health_status": "not_installed",
            "health_detail": "history.db not found",
            "commands_count": 0,
            "parse_failures_count": 0,
            "parse_failure_ratio": 0.0,
        }
    summary = get_rtk_summary("7d", rtk_dir=rtk_dir)
    if not summary["available"]:
        return {
            "available": False,
            "health_status": "degraded",
            "health_detail": "history.db unreadable",
            "commands_count": 0,
            "parse_failures_count": 0,
            "parse_failure_ratio": 0.0,
        }
    cmds = int(summary["commands_count"])
    fails = int(summary["parse_failures_count"])
    ratio = round(fails / max(1, cmds + fails), 4)
    status = "degraded" if (fails >= 10 and ratio > 0.25) else "healthy"
    return {
        "available": True,
        "health_status": status,
        "health_detail": f"{cmds} cmds, {fails} parse_failures (7d)",
        "commands_count": cmds,
        "parse_failures_count": fails,
        "parse_failure_ratio": ratio,
    }
