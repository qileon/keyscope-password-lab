"""Engine and local HTTP integration tests."""

import queue
import threading
import time
import unittest
import http.client
import json
from pathlib import Path
from itertools import islice

from engine import COMMON_PASSWORDS, Config, guesses, run_search, search_size
from app import LocalServer


class EngineTests(unittest.TestCase):
    def run_case(self, target, config=Config(), stop=None):
        updates = []
        result = run_search(target, config, stop or threading.Event(), updates.append)
        self.assertEqual(updates[-1], result)
        self.assertTrue(all(a.attempts <= b.attempts for a, b in zip(updates, updates[1:])))
        return result

    def test_numeric_1234_counts_real_guesses(self):
        result = self.run_case("1234")
        self.assertEqual((result.status, result.candidate, result.attempts), ("found", "1234", 2345))
        self.assertEqual(list(islice(guesses(Config()), result.attempts))[-1], "1234")
        self.assertGreater(result.elapsed, 0)
        self.assertAlmostEqual(result.rate, result.attempts / result.elapsed)

    def test_dictionary_hello123_counts_actual_list_position(self):
        result = self.run_case("hello123", Config(method="dictionary"))
        self.assertEqual(result.status, "found")
        self.assertEqual(result.attempts, COMMON_PASSWORDS.index("hello123") + 1)
        self.assertEqual(result.candidate, "hello123")

    def test_long_complex_target_is_explicitly_excluded_with_zero_guesses(self):
        result = self.run_case("Long-Complex-Password!2026")
        self.assertEqual((result.status, result.reason, result.attempts), ("not_found", "outside_space", 0))
        self.assertEqual(result.candidate, "")
        self.assertIn("No guesses were executed", result.message)
        self.assertIn("outside", result.message)

    def test_unsupported_characters_and_short_length(self):
        for target in ("ab", "A", "💻", " "):
            with self.subTest(target=target):
                self.assertEqual(self.run_case(target).reason, "outside_space")
        self.assertEqual(self.run_case("1234", Config(max_length=3)).reason, "outside_space")

    def test_all_three_character_sets(self):
        for charset, target, expected in (("Digits (0–9)", "0", 1),
                                           ("Lowercase (a–z)", "z", 26),
                                           ("Digits + lowercase", "a", 11)):
            with self.subTest(charset=charset):
                result = self.run_case(target, Config(charset=charset))
                self.assertEqual((result.status, result.candidate, result.attempts), ("found", target, expected))

    def test_attempt_limit_matches_last_executed_candidate(self):
        result = self.run_case("99", Config(max_attempts=11))
        self.assertEqual((result.status, result.reason, result.attempts, result.candidate),
                         ("not_found", "attempt_limit", 11, "00"))

    def test_dictionary_exhaustion_and_case_sensitivity(self):
        result = self.run_case("HELLO123", Config(method="dictionary"))
        self.assertEqual((result.reason, result.attempts, result.candidate),
                         ("exhausted", len(COMMON_PASSWORDS), COMMON_PASSWORDS[-1]))

    def test_exhaustion_at_exact_budget_is_not_misreported_as_limit(self):
        result = self.run_case("unlisted", Config(method="dictionary", max_attempts=len(COMMON_PASSWORDS)))
        self.assertEqual(result.reason, "exhausted")

    def test_last_allowed_candidate_can_still_match(self):
        result = self.run_case("00", Config(max_attempts=11))
        self.assertEqual((result.status, result.attempts), ("found", 11))

    def test_time_limit(self):
        result = self.run_case("999999", Config(max_length=6, max_attempts=1_000_000, max_seconds=0.05))
        self.assertEqual(result.reason, "time_limit")
        self.assertGreater(result.attempts, 0)
        self.assertLess(result.elapsed, 0.5)

    def test_background_worker_stops(self):
        events = queue.Queue()
        stop = threading.Event()
        config = Config(max_length=6, max_attempts=1_000_000)
        worker = threading.Thread(target=run_search, args=("999999", config, stop, events.put))
        worker.start()
        while events.get(timeout=2).attempts == 0:
            pass
        stop.set()
        worker.join(1)
        self.assertFalse(worker.is_alive())
        final = None
        while not events.empty():
            final = events.get_nowait()
        self.assertEqual(final.status, "stopped")
        self.assertGreater(final.attempts, 0)

    def test_cancel_before_start(self):
        stop = threading.Event()
        stop.set()
        result = self.run_case("1234", stop=stop)
        self.assertEqual((result.status, result.attempts), ("stopped", 0))

    def test_invalid_inputs_are_rejected(self):
        for kwargs in ({"max_attempts":0}, {"max_attempts":1_000_001}, {"max_seconds":0},
                       {"max_seconds":float("nan")}, {"max_seconds":float("inf")},
                       {"max_length":13}, {"max_length":1.5}, {"charset":"unknown"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                Config(**kwargs).validate()
        for target in ("", "x" * 129):
            with self.assertRaises(ValueError):
                self.run_case(target)

    def test_default_search_size_and_order(self):
        self.assertEqual(search_size(Config()), 11110)
        self.assertEqual(list(islice(guesses(Config()), 12)), list("0123456789") + ["00", "01"])

    def test_word_number_generates_luna123_without_target_in_seeds(self):
        config = Config(method="word_number", custom_words=("luna",), suffix_digits=3)
        result = self.run_case("luna123", config)
        self.assertEqual((result.status, result.attempts, result.candidate), ("found", 235, "luna123"))
        self.assertEqual(search_size(config), 1111)

    def test_custom_dictionary_unicode_and_deduplication(self):
        config = Config(method="dictionary", custom_words=("hello123", "café!123", "café!123"))
        self.assertEqual(search_size(config), len(COMMON_PASSWORDS) + 1)
        result = self.run_case("café!123", config)
        self.assertEqual((result.status, result.attempts), ("found", len(COMMON_PASSWORDS) + 1))

    def test_extra_alphabets_and_longer_length_remain_bounded(self):
        for charset, target in (("Letters + digits", "A"), ("Letters, digits + symbols", "!")):
            self.assertEqual(self.run_case(target, Config(charset=charset)).status, "found")
        result = self.run_case("luna123", Config(charset="Digits + lowercase", max_length=7, max_attempts=100))
        self.assertEqual((result.reason, result.attempts), ("attempt_limit", 100))

    def test_hybrid_and_custom_word_validation(self):
        for kwargs in ({"method":"word_number"}, {"custom_words":("",)},
                       {"custom_words":("x",) * 201}, {"suffix_digits":7}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                Config(**kwargs).validate()

    def test_hybrid_respects_attempt_budget(self):
        result = self.run_case("luna123", Config(method="word_number", custom_words=("luna",), max_attempts=10))
        self.assertEqual((result.reason, result.attempts), ("attempt_limit", 10))


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = LocalServer(0)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.session.reset()
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(1)

    def setUp(self):
        self.server.session.reset()

    def request(self, method, path, data=None, authenticated=True, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=2)
        outgoing = {"Content-Type":"application/json"}
        if authenticated:
            outgoing["X-Keyscope-Token"] = self.server.token
        outgoing.update(headers or {})
        connection.request(method, path, None if data is None else json.dumps(data).encode(), outgoing)
        response = connection.getresponse()
        body = response.read()
        result = (response.status, dict(response.headers), body)
        connection.close()
        return result

    def wait_final(self):
        deadline = time.perf_counter() + 3
        while time.perf_counter() < deadline:
            status, _, raw = self.request("GET", "/api/state")
            self.assertEqual(status, 200)
            state = json.loads(raw)
            if not state["active"]:
                return state
            time.sleep(0.01)
        self.fail("Local worker did not finish")

    def test_assets_bootstrap_and_no_cache(self):
        status, headers, body = self.request("GET", "/", authenticated=False)
        self.assertEqual(status, 200)
        self.assertIn(b"Small guesses. Big lessons.", body)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        status, _, body = self.request("GET", "/api/bootstrap", authenticated=False)
        self.assertEqual(json.loads(body)["token"], self.server.token)
        self.assertEqual(len(json.loads(body)["alphabets"]), 5)

    def test_all_three_real_searches_through_http(self):
        for payload, expected in (({"password":"1234"}, 2345),
                                  ({"password":"hello123", "method":"dictionary"}, 18),
                                  ({"password":"luna123", "method":"word_number", "custom_words":["luna"]}, 235)):
            with self.subTest(payload=payload):
                self.server.session.reset()
                self.assertEqual(self.request("POST", "/api/start", payload)[0], 200)
                final = self.wait_final()
                self.assertEqual((final["status"], final["attempts"]), ("found", expected))
                self.assertEqual(final["candidate"], payload["password"])
                self.assertNotIn("password", final)
                self.assertNotIn("custom_words", final)

    def test_out_of_space_not_misrepresented(self):
        self.request("POST", "/api/start", {"password":"Long-Complex!2026"})
        final = self.wait_final()
        self.assertEqual((final["status"], final["reason"], final["attempts"]), ("not_found", "outside_space", 0))

    def test_stop_reset_and_concurrent_start(self):
        payload = {"password":"999999", "max_length":6, "max_attempts":1_000_000}
        self.assertEqual(self.request("POST", "/api/start", payload)[0], 200)
        self.assertEqual(self.request("POST", "/api/start", payload)[0], 409)
        self.assertEqual(self.request("POST", "/api/stop", {})[0], 200)
        self.assertEqual(self.wait_final()["status"], "stopped")
        state = json.loads(self.request("POST", "/api/reset", {})[2])
        self.assertEqual((state["status"], state["attempts"], state["candidate"]), ("ready", 0, ""))

    def test_access_controls_and_no_source_serving(self):
        self.assertEqual(self.request("POST", "/api/start", {"password":"1234"}, authenticated=False)[0], 403)
        self.assertEqual(self.request("GET", "/api/state", authenticated=False)[0], 403)
        self.assertEqual(self.request("GET", "/api/bootstrap", headers={"Origin":"https://example.invalid"})[0], 403)
        self.assertEqual(self.request("GET", "/api/bootstrap", headers={"Host":"example.invalid"})[0], 403)
        self.assertEqual(self.request("GET", "/../engine.py")[0], 404)
        self.assertEqual(self.request("GET", "/engine.py")[0], 404)

    def test_validation_and_exact_budget(self):
        for data in ({"password":""}, {"password":"1234", "max_attempts":0},
                     {"password":"1234", "custom_words":"not a list"},
                     {"password":"1234", "max_length":13}):
            self.assertEqual(self.request("POST", "/api/start", data)[0], 400)
        self.request("POST", "/api/start", {"password":"9999", "max_attempts":100})
        final = self.wait_final()
        self.assertEqual((final["reason"], final["attempts"]), ("attempt_limit", 100))

    def test_no_em_dash_in_project(self):
        root = Path(__file__).resolve().parent
        for file in root.rglob("*"):
            if file.suffix in (".py", ".md", ".html", ".css", ".js"):
                self.assertNotIn(chr(0x2014), file.read_text(encoding="utf-8"), str(file))


if __name__ == "__main__":
    unittest.main()
