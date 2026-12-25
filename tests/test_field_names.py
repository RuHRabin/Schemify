"""Run with: python3 -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import Schemify

try:
    import pydantic
except ImportError:
    pydantic = None

RECORDS = [
    {"first name": "Ana", "first-name": "A.", "class": 3, "_id": "x1", "2024": 5, 'say "hi"': "a", "plan.tier": None, "ok": 1},
    {"first name": "Bo", "first-name": "B.", "class": 4, "_id": "x2", "2024": 6, 'say "hi"': "b", "plan.tier": "pro", "ok": 2},
]


class GeneratedFieldNames(unittest.TestCase):
    def setUp(self):
        self.fields, self.records = Schemify.infer_schema(RECORDS)

    def run_code(self, code):
        # a real module, so that dataclasses and Pydantic can look names up in it
        scope = {"__name__": __name__}
        exec(code, scope)
        return scope["Schema"]

    def test_dataclass_has_every_field(self):
        cls = self.run_code(Schemify.to_dataclass(self.fields))
        self.assertEqual(set(cls.__dataclass_fields__),
                         {"first_name", "first_name__2", "class_", "f_id", "f_2024", "say__hi_", "plan_tier", "ok"})

    def test_a_good_name_is_never_changed(self):
        self.assertEqual(Schemify.python_names(["a b", "a_b"]), {"a b": "a_b__2", "a_b": "a_b"})

    def test_typescript_quotes(self):
        self.assertIn(r'"say \"hi\"": string;', Schemify.to_typescript(self.fields))

    @unittest.skipUnless(pydantic, "needs pydantic")
    def test_pydantic_reads_the_original_records(self):
        cls = self.run_code(Schemify.to_pydantic(self.fields))
        for record in self.records:
            self.assertEqual(cls(**record).model_dump(by_alias=True), record)


if __name__ == "__main__":
    unittest.main()
