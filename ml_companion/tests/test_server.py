"""Tests for the HTTP layer, against a real server on a real socket."""

import importlib
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class ServerTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        os.environ["COMPANION_DATA_DIR"] = cls._tmp.name

        from companion import config as config_module
        importlib.reload(config_module)
        from companion import db as db_module
        from companion import engine as engine_module
        from companion import server as server_module
        from companion.content import skills as skills_module

        importlib.reload(db_module)
        importlib.reload(engine_module)
        skills_module.clear_cache()
        cls.server_module = importlib.reload(server_module)
        cls.server_module.STATE = None

        # Port 0 lets the OS pick a free one - a fixed port would collide
        # with a copy of the app the developer left running.
        cls.httpd = cls.server_module.serve("127.0.0.1", 0)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.port}"

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls._tmp.cleanup()
        os.environ.pop("COMPANION_DATA_DIR", None)

    def get(self, path):
        with urllib.request.urlopen(self.base + path) as response:
            return response.status, response.read()

    def post(self, path, body):
        request = urllib.request.Request(
            self.base + path, data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request) as response:
            return response.status, json.loads(response.read())

    def post_expecting_error(self, path, body, raw=None):
        data = raw if raw is not None else json.dumps(body).encode()
        request = urllib.request.Request(
            self.base + path, data=data,
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())


class TestPages(ServerTestCase):
    def test_child_page_is_served(self):
        status, body = self.get("/")
        self.assertEqual(status, 200)
        self.assertIn(b"Learning Companion", body)

    def test_parent_page_is_served(self):
        status, body = self.get("/parent")
        self.assertEqual(status, 200)
        self.assertIn(b"parent.js", body)

    def test_static_assets_are_served(self):
        for asset in ("style.css", "app.js", "parent.css", "parent.js"):
            status, body = self.get("/static/" + asset)
            self.assertEqual(status, 200, asset)
            self.assertTrue(body)

    def test_unknown_path_is_a_404(self):
        try:
            self.get("/nonsense")
            self.fail("expected 404")
        except urllib.error.HTTPError as error:
            self.assertEqual(error.code, 404)


class TestStaticFileEscape(ServerTestCase):
    def test_parent_directory_traversal_is_refused(self):
        for attempt in ("/static/../db.py",
                        "/static/../../run.py",
                        "/static/%2e%2e/db.py",
                        "/static/....//db.py"):
            try:
                status, body = self.get(attempt)
            except urllib.error.HTTPError as error:
                self.assertIn(error.code, (403, 404), attempt)
                continue
            # If it resolved at all, it must not have served source.
            self.assertNotIn(b"import sqlite3", body, attempt)


class TestSessionApi(ServerTestCase):
    def test_a_session_returns_items(self):
        status, data = self.post("/api/session/start", {})
        self.assertEqual(status, 200)
        self.assertEqual(len(data["items"]), 12)
        self.assertIn("session_id", data)

    def test_the_answer_key_never_reaches_the_browser(self):
        """A child who opens developer tools must not find the answers."""
        _, data = self.post("/api/session/start", {})
        for item in data["items"]:
            self.assertNotIn("answer", item)

    def test_items_carry_what_the_page_needs_to_render(self):
        _, data = self.post("/api/session/start", {})
        for item in data["items"]:
            for field in ("item_key", "item_type", "prompt", "speech", "choices"):
                self.assertIn(field, item)

    def test_session_length_is_clamped(self):
        _, small = self.post("/api/session/start", {"length": 1})
        self.assertGreaterEqual(len(small["items"]), 6)
        _, big = self.post("/api/session/start", {"length": 9999})
        self.assertLessEqual(len(big["items"]), 40)

    def test_answers_are_graded_by_the_server(self):
        _, session = self.post("/api/session/start", {})
        item = session["items"][0]
        status, result = self.post("/api/answer", {
            "session_id": session["session_id"], "item_key": item["item_key"],
            "response": "certainly not the answer", "response_ms": 1500,
            "position": 0})
        self.assertEqual(status, 200)
        self.assertFalse(result["correct"])
        self.assertIn("correct_answer", result)

    def test_an_unknown_item_is_rejected(self):
        status, result = self.post_expecting_error(
            "/api/answer", {"item_key": "made:up", "response": "x"})
        self.assertEqual(status, 400)
        self.assertIn("error", result)

    def test_a_session_can_be_ended(self):
        _, session = self.post("/api/session/start", {})
        status, summary = self.post(
            "/api/session/end", {"session_id": session["session_id"]})
        self.assertEqual(status, 200)
        self.assertIn("accuracy", summary)

    def test_ending_without_a_session_id_is_rejected(self):
        status, _ = self.post_expecting_error("/api/session/end", {})
        self.assertEqual(status, 400)

    def test_malformed_json_is_rejected_cleanly(self):
        status, result = self.post_expecting_error(
            "/api/answer", None, raw=b"{not json at all")
        self.assertEqual(status, 400)
        self.assertIn("error", result)


