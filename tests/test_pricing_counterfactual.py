import tempfile
import unittest
from pathlib import Path
from core import counterfactual, db, pricing


class TestPricingAndCounterfactual(unittest.TestCase):
    def test_known_model_pricing_with_cache_discount(self) -> None:
        matrix = pricing.load_matrix()
        spec = pricing.resolve_model("gemini-4-neon-low", matrix)
        self.assertEqual(spec.tier, "T2")
        self.assertEqual(spec.effort, "low")
        self.assertTrue(spec.priced)
        # 100k cold ($0.30) + 900k cached ($0.135) + 10k output ($0.15) = $0.585
        usd = pricing.compute_cost_usd(spec, 100_000, 900_000, 10_000)
        self.assertAlmostEqual(usd, 0.585, places=4)

    def test_pareto_dominated_and_sunset_flags(self) -> None:
        matrix = pricing.load_matrix()
        self.assertTrue(
            pricing.resolve_model("gemini-4-hydrogen-medium", matrix).pareto_dominated
        )
        self.assertFalse(
            pricing.resolve_model("gemini-4-hydrogen-high", matrix).pareto_dominated
        )
        self.assertFalse(
            pricing.resolve_model("gemini-4-hydrogen-xhigh", matrix).pareto_dominated
        )
        self.assertEqual(
            pricing.resolve_model("gemini-4-argon-high", matrix).status, "sunset"
        )

    def test_unknown_model_graceful_fallback(self) -> None:
        matrix = pricing.load_matrix()
        spec = pricing.resolve_model("gemini-5-quantum-high", matrix)
        self.assertEqual(spec.tier, "unknown")
        self.assertEqual(spec.effort, "high")
        self.assertFalse(spec.priced)
        self.assertEqual(pricing.compute_cost_usd(spec, 10_000, 5_000, 1_000), 0.0)

    def test_counterfactual_savings_positive_for_cheaper_model(self) -> None:
        matrix = pricing.load_matrix()
        actual = pricing.compute_cost_usd(
            pricing.resolve_model("gemini-4-hydrogen-low", matrix), 100_000, 0, 10_000
        )
        res = counterfactual.compute_savings(
            actual, 100_000, 0, 10_000, "gemini-4-neon-high", matrix
        )
        self.assertGreater(res["savings_usd"], 0.0)
        self.assertAlmostEqual(res["savings_pct"], 50.0, places=1)

    def test_ttl_health_flags_expired_matrix(self) -> None:
        matrix = pricing.load_matrix()
        health = pricing.check_matrix_health(matrix, today_iso="2027-01-15")
        self.assertTrue(health["ttl_expired"])
        self.assertGreater(health["days_old"], 30)

    def test_claude_and_other_google_models_resolve_tiers_and_aliases(self) -> None:
        matrix = pricing.load_matrix()
        cases = [
            ("claude-sonnet-5-5-medium", "T2", "claude_gpt", True),
            ("claude-sonnet-5-5-high", "T1", "claude_gpt", True),
            ("claude-opus-5-5-high", "T1", "claude_gpt", True),
            ("claude-haiku-4-5-medium", "T3", "claude_gpt", True),
            ("gemini-3.5-flash-lite", "T4", "gemini", True),
            ("gemini-3-5-flash-lite", "T4", "gemini", True),
            ("gemini-3.5-flash", "T3", "gemini", True),
            ("gemini-3.1-pro", "T2", "gemini", True),
            ("gemini-3.1-pro-high", "T1", "gemini", True),
            ("gemini-2.5-flash-lite", "T4", "gemini", True),
            ("gemini-2.5-pro", "T2", "gemini", True),
            ("gemini-4-hydrogen-tiered-high", "T2", "gemini", True),
            ("gemini-4-hydrogen-high", "T2", "gemini", True),
            ("gemini-4-hydrogen-xhigh", "T2", "gemini", True),
        ]
        for mid, exp_tier, exp_pool, exp_priced in cases:
            spec = pricing.resolve_model(mid, matrix)
            self.assertEqual(spec.tier, exp_tier, f"tier mismatch for {mid}")
            self.assertEqual(spec.pool, exp_pool, f"pool mismatch for {mid}")
            self.assertEqual(spec.priced, exp_priced, f"priced mismatch for {mid}")
            self.assertGreater(
                pricing.compute_cost_usd(spec, 100_000, 0, 10_000),
                0.0,
                f"cost must be > 0 for {mid}",
            )

    def test_backfill_task_pricing_recalculates_unknown_tasks(self) -> None:
        matrix = pricing.load_matrix()
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                conn.execute(
                    "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, "
                    "model_id, tier, input_tokens, cache_read_tokens, output_tokens, usd_equivalent) "
                    "VALUES ('c1', 1, 'acc-1', '2026-12-04T10:00:00Z', '2026-12-04T10:01:00Z', "
                    "'claude-sonnet-5-5-medium', 'unknown', 100000, 200000, 10000, 0.0)"
                )
                conn.execute(
                    "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, "
                    "model_id, tier, input_tokens, cache_read_tokens, output_tokens, usd_equivalent) "
                    "VALUES ('c1', 2, 'acc-1', '2026-12-04T10:02:00Z', '2026-12-04T10:03:00Z', "
                    "'gemini-3.5-flash-lite', 'unknown', 100000, 0, 10000, 0.0)"
                )
                conn.commit()
                res = db.backfill_task_pricing(conn, matrix)
                self.assertEqual(res["updated"], 2)
                rows = [
                    dict(r)
                    for r in conn.execute(
                        "SELECT model_id, tier, usd_equivalent FROM tasks ORDER BY task_seq"
                    )
                ]
                self.assertEqual(rows[0]["tier"], "T2")
                self.assertGreater(float(rows[0]["usd_equivalent"]), 0.0)
                self.assertEqual(rows[1]["tier"], "T4")
                self.assertGreater(float(rows[1]["usd_equivalent"]), 0.0)
            finally:
                conn.close()

    def test_resolve_model_returns_canonical_model_id(self) -> None:
        minimal_matrix: dict[str, object] = {
            "models": {
                "gemini-4-hydrogen-high": {
                    "display_name": "Gemini 4 Hydrogen (High)",
                    "model_family": "gemini-4-hydrogen",
                    "effort": "high",
                    "tier": "T2",
                    "pool": "gemini",
                    "input_per_1m": 1.0,
                    "cached_per_1m": 0.1,
                    "output_per_1m": 5.0,
                }
            }
        }
        spec = pricing.resolve_model("gemini-4-hydrogen-tiered-high", minimal_matrix)
        self.assertEqual(spec.model_id, "gemini-4-hydrogen-high")


if __name__ == "__main__":
    unittest.main()
