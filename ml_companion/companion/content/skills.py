"""The skill graph.

Every skill names its prerequisites, and a skill stays locked until those
are mastered. That ordering is the difference between a companion and a
worksheet generator: subtraction within twenty is not withheld to be
strict, it is withheld because a child who is still counting on his fingers
for 6 + 3 will only learn from it that maths is miserable.

Pools are built once and cached. The whole content set is a few thousand
small objects, which is nothing, and building them eagerly keeps the
scheduler's inner loop free of surprises.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from typing import Callable

from .items import Item
from . import math_gen as mg
from . import reading as rd
from . import wordlists as wl
from . import custom as cu


@dataclass(frozen=True)
class Skill:
    id: str
    title: str            # shown to the parent
    domain: str           # "math" | "reading" | "spelling" | "custom"
    build: Callable[[], list[Item]]
    prereqs: tuple[str, ...] = ()
    blurb: str = ""       # one line for the dashboard

    def items(self) -> list[Item]:
        return _pool(self.id, self.build)


_POOL_CACHE: dict[str, list[Item]] = {}


def _pool(skill_id: str, build: Callable[[], list[Item]]) -> list[Item]:
    if skill_id not in _POOL_CACHE:
        _POOL_CACHE[skill_id] = build()
    return _POOL_CACHE[skill_id]


BUILTIN_SKILLS: tuple[Skill, ...] = (
    # ---- Number sense -------------------------------------------------
    Skill("count_to_10", "Counting to 10", "math",
          lambda: mg.counting_pool(10),
          blurb="Counting objects one at a time."),
    Skill("count_to_20", "Counting to 20", "math",
          lambda: mg.counting_pool(20, min_n=11), ("count_to_10",),
          blurb="Counting past ten without losing track."),
    Skill("number_recognition", "Reading numerals", "math",
          lambda: mg.number_recognition_pool(20), ("count_to_10",),
          blurb="Hearing a number and finding the written numeral."),
    Skill("compare_numbers", "Bigger or smaller", "math",
          lambda: mg.compare_pool(20), ("number_recognition",),
          blurb="Deciding which of two numbers is more."),

    # ---- Addition -----------------------------------------------------
    Skill("add_within_5", "Adding to 5", "math",
          lambda: mg.addition_pool(5, "add_within_5"), ("count_to_10",),
          blurb="The first addition facts."),
    Skill("add_within_10", "Adding to 10", "math",
          lambda: mg.addition_pool(10, "add_within_10", min_sum=6), ("add_within_5",),
          blurb="Addition facts up to ten."),
    Skill("doubles", "Doubles", "math",
          lambda: mg.doubles_pool(10), ("add_within_10",),
          blurb="6+6 through 10+10 - the bridge across ten."),
    Skill("make_ten", "Number bonds to 10", "math",
          lambda: mg.make_ten_pool(), ("add_within_10",),
          blurb="The pairs that make ten. The most reusable facts here."),
    Skill("missing_addend", "Missing numbers", "math",
          lambda: mg.missing_addend_pool(9), ("add_within_10",),
          blurb="4 + ? = 9. The first taste of algebra."),
    Skill("add_within_20", "Adding to 20", "math",
          lambda: mg.addition_pool(
              20, "add_within_20", min_sum=11, exclude_doubles=True),
          ("add_within_10", "make_ten"),
          blurb="Crossing ten, using the number bonds."),

    # ---- Subtraction --------------------------------------------------
    Skill("sub_within_5", "Taking away to 5", "math",
          lambda: mg.subtraction_pool(5, "sub_within_5"), ("add_within_5",),
          blurb="The first subtraction facts."),
    Skill("sub_within_10", "Taking away to 10", "math",
          lambda: mg.subtraction_pool(10, "sub_within_10", min_n=6),
          ("sub_within_5", "add_within_10"),
          blurb="Subtraction facts up to ten."),
    Skill("sub_within_20", "Taking away to 20", "math",
          lambda: mg.subtraction_pool(20, "sub_within_20", min_n=11),
          ("sub_within_10", "add_within_20"),
          blurb="Subtracting across ten."),

    # ---- Counting patterns --------------------------------------------
    Skill("skip_count_2", "Counting by 2s", "math",
          lambda: mg.skip_count_pool(2, 40), ("count_to_20",),
          blurb="2, 4, 6 - the groundwork for multiplication."),
    Skill("skip_count_5", "Counting by 5s", "math",
          lambda: mg.skip_count_pool(5, 60), ("count_to_20",),
          blurb="5, 10, 15 - and later, telling the time."),
    Skill("skip_count_10", "Counting by 10s", "math",
          lambda: mg.skip_count_pool(10, 120), ("count_to_20",),
          blurb="10, 20, 30 - place value starts here."),

    # ---- Phonics and reading ------------------------------------------
    Skill("letter_sounds", "Letter sounds", "reading",
          lambda: rd.letter_sounds_pool(),
          blurb="Which letter makes which sound."),
    Skill("beginning_sounds", "First sounds in words", "reading",
          lambda: rd.beginning_sounds_pool(), ("letter_sounds",),
          blurb="Hearing the sound a word starts with."),
    Skill("rhyming", "Rhyming", "reading",
          lambda: rd.rhyming_pool(), ("letter_sounds",),
          blurb="Hearing that words end the same way."),
    Skill("cvc_reading", "Sounding out short words", "reading",
          lambda: rd.cvc_reading_pool(), ("beginning_sounds",),
          blurb="cat, dog, sun - three-letter words in print."),

    # ---- Sight words ---------------------------------------------------
    Skill("sight_words_pre_primer", "First sight words", "reading",
          lambda: rd.sight_words_pool("pre_primer"),
          blurb="Dolch pre-primer: the, and, said - words you cannot sound out."),
    Skill("sight_words_primer", "More sight words", "reading",
          lambda: rd.sight_words_pool("primer"), ("sight_words_pre_primer",),
          blurb="Dolch primer list."),
    Skill("sight_words_first_grade", "Year one sight words", "reading",
          lambda: rd.sight_words_pool("first_grade"), ("sight_words_primer",),
          blurb="Dolch first grade list."),

    # ---- Spelling ------------------------------------------------------
    Skill("spell_cvc", "Spelling short words", "spelling",
          lambda: rd.spelling_pool("spell_cvc", wl.ALL_CVC_WORDS), ("cvc_reading",),
          blurb="Typing cat, dog, sun from hearing them."),
    Skill("spell_sight_words", "Spelling sight words", "spelling",
          # "I" is not a spelling test, and any word that can be sounded
          # out belongs to spell_cvc - two skills must never claim the same
          # item_key or they would share one review history.
          lambda: rd.spelling_pool(
              "spell_sight_words",
              [w for w in wl.DOLCH_PRE_PRIMER
               if w != "I" and w.lower() not in set(wl.ALL_CVC_WORDS)]),
          ("sight_words_pre_primer",),
          blurb="Typing the words he already recognises."),
)


def custom_skill(list_def: dict) -> Skill:
    """Wrap one parent-supplied list as a skill.

    School work has no prerequisites on purpose - if it is what he is doing
    in class this week, it should appear this week.
    """
    skill_id = cu.skill_id_for(list_def)
    kind_label = {"spelling": "Spelling", "sight": "Reading", "quiz": "Questions"}
    return Skill(
        id=skill_id,
        title=list_def["title"],
        domain="custom",
        build=lambda: cu.build_items(list_def),
        prereqs=(),
        blurb=f"{kind_label.get(list_def['kind'], 'Practice')} from school.",
    )


def all_skills(custom_lists: list[dict] | None = None) -> list[Skill]:
    skills = list(BUILTIN_SKILLS)
    for list_def in custom_lists or []:
        skills.append(custom_skill(list_def))
    return skills


def skill_map(custom_lists: list[dict] | None = None) -> dict[str, Skill]:
    return {s.id: s for s in all_skills(custom_lists)}


def unlocked(
    skills: list[Skill],
    mastery: dict[str, float],
    threshold: float = 0.75,
) -> list[Skill]:
    """Which skills he is allowed to see right now.

    A prerequisite counts as met a little below full mastery, because
    waiting for certainty on every foundation before showing anything new
    makes for very boring sessions.
    """
    return [
        s for s in skills
        if all(mastery.get(p, 0.0) >= threshold for p in s.prereqs)
    ]


def clear_cache() -> None:
    """Drop cached pools - needed after the parent edits a custom list."""
    _POOL_CACHE.clear()
