"""How recall results are scored.

Recall ranks candidates with three signals: text relevance, scope distance and recency.

For a non-empty query, every candidate memory gets::

    score = relevance - SCOPE_PENALTY * distance + RECENCY_WEIGHT * freshness

where

* ``relevance = r / r_max`` in ``[0, 1]``. ``r = -bm25`` is the FTS5 BM25 score of the
  memory's content and tags (SQLite returns BM25 as a negative number, lower is better,
  so it is negated), and ``r_max`` is the best ``r`` among all candidates of the same
  query. Normalising per query keeps the weights below meaningful whatever the corpus
  size; the best text match always has relevance 1.0. If no candidate has a positive
  ``r``, every candidate gets relevance 1.0.
* ``distance`` is 0 for the requested space, ``n`` for its ``n``-th ancestor
  (parent = 1) and :data:`MOUNT_DISTANCE` (2) for a mounted space.
* ``freshness = 0.5 ** (age_days / RECENCY_HALF_LIFE_DAYS)`` is 1.0 for a memory created
  now and halves every 30 days.

With these weights, two equally relevant memories are always ordered by scope (the
recency term can add at most 0.05, less than one level of scope penalty), while a much
better text match in an ancestor can still outrank a weak match in the space itself.

For an empty query, recall lists the most recent memories in scope; their score is just
``freshness``.
"""

from __future__ import annotations

from datetime import datetime

from ham.timeutil import parse_iso

SCOPE_PENALTY = 0.15
"""Score lost per level of scope distance."""

RECENCY_WEIGHT = 0.05
"""Maximum score a brand-new memory gains over a very old one."""

RECENCY_HALF_LIFE_DAYS = 30.0
"""Age at which the recency boost has halved."""

MOUNT_DISTANCE = 2
"""Mounted spaces rank like a grandparent."""

_SECONDS_PER_DAY = 86_400.0


def freshness(created_at: str, now: datetime) -> float:
    """Return a recency factor in ``(0, 1]`` that halves every RECENCY_HALF_LIFE_DAYS."""
    age_days = (now - parse_iso(created_at)).total_seconds() / _SECONDS_PER_DAY
    return 0.5 ** (max(age_days, 0.0) / RECENCY_HALF_LIFE_DAYS)


def relevance(raw_bm25: float, best_raw: float) -> float:
    """Normalise an FTS5 bm25() value against the best value of the same query."""
    r = max(-raw_bm25, 0.0)
    best = max(-best_raw, 0.0)
    if best <= 0.0:
        return 1.0
    return r / best


def score(*, relevance: float, distance: int, freshness: float) -> float:
    """Combine the three signals into one score (higher is better)."""
    return relevance - SCOPE_PENALTY * distance + RECENCY_WEIGHT * freshness
