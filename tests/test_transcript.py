import json
import tempfile
import unittest
from pathlib import Path

from core import db, pricing, queries, transcript


class TestTranscriptIngest(unittest.TestCase):
    def test_partial_jsonl_line_preserves_offset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "transcript.jsonl"
            line1 = (
                json.dumps(
                    {
                        "step_index": 0,
                        "type": "USER_INPUT",
                        "created_at": "2026-12-03T10:00:00Z",
                    }
                )
                + "\n"
            )
            partial = '{"step_index": 1, "type": "PLANNER_RESPO'
            p.write_text(line1 + partial, encoding="utf-8", newline="\n")
            events, new_offset = transcript.read_new_events(p, 0)
            self.assertEqual(len(events), 1)
            self.assertEqual(new_offset, len(line1.encode("utf-8")))

    def test_subagent_dedup_and_popup_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            matrix = pricing.load_matrix()
            child_tr = Path(tmp) / "child.jsonl"
            child_tr.write_text(
                json.dumps(
                    {
                        "step_index": 0,
                        "type": "PLANNER_RESPONSE",
                        "model": "gemini-4-hydrogen-low",
                        "input_tokens": 10000,
                        "cache_read_tokens": 0,
                        "output_tokens": 500,
                        "created_at": "2026-12-03T10:00:05Z",
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            parent_tr = Path(tmp) / "parent.jsonl"
            parent_lines = [
                {
                    "step_index": 0,
                    "type": "USER_INPUT",
                    "created_at": "2026-12-03T10:00:00Z",
                },
                {
                    "step_index": 1,
                    "type": "PLANNER_RESPONSE",
                    "model": "gemini-4-neon-low",
                    "input_tokens": 20000,
                    "cache_read_tokens": 10000,
                    "output_tokens": 1000,
                    "created_at": "2026-12-03T10:00:02Z",
                    "tool_calls": [{"name": "invoke_subagent"}],
                },
                {
                    "step_index": 2,
                    "type": "GENERIC",
                    "created_at": "2026-12-03T10:00:03Z",
                    "content": json.dumps(
                        {
                            "conversationId": "child-uuid-1",
                            "logAbsoluteUri": child_tr.as_uri(),
                        }
                    ),
                },
            ]
            parent_tr.write_text(
                "\n".join(json.dumps(x) for x in parent_lines) + "\n",
                encoding="utf-8",
            )
            summary = transcript.ingest_delta(
                conn,
                "parent-uuid-1",
                parent_tr,
                matrix,
                "gemini-4-neon-high",
                "acc-1",
                "proj",
                finalize_task=True,
            )
            self.assertEqual(summary["subagent_count"], 1)
            self.assertGreater(summary["subagent_usd_equivalent"], 0.0)
            # Mark child ingest too — must remain is_subagent=1 and not hijack primary focus
            transcript.ingest_delta(
                conn,
                "child-uuid-1",
                child_tr,
                matrix,
                "gemini-4-neon-high",
                "acc-1",
                "proj",
                finalize_task=True,
            )
            self.assertEqual(
                transcript.get_latest_primary_conversation_id(conn),
                "parent-uuid-1",
            )
            conn.close()
            # Global KPIs must NOT double-count child subagent as a separate task or double-sum its USD
            gstate = queries.get_global_state(db_path=db_path)
            self.assertEqual(gstate["kpis"]["total_tasks"], 1)
            self.assertAlmostEqual(
                gstate["kpis"]["total_usd_equivalent"],
                float(summary["usd_equivalent"]) + float(summary["subagent_usd_equivalent"]),
                places=5,
            )

    def test_archetype_classification_and_cache_miss_detection(self) -> None:
        self.assertEqual(
            transcript.classify_archetype({"read_file": 4, "search_web": 2}, 0),
            "research",
        )
        self.assertEqual(
            transcript.classify_archetype({"edit_file": 3, "run_command": 2}, 2),
            "debug",
        )
        self.assertEqual(
            transcript.classify_archetype({"edit_file": 5}, 0), "refactor"
        )


if __name__ == "__main__":
    unittest.main()
