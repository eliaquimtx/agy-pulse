from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from core import db, pricing, queries, quota, transcript


class ChatAndSubagentTrackingTests(unittest.TestCase):
    def test_extract_subagent_refs_from_prefixed_generic_content(self) -> None:
        events = [
            {
                "type": "GENERIC",
                "content": (
                    "Created At: 2026-12-06T02:00:18Z\n"
                    "Created the following subagent:\n"
                    '{\n  "conversationId": "81f25825-4f09-42e8-813b-777248795e46",\n'
                    '  "logAbsoluteUri": "file:///C:/tmp/sub.jsonl"\n}'
                ),
            }
        ]
        refs = transcript.extract_subagent_refs(events)
        self.assertEqual(len(refs), 1)
        self.assertEqual(refs[0][0], "81f25825-4f09-42e8-813b-777248795e46")

    def test_detect_parent_from_system_message_sender(self) -> None:
        events = [
            {
                "step_index": 0,
                "type": "SYSTEM_MESSAGE",
                "content": "[Message] timestamp=2026-12-06T02:00:18Z sender=2e606c62-02dd-43cb-add3-842e0b34a571 priority=HIGH",
            }
        ]
        parent = transcript.detect_parent_from_events(events)
        self.assertEqual(parent, "2e606c62-02dd-43cb-add3-842e0b34a571")

    def test_quota_history_and_tasks_explorer_include_chat_id_and_subagent_models(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "telemetry.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                # Primary chat with 1 subagent running gemini-3.5-flash-lite
                conn.execute(
                    "INSERT INTO sessions(conversation_id, is_subagent, parent_conversation_id, account_id, project_name, chat_title, repo_name, last_active_at) "
                    "VALUES ('2e606c62-02dd-43cb-add3-842e0b34a571', 0, NULL, 'acc-1', 'bloco_1', 'Integrated Plugin Development Plan', 'agy-pulse', '2026-12-06T10:10:00Z')"
                )
                conn.execute(
                    "INSERT INTO sessions(conversation_id, is_subagent, parent_conversation_id, account_id, project_name, last_active_at) "
                    "VALUES ('81f25825-4f09-42e8-813b-777248795e46', 1, '2e606c62-02dd-43cb-add3-842e0b34a571', 'acc-1', 'agy-pulse', '2026-12-06T10:05:00Z')"
                )
                # Primary task
                conn.execute(
                    "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, model_id, tier, task_archetype, usd_equivalent, project_name) "
                    "VALUES ('2e606c62-02dd-43cb-add3-842e0b34a571', 1, 'acc-1', '2026-12-06T10:02:00Z', '2026-12-06T10:08:00Z', 'gemini-4-neon-high', 'T1', 'code_edit', 0.45, 'agy-pulse')"
                )
                # Subagent task
                conn.execute(
                    "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, model_id, tier, task_archetype, usd_equivalent, project_name) "
                    "VALUES ('81f25825-4f09-42e8-813b-777248795e46', 1, 'acc-1', '2026-12-06T10:03:00Z', '2026-12-06T10:04:00Z', 'gemini-3.5-flash-lite', 'T4', 'research', 0.02, 'agy-pulse')"
                )
                # Quota snapshots bracketing the task
                conn.execute(
                    "INSERT INTO quota_snapshots(ts, account_id, pool, window_type, remaining_fraction, source) "
                    "VALUES ('2026-12-06T10:00:00Z', 'acc-1', 'gemini', '5h', 0.90, 'manual')"
                )
                conn.execute(
                    "INSERT INTO quota_snapshots(ts, account_id, pool, window_type, remaining_fraction, source) "
                    "VALUES ('2026-12-06T10:12:00Z', 'acc-1', 'gemini', '5h', 0.80, 'manual')"
                )
                conn.commit()

                hist = quota.get_calibration_history(conn, account_id="acc-1", limit=10)
                self.assertEqual(len(hist), 2)
                latest = hist[0]
                self.assertTrue(latest["has_subagents"])
                self.assertEqual(latest["subagent_models"], ["gemini-3.5-flash-lite"])
                self.assertIsNotNone(latest["primary_chat"])
                self.assertEqual(latest["primary_chat"]["conversation_id"], "2e606c62-02dd-43cb-add3-842e0b34a571")
                self.assertEqual(latest["primary_chat"]["chat_title"], "Integrated Plugin Development Plan")
                self.assertEqual(latest["primary_chat"]["project_name"], "bloco_1")
                self.assertEqual(latest["primary_chat"]["repo_name"], "agy-pulse")
                self.assertEqual(latest["primary_chat"]["chat_label"], "Integrated Plugin Development Plan")
                self.assertEqual(latest["primary_chat"]["agent_mode"], "subagents")
            finally:
                conn.close()

            exp = queries.query_tasks_explorer({"period": "all"}, db_path=db_path)
            self.assertEqual(len(exp["rows"]), 1)
            row = exp["rows"][0]
            self.assertEqual(row["conversation_id"], "2e606c62-02dd-43cb-add3-842e0b34a571")
            self.assertEqual(row["chat_short_id"], "2e606c62")
            self.assertEqual(row["chat_title"], "Integrated Plugin Development Plan")
            self.assertEqual(row["repo_name"], "agy-pulse")
            self.assertEqual(row["chat_label"], "Integrated Plugin Development Plan")
            self.assertTrue(row["has_subagents"])
            self.assertEqual(row["subagent_count"], 1)
            self.assertEqual(row["agent_mode"], "subagents")
            self.assertEqual(row["subagent_models"], ["gemini-3.5-flash-lite"])

            chat_state = queries.get_chat_state("2e606c62-02dd-43cb-add3-842e0b34a571", db_path=db_path)
            self.assertTrue(chat_state["chat_meta"]["has_subagents"])
            self.assertEqual(chat_state["chat_meta"]["subagent_models"], ["gemini-3.5-flash-lite"])

            # Explicit new conversation_id must NOT fall back to an older chat
            fresh_id = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
            fresh_state = queries.get_chat_state(fresh_id, db_path=db_path)
            self.assertEqual(fresh_state["conversation_id"], fresh_id)
            self.assertEqual(fresh_state["tasks"], [])

    def test_prompt_preview_sanitization_and_explorer_persistence(self) -> None:
        raw = (
            "<CONTEXT_SUMMARY>old summary</CONTEXT_SUMMARY>\n"
            "<USER_REQUEST>\nCorrigir auth usando token=supersecret12345 e sk-1234567890abcdef123456\n"
            "</USER_REQUEST>\n<ADDITIONAL_METADATA>time</ADDITIONAL_METADATA>"
        )
        clean = transcript.sanitize_prompt_preview(raw)
        self.assertIn("Corrigir auth usando", clean)
        self.assertNotIn("supersecret12345", clean)
        self.assertNotIn("sk-1234567890abcdef123456", clean)
        self.assertIn("[REDACTED]", clean)
        self.assertNotIn("CONTEXT_SUMMARY", clean)

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            db_path = td_path / "telemetry.db"
            db.init_db(db_path)
            tr_path = td_path / "transcript.jsonl"
            tr_path.write_text(
                "\n".join(
                    [
                        json.dumps({"step_index": 0, "type": "USER_INPUT", "created_at": "2026-12-06T12:00:00Z", "content": raw}),
                        json.dumps({"step_index": 1, "type": "PLANNER_RESPONSE", "created_at": "2026-12-06T12:00:05Z", "model": "gemini-4-neon-medium", "input_tokens": 500, "cache_read_tokens": 1000, "output_tokens": 200}),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            conn = db.connect(db_path)
            try:
                transcript.ingest_delta(
                    conn=conn,
                    conversation_id="11111111-2222-4333-8444-555555555555",
                    transcript_path=tr_path,
                    matrix=pricing.load_matrix(),
                    baseline_model_id="gemini-4-neon-high",
                    account_id="acc-1",
                    project_name="demo",
                    finalize_task=True,
                )
            finally:
                conn.close()

            exp = queries.query_tasks_explorer({"period": "all"}, db_path=db_path)
            self.assertEqual(len(exp["rows"]), 1)
            self.assertEqual(exp["rows"][0]["prompt_preview"], clean)
            self.assertEqual(exp["rows"][0]["effective_prompt"], clean)
            self.assertFalse(exp["rows"][0]["prompt_inherited"])

            # Insert a continuation task (task_seq=2, empty prompt_preview) in same chat
            conn = db.connect(db_path)
            try:
                conn.execute(
                    """
                    INSERT INTO tasks(
                        conversation_id, task_seq, account_id, started_at, ended_at,
                        model_id, tier, task_archetype, usd_equivalent, prompt_preview
                    ) VALUES (
                        '11111111-2222-4333-8444-555555555555', 2, 'acc-1',
                        '2026-12-06T12:01:00Z', '2026-12-06T12:01:10Z',
                        'gemini-4-neon-medium', 'T2', 'ops', 0.15, ''
                    )
                    """
                )
                conn.commit()
            finally:
                conn.close()

            exp2 = queries.query_tasks_explorer({"period": "all"}, db_path=db_path)
            cont_row = next(r for r in exp2["rows"] if int(r["task_seq"]) == 2)
            self.assertEqual(cont_row["effective_prompt"], clean)
            self.assertTrue(cont_row["prompt_inherited"])
            self.assertEqual(cont_row["parent_task_seq"], 1)


if __name__ == "__main__":
    unittest.main()
