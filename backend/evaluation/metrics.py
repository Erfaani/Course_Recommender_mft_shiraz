"""Ranking and roadmap metrics for the offline evaluation.

Pure functions over plain lists, so the arithmetic itself is unit-tested
without a database or a model.
"""

from __future__ import annotations

import math
import re
from collections.abc import Sequence


def precision_at_k(grades: Sequence[int], k: int) -> float:
    """Share of the first ``k`` slots holding a relevant course.

    Divides by ``k``, not by the number returned: a list that comes back short
    has failed to fill its slots, and hiding that would flatter it.
    """
    return sum(1 for grade in grades[:k] if grade > 0) / k if k else 0.0


def recall_at_k(grades: Sequence[int], total_relevant: int, k: int) -> float:
    """Share of the reachable relevant courses found in the first ``k``.

    Normalised by ``min(k, total_relevant)`` so a subject with twelve relevant
    courses can still score 1.0 at k=5.
    """
    reachable = min(k, total_relevant)
    if reachable == 0:
        return 0.0
    return sum(1 for grade in grades[:k] if grade > 0) / reachable


def ndcg_at_k(grades: Sequence[int], ideal: Sequence[int], k: int) -> float:
    """Normalised discounted cumulative gain with graded relevance."""

    def dcg(values: Sequence[int]) -> float:
        return sum((2**g - 1) / math.log2(i + 2) for i, g in enumerate(values[:k]))

    best = dcg(sorted(ideal, reverse=True))
    return dcg(grades) / best if best else 0.0


def prerequisite_report(
    titles: Sequence[str], pairs: Sequence[dict[str, str]], declared: Sequence[str] = ()
) -> tuple[int, int, int]:
    """Check one roadmap against the known prerequisite pairs.

    Returns ``(checked, satisfied, out_of_order)``. A requirement counts as
    satisfied when the foundation appears earlier in the path, or when the plan
    openly says it is assumed or missing (``declared``). Silence is a failure:
    that is the case where a student signs up for a course they cannot follow.
    """
    checked = satisfied = out_of_order = 0
    for index, title in enumerate(titles):
        for pair in pairs:
            if not re.search(pair["course"], title):
                continue
            checked += 1
            positions = [i for i, other in enumerate(titles) if re.search(pair["needs"], other)]
            if any(position < index for position in positions):
                satisfied += 1
            elif positions:
                out_of_order += 1
            elif any(re.search(pair["needs"], item) for item in declared):
                satisfied += 1
    return checked, satisfied, out_of_order
