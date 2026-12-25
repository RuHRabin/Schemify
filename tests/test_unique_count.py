"""Run with: python3 -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import Schemify


class UniqueCount(unittest.TestCase):
    def test_counts_past_5000(self):
        fields, _ = Schemify.infer_schema([{"id": i, "half": i // 2} for i in range(6000)])
        self.assertEqual(len(fields["id"].uniques), 6000)
        self.assertEqual(len(fields["half"].uniques), 3000)


if __name__ == "__main__":
    unittest.main()
