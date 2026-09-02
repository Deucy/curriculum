"""Reading and spelling item pools.

A note on what can honestly be graded offline. Real reading means looking
at a word and saying it aloud, and grading that needs speech recognition,
which we deliberately do not have - no microphone, no audio leaving the
house. So the reading skills are built the other way round: the voice says
the word and he picks it out of four written options. That genuinely tests
whether he can map sound to print, which is the skill that matters at this
age, and it grades cleanly with no model in the loop.

Spelling is typed, and is the one place he produces the answer himself.

Distractors are chosen to look like the answer - same first letter, same
length, same word family - because a child who is guessing from the shape
of a word should get it wrong here, not slip through.
"""

from __future__ import annotations

import random
import re

from .items import Item
from . import wordlists as wl


# Instructions for the listen-and-find items. A sight word is by
# definition one of the commonest words in English, so "Find the word"
# gives the game away when the answer happens to be *find* or *the* - the
# child can read it straight off the instruction. There is no single
# wording that avoids every such word, so the prompt is chosen per item:
# the first candidate that does not contain the answer wins.
_FIND_PROMPTS = (
    "Find the word",
    "Which one did you hear?",
    "Tap the word you heard",
    "Listen, then choose",
)
_FIND_FALLBACK = "\U0001F442 ?"

# The same problem in the spelling pool: "Spell the word you hear" cannot
# be the instruction when the word to spell is *the*, *word*, or *you*.
_SPELL_PROMPTS = (
    "Spell the word you hear",
    "Type what you heard",
    "Write it down",
    "Now spell it",
)


def safe_prompt(answer: str, candidates: tuple[str, ...] = _FIND_PROMPTS) -> str:
    """Pick an instruction that does not contain the answer as a word."""
    pattern = re.compile(r"\b" + re.escape(answer.lower()) + r"\b")
    for candidate in candidates:
        if not pattern.search(candidate.lower()):
            return candidate
    return _FIND_FALLBACK


def _similar_words(target: str, pool: list[str], rng: random.Random, k: int = 3) -> list[str]:
    """Pick distractors that are genuinely confusable with the target."""
    candidates = [w for w in pool if w.lower() != target.lower()]

    def similarity(word: str) -> tuple[int, int, int]:
        same_first = 1 if word[:1].lower() == target[:1].lower() else 0
        same_len = 1 if len(word) == len(target) else 0
        shared = len(set(word.lower()) & set(target.lower()))
        return (same_first, same_len, shared)

    candidates.sort(key=similarity, reverse=True)
    # Draw from a shortlist of the most confusable rather than always the
    # top three, so the same four options do not appear every single time.
    shortlist = candidates[: max(k * 3, k)]
    if len(shortlist) <= k:
        return shortlist
    return rng.sample(shortlist, k)


def letter_sounds_pool() -> list[Item]:
    """Hear a sound, find the letter that makes it."""
    rng = random.Random("letters")
    letters = list(wl.LETTER_SOUNDS)
    items = []
    for letter in letters:
        example = wl.LETTER_EXAMPLE_WORDS[letter]
        distractors = rng.sample([l for l in letters if l != letter], 3)
        options = [letter] + distractors
        rng.shuffle(options)
        items.append(Item(
            skill_id="letter_sounds",
            item_key=f"letter:{letter}",
            item_type="choice",
            prompt="Which letter makes that sound?",
            speech=f"{example}. {example} starts with which letter?",
            answer=letter,
            choices=tuple(options),
            domain="reading",
            listen_only=True,
            hint=f"{example} begins with the {wl.LETTER_SOUNDS[letter]} sound.",
        ))
    return items


