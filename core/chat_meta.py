from __future__ import annotations

import json
import os
import re
import sqlite3
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

_WIN_PATH_RE = re.compile(r"([A-Za-z]:\\[^\"'\n\r\t,;<>|*?\]]{2,220})")
_GITDIR_WORKTREE_RE = re.compile(r"gitdir:\s*(.+)", re.IGNORECASE)


def _clean_title(title: str | None, summary: str | None = None) -> str:
    t = str(title or "").strip()
    if t and not t.startswith("<"):
        return t[:140]
    s = str(summary or "").strip()
    if s and not s.startswith("<"):
        first_line = s.splitlines()[0].strip()
        return first_line[:140]
    return ""


def _ls_post(method: str, body: dict[str, object], timeout: float = 1.5) -> dict[str, object] | None:
    """Call official product.v1.ConversationService when LS env vars are available."""
    addr = os.environ.get("ANTIGRAVITY_LS_ADDRESS", "").strip()
    tok = os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "").strip()
    if not addr or not tok:
        return None
    url = f"http://{addr}/product.v1.ConversationService/{method}"
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            "x-antigravity-csrf-token": tok,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            return data if isinstance(data, dict) else None
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, ValueError):
        return None


_UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


def fetch_conversation_title(conversation_id: str, timeout: float = 0.8) -> str:
    """Fetch user-visible title or summary for a single conversation via official ConversationService."""
    cid = str(conversation_id or "").strip()
    if not cid or not _UUID_RE.match(cid):
        return ""
    data = _ls_post("GetConversation", {"conversationId": cid}, timeout=timeout)
    if not data:
        return ""
    conv = data.get("conversation") if isinstance(data.get("conversation"), dict) else data
    if not isinstance(conv, dict):
        return ""
    ann = conv.get("annotations") if isinstance(conv.get("annotations"), dict) else {}
    st = conv.get("state") if isinstance(conv.get("state"), dict) else {}
    return _clean_title(ann.get("title"), st.get("summary"))


def fetch_all_conversation_titles(max_pages: int = 5, timeout: float = 2.0) -> dict[str, str]:
    """Fetch titles for local conversations via official ConversationService/ListConversations."""
    titles: dict[str, str] = {}
    page_token = ""
    for _ in range(max_pages):
        req_body: dict[str, object] = {"pageSize": 100, "includeArchived": True}
        if page_token:
            req_body["pageToken"] = page_token
        data = _ls_post("ListConversations", req_body, timeout=timeout)
        if not data:
            break
        convs = data.get("conversations")
        if not isinstance(convs, list):
            break
        for conv in convs:
            if not isinstance(conv, dict):
                continue
            cid = str(conv.get("id") or "").strip()
            if not cid:
                continue
            ann = conv.get("annotations") if isinstance(conv.get("annotations"), dict) else {}
            st = conv.get("state") if isinstance(conv.get("state"), dict) else {}
            title = _clean_title(ann.get("title"), st.get("summary"))
            if title:
                titles[cid] = title
        next_tok = str(data.get("nextPageToken") or "").strip()
        if not next_tok:
            break
        page_token = next_tok
    return titles


def detect_repo_from_path(raw_path: str | Path | None) -> str:
    """Resolve the git repository name for a file or directory path (supports git worktrees)."""
    if not raw_path:
        return ""
    try:
        p = Path(str(raw_path).strip().strip('"').strip("'"))
    except (OSError, ValueError):
        return ""

    # Walk up even if the leaf file no longer exists
    cur = p
    for _ in range(10):
        try:
            git_marker = cur / ".git"
            if git_marker.is_dir():
                return cur.name
            if git_marker.is_file():
                text = git_marker.read_text(encoding="utf-8", errors="ignore")
                m = _GITDIR_WORKTREE_RE.search(text)
                if m:
                    gd = Path(m.group(1).strip())
                    # e.g. C:\dev\Hemo\.git\worktrees\branch-name -> Hemo
                    for ancestor in [gd, *gd.parents]:
                        if ancestor.name == ".git" and ancestor.parent.name:
                            return ancestor.parent.name
                return cur.name
        except OSError:
            pass
        if cur.parent == cur:
            break
        cur = cur.parent
    return ""


def infer_repo_from_transcript(transcript_path: Path, max_lines: int = 1200) -> str:
    """Infer the primary git repository name touched by tool calls in transcript.jsonl."""
    if not transcript_path.is_file():
        return ""
    counts: Counter[str] = Counter()
    cache: dict[str, str] = {}
    try:
        with transcript_path.open("r", encoding="utf-8", errors="ignore") as fh:
            for idx, line in enumerate(fh):
                if idx >= max_lines:
                    break
                if ":\\" not in line and ":/" not in line:
                    continue
                if "PLANNER_RESPONSE" not in line:
                    continue
                # Extract candidate Windows paths from tool_calls
                norm_line = line.replace("\\\\", "\\")
                for m in _WIN_PATH_RE.finditer(norm_line):
                    raw = m.group(1)
                    if "\\.gemini\\antigravity\\brain\\" in raw.lower():
                        continue
                    # Normalize to parent folder to maximize cache hits
                    key = raw.rsplit("\\", 1)[0] if "\\" in raw else raw
                    if key not in cache:
                        cache[key] = detect_repo_from_path(key)
                    repo = cache[key]
                    if repo:
                        counts[repo] += 1
    except OSError:
        return ""
    if not counts:
        return ""
    return counts.most_common(1)[0][0]


def sync_sessions_metadata(
    conn: sqlite3.Connection,
    brain_dir: Path | None = None,
) -> dict[str, int]:
    """Backfill chat_title and repo_name on existing sessions using ConversationService + transcripts."""
    titles_map = fetch_all_conversation_titles()
    rows = conn.execute(
        "SELECT conversation_id, project_name, chat_title, repo_name FROM sessions WHERE is_subagent = 0"
    ).fetchall()
    updated_titles = 0
    updated_repos = 0
    for r in rows:
        cid = str(r["conversation_id"])
        cur_title = str(r["chat_title"] or "").strip()
        cur_repo = str(r["repo_name"] or "").strip()
        cur_proj = str(r["project_name"] or "").strip()

        new_title = cur_title or titles_map.get(cid, "")
        if not new_title:
            new_title = fetch_conversation_title(cid, timeout=0.5)

        new_repo = cur_repo
        if not new_repo and brain_dir is not None:
            tr_path = brain_dir / cid / ".system_generated" / "logs" / "transcript.jsonl"
            new_repo = infer_repo_from_transcript(tr_path)

        if not new_repo and cur_proj:
            # If project_name matches a known repo folder, use as fallback
            new_repo = ""

        if (new_title and new_title != cur_title) or (new_repo and new_repo != cur_repo):
            conn.execute(
                """
                UPDATE sessions
                SET chat_title = COALESCE(NULLIF(?, ''), chat_title),
                    repo_name = COALESCE(NULLIF(?, ''), repo_name)
                WHERE conversation_id = ?
                """,
                (new_title, new_repo, cid),
            )
            if new_title and new_title != cur_title:
                updated_titles += 1
            if new_repo and new_repo != cur_repo:
                updated_repos += 1
    conn.commit()
    return {"updated_titles": updated_titles, "updated_repos": updated_repos}
