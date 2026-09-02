"""The unit of practice.

Two identifiers matter and they are deliberately different:

* ``skill_id`` is what the knowledge-tracing model tracks. "Can he add
  within ten?"
* ``item_key`` is what the spaced-repetition model tracks. "Does he still
  remember that 7 + 5 is 12?"

Keeping them separate is what lets the companion say *this particular fact*
needs review while the surrounding skill is otherwise solid.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict


@dataclass(frozen=True)
class Item:
    skill_id: str
    item_key: str
    item_type: str          # "choice" | "number" | "text"
    prompt: str             # what appears on screen
    answer: str             # canonical correct answer, compared lowercased
    domain: str             # "math" | "reading" | "spelling" | "custom"
    speech: str = ""        # what the voice reads aloud
    choices: tuple[str, ...] = ()
    hint: str = ""
    # Draw this many counting dots above the question. Small children need
    # something to count before the symbol means anything.
    dots: int = 0
    # Hide the written prompt so the question can only be heard. Used for
    # listening skills, where showing the word would give the answer away.
    listen_only: bool = False

    def to_dict(self) -> dict:
        data = asdict(self)
        data["choices"] = list(self.choices)
        if not self.speech:
            data["speech"] = self.prompt
        return data

    def check(self, response: str) -> bool:
        return normalise(response) == normalise(self.answer)


def normalise(text: str) -> str:
    """Forgiving comparison.

    A six-year-old typing an answer will add spaces and stray capitals. He
    should not lose a star over either.
    """
    return " ".join(str(text).strip().lower().split())
