"""Run with: python3 -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import Schemify


class EmptyObjects(unittest.TestCase):
    def test_empty_object_keeps_its_field(self):
        self.assertEqual(Schemify.flatten({"id": 1, "meta": {}, "a": {"b": {}}}),
                         {"id": 1, "meta": {}, "a.b": {}})

    def test_type(self):
        fields, records = Schemify.infer_schema([Schemify.flatten({"id": 1, "meta": {}})])
        self.assertEqual(fields["meta"].inferred_type, "object")
        self.assertEqual(records, [{"id": 1, "meta": {}}])

    def test_filled_objects_still_flatten(self):
        self.assertEqual(Schemify.flatten({"meta": {"plan": "pro"}}), {"meta.plan": "pro"})


if __name__ == "__main__":
    unittest.main()
