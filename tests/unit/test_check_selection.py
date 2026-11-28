"""The headline's selected estimates must not reuse a listed input."""
import subprocess
import sys
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[2] / "skills" / "analyze-literature" / "scripts" / "check_selection.py"


def check(*args):
    return subprocess.run([sys.executable, "-X", "utf8", str(SCRIPT), *args],
                          encoding="utf-8", capture_output=True)


class SelectionTests(unittest.TestCase):
    def test_explicit_zero_when_no_estimate_matches_the_target(self):
        result = check("other=run1", "--use", "--expect", "0")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("0 selected", result.stdout)
        self.assertNotEqual(check("other=run1", "--use").returncode, 0)
        self.assertNotEqual(check("other=run1", "--use", "--expect", "1").returncode, 0)

    def test_select_combined_result_once_and_qualify_the_count(self):
        result = check("A=run1", "B=run1,run2", "--use", "B")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("1 selected", result.stdout)
        self.assertIn("B", result.stdout)
        self.assertIn("no shared listed inputs", result.stdout.lower())
        self.assertIn("correlations must be assessed separately", result.stdout.lower())

    def test_earlier_and_combined_result_cannot_both_count(self):
        result = check("A=run1", "B=run1,run2", "--use", "A", "B")
        self.assertEqual(result.returncode, 1, result.stderr)
        for label in ["run1", "A", "B"]:
            self.assertIn(label, result.stderr)
        self.assertFalse(result.stdout.strip())

    def test_disjoint_selected_estimates_can_share_with_an_unselected_estimate(self):
        result = check("A=run1", "B=run2", "C=run1,run2", "--use", "B", "A")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("2 selected", result.stdout)
        self.assertIn("B, A", result.stdout)

    def test_drafted_headline_count_must_match_the_selected_target_estimates(self):
        candidates = ["earlyPb=run1", "combinedPb=run1,run2", "Ca=calcium"]
        result = check(*candidates, "--use", "combinedPb", "Ca", "--expect", "1")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("2 selected", result.stderr)
        self.assertIn("expected 1", result.stderr.lower())
        self.assertFalse(result.stdout.strip())
        corrected = check(*candidates, "--use", "combinedPb", "--expect", "1")
        self.assertEqual(corrected.returncode, 0, corrected.stderr)
        self.assertIn("1 selected (combinedPb)", corrected.stdout)

    def test_matching_expected_count_does_not_clear_a_shared_input(self):
        result = check("A=run1", "B=run1,run2", "--use", "A", "B", "--expect", "2")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("run1", result.stderr)

    def test_unknown_or_partial_lineage_does_not_clear_a_multi_estimate_count(self):
        for candidate in ["B=?", "B=run2,?"]:
            with self.subTest(candidate=candidate):
                result = check("A=run1", candidate, "--use", "B", "A")
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("unknown", result.stderr.lower())
                self.assertIn("B", result.stderr)
        single = check("B=?", "--use", "B")
        self.assertEqual(single.returncode, 0, single.stderr)
        self.assertIn("1 selected", single.stdout)
        self.assertIn("unknown", single.stdout.lower())

    def test_invalid_and_repeated_identifiers_do_not_silently_change_the_count(self):
        for args in [("A=one", "A=two", "--use", "A"), ("A=one,one", "--use", "A"),
                     ("A=one", "--use", "A", "A"), ("A=one", "--use", "missing"),
                     ("A=one", "--use", "A", "missing"), ("A=", "--use", "A"),
                     ("A=one,", "--use", "A"), ("A=one=two", "--use", "A"),
                     ("Aone", "--use", "Aone"), ("=one", "--use", "A"),
                     ("A=??", "--use", "A"), ("A=?,?", "--use", "A")]:
            with self.subTest(args=args):
                result = check(*args)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertTrue(result.stderr.strip())
                self.assertNotIn("Traceback", result.stderr)
                self.assertFalse(result.stdout.strip())


if __name__ == "__main__":
    unittest.main()
