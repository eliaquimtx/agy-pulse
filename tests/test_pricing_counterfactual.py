import unittest
from pathlib import Path
from core import counterfactual, pricing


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


if __name__ == "__main__":
    unittest.main()
