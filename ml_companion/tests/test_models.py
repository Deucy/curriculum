"""Tests for the three models: knowledge tracing, forgetting, fluency."""

import math
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from companion.models import bkt, fluency, recall


class TestBKT(unittest.TestCase):
    def test_correct_answer_raises_mastery(self):
        params = bkt.BKTParams()
        self.assertGreater(bkt.update(0.5, True, params), 0.5)

    def test_wrong_answer_lowers_posterior(self):
        params = bkt.BKTParams(p_learn=0.0)  # isolate the Bayes step
        self.assertLess(bkt.update(0.5, False, params), 0.5)

    def test_mastery_stays_a_probability(self):
        params = bkt.BKTParams()
        for start in (0.0, 0.01, 0.5, 0.99, 1.0):
            for correct in (True, False):
                value = bkt.update(start, correct, params)
                self.assertGreaterEqual(value, 0.0)
                self.assertLessEqual(value, 1.0)

    def test_prediction_between_guess_and_one_minus_slip(self):
        params = bkt.BKTParams()
        self.assertAlmostEqual(bkt.predict_correct(0.0, params), params.p_guess)
        self.assertAlmostEqual(bkt.predict_correct(1.0, params), 1 - params.p_slip)

    def test_extreme_parameters_do_not_divide_by_zero(self):
        params = bkt.BKTParams(p_init=0.0, p_learn=0.0, p_slip=0.0, p_guess=0.0)
        self.assertEqual(bkt.update(0.0, True, params), 0.0)

    def test_fit_returns_defaults_without_enough_data(self):
        params, n = bkt.fit([[True, False, True]])
        self.assertEqual(params, bkt.BKTParams())
        self.assertEqual(n, 3)

    def test_fit_recovers_a_high_slip_learner(self):
        """A learner who knows the material but taps wrong should fit a high slip."""
        rng = random.Random(11)
        truth = bkt.BKTParams(p_init=0.9, p_learn=0.1, p_slip=0.35, p_guess=0.1)
        sequences = []
        for _ in range(4):
            mastery, run = truth.p_init, []
            for _ in range(40):
                correct = rng.random() < bkt.predict_correct(mastery, truth)
                run.append(correct)
                mastery = bkt.update(mastery, correct, truth)
            sequences.append(run)

        fitted, n = bkt.fit(sequences)
        self.assertEqual(n, 160)
        # The fit should prefer the true parameters to the defaults.
        ll_fitted = sum(bkt.sequence_log_likelihood(s, fitted) for s in sequences)
        ll_default = sum(
            bkt.sequence_log_likelihood(s, bkt.BKTParams()) for s in sequences
        )
        self.assertGreater(ll_fitted, ll_default)
        self.assertGreater(fitted.p_slip, bkt.BKTParams().p_slip)

    def test_fitted_params_stay_inside_guardrails(self):
        rng = random.Random(3)
        sequences = [[rng.random() < 0.5 for _ in range(60)]]
        fitted, _ = bkt.fit(sequences)
        self.assertLessEqual(fitted.p_slip, bkt.MAX_SLIP)
        self.assertLessEqual(fitted.p_guess, bkt.MAX_GUESS)

    def test_mastery_trace_length_matches_observations(self):
        trace = bkt.mastery_trace([True, True, False, True])
        self.assertEqual(len(trace), 4)


class TestCoverageGate(unittest.TestCase):
    """The regression that made a four-answer streak read as 'mastered'."""

    def test_required_coverage_scales_and_clamps(self):
        self.assertEqual(bkt.required_coverage(4), 4)      # tiny pool: all of it
        self.assertEqual(bkt.required_coverage(20), 10)    # half
        self.assertEqual(bkt.required_coverage(500), 30)   # clamped
        self.assertEqual(bkt.required_coverage(0), 0)

    def test_high_confidence_is_not_mastery_without_coverage(self):
        self.assertFalse(bkt.is_mastered(0.99, seen_items=4, pool_size=89))

    def test_coverage_without_confidence_is_not_mastery(self):
        self.assertFalse(bkt.is_mastered(0.5, seen_items=60, pool_size=89))

    def test_both_conditions_met(self):
        self.assertTrue(bkt.is_mastered(0.99, seen_items=30, pool_size=89))

    def test_probability_only_call_still_works(self):
        self.assertTrue(bkt.is_mastered(0.95))


