"""Data models and serialization helpers for Elitebet sports odds."""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List


@dataclass
class Odd:
    # Unique identifier for this specific betting line
    id: str
    # Type of bet (e.g., "player_points", "team_total", "moneyline")
    market: str
    # Market selection (e.g., "LeBron James Over 24.5", "Lakers Under 110.5", "Lakers")
    bet_name: str
    # Odds in American format (e.g., +150, -150)
    american_odds: int


@dataclass
class Match:
    # Unique identifier for the match
    id: str
    # Name of the participating teams
    home_team: str
    away_team: str
    # Match start time as datetime object
    start_time: datetime
    # Sport name (e.g., "Football", "Basketball", "Baseball")
    sport: str
    # League name (e.g., "NFL", "NBA", "MLB")
    league: str
    # List of all available betting odds for this match
    odds: List[Odd]


def match_to_dict(match: Match) -> Dict[str, Any]:
    """Serialize a Match dataclass into a JSON-compatible dictionary."""
    return {
        "id": match.id,
        "home_team": match.home_team,
        "away_team": match.away_team,
        "start_time": match.start_time.isoformat(),
        "sport": match.sport,
        "league": match.league,
        "odds": [
            {
                "id": odd.id,
                "market": odd.market,
                "bet_name": odd.bet_name,
                "american_odds": odd.american_odds,
            }
            for odd in match.odds
        ],
    }


def write_matches_json(matches: Iterable[Match], output_path: Path) -> None:
    """Write a list of Match objects to a formatted JSON file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = [match_to_dict(m) for m in matches]
    output_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def write_matches_csv(matches: Iterable[Match], output_path: Path) -> None:
    """Write flattened Match + Odd rows (one row per Odd) to a CSV file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "match_id",
        "home_team",
        "away_team",
        "start_time",
        "sport",
        "league",
        "odd_id",
        "market",
        "bet_name",
        "american_odds",
    ]
    with output_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for match in matches:
            iso_time = match.start_time.isoformat()
            for odd in match.odds:
                writer.writerow(
                    {
                        "match_id": match.id,
                        "home_team": match.home_team,
                        "away_team": match.away_team,
                        "start_time": iso_time,
                        "sport": match.sport,
                        "league": match.league,
                        "odd_id": odd.id,
                        "market": odd.market,
                        "bet_name": odd.bet_name,
                        "american_odds": odd.american_odds,
                    }
                )
