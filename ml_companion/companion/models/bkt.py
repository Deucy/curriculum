"""Bayesian Knowledge Tracing.

The learner model at the heart of the companion. For every skill (say
"add within 10" or "read the sight word *said*") we hold a single number:
the probability that the child has actually *learned* it. Each answer he
gives nudges that number up or down, and the model accounts for the two
things that make a child's answers noisy:

* **slip**  - he knows it but taps the wrong button anyway
* **guess** - he does not know it but picks right by luck

Four parameters describe a skill:

* ``p_init``  probability he already knew it before we ever saw him try
* ``p_learn`` probability he picks it up between one attempt and the next
* ``p_slip``  probability of a wrong answer given mastery
* ``p_guess`` probability of a right answer given no mastery

Those parameters start at hand-picked defaults and are then *re-fit from
his own answer history*, which is what makes this a model that learns him
rather than a fixed rule.

Reference: Corbett & Anderson (1995), "Knowledge tracing: modelling the
acquisition of procedural knowledge".
"""

from __future__ import annotations

import math
from dataclasses import dataclass, asdict
from typing import Iterable, Sequence

# A five-year-old on a four-button touch screen slips a lot more than a
# university student on a keyboard, so the default slip is generous.
DEFAULT_P_INIT = 0.15
DEFAULT_P_LEARN = 0.18
DEFAULT_P_SLIP = 0.12
DEFAULT_P_GUESS = 0.25

# Guardrails. If slip or guess is allowed to wander above 0.5 the model can
# fit a sequence by deciding "correct" means "does not know it", which is
# nonsense that produces confidently backwards recommendations.
MAX_SLIP = 0.40
MAX_GUESS = 0.45
MIN_PARAM = 0.01

# Below this many observations a per-skill fit is just memorising noise.
MIN_OBSERVATIONS_TO_FIT = 40

MASTERY_THRESHOLD = 0.90


@dataclass(frozen=True)
class BKTParams:
    """The four numbers that describe how one skill behaves."""

    p_init: float = DEFAULT_P_INIT
    p_learn: float = DEFAULT_P_LEARN
    p_slip: float = DEFAULT_P_SLIP
    p_guess: float = DEFAULT_P_GUESS

    def clamped(self) -> "BKTParams":
        return BKTParams(
            p_init=_clamp(self.p_init, MIN_PARAM, 1 - MIN_PARAM),
            p_learn=_clamp(self.p_learn, MIN_PARAM, 1 - MIN_PARAM),
            p_slip=_clamp(self.p_slip, MIN_PARAM, MAX_SLIP),
            p_guess=_clamp(self.p_guess, MIN_PARAM, MAX_GUESS),
        )

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict | None) -> "BKTParams":
        if not data:
            return cls()
        return cls(
            p_init=float(data.get("p_init", DEFAULT_P_INIT)),
            p_learn=float(data.get("p_learn", DEFAULT_P_LEARN)),
            p_slip=float(data.get("p_slip", DEFAULT_P_SLIP)),
            p_guess=float(data.get("p_guess", DEFAULT_P_GUESS)),
        )


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def predict_correct(p_mastery: float, params: BKTParams) -> float:
    """Probability the next answer on this skill is correct.

    He can be right two ways: he knows it and does not slip, or he does not
    know it and guesses lucky.
    """
    p_mastery = _clamp(p_mastery, 0.0, 1.0)
    return p_mastery * (1 - params.p_slip) + (1 - p_mastery) * params.p_guess


def update(p_mastery: float, correct: bool, params: BKTParams) -> float:
    """Fold one observation into the mastery estimate.

    Two steps: Bayes' rule to account for what we just saw, then the
    learning step, because attempting a problem is itself a chance to learn
    it.
    """
    p_mastery = _clamp(p_mastery, 0.0, 1.0)

    if correct:
        numerator = p_mastery * (1 - params.p_slip)
        denominator = numerator + (1 - p_mastery) * params.p_guess
    else:
        numerator = p_mastery * params.p_slip
        denominator = numerator + (1 - p_mastery) * (1 - params.p_guess)

    # Only reachable if a parameter is pinned at an extreme; keep the prior
    # rather than dividing by zero.
    posterior = numerator / denominator if denominator > 0 else p_mastery

    return posterior + (1 - posterior) * params.p_learn


def mastery_trace(
    observations: Sequence[bool], params: BKTParams | None = None
) -> list[float]:
    """Mastery after each observation - the curve the parent dashboard draws."""
    params = (params or BKTParams()).clamped()
    p = params.p_init
    trace = []
    for correct in observations:
        p = update(p, bool(correct), params)
        trace.append(p)
    return trace


