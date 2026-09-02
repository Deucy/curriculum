"""Tests for the orchestrator: the full answer loop against a real database."""

import importlib
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SECONDS_PER_DAY = 86400.0


class EngineTestCase(unittest.TestCase):
    """Each test gets its own data directory - never the real child's."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        os.environ["COMPANION_DATA_DIR"] = self._tmp.name

        from companion import config as config_module
        self.config = importlib.reload(config_module)
        from companion import db as db_module
        from companion import engine as engine_module
        from companion.content import skills as skills_module

        importlib.reload(db_module)
        self.engine_module = importlib.reload(engine_module)
        skills_module.clear_cache()

        self.db = db_module.Database(self.config.DB_PATH)
        self.companion = self.engine_module.Companion(self.db)

    def tearDown(self):
        self._tmp.cleanup()
        os.environ.pop("COMPANION_DATA_DIR", None)

    def item_for(self, skill_id, index=0):
        return self.companion.skills[skill_id].items()[index]

    def answer_correctly(self, skill_id, count, response_ms=900, session_id=None):
        items = self.companion.skills[skill_id].items()
        for i in range(count):
            item = items[i % len(items)]
            self.companion.record_answer(
                item, item.answer, session_id=session_id, response_ms=response_ms)


class TestSessionAssembly(EngineTestCase):
    def test_a_new_child_gets_a_full_session(self):
        session_id, items = self.companion.next_session(12)
        self.assertEqual(len(items), 12)
        self.assertIsNotNone(session_id)

    def test_a_new_child_only_sees_unlocked_skills(self):
        _, items = self.companion.next_session(12)
        starting = {s.id for s in self.companion.skills.values() if not s.prereqs}
        for item in items:
            self.assertIn(item.skill_id, starting)

    def test_locked_skills_open_up_as_prerequisites_are_met(self):
        available = {c.item.skill_id for c in self.companion._candidates()}
        self.assertNotIn("add_within_5", available)

        self.answer_correctly("count_to_10", 30)

        available = {c.item.skill_id for c in self.companion._candidates()}
        self.assertIn("add_within_5", available)


class TestRecordingAnswers(EngineTestCase):
    def test_a_correct_answer_raises_mastery(self):
        item = self.item_for("count_to_10")
        result = self.companion.record_answer(item, item.answer, response_ms=900)
        self.assertTrue(result.correct)
        self.assertGreater(result.mastery_after, result.mastery_before)

    def test_a_wrong_answer_is_recorded_as_wrong(self):
        item = self.item_for("count_to_10")
        result = self.companion.record_answer(item, "definitely wrong", response_ms=900)
        self.assertFalse(result.correct)
        self.assertEqual(result.correct_answer, item.answer)

    def test_a_slow_correct_answer_counts_for_less_than_a_fast_one(self):
        """Finger-counting must not read the same as fluent recall."""
        fast_item = self.item_for("count_to_10", 0)
        fast = self.companion.record_answer(fast_item, fast_item.answer, response_ms=700)

        # A second companion on a clean database, same item, slow answer.
        other = self.engine_module.Companion(self.db, learner_id=None)
        with tempfile.TemporaryDirectory() as directory:
            from companion.db import Database
            fresh_db = Database(Path(directory) / "x.db")
            other = self.engine_module.Companion(fresh_db)
            slow_item = other.skills["count_to_10"].items()[0]
            slow = other.record_answer(slow_item, slow_item.answer, response_ms=14000)

        fast_gain = fast.mastery_after - fast.mastery_before
        slow_gain = slow.mastery_after - slow.mastery_before
        self.assertGreater(fast_gain, slow_gain)

    def test_a_missed_item_comes_back_within_the_session(self):
        item = self.item_for("count_to_10")
        result = self.companion.record_answer(item, "wrong", response_ms=2000)
        self.assertLess(result.next_review_days * 24 * 60, 10)  # under ten minutes

    def test_a_known_item_is_pushed_out(self):
        item = self.item_for("count_to_10")
        for _ in range(4):
            result = self.companion.record_answer(item, item.answer, response_ms=800)
        self.assertGreater(result.next_review_days, 0.5)

    def test_the_attempt_is_logged(self):
        item = self.item_for("count_to_10")
        self.companion.record_answer(item, item.answer, response_ms=800)
        self.assertEqual(self.db.attempt_count(self.companion.learner_id), 1)

    def test_answers_are_graded_case_insensitively(self):
        item = self.item_for("sight_words_pre_primer")
        result = self.companion.record_answer(
            item, item.answer.upper(), response_ms=900)
        self.assertTrue(result.correct)


class TestCoverageGate(EngineTestCase):
    def test_a_short_streak_is_not_mastery(self):
        """The regression: four right answers marked an 89-item skill mastered."""
        item = self.item_for("cvc_reading")
        for _ in range(10):
            self.companion.record_answer(item, item.answer, response_ms=700)

        row = self._skill_row("cvc_reading")
        self.assertGreater(row["mastery"], 0.9)          # confident
        self.assertNotEqual(row["status"], "mastered")   # but not mastered
        self.assertEqual(row["seen_items"], 1)

    def test_a_mastered_skill_keeps_offering_new_items_until_covered(self):
        """The deadlock: 'mastered' stopped new items, freezing coverage."""
        self.answer_correctly("count_to_10", 6)
        skills = {c.item.skill_id for c in self.companion._candidates() if c.is_new}
        self.assertIn("count_to_10", skills)

    def test_full_coverage_plus_confidence_is_mastery(self):
        self.answer_correctly("count_to_10", 40)  # pool of 10, needs 8 distinct
        row = self._skill_row("count_to_10")
        self.assertEqual(row["status"], "mastered")
        self.assertGreaterEqual(row["seen_items"], row["coverage_needed"])

    def _skill_row(self, skill_id):
        return next(
            r for r in self.companion.dashboard()["skills"] if r["id"] == skill_id)


class TestCustomContent(EngineTestCase):
    def _add_list(self):
        from companion.content import custom
        cleaned = custom.normalise_list({
            "title": "Week 12", "kind": "spelling",
            "words": ["because", "friend", "their", "would"]})
        custom.save_lists(self.config.CUSTOM_CONTENT_PATH, [cleaned])
        self.companion.reload_custom_content()
        return cleaned

    def test_a_saved_list_becomes_a_skill(self):
        cleaned = self._add_list()
        self.assertIn("custom_week_12", self.companion.skills)
        self.assertEqual(len(self.companion.skills["custom_week_12"].items()), 4)

    def test_school_work_reaches_the_very_next_session(self):
        """The regression where an added list got zero slots for days."""
        self.answer_correctly("count_to_10", 40)
        self.answer_correctly("letter_sounds", 40)
        self._add_list()
        _, items = self.companion.next_session(12)
        custom_items = [i for i in items if i.skill_id == "custom_week_12"]
        self.assertGreater(len(custom_items), 0)

    def test_removing_a_list_removes_the_skill(self):
        from companion.content import custom
        self._add_list()
        custom.save_lists(self.config.CUSTOM_CONTENT_PATH, [])
        self.companion.reload_custom_content()
        self.assertNotIn("custom_week_12", self.companion.skills)


class TestFitting(EngineTestCase):
    def test_refit_needs_history(self):
        report = self.companion.refit()
        self.assertEqual(report["skills_fitted"], [])
        self.assertFalse(report["recall_fitted"])

    def test_refit_fits_a_skill_with_enough_answers(self):
        self.answer_correctly("count_to_10", 60)
        report = self.companion.refit()
        self.assertIn("count_to_10", report["skills_fitted"])
        state = self.db.skill_states(self.companion.learner_id)["count_to_10"]
        self.assertIsNotNone(state["params"])
        self.assertIsNotNone(state["fitted_at"])

    def test_mastery_is_replayed_under_the_new_parameters(self):
        """Not patched forward - the old estimate came from other parameters."""
        self.answer_correctly("count_to_10", 60)
        before = self.db.skill_states(self.companion.learner_id)["count_to_10"]
        self.companion.refit()
        after = self.db.skill_states(self.companion.learner_id)["count_to_10"]
        self.assertIsNotNone(after["params"])
        # Replayed value must be consistent with the stored parameters.
        from companion.models import bkt
        rows = self.db.attempts_for_skill(self.companion.learner_id, "count_to_10")
        expected = bkt.mastery_trace(
            [bool(r["correct"]) for r in rows],
            bkt.BKTParams.from_dict(after["params"]))[-1]
        self.assertAlmostEqual(after["p_mastery"], expected, places=6)

    def test_same_session_repeats_are_excluded_from_the_forgetting_model(self):
        """Answering twice in one minute measures nothing about retention."""
        self.answer_correctly("count_to_10", 30)
        observations = self.companion._recall_observations()
        self.assertEqual(observations, [])

    def test_spread_out_history_does_train_the_forgetting_model(self):
        """The path a compressed simulation can never reach."""
        learner_id = self.companion.learner_id
        item = self.item_for("count_to_10")
        now = time.time()

        # Hand-write an attempt log spread over three months.
        with self.db.connect() as conn:
            for day in range(60):
                for index in range(3):
                    key = f"count:{index + 1}"
                    conn.execute(
                        """INSERT INTO attempts
                           (learner_id, session_id, skill_id, item_key, correct,
                            response_ms, position, asked_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                        (learner_id, None, "count_to_10", key,
                         1 if (day + index) % 4 else 0, 1200, 0,
                         now - (60 - day) * SECONDS_PER_DAY))

        observations = self.companion._recall_observations()
        self.assertGreater(len(observations), 25)

        report = self.companion.refit()
        self.assertTrue(report["recall_fitted"])
        stored = self.db.get_model_state(learner_id, self.engine_module.RECALL_WEIGHTS_KEY)
        self.assertIsNotNone(stored)
        self.assertIn("bias", stored)

    def test_automatic_refit_fires_only_on_the_threshold(self):
        self.answer_correctly("count_to_10", self.config.REFIT_EVERY_N_ATTEMPTS - 1)
        # One short of the threshold: no automatic re-fit has run, so no
        # parameters have been stored yet.
        state = self.db.skill_states(self.companion.learner_id)["count_to_10"]
        self.assertIsNone(state["params"])
        self.assertFalse(self.companion.maybe_refit())

        item = self.item_for("count_to_10")
        # This answer lands exactly on the threshold and triggers the re-fit.
        self.companion.record_answer(item, item.answer, response_ms=800)
        state = self.db.skill_states(self.companion.learner_id)["count_to_10"]
        self.assertIsNotNone(state["params"])


