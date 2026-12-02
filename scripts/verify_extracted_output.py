#!/usr/bin/env python3
"""Verify exported Elitebet Match/Odd JSON against all take-home evaluation criteria."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def verify_output(json_path: Path) -> int:
    data = json.loads(json_path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        print("FAIL: Top-level JSON must be a list of Match objects.")
        return 1

    failures: list[str] = []
    all_markets: Counter[str] = Counter()
    total_odds = 0

    if len(data) < 5:
        failures.append(f"Expected >= 5 upcoming matches, found {len(data)}")

    for m in data:
        match_id = m.get("id")
        for req_field in ("id", "home_team", "away_team", "start_time", "sport", "league", "odds"):
            if req_field not in m or m[req_field] in (None, ""):
                failures.append(f"Match {match_id}: missing or empty field '{req_field}'")

        try:
            dt = datetime.fromisoformat(m["start_time"])
            if dt.tzinfo is None:
                failures.append(f"Match {match_id}: start_time is not timezone-aware ({m['start_time']})")
        except Exception:
            failures.append(f"Match {match_id}: invalid ISO start_time ({m.get('start_time')})")

        seen_odd_ids: set[str] = set()
        for odd in m.get("odds", []):
            total_odds += 1
            oid = odd.get("id")
            if not isinstance(oid, str) or not oid:
                failures.append(f"Match {match_id}: invalid odd.id {oid!r}")
            elif oid in seen_odd_ids:
                failures.append(f"Match {match_id}: duplicate odd.id {oid!r}")
            else:
                seen_odd_ids.add(oid)

            mkt = odd.get("market")
            if not isinstance(mkt, str) or not mkt:
                failures.append(f"Match {match_id}: invalid odd.market {mkt!r}")
            else:
                all_markets[mkt] += 1
                if any(tok in mkt.lower() for tok in ("sgm", "sgp", "same_game")):
                    failures.append(f"Match {match_id}: SGP/SGM market leaked ({mkt})")

            bet_name = odd.get("bet_name")
            if not isinstance(bet_name, str) or not bet_name:
                failures.append(f"Match {match_id}: invalid odd.bet_name {bet_name!r}")

            odds_val = odd.get("american_odds")
            if not isinstance(odds_val, int) or isinstance(odds_val, bool):
                failures.append(f"Match {match_id}: odd {oid} american_odds is not int ({odds_val!r})")
            elif -100 < odds_val < 100:
                failures.append(f"Match {match_id}: odd {oid} american_odds in invalid (-100, +100) zone ({odds_val})")

    distinct_markets = sorted(all_markets.keys())
    player_markets = [m for m in distinct_markets if m.startswith("player_")]
    game_markets = [m for m in distinct_markets if not m.startswith("player_")]

    if len(distinct_markets) < 10:
        failures.append(f"Expected >= 10 distinct market types, found {len(distinct_markets)}: {distinct_markets}")
    if not game_markets:
        failures.append("No game markets found.")
    if not player_markets:
        failures.append("No player prop markets found.")

    print(f"Verified file: {json_path}")
    print(f"Matches: {len(data)}")
    print(f"Total odds: {total_odds}")
    print(f"Distinct market types ({len(distinct_markets)}): {', '.join(distinct_markets)}")
    print(f"  Game markets ({len(game_markets)}): {', '.join(game_markets)}")
    print(f"  Player props ({len(player_markets)}): {', '.join(player_markets)}")
    print("\nMatch Summary:")
    for m in data:
        mkts = len({o["market"] for o in m["odds"]})
        print(
            f"  id={m['id']} | {m['away_team']} @ {m['home_team']} | "
            f"start={m['start_time']} | odds={len(m['odds'])} | markets={mkts}"
        )

    print("\nOdds Count by Market Type:")
    for mkt, count in sorted(all_markets.items()):
        print(f"  {mkt:<24} {count}")

    if failures:
        print(f"\nFAILED ({len(failures)} issues):")
        for msg in failures[:20]:
            print(f"  - {msg}")
        return 1

    print("\nALL VERIFICATION CHECKS PASSED.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify extracted Elitebet JSON sample.")
    parser.add_argument(
        "json_path",
        nargs="?",
        default=str(REPO_ROOT / "scraped_lines" / "nba_odds.json"),
    )
    args = parser.parse_args()
    path = Path(args.json_path)
    if not path.exists():
        print(f"File not found: {path}", file=sys.stderr)
        return 1
    return verify_output(path)


if __name__ == "__main__":
    raise SystemExit(main())
