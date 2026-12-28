import tempfile
import unittest
from pathlib import Path

from demo import fixtures
from resume import resume


class ResumeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.args = (
            self.root / "images",
            fixtures(self.root),
            self.root / "state.jsonl",
        )
        resume(*self.args, self.root / "one.csv")

    def test_retry(self):
        counts = resume(*self.args, self.root / "two.csv")
        self.assertEqual(counts["reused"], 6)
        self.assertEqual(
            (self.root / "one.csv").read_bytes(), (self.root / "two.csv").read_bytes()
        )

    def test_mapping_invalidates(self):
        p = self.args[1]
        p.write_bytes(p.read_bytes().replace(b"001", b"011"))
        self.assertNotIn("reused", resume(*self.args, self.root / "two.csv"))

    def test_partial_checkpoint(self):
        state = self.args[2]
        state.write_bytes(state.read_bytes()[:10])
        resume(*self.args, self.root / "two.csv")
        self.assertEqual(resume(*self.args, self.root / "three.csv")["reused"], 6)