class TestCuriosityAndDashboard(EngineTestCase):
    def test_a_known_question_is_answered_and_stored(self):
        result = self.companion.ask_question("why is the sky blue?")
        self.assertEqual(result["source"], "fact_bank")
        self.assertFalse(result["needs_parent"])
        self.assertEqual(len(self.db.questions(self.companion.learner_id)), 1)

    def test_an_unknown_question_is_queued_for_the_parent(self):
        self.companion.ask_question("how do trains work?")
        pending = self.db.questions(self.companion.learner_id, pending_only=True)
        self.assertEqual(len(pending), 1)

    def test_dashboard_reports_every_skill(self):
        data = self.companion.dashboard()
        self.assertEqual(len(data["skills"]), len(self.companion.skills))
        self.assertIn("summary", data)
        self.assertIn("model", data)

    def test_dashboard_survives_an_empty_history(self):
        data = self.companion.dashboard()
        self.assertEqual(data["summary"]["total_attempts"], 0)
        self.assertEqual(data["summary"]["accuracy"], 0.0)
        self.assertEqual(data["summary"]["streak_days"], 0)

    def test_streak_counts_today(self):
        session_id, items = self.companion.next_session(6)
        item = items[0]
        self.companion.record_answer(
            item, item.answer, session_id=session_id, response_ms=800)
        self.companion.end_session(session_id)
        self.assertEqual(self.companion.dashboard()["summary"]["streak_days"], 1)

    def test_session_summary_counts_correctly(self):
        session_id, items = self.companion.next_session(6)
        for index, item in enumerate(items):
            response = item.answer if index % 2 == 0 else "wrong"
            self.companion.record_answer(
                item, response, session_id=session_id, response_ms=900)
        summary = self.companion.end_session(session_id)
        self.assertEqual(summary["items"], 6)
        self.assertEqual(summary["correct"], 3)
        self.assertAlmostEqual(summary["accuracy"], 0.5)


if __name__ == "__main__":
    unittest.main()
