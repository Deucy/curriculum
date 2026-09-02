"""The orchestrator: content in, learner model out.

This is where the three models meet the stored history. It owns the loop
that matters:

    build a session -> ask -> record the answer -> update the models
                    -> reschedule the item -> occasionally re-fit

Two design points worth calling out.

**Mastery is replayed, not patched.** When the knowledge-tracing parameters
for a skill are re-fit, every past answer is run through the model again
from scratch. Carrying forward a mastery estimate computed under the old
parameters would quietly mix two different models together.

**Slow correct answers count for less.** A correct answer that took nine
seconds moves the mastery estimate only part of the way, because the child
reconstructed the fact rather than knowing it. Without this, a child who
counts on his fingers reliably reads as fluent.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

from . import config
from .db import Database
from .content import curiosity, custom, skills as skills_mod
from .content.items import Item
from .models import bkt, fluency, recall
from .models.selector import Candidate, build_session

SECONDS_PER_DAY = 86400.0
RECALL_WEIGHTS_KEY = "recall_weights"


@dataclass
class AnswerResult:
    correct: bool
    correct_answer: str
    mastery_before: float
    mastery_after: float
    next_review_days: float
    hint: str
    skill_id: str


class Companion:
    def __init__(self, db: Database, learner_id: int | None = None):
        self.db = db
        self.learner_id = learner_id or db.get_or_create_learner()
        self._custom_lists = custom.load_lists(config.CUSTOM_CONTENT_PATH)
        self._skills = skills_mod.skill_map(self._custom_lists)

    # ---- content -----------------------------------------------------

    def reload_custom_content(self) -> None:
        """Pick up edits the parent made to the school-work lists."""
        skills_mod.clear_cache()
        self._custom_lists = custom.load_lists(config.CUSTOM_CONTENT_PATH)
        self._skills = skills_mod.skill_map(self._custom_lists)

    @property
    def skills(self) -> dict[str, skills_mod.Skill]:
        return self._skills

    @property
    def custom_lists(self) -> list[dict]:
        return list(self._custom_lists)

    # ---- model state -------------------------------------------------

    def _skill_params(self, skill_id: str, states: dict) -> bkt.BKTParams:
        state = states.get(skill_id)
        return bkt.BKTParams.from_dict(state.get("params") if state else None)

    def mastery_map(self, states: dict | None = None) -> dict[str, float]:
        states = self.db.skill_states(self.learner_id) if states is None else states
        mastery = {}
        for skill_id in self._skills:
            state = states.get(skill_id)
            if state:
                mastery[skill_id] = float(state["p_mastery"])
            else:
                mastery[skill_id] = self._skill_params(skill_id, states).p_init
        return mastery

    def recall_weights(self) -> list[float]:
        return recall.weights_from_dict(
            self.db.get_model_state(self.learner_id, RECALL_WEIGHTS_KEY)
        )

    # ---- session assembly --------------------------------------------

    def _candidates(self, now: float | None = None) -> list[Candidate]:
        now = now or time.time()
        states = self.db.skill_states(self.learner_id)
        item_states = self.db.item_states(self.learner_id)
        mastery = self.mastery_map(states)
        weights = self.recall_weights()

        unlocked = skills_mod.unlocked(list(self._skills.values()), mastery)
        candidates: list[Candidate] = []

        for skill in unlocked:
            # Nothing to gain from drilling a skill he has demonstrably
            # finished; its individual facts still come back for review.
            skill_mastery = mastery.get(skill.id, 0.0)
            params = self._skill_params(skill.id, states)
            p_correct = bkt.predict_correct(skill_mastery, params)
            pool = skill.items()
            seen_count = sum(1 for i in pool if i.item_key in item_states)
            fully_mastered = bkt.is_mastered(
                skill_mastery, seen_items=seen_count, pool_size=len(pool)
            )
            # School work leads the new-material queue; see Candidate.priority.
            priority = 1.0 if skill.domain == "custom" else 0.0

            for item in pool:
                state = item_states.get(item.item_key)

                if state is None:
                    if fully_mastered:
                        continue
                    candidates.append(Candidate(
                        item=item, p_correct=p_correct, p_recall=1.0,
                        is_new=True, is_due=False, skill_mastery=skill_mastery,
                        priority=priority,
                    ))
                    continue

                elapsed_days = max(
                    0.0, (now - (state["last_seen_at"] or now)) / SECONDS_PER_DAY
                )
                p_recall = recall.predict_recall(
                    weights,
                    elapsed_days=elapsed_days,
                    n_right=state["n_right"],
                    n_wrong=state["n_wrong"],
                    mastered=fully_mastered,
                )
                is_due = (state["next_due_at"] or 0) <= now
                candidates.append(Candidate(
                    item=item,
                    # An item he is about to forget is one he is less likely
                    # to get right, whatever the skill-level estimate says.
                    p_correct=p_correct * p_recall + params.p_guess * (1 - p_recall),
                    p_recall=p_recall,
                    is_new=False,
                    is_due=is_due,
                    skill_mastery=skill_mastery,
                    priority=priority,
                ))

        return candidates

    def next_session(self, length: int | None = None) -> tuple[int, list[Item]]:
        """Start a session and return its id plus the items to ask."""
        length = length or config.SESSION_LENGTH
        candidates = self._candidates()
        items = build_session(
            candidates,
            length=length,
            target_success=config.TARGET_SUCCESS_RATE,
            review_fraction=config.REVIEW_FRACTION,
            new_fraction=config.NEW_MATERIAL_FRACTION,
        )
        session_id = self.db.start_session(self.learner_id)
        return session_id, items

    def end_session(self, session_id: int, reason: str = "finished") -> dict:
        self.db.end_session(session_id, reason)
        rows = self.db.session_attempts(session_id)
        n = len(rows)
        n_correct = sum(1 for r in rows if r["correct"])
        return {
            "items": n,
            "correct": n_correct,
            "accuracy": (n_correct / n) if n else 0.0,
            "reason": reason,
        }

    # ---- recording answers -------------------------------------------

    def record_answer(
        self,
        item: Item,
        response: str,
        *,
        session_id: int | None = None,
        response_ms: float | None = None,
        position: int | None = None,
    ) -> AnswerResult:
        now = time.time()
        correct = item.check(response)
        skill_id = item.skill_id

        states = self.db.skill_states(self.learner_id)
        params = self._skill_params(skill_id, states)
        state = states.get(skill_id)
        mastery_before = (
            float(state["p_mastery"]) if state else params.p_init
        )

        # Knowledge tracing, damped by how long the answer took.
        raw_after = bkt.update(mastery_before, correct, params)
        if correct:
            weight = fluency.confidence_weight(response_ms, item.domain)
            mastery_after = mastery_before + weight * (raw_after - mastery_before)
        else:
            mastery_after = raw_after

        n_right = (state["n_right"] if state else 0) + (1 if correct else 0)
        n_wrong = (state["n_wrong"] if state else 0) + (0 if correct else 1)
        self.db.upsert_skill_state(
            self.learner_id, skill_id,
            p_mastery=mastery_after, n_right=n_right, n_wrong=n_wrong,
        )

        # Reschedule this individual fact.
        item_states = self.db.item_states(self.learner_id)
        istate = item_states.get(item.item_key)
        item_right = (istate["n_right"] if istate else 0) + (1 if correct else 0)
        item_wrong = (istate["n_wrong"] if istate else 0) + (0 if correct else 1)

        next_days = recall.days_until_recall_drops_to(
            self.recall_weights(),
            config.REVIEW_TARGET_RECALL,
            n_right=item_right,
            n_wrong=item_wrong,
            mastered=bkt.is_mastered(mastery_after),
        )
        if not correct:
            # A miss brings it back inside the same session, not tomorrow.
            next_days = min(next_days, 0.003)  # ~4 minutes

        self.db.upsert_item_state(
            self.learner_id, item.item_key, skill_id,
            n_right=item_right, n_wrong=item_wrong,
            last_seen_at=now, next_due_at=now + next_days * SECONDS_PER_DAY,
        )

        self.db.log_attempt(
            self.learner_id, session_id=session_id, skill_id=skill_id,
            item_key=item.item_key, correct=correct,
            response_ms=response_ms, position=position,
        )

        self.maybe_refit()

        return AnswerResult(
            correct=correct,
            correct_answer=item.answer,
            mastery_before=mastery_before,
            mastery_after=mastery_after,
            next_review_days=next_days,
            hint=item.hint,
            skill_id=skill_id,
        )

    # ---- fitting -----------------------------------------------------

    def maybe_refit(self) -> bool:
        """Re-fit the models once enough new answers have accumulated."""
        total = self.db.attempt_count(self.learner_id)
        if total == 0 or total % config.REFIT_EVERY_N_ATTEMPTS != 0:
            return False
        self.refit()
        return True

    def refit(self) -> dict:
        """Fit knowledge parameters per skill and the shared forgetting curve."""
        report = {"skills_fitted": [], "recall_fitted": False}
        now = time.time()

        for skill_id in self._skills:
            rows = self.db.attempts_for_skill(self.learner_id, skill_id)
            if len(rows) < bkt.MIN_OBSERVATIONS_TO_FIT:
                continue
            sequence = [bool(r["correct"]) for r in rows]
            params, n_obs = bkt.fit([sequence])
            if n_obs < bkt.MIN_OBSERVATIONS_TO_FIT:
                continue

            # Replay the whole history under the new parameters rather than
            # keeping an estimate produced by the old ones.
            trace = bkt.mastery_trace(sequence, params)
            self.db.upsert_skill_state(
                self.learner_id, skill_id,
                p_mastery=trace[-1] if trace else params.p_init,
                params=params.to_dict(),
                fitted_at=now,
            )
            report["skills_fitted"].append(skill_id)

        observations = self._recall_observations()
        if len(observations) >= 25:
            weights, loss = recall.fit(
                observations, initial_weights=self.recall_weights()
            )
            self.db.set_model_state(
                self.learner_id, RECALL_WEIGHTS_KEY, recall.weights_to_dict(weights)
            )
            report["recall_fitted"] = True
            report["recall_loss"] = loss

        return report

    def _recall_observations(self) -> list[recall.ReviewObservation]:
        """Turn the attempt log into "did he still remember it?" pairs.

        Each consecutive pair of attempts on the same fact is one data
        point: this much time passed, and here is whether he still had it.
        """
        by_item: dict[str, list] = {}
        for row in self.db.all_attempts(self.learner_id):
            by_item.setdefault(row["item_key"], []).append(row)

        mastery = self.mastery_map()
        observations: list[recall.ReviewObservation] = []

        for item_key, rows in by_item.items():
            rows.sort(key=lambda r: r["asked_at"])
            n_right = n_wrong = 0
            for previous, current in zip(rows, rows[1:]):
                if previous["correct"]:
                    n_right += 1
                else:
                    n_wrong += 1
                elapsed = (current["asked_at"] - previous["asked_at"]) / SECONDS_PER_DAY
                # Same-session repeats measure short-term memory, not
                # retention, and would drag every half-life down.
                if elapsed < 0.02:
                    continue
                skill_id = current["skill_id"]
                observations.append(recall.ReviewObservation(
                    elapsed_days=elapsed,
                    n_right=n_right,
                    n_wrong=n_wrong,
                    mastered=bkt.is_mastered(mastery.get(skill_id, 0.0)),
                    recalled=bool(current["correct"]),
                ))
        return observations

    # ---- curiosity ---------------------------------------------------

    def ask_question(self, text: str) -> dict:
        seed = self.db.question_count(self.learner_id)
        response = curiosity.answer_question(text, seed=seed)
        question_id = self.db.add_question(
            self.learner_id, text.strip(), response.answer,
            response.source, response.needs_parent,
        )
        return {
            "id": question_id,
            "answer": response.answer,
            "source": response.source,
            "needs_parent": response.needs_parent,
        }

    # ---- parent dashboard --------------------------------------------

    def _skill_status(
        self,
        mastery: float,
        unlocked_ids: set[str],
        skill_id: str,
        *,
        seen_items: int,
        pool_size: int,
    ) -> str:
        if skill_id not in unlocked_ids:
            return "locked"
        if bkt.is_mastered(mastery, seen_items=seen_items, pool_size=pool_size):
            return "mastered"
        if mastery >= 0.5:
            return "getting_there"
        return "learning"

    def dashboard(self) -> dict:
        now = time.time()
        states = self.db.skill_states(self.learner_id)
        item_states = self.db.item_states(self.learner_id)
        mastery = self.mastery_map(states)
        unlocked_ids = {
            s.id for s in skills_mod.unlocked(list(self._skills.values()), mastery)
        }

        # Response times per skill, for the fluency read-out.
        times_by_skill: dict[str, list[float]] = {}
        for row in self.db.all_attempts(self.learner_id):
            if row["correct"] and row["response_ms"] is not None:
                times_by_skill.setdefault(row["skill_id"], []).append(row["response_ms"])

        due_total = 0
        skill_rows = []
        for skill in self._skills.values():
            state = states.get(skill.id)
            pool = skill.items()
            pool_keys = {i.item_key for i in pool}
            seen = [k for k in pool_keys if k in item_states]
            due = [
                k for k in seen
                if (item_states[k]["next_due_at"] or 0) <= now
            ]
            due_total += len(due)

            summary = fluency.summarise(
                times_by_skill.get(skill.id, [])[-20:], skill.domain
            )
            m = mastery.get(skill.id, 0.0)
            status = self._skill_status(
                m, unlocked_ids, skill.id,
                seen_items=len(seen), pool_size=len(pool),
            )
            skill_rows.append({
                "id": skill.id,
                "title": skill.title,
                "domain": skill.domain,
                "blurb": skill.blurb,
                "prereqs": list(skill.prereqs),
                "mastery": round(m, 4),
                "status": status,
                "coverage_needed": bkt.required_coverage(len(pool)),
                "n_right": state["n_right"] if state else 0,
                "n_wrong": state["n_wrong"] if state else 0,
                "pool_size": len(pool),
                "seen_items": len(seen),
                "due_now": len(due),
                "median_ms": summary.median_ms,
                "is_fluent": summary.is_fluent,
                "fluency_target_ms": fluency.target_ms(skill.domain),
                "params_fitted": bool(state and state.get("params")),
                "params": (state or {}).get("params"),
            })

        skill_rows.sort(key=lambda r: (r["status"] == "locked", -r["mastery"]))

        sessions = self.db.recent_sessions(self.learner_id, limit=30)
        all_attempts = self.db.all_attempts(self.learner_id)
        n_attempts = len(all_attempts)
        n_correct = sum(1 for r in all_attempts if r["correct"])

        # Skills where he is putting in the work without it sticking - the
        # single most useful thing to show a parent.
        attention = [
            r for r in skill_rows
            if r["status"] != "locked"
            and (r["n_right"] + r["n_wrong"]) >= 8
            and r["mastery"] < 0.6
        ][:5]

        return {
            "learner_name": self.db.learner_name(self.learner_id),
            "data_dir": str(config.DATA_DIR),
            "summary": {
                "total_attempts": n_attempts,
                "total_correct": n_correct,
                "accuracy": (n_correct / n_attempts) if n_attempts else 0.0,
                "sessions": len(sessions),
                "streak_days": self._streak_days(sessions),
                "due_now": due_total,
                "skills_mastered": sum(
                    1 for r in skill_rows if r["status"] == "mastered"
                ),
                "skills_total": len(skill_rows),
            },
            "skills": skill_rows,
            "attention": attention,
            "recent_sessions": sessions[:10],
            "questions": self.db.questions(self.learner_id)[:50],
            "custom_lists": self._custom_lists,
            "model": {
                "recall_weights": recall.weights_to_dict(self.recall_weights()),
                "skills_with_fitted_params": sum(
                    1 for r in skill_rows if r["params_fitted"]
                ),
                "refit_every": config.REFIT_EVERY_N_ATTEMPTS,
                "attempts_until_refit": (
                    config.REFIT_EVERY_N_ATTEMPTS
                    - (n_attempts % config.REFIT_EVERY_N_ATTEMPTS)
                ) if n_attempts else config.REFIT_EVERY_N_ATTEMPTS,
                "external_answerer": curiosity.has_answerer(),
            },
        }

    @staticmethod
    def _streak_days(sessions: list[dict]) -> int:
        """Consecutive days up to today with at least one finished session."""
        if not sessions:
            return 0
        days = {
            time.strftime("%Y-%m-%d", time.localtime(s["started_at"]))
            for s in sessions
        }
        streak = 0
        cursor = time.time()
        # Allow the streak to start yesterday - he may not have practised
        # yet today, and showing a broken streak at breakfast is unkind.
        if time.strftime("%Y-%m-%d", time.localtime(cursor)) not in days:
            cursor -= SECONDS_PER_DAY
            if time.strftime("%Y-%m-%d", time.localtime(cursor)) not in days:
                return 0
        while time.strftime("%Y-%m-%d", time.localtime(cursor)) in days:
            streak += 1
            cursor -= SECONDS_PER_DAY
        return streak

    def item_index(self) -> dict[str, Item]:
        """Every item by key, so an answer can be graded server-side."""
        index = {}
        for skill in self._skills.values():
            for item in skill.items():
                index[item.item_key] = item
        return index
