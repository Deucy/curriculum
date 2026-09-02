"""Word data for the reading and spelling skills.

The Dolch lists (Edward Dolch, 1936) are long out of copyright and remain
the standard set of high-frequency words for early readers - they account
for a large share of the words in any beginner book, and most of them
cannot be sounded out, so they have to be recognised on sight.

CVC (consonant-vowel-consonant) words are grouped into the word families
they rhyme in, because that is how the pattern actually gets taught: once
"cat" clicks, "hat" and "mat" come almost free.
"""

from __future__ import annotations

DOLCH_PRE_PRIMER = [
    "a", "and", "away", "big", "blue", "can", "come", "down", "find", "for",
    "funny", "go", "help", "here", "I", "in", "is", "it", "jump", "little",
    "look", "make", "me", "my", "not", "one", "play", "red", "run", "said",
    "see", "the", "three", "to", "two", "up", "we", "where", "yellow", "you",
]

DOLCH_PRIMER = [
    "all", "am", "are", "at", "ate", "be", "black", "brown", "but", "came",
    "did", "do", "eat", "four", "get", "good", "have", "he", "into", "like",
    "must", "new", "no", "now", "on", "our", "out", "please", "pretty", "ran",
    "ride", "saw", "say", "she", "so", "soon", "that", "there", "they", "this",
    "too", "under", "want", "was", "well", "went", "what", "white", "who",
    "will", "with", "yes",
]

DOLCH_FIRST_GRADE = [
    "after", "again", "an", "any", "as", "ask", "by", "could", "every", "fly",
    "from", "give", "going", "had", "has", "her", "him", "his", "how", "just",
    "know", "let", "live", "may", "of", "old", "once", "open", "over", "put",
    "round", "some", "stop", "take", "thank", "them", "then", "think", "walk",
    "were", "when",
]

# Grouped by their shared ending so a session can lean on the pattern
# rather than treating every word as an unrelated fact.
CVC_FAMILIES: dict[str, list[str]] = {
    "-at": ["cat", "hat", "bat", "mat", "rat", "sat", "fat", "pat"],
    "-an": ["can", "man", "pan", "ran", "fan", "van", "tan"],
    "-ap": ["cap", "map", "nap", "tap", "lap", "gap"],
    "-ag": ["bag", "tag", "wag", "rag", "jag"],
    "-et": ["get", "jet", "net", "pet", "wet", "let", "met"],
    "-en": ["hen", "pen", "ten", "den", "men"],
    "-ed": ["bed", "fed", "led", "red", "wed"],
    "-ig": ["big", "dig", "fig", "pig", "wig"],
    "-in": ["bin", "fin", "pin", "win", "tin"],
    "-it": ["bit", "fit", "hit", "sit", "pit", "kit"],
    "-op": ["hop", "mop", "pop", "top", "cop"],
    "-ot": ["cot", "dot", "got", "hot", "lot", "pot"],
    "-og": ["dog", "fog", "hog", "jog", "log"],
    "-ug": ["bug", "hug", "jug", "mug", "rug", "tug"],
    "-un": ["bun", "fun", "run", "sun"],
    "-ut": ["but", "cut", "hut", "nut"],
}

ALL_CVC_WORDS = [w for words in CVC_FAMILIES.values() for w in words]

# Letter sounds as they are actually taught: the short sound, not the
# letter name. Spelled out phonetically so the parent dashboard and the
# speech prompt agree on what is being asked.
LETTER_SOUNDS: dict[str, str] = {
    "a": "aaa (as in apple)", "b": "buh (as in ball)", "c": "kuh (as in cat)",
    "d": "duh (as in dog)", "e": "eh (as in egg)", "f": "fff (as in fish)",
    "g": "guh (as in goat)", "h": "huh (as in hat)", "i": "ih (as in igloo)",
    "j": "juh (as in jam)", "k": "kuh (as in kite)", "l": "lll (as in leaf)",
    "m": "mmm (as in moon)", "n": "nnn (as in nest)", "o": "ah (as in octopus)",
    "p": "puh (as in pig)", "q": "kwuh (as in queen)", "r": "rrr (as in rain)",
    "s": "sss (as in sun)", "t": "tuh (as in top)", "u": "uh (as in umbrella)",
    "v": "vvv (as in van)", "w": "wuh (as in web)", "x": "ks (as in fox)",
    "y": "yuh (as in yo-yo)", "z": "zzz (as in zebra)",
}

# The example word is what gets spoken aloud, since a browser voice cannot
# pronounce a bare phoneme convincingly.
LETTER_EXAMPLE_WORDS: dict[str, str] = {
    "a": "apple", "b": "ball", "c": "cat", "d": "dog", "e": "egg",
    "f": "fish", "g": "goat", "h": "hat", "i": "igloo", "j": "jam",
    "k": "kite", "l": "leaf", "m": "moon", "n": "nest", "o": "octopus",
    "p": "pig", "q": "queen", "r": "rain", "s": "sun", "t": "top",
    "u": "umbrella", "v": "van", "w": "web", "x": "fox", "y": "yo-yo",
    "z": "zebra",
}

RHYME_GROUPS: list[list[str]] = [
    ["cat", "hat", "bat", "mat"],
    ["dog", "log", "frog", "hog"],
    ["sun", "run", "fun", "bun"],
    ["bed", "red", "head", "bread"],
    ["star", "car", "jar", "far"],
    ["tree", "bee", "see", "key"],
    ["cake", "lake", "snake", "rake"],
    ["night", "light", "kite", "bite"],
    ["moon", "spoon", "soon", "balloon"],
    ["chair", "bear", "hair", "pear"],
]

DOLCH_LISTS = {
    "pre_primer": DOLCH_PRE_PRIMER,
    "primer": DOLCH_PRIMER,
    "first_grade": DOLCH_FIRST_GRADE,
}
