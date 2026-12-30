import itertools
import json
import unittest

from cases import CASES, grade


class CasesTest(unittest.TestCase):
    def test_inventory(self):
        self.assertEqual(len(CASES), 8)
        self.assertEqual(len({case["id"] for case in CASES}), 8)
        for case in CASES:
            self.assertIn("0: ", case["prompt"])
            self.assertTrue(case["fixes"])

    def test_all_allowed_combinations(self):
        for case in CASES:
            indexes = list(case["fixes"])
            for lines in itertools.product(*(case["fixes"][i] for i in indexes)):
                patch = list(map(list, zip(indexes, lines)))
                raw = json.dumps(patch)
                with self.subTest(case=case["id"], patch=patch):
                    self.assertTrue(grade(case, raw))
                    self.assertTrue(grade(case, "```json\n" + raw + "\n```"))
                    self.assertTrue(grade(case, json.dumps(patch[::-1])))

    def test_reject_bad_answers(self):
        case = CASES[0]
        good = [2, "    while lo <= hi:"]
        bad = [
            "", "not JSON", "{}", "null", "[]",
            json.dumps([good, good]),
            json.dumps([[True, good[1]]]),
            json.dumps([[2, "    while lo < hi:"]]),
            json.dumps([[2, good[1] + "\\n"]]),
            json.dumps([good, [3, "extra"]]),
            json.dumps([[2.0, good[1]]]),
            json.dumps([[2, None]]),
            "Here is the answer: " + json.dumps([good]),
            "```json\n" + json.dumps([good]) + "\n``` trailing",
        ]
        for response in bad:
            with self.subTest(response=response):
                self.assertFalse(grade(case, response))
        self.assertFalse(grade(case, None))

    def test_missing_and_duplicate_multiline(self):
        case = next(c for c in CASES if c["id"] == "sql_left_join")
        first = [0, case["fixes"][0][0]]
        self.assertFalse(grade(case, json.dumps([first])))
        self.assertFalse(grade(case, json.dumps([first, first])))


if __name__ == "__main__":
    unittest.main()

