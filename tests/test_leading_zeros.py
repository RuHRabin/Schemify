"""Run with: python3 -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import Schemify


class LeadingZeros(unittest.TestCase):
    def test_kept_as_text(self):
        for text in ("01234", "007", "00", "-012", "01712345678", "01.50"):
            self.assertEqual(Schemify.classify_scalar(text), ("string", text))

    def test_ordinary_numbers(self):
        for text, expected in (("0", ("int", 0)), ("-5", ("int", -5)), ("100", ("int", 100)),
                               ("0.5", ("float", 0.5)), ("-0.25", ("float", -0.25)), ("0e3", ("float", 0.0))):
            self.assertEqual(Schemify.classify_scalar(text), expected)

    def test_dates_with_leading_zeros(self):
        self.assertEqual(Schemify.classify_scalar("01/02/2025")[0], "date")

    def test_zip_column(self):
        fields, _ = Schemify.infer_schema([{"zip": "01234"}, {"zip": "90210"}])
        self.assertEqual(fields["zip"].inferred_type, "string")


if __name__ == "__main__":
    unittest.main()
