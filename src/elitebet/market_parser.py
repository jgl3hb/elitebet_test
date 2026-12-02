"""Parsers transforming decrypted Elitebet NBA payloads into Match and Odd models."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from elitebet.models import Match, Odd
from elitebet.odds_converter import decimal_to_american

logger = logging.getLogger(__name__)

_PLAYER_MILESTONE_RE = re.compile(
    r"^Player\s+to\s+(?:Score|Have|Make)\s+(\d+\+\s+[A-Za-z]+)",
    re.IGNORECASE,
)
_TEAM_SUFFIX_RE = re.compile(r"\s*\([^()]+\)\s*$")


def parse_utc_timestamp(raw_time: Optional[str]) -> Optional[datetime]:
    """Parse Elitebet's UTC 'YYYY-MM-DD HH:MM:SS' timestamp into a timezone-aware datetime."""
    if not raw_time or not isinstance(raw_time, str):
        return None
    cleaned = raw_time.strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            return datetime.strptime(cleaned, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        logger.warning("Unrecognized start_time format: %r", raw_time)
        return None


def resolve_home_away_teams(event: Dict[str, Any]) -> Tuple[str, str]:
    """Return (home_team, away_team) respecting Elitebet's isUS flag.

    For US leagues (isUS == True), Elitebet stores the away team in `teama`
    and the home team in `teamb` (Away @ Home). For non-US leagues, `teama`
    is the home team and `teamb` is the away team (Home v Away).
    """
    teama_name = str((event.get("teama") or {}).get("teamname") or "").strip()
    teamb_name = str((event.get("teamb") or {}).get("teamname") or "").strip()
    if event.get("isUS") is True:
        return teamb_name, teama_name
    return teama_name, teamb_name


def _format_signed_line(line_val: Any) -> Optional[str]:
    if line_val is None or isinstance(line_val, bool):
        return None
    try:
        num = float(line_val)
    except (TypeError, ValueError):
        return None
    formatted = f"{num:g}"
    if num > 0:
        return f"+{formatted}"
    return formatted


def _format_unsigned_line(line_val: Any) -> Optional[str]:
    if line_val is None or isinstance(line_val, bool):
        return None
    try:
        num = float(line_val)
    except (TypeError, ValueError):
        return None
    return f"{num:g}"


def classify_submarket(desc: str) -> Tuple[str, Optional[str]]:
    """Map an Elitebet submarket description to (normalized_market, milestone_suffix).

    Returns (market_slug, milestone_text) where milestone_text is non-None for
    player milestone props (e.g. '10+ Points') so it can be appended to bet_name.
    """
    cleaned = (desc or "").strip()
    lower = cleaned.lower()

    milestone_match = _PLAYER_MILESTONE_RE.match(cleaned)
    if milestone_match:
        milestone = milestone_match.group(1).strip()
        if "point" in lower:
            return "player_points", milestone
        if "rebound" in lower:
            return "player_rebounds", milestone
        if "assist" in lower:
            return "player_assists", milestone
        if "three" in lower:
            return "player_threes", milestone
        if "steal" in lower:
            return "player_steals", milestone
        if "block" in lower:
            return "player_blocks", milestone
        return "player_prop", milestone

    if "winning margin" in lower:
        return "winning_margin", None
    if "ht-ft" in lower or "half time" in lower and "full time" in lower:
        return "ht_ft_double", None
    if "first quarter" in lower or "1st quarter" in lower:
        return "first_quarter_winner", None
    if "first half" in lower or "1st half" in lower:
        return "first_half_winner", None
    if "team total" in lower:
        return "team_total", None

    slug = re.sub(r"[^a-z0-9]+", "_", lower).strip("_")
    return (slug or "other_market"), None


def collect_non_sgm_submarkets(sport_event: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Collect all unique, non-SGM submarket descriptors from a GetEventMatch sportevent."""
    collected: List[Dict[str, Any]] = []
    seen_ids: set[int] = set()

    def _add(item: Dict[str, Any], group_label: str = "") -> None:
        if not isinstance(item, dict):
            return
        if item.get("sgm") is True:
            return
        desc = str(item.get("desc") or "").strip()
        if "same game multi" in desc.lower() or "sgm" in desc.lower() or "sgp" in desc.lower():
            return
        raw_id = item.get("eventid")
        try:
            sub_id = int(raw_id)
        except (TypeError, ValueError):
            return
        if sub_id <= 0 or sub_id in seen_ids:
            return
        seen_ids.add(sub_id)
        collected.append({"eventid": sub_id, "desc": desc, "grouplabel": group_label})

    for group in sport_event.get("submarketgroup") or []:
        if not isinstance(group, dict):
            continue
        if group.get("sgm") is True:
            continue
        glabel = str(group.get("grouplabel") or "").strip()
        if "same game multi" in glabel.lower():
            continue
        for sub in group.get("submarkets") or []:
            _add(sub, group_label=glabel)

    for sub in sport_event.get("submarkets") or []:
        _add(sub, group_label="Additional")

    return collected


def parse_productmenu_odds(match_event: Dict[str, Any]) -> List[Odd]:
    """Parse main game markets (H2H, Line, Total) from a match's productmenu."""
    odds: List[Odd] = []
    event_id = str(match_event.get("eventid") or "").strip()
    teama_name = str((match_event.get("teama") or {}).get("teamname") or "").strip()
    teamb_name = str((match_event.get("teamb") or {}).get("teamname") or "").strip()
    productmenu = match_event.get("productmenu") or {}

    if not isinstance(productmenu, dict):
        return odds

    # 1. Moneyline (H2H)
    h2h = productmenu.get("h2h") or {}
    if h2h.get("status") is True:
        bp = h2h.get("betproducts") or {}
        for side_key, team_name in (("teama", teama_name), ("teamb", teamb_name)):
            item = bp.get(side_key) or {}
            american = decimal_to_american(item.get("price"))
            if american is None or not team_name:
                continue
            btype = str(item.get("btype") or side_key)
            odds.append(
                Odd(
                    id=f"{event_id}:h2h:{btype}",
                    market="moneyline",
                    bet_name=team_name,
                    american_odds=american,
                )
            )

    # 2. Spread / Handicap (Line)
    line_mkt = productmenu.get("line") or {}
    if line_mkt.get("status") is True:
        bp = line_mkt.get("betproducts") or {}
        for side_key, team_name in (("teama", teama_name), ("teamb", teamb_name)):
            item = bp.get(side_key) or {}
            american = decimal_to_american(item.get("price"))
            signed = _format_signed_line(item.get("mod1"))
            if american is None or not team_name or signed is None:
                continue
            btype = str(item.get("btype") or side_key)
            odds.append(
                Odd(
                    id=f"{event_id}:line:{btype}",
                    market="spread",
                    bet_name=f"{team_name} {signed}",
                    american_odds=american,
                )
            )

    # 3. Game Total (Over / Under)
    total_mkt = productmenu.get("total") or {}
    if total_mkt.get("status") is True:
        bp = total_mkt.get("betproducts") or {}
        for side_key in ("teama", "teamb"):
            item = bp.get(side_key) or {}
            american = decimal_to_american(item.get("price"))
            if american is None:
                continue
            btype = str(item.get("btype") or "")
            if btype.lower() == "totalover":
                line_str = _format_unsigned_line(item.get("mod1"))
                label = f"Over {line_str}" if line_str else "Over"
            elif btype.lower() == "totalunder":
                line_str = _format_unsigned_line(item.get("mod2"))
                label = f"Under {line_str}" if line_str else "Under"
            else:
                continue
            odds.append(
                Odd(
                    id=f"{event_id}:total:{btype}",
                    market="total",
                    bet_name=label,
                    american_odds=american,
                )
            )

    return odds


def parse_submarket_odds(
    submarket_desc: str,
    sportmarket: Dict[str, Any],
) -> List[Odd]:
    """Parse competitors from a GetEventComp sportmarket payload into Odd objects."""
    odds: List[Odd] = []
    if not isinstance(sportmarket, dict):
        return odds

    status = str(sportmarket.get("eventstatus") or "").strip().lower()
    if status and status != "open":
        logger.debug("Skipping non-open submarket %s (status=%s)", sportmarket.get("eventid"), status)
        return odds

    sub_id = str(sportmarket.get("eventid") or "").strip()
    market_slug, milestone = classify_submarket(submarket_desc)

    for comp in sportmarket.get("competitors") or []:
        if not isinstance(comp, dict):
            continue
        american = decimal_to_american(comp.get("fixedwin"))
        if american is None:
            continue

        raw_name = str(comp.get("compname") or "").strip()
        if not raw_name:
            continue

        comp_id = str(comp.get("compid") or "").strip()
        if not comp_id:
            continue

        if milestone:
            player_name = _TEAM_SUFFIX_RE.sub("", raw_name).strip()
            bet_name = f"{player_name} {milestone}"
        else:
            bet_name = raw_name

        odds.append(
            Odd(
                id=f"{sub_id}:{comp_id}",
                market=market_slug,
                bet_name=bet_name,
                american_odds=american,
            )
        )

    return odds


def build_match_model(
    match_event: Dict[str, Any],
    submarket_payloads: List[Tuple[str, Dict[str, Any]]],
    *,
    default_sport: str = "Basketball",
    default_league: str = "NBA",
) -> Optional[Match]:
    """Assemble a validated Match object with deduplicated Odd records."""
    event_id = str(match_event.get("eventid") or "").strip()
    if not event_id:
        logger.warning("Skipping match with missing eventid")
        return None

    home_team, away_team = resolve_home_away_teams(match_event)
    if not home_team or not away_team:
        logger.warning("Skipping match %s with missing team names", event_id)
        return None

    start_time = parse_utc_timestamp(match_event.get("outcometime"))
    if start_time is None:
        logger.warning("Skipping match %s with invalid outcometime %r", event_id, match_event.get("outcometime"))
        return None

    sport = str(match_event.get("sport") or default_sport).strip()
    league = str(match_event.get("eventdesc") or default_league).strip()

    raw_odds: List[Odd] = []
    raw_odds.extend(parse_productmenu_odds(match_event))
    for sub_desc, sportmarket in submarket_payloads:
        raw_odds.extend(parse_submarket_odds(sub_desc, sportmarket))

    # Deduplicate by Odd.id while preserving order
    deduped_odds: List[Odd] = []
    seen_odd_ids: set[str] = set()
    for odd in raw_odds:
        if odd.id in seen_odd_ids:
            continue
        seen_odd_ids.add(odd.id)
        deduped_odds.append(odd)

    return Match(
        id=event_id,
        home_team=home_team,
        away_team=away_team,
        start_time=start_time,
        sport=sport,
        league=league,
        odds=deduped_odds,
    )
