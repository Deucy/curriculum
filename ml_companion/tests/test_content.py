"""Tests for the item pools and the skill graph."""

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from companion.content import curiosity, custom, skills as skills_mod, wordlists as wl
from companion.content.items import Item, normalise


class TestItem(unittest.TestCase):
    def test_answers_are_compared_forgivingly(self):
        item = Item("s", "k", "text", "Spell it", "Cat", "spelling")
        for response in ("cat", "CAT", "  Cat ", "cat  "):
            self.assertTrue(item.check(response))
        self.assertFalse(item.check("cot"))

    def test_internal_whitespace_collapses(self):
        self.assertEqual(normalise("  a   b  "), "a b")

    def test_public_form_falls_back_to_prompt_for_speech(self):
        item = Item("s", "k", "choice", "How many?", "3", "math")
        self.assertEqual(item.to_dict()["speech"], "How many?")


class TestSkillGraph(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skills = skills_mod.all_skills()

    def test_every_skill_has_items(self):
        for skill in self.skills:
            self.assertTrue(skill.items(), f"{skill.id} has an empty pool")

    def test_item_keys_are_globally_unique(self):
        """Two skills sharing an item_key would share one forgetting curve.

        This is the regression that let count_to_20 inherit count_to_10's
        review history, and had spell_cvc and spell_sight_words fighting
        over four words.
        """
        owner = {}
        collisions = []
        for skill in self.skills:
            for item in skill.items():
                if item.item_key in owner:
                    collisions.append((item.item_key, owner[item.item_key], skill.id))
                owner[item.item_key] = skill.id
        self.assertEqual(collisions, [])

    def test_items_report_their_own_skill(self):
        for skill in self.skills:
            for item in skill.items():
                self.assertEqual(item.skill_id, skill.id)

    def test_multiple_choice_items_are_well_formed(self):
        for skill in self.skills:
            for item in skill.items():
                if item.item_type != "choice":
                    continue
                self.assertIn(item.answer, item.choices, item.item_key)
                self.assertEqual(
                    len(set(item.choices)), len(item.choices),
                    f"{item.item_key} has a repeated option")
                self.assertGreaterEqual(len(item.choices), 2, item.item_key)

    def test_every_item_can_be_spoken(self):
        for skill in self.skills:
            for item in skill.items():
                spoken = item.to_dict()["speech"]
                self.assertTrue(spoken.strip(), item.item_key)

    def test_listen_only_items_do_not_show_the_answer(self):
        """If the prompt contains the answer, hearing it is pointless.

        Matched on word boundaries: a single-letter answer like "a" is a
        substring of half the words in English, and "which letter makes
        that sound?" gives nothing away.
        """
        for skill in self.skills:
            for item in skill.items():
                if not item.listen_only:
                    continue
                pattern = r"\b" + re.escape(item.answer.lower()) + r"\b"
                self.assertIsNone(
                    re.search(pattern, item.prompt.lower()), item.item_key)

    def test_prerequisites_all_exist(self):
        ids = {s.id for s in self.skills}
        for skill in self.skills:
            for prereq in skill.prereqs:
                self.assertIn(prereq, ids, f"{skill.id} wants missing {prereq}")

    def test_prerequisite_graph_is_acyclic(self):
        lookup = {s.id: s for s in self.skills}
        colour: dict[str, int] = {}

        def visit(node: str) -> bool:
            if colour.get(node) == 1:
                return True
            if colour.get(node) == 2:
                return False
            colour[node] = 1
            for prereq in lookup[node].prereqs:
                if visit(prereq):
                    return True
            colour[node] = 2
            return False

        for skill in self.skills:
            self.assertFalse(visit(skill.id), f"cycle through {skill.id}")

    def test_a_beginner_has_somewhere_to_start(self):
        open_now = skills_mod.unlocked(self.skills, {})
        self.assertTrue(open_now)
        for skill in open_now:
            self.assertEqual(skill.prereqs, ())

    def test_progress_unlocks_more(self):
        before = len(skills_mod.unlocked(self.skills, {}))
        after = len(skills_mod.unlocked(
            self.skills,
            {"count_to_10": 0.95, "letter_sounds": 0.95, "add_within_5": 0.95},
        ))
        self.assertGreater(after, before)

    def test_math_bands_do_not_overlap(self):
        lookup = {s.id: s for s in self.skills}
        small = {i.item_key for i in lookup["add_within_5"].items()}
        medium = {i.item_key for i in lookup["add_within_10"].items()}
        large = {i.item_key for i in lookup["add_within_20"].items()}
        self.assertEqual(small & medium, set())
        self.assertEqual(medium & large, set())
        self.assertEqual(small & large, set())


class TestCustomContent(unittest.TestCase):
    def test_spelling_list_is_cleaned(self):
        cleaned = custom.normalise_list({
            "title": "Week 12 Spelling", "kind": "spelling",
            "words": ["because", " friend ", "because", "", "their"]})
        self.assertEqual(cleaned["id"], "week_12_spelling")
        self.assertEqual(cleaned["words"], ["because", "friend", "their"])

    def test_bad_kind_is_rejected(self):
        self.assertIsNone(custom.normalise_list({"kind": "nonsense"}))

    def test_empty_list_is_rejected(self):
        self.assertIsNone(
            custom.normalise_list({"title": "x", "kind": "spelling", "words": []}))

    def test_quiz_needs_question_and_answer(self):
        self.assertIsNone(custom.normalise_list({
            "title": "x", "kind": "quiz", "questions": [{"q": "only a question"}]}))

    def test_quiz_items_always_include_the_answer(self):
        cleaned = custom.normalise_list({
            "title": "Plants", "kind": "quiz",
            "questions": [{"q": "What do plants need?", "a": "water",
                           "choices": ["rocks", "sand", "socks"]}]})
        for item in custom.build_items(cleaned):
            self.assertIn(item.answer, item.choices)
            self.assertEqual(item.domain, "custom")

    def test_short_sight_list_still_gets_four_options(self):
        cleaned = custom.normalise_list(
            {"title": "Tricky", "kind": "sight", "words": ["said", "was"]})
        for item in custom.build_items(cleaned):
            self.assertEqual(len(set(item.choices)), 4)
            self.assertIn(item.answer, item.choices)

    def test_custom_items_carry_the_custom_domain(self):
        cleaned = custom.normalise_list(
            {"title": "Sp", "kind": "spelling", "words": ["because"]})
        for item in custom.build_items(cleaned):
            self.assertEqual(item.domain, "custom")

    def test_missing_file_is_not_an_error(self):
        self.assertEqual(custom.load_lists(Path("/nope/nothing.json")), [])

    def test_corrupt_file_is_not_an_error(self, ):
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            handle.write("{ this is not json,,, }")
            path = Path(handle.name)
        self.assertEqual(custom.load_lists(path), [])
        path.unlink()

    def test_save_and_load_round_trip(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "custom.json"
            lists = [custom.normalise_list(
                {"title": "A", "kind": "spelling", "words": ["cat"]})]
            custom.save_lists(path, lists)
            self.assertEqual(custom.load_lists(path), lists)


class TestCuriosity(unittest.TestCase):
    def setUp(self):
        curiosity.set_answerer(None)

    tearDown = setUp

    def test_known_questions_are_answered_locally(self):
        for question in ("why is the sky blue?", "how do birds fly",
                         "what makes a rainbow", "why do i have to sleep",
                         "what happened to the dinosaurs"):
            response = curiosity.answer_question(question)
            self.assertEqual(response.source, "fact_bank", question)
            self.assertFalse(response.needs_parent)

    def test_unknown_questions_go_to_the_parent(self):
        for question in ("how do trains work?", "why does grandma live far away"):
            response = curiosity.answer_question(question)
            self.assertEqual(response.source, "saved_for_parent", question)
            self.assertTrue(response.needs_parent)

    def test_an_ambiguous_single_keyword_does_not_decide(self):
        # "cold" appears in several entries and must not answer alone.
        self.assertEqual(
            curiosity.answer_question("why is it cold").source, "saved_for_parent")

    def test_empty_question_is_handled(self):
        self.assertFalse(curiosity.answer_question("").needs_parent)

    def test_registered_answerer_takes_over_the_gaps(self):
        curiosity.set_answerer(lambda q: "A machine answer.")
        self.assertTrue(curiosity.has_answerer())
        response = curiosity.answer_question("how do trains work?")
        self.assertEqual(response.source, "answerer")
        self.assertFalse(response.needs_parent)

    def test_answerer_does_not_override_the_fact_bank(self):
        curiosity.set_answerer(lambda q: "A machine answer.")
        self.assertEqual(
            curiosity.answer_question("why is the sky blue?").source, "fact_bank")

    def test_a_crashing_answerer_never_loses_the_question(self):
        def broken(question):
            raise RuntimeError("no model loaded")

        curiosity.set_answerer(broken)
        response = curiosity.answer_question("how do trains work?")
        self.assertEqual(response.source, "saved_for_parent")
        self.assertTrue(response.needs_parent)

    def test_an_answerer_returning_nothing_falls_through(self):
        curiosity.set_answerer(lambda q: None)
        self.assertEqual(
            curiosity.answer_question("how do trains work?").source,
            "saved_for_parent")


class TestWordLists(unittest.TestCase):
    def test_every_letter_has_a_sound_and_an_example(self):
        self.assertEqual(set(wl.LETTER_SOUNDS), set(wl.LETTER_EXAMPLE_WORDS))
        self.assertEqual(len(wl.LETTER_SOUNDS), 26)

    def test_cvc_words_are_three_letters(self):
        for word in wl.ALL_CVC_WORDS:
            self.assertEqual(len(word), 3, word)

    def test_cvc_families_actually_rhyme(self):
        for family, words in wl.CVC_FAMILIES.items():
            ending = family.lstrip("-")
            for word in words:
                self.assertTrue(word.endswith(ending), f"{word} not in {family}")

    def test_no_duplicate_cvc_words(self):
        self.assertEqual(len(wl.ALL_CVC_WORDS), len(set(wl.ALL_CVC_WORDS)))


if __name__ == "__main__":
    unittest.main()