def sequence_log_likelihood(
    observations: Sequence[bool], params: BKTParams
) -> float:
    """How well these parameters explain one child's run of answers."""
    params = params.clamped()
    p = params.p_init
    total = 0.0
    for correct in observations:
        p_correct = predict_correct(p, params)
        # Guard the log against a probability that has collapsed to 0 or 1.
        p_obs = p_correct if correct else 1 - p_correct
        total += math.log(max(p_obs, 1e-9))
        p = update(p, bool(correct), params)
    return total


def _grid(low: float, high: float, steps: int) -> list[float]:
    if steps < 2:
        return [(low + high) / 2]
    step = (high - low) / (steps - 1)
    return [low + i * step for i in range(steps)]


def fit(
    sequences: Iterable[Sequence[bool]],
    *,
    coarse_steps: int = 6,
    refine_steps: int = 5,
    refine_rounds: int = 2,
) -> tuple[BKTParams, int]:
    """Re-fit a skill's parameters to the child's own answer history.

    Grid search rather than EM: the parameter space is four bounded
    dimensions, the data per skill is small, and a coarse-to-fine sweep is
    both fast enough to run on a laptop between sessions and immune to the
    local minima that make EM fiddly here.

    Returns the fitted parameters and the number of observations they were
    fit on. Falls back to the defaults when there is not enough history,
    because parameters fit to a dozen answers are worse than sensible
    priors.
    """
    seqs = [list(s) for s in sequences if len(s) > 0]
    n_obs = sum(len(s) for s in seqs)
    if n_obs < MIN_OBSERVATIONS_TO_FIT:
        return BKTParams(), n_obs

    bounds = {
        "p_init": (MIN_PARAM, 0.95),
        "p_learn": (MIN_PARAM, 0.60),
        "p_slip": (MIN_PARAM, MAX_SLIP),
        "p_guess": (MIN_PARAM, MAX_GUESS),
    }

    best = BKTParams()
    best_ll = -math.inf
    steps = coarse_steps

    for round_index in range(refine_rounds + 1):
        candidates = {
            name: _grid(low, high, steps) for name, (low, high) in bounds.items()
        }
        for p_init in candidates["p_init"]:
            for p_learn in candidates["p_learn"]:
                for p_slip in candidates["p_slip"]:
                    for p_guess in candidates["p_guess"]:
                        params = BKTParams(p_init, p_learn, p_slip, p_guess)
                        ll = sum(sequence_log_likelihood(s, params) for s in seqs)
                        if ll > best_ll:
                            best_ll = ll
                            best = params

        if round_index == refine_rounds:
            break

        # Zoom the grid in around the winner for the next pass.
        steps = refine_steps
        shrunk = {}
        for name, (low, high) in bounds.items():
            centre = getattr(best, name)
            half = (high - low) / 4
            shrunk[name] = (max(low, centre - half), min(high, centre + half))
        bounds = shrunk

    return best.clamped(), n_obs


# A run of correct answers saturates the mastery estimate very quickly -
# six right in a row is enough to push it past 0.9. That is fine as a
# probability, but it is not a claim you can make about a skill: a child who
# has answered six of the eighty-nine short words cannot be said to read
# short words. Mastery therefore also requires having actually met a fair
# sample of the skill's facts.
#
# Without this the engine deadlocks: a skill marked mastered stops offering
# new items, so coverage can never grow past the streak that triggered it.
MIN_COVERAGE = 8
COVERAGE_FRACTION = 0.5
MAX_COVERAGE = 30


def required_coverage(pool_size: int) -> int:
    """How many distinct facts he must have met before a skill counts.

    Half the pool, but never fewer than eight and never more than thirty -
    a hundred-and-sixty-item addition table does not need exhausting before
    the skill is real.
    """
    if pool_size <= 0:
        return 0
    target = max(MIN_COVERAGE, int(round(COVERAGE_FRACTION * pool_size)))
    return min(pool_size, min(target, MAX_COVERAGE))


def is_mastered(
    p_mastery: float,
    threshold: float = MASTERY_THRESHOLD,
    *,
    seen_items: int | None = None,
    pool_size: int | None = None,
) -> bool:
    """Mastered means both confident and well-sampled.

    ``seen_items``/``pool_size`` are optional so callers that only have a
    probability to hand (the half-life feature vector, for instance) still
    work; pass them wherever the claim is shown to a parent or used to stop
    teaching a skill.
    """
    if p_mastery < threshold:
        return False
    if seen_items is None or pool_size is None:
        return True
    return seen_items >= required_coverage(pool_size)
