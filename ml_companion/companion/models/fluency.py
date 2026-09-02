"""Response-time modelling: is he fluent, or is he counting on his fingers?

Accuracy alone overstates what a young child knows. A six-year-old who
answers 7 + 5 correctly in nine seconds is counting up from seven; one who
answers in one second has the fact retrieved. Both look identical to a
model that only sees right or wrong, so mastery here is gated on speed as
well as accuracy.

This module also watches for fatigue inside a session. Children degrade
fast, and pushing a tired child produces wrong answers that teach the
learner model something false about what he knows. When accuracy starts
sliding we would rather stop early and bank a good experience.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

# Anything under this is a mis-tap or an accidental double-press, not a
# considered answer, and it would poison the timing statistics.
MIN_PLAUSIBLE_MS = 250
# Above this he wandered off, got a snack, or a parent interrupted.
MAX_PLAUSIBLE_MS = 60_000

# What "fluent" means depends on the job. Recognising a sight word is a
# faster act than working out a subtraction.
FLUENCY_TARGETS_MS = {
    "math": 4000,
    "reading": 3000,
    "spelling": 12000,
    "custom": 12000,
    "default": 6000,
}


@dataclass(frozen=True)
class FluencySummary:
    n: int
    median_ms: float | None
    fluency_score: float  # 0..1, where 1 is comfortably inside the target
    is_fluent: bool


def is_plausible(response_ms: float | None) -> bool:
    """Filter out mis-taps and abandoned questions before they skew timings."""
    if response_ms is None:
        return False
    return MIN_PLAUSIBLE_MS <= response_ms <= MAX_PLAUSIBLE_MS


def target_ms(domain: str) -> int:
    return FLUENCY_TARGETS_MS.get(domain, FLUENCY_TARGETS_MS["default"])


def _median(values: Sequence[float]) -> float:
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    if n % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2


def summarise(
    response_times_ms: Sequence[float], domain: str = "default"
) -> FluencySummary:
    """Reduce a run of correct-answer timings to a single fluency score.

    The median is used rather than the mean because one interrupted
    question ("Dad, look!") would otherwise drag the average past the
    threshold and hide real fluency.
    """
    usable = [t for t in response_times_ms if is_plausible(t)]
    if not usable:
        return FluencySummary(n=0, median_ms=None, fluency_score=0.0, is_fluent=False)

    median = _median(usable)
    target = target_ms(domain)

    # Ratio of target to actual, squashed into 0..1. At the target exactly
    # the score is 0.5; twice as fast scores ~0.8.
    ratio = target / max(median, 1.0)
    score = 1.0 / (1.0 + math.exp(-1.2 * math.log(max(ratio, 1e-6))))

    # One fast answer is luck. Three is a pattern.
    return FluencySummary(
        n=len(usable),
        median_ms=median,
        fluency_score=score,
        is_fluent=median <= target and len(usable) >= 3,
    )


def confidence_weight(response_ms: float | None, domain: str = "default") -> float:
    """How much should one answer move the mastery estimate?

    A fast correct answer is strong evidence. A correct answer that took
    fifteen seconds is weak evidence, and the returned weight lets the
    caller damp its effect rather than crediting full mastery for a fact he
    laboriously reconstructed.
    """
    if not is_plausible(response_ms):
        return 0.5
    ratio = target_ms(domain) / max(float(response_ms), 1.0)
    return max(0.35, min(1.0, 0.35 + 0.65 * min(ratio, 1.0)))


@dataclass(frozen=True)
class FatigueSignal:
    fatigued: bool
    reason: str
    recent_accuracy: float | None


def detect_fatigue(
    session_correct: Sequence[bool],
    session_times_ms: Sequence[float] | None = None,
    *,
    window: int = 6,
    accuracy_floor: float = 0.4,
    slowdown_factor: float = 2.2,
) -> FatigueSignal:
    """Decide whether to wrap the session up early.

    Two signals, either of which is enough: accuracy in the recent window
    has fallen through the floor, or he has slowed to a crawl compared with
    how he started. Both mean the same thing in practice - stop while it is
    still fun.
    """
    if len(session_correct) < window * 2:
        return FatigueSignal(False, "too_early", None)

    recent = list(session_correct)[-window:]
    recent_accuracy = sum(1 for c in recent if c) / len(recent)

    if recent_accuracy < accuracy_floor:
        return FatigueSignal(True, "accuracy_drop", recent_accuracy)

    if session_times_ms and len(session_times_ms) >= window * 2:
        times = [t for t in session_times_ms if is_plausible(t)]
        if len(times) >= window * 2:
            early = _median(times[:window])
            late = _median(times[-window:])
            if early > 0 and late / early >= slowdown_factor:
                return FatigueSignal(True, "slowdown", recent_accuracy)

    return FatigueSignal(False, "ok", recent_accuracy)
