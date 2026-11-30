"""Regression tests for corrupted smart quotes and engineering symbols."""

import unittest

from text_cleanup import clean_text, repair_mojibake


class MojibakeRepairTests(unittest.TestCase):
    def test_repairs_multiply_corrupted_closing_quote(self):
        broken = 'Set breaker to "OFF\u00c3\u00a2\u00e2\u201a\u00ac\u00c2\u009d position.'
        self.assertEqual(repair_mojibake(broken), 'Set breaker to "OFF” position.')

    def test_repairs_engineering_symbols(self):
        broken = "40 \u00c3\u017d\u00c2\u00a9 \u00c3\u201a\u00c2\u00b110%"
        self.assertEqual(repair_mojibake(broken), "40 Ω ±10%")

    def test_valid_unicode_is_unchanged(self):
        valid = "PCR को OFF position में रखें।"
        self.assertEqual(repair_mojibake(valid), valid)

    def test_clean_text_normalizes_smart_quotes(self):
        self.assertEqual(clean_text('Set breaker to "OFF” position.'), 'Set breaker to "OFF" position.')


if __name__ == "__main__":
    unittest.main()
