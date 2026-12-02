"""Unit tests for Decimal-to-American odds conversion."""

from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from elitebet.odds_converter import decimal_to_american


class TestOddsConverter(unittest.TestCase):
    def test_ground_truth_nba_odds(self) -> None:
        # Verified directly against the Phase 2 Indiana Pacers @ Cleveland Cavaliers screenshot
        self.assertEqual(decimal_to_american(2.06), 106)
        self.assertEqual(decimal_to_american(1.77), -130)
        self.assertEqual(decimal_to_american(1.90), -111)
        self.assertEqual(decimal_to_american(1.93), -108)
        self.assertEqual(decimal_to_american(1.87), -115)

    def test_standard_reference_values(self) -> None:
        self.assertEqual(decimal_to_american(2.00), 100)
        self.assertEqual(decimal_to_american(2.50), 150)
        self.assertEqual(decimal_to_american(1.50), -200)
        self.assertEqual(decimal_to_american(1.02), -5000)
        self.assertEqual(decimal_to_american("3.15"), 215)

    def test_invalid_and_suspended_values_return_none(self) -> None:
        for bad in (None, "", "SP", 0, 1.0, 0.95, -2.0, True, False, math.nan, math.inf):
            self.assertIsNone(decimal_to_american(bad), f"Expected None for {bad!r}")


if __name__ == "__main__":
    unittest.main()
