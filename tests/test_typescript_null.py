"""Run with: python3 -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import Schemify


class TypeScriptNull(unittest.TestCase):
    def test_nullable_field_accepts_null(self):
        fields, records = Schemify.infer_schema([{"id": "1", "age": "3"}, {"id": "2", "age": ""}])
        self.assertIsNone(records[1]["age"])
        self.assertEqual(Schemify.to_typescript(fields),
                         "interface Schema {\n  id: number;\n  age?: number | null;\n}\n")


if __name__ == "__main__":
    unittest.main()
