#!/usr/bin/env python3
"""Run Elitebet NBA odds ingestion and export real Match/Odd samples to JSON and CSV."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path
from typing import List, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from elitebet.api_client import ElitebetApiClient, ElitebetApiError
from elitebet.market_parser import build_match_model, collect_non_sgm_submarkets
from elitebet.models import Match, write_matches_csv, write_matches_json
from elitebet.waf_reputation_guard import WafCooldownError

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("run_nba_ingestion")


def run_ingestion(
    *,
    sportcode: str,
    sportgroup: str,
    proxy_url: str | None,
    offline_only: bool,
    use_cache: bool,
    min_delay: float,
    max_jitter: float,
    output_json: Path,
    output_csv: Path,
) -> List[Match]:
    cache_dir = REPO_ROOT / "data" / "raw_cache"
    cooldown_path = REPO_ROOT / "data" / "waf_cooldown_state.json"

    matches: List[Match] = []
    with ElitebetApiClient(
        cache_dir=cache_dir,
        cooldown_state_path=cooldown_path,
        proxy_url=proxy_url,
        offline_only=offline_only,
        use_cache=use_cache,
        min_delay_seconds=min_delay,
        max_jitter_seconds=max_jitter,
    ) as client:
        logger.info("Fetching upcoming matches for %s / %s...", sportcode, sportgroup)
        round_resp = client.get_round_matches(sportcode=sportcode, sportgroup=sportgroup)
        round_matches = (round_resp.get("data") or {}).get("roundMatch") or []
        logger.info("Found %d upcoming matches in GetRoundMatches.", len(round_matches))

        for idx, raw_match in enumerate(round_matches, start=1):
            event_id = raw_match.get("eventid")
            status = str(raw_match.get("eventstatus") or "").strip().lower()
            if status and status != "open":
                logger.info("[%d/%d] Skipping non-open match %s (status=%s)", idx, len(round_matches), event_id, status)
                continue

            logger.info("[%d/%d] Fetching GetEventMatch for eventid=%s...", idx, len(round_matches), event_id)
            try:
                event_resp = client.get_event_match(event_id)
            except WafCooldownError:
                raise
            except ElitebetApiError as exc:
                logger.warning("Skipping match %s due to API error: %s", event_id, exc)
                continue

            sport_event = (event_resp.get("data") or {}).get("sportevent") or raw_match
            non_sgm_subs = collect_non_sgm_submarkets(sport_event)
            logger.info(
                "  Match %s has %d non-SGM submarkets; fetching each via GetEventComp...",
                event_id,
                len(non_sgm_subs),
            )

            sub_payloads: List[Tuple[str, dict]] = []
            for sub in non_sgm_subs:
                sub_id = sub["eventid"]
                sub_desc = sub["desc"]
                try:
                    comp_resp = client.get_event_comp(sub_id, parent_eventid=event_id)
                except WafCooldownError:
                    raise
                except ElitebetApiError as exc:
                    logger.warning("  Skipping submarket %s (%s): %s", sub_id, sub_desc, exc)
                    continue
                sportmarket = (comp_resp.get("data") or {}).get("sportmarket")
                if isinstance(sportmarket, dict):
                    sub_payloads.append((sub_desc, sportmarket))

            match_obj = build_match_model(
                sport_event,
                sub_payloads,
                default_sport=sportcode,
                default_league=sportgroup,
            )
            if match_obj is not None:
                matches.append(match_obj)
                distinct_markets = sorted({o.market for o in match_obj.odds})
                logger.info(
                    "  Built Match %s (%s @ %s): %d odds across %d market types",
                    match_obj.id,
                    match_obj.away_team,
                    match_obj.home_team,
                    len(match_obj.odds),
                    len(distinct_markets),
                )

        logger.info(
            "Done fetching. live_requests_made=%d, cache_hits=%d, matches=%d",
            client.live_requests_made,
            client.cache_hits,
            len(matches),
        )

    write_matches_json(matches, output_json)
    write_matches_csv(matches, output_csv)
    logger.info("Exported JSON to %s and CSV to %s", output_json, output_csv)
    return matches


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest Elitebet NBA odds into Match/Odd models.")
    parser.add_argument("--sport", default="Basketball", help="Elitebet sportcode (default: Basketball)")
    parser.add_argument("--league", default="NBA", help="Elitebet sportgroup (default: NBA)")
    parser.add_argument("--proxy", default=None, help="Proxy URL (or set ELITEBET_PROXY env var)")
    parser.add_argument("--offline-cache-only", action="store_true", help="Parse only from local disk cache (zero network)")
    parser.add_argument("--no-cache", action="store_true", help="Bypass local disk cache and fetch fresh responses")
    parser.add_argument("--min-delay", type=float, default=1.2, help="Minimum delay in seconds between live requests")
    parser.add_argument("--max-jitter", type=float, default=1.0, help="Additional random jitter in seconds")
    parser.add_argument("--output-json", default=str(REPO_ROOT / "scraped_lines" / "nba_odds.json"))
    parser.add_argument("--output-csv", default=str(REPO_ROOT / "scraped_lines" / "nba_odds.csv"))
    args = parser.parse_args()

    try:
        run_ingestion(
            sportcode=args.sport,
            sportgroup=args.league,
            proxy_url=args.proxy,
            offline_only=args.offline_cache_only,
            use_cache=not args.no_cache,
            min_delay=args.min_delay,
            max_jitter=args.max_jitter,
            output_json=Path(args.output_json),
            output_csv=Path(args.output_csv),
        )
    except WafCooldownError as exc:
        logger.error("Aborted immediately due to WAF/rate-limit guard: %s", exc)
        return 2
    except ElitebetApiError as exc:
        logger.error("Ingestion failed: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
