"""Unit tests for Elitebet market parsing, isUS home/away resolution, and SGP exclusion."""

from __future__ import annotations

import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from elitebet.market_parser import (
    build_match_model,
    classify_submarket,
    collect_non_sgm_submarkets,
    resolve_home_away_teams,
)


class TestMarketParser(unittest.TestCase):
    def test_is_us_home_away_resolution(self) -> None:
        us_event = {
            "isUS": True,
            "teama": {"teamname": "Indiana Pacers"},
            "teamb": {"teamname": "Cleveland Cavaliers"},
        }
        self.assertEqual(resolve_home_away_teams(us_event), ("Cleveland Cavaliers", "Indiana Pacers"))

        non_us_event = {
            "isUS": False,
            "teama": {"teamname": "Sydney Swans"},
            "teamb": {"teamname": "Collingwood Magpies"},
        }
        self.assertEqual(resolve_home_away_teams(non_us_event), ("Sydney Swans", "Collingwood Magpies"))

    def test_excludes_sgm_submarkets(self) -> None:
        sport_event = {
            "submarketgroup": [
                {
                    "grouplabel": "Same Game Multi",
                    "sgm": True,
                    "submarkets": [{"eventid": 9991, "desc": "SGM Combo", "sgm": True}],
                },
                {
                    "grouplabel": "Player Markets",
                    "sgm": False,
                    "submarkets": [
                        {"eventid": 4316401, "desc": "Player to Score 10+ Points", "sgm": False},
                        {"eventid": 9992, "desc": "Tagged SGM Submarket", "sgm": True},
                    ],
                },
            ],
            "submarkets": [
                {"eventid": 4316368, "desc": "Player to Make 1+ Threes", "sgm": False},
                {"eventid": 4316401, "desc": "Duplicate ID", "sgm": False},
            ],
        }
        subs = collect_non_sgm_submarkets(sport_event)
        ids = [s["eventid"] for s in subs]
        self.assertEqual(ids, [4316401, 4316368])

    def test_build_match_model_skips_inactive_and_formats_odds(self) -> None:
        match_event = {
            "eventid": 4314950,
            "isUS": True,
            "sport": "Basketball",
            "eventdesc": "NBA",
            "outcometime": "2026-12-02 00:05:00",
            "teama": {"teamname": "Indiana Pacers"},
            "teamb": {"teamname": "Cleveland Cavaliers"},
            "productmenu": {
                "h2h": {
                    "status": True,
                    "betproducts": {
                        "teama": {"price": 2.06, "btype": "AWin"},
                        "teamb": {"price": 1.77, "btype": "BWin"},
                    },
                },
                "line": {
                    "status": True,
                    "betproducts": {
                        "teama": {"price": 1.9, "btype": "ALine", "mod1": 2},
                        "teamb": {"price": 1.9, "btype": "BLine", "mod1": -2},
                    },
                },
                "total": {
                    "status": True,
                    "betproducts": {
                        "teama": {"price": 1.93, "btype": "TotalOver", "mod1": 236.5, "mod2": 9999},
                        "teamb": {"price": 1.87, "btype": "TotalUnder", "mod1": -9999, "mod2": 236.5},
                    },
                },
                "margin1": {"status": False, "betproducts": {"teama": {"btype": "AMgn1"}}},
            },
        }
        submarket_payloads = [
            (
                "Player to Score 10+ Points",
                {
                    "eventid": 4316401,
                    "eventstatus": "Open",
                    "competitors": [
                        {"compid": 35248189, "compname": "Pascal Siakam (Indiana Pacers)", "fixedwin": 1.02},
                        {"compid": 35248999, "compname": "Scratched Player (Indiana Pacers)", "fixedwin": 0},
                    ],
                },
            ),
            (
                "Winning Margin",
                {
                    "eventid": 4316397,
                    "eventstatus": "Open",
                    "competitors": [
                        {"compid": 35248157, "compname": "Cleveland Cavaliers by 1-10 Points", "fixedwin": 3.15},
                    ],
                },
            ),
            (
                "First Quarter Winner",
                {
                    "eventid": 4316400,
                    "eventstatus": "Suspended",
                    "competitors": [
                        {"compid": 111, "compname": "Indiana Pacers", "fixedwin": 2.0},
                    ],
                },
            ),
        ]

        match = build_match_model(match_event, submarket_payloads)
        self.assertIsNotNone(match)
        self.assertEqual(match.home_team, "Cleveland Cavaliers")
        self.assertEqual(match.away_team, "Indiana Pacers")
        self.assertEqual(match.start_time, datetime(2026, 12, 2, 0, 5, 0, tzinfo=timezone.utc))
        self.assertEqual(len(match.odds), 8)  # 2 H2H + 2 Line + 2 Total + 1 Player + 1 Margin

        by_id = {o.id: o for o in match.odds}
        self.assertEqual(by_id["4314950:h2h:AWin"].american_odds, 106)
        self.assertEqual(by_id["4314950:line:ALine"].bet_name, "Indiana Pacers +2")
        self.assertEqual(by_id["4314950:total:TotalOver"].bet_name, "Over 236.5")
        self.assertEqual(by_id["4316401:35248189"].market, "player_points")
        self.assertEqual(by_id["4316401:35248189"].bet_name, "Pascal Siakam 10+ Points")
        self.assertEqual(by_id["4316401:35248189"].american_odds, -5000)
        self.assertEqual(by_id["4316397:35248157"].market, "winning_margin")
        self.assertEqual(by_id["4316397:35248157"].american_odds, 215)

    def test_classify_submarket(self) -> None:
        self.assertEqual(classify_submarket("Player to Have 6+ Rebounds"), ("player_rebounds", "6+ Rebounds"))
        self.assertEqual(classify_submarket("Player to Make 4+ Assists"), ("player_assists", "4+ Assists"))
        self.assertEqual(classify_submarket("Player to Make 3+ Threes"), ("player_threes", "3+ Threes"))
        self.assertEqual(classify_submarket("HT-FT Double"), ("ht_ft_double", None))


if __name__ == "__main__":
    unittest.main()
