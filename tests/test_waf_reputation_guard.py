"""Unit tests for WafReputationGuard detection and cooldown lockfile."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from elitebet.waf_reputation_guard import (
    WafCooldownError,
    WafReputationGuard,
    inspect_response_for_waf_block,
)


class TestWafReputationGuard(unittest.TestCase):
    def test_detects_cloudflare_hard_block(self) -> None:
        result = inspect_response_for_waf_block(
            403,
            {"Server": "cloudflare"},
            "<html><title>Attention Required! | Cloudflare</title>Sorry, you have been blocked</html>",
        )
        self.assertIsNotNone(result)
        self.assertEqual(result[0], "Cloudflare")

    def test_detects_http_429(self) -> None:
        result = inspect_response_for_waf_block(429, {"Retry-After": "60"}, "")
        self.assertIsNotNone(result)
        self.assertEqual(result[0], "HTTP 429 Rate Limit")

    def test_clean_200_passes(self) -> None:
        result = inspect_response_for_waf_block(200, {"Content-Type": "application/json"}, '{"resp":"ok"}')
        self.assertIsNone(result)

    def test_cooldown_lockfile_persists_and_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            state_path = Path(tmpdir) / "waf_cooldown_state.json"
            guard = WafReputationGuard(state_path, min_interval_seconds=0.0, max_jitter_seconds=0.0)
            url = "https://www.elitebet.com.au/api/sports/GetRoundMatches"

            # Clean before tripping
            guard.assert_not_in_cooldown(url)

            # Trip on Cloudflare 403
            with self.assertRaises(WafCooldownError):
                guard.check_response_or_trip(url, 403, {"server": "cloudflare"}, "Sorry, you have been blocked")

            # New guard instance reading same lockfile must immediately refuse
            guard2 = WafReputationGuard(state_path)
            with self.assertRaises(WafCooldownError):
                guard2.assert_not_in_cooldown(url)


if __name__ == "__main__":
    unittest.main()
