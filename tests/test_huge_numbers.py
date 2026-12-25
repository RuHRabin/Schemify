"""Run with: python3 -m unittest discover tests"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import Schemify


def clean(values):
    fields, records = Schemify.infer_schema([{"x": v} for v in values])
    return fields["x"].inferred_type, [r["x"] for r in records]


class HugeNumbers(unittest.TestCase):
    def test_out_of_range_float_stays_text(self):
        kind, values = clean(["1.5", "1e999", "-1e999"])
        self.assertEqual((kind, values), ("string", ["1.5", "1e999", "-1e999"]))
        json.dumps(values, allow_nan=False)

    def test_long_digits_next_to_a_decimal(self):
        digits = "1" * 400
        self.assertEqual(clean([digits, "1.5"]), ("string", [digits, "1.5"]))

    def test_numbers_in_range(self):
        self.assertEqual(clean(["1e300", "2"]), ("float", [1e300, 2.0]))
        self.assertEqual(clean(["12345678901234567890"]), ("int", [12345678901234567890]))


if __name__ == "__main__":
    unittest.main()
