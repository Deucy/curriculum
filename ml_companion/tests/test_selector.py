"""Tests for the session-assembly policy."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from companion.content.items import Item
from companion.models.selector import Candidate, build_session


def make(skill, index, *, p_correct=0.8, p_recall=1.0, is_new=False,
         is_due=False, mastery=0.5, priority=0.0, domain="math"):
    return Candidate(
        item=Item(skill, f"{skill}:{index}", "choice", "q", "a", domain),
        p_correct=p_correct, p_recall=p_recall, is_new=is_new,
        is_due=is_due, skill_mastery=mastery, priority=priority)


class TestBuildSession(unittest.TestCase):
    def test_empty_pool_gives_an_empty_session(self):
        self.assertEqual(build_session([], length=10), [])

    def test_session_has_the_requested_length(self):
        pool = [make("s%d" % (i % 3), i) for i in range(60)]
        self.assertEqual(len(build_session(pool, length=12, seed=1)), 12)

    def test_a_small_pool_does_not_repeat_items(self):
        pool = [make("s", i) for i in range(5)]
        session = build_session(pool, length=12, seed=1)
        self.assertEqual(len(session), 5)
        self.assertEqual(len({i.item_key for i in session}), 5)

    def test_no_item_appears_twice(self):
        pool = [make("s%d" % (i % 4), i) for i in range(80)]
        session = build_session(pool, length=20, seed=2)
        self.assertEqual(len({i.item_key for i in session}), len(session))

    def test_skills_are_interleaved(self):
        pool = []
        for skill in ("a", "b", "c"):
            pool.extend(make(skill, i) for i in range(20))
        session = build_session(pool, length=12, seed=3)
        skills = [i.skill_id for i in session]
        adjacent = sum(1 for x, y in zip(skills, skills[1:]) if x == y)
        self.assertEqual(adjacent, 0)

    def test_interleaving_hits_the_theoretical_minimum(self):
        """When one skill dominates, some adjacency is unavoidable.

        The floor is 2*m - n - 1 repeats for a majority skill of m items in
        a session of n. The ordering must not exceed it.
        """
        for dominant in (6, 9, 11):
            pool = [make("big", i) for i in range(dominant)]
            pool += [make("small%d" % i, i) for i in range(12 - dominant)]
            session = build_session(pool, length=12, warmup=0, seed=12)
            skills = [i.skill_id for i in session]
            adjacent = sum(1 for x, y in zip(skills, skills[1:]) if x == y)
            floor = max(0, 2 * dominant - len(session) - 1)
            self.assertLessEqual(adjacent, floor, f"dominant={dominant}")

    def test_a_single_skill_still_produces_a_session(self):
        pool = [make("only", i) for i in range(30)]
        self.assertEqual(len(build_session(pool, length=10, seed=4)), 10)

    def test_it_opens_with_something_he_can_do(self):
        pool = [make("a", i, p_correct=0.30) for i in range(20)]
        pool += [make("b", i, p_correct=0.97) for i in range(20)]
        session = build_session(pool, length=12, warmup=2, seed=5)
        lookup = {c.item.item_key: c for c in pool}
        self.assertGreaterEqual(lookup[session[0].item_key].p_correct, 0.9)
        self.assertGreaterEqual(lookup[session[1].item_key].p_correct, 0.9)

    def test_the_most_faded_items_are_reviewed_first(self):
        pool = [make("a", i, is_due=True, p_recall=0.2 + i * 0.05) for i in range(10)]
        pool += [make("b", i, is_due=False) for i in range(20)]
        session = build_session(pool, length=8, warmup=0, seed=6)
        keys = {i.item_key for i in session}
        # The two most-faded due items must be in there.
        self.assertIn("a:0", keys)
        self.assertIn("a:1", keys)

    def test_new_material_is_capped(self):
        pool = [make("new", i, is_new=True, mastery=0.4) for i in range(60)]
        pool += [make("old", i, is_new=False, mastery=0.4) for i in range(60)]
        session = build_session(pool, length=12, new_fraction=0.25, seed=7)
        new_count = sum(1 for i in session if i.skill_id == "new")
        self.assertLessEqual(new_count, 4)

    def test_all_new_pool_still_fills_the_session(self):
        """A brand-new child has nothing but new items."""
        pool = [make("s%d" % (i % 3), i, is_new=True) for i in range(60)]
        self.assertEqual(len(build_session(pool, length=12, seed=8)), 12)

    def test_school_work_outranks_a_half_learned_builtin(self):
        """The regression where an added spelling list never appeared."""
        pool = [make("builtin", i, is_new=True, mastery=0.75) for i in range(40)]
        pool += [make("custom_week12", i, is_new=True, mastery=0.15,
                      priority=1.0, domain="custom") for i in range(10)]
        session = build_session(pool, length=12, seed=9)
        custom_count = sum(1 for i in session if i.skill_id == "custom_week12")
        self.assertGreater(custom_count, 0)

    def test_selection_is_deterministic_for_a_seed(self):
        pool = [make("s%d" % (i % 3), i) for i in range(60)]
        first = [i.item_key for i in build_session(pool, length=12, seed=99)]
        second = [i.item_key for i in build_session(pool, length=12, seed=99)]
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
