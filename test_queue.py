import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from drawqueue import Queue


class QueueTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.now = 100
        self.q = Queue(Path(tmp.name) / "test.db", lambda: self.now)
        self.q.add("https://example.org/a", "A")

    def test_duplicates(self):
        self.assertFalse(self.q.add("https://example.org/a/", "Same page"))
        self.q.add("https://example.org/b", "Mirror")
        a, b = self.q.claim()
        self.assertTrue(self.q.reserve(a["lease"], "example:a:1"))
        self.assertFalse(self.q.reserve(b["lease"], "example:a:1"))

    def test_crash_before_reservation(self):
        first = self.q.claim()[0]
        self.now += 901
        other = Queue(self.q.path, lambda: self.now)
        second = other.claim()[0]
        self.assertNotEqual(first["lease"], second["lease"])
        self.assertFalse(other.reserve(first["lease"], "example:a:1"))

    def test_crash_after_reservation(self):
        job = self.q.claim()[0]
        self.q.reserve(job["lease"], "example:a:1")
        self.now += 1801
        self.assertEqual(self.q.claim(), [])
        self.assertEqual(self.q.review()[0]["reason"], "uncertain")

    def test_proof(self):
        lease = self.q.claim()[0]["lease"]
        self.assertFalse(self.q.finish(lease, "success_screen"))
        self.assertTrue(self.q.reserve(lease, "example:a:1"))
        self.assertFalse(self.q.reserve(lease, "example:a:1"))
        self.assertTrue(self.q.finish(lease, "confirmation_email"))
        self.assertFalse(self.q.finish(lease, "confirmation_email"))
        self.assertEqual(self.q.status(), {"confirmed": 1})

    def test_concurrent_claim(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(sum(len(x) for x in pool.map(self.q.claim, [1]*4)), 1)

    def test_retry_limit(self):
        for _ in range(3):
            self.q.claim()
            self.now += 901
        self.assertEqual(self.q.status(), {"review": 1})

    def test_unsafe_input(self):
        for url in ["http://example.org/x", "https://example.org/x?key=1",
                    "https://127.0.0.1/x", "https://example.org/reset"]:
            with self.assertRaises(ValueError):
                self.q.add(url, "Test")
