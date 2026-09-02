"""Math item pools for early elementary.

Each function returns the *complete, bounded* pool for one skill rather
than generating a random question on demand. That costs a little memory and
buys something important: the scheduler can track "7 + 5" as its own fact
with its own forgetting curve, instead of treating every addition question
as interchangeable.

Distractors are chosen to be wrong in the ways children are actually wrong
- off by one, the two numbers stuck together, the other operation - so a
wrong answer is informative rather than random.
"""

from __future__ import annotations

import random
from .items import Item

DOMAIN = "math"


def _choices(correct: int, distractors: list[int], rng: random.Random) -> tuple[str, ...]:
    """Four options: the answer plus three plausible near-misses."""
    pool: list[int] = []
    for d in distractors:
        if d != correct and d >= 0 and d not in pool:
            pool.append(d)

    # Top up from the neighbourhood if the hand-picked distractors collided.
    offset = 1
    while len(pool) < 3:
        for candidate in (correct + offset, correct - offset):
            if candidate >= 0 and candidate != correct and candidate not in pool:
                pool.append(candidate)
            if len(pool) >= 3:
                break
        offset += 1

    options = [correct] + pool[:3]
    rng.shuffle(options)
    return tuple(str(o) for o in options)


def counting_pool(max_n: int = 10, min_n: int = 1) -> list[Item]:
    """Count the dots. The bedrock skill - a numeral is meaningless without it.

    Bands must not overlap. Every pool owns its facts exclusively, because
    ``item_key`` is the identity the forgetting curve is stored against - if
    two skills both emitted ``count:5`` they would share one review history
    and re-drill the same fact under two names.
    """
    rng = random.Random(f"count{min_n}_{max_n}")
    items = []
    for n in range(min_n, max_n + 1):
        items.append(Item(
            skill_id=f"count_to_{max_n}",
            item_key=f"count:{n}",
            item_type="choice",
            prompt="How many?",
            speech="How many do you see?",
            answer=str(n),
            choices=_choices(n, [n - 1, n + 1, n + 2], rng),
            domain=DOMAIN,
            dots=n,
            hint="Touch each one as you count.",
        ))
    return items


def number_recognition_pool(max_n: int = 20) -> list[Item]:
    """Hear a number, find the numeral."""
    rng = random.Random("numrec")
    items = []
    for n in range(0, max_n + 1):
        items.append(Item(
            skill_id="number_recognition",
            item_key=f"numeral:{n}",
            item_type="choice",
            prompt="Which one is it?",
            speech=f"Find the number {n}",
            answer=str(n),
            choices=_choices(n, [n + 1, n - 1, n + 10 if n < 10 else n - 10], rng),
            domain=DOMAIN,
            listen_only=True,
            hint="Listen again, then look at each number.",
        ))
    return items


def compare_pool(max_n: int = 20) -> list[Item]:
    """Which number is bigger? Comparison, not arithmetic."""
    rng = random.Random("compare")
    items = []
    seen = set()
    for a in range(1, max_n + 1):
        for b in range(1, max_n + 1):
            if a == b:
                continue
            key = tuple(sorted((a, b)))
            if key in seen:
                continue
            # Near-equal pairs are the ones that actually test the idea;
            # 2 versus 19 can be answered by looking at the digits.
            if abs(a - b) > 5:
                continue
            seen.add(key)
            bigger = max(a, b)
            items.append(Item(
                skill_id="compare_numbers",
                item_key=f"cmp:{key[0]}v{key[1]}",
                item_type="choice",
                prompt="Which is more?",
                speech="Which number is more?",
                answer=str(bigger),
                choices=tuple(str(x) for x in rng.sample([a, b], 2)),
                domain=DOMAIN,
                hint="The bigger number is the one you would rather have.",
            ))
    return items


def addition_pool(
    max_sum: int,
    skill_id: str,
    as_choice: bool = True,
    min_sum: int = 1,
    exclude_doubles: bool = False,
) -> list[Item]:
    """Addition facts whose total falls in [min_sum, max_sum].

    ``exclude_doubles`` hands 6+6 through 10+10 to the dedicated doubles
    skill, which teaches them as a set before general teen addition.
    """
    rng = random.Random(f"add{min_sum}_{max_sum}")
    items = []
    for a in range(0, max_sum + 1):
        for b in range(0, max_sum + 1):
            total = a + b
            if total > max_sum or total < min_sum:
                continue
            if exclude_doubles and a == b:
                continue
            items.append(Item(
                skill_id=skill_id,
                item_key=f"add:{a}+{b}",
                item_type="choice" if as_choice else "number",
                prompt=f"{a} + {b} = ?",
                speech=f"What is {a} plus {b}?",
                answer=str(total),
                choices=_choices(total, [total + 1, total - 1, a * 10 + b], rng)
                if as_choice else (),
                domain=DOMAIN,
                hint=f"Start at {a} and count up {b} more.",
            ))
    return items


