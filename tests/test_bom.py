"""Run with: python3 -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import json
import tempfile

import Schemify


class ByteOrderMark(unittest.TestCase):
    def load(self, name, text, encoding):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / name
            path.write_text(text, encoding=encoding)
            return Schemify.load_records(path)

    def test_csv_saved_by_excel(self):
        for encoding in ("utf-8", "utf-8-sig"):
            self.assertEqual(self.load("a.csv", "id,name\n1,Ana\n", encoding), [{"id": "1", "name": "Ana"}])

    def test_quoted_first_header(self):
        self.assertEqual(self.load("a.csv", '"id, old",b\n1,2\n', "utf-8-sig"), [{"id, old": "1", "b": "2"}])

    def test_json(self):
        for name in ("a.json", "a.txt"):
            self.assertEqual(self.load(name, json.dumps([{"id": 1}]), "utf-8-sig"), [{"id": 1}])


if __name__ == "__main__":
    unittest.main()