def beginning_sounds_pool() -> list[Item]:
    """Which of these words starts with that sound?"""
    rng = random.Random("beginnings")
    words = sorted(set(wl.ALL_CVC_WORDS))
    items = []
    for word in words:
        first = word[0]
        distractors = [w for w in words if w[0] != first]
        options = [word] + rng.sample(distractors, 3)
        rng.shuffle(options)
        items.append(Item(
            skill_id="beginning_sounds",
            item_key=f"begin:{word}",
            item_type="choice",
            prompt="Which word starts with that sound?",
            # Speak an example word rather than a bare phoneme - a browser
            # voice reading "lll" produces noise, but "leaf" is unmistakable.
            speech=f"Which word starts like {wl.LETTER_EXAMPLE_WORDS[first]}?",
            answer=word,
            choices=tuple(options),
            domain="reading",
            listen_only=True,
            hint=f"Listen to the first sound in {wl.LETTER_EXAMPLE_WORDS[first]}.",
        ))
    return items


def cvc_reading_pool() -> list[Item]:
    """Hear a short word, find it in print.

    Distractors come from the same word family, so "cat" is offered against
    "hat" and "mat" - he has to attend to the first letter, not the shape.
    """
    rng = random.Random("cvc")
    items = []
    for family, words in wl.CVC_FAMILIES.items():
        for word in words:
            same_family = [w for w in words if w != word]
            others = [w for w in wl.ALL_CVC_WORDS if w not in words]
            distractors = rng.sample(same_family, min(2, len(same_family)))
            while len(distractors) < 3:
                pick = rng.choice(others)
                if pick not in distractors:
                    distractors.append(pick)
            options = [word] + distractors
            rng.shuffle(options)
            items.append(Item(
                skill_id="cvc_reading",
                item_key=f"cvc:{word}",
                item_type="choice",
                prompt=safe_prompt(word),
                speech=f"Find the word {word}",
                answer=word,
                choices=tuple(options),
                domain="reading",
                listen_only=True,
                hint=f"It rhymes with the other {family} words. Listen to the first sound.",
            ))
    return items


def rhyming_pool() -> list[Item]:
    rng = random.Random("rhyme")
    items = []
    all_words = [w for group in wl.RHYME_GROUPS for w in group]
    for group in wl.RHYME_GROUPS:
        for i, word in enumerate(group):
            rhyme = group[(i + 1) % len(group)]
            outsiders = [w for w in all_words if w not in group]
            options = [rhyme] + rng.sample(outsiders, 3)
            rng.shuffle(options)
            items.append(Item(
                skill_id="rhyming",
                item_key=f"rhyme:{word}",
                item_type="choice",
                prompt=f"Which word rhymes with {word}?",
                speech=f"Which word rhymes with {word}?",
                answer=rhyme,
                choices=tuple(options),
                domain="reading",
                hint="Rhyming words end with the same sound.",
            ))
    return items


def sight_words_pool(list_name: str) -> list[Item]:
    """Hear a sight word, find it in print."""
    rng = random.Random(f"sight{list_name}")
    words = wl.DOLCH_LISTS[list_name]
    everything = [w for lst in wl.DOLCH_LISTS.values() for w in lst]
    items = []
    for word in words:
        distractors = _similar_words(word, everything, rng, k=3)
        options = [word] + distractors
        rng.shuffle(options)
        items.append(Item(
            skill_id=f"sight_words_{list_name}",
            item_key=f"sight:{word}",
            item_type="choice",
            prompt=safe_prompt(word),
            speech=f"Find the word {word}",
            answer=word,
            choices=tuple(options),
            domain="reading",
            listen_only=True,
            hint="Look at the first letter first.",
        ))
    return items


def spelling_pool(skill_id: str, words: list[str], hint_prefix: str = "") -> list[Item]:
    """Hear a word, type it. The only place he produces rather than picks."""
    items = []
    for word in words:
        items.append(Item(
            skill_id=skill_id,
            item_key=f"spell:{word}",
            item_type="text",
            prompt=safe_prompt(word, _SPELL_PROMPTS),
            speech=f"Spell the word: {word}. {word}.",
            answer=word,
            choices=(),
            domain="spelling",
            listen_only=True,
            hint=hint_prefix or f"It has {len(word)} letters. Sound it out slowly.",
        ))
    return items
