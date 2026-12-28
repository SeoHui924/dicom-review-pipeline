import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from demo import fixtures
from review import load_mapping, normalize, scan


class ReviewTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.mapping = fixtures(self.root)
        self.out = self.root / "review.csv"

    def test_ids(self):
        self.assertEqual(normalize(" 12 "), "000000012")
        for bad in ("", "12.0", "A-1", "1234567890"):
            self.assertIsNone(normalize(bad))

    def test_conflicts(self):
        for row in ("000000012,DEMO-003", "99,DEMO-001"):
            other = self.root / "conflict.csv"
            other.write_text(self.mapping.read_text(encoding="utf-8-sig") + row)
            with self.assertRaises(ValueError):
                load_mapping(other)

    def test_routes_and_output(self):
        counts = scan(self.root, self.mapping, self.out)
        self.assertEqual(counts, dict(standard_review=1, manual_review=1, exclude=2, hold=3))
        lines = self.out.read_text(encoding="utf-8-sig").splitlines()
        self.assertEqual(lines[1:], [
            "1,DEMO-001,standard_review,", "2,DEMO-002,manual_review,unknown_annotation",
            "3,DEMO-001,exclude,burned_in", "4,DEMO-002,exclude,report",
            "5,,hold,unmapped", "6,,hold,invalid_id|burned_in", "7,,hold,read_error"])

    def test_no_overwrite(self):
        self.out.write_text("existing")
        with self.assertRaises(FileExistsError):
            scan(self.root, self.mapping, self.out)
        self.assertEqual(self.out.read_text(), "existing")
