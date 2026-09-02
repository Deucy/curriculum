"""The Curiosity Journal: what happens when he asks his own question.

A five-year-old's best questions arrive sideways in the middle of a maths
session, and losing them is a small tragedy. So there is a big "I have a
question" button, and nothing he asks is ever dropped.

Being straight about the limits, since this runs entirely offline: a local
program with no language model cannot answer "why do we have shadows?" out
of nowhere. What it does instead:

1. Match the question against a small curated bank of the things children
   this age actually ask, and answer it properly if it matches.
2. Otherwise, take the question seriously, tell him it has been saved, and
   put it in the parent's queue - a list of exactly the things your son is
   curious about, waiting for you at the dinner table.

If you later want machine answers for the unmatched ones, ``set_answerer``
is the single hook for it: hand it any callable and it gets first refusal
on every question. Nothing else in the app changes, and until you do that,
no question text leaves the machine.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Protocol

STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "do", "does", "did", "why",
    "how", "what", "when", "where", "who", "can", "could", "would", "should",
    "to", "of", "in", "on", "at", "for", "and", "or", "but", "it", "its",
    "we", "i", "you", "they", "he", "she", "them", "there", "that", "this",
    "so", "if", "my", "me", "have", "has", "get", "got", "be", "come", "from",
    "some", "any", "all", "up", "down", "out", "with", "make", "makes",
}

# Curated because a hand-written answer for a six-year-old beats a
# generated one: short, concrete, no jargon, and it ends by pointing at
# something he can go and look at.
FACT_BANK: list[dict] = [
    {"keywords": {"sky", "blue"},
     "answer": "Sunlight looks white, but it is really all the colours mixed together. When it hits the air, the blue part bounces around the most and scatters everywhere - so when you look up, blue is what reaches your eyes from every direction."},
    {"keywords": {"sky", "red", "sunset", "orange", "evening"},
     "answer": "At sunset the light travels through much more air to reach you. The blue gets scattered away before it arrives, and the reds and oranges are what is left over."},
    {"keywords": {"rain", "water", "clouds", "cloud"},
     "answer": "Clouds are made of billions of tiny water droplets floating in the air. When enough of them bump together they make a drop too heavy to float - and that drop falls as rain."},
    {"keywords": {"rainbow", "rainbows", "colours", "colors"},
     "answer": "A rainbow happens when sunlight shines through raindrops. Each drop bends the light and splits it into all its colours, like a tiny prism. You always see them with the sun behind you."},
    {"keywords": {"moon", "shape", "changes", "phases"},
     "answer": "The moon does not make its own light - it reflects the sun. As it circles the Earth we see different amounts of its lit-up half, which is why it looks like a sliver some nights and a circle on others."},
    {"keywords": {"stars", "star", "twinkle", "night"},
     "answer": "Stars are enormous balls of burning gas, so far away they look like dots. They seem to twinkle because their light wobbles as it passes through the moving air above us."},
    {"keywords": {"sun", "hot", "fire", "burning"},
     "answer": "The sun is a star - a giant ball of gas so heavily squeezed in the middle that it makes its own energy. That energy takes about eight minutes to travel here as light and warmth."},
    {"keywords": {"shadow", "shadows", "dark"},
     "answer": "A shadow is the space where your body blocked the light from getting through. Move closer to a lamp and your shadow grows, because you block more of the light."},
    {"keywords": {"dinosaurs", "dinosaur", "extinct", "died"},
     "answer": "Dinosaurs lived for over 150 million years. About 66 million years ago an asteroid the size of a city hit the Earth, which changed the weather so much that most of them could not survive. Birds are the dinosaurs that made it through."},
    {"keywords": {"birds", "bird", "fly", "flying", "wings"},
     "answer": "Birds have hollow bones that make them light, and wings shaped so that air moves faster over the top than underneath. That difference lifts them up."},
    {"keywords": {"fish", "breathe", "underwater", "gills"},
     "answer": "Fish have gills instead of lungs. Water flows over the gills, and the gills pull the oxygen out of the water - the same oxygen you get from the air."},
    {"keywords": {"plants", "plant", "grow", "green", "leaves"},
     "answer": "Plants make their own food out of sunlight, water and the air, using the green stuff in their leaves. That is why a plant in a dark cupboard goes pale and floppy."},
    {"keywords": {"sleep", "sleeping", "tired", "dream", "dreams"},
     "answer": "While you sleep your brain sorts through everything that happened and files away what is worth keeping. It is also when your body does most of its growing and repairing."},
    {"keywords": {"heart", "beat", "beating", "blood", "pulse"},
     "answer": "Your heart is a muscle about the size of your fist, and it squeezes about once a second to push blood everywhere in your body. Run around and it speeds up, because your muscles are asking for more."},
    {"keywords": {"sick", "germs", "cold", "wash", "hands"},
     "answer": "Germs are living things far too small to see. They spread when we touch things and then touch our faces - which is exactly why washing your hands works so well."},
    {"keywords": {"teeth", "tooth", "fall", "lose", "loose"},
     "answer": "Your first teeth are sized for a small mouth. As your jaw grows, the roots of the baby teeth dissolve to make room for bigger grown-up teeth pushing up behind them."},
    {"keywords": {"volcano", "volcanoes", "lava", "erupt"},
     "answer": "Deep under the ground the rock is so hot it has melted. When enough pressure builds up, that melted rock pushes up through a crack in the surface - and that is an eruption."},
    {"keywords": {"earthquake", "earthquakes", "shake", "ground"},
     "answer": "The Earth's surface is broken into huge slabs that slide very slowly past each other. Sometimes they catch, pressure builds, and when they finally slip, the ground shakes."},
    {"keywords": {"gravity", "fall", "down", "falling"},
     "answer": "Everything with mass pulls on everything else. The Earth is so enormous that its pull is the one you notice - it is what brings you back down every time you jump."},
    {"keywords": {"magnet", "magnets", "stick", "metal"},
     "answer": "Inside a magnet, tiny parts of the metal are all lined up pointing the same way. Together they make a pulling force strong enough to grab certain metals, like iron and steel."},
    {"keywords": {"snow", "ice", "freeze", "frozen", "cold"},
     "answer": "When water gets cold enough, its tiny pieces slow down and lock into a pattern - that is ice. Snowflakes form that pattern high in a cloud, six sides every time."},
    {"keywords": {"seasons", "summer", "winter", "season"},
     "answer": "The Earth is tilted as it goes around the sun. For half the year your half of the world leans towards the sun and gets summer; the other half it leans away and gets winter."},
    {"keywords": {"why", "sky", "night", "dark"},
     "answer": "The Earth spins all the way round once a day. When your side is turned away from the sun, there is no sunlight reaching you - and that is night."},
    {"keywords": {"butterfly", "caterpillar", "cocoon", "change"},
     "answer": "A caterpillar builds a case around itself and then almost completely rebuilds its body inside it. Weeks later a butterfly comes out - same animal, entirely new shape."},
    {"keywords": {"echo", "sound", "hear", "loud"},
     "answer": "Sound travels as a wiggle in the air. When that wiggle hits a big hard wall it bounces back to you, and you hear the same sound a moment later - an echo."},
]

# Overlap is scored by how *distinctive* the matched words are rather than
# how many there are. A child's question is five words long, so demanding
# two matches loses "what makes a rainbow"; but "rainbow" appears in only
# one entry and is therefore decisive on its own, while "cold" shows up in
# several and should never decide anything by itself.
MIN_MATCH_SCORE = 0.9

HOLDING_RESPONSES = [
    "That is a brilliant question, and I want to get it right. I have written it in your question book so we can find out together.",
    "Ooh - I do not know that one yet. It is safe in your question book, and you can ask about it later.",
    "What a good thing to wonder about. I have saved it so you do not forget to ask.",
]


class Answerer(Protocol):
    """Optional plug-in point for machine answers.

    Implement this and register it with ``set_answerer`` if you decide you
    want a language model handling the questions the fact bank misses. It
    returns ``None`` when it has nothing useful, and the parent queue takes
    over as before.
    """

    def __call__(self, question: str) -> str | None: ...


_answerer: Answerer | None = None


def set_answerer(fn: Answerer | None) -> None:
    """Register (or clear) an external answerer. Off by default."""
    global _answerer
    _answerer = fn


def has_answerer() -> bool:
    return _answerer is not None


@dataclass(frozen=True)
class CuriosityResponse:
    answer: str
    source: str          # "fact_bank" | "answerer" | "saved_for_parent"
    needs_parent: bool


def _content_words(question: str) -> set[str]:
    words = re.findall(r"[a-z']+", question.lower())
    return {w for w in words if w not in STOPWORDS and len(w) > 2}


def _keyword_frequencies() -> dict[str, int]:
    """How many entries each keyword appears in - computed once."""
    counts: dict[str, int] = {}
    for entry in FACT_BANK:
        for word in entry["keywords"]:
            counts[word] = counts.get(word, 0) + 1
    return counts


_KEYWORD_FREQUENCY = _keyword_frequencies()


def _score(question_words: set[str], keywords: set[str]) -> float:
    """Sum of 1/frequency over the matched keywords.

    A keyword unique to one entry scores 1.0 and clears the bar alone; one
    shared by three entries scores 0.33 and needs company.
    """
    return sum(
        1.0 / _KEYWORD_FREQUENCY.get(word, 1)
        for word in (question_words & keywords)
    )


def answer_question(question: str, *, seed: int = 0) -> CuriosityResponse:
    """Try the fact bank, then any registered answerer, then the parent queue."""
    question = (question or "").strip()
    if not question:
        return CuriosityResponse(
            "Ask me anything you are wondering about!", "fact_bank", False
        )

    words = _content_words(question)
    best, best_score = None, 0.0
    for entry in FACT_BANK:
        score = _score(words, entry["keywords"])
        if score > best_score:
            best, best_score = entry, score

    if best is not None and best_score >= MIN_MATCH_SCORE:
        return CuriosityResponse(best["answer"], "fact_bank", False)

    if _answerer is not None:
        try:
            generated = _answerer(question)
        except Exception:
            # A failing answerer must never cost him his question.
            generated = None
        if generated:
            return CuriosityResponse(str(generated), "answerer", False)

    holding = HOLDING_RESPONSES[seed % len(HOLDING_RESPONSES)]
    return CuriosityResponse(holding, "saved_for_parent", True)
