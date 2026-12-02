"""Conversion utilities from Australian Decimal odds to American integer odds."""

from __future__ import annotations

import math
from typing import Any, Optional


def decimal_to_american(decimal_odds: Any) -> Optional[int]:
    """Convert Decimal odds (e.g. 2.06, 1.77) to American integer odds (e.g. 106, -130).

    Returns None for missing, non-numeric, non-finite, or invalid (<= 1.0) odds
    such as suspended or closed markets.
    """
    if decimal_odds is None or isinstance(decimal_odds, bool):
        return None
    try:
        d = float(decimal_odds)
    except (TypeError, ValueError):
        return None

    if not math.isfinite(d) or d <= 1.0:
        return None

    if d >= 2.0:
        american = int(round((d - 1.0) * 100.0))
        return max(100, american)

    american = int(round(-100.0 / (d - 1.0)))
    return min(-100, american)
