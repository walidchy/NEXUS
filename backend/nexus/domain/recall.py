"""How much a memory matters, and when it may be let go."""

import math
from datetime import datetime, timedelta

WEIGHT = {
    "alias": 0.9,
    "preference": 0.85,
    "project": 0.6,
    "fact": 0.6,
    "task": 0.35,
    "episode": 0.3,
}
HALF_LIFE_DAYS = 30.0


def initial_importance(type: str, source: str) -> float:
    """Something the user said on purpose counts more than something NEXUS noted on its own."""
    base = WEIGHT.get(type, 0.5)
    return round(min(1.0, base + (0.1 if source == "you" else 0.0)), 2)


def freshness(accessed: datetime, moment: datetime) -> float:
    """1 for something used today, a half after a month, never quite 0."""
    days = max(0.0, (moment - accessed).total_seconds() / 86400)
    return float(0.5 ** (days / HALF_LIFE_DAYS))


def score(relevance: float, importance: float, accessed: datetime, accesses: int, moment: datetime) -> float:
    """Relevance leads. Importance, freshness and habit decide between similar memories."""
    habit = min(1.0, math.log1p(accesses) / math.log(20))
    return 0.6 * relevance + 0.2 * importance + 0.12 * freshness(accessed, moment) + 0.08 * habit


def may_expire(
    type: str, importance: float, pinned: bool, accessed: datetime, moment: datetime, keep_days: int
) -> bool:
    """Only what NEXUS noted by itself expires. What the user asked to remember stays."""
    if keep_days == 0 or pinned or type not in {"episode", "task"}:
        return False
    # An important episode is kept up to twice as long.
    return moment - accessed > timedelta(days=keep_days * (1 + importance))
