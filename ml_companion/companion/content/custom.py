"""Content you add yourself - this week's spelling list, his science unit.

This is the answer to "whatever he's studying in school". You drop words or
questions in from the parent dashboard (or by editing one JSON file) and
they become first-class skills: tracked by the same knowledge model,
scheduled by the same forgetting curve, mixed into the same sessions.

Three kinds of list:

* ``spelling`` - he hears the word and types it
* ``sight``    - he hears the word and picks it out of four
* ``quiz``     - a question you wrote, with the answer and three wrong options

Nothing here needs the network, and the file is plain JSON so you can edit
it in any text editor if that is faster than the dashboard.
"""

from __future__ import annotations

import json
import random
import re
from pathlib import Path

from .items import Item
from .reading import safe_prompt, spelling_pool, _similar_words

VALID_KINDS = ("spelling", "sight", "quiz")


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", str(text).lower()).strip("_")
    return slug or "list"


def load_lists(path: Path) -> list[dict]:
    """Read the custom-content file, tolerating an absent or empty one."""
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        # A hand-edited file with a stray comma should not take the whole
        # app down at breakfast; the dashboard surfaces the problem instead.
        return []
    lists = data.get("lists", []) if isinstance(data, dict) else []
    return [l for l in lists if isinstance(l, dict) and l.get("kind") in VALID_KINDS]


def save_lists(path: Path, lists: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"lists": lists}, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def normalise_list(raw: dict) -> dict | None:
    """Clean one incoming list from the dashboard into storable shape."""
    kind = raw.get("kind")
    if kind not in VALID_KINDS:
        return None

    title = str(raw.get("title", "")).strip() or "Untitled list"
    list_id = _slug(raw.get("id") or title)

    if kind in ("spelling", "sight"):
        words = [
            str(w).strip() for w in raw.get("words", []) if str(w).strip()
        ]
        # Duplicates would get two forgetting curves for one word.
        seen, unique = set(), []
        for w in words:
            if w.lower() not in seen:
                seen.add(w.lower())
                unique.append(w)
        if not unique:
            return None
        return {"id": list_id, "title": title, "kind": kind, "words": unique}

    questions = []
    for q in raw.get("questions", []):
        if not isinstance(q, dict):
            continue
        text = str(q.get("q", "")).strip()
        answer = str(q.get("a", "")).strip()
        if not text or not answer:
            continue
        choices = [str(c).strip() for c in q.get("choices", []) if str(c).strip()]
        questions.append({"q": text, "a": answer, "choices": choices})
    if not questions:
        return None
    return {"id": list_id, "title": title, "kind": kind, "questions": questions}


def skill_id_for(list_def: dict) -> str:
    return f"custom_{list_def['id']}"


def build_items(list_def: dict) -> list[Item]:
    """Turn one stored list into a pool of practice items."""
    skill_id = skill_id_for(list_def)
    kind = list_def["kind"]
    rng = random.Random(skill_id)

    if kind == "spelling":
        items = spelling_pool(skill_id, list_def["words"])
        # Re-tag so the dashboard groups these under "school work" rather
        # than lumping them in with the built-in spelling skills.
        return [
            Item(**{**item.to_dict(), "domain": "custom",
                    "choices": tuple(item.choices)})
            for item in items
        ]

    if kind == "sight":
        words = list_def["words"]
        items = []
        for word in words:
            pool = words if len(words) >= 4 else words
            distractors = _similar_words(word, pool, rng, k=3)
            # A three-word list cannot fill four options from itself.
            filler = ["the", "and", "look", "went", "some", "here"]
            while len(distractors) < 3:
                pick = rng.choice(filler)
                if pick != word and pick not in distractors:
                    distractors.append(pick)
            options = [word] + distractors[:3]
            rng.shuffle(options)
            items.append(Item(
                skill_id=skill_id,
                item_key=f"custom:{list_def['id']}:{word}",
                item_type="choice",
                prompt=safe_prompt(word),
                speech=f"Find the word {word}",
                answer=word,
                choices=tuple(options),
                domain="custom",
                listen_only=True,
                hint="Look at the first letter first.",
            ))
        return items

    items = []
    for index, q in enumerate(list_def["questions"]):
        choices = list(q["choices"])
        if q["a"] not in choices:
            choices.insert(0, q["a"])
        rng.shuffle(choices)
        items.append(Item(
            skill_id=skill_id,
            item_key=f"custom:{list_def['id']}:q{index}",
            item_type="choice" if len(choices) >= 2 else "text",
            prompt=q["q"],
            speech=q["q"],
            answer=q["a"],
            choices=tuple(choices) if len(choices) >= 2 else (),
            domain="custom",
            hint="",
        ))
    return items