def subtraction_pool(
    max_n: int, skill_id: str, as_choice: bool = True, min_n: int = 1
) -> list[Item]:
    """Subtraction facts whose starting number falls in [min_n, max_n]."""
    rng = random.Random(f"sub{min_n}_{max_n}")
    items = []
    for a in range(min_n, max_n + 1):
        for b in range(0, a + 1):
            result = a - b
            items.append(Item(
                skill_id=skill_id,
                item_key=f"sub:{a}-{b}",
                item_type="choice" if as_choice else "number",
                prompt=f"{a} - {b} = ?",
                speech=f"What is {a} take away {b}?",
                answer=str(result),
                # a + b is the classic error: the child sees two numbers and
                # adds out of habit.
                choices=_choices(result, [result + 1, result - 1, a + b], rng)
                if as_choice else (),
                domain=DOMAIN,
                hint=f"Start at {a} and count back {b}.",
            ))
    return items


def doubles_pool(max_n: int = 10, min_n: int = 6) -> list[Item]:
    """The big doubles, memorised as a set.

    Starts at 6+6 because the small ones already live in the addition bands.
    These are the bridge across ten: a child who knows 7+7 can get 7+8.
    """
    rng = random.Random(f"doubles{min_n}_{max_n}")
    items = []
    for n in range(min_n, max_n + 1):
        total = n * 2
        items.append(Item(
            skill_id="doubles",
            item_key=f"dbl:{n}",
            item_type="choice",
            prompt=f"{n} + {n} = ?",
            speech=f"What is double {n}?",
            answer=str(total),
            choices=_choices(total, [total + 1, total - 1, total + 2], rng),
            domain=DOMAIN,
            hint="Doubles are two of the same number.",
        ))
    return items


def make_ten_pool() -> list[Item]:
    """The number bonds to ten - the single most useful set of facts here."""
    rng = random.Random("maketen")
    items = []
    for a in range(0, 11):
        b = 10 - a
        items.append(Item(
            skill_id="make_ten",
            item_key=f"mk10:{a}",
            item_type="choice",
            prompt=f"{a} + ? = 10",
            speech=f"{a} plus what makes 10?",
            answer=str(b),
            choices=_choices(b, [b + 1, b - 1, a], rng),
            domain=DOMAIN,
            hint="Use your fingers - how many more to get to ten?",
        ))
    return items


def missing_addend_pool(max_sum: int = 9) -> list[Item]:
    """4 + ? = 9. Totals stop below ten - the bonds to ten are their own skill."""
    rng = random.Random("missing")
    items = []
    for total in range(2, max_sum + 1):
        for a in range(1, total):
            b = total - a
            items.append(Item(
                skill_id="missing_addend",
                item_key=f"miss:{a}+?={total}",
                item_type="choice",
                prompt=f"{a} + ? = {total}",
                speech=f"{a} plus what makes {total}?",
                answer=str(b),
                choices=_choices(b, [b + 1, b - 1, total], rng),
                domain=DOMAIN,
                hint=f"Count up from {a} until you reach {total}.",
            ))
    return items


def skip_count_pool(step: int, limit: int = 60) -> list[Item]:
    """Show a run of the sequence, ask for the next one."""
    rng = random.Random(f"skip{step}")
    items = []
    for start_index in range(1, (limit // step) - 2):
        sequence = [step * (start_index + i) for i in range(3)]
        nxt = step * (start_index + 3)
        shown = ", ".join(str(s) for s in sequence)
        items.append(Item(
            skill_id=f"skip_count_{step}",
            item_key=f"skip{step}:{sequence[0]}",
            item_type="choice",
            prompt=f"{shown}, ?",
            speech=f"What comes next? {shown}",
            answer=str(nxt),
            choices=_choices(nxt, [nxt + step, nxt - 1, nxt + 1], rng),
            domain=DOMAIN,
            hint=f"We are counting by {step}s.",
        ))
    return items
