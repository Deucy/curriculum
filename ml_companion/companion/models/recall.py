"""Half-life regression: when should he see this again?

Knowing a thing today is not the same as knowing it on Thursday. This model
predicts the probability he still remembers an item after some time has
passed, and it does so with a half-life that is *learned from his own
forgetting*, not from a fixed ladder of intervals like the classic Leitner
box or SM-2.

The shape is the standard exponential forgetting curve::

    p_recall = 2 ** (-elapsed_days / half_life)

and the half-life itself is a log-linear function of what we know about his
history with that item::

    half_life = 2 ** (theta . features)

Features are deliberately few, because a six-year-old will not generate
thousands of reviews and a rich feature vector would just overfit:

* a bias term
* sqrt of the number of times he got it right
* sqrt of the number of times he got it wrong
* whether the skill is currently believed mastered (from BKT)

Reference: Settles & Meeder (2016), "A trainable spaced repetition model
for language learning".
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

LN2 = math.log(2.0)

# A five-minute half-life means "ask again this session"; a year means
# "he owns this". Clamping keeps a single weird data point from pushing an
# item out of rotation forever.
MIN_HALF_LIFE_DAYS = 15.0 / (60 * 24)  # 15 minutes
MAX_HALF_LIFE_DAYS = 365.0

# Observed recall of exactly 0 or 1 makes the target half-life infinite or
# zero, so pull single observations in from the extremes.
P_OBS_FLOOR = 0.05
P_OBS_CEIL = 0.95

# Gradient clipping, per weight.
MAX_GRADIENT = 5.0

DEFAULT_WEIGHTS = (
    0.6,   # bias        -> a brand new item has a ~1.5 day half-life
    1.1,   # sqrt(right) -> each success stretches the interval
    -0.8,  # sqrt(wrong) -> each failure pulls it back in
    1.0,   # mastered flag
)

FEATURE_NAMES = ("bias", "sqrt_right", "sqrt_wrong", "mastered")


@dataclass(frozen=True)
class ReviewObservation:
    """One "did he still remember it?" data point."""

    elapsed_days: float
    n_right: int
    n_wrong: int
    mastered: bool
    recalled: bool


def features(n_right: int, n_wrong: int, mastered: bool) -> tuple[float, ...]:
    return (
        1.0,
        math.sqrt(max(0, n_right)),
        math.sqrt(max(0, n_wrong)),
        1.0 if mastered else 0.0,
    )


def half_life(weights: Sequence[float], feats: Sequence[float]) -> float:
    dot = sum(w * f for w, f in zip(weights, feats))
    # Cap the exponent before exponentiating; 2**1000 raises OverflowError.
    dot = max(-20.0, min(20.0, dot))
    return _clamp(2.0**dot, MIN_HALF_LIFE_DAYS, MAX_HALF_LIFE_DAYS)


def predict_recall(
    weights: Sequence[float],
    *,
    elapsed_days: float,
    n_right: int,
    n_wrong: int,
    mastered: bool,
) -> float:
    """Probability he still remembers this item right now."""
    h = half_life(weights, features(n_right, n_wrong, mastered))
    return 2.0 ** (-max(0.0, elapsed_days) / h)


def days_until_recall_drops_to(
    weights: Sequence[float],
    target: float,
    *,
    n_right: int,
    n_wrong: int,
    mastered: bool,
) -> float:
    """When to schedule the next review.

    Solving ``2 ** (-t / h) = target`` for t. Reviewing at a target around
    0.85-0.9 keeps practice feeling easy, which matters far more for a
    five-year-old's willingness to sit down than squeezing out the
    theoretically optimal interval.
    """
    target = _clamp(target, 0.01, 0.99)
    h = half_life(weights, features(n_right, n_wrong, mastered))
    return h * (-math.log2(target))


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def fit(
    observations: Sequence[ReviewObservation],
    *,
    learning_rate: float = 0.05,
    epochs: int = 400,
    alpha: float = 0.35,
    l2: float = 0.005,
    initial_weights: Sequence[float] | None = None,
) -> tuple[list[float], float]:
    """Fit the half-life weights to his review history by gradient descent.

    Three terms, following Settles & Meeder: squared error on the recall
    probability, squared error on the implied half-life, and L2.

    The half-life term is measured in **log space**, which is a deliberate
    departure from the paper's formulation and the thing that makes this
    converge at all. A half-life ranges from fifteen minutes to a year, so
    squared error on the raw value is dominated entirely by the long end -
    one badly-predicted month-long interval produces a residual thousands
    of times larger than every short one combined, and a single step drives
    the weights hard negative. In log space "predicted 1 day, actually 2"
    and "predicted 100 days, actually 200" count the same, which is the
    right notion of wrongness for a half-life. It also conditions the term
    into a plain linear regression, since log2(h) is exactly theta . x.

    Returns the weights and the final mean loss. With too little history it
    hands back the defaults untouched.
    """
    weights = list(initial_weights or DEFAULT_WEIGHTS)
    obs = [o for o in observations if o.elapsed_days > 0]
    if len(obs) < 25:
        return weights, float("nan")

    n = len(obs)
    last_loss = float("nan")

    for _ in range(epochs):
        grad = [0.0] * len(weights)
        total_loss = 0.0

        for o in obs:
            feats = features(o.n_right, o.n_wrong, o.mastered)
            h = half_life(weights, feats)
            p = 2.0 ** (-o.elapsed_days / h)

            p_obs = P_OBS_CEIL if o.recalled else P_OBS_FLOOR
            h_obs = _clamp(
                -o.elapsed_days / math.log2(p_obs),
                MIN_HALF_LIFE_DAYS,
                MAX_HALF_LIFE_DAYS,
            )

            err_p = p - p_obs
            # log2(h) is theta . x, so this term's gradient is simply x.
            err_log_h = math.log2(h) - math.log2(h_obs)
            total_loss += err_p**2 + alpha * err_log_h**2

            # dp/dtheta_i = p * ln2^2 * (elapsed / h) * x_i
            dp = p * LN2 * LN2 * (o.elapsed_days / h)

            for i, x in enumerate(feats):
                grad[i] += 2 * err_p * dp * x + 2 * alpha * err_log_h * x

        for i in range(len(weights)):
            g = grad[i] / n + 2 * l2 * weights[i]
            # One pathological batch should not be able to fling the
            # weights somewhere they can never climb back from.
            g = max(-MAX_GRADIENT, min(MAX_GRADIENT, g))
            weights[i] -= learning_rate * g

        last_loss = total_loss / n

    return weights, last_loss


def weights_to_dict(weights: Sequence[float]) -> dict:
    return dict(zip(FEATURE_NAMES, [float(w) for w in weights]))


def weights_from_dict(data: dict | None) -> list[float]:
    if not data:
        return list(DEFAULT_WEIGHTS)
    return [float(data.get(name, default))
            for name, default in zip(FEATURE_NAMES, DEFAULT_WEIGHTS)]
