import unittest

from functional import CASES, grade


class FunctionalTest(unittest.TestCase):
    def test_solutions(self):
        solutions = {
            "distance": "a - b if a >= b else b - a",
            "clamp": "lo if x < lo else hi if x > hi else x",
            "ceil_div": "(a + b - 1) // b",
            "median3": "(a if c < a else c if c < b else b) if a < b else (b if c < b else c if c < a else a)",
        }
        for case in CASES:
            with self.subTest(case=case["id"]):
                expr = solutions[case["id"]]
                self.assertTrue(grade(case, expr))
                self.assertTrue(grade(case, "```python\n" + expr + "\n```"))
                self.assertFalse(grade(case, "0"))

    def test_reject_unsafe_and_invalid(self):
        case = CASES[0]
        for expr in ["__import__('os')", "a.real", "a[0]", "a ** b", "a << b",
                     "[a]", "lambda: a", "a if True else f()", "a // 0",
                     "1000001", "True", "a = 1", "a if 1 else b",
                     "a" + " " * 1024, "(" * 600 + "a" + ")" * 600]:
            with self.subTest(expr=expr):
                self.assertFalse(grade(case, expr))

    def test_integer_bounds_and_depth(self):
        case = CASES[0]
        self.assertFalse(grade(case, "1000000 * 1000000"))
        self.assertFalse(grade(case, "-" * 30 + "a"))
        self.assertFalse(grade(case, "a if a < b else a"))
        self.assertTrue(grade(case, "b - a if b >= a else a - b"))


if __name__ == "__main__":
    unittest.main()

