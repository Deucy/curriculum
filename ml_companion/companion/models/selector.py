"""Choosing what to ask next.

Given every item he could be shown, each scored by the knowledge model and
the forgetting curve, this assembles a session. The policy is deliberately
opinionated about a six-year-old rather than about maximising information:

* **Open with a win.** The first two questions are ones he is very likely
  to get right. A child who misses the first question often decides the
  whole activity is not for him.
* **Aim just below comfortable.** Items are drawn towards a predicted
  success rate around 0.82 - hard enough to be learning, easy enough to
  stay willing.
* **Review what is fading, not what is forgotten.** Items are pulled when
  predicted recall drops to about 0.88, which is well before he would
  actually fail them. Catching a fact on the way down is far cheaper than
  re-teaching it.
* **Interleave.** Never two questions from the same skill back to back if
  it can be avoided. Interleaving beats blocking for retention, and it also
  stops the session feeling like a worksheet.
* **Cap new material.** At most a quarter of a session is new. New items
  are expensive; they are where the wrong answers live.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from ..content.items import Item


@dataclass
class Candidate:
    item: Item
    p_correct: float      # from knowledge tracing
    p_recall: float       # from the forgetting curve (1.0 if never seen)
    is_new: bool
    is_due: bool
    skill_mastery: float
    # Higher wins when choosing new material. School work carries a boost:
    # this week's spelling list is time-sensitive in a way the addition
    # table is not, and ranking new items purely by existing mastery let it
    # sit unseen behind every half-learned built-in skill.
    priority: float = 0.0


def _difficulty_distance(candidate: Candidate, target: float) -> float:
    return abs(candidate.p_correct - target)


def _pick_review(candidates: list[Candidate], n: int) -> list[Candidate]:
    """The most faded items first - lowest predicted recall leads."""
    due = [c for c in candidates if c.is_due and not c.is_new]
    due.sort(key=lambda c: c.p_recall)
    return due[:n]


def _pick_new(
    candidates: list[Candidate], n: int, rng: random.Random
) -> list[Candidate]:
    """New items from the skill he is closest to cracking.

    Sorting by descending mastery puts new items in the skill he has most
    traction on, rather than scattering him across four half-learned
    things at once.
    """
    fresh = [c for c in candidates if c.is_new]
    if not fresh:
        return []
    fresh.sort(key=lambda c: (-c.priority, -c.skill_mastery, c.item.item_key))

    # Take from the front of that ordering, but shuffled within it, so he
    # is not walked through the addition table in numerical order.
    window = fresh[: max(n * 3, n)]
    rng.shuffle(window)
    return window[:n]


def _pick_practice(
    candidates: list[Candidate], n: int, target: float, rng: random.Random
) -> list[Candidate]:
    """Fill the rest with whatever sits closest to the target difficulty.

    Drawn round-robin across skills rather than straight off a shuffled
    window. When several skills score identically - which is the normal
    case early on - a plain shuffle can shut one out of the session
    altogether, and a round that never touches one of the three things he
    is working on is a variety failure the interleaver cannot repair
    afterwards.
    """
    pool = [c for c in candidates if not c.is_new]
    if not pool:
        return []
    pool.sort(key=lambda c: _difficulty_distance(c, target))
    window = pool[: max(n * 4, n)]
    rng.shuffle(window)

    by_skill: dict[str, list[Candidate]] = {}
    for candidate in window:
        by_skill.setdefault(candidate.item.skill_id, []).append(candidate)
    # Best-fitting item first within each skill.
    for items in by_skill.values():
        items.sort(key=lambda c: _difficulty_distance(c, target))

    order = list(by_skill)
    rng.shuffle(order)

    picked: list[Candidate] = []
    while len(picked) < n and any(by_skill[s] for s in order):
        for skill in order:
            if len(picked) >= n:
                break
            if by_skill[skill]:
                picked.append(by_skill[skill].pop(0))
    return picked


def _interleave(
    chosen: list[Candidate],
    rng: random.Random,
    last_skill: str | None = None,
) -> list[Candidate]:
    """Reorder so consecutive questions come from different skills.

    At each step this takes the skill with the *most* items still waiting,
    excluding whichever skill was just asked. Taking the most-remaining
    skill is what achieves the theoretical minimum number of repeats: the
    obvious alternative - take the first skill that differs - strands the
    majority skill at the end of the list, where every remaining item is
    forced to sit next to another of its own.

    When one skill supplies more than half the session, some adjacency is
    unavoidable; this ordering hits that floor rather than exceeding it.

    ``last_skill`` seeds the run with the skill of whatever already precedes
    this block, so the seam between the warm-up questions and the rest of
    the session is interleaved too rather than being a blind spot.
    """
    groups: dict[str, list[Candidate]] = {}
    for candidate in chosen:
        groups.setdefault(candidate.item.skill_id, []).append(candidate)

    ordered: list[Candidate] = []
    while any(groups.values()):
        available = [skill for skill, items in groups.items() if items]
        options = [skill for skill in available if skill != last_skill] or available
        # Most-remaining first; ties broken by skill id so the result is
        # reproducible for a given input.
        skill = max(options, key=lambda s: (len(groups[s]), s))
        ordered.append(groups[skill].pop(0))
        last_skill = skill

    return ordered


def build_session(
    candidates: list[Candidate],
    *,
    length: int,
    target_success: float = 0.82,
    review_fraction: float = 0.5,
    new_fraction: float = 0.25,
    warmup: int = 2,
    seed: int | None = None,
) -> list[Item]:
    """Assemble one session's worth of items, in the order to ask them."""
    if not candidates:
        return []

    rng = random.Random(seed)
    length = max(1, length)

    n_review = int(round(length * review_fraction))
    n_new = int(round(length * new_fraction))

    chosen: list[Candidate] = []
    used: set[str] = set()

    def take(picked: list[Candidate]) -> None:
        for candidate in picked:
            if candidate.item.item_key not in used and len(chosen) < length:
                used.add(candidate.item.item_key)
                chosen.append(candidate)

    take(_pick_review(candidates, n_review))
    take(_pick_new([c for c in candidates if c.item.item_key not in used], n_new, rng))
    take(_pick_practice(
        [c for c in candidates if c.item.item_key not in used],
        length - len(chosen), target_success, rng,
    ))

    # Still short - the pool is small, so allow anything not yet used.
    if len(chosen) < length:
        leftovers = [c for c in candidates if c.item.item_key not in used]
        rng.shuffle(leftovers)
        take(leftovers)

    ordered = _interleave(chosen, rng)

    # Pull the surest things he knows to the front for the opening win,
    # preferring a different skill for each so the warm-up is interleaved
    # like the rest of the session.
    if warmup > 0 and len(ordered) > warmup:
        by_confidence = sorted(ordered, key=lambda c: -c.p_correct)
        # Vary the skill across the warm-up where possible, but only within
        # a shortlist of the most confident items. Confidence is the point
        # of the warm-up; dropping to a question he will probably miss just
        # to change subject would defeat it.
        shortlist = by_confidence[: max(warmup * 3, warmup)]
        confident: list[Candidate] = []
        used_skills: set[str] = set()
        for candidate in shortlist:
            if len(confident) >= warmup:
                break
            if candidate.item.skill_id not in used_skills:
                confident.append(candidate)
                used_skills.add(candidate.item.skill_id)
        # Not enough distinct skills in the shortlist - top up by
        # confidence and accept the repeat.
        if len(confident) < warmup:
            chosen_keys = {c.item.item_key for c in confident}
            for candidate in by_confidence:
                if len(confident) >= warmup:
                    break
                if candidate.item.item_key not in chosen_keys:
                    confident.append(candidate)

        confident_keys = {c.item.item_key for c in confident}
        rest = [c for c in ordered if c.item.item_key not in confident_keys]
        ordered = confident + _interleave(
            rest, rng, last_skill=confident[-1].item.skill_id if confident else None
        )

    return [c.item for c in ordered]
