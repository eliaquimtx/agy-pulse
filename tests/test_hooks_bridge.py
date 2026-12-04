import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from core import db, settings
from hooks import collect

ROOT = Path(__file__).resolve().parents[1]


class TestHooksAndCliBridge(unittest.TestCase):
    def test_stop_hook_internal_ingest_under_120ms_and_off_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            sp_path = Path(tmp) / "s.json"
            db.init_db(db_path)
            tr = Path(tmp) / "transcript.jsonl"
            lines = [
                json.dumps(
                    {
                        "step_index": i,
                        "type": "PLANNER_RESPONSE",
                        "model": "gemini-4-neon-low",
                        "input_tokens": 1000 + i * 200,
                        "cache_read_tokens": 160000,
                        "output_tokens": 200,
                        "created_at": f"2026-12-03T10:{i // 60:02d}:{i % 60:02d}Z",
                    }
                )
                for i in range(200)
            ]
            tr.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
            payload = {
                "hookEventName": "Stop",
                "conversationId": "conv-internal-1",
                "transcriptPath": str(tr),
                "modelName": "gemini-4-neon-low",
                "cwd": tmp,
                "terminationReason": "NO_TOOL_CALL",
                "fullyIdle": True,
            }
            with mock.patch.dict(
                os.environ,
                {"AGY_PULSE_DB": str(db_path), "AGY_PULSE_SETTINGS": str(sp_path)},
                clear=False,
            ):
                t0 = time.perf_counter()
                out = collect._handle_event(payload)
                elapsed_ms = (time.perf_counter() - t0) * 1000
                self.assertIn("injectSteps", out)
                self.assertLess(elapsed_ms, 120.0, f"Internal Stop ingest took {elapsed_ms:.1f}ms (budget <120ms)")

                # inlineFooterMode="off" must emit {}
                settings.save_settings({"inlineFooterMode": "off"}, sp_path)
                out_off = collect._handle_event(
                    {**payload, "conversationId": "conv-internal-2"}
                )
                self.assertEqual(out_off, {})

    def test_stop_hook_latency_and_user_markdown_modes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            env = {
                **os.environ,
                "AGY_PULSE_DB": str(db_path),
                "AGY_PULSE_SETTINGS": str(Path(tmp) / "s.json"),
            }
            tr = Path(tmp) / "transcript.jsonl"
            lines = [
                json.dumps(
                    {
                        "step_index": i,
                        "type": "PLANNER_RESPONSE",
                        "model": "gemini-4-neon-low",
                        "input_tokens": 1000 + i * 200,
                        "cache_read_tokens": 160000,
                        "output_tokens": 200,
                        "created_at": f"2026-12-03T10:{i // 60:02d}:{i % 60:02d}Z",
                    }
                )
                for i in range(200)
            ]
            tr.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
            payload = {
                "hookEventName": "Stop",
                "conversationId": "conv-1",
                "transcriptPath": str(tr),
                "modelName": "gemini-4-neon-low",
                "cwd": tmp,
                "terminationReason": "NO_TOOL_CALL",
                "fullyIdle": True,
            }
            t0 = time.perf_counter()
            proc = subprocess.run(
                [sys.executable, str(ROOT / "hooks" / "collect.py")],
                input=json.dumps(payload),
                text=True,
                capture_output=True,
                env=env,
                check=True,
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000
            out = json.loads(proc.stdout)
            # Default inlineFooterMode="alerts_only" triggers on >150k context with systemMessage=""
            self.assertIn("injectSteps", out)
            sm = out["injectSteps"][0]["systemMessage"]
            self.assertEqual(sm["systemMessage"], "")
            self.assertIn("user_markdown", sm["metadata"])
            # Windows python.exe CreateProcess overhead can spike >500ms under load;
            # strict <120ms ingest budget is pinned in test_stop_hook_internal_ingest_under_120ms_and_off_mode.
            subprocess_ceiling_ms = 2000 if sys.platform == "win32" else 500
            self.assertLess(elapsed_ms, subprocess_ceiling_ms)

    def test_cli_statusline_bridge_records_exact_quota_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            env = {
                **os.environ,
                "AGY_PULSE_DB": str(db_path),
                "AGY_PULSE_SETTINGS": str(Path(tmp) / "s.json"),
            }
            payload = {
                "conversation_id": "conv-cli-1",
                "email": "dev@example.com",
                "model": {
                    "id": "gemini-4-neon-low",
                    "display_name": "Gemini 4 Neon (Low)",
                    "effort": "low",
                },
                "context_window": {
                    "used_percentage": 12.5,
                    "total_input_tokens": 50000,
                    "total_output_tokens": 4000,
                    "context_window_size": 1048576,
                },
                "quota": {
                    "gemini-weekly": {
                        "remaining_fraction": 0.875,
                        "reset_time": "2026-12-10T00:00:00Z",
                        "reset_in_seconds": 600000,
                    }
                },
                "cost": {"total_usd": 0.12},
            }
            proc = subprocess.run(
                [sys.executable, str(ROOT / "bridge" / "cli_statusline.py")],
                input=json.dumps(payload),
                text=True,
                capture_output=True,
                env=env,
                check=True,
            )
            self.assertIn("87.5%", proc.stdout)


if __name__ == "__main__":
    unittest.main()
