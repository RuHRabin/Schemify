"""Run with: python3 -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import Schemify


def clean(values):
    fields, records = Schemify.infer_schema([{"x": v} for v in values])
    return fields["x"].inferred_type, [r["x"] for r in records]


class ConsistentColumns(unittest.TestCase):
    def test_text_column_keeps_its_words(self):
        self.assertEqual(clean(["no", "see page 5", "7", "007", "n/a", "2024-01-02"]),
                         ("string", ["no", "see page 5", "7", "007", None, "2024-01-02"]))

    def test_bool_and_number(self):
        self.assertEqual(clean(["yes", "5"]), ("string", ["yes", "5"]))

    def test_mixed_json_values(self):
        self.assertEqual(clean([5, "a", True, [1]]), ("string", ["5", "a", "true", "[1]"]))

    def test_float_column(self):
        kind, values = clean(["5", "5.5", "-"])
        self.assertEqual((kind, values), ("float", [5.0, 5.5, None]))
        self.assertIsInstance(values[0], float)

    def test_dates(self):
        self.assertEqual(clean(["2024-01-02", "2024/03/04"]), ("date", ["2024-01-02", "2024-03-04"]))
        self.assertEqual(clean(["2024-01-02", "2024-01-02 10:30:00"]),
                         ("datetime", ["2024-01-02T00:00:00", "2024-01-02T10:30:00"]))

    def test_day_first_column(self):
        self.assertEqual(clean(["01/02/2025", "25/12/2024"]), ("date", ["2025-02-01", "2024-12-25"]))

    def test_month_first_column(self):
        self.assertEqual(clean(["01/02/2025", "12/25/2024"]), ("date", ["2025-01-02", "2024-12-25"]))
        self.assertEqual(clean(["01/02/2025"]), ("date", ["2025-01-02"]))

    def test_single_type_columns(self):
        self.assertEqual(clean(["1", "", "3"]), ("int", [1, None, 3]))
        self.assertEqual(clean(["yes", "F"]), ("bool", [True, False]))
        self.assertEqual(clean([[1], [2]]), ("array", [[1], [2]]))

    def test_unique_count_uses_cleaned_values(self):
        fields, _ = Schemify.infer_schema([{"x": "1"}, {"x": "1.0"}, {"x": "2.5"}])
        self.assertEqual(len(fields["x"].uniques), 2)


if __name__ == "__main__":
    unittest.main()
