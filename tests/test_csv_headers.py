"""Run with: python3 -m unittest discover tests"""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import Schemify


def load(text):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "data.csv"
        path.write_text(text, encoding="utf-8")
        with contextlib.redirect_stderr(io.StringIO()):
            return Schemify.load_records(path)


class CsvHeaders(unittest.TestCase):
    def test_renamed_column_avoids_an_existing_name(self):
        self.assertEqual(load("id,id__2,id\n1,2,3\n"), [{"id": "1", "id__2": "2", "id__3": "3"}])
        self.assertEqual(load("id,id,id__2\n1,2,3\n"), [{"id": "1", "id__3": "2", "id__2": "3"}])

    def test_plain_duplicates(self):
        self.assertEqual(load("id,id,id\n1,2,3\n"), [{"id": "1", "id__2": "2", "id__3": "3"}])

    def test_blank_line_above_the_header(self):
        self.assertEqual(load("\nid,v\n1,2\n"), [{"id": "1", "v": "2"}])

    def test_empty_file(self):
        self.assertEqual(load(""), [])
        self.assertEqual(load("\n\n"), [])


if __name__ == "__main__":
    unittest.main()