class TestRecall(unittest.TestCase):
    def test_recall_decays_with_time(self):
        weights = list(recall.DEFAULT_WEIGHTS)
        early = recall.predict_recall(
            weights, elapsed_days=0.5, n_right=2, n_wrong=0, mastered=False)
        late = recall.predict_recall(
            weights, elapsed_days=10, n_right=2, n_wrong=0, mastered=False)
        self.assertGreater(early, late)

    def test_more_correct_answers_lengthen_the_half_life(self):
        weights = list(recall.DEFAULT_WEIGHTS)
        few = recall.half_life(weights, recall.features(1, 0, False))
        many = recall.half_life(weights, recall.features(9, 0, False))
        self.assertGreater(many, few)

    def test_wrong_answers_shorten_the_half_life(self):
        weights = list(recall.DEFAULT_WEIGHTS)
        clean = recall.half_life(weights, recall.features(4, 0, False))
        shaky = recall.half_life(weights, recall.features(4, 4, False))
        self.assertLess(shaky, clean)

    def test_half_life_is_clamped(self):
        huge = recall.half_life([50, 0, 0, 0], recall.features(0, 0, False))
        tiny = recall.half_life([-50, 0, 0, 0], recall.features(0, 0, False))
        self.assertLessEqual(huge, recall.MAX_HALF_LIFE_DAYS)
        self.assertGreaterEqual(tiny, recall.MIN_HALF_LIFE_DAYS)

    def test_no_overflow_on_absurd_weights(self):
        # 2 ** (large dot product) would raise OverflowError unfiltered.
        recall.predict_recall(
            [1000, 1000, 1000, 1000],
            elapsed_days=1, n_right=99, n_wrong=0, mastered=True)

    def test_scheduling_target_is_monotonic(self):
        weights = list(recall.DEFAULT_WEIGHTS)
        soon = recall.days_until_recall_drops_to(
            weights, 0.95, n_right=3, n_wrong=0, mastered=False)
        later = recall.days_until_recall_drops_to(
            weights, 0.60, n_right=3, n_wrong=0, mastered=False)
        self.assertLess(soon, later)

    def test_fit_needs_data(self):
        weights, loss = recall.fit([])
        self.assertEqual(weights, list(recall.DEFAULT_WEIGHTS))
        self.assertTrue(math.isnan(loss))

    def test_fit_moves_towards_a_slower_forgetter(self):
        """A child who forgets more slowly than the prior should raise the bias."""
        rng = random.Random(5)
        observations = []
        for _ in range(200):
            n_right = rng.randint(0, 6)
            elapsed = rng.uniform(0.5, 20)
            true_half_life = 6.0 + n_right * 3.0  # much longer than the default
            p = 2 ** (-elapsed / true_half_life)
            observations.append(recall.ReviewObservation(
                elapsed_days=elapsed, n_right=n_right, n_wrong=0,
                mastered=n_right > 3, recalled=rng.random() < p))

        fitted, loss = recall.fit(observations)
        self.assertFalse(math.isnan(loss))
        before = recall.half_life(
            recall.DEFAULT_WEIGHTS, recall.features(3, 0, False))
        after = recall.half_life(fitted, recall.features(3, 0, False))
        self.assertGreater(after, before)

    def test_weights_round_trip_through_storage(self):
        weights = [0.1, 0.2, 0.3, 0.4]
        restored = recall.weights_from_dict(recall.weights_to_dict(weights))
        self.assertEqual(restored, weights)

    def test_weights_from_empty_dict_gives_defaults(self):
        self.assertEqual(recall.weights_from_dict(None), list(recall.DEFAULT_WEIGHTS))


class TestFluency(unittest.TestCase):
    def test_mis_taps_and_abandoned_questions_are_ignored(self):
        self.assertFalse(fluency.is_plausible(50))
        self.assertFalse(fluency.is_plausible(120_000))
        self.assertFalse(fluency.is_plausible(None))
        self.assertTrue(fluency.is_plausible(1500))

    def test_fast_answers_read_as_fluent(self):
        summary = fluency.summarise([900, 1000, 1100, 950], "math")
        self.assertTrue(summary.is_fluent)
        self.assertGreater(summary.fluency_score, 0.5)

    def test_slow_answers_do_not(self):
        summary = fluency.summarise([7000, 8000, 9000], "math")
        self.assertFalse(summary.is_fluent)

    def test_two_fast_answers_are_not_yet_a_pattern(self):
        self.assertFalse(fluency.summarise([800, 850], "math").is_fluent)

    def test_one_interruption_does_not_hide_fluency(self):
        # The median ignores the outlier; a mean would not.
        summary = fluency.summarise([900, 1000, 1100, 40_000], "math")
        self.assertTrue(summary.is_fluent)

    def test_no_usable_timings(self):
        summary = fluency.summarise([10, 20], "math")
        self.assertEqual(summary.n, 0)
        self.assertIsNone(summary.median_ms)

    def test_slow_correct_answers_count_for_less(self):
        fast = fluency.confidence_weight(700, "math")
        slow = fluency.confidence_weight(12_000, "math")
        self.assertGreater(fast, slow)
        self.assertLessEqual(fast, 1.0)
        self.assertGreaterEqual(slow, 0.35)

    def test_fatigue_needs_enough_history(self):
        self.assertFalse(fluency.detect_fatigue([False] * 4).fatigued)

    def test_accuracy_collapse_is_fatigue(self):
        signal = fluency.detect_fatigue([True] * 6 + [False] * 6)
        self.assertTrue(signal.fatigued)
        self.assertEqual(signal.reason, "accuracy_drop")

    def test_slowdown_is_fatigue_even_when_still_correct(self):
        signal = fluency.detect_fatigue([True] * 12, [1000] * 6 + [5000] * 6)
        self.assertTrue(signal.fatigued)
        self.assertEqual(signal.reason, "slowdown")

    def test_steady_session_is_not_fatigue(self):
        signal = fluency.detect_fatigue([True] * 12, [1200] * 12)
        self.assertFalse(signal.fatigued)


if __name__ == "__main__":
    unittest.main()