class TestCuriosityApi(ServerTestCase):
    def test_a_question_gets_an_answer(self):
        status, data = self.post("/api/ask", {"text": "why is the sky blue?"})
        self.assertEqual(status, 200)
        self.assertEqual(data["source"], "fact_bank")
        self.assertTrue(data["answer"])

    def test_an_unknown_question_is_saved_for_the_parent(self):
        _, data = self.post("/api/ask", {"text": "how does a submarine work?"})
        self.assertTrue(data["needs_parent"])

    def test_an_empty_question_is_rejected(self):
        status, _ = self.post_expecting_error("/api/ask", {"text": "   "})
        self.assertEqual(status, 400)

    def test_a_parent_can_answer_a_pending_question(self):
        _, asked = self.post("/api/ask", {"text": "why do boats float?"})
        status, result = self.post(
            "/api/question/answer",
            {"id": asked["id"], "answer": "They push away their own weight in water."})
        self.assertEqual(status, 200)
        self.assertTrue(result["ok"])


class TestParentApi(ServerTestCase):
    def test_dashboard_is_complete(self):
        status, body = self.get("/api/dashboard")
        self.assertEqual(status, 200)
        data = json.loads(body)
        for key in ("learner_name", "summary", "skills", "model",
                    "questions", "custom_lists", "data_dir"):
            self.assertIn(key, data)

    def test_the_name_can_be_set(self):
        status, result = self.post("/api/settings", {"learner_name": "Sam"})
        self.assertEqual(status, 200)
        self.assertEqual(result["learner_name"], "Sam")
        _, body = self.get("/api/dashboard")
        self.assertEqual(json.loads(body)["learner_name"], "Sam")

    def test_a_custom_list_round_trips(self):
        status, saved = self.post("/api/custom/save", {
            "title": "Week 3 words", "kind": "spelling",
            "words": ["because", "friend"]})
        self.assertEqual(status, 200)
        self.assertEqual(saved["saved"], "week_3_words")

        _, body = self.get("/api/dashboard")
        titles = [l["title"] for l in json.loads(body)["custom_lists"]]
        self.assertIn("Week 3 words", titles)

        _, deleted = self.post("/api/custom/delete", {"id": "week_3_words"})
        self.assertNotIn(
            "week_3_words", [l["id"] for l in deleted["lists"]])

    def test_an_invalid_custom_list_is_rejected(self):
        status, result = self.post_expecting_error(
            "/api/custom/save", {"title": "Empty", "kind": "spelling", "words": []})
        self.assertEqual(status, 400)
        self.assertIn("error", result)

    def test_refit_is_callable_even_with_no_history(self):
        status, report = self.post("/api/refit", {})
        self.assertEqual(status, 200)
        self.assertIn("skills_fitted", report)


class TestConcurrency(ServerTestCase):
    def test_simultaneous_answers_do_not_lose_updates(self):
        """Two answers landing together must both be recorded."""
        _, session = self.post("/api/session/start", {})
        items = session["items"][:6]
        errors = []

        def answer(item, index):
            try:
                self.post("/api/answer", {
                    "session_id": session["session_id"],
                    "item_key": item["item_key"], "response": "x",
                    "response_ms": 1000, "position": index})
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)

        threads = [
            threading.Thread(target=answer, args=(item, i))
            for i, item in enumerate(items)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(errors, [])
        _, summary = self.post(
            "/api/session/end", {"session_id": session["session_id"]})
        self.assertEqual(summary["items"], len(items))


if __name__ == "__main__":
    unittest.main()
